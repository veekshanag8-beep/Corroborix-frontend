from __future__ import annotations

from enum import StrEnum


class Purpose(StrEnum):
    TRIAGE = "TRIAGE"
    DISCOVER = "DISCOVER"
    CONFIRM = "CONFIRM"


class CollapseBasis(StrEnum):
    NONE = "NONE"
    REFETCH_IDENTICAL = "REFETCH_IDENTICAL"
    RECORD_KEY_EQUAL = "RECORD_KEY_EQUAL"
