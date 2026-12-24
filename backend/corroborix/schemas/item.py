from __future__ import annotations

from pydantic import Field

from .common import Span, StrictModel


class Item(StrictModel):
    item_id: str
    kind: str
    emitter_id: str
    origin_root_id: str
    source_group_id: str
    canon_hash: str
    masked_text: str
    retrieval_ids: list[str] = Field(min_length=1)
    span: Span | None = None
    role_flags: list[str] = Field(default_factory=list)
    removal_eligible: bool = False
    flip_eligible: bool = False
    masked_regions: int = 0
    collapse_basis: str = "NONE"
    identity_conflict: bool = False
    injection_suspected: bool = False
    possible_copy: bool = False
    record_key: str | None = None
    event_time: dict[str, object] | None = None
    collapsed_count: int = 1

    # raw_hmac must never be an Item field (spec 3.3).
