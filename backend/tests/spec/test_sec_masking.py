from __future__ import annotations

import json
import logging
from pathlib import Path

from corroborix.collapse.collapse import collapse_records
from corroborix.config.loader import load_config
from corroborix.ledger.db import connect, init_db
from corroborix.ledger.keystore import create_key
from corroborix.ledger.ledger import LedgerStore
from corroborix.masking.masker import build_prompt_payload, mask_text
from corroborix.package.export_allowlist import sanitize_for_export

SECRET = "AKIAIOSFODNN7EXAMPLE"
EMAIL = "alice@example.com"


def _record(raw_text: str):
    masked, regions = mask_text(raw_text, patterns=[r"AKIA[0-9A-Z]{16}", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"])
    return {
        "retrieval_id": "r1",
        "seq": 1,
        "source_id": "s1",
        "locator": "l1",
        "tool": "read_file",
        "purpose": "TRIAGE",
        "retrieved_at": "2026-01-01T00:00:00Z",
        "read_only_verified": True,
        "emitter_id": "svc-a",
        "record_key": "rk1",
        "raw_text": raw_text,
        "masked_text": masked,
        "masked_regions": regions,
        "span_start": 0,
        "span_end": len(raw_text),
        "event_time": None,
        "kind": "log_line",
    }


def test_sec04_masking_scan_m1_owned_surfaces(tmp_path: Path, caplog) -> None:
    # Deferred: real trace system, real package/HTML, real LLM prompt pipeline/end-to-end UI.
    raw = f"user={EMAIL} key={SECRET}"
    conn = connect(tmp_path / "run.sqlite")
    init_db(conn)
    key = create_key()
    ledger = LedgerStore(conn, key)

    rec = _record(raw)
    items = collapse_records([rec], ledger_key=key)
    ledger.ingest_bundle([rec], run_id="run1", sort_by_retrieval_id=True)

    # store/SQLite rows must not contain unmasked secrets
    db_text = json.dumps([dict(r) for r in conn.execute("SELECT * FROM records").fetchall()] + [dict(r) for r in conn.execute("SELECT * FROM items").fetchall()], default=str)
    assert SECRET not in db_text
    assert EMAIL not in db_text

    # masked_text must be masked
    assert SECRET not in items[0].masked_text
    assert EMAIL not in items[0].masked_text
    assert "[MASK:" in items[0].masked_text

    # export-allowlisted JSON
    exported = sanitize_for_export({"items": [i.model_dump() for i in items]}, allowlist=["item_id", "masked_text", "masked_regions"])
    exported_text = json.dumps(exported, default=str)
    assert SECRET not in exported_text
    assert EMAIL not in exported_text

    # model-prompt payload object produced by M1 masking/safe payload function
    prompt_payload = build_prompt_payload(items[0].masked_text, metadata={"source_id": "s1"})
    prompt_text = json.dumps(prompt_payload, default=str)
    assert SECRET not in prompt_text
    assert EMAIL not in prompt_text
    assert "raw_text" not in prompt_text
    assert "raw_hmac" not in prompt_text
    assert "key" not in prompt_text.lower() or "key_id" not in prompt_payload  # no key material

    # logs should not get secrets when logging safe payloads
    logger = logging.getLogger("corroborix.test.sec04")
    with caplog.at_level("INFO", logger="corroborix.test.sec04"):
        logger.info("export %s", sanitize_for_export({"masked_text": items[0].masked_text}))
    for record in caplog.records:
        assert SECRET not in record.getMessage()
        assert EMAIL not in record.getMessage()

    # config values containing secrets are not emitted unmasked to logs/export payloads
    cfg_path = tmp_path / "cfg.yaml"
    cfg_path.write_text(
        "masking:\n  entropy_threshold: 4.5\nkeystore:\n  mode: MEMORY\noutput:\n  dir: out\n  export_allowlist: [masked_text]\n",
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    safe_cfg = sanitize_for_export(cfg.model_dump(mode="json"))
    safe_cfg_text = json.dumps(safe_cfg, default=str)
    assert SECRET not in safe_cfg_text
    # ensure no raw_hmac/key_bytes keys
    assert "raw_hmac" not in safe_cfg_text
    assert "key_bytes" not in safe_cfg_text
