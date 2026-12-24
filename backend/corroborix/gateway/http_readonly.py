"""Read-only HTTP adapter for the T2 gateway contract (T6).

This adapter performs HTTP GET requests only. It never issues POST/PUT/PATCH/
DELETE requests, never follows redirects, never allows a locator to change the
configured origin, and keeps TLS certificate verification enabled. Optional
credential header values are resolved from an environment variable and are
never included in provenance, audit events, errors or reports.
"""

from __future__ import annotations

import os
import socket
import ssl
from dataclasses import dataclass
from typing import Any, Iterable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit, urlunsplit
from urllib.request import (
    HTTPHandler,
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from .gateway import (
    Clock,
    GatewayTargetError,
    PathContainmentError,
    ReadOnlyGateway,
)

USER_AGENT = "corroborix-readonly-gateway/0.0.1"
# The only gateway operation this adapter can serve with an HTTP GET.
HTTP_OPERATIONS = frozenset({"read_text"})


class HttpTimeoutError(GatewayTargetError):
    """Raised when a read-only HTTP request times out."""


class HttpUnavailableError(GatewayTargetError):
    """Raised when a read-only HTTP endpoint cannot be reached."""


class HttpStatusError(GatewayTargetError):
    """Raised when an HTTP endpoint returns a non-success status."""


class _NoRedirectHandler(HTTPRedirectHandler):
    """Refuse every redirect so a GET cannot be redirected off-origin."""

    def redirect_request(
        self,
        req: Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        del req, fp, code, msg, headers, newurl
        return None


@dataclass(frozen=True)
class _HttpTarget:
    url: str
    locator: str
    path: str


def _validate_plain_path(value: str, *, label: str) -> str:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError(f"{label} must be a non-empty path string")
    if any(ch in value for ch in ("\r", "\n", "\\", "#")) or value.startswith("//"):
        raise ValueError(f"{label} contains unsafe characters")
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
        raise ValueError(f"{label} must be a plain absolute path")
    if not parsed.path.startswith("/"):
        raise ValueError(f"{label} must start with '/'")
    decoded = unquote(parsed.path)
    if "\\" in decoded or any(part in {".", ".."} for part in decoded.split("/")):
        raise ValueError(f"{label} must not contain traversal segments")
    return parsed.path


class HttpReadOnlyGateway(ReadOnlyGateway):
    """Gateway that retrieves text via allowlisted HTTP GET requests only."""

    def __init__(
        self,
        base_url: str,
        *,
        allowed_paths: Iterable[str],
        locator_aliases: Mapping[str, str] | None = None,
        timeout_s: float = 5.0,
        max_response_bytes: int = 1_000_000,
        default_headers: Mapping[str, str] | None = None,
        credential_env: str | None = None,
        credential_header: str = "Authorization",
        credential_prefix: str = "Bearer ",
        allowed_operations: Any = None,
        clock: Clock | None = None,
        opener: Any | None = None,
        source_metadata: Mapping[str, Mapping[str, str | None]] | None = None,
    ) -> None:
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("base_url must be a non-empty string")
        parsed_base = urlsplit(base_url.strip())
        if parsed_base.scheme not in {"http", "https"}:
            raise ValueError("base_url must use http:// or https://")
        if not parsed_base.netloc:
            raise ValueError("base_url must include a host")
        if parsed_base.username is not None or parsed_base.password is not None:
            raise ValueError("base_url must not embed credentials")
        if "@" in parsed_base.netloc:
            raise ValueError("base_url must not embed credentials")
        if parsed_base.query or parsed_base.fragment:
            raise ValueError("base_url must not include a query string or fragment")
        if any(ch in base_url for ch in ("\r", "\n", "\x00")):
            raise ValueError("base_url contains control characters")

        prefix_path = parsed_base.path.rstrip("/")
        if prefix_path:
            _validate_plain_path(prefix_path, label="base_url path")

        paths = list(allowed_paths)
        if not paths:
            raise ValueError("at least one allowed HTTP path must be configured")
        normalized_paths = {
            _validate_plain_path(path, label="allowed path") for path in paths
        }

        aliases: dict[str, str] = {}
        for alias, target in (locator_aliases or {}).items():
            if not isinstance(alias, str) or not alias.strip():
                raise ValueError("locator alias must be a non-empty string")
            target_text = str(target).strip()
            _validate_plain_path(target_text, label="locator alias target")
            target_path = target_text.split("?", 1)[0]
            if target_path not in normalized_paths:
                raise ValueError("locator alias target must be in allowed_paths")
            if any(ch in target_text for ch in ("\r", "\n", "\x00")):
                raise ValueError("locator alias target contains control characters")
            aliases[alias] = target_text

        if timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        if max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")

        headers: dict[str, str] = {"User-Agent": USER_AGENT, "Accept": "*/*"}
        for name, value in (default_headers or {}).items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("header names must be non-empty strings")
            if any(ch in name for ch in ("\r", "\n", ":")):
                raise ValueError("invalid header name")
            if not isinstance(value, str) or any(ch in value for ch in ("\r", "\n")):
                raise ValueError("invalid header value")
            headers[name] = value

        credential_value: str | None = None
        if credential_env is not None:
            if not credential_env.strip():
                raise ValueError("credential_env must be a non-empty name")
            token = os.environ.get(credential_env)
            if token is None or not token.strip():
                raise ValueError(
                    f"credential environment variable {credential_env!r} is not set"
                )
            if any(ch in token for ch in ("\r", "\n", "\x00")):
                raise ValueError("credential value contains control characters")
            if any(ch in credential_header for ch in ("\r", "\n", ":")):
                raise ValueError("invalid credential header name")
            credential_value = f"{credential_prefix}{token}"

        if allowed_operations is None:
            requested = HTTP_OPERATIONS
        elif isinstance(allowed_operations, str):
            requested = {allowed_operations}
        else:
            requested = set(allowed_operations)
        # Configuration can narrow this set but never widen it.
        super().__init__(allowed_operations=HTTP_OPERATIONS & set(requested), clock=clock)
        self._origin = f"{parsed_base.scheme}://{parsed_base.netloc}"
        self._prefix_path = prefix_path
        self._allowed_paths = frozenset(normalized_paths)
        self._aliases = aliases
        self._timeout_s = float(timeout_s)
        self._max_response_bytes = int(max_response_bytes)
        self._headers = headers
        self._credential_header = credential_header
        self._credential_value = credential_value

        if opener is not None:
            self._opener = opener
        else:
            context = ssl.create_default_context()
            context.check_hostname = True
            context.verify_mode = ssl.CERT_REQUIRED
            self._opener = build_opener(
                ProxyHandler({}),
                HTTPHandler(),
                HTTPSHandler(context=context),
                _NoRedirectHandler(),
            )

        metadata: dict[str, dict[str, str | None]] = {}
        for locator, fields in (source_metadata or {}).items():
            _, target = self._resolve_locator(locator)
            metadata[target.locator] = {
                "source_id": fields.get("source_id"),
                "emitter_id": fields.get("emitter_id"),
                "lineage_id": fields.get("lineage_id"),
            }
        self._metadata = metadata

    @property
    def base_url(self) -> str:
        """Credential-free base URL for diagnostics and reports."""
        return f"{self._origin}{self._prefix_path}"

    @property
    def allowed_paths(self) -> tuple[str, ...]:
        return tuple(sorted(self._allowed_paths))

    def _resolve_locator(self, locator: str) -> tuple[str, _HttpTarget]:
        if not isinstance(locator, str) or not locator.strip():
            raise PathContainmentError("HTTP locator must be a non-empty string")
        if any(ch in locator for ch in ("\r", "\n", "\x00")):
            raise PathContainmentError("HTTP locator contains control characters")

        candidate = locator.strip()
        if candidate in self._aliases:
            candidate = self._aliases[candidate]

        if any(ch in candidate for ch in ("\r", "\n", "\x00", "\\")):
            raise PathContainmentError("HTTP locator contains unsafe characters")
        lowered = candidate.lower()
        if any(token in lowered for token in ("%2e", "%2f", "%5c", "%00")):
            raise PathContainmentError("encoded path separators are not allowed")

        parsed = urlsplit(candidate)
        if parsed.scheme or parsed.netloc:
            raise PathContainmentError(
                "HTTP locator must be relative to the configured origin"
            )
        if parsed.fragment:
            raise PathContainmentError("HTTP locator must not include a fragment")
        if not parsed.path.startswith("/") or parsed.path.startswith("//"):
            raise PathContainmentError("HTTP locator path must start with a single '/'")
        decoded_path = unquote(parsed.path)
        if "\\" in decoded_path or any(
            part in {".", ".."} for part in decoded_path.split("/")
        ):
            raise PathContainmentError("HTTP locator path traversal is not allowed")
        if parsed.path not in self._allowed_paths:
            raise PathContainmentError(
                "HTTP locator path is not in the configured get-only allowlist"
            )
        if any(ch in parsed.query for ch in ("\r", "\n", "\x00")):
            raise PathContainmentError("HTTP locator query contains control characters")

        normalized = urlunsplit(("", "", parsed.path, parsed.query, ""))
        full_url = (
            f"{self._origin}{self._prefix_path}{parsed.path}"
            + (f"?{parsed.query}" if parsed.query else "")
        )
        return normalized, _HttpTarget(
            url=full_url, locator=normalized, path=parsed.path
        )

    def _open_url(self, request: Request) -> Any:
        return self._opener.open(request, timeout=self._timeout_s)

    def _perform(self, operation: str, target: Any) -> tuple[str | None, Any, bytes]:
        if not isinstance(target, _HttpTarget):
            raise GatewayTargetError("invalid HTTP target")
        if operation != "read_text":
            raise GatewayTargetError(
                "HTTP read-only adapter supports only GET-backed read_text"
            )

        headers = dict(self._headers)
        if self._credential_value is not None:
            headers[self._credential_header] = self._credential_value
        request = Request(target.url, headers=headers, method="GET")
        if request.get_method() != "GET":
            # Defense in depth: this adapter must never send another method.
            raise GatewayTargetError("non-GET HTTP method blocked")

        response: Any = None
        try:
            response = self._open_url(request)
            status = getattr(response, "status", None)
            if status is None and hasattr(response, "getcode"):
                status = response.getcode()
            if status is not None and not (200 <= int(status) < 300):
                raise HttpStatusError(f"HTTP {int(status)} response")
            content_length = None
            try:
                content_length = response.headers.get("Content-Length")
            except AttributeError:
                content_length = None
            if content_length is not None:
                try:
                    declared = int(content_length)
                except (TypeError, ValueError):
                    declared = None
                if declared is not None and declared > self._max_response_bytes:
                    raise GatewayTargetError(
                        "HTTP response exceeds configured maximum size"
                    )
            raw = response.read(self._max_response_bytes + 1)
            if not isinstance(raw, (bytes, bytearray)):
                raise GatewayTargetError("HTTP response body must be bytes")
            raw_bytes = bytes(raw)
            if len(raw_bytes) > self._max_response_bytes:
                raise GatewayTargetError(
                    "HTTP response exceeds configured maximum size"
                )
        except GatewayTargetError:
            raise
        except HTTPError as exc:
            code = int(exc.code)
            try:
                exc.close()
            except Exception:
                pass
            if 300 <= code < 400:
                raise HttpStatusError(
                    f"HTTP {code} redirect refused; redirects are not followed"
                ) from None
            raise HttpStatusError(f"HTTP {code} error response") from None
        except URLError as exc:
            reason = exc.reason
            if isinstance(reason, (TimeoutError, socket.timeout)) or (
                "timed out" in str(reason).lower()
            ):
                raise HttpTimeoutError("HTTP read-only request timed out") from None
            if isinstance(reason, ssl.SSLError):
                raise HttpUnavailableError(
                    "HTTP read-only TLS verification or connection failed"
                ) from None
            raise HttpUnavailableError(
                f"HTTP read-only endpoint unavailable ({type(reason).__name__})"
            ) from None
        except (TimeoutError, socket.timeout):
            raise HttpTimeoutError("HTTP read-only request timed out") from None
        except ssl.SSLError:
            raise HttpUnavailableError(
                "HTTP read-only TLS verification or connection failed"
            ) from None
        except OSError:
            raise HttpUnavailableError("HTTP read-only request failed") from None
        finally:
            if response is not None:
                close = getattr(response, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:
                        pass

        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raise GatewayTargetError("HTTP response body is not valid UTF-8 text") from None
        # Content stays in memory and is never persisted back to the endpoint.
        return text, None, raw_bytes

    def _metadata_for(self, normalized_locator: str) -> Mapping[str, str | None]:
        return self._metadata.get(normalized_locator, {})


__all__ = [
    "HttpReadOnlyGateway",
    "HttpStatusError",
    "HttpTimeoutError",
    "HttpUnavailableError",
]
