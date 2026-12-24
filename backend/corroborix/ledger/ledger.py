from __future__ import annotations

import json
import logging
from typing import Any

from .keystore import KeyHandle
from corroborix.collapse.identity import canon_hash_hex, normalize_masked_text, raw_hmac_hex, retrieval_id_hex, sha256_hex

logger = logging.getLogger("corroborix.ledger")


def _key_id_db(value: int) -> int:
    # SQLite INTEGER is signed 64-bit; store uint64 key_id as signed blob-compatible int.
    if value >= 2**63:
        return value - 2**64
    return value


class LedgerStore:
    def __init__(self, conn, key: KeyHandle):
        self.conn = conn
        self.key = key

    def ensure_run(self, run_id: str, *, bundle_hash: str | None = None, config_hash: str | None = None, mode: str = "LIVE") -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO runs(run_id, bundle_hash, config_hash, mode, status) VALUES (?,?,?,?,?)",
            (run_id, bundle_hash, config_hash, mode, "RUNNING"),
        )
        self.conn.commit()

    def ingest_bundle(self, records: list[dict[str, Any]], *, run_id: str, sort_by_retrieval_id: bool = True) -> None:
        self.ensure_run(run_id)
        prepared = []
        for r in records:
            source_id = r["source_id"]
            locator = r["locator"]
            raw_text = r.get("raw_text")
            raw_sha = r.get("raw_sha256")
            if raw_sha is None:
                if raw_text is None:
                    raise ValueError("raw_text or raw_sha256 required")
                raw_sha = sha256_hex(raw_text.encode("utf-8"))
            rid = r.get("retrieval_id") or retrieval_id_hex(source_id, locator, raw_sha)
            prepared.append((rid, raw_sha, r))
        if sort_by_retrieval_id:
            prepared.sort(key=lambda x: x[0])
        for seq, (rid, raw_sha, r) in enumerate(prepared, start=1):
            masked_text = r["masked_text"]
            norm_masked = normalize_masked_text(masked_text)
            canon = canon_hash_hex(norm_masked)
            raw_hmac = None
            if int(r.get("masked_regions", 0)) > 0:
                if self.key.key_bytes is None:
                    raise RuntimeError("key destroyed; cannot compute raw_hmac")
                norm_unmasked = normalize_masked_text(r.get("raw_text", ""))
                raw_hmac = raw_hmac_hex(self.key.key_bytes, norm_unmasked)
            self.conn.execute(
                """
                INSERT OR REPLACE INTO retrievals(
                    retrieval_id, run_id, seq, source_id, locator, tool, purpose,
                    raw_sha256, retrieved_at, read_only_verified, key_id
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    rid,
                    run_id,
                    seq,
                    r["source_id"],
                    r["locator"],
                    r.get("tool", "unknown"),
                    r.get("purpose", "TRIAGE"),
                    raw_sha,
                    r.get("retrieved_at", ""),
                    1 if r.get("read_only_verified", True) else 0,
                    _key_id_db(self.key.key_id),
                ),
            )
            origin_root_id = f"{r.get('emitter_id','unknown')}::{r.get('lineage_id','root')}"
            self.conn.execute(
                """
                INSERT INTO records(
                    retrieval_id, run_id, seq, source_id, locator, tool, purpose,
                    raw_sha256, retrieved_at, read_only_verified, key_id,
                    span_start, span_end, canon_hash, masked_regions, raw_hmac, record_key,
                    emitter_id, origin_root_id, masked_text,
                    event_time_earliest, event_time_latest, skew_bound_s,
                    item_id, collapsed_into_item_id, collapse_basis, identity_conflict, raw_equal_verified
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    rid,
                    run_id,
                    seq,
                    r["source_id"],
                    r["locator"],
                    r.get("tool", "unknown"),
                    r.get("purpose", "TRIAGE"),
                    raw_sha,
                    r.get("retrieved_at", ""),
                    1 if r.get("read_only_verified", True) else 0,
                    _key_id_db(self.key.key_id),
                    int(r.get("span_start", 0)),
                    int(r.get("span_end", 0)),
                    canon,
                    int(r.get("masked_regions", 0)),
                    raw_hmac,
                    r.get("record_key"),
                    r.get("emitter_id", f"unknown:{rid}"),
                    origin_root_id,
                    masked_text,
                    (r.get("event_time") or {}).get("earliest"),
                    (r.get("event_time") or {}).get("latest"),
                    (r.get("event_time") or {}).get("skew_bound_s"),
                    None,
                    None,
                    None,
                    None,
                    None,
                ),
            )
        self.conn.commit()

    def get_records_for_collapse(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM records ORDER BY seq, record_rowid").fetchall()
        return [dict(r) for r in rows]

    def mark_collapsed(self, *, retrieval_id: str, span_start: int, span_end: int, item_id: str, collapse_basis: str, identity_conflict: bool, raw_equal_verified: bool | None) -> None:
        self.conn.execute(
            """
            UPDATE records SET collapsed_into_item_id=?, collapse_basis=?, identity_conflict=?, raw_equal_verified=?, item_id=?
            WHERE retrieval_id=? AND span_start=? AND span_end=?
            """,
            (item_id, collapse_basis, 1 if identity_conflict else 0, None if raw_equal_verified is None else (1 if raw_equal_verified else 0), item_id, retrieval_id, span_start, span_end),
        )
        self.conn.commit()

    def store_items(self, run_id: str, items: list[Any]) -> None:
        for item in items:
            d = item.model_dump() if hasattr(item, "model_dump") else dict(item)
            self.conn.execute(
                """
                INSERT OR REPLACE INTO items(
                    item_id, run_id, kind, emitter_id, origin_root_id, source_group_id, canon_hash, masked_text,
                    retrieval_ids_json, event_time_earliest, event_time_latest, skew_bound_s,
                    removal_eligible, flip_eligible, collapse_basis, identity_conflict, masked_regions,
                    injection_suspected, collapsed_count, possible_copy
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    d["item_id"], run_id, d["kind"], d["emitter_id"], d["origin_root_id"], d["source_group_id"], d["canon_hash"], d["masked_text"],
                    json.dumps(d.get("retrieval_ids", [])), (d.get("event_time") or {}).get("earliest") if isinstance(d.get("event_time"), dict) else None,
                    (d.get("event_time") or {}).get("latest") if isinstance(d.get("event_time"), dict) else None,
                    (d.get("event_time") or {}).get("skew_bound_s") if isinstance(d.get("event_time"), dict) else None,
                    1 if d.get("removal_eligible") else 0, 1 if d.get("flip_eligible") else 0, d.get("collapse_basis", "NONE"),
                    1 if d.get("identity_conflict") else 0, int(d.get("masked_regions", 0)), 1 if d.get("injection_suspected") else 0,
                    int(d.get("collapsed_count", 1)), 1 if d.get("possible_copy") else 0,
                ),
            )
        self.conn.commit()

    def null_raw_hmacs(self) -> None:
        self.conn.execute("UPDATE records SET raw_hmac=NULL")
        self.conn.commit()
