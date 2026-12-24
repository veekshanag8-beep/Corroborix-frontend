"""Demo-only fault control helpers for the local T6 demo service.

These calls modify only the demo service's own scenario state. They are not
part of the read-only gateway and are never used to investigate a system.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class DemoControlError(RuntimeError):
    """Raised when the demo-only control endpoint cannot be reached safely."""


def _validate_base_url(base_url: str) -> str:
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("demo base_url must be a non-empty string")
    candidate = base_url.strip().rstrip("/")
    parsed = urlsplit(candidate)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("demo base_url must be an http:// or https:// URL")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError("demo base_url must not embed credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("demo base_url must not include a query or fragment")
    return candidate


def trigger_demo_fault(
    base_url: str,
    scenario: str,
    *,
    enabled: bool = True,
    timeout_s: float = 3.0,
) -> dict[str, Any]:
    """Toggle one configured demo-only fault scenario on the demo app."""
    root = _validate_base_url(base_url)
    if not isinstance(scenario, str) or not scenario.strip():
        raise ValueError("scenario name must be a non-empty string")
    if any(ch.isspace() for ch in scenario) or "/" in scenario or "\\" in scenario:
        raise ValueError("scenario name must not contain whitespace or path separators")
    if timeout_s <= 0:
        raise ValueError("timeout_s must be positive")

    url = f"{root}/_demo/faults/{quote(scenario.strip(), safe='')}"
    body = json.dumps({"enabled": bool(enabled)}).encode("utf-8")
    request = Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=float(timeout_s)) as response:
            status = getattr(response, "status", response.getcode())
            if not (200 <= int(status) < 300):
                raise DemoControlError(f"demo control endpoint returned HTTP {status}")
            raw = response.read(1_000_000)
    except HTTPError as exc:
        code = int(exc.code)
        exc.close()
        message = "demo control endpoint rejected the request"
        if code == 404:
            message = "unknown demo fault scenario or endpoint"
        raise DemoControlError(f"{message} (HTTP {code})") from None
    except (URLError, TimeoutError, OSError) as exc:
        raise DemoControlError(
            "demo control endpoint is unavailable "
            f"({type(exc).__name__})"
        ) from None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DemoControlError("demo control response was not valid JSON") from exc
    if not isinstance(payload, dict):
        raise DemoControlError("demo control response root must be a JSON object")
    return payload


__all__ = ["DemoControlError", "trigger_demo_fault"]
