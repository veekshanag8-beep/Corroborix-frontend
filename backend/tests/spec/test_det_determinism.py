from __future__ import annotations

import random
from pathlib import Path

from corroborix.collapse.collapse import collapse_records
from corroborix.ledger.db import connect, init_db
from corroborix.ledger.keystore import create_key
from corroborix.ledger.ledger import LedgerStore
from corroborix.masking.masker import mask_text

PATTERNS = [r"SECRET_[A-Z0-9_]+"]


def _record(source_id, locator, emitter_id, record_key, raw_text, span_start, span_end):
    masked, regions = mask_text(raw_text, patterns=PATTERNS)
    return {
        "seq": 999,  # intentionally wrong; initial bundle seq assigned by sorted retrieval_id
        "source_id": source_id,
        "locator": locator,
        "tool": "read_file",
        "purpose": "TRIAGE",
        "retrieved_at": "2026-01-01T00:00:00Z",
        "read_only_verified": True,
        "emitter_id": emitter_id,
        "record_key": record_key,
        "raw_text": raw_text,
        "masked_text": masked,
        "masked_regions": regions,
        "span_start": span_start,
        "span_end": span_end,
        "event_time": None,
        "kind": "log_line",
    }


def test_det01_reordered_ingestion_m1_owned(tmp_path: Path) -> None:
    # Deferred (later milestones): relations equality, scores equality, package JSON equality.
    # M1-owned: deterministic retrieval ordering, item IDs, collapsed-item sets, record->item mapping.
    base = [
        _record("s2", "l2", "svc-b", "k2", "normal line B", 0, 10),
        _record("s1", "l1", "svc-a", "k1", "token=SECRET_A", 0, 14),
        _record("s1", "l1", "svc-a", None, "token=SECRET_A", 0, 14),  # same source/locator/raw => refetch proof
        _record("s3", "l3", "svc-c", None, "different", 5, 9),
    ]
    results = []
    for i in range(5):
        rng = random.Random(100 + i)
        recs = list(base)
        rng.shuffle(recs)
        conn = connect(":memory:")
        init_db(conn)
        key = create_key()
        ledger = LedgerStore(conn, key)
        ledger.ingest_bundle(recs, run_id="run1", sort_by_retrieval_id=True)
        stored = ledger.get_records_for_collapse()
        items = collapse_records(stored, ledger_key=key)
        ledger.store_items("run1", items)
        # Mark collapsed records in M1-owned DB surface.
        for s in stored:
            matched = [it for it in items if s["retrieval_id"] in it.retrieval_ids and (it.span is None or (it.span.start == int(s["span_start"]) and it.span.end == int(s["span_end"])))]
            if not matched:
                matched = [it for it in items if s["retrieval_id"] in it.retrieval_ids]
            assert len(matched) == 1
            it = matched[0]
            ledger.mark_collapsed(
                retrieval_id=s["retrieval_id"],
                span_start=int(s["span_start"]),
                span_end=int(s["span_end"]),
                item_id=it.item_id,
                collapse_basis=it.collapse_basis,
                identity_conflict=it.identity_conflict,
                raw_equal_verified=True,
            )
        # stable projection excluding volatile timestamps
        retrieval_order = [r["retrieval_id"] for r in conn.execute("SELECT retrieval_id FROM retrievals ORDER BY seq").fetchall()]
        item_ids = sorted(i.item_id for i in items)
        collapsed = sorted((i.item_id, tuple(sorted(i.retrieval_ids)), i.collapsed_count, i.collapse_basis) for i in items)
        mapping = sorted((r["retrieval_id"], r["collapsed_into_item_id"], int(r["span_start"]), int(r["span_end"])) for r in conn.execute("SELECT retrieval_id, collapsed_into_item_id, span_start, span_end FROM records ORDER BY retrieval_id, record_rowid").fetchall())
        results.append((tuple(retrieval_order), tuple(item_ids), tuple(collapsed), tuple(mapping)))

    assert len(set(results)) == 1
    # also assert seq follows sorted retrieval_id
    retrieval_order = results[0][0]
    assert list(retrieval_order) == sorted(retrieval_order)
