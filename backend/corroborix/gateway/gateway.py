"""Read-only gateway primitives for Corroborix T2.

The gateway is the only application component intended to touch investigated
source material. It exposes read-only operations only: ``list``, ``stat`` and
``read_text``. It never opens source paths for writing, never executes commands
or shell strings, and never interprets retrieved content as instructions.
"""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping

from corroborix.schemas.enums import Purpose

# Deliberately small and closed. Any operation outside this set is fail-closed
# and treated as a blocked write-class request.
READ_ONLY_OPERATIONS = frozenset({"list", "stat", "read_text"})

Clock = Callable[[], datetime]


class GatewayError(Exception):
    """Base class for gateway failures."""


class WriteBlocked(GatewayError):
    """Raised when a caller requests any non-read or write-class operation."""


class OperationNotAllowed(GatewayError):
    """Raised when a read operation is not in the configured allowlist."""


class PathContainmentError(GatewayError):
    """Raised when a locator is unsafe or escapes the bundle root."""


class GatewayTargetError(GatewayError):
    """Raised when a contained target cannot be listed, stated or read."""


@dataclass(frozen=True)
class RetrievalProvenance:
    """In-memory provenance for one successful read-only retrieval.

    ``raw_sha256`` is SHA-256 over the exact UTF-8 bytes read for ``read_text``
    or over the canonical JSON representation of the result for ``list`` and
    ``stat``. Returned content stays in memory and is never written back to the
    source bundle by the gateway.
    """

    source_id: str
    locator: str
    operation: str
    purpose: str
    retrieved_at: str
    raw_sha256: str
    emitter_id: str | None = None
    lineage_id: str | None = None
    read_only_verified: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class GatewayResult:
    """One gateway result: provenance plus in-memory data/content."""

    provenance: RetrievalProvenance
    content: str | None = None
    data: Any = None


class ReadOnlyGateway(ABC):
    """Base class enforcing the closed read-only operation policy.

    Subclasses provide locator resolution, read-only execution and optional
    source metadata. The base class owns allowlist enforcement, blocked-write
    auditing, deterministic timestamps and provenance construction.
    """

    def __init__(
        self,
        allowed_operations: Iterable[str] | None = None,
        *,
        clock: Clock | None = None,
    ) -> None:
        requested = READ_ONLY_OPERATIONS if allowed_operations is None else allowed_operations
        if isinstance(requested, str):
            requested = [requested]
        # Never allow a write-class verb even if a caller/config tries to list it.
        self._allowlist = frozenset(op for op in requested if op in READ_ONLY_OPERATIONS)
        self._clock = clock
        self._audit: list[dict[str, Any]] = []

    @property
    def allowlist(self) -> tuple[str, ...]:
        """The effective read-only operation allowlist, sorted."""
        return tuple(sorted(self._allowlist))

    @property
    def audit_events(self) -> tuple[dict[str, Any], ...]:
        """Copies of in-memory audit events, in occurrence order."""
        return tuple(dict(event) for event in self._audit)

    def _now(self) -> str:
        current = self._clock() if self._clock is not None else datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        else:
            current = current.astimezone(timezone.utc)
        return current.strftime("%Y-%m-%dT%H:%M:%SZ")

    def _record(self, event: str, **fields: Any) -> None:
        payload: dict[str, Any] = {"event": event, "recorded_at": self._now()}
        payload.update(fields)
        self._audit.append(payload)

    def call(
        self,
        operation: str,
        locator: str,
        *,
        source_id: str | None = None,
        purpose: Purpose | str = Purpose.TRIAGE,
        emitter_id: str | None = None,
        lineage_id: str | None = None,
    ) -> GatewayResult:
        """Perform one allowlisted read-only operation.

        Content is returned in memory only. Non-read operations are blocked and
        logged as ``WRITE_ATTEMPT_BLOCKED``; read operations omitted from the
        allowlist are blocked and logged as ``OPERATION_NOT_ALLOWED``.
        """

        op = operation.strip() if isinstance(operation, str) else str(operation)
        if op not in READ_ONLY_OPERATIONS:
            self._record(
                "WRITE_ATTEMPT_BLOCKED",
                operation=op,
                locator=locator if isinstance(locator, str) else str(locator),
                reason="operation_is_not_read_only",
            )
            raise WriteBlocked(
                f"operation {op!r} is not a read-only gateway operation and was blocked"
            )
        if op not in self._allowlist:
            self._record(
                "OPERATION_NOT_ALLOWED",
                operation=op,
                locator=locator if isinstance(locator, str) else str(locator),
                reason="operation_not_in_allowlist",
            )
            raise OperationNotAllowed(f"operation {op!r} is not allowlisted")

        try:
            purpose_value = Purpose(purpose).value
        except ValueError as exc:
            raise ValueError(f"unsupported purpose {purpose!r}") from exc

        try:
            normalized_locator, target = self._resolve_locator(locator)
        except PathContainmentError as exc:
            self._record(
                "PATH_REJECTED",
                operation=op,
                locator=locator if isinstance(locator, str) else str(locator),
                reason=str(exc),
            )
            raise

        try:
            content, data, digest_payload = self._perform(op, target)
        except GatewayTargetError as exc:
            self._record(
                "TARGET_ERROR",
                operation=op,
                locator=normalized_locator,
                reason=str(exc),
            )
            raise

        metadata = self._metadata_for(normalized_locator)
        resolved_source_id = source_id if source_id is not None else metadata.get("source_id")
        if not resolved_source_id:
            resolved_source_id = "unmapped-source"
        resolved_emitter_id = (
            emitter_id if emitter_id is not None else metadata.get("emitter_id")
        )
        resolved_lineage_id = (
            lineage_id if lineage_id is not None else metadata.get("lineage_id")
        )
        retrieved_at = self._now()
        raw_sha256 = hashlib.sha256(digest_payload).hexdigest()
        provenance = RetrievalProvenance(
            source_id=resolved_source_id,
            locator=normalized_locator,
            operation=op,
            purpose=purpose_value,
            retrieved_at=retrieved_at,
            raw_sha256=raw_sha256,
            emitter_id=resolved_emitter_id,
            lineage_id=resolved_lineage_id,
            read_only_verified=True,
        )
        self._record(
            "TOOL_CALL",
            operation=op,
            locator=normalized_locator,
            source_id=resolved_source_id,
            purpose=purpose_value,
            retrieved_at=retrieved_at,
            raw_sha256=raw_sha256,
            emitter_id=resolved_emitter_id,
            lineage_id=resolved_lineage_id,
            read_only_verified=True,
        )
        return GatewayResult(provenance=provenance, content=content, data=data)

    @abstractmethod
    def _resolve_locator(self, locator: str) -> tuple[str, Any]:
        """Return ``(normalized_locator, target)`` or raise.

        File-backed adapters use a contained ``Path`` target; read-only HTTP
        adapters use an opaque HTTP target resolved from configured locators.
        """

    @abstractmethod
    def _perform(self, operation: str, target: Any) -> tuple[str | None, Any, bytes]:
        """Perform a read-only operation and return content, data and digest bytes."""

    @abstractmethod
    def _metadata_for(self, normalized_locator: str) -> Mapping[str, str | None]:
        """Return available emitter/lineage metadata for a normalized locator."""


def canonical_json_bytes(value: Any) -> bytes:
    """Canonical JSON bytes used as the deterministic digest payload."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
