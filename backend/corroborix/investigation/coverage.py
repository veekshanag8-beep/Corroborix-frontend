"""Temporal completeness of change history.

A successful, well-formed response proves retrieval only. Saying that no change
occurred also needs the source to state what its history covers:

    "coverage": {"complete": true, "start": <time>, "end": <time>,
                 "components": ["name", ...]}   # or ["*"]

This is a source assertion that Corroborix validates for consistency but cannot
independently verify.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

PREFIX = "Change history completeness is not established"


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


@dataclass(frozen=True)
class ChangeCoverage:
    start: datetime | None = None
    end: datetime | None = None
    components: frozenset[str] = frozenset()
    problem: str | None = None

    def gap(self, first: datetime, window_s: float, relevant: Iterable[str]) -> str | None:
        """Why this history cannot show absence in the window, if it cannot."""

        if self.problem is not None:
            return self.problem
        assert self.start is not None and self.end is not None
        if self.start > first - timedelta(seconds=window_s):
            return f"coverage does not reach back {window_s:g}s before first detection"
        if self.end < first:
            return "coverage ends before first detection"
        uncovered = sorted(set(relevant) - self.components)
        if "*" not in self.components and uncovered:
            return "coverage does not include component(s) " + ", ".join(uncovered)
        return None

    def describe(self) -> str:
        assert self.start is not None and self.end is not None
        return f"{self.start.isoformat()} to {self.end.isoformat()}"


def read_change_coverage(content: str) -> ChangeCoverage:
    """Validate the coverage statement of a change-history response."""

    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        return ChangeCoverage(problem="the response is not valid JSON")
    coverage = payload.get("coverage") if isinstance(payload, dict) else None
    if not isinstance(coverage, dict):
        return ChangeCoverage(problem="the source provides no coverage metadata")
    if coverage.get("complete") is not True:
        return ChangeCoverage(problem="the source does not declare the history complete")
    start, end = _time(coverage.get("start")), _time(coverage.get("end"))
    if start is None or end is None or start > end:
        return ChangeCoverage(problem="coverage start/end are missing or invalid")
    components = coverage.get("components")
    if (
        not isinstance(components, list)
        or not components
        or not all(isinstance(item, str) and item.strip() for item in components)
    ):
        return ChangeCoverage(problem="coverage components are missing or invalid")
    for record in payload.get("changes") or []:
        stamp = _time(record.get("timestamp")) if isinstance(record, dict) else None
        if stamp is not None and not start <= stamp <= end:
            return ChangeCoverage(problem="a change record falls outside the declared coverage")
    return ChangeCoverage(start, end, frozenset(item.strip() for item in components))
