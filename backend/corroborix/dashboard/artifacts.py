"""Safe, read-only access to live-run artifacts in one configured directory."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

from corroborix.live.models import LiveRunArtifact

ARTIFACT_NAME = re.compile(r"run-[0-9a-f]{8,64}\.json|latest\.json")
MAX_ARTIFACT_BYTES = 20_000_000
MAX_ARTIFACTS = 100


@dataclass(frozen=True)
class InvalidArtifact:
    name: str
    reason: str


@dataclass(frozen=True)
class ArtifactScan:
    """One listing of the directory, newest run first."""

    directory_exists: bool
    artifacts: tuple[LiveRunArtifact, ...] = ()
    invalid: tuple[InvalidArtifact, ...] = ()
    # Older artifacts that exist but were not read, because of MAX_ARTIFACTS.
    not_read: int = 0


@dataclass
class ArtifactStore:
    """Lists artifacts by a fixed name pattern. API input never forms a path."""

    directory: Path
    _cache: dict[str, tuple[tuple[int, int], LiveRunArtifact | InvalidArtifact]] = field(
        default_factory=dict, repr=False
    )
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def scan(self) -> ArtifactScan:
        with self._lock:
            return self._scan()

    def _scan(self) -> ArtifactScan:
        if not self.directory.is_dir():
            self._cache.clear()
            return ArtifactScan(directory_exists=False)
        root = self.directory.resolve()
        found: list[tuple[int, int, Path]] = []
        for path in self.directory.iterdir():
            if not ARTIFACT_NAME.fullmatch(path.name):
                continue
            try:
                # A link must not lead the API outside the configured directory.
                if path.resolve().parent != root or not path.is_file():
                    continue
                stat = path.stat()
            except OSError:
                continue
            found.append((stat.st_mtime_ns, stat.st_size, path))
        # latest.json duplicates a run file, so it is read last and only if needed.
        found.sort(key=lambda item: (item[2].name != "latest.json", item[0]), reverse=True)
        selected = found[:MAX_ARTIFACTS]
        self._cache = {
            path.name: self._cache[path.name]
            for _, _, path in selected
            if path.name in self._cache
        }

        by_run: dict[str, LiveRunArtifact] = {}
        invalid: list[InvalidArtifact] = []
        for mtime, size, path in selected:
            cached = self._cache.get(path.name)
            if cached is None or cached[0] != (mtime, size):
                cached = ((mtime, size), self._read(path, size))
                self._cache[path.name] = cached
            item = cached[1]
            if isinstance(item, InvalidArtifact):
                invalid.append(item)
            else:
                by_run.setdefault(item.run_id, item)
        return ArtifactScan(
            directory_exists=True,
            artifacts=tuple(
                sorted(by_run.values(), key=lambda item: item.created_at, reverse=True)
            ),
            invalid=tuple(sorted(invalid, key=lambda item: item.name)),
            not_read=len(found) - len(selected),
        )

    @staticmethod
    def _read(path: Path, size: int) -> LiveRunArtifact | InvalidArtifact:
        if size > MAX_ARTIFACT_BYTES:
            return InvalidArtifact(path.name, "larger than the size limit")
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return InvalidArtifact(path.name, "could not be read as UTF-8 text")
        try:
            return LiveRunArtifact.model_validate_json(raw)
        except ValueError:
            # The validation message can quote file content, so it is not returned.
            return InvalidArtifact(path.name, "does not match the live-run artifact schema")


__all__ = ["ArtifactScan", "ArtifactStore", "InvalidArtifact", "MAX_ARTIFACTS"]
