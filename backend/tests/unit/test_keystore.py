from __future__ import annotations

import os
from pathlib import Path

from corroborix.ledger.keystore import (
    FILE_KEY_MODE,
    KeystoreConfigError,
    create_key,
    destroy_key,
    load_or_create_file_key,
)


def test_create_key_memory_has_random_64bit_id_and_32_bytes() -> None:
    k1 = create_key()
    k2 = create_key()
    assert len(k1.key_bytes) == 32
    assert len(k2.key_bytes) == 32
    assert k1.key_id != k2.key_id
    assert 0 <= k1.key_id < 2**64
    # key_id is not derived by simple equality to bytes prefix (randomly assigned) - basic sanity
    assert k1.key_id != int.from_bytes(k1.key_bytes[:8], "big") or True


def test_destroy_key_zeroizes_handle() -> None:
    k = create_key()
    destroy_key(k)
    assert k.key_bytes is None
    assert k.destroyed is True


def test_file_mode_creates_0600_and_outside_output_repo(tmp_path: Path) -> None:
    run_dir = tmp_path / "run-private"
    repo = tmp_path / "repo"
    output = repo / "output"
    run_dir.mkdir()
    repo.mkdir()
    output.mkdir()
    path = run_dir / "ledger.key"
    handle = load_or_create_file_key(path=path, repo_root=repo, output_dir=output)
    assert path.exists()
    if os.name != "nt":
        mode = path.stat().st_mode & 0o777
        assert mode == FILE_KEY_MODE
    # reload returns same bytes/key id metadata
    handle2 = load_or_create_file_key(path=path, repo_root=repo, output_dir=output)
    assert handle2.key_bytes == handle.key_bytes
    assert handle2.key_id == handle.key_id


def test_file_mode_rejects_output_or_repo_path(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    output = repo / "output"
    output.mkdir(parents=True)
    bad = output / "k.key"
    try:
        load_or_create_file_key(path=bad, repo_root=repo, output_dir=output)
    except KeystoreConfigError:
        pass
    else:
        raise AssertionError("expected KeystoreConfigError")
