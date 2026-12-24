from __future__ import annotations

from pathlib import Path

import pytest

from corroborix.config.loader import load_config


def test_load_config_rejects_unknown_fields(tmp_path: Path) -> None:
    p = tmp_path / "cfg.yaml"
    p.write_text("run:\n  mode: LIVE\nunknown_top: 1\n", encoding="utf-8")
    with pytest.raises(Exception):
        load_config(p)


def test_load_config_uses_safe_load_and_parses(tmp_path: Path) -> None:
    p = tmp_path / "cfg.yaml"
    p.write_text(
        """
run:
  mode: LIVE
masking:
  entropy_threshold: 4.0
keystore:
  mode: MEMORY
output:
  dir: out
  export_allowlist: [item_id, canon_hash]
""",
        encoding="utf-8",
    )
    cfg = load_config(p)
    assert cfg.run.mode == "LIVE"
    assert cfg.masking.entropy_threshold == 4.0
    assert cfg.keystore.mode == "MEMORY"
    assert cfg.output.export_allowlist == ["item_id", "canon_hash"]


def test_config_hash_deterministic(tmp_path: Path) -> None:
    p = tmp_path / "cfg.yaml"
    p.write_text("run:\n  mode: LIVE\n", encoding="utf-8")
    c1 = load_config(p)
    c2 = load_config(p)
    # loader should expose stable hash helper via module
    from corroborix.config.loader import config_hash

    assert config_hash(c1) == config_hash(c2)
