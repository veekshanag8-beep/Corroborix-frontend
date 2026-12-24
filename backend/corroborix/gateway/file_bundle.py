"""Local recorded-bundle adapter for the read-only gateway (T2).

This adapter reads a local bundle directory. It is not a live platform
integration and performs no network access.
"""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Mapping

from .gateway import (
    Clock,
    GatewayTargetError,
    PathContainmentError,
    ReadOnlyGateway,
    canonical_json_bytes,
)


class FileBundleGateway(ReadOnlyGateway):
    """Read-only access to a local recorded bundle directory.

    All requested locators must be relative to ``bundle_root``. Absolute paths,
    traversal segments and symlink escapes are rejected. Optional source
    metadata is read from the bundle's own ``manifest.json`` only.
    """

    def __init__(
        self,
        bundle_root: str | Path,
        allowed_operations: Any = None,
        *,
        clock: Clock | None = None,
        manifest_name: str = "manifest.json",
    ) -> None:
        try:
            root = Path(bundle_root).expanduser().resolve(strict=True)
        except OSError as exc:
            raise ValueError(f"bundle root does not exist: {bundle_root!r}") from exc
        if not root.is_dir():
            raise ValueError(f"bundle root is not a directory: {bundle_root!r}")
        super().__init__(allowed_operations=allowed_operations, clock=clock)
        self._root = root
        self._metadata = self._load_manifest(manifest_name)

    def _resolve_locator(self, locator: str) -> tuple[str, Path]:
        if not isinstance(locator, str) or not locator or "\x00" in locator:
            raise PathContainmentError("locator must be a non-empty relative path string")

        # Treat both slash styles as separators so Windows-style traversal cannot
        # slip through on POSIX (and vice versa).
        normalized_raw = locator.replace("\\", "/")
        posix = PurePosixPath(normalized_raw)
        windows = PureWindowsPath(locator)
        if (
            normalized_raw.startswith("//")
            or posix.is_absolute()
            or windows.is_absolute()
            or bool(windows.drive)
            or bool(windows.root)
        ):
            raise PathContainmentError("absolute paths and drive/UNC paths are not allowed")

        parts = [part for part in normalized_raw.split("/") if part not in ("", ".")]
        if any(part == ".." for part in parts):
            raise PathContainmentError("path traversal segments are not allowed")

        normalized = "/".join(parts) if parts else "."
        candidate_path = self._root.joinpath(*parts)
        try:
            resolved = candidate_path.resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise PathContainmentError("locator could not be resolved safely") from exc

        if not resolved.is_relative_to(self._root):
            raise PathContainmentError("locator resolves outside the bundle root")
        return normalized, resolved

    def _load_manifest(self, manifest_name: str) -> dict[str, dict[str, str | None]]:
        _, manifest_path = self._resolve_locator(manifest_name)
        if not manifest_path.is_file():
            return {}
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("bundle manifest.json could not be parsed") from exc
        if not isinstance(payload, dict):
            raise ValueError("bundle manifest root must be an object")
        sources = payload.get("sources", [])
        if not isinstance(sources, list):
            raise ValueError("bundle manifest sources must be a list")

        metadata: dict[str, dict[str, str | None]] = {}
        for entry in sources:
            if not isinstance(entry, dict):
                continue
            locator = entry.get("locator")
            if not isinstance(locator, str):
                continue
            normalized, _ = self._resolve_locator(locator)
            metadata[normalized] = {
                "source_id": _optional_str(entry.get("source_id")),
                "emitter_id": _optional_str(entry.get("emitter_id")),
                "lineage_id": _optional_str(entry.get("lineage_id")),
            }
        return metadata

    def _metadata_for(self, normalized_locator: str) -> Mapping[str, str | None]:
        return self._metadata.get(normalized_locator, {})

    def _perform(self, operation: str, target: Path) -> tuple[str | None, Any, bytes]:
        if operation == "list":
            return self._list(target)
        if operation == "stat":
            return self._stat(target)
        if operation == "read_text":
            return self._read_text(target)
        # Defense in depth: the base class should already have blocked this.
        raise GatewayTargetError(f"unsupported read operation: {operation!r}")

    def _list(self, target: Path) -> tuple[None, dict[str, Any], bytes]:
        if not target.exists():
            raise GatewayTargetError("target directory does not exist")
        if not target.is_dir():
            raise GatewayTargetError("target is not a directory")
        entries: list[dict[str, str]] = []
        try:
            children = sorted(target.iterdir(), key=lambda path: path.name)
        except OSError as exc:
            raise GatewayTargetError("target directory could not be listed") from exc
        for child in children:
            if child.is_symlink():
                kind = "symlink"
            elif child.is_dir():
                kind = "directory"
            elif child.is_file():
                kind = "file"
            else:
                kind = "other"
            try:
                relative_locator = child.relative_to(self._root).as_posix()
            except ValueError as exc:
                raise PathContainmentError("listed entry escaped the bundle root") from exc
            entries.append({"name": child.name, "locator": relative_locator, "kind": kind})
        data: dict[str, Any] = {
            "locator": target.relative_to(self._root).as_posix(),
            "entries": entries,
        }
        return None, data, canonical_json_bytes(data)

    def _stat(self, target: Path) -> tuple[None, dict[str, Any], bytes]:
        if not target.exists():
            raise GatewayTargetError("target does not exist")
        if target.is_dir():
            kind = "directory"
        elif target.is_file():
            kind = "file"
        else:
            kind = "other"
        try:
            size_bytes = target.stat().st_size
            relative_locator = target.relative_to(self._root).as_posix()
        except (OSError, ValueError) as exc:
            raise GatewayTargetError("target metadata could not be read safely") from exc
        data: dict[str, Any] = {
            "locator": relative_locator,
            "kind": kind,
            "size_bytes": size_bytes,
        }
        return None, data, canonical_json_bytes(data)

    def _read_text(self, target: Path) -> tuple[str, None, bytes]:
        if not target.exists():
            raise GatewayTargetError("target file does not exist")
        if not target.is_file():
            raise GatewayTargetError("target is not a regular file")
        try:
            raw_bytes = target.read_bytes()
        except OSError as exc:
            raise GatewayTargetError("target file could not be read") from exc
        try:
            content = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise GatewayTargetError("target file is not valid UTF-8 text") from exc
        # Content is returned in memory only; never write it back to the source.
        return content, None, raw_bytes


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None
