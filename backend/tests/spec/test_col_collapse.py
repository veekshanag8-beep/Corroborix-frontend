from __future__ import annotations

import json
from pathlib import Path

from corroborix.collapse.collapse import collapse_records
from corroborix.ledger.db import connect, init_db
from corroborix.ledger.keystore import create_key, finalize_key
from corroborix.ledger.ledger import LedgerStore
from corroborix.masking.masker import mask_text
from corroborix.package.export_allowlist import sanitize_for_export

TEST_PATTERNS = [r"SECRET_[A-Z0-9_]+", r"password=\S+", r"TOPSECRET_\d+"]


def _mk_ledger(tmp_path: Path):
    conn = connect(tmp_path / "run.sqlite")
    init_db(conn)
    key = create_key()
    return conn, LedgerStore(conn, key)


def _record(*, source_id: str, locator: str, emitter_id: str, record_key: str | None, raw_text: str, span_start: int, span_end: int, event_time=None, tool="read_file", purpose="TRIAGE", patterns=None, seq=0, retrieved_at="2026-01-01T00:00:00Z", read_only_verified=True, kind="log_line"):
    patterns = TEST_PATTERNS if patterns is None else patterns
    masked, regions = mask_text(raw_text, patterns=patterns)
    return {
        "source_id": source_id,
        "locator": locator,
        "tool": tool,
        "purpose": purpose,
        "retrieved_at": retrieved_at,
        "read_only_verified": read_only_verified,
        "emitter_id": emitter_id,
        "record_key": record_key,
        "raw_text": raw_text,
        "masked_text": masked,
        "masked_regions": regions,
        "span_start": span_start,
        "span_end": span_end,
        "event_time": event_time,
        "kind": kind,
        "seq": seq,
    }


def test_col01_refetch_collapse_m1_owned(tmp_path: Path) -> None:
    # M1-owned assertions only. Deferred: "lower bound unchanged" (M2).
    conn, ledger = _mk_ledger(tmp_path)
    raw = "same raw bytes"
    recs = [
        _record(source_id="s1", locator="L1", emitter_id="svc-a", record_key=None, raw_text=raw, span_start=0, span_end=10),
        _record(source_id="s1", locator="L1", emitter_id="svc-a", record_key=None, raw_text=raw, span_start=0, span_end=10),
    ]
    ledger.ingest_bundle(recs, run_id="run1", sort_by_retrieval_id=True)
    stored = ledger.get_records_for_collapse()
    items = collapse_records(stored, ledger_key=ledger.key)
    assert len(items) == 1
    item = items[0]
    assert item.collapsed_count == 2
    # same content-derived retrieval id for identical re-fetch
    assert len(item.retrieval_ids) == 1
    assert item.collapse_basis == "REFETCH_IDENTICAL"
    # both records kept in ledger with collapsed_into_item_id
    ledger.store_items("run1", items)
    for s in stored:
        ledger.mark_collapsed(retrieval_id=s["retrieval_id"], span_start=s["span_start"], span_end=s["span_end"], item_id=item.item_id, collapse_basis=item.collapse_basis, identity_conflict=item.identity_conflict, raw_equal_verified=True)
    rows = conn.execute("SELECT retrieval_id, collapsed_into_item_id FROM records ORDER BY record_rowid").fetchall()
    assert len(rows) == 2
    assert all(r[1] == item.item_id for r in rows)


def test_col02_same_text_two_services_no_collapse_m1_owned(tmp_path: Path) -> None:
    # Deferred: relation U / lower bound assertions (M2).
    _conn, ledger = _mk_ledger(tmp_path)
    recs = [
        _record(source_id="sa", locator="1", emitter_id="svc-a", record_key=None, raw_text="Connection timeout", span_start=0, span_end=18),
        _record(source_id="sb", locator="1", emitter_id="svc-b", record_key=None, raw_text="Connection timeout", span_start=0, span_end=18),
    ]
    items = collapse_records(recs, ledger_key=ledger.key)
    assert len(items) == 2
    assert {i.emitter_id for i in items} == {"svc-a", "svc-b"}
    assert items[0].item_id != items[1].item_id
    assert all(i.collapse_basis == "NONE" for i in items)


def test_col03_conflicting_raw_hmacs_conflict_set(tmp_path: Path) -> None:
    _conn, ledger = _mk_ledger(tmp_path)
    recs = [
        _record(source_id="s", locator="1", emitter_id="svc-a", record_key="rk1", raw_text="token=SECRET_A", span_start=0, span_end=14),
        _record(source_id="s", locator="2", emitter_id="svc-a", record_key="rk1", raw_text="token=SECRET_B", span_start=10, span_end=24),
    ]
    items = collapse_records(recs, ledger_key=ledger.key)
    assert len(items) == 2
    assert all(i.identity_conflict is True for i in items)
    assert items[0].item_id != items[1].item_id


def test_col04_same_emitter_no_record_key_different_raw_sha256(tmp_path: Path) -> None:
    # Deferred: relation U / I forbidden / bounds (M2). M1 owns no-collapse + same origin root.
    _conn, ledger = _mk_ledger(tmp_path)
    recs = [
        _record(source_id="s", locator="1", emitter_id="svc-a", record_key=None, raw_text="same text", span_start=0, span_end=9),
        _record(source_id="s", locator="2", emitter_id="svc-a", record_key=None, raw_text="same text", span_start=100, span_end=109),
    ]
    items = collapse_records(recs, ledger_key=ledger.key)
    assert len(items) == 2
    assert all(i.emitter_id == "svc-a" for i in items)
    assert items[0].origin_root_id == items[1].origin_root_id
    assert items[0].item_id != items[1].item_id


def test_col05_key_id_mismatch_no_collapse_and_logs_error(tmp_path: Path, caplog) -> None:
    _conn, ledger = _mk_ledger(tmp_path)
    recs = [
        _record(source_id="s", locator="1", emitter_id="svc-a", record_key="rk", raw_text="token=SECRET_A", span_start=0, span_end=14),
        _record(source_id="s", locator="1", emitter_id="svc-a", record_key="rk", raw_text="token=SECRET_A", span_start=0, span_end=14),
    ]
    recs[1]["key_id"] = ledger.key.key_id + 1
    with caplog.at_level("ERROR"):
        items = collapse_records(recs, ledger_key=ledger.key)
    assert len(items) == 2
    assert any("key_id" in r.message.lower() or "mismatch" in r.message.lower() for r in caplog.records)


def test_col06_literal_mask_token_not_real_mask(tmp_path: Path) -> None:
    _conn, ledger = _mk_ledger(tmp_path)
    recs = [
        _record(source_id="s", locator="1", emitter_id="svc-a", record_key="rk", raw_text="contains [MASK:secret] literally", span_start=0, span_end=33, patterns=[]),
        _record(source_id="s", locator="1", emitter_id="svc-a", record_key="rk", raw_text="contains password=REAL", span_start=0, span_end=22),
    ]
    items = collapse_records(recs, ledger_key=ledger.key)
    assert len(items) == 2
    by_regions = sorted([i.masked_regions for i in items])
    assert by_regions[0] == 0
    assert by_regions[1] > 0


def test_col07_export_scan_m1_owned_surfaces(tmp_path: Path) -> None:
    # Deferred: package/HTML/trace-file scans (M8). M1 owns store/log/export-allowlist surfaces.
    conn, ledger = _mk_ledger(tmp_path)
    secret = "TOPSECRET_123"
    recs = [_record(source_id="s", locator="1", emitter_id="svc-a", record_key="rk", raw_text=f"token={secret}", span_start=0, span_end=20, patterns=[r"TOPSECRET_\d+"])]
    items = collapse_records(recs, ledger_key=ledger.key)
    ledger.ingest_bundle(recs, run_id="run1", sort_by_retrieval_id=True)
    exported = sanitize_for_export({"items": [i.model_dump() for i in items], "records": [dict(r) for r in conn.execute("SELECT * FROM records").fetchall()]}, allowlist=None)
    payload = json.dumps(exported, sort_keys=True, default=str)
    assert "raw_hmac" not in payload
    assert "key_bytes" not in payload
    assert secret not in payload

    finalize_key(ledger.key)
    ledger.null_raw_hmacs()
    row = conn.execute("SELECT raw_hmac FROM records").fetchone()
    assert row[0] is None
    assert ledger.key.key_bytes is None
    assert ledger.key.destroyed is True


def test_col08_rotation_determinism_m1_owned(tmp_path: Path) -> None:
    # Deferred: identical package bytes (M8). M1 owns identical item IDs/collapse decisions.
    def run_once():
        conn = connect(":memory:")
        init_db(conn)
        key = create_key()
        recs = [
            _record(source_id="s", locator="1", emitter_id="svc-a", record_key="rk", raw_text="token=SECRET_A", span_start=0, span_end=14),
            _record(source_id="s", locator="2", emitter_id="svc-a", record_key="rk", raw_text="token=SECRET_A", span_start=0, span_end=14),
        ]
        items = collapse_records(recs, ledger_key=key)
        return [i.item_id for i in items], [i.canon_hash for i in items], [i.collapsed_count for i in items]

    a = run_once()
    b = run_once()
    assert a == b


def test_col09_conflict_ids_order_independent_and_key_rotation(tmp_path: Path) -> None:
    base = [
        _record(source_id="s", locator="1", emitter_id="svc-a", record_key="rk1", raw_text="token=SECRET_A", span_start=0, span_end=14),
        _record(source_id="s", locator="2", emitter_id="svc-a", record_key="rk1", raw_text="token=SECRET_B", span_start=10, span_end=24),
    ]
    k1 = create_key()
    k2 = create_key()
    items1 = collapse_records(list(base), ledger_key=k1)
    items2 = collapse_records(list(reversed(base)), ledger_key=k2)
    assert sorted(i.item_id for i in items1) == sorted(i.item_id for i in items2)
    assert all(i.identity_conflict for i in items1 + items2)


def test_col10_possible_copy_flag_only_m1_owned(tmp_path: Path) -> None:
    # Deferred: relation U object (M2). M1 owns no collapse / no DIR / possible_copy flag only.
    _conn, ledger = _mk_ledger(tmp_path)
    recs = [
        _record(source_id="log", locator="1", emitter_id="svc-a", record_key="rk1", raw_text="ERROR: db timeout", span_start=0, span_end=17, patterns=[]),
        _record(source_id="ticket", locator="t1", emitter_id="tracker", record_key="rk2", raw_text="ticket says ERROR: db timeout happened", span_start=0, span_end=38, patterns=[]),
    ]
    items = collapse_records(recs, ledger_key=ledger.key)
    assert len(items) == 2
    assert sum(1 for i in items if i.possible_copy) >= 1
    assert all(i.collapse_basis == "NONE" for i in items)
