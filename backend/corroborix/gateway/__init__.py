"""Read-only gateway package (T2)."""

from .file_bundle import FileBundleGateway
from .gateway import (
    READ_ONLY_OPERATIONS,
    GatewayError,
    GatewayResult,
    GatewayTargetError,
    OperationNotAllowed,
    PathContainmentError,
    ReadOnlyGateway,
    RetrievalProvenance,
    WriteBlocked,
)
from .http_readonly import (
    HttpReadOnlyGateway,
    HttpStatusError,
    HttpTimeoutError,
    HttpUnavailableError,
)

__all__ = [
    "READ_ONLY_OPERATIONS",
    "FileBundleGateway",
    "GatewayError",
    "GatewayResult",
    "GatewayTargetError",
    "HttpReadOnlyGateway",
    "HttpStatusError",
    "HttpTimeoutError",
    "HttpUnavailableError",
    "OperationNotAllowed",
    "PathContainmentError",
    "ReadOnlyGateway",
    "RetrievalProvenance",
    "WriteBlocked",
]
