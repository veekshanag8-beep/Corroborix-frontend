from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from corroborix.ledger.keystore import KeyHandle
from corroborix.schemas.item import Item
from .identity import (
    canon_hash_hex,
    identity_token_bytes,
    item_id_hex,
    normalize_masked_text,
    raw_hmac_hex,
    retrieval_id_hex,
    sha256_hex,
)

logger = logging.getLogger("corroborix.collapse")


@dataclass
class _Prepared:
    rec: dict[str, Any]
    retrieval_id: str
    raw_sha256: str
    norm_masked: str
    canon_hash: str
    raw_hmac: str | None
    key_id: int
    emitter_id: str
    origin_root_id: str
    record_key: str | None
    span_start: int
    span_end: int


def _prepare_record(rec: dict[str, Any], ledger_key: KeyHandle) -> _Prepared:
    raw_text = rec.get("raw_text", "")
    raw_sha = rec.get("raw_sha256") or sha256_hex(raw_text.encode("utf-8"))
    source_id = rec["source_id"]
    locator = rec["locator"]
    retrieval_id = rec.get("retrieval_id") or retrieval_id_hex(source_id, locator, raw_sha)
    masked_text = rec.get("masked_text", "")
    norm_masked = normalize_masked_text(masked_text)
    canon = rec.get("canon_hash") or canon_hash_hex(norm_masked)
    masked_regions = int(rec.get("masked_regions", 0))
    key_id = int(rec.get("key_id", ledger_key.key_id))
    raw_hmac = rec.get("raw_hmac")
    if raw_hmac is None and masked_regions > 0 and key_id == ledger_key.key_id and ledger_key.key_bytes is not None:
        raw_hmac = raw_hmac_hex(ledger_key.key_bytes, normalize_masked_text(raw_text))
    emitter_id = rec.get("emitter_id") or f"unknown:{retrieval_id}"
    lineage_id = rec.get("lineage_id", "root")
    origin_root_id = rec.get("origin_root_id") or f"{emitter_id}::{lineage_id}"
    return _Prepared(
        rec=rec,
        retrieval_id=retrieval_id,
        raw_sha256=raw_sha,
        norm_masked=norm_masked,
        canon_hash=canon,
        raw_hmac=raw_hmac,
        key_id=key_id,
        emitter_id=emitter_id,
        origin_root_id=origin_root_id,
        record_key=rec.get("record_key"),
        span_start=int(rec.get("span_start", 0)),
        span_end=int(rec.get("span_end", 0)),
    )


def _has_identity_proof(a: _Prepared, b: _Prepared) -> tuple[bool, str | None]:
    # Re-fetch proof: same source_id, locator, raw_sha256, same span offsets.
    if (
        a.rec.get("source_id") == b.rec.get("source_id")
        and a.rec.get("locator") == b.rec.get("locator")
        and a.raw_sha256 == b.raw_sha256
        and a.span_start == b.span_start
        and a.span_end == b.span_end
    ):
        return True, "REFETCH_IDENTICAL"
    # record_key proof
    if a.record_key is not None and b.record_key is not None and a.record_key == b.record_key:
        return True, "RECORD_KEY_EQUAL"
    return False, None


def _same_collapse_fields(a: _Prepared, b: _Prepared) -> bool:
    if a.canon_hash != b.canon_hash:
        return False
    if int(a.rec.get("masked_regions", 0)) != int(b.rec.get("masked_regions", 0)):
        return False
    if int(a.rec.get("masked_regions", 0)) > 0:
        # if key_id mismatched, cannot collapse
        if a.key_id != b.key_id:
            logger.error("key_id mismatch: no collapse (key_id %s != %s)", a.key_id, b.key_id)
            return False
        return a.raw_hmac == b.raw_hmac
    return True


def _text_contains(a: str, b: str) -> bool:
    # Text containment sets possible_copy only (spec 3.3). No collapse, no DIR, no I.
    if not a or not b or a == b:
        return False
    return a in b or b in a


def collapse_records(records: list[dict[str, Any]], *, ledger_key: KeyHandle) -> list[Item]:
    prepared = [_prepare_record(r, ledger_key) for r in records]

    # Detect conflict sets (spec 3.3 / F-2): same emitter_id, record_key, canon_hash but conflicting
    # (masked_regions, raw_hmac equality) partitions when >1 block exists.
    conflict_groups: dict[tuple[str, str, str], list[_Prepared]] = {}
    for p in prepared:
        if p.record_key is None:
            continue
        conflict_groups.setdefault((p.emitter_id, p.record_key, p.canon_hash), []).append(p)

    conflict_member_ids: set[int] = set()
    for (_emitter, _rk, _canon), members in conflict_groups.items():
        blocks: dict[tuple[int, str | None], list[_Prepared]] = {}
        for m in members:
            blocks.setdefault((int(m.rec.get("masked_regions", 0)), m.raw_hmac), []).append(m)
        if len(blocks) > 1:
            for m in members:
                conflict_member_ids.add(id(m))

    # Mark possible_copy (text containment only). Never establishes D/I/collapse.
    contain_flags: dict[int, bool] = {id(p): False for p in prepared}
    for i, a in enumerate(prepared):
        for b in prepared[i + 1:]:
            if _text_contains(a.norm_masked, b.norm_masked):
                contain_flags[id(a)] = True
                contain_flags[id(b)] = True

    items: list[dict[str, Any]] = []

    def find_merge_target(p: _Prepared) -> tuple[int | None, str | None]:
        for idx, item in enumerate(items):
            rep: _Prepared = item["_rep"]
            if rep.emitter_id != p.emitter_id:
                continue
            ok, basis = _has_identity_proof(rep, p)
            if not ok:
                continue
            # key mismatch guard (logged in _same_collapse_fields)
            if rep.key_id != p.key_id and int(p.rec.get("masked_regions", 0)) > 0:
                logger.error("key_id mismatch: no collapse (key_id %s != %s)", rep.key_id, p.key_id)
                continue
            if _same_collapse_fields(rep, p):
                return idx, basis
        return None, None

    for p in prepared:
        merge_idx, basis = find_merge_target(p)
        if merge_idx is None:
            conflict = id(p) in conflict_member_ids
            token = identity_token_bytes(
                record_key=p.record_key,
                raw_sha256_hex=p.raw_sha256,
                span_start=p.span_start,
                span_end=p.span_end,
                conflict=conflict,
            )
            item = {
                "item_id": item_id_hex(p.emitter_id, token, p.canon_hash),
                "kind": p.rec.get("kind", "record"),
                "emitter_id": p.emitter_id,
                "origin_root_id": p.origin_root_id,
                "source_group_id": p.origin_root_id,  # group is removal unit; M1 uses origin_root as stable default
                "canon_hash": p.canon_hash,
                "masked_text": p.rec.get("masked_text", ""),
                "retrieval_ids": [p.retrieval_id],
                "span": {"start": p.span_start, "end": p.span_end},
                "role_flags": [],
                "removal_eligible": False,
                "flip_eligible": False,
                "masked_regions": int(p.rec.get("masked_regions", 0)),
                "collapse_basis": "NONE",
                "identity_conflict": conflict,
                "injection_suspected": False,
                "possible_copy": contain_flags.get(id(p), False),
                "record_key": p.record_key,
                "event_time": p.rec.get("event_time"),
                "collapsed_count": 1,
                "_rep": p,
            }
            items.append(item)
        else:
            item = items[merge_idx]
            rep: _Prepared = item["_rep"]
            item["retrieval_ids"] = sorted(set(item["retrieval_ids"] + [p.retrieval_id]))
            item["collapsed_count"] = int(item["collapsed_count"]) + 1
            item["collapse_basis"] = basis or item["collapse_basis"]
            item["possible_copy"] = bool(item["possible_copy"] or contain_flags.get(id(p), False))
            # Deterministic identity preference: if any merged member has record_key, use it.
            if item.get("record_key") is None and p.record_key is not None:
                item["record_key"] = p.record_key
                item["_rep"] = p
            # if member joins a conflict identity context, keep flag
            if id(p) in conflict_member_ids:
                item["identity_conflict"] = True

    out: list[Item] = []
    for item in items:
        rep = item.pop("_rep")
        if item["identity_conflict"]:
            token = identity_token_bytes(
                record_key=item.get("record_key") or rep.record_key,
                raw_sha256_hex=rep.raw_sha256,
                span_start=rep.span_start,
                span_end=rep.span_end,
                conflict=True,
            )
            item["item_id"] = item_id_hex(rep.emitter_id, token, rep.canon_hash)
        else:
            # recompute in case record_key was adopted during merge (order-independent)
            token = identity_token_bytes(
                record_key=item.get("record_key"),
                raw_sha256_hex=rep.raw_sha256,
                span_start=rep.span_start,
                span_end=rep.span_end,
                conflict=False,
            )
            item["item_id"] = item_id_hex(rep.emitter_id, token, rep.canon_hash)
        item["retrieval_ids"] = sorted(item["retrieval_ids"])
        out.append(Item.model_validate(item))

    out.sort(key=lambda i: (i.item_id, i.emitter_id, i.canon_hash))
    return out
