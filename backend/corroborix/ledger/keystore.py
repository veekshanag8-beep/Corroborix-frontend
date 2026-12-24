from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

FILE_KEY_MODE = 0o600


class KeystoreConfigError(ValueError):
    pass


@dataclass
class KeyHandle:
    key_id: int
    key_bytes: bytes | None
    destroyed: bool = False
    path: Path | None = None

    def export_forbidden_fields(self) -> None:
        raise RuntimeError("key material must never be exported")


def _random_key_id() -> int:
    # random 64-bit id, unrelated to key bytes
    return secrets.randbits(64)


def create_key() -> KeyHandle:
    return KeyHandle(key_id=_random_key_id(), key_bytes=secrets.token_bytes(32), destroyed=False)


def destroy_key(handle: KeyHandle) -> None:
    # Best effort [L]: remove references to key bytes; do not claim guaranteed zeroisation.
    handle.key_bytes = None
    handle.destroyed = True


def finalize_key(handle: KeyHandle) -> None:
    destroy_key(handle)
    if handle.path and handle.path.exists():
        try:
            handle.path.unlink()
        except OSError:
            pass


def _ensure_private_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(path.parent, 0o700)


def _is_under(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except Exception:
        return False


def load_or_create_file_key(*, path: str | Path, repo_root: str | Path, output_dir: str | Path) -> KeyHandle:
    p = Path(path)
    repo = Path(repo_root)
    out = Path(output_dir)
    if not p.is_absolute():
        p = (repo / p).resolve()
    # must be outside output/ and repo
    if _is_under(p, out) or _is_under(p, repo):
        raise KeystoreConfigError("keystore path must be outside output/ and repository")
    _ensure_private_dir(p)
    if p.exists():
        data = p.read_bytes()
        if len(data) != 40:
            raise KeystoreConfigError("invalid keystore file length")
        key_id = int.from_bytes(data[:8], "big")
        key_bytes = data[8:]
        return KeyHandle(key_id=key_id, key_bytes=key_bytes, destroyed=False, path=p)
    handle = create_key()
    payload = handle.key_id.to_bytes(8, "big") + (handle.key_bytes or b"")
    p.write_bytes(payload)
    if os.name != "nt":
        os.chmod(p, FILE_KEY_MODE)
    handle.path = p
    return handle
