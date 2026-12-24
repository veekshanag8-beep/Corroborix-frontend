"""Export allowlist/sanitizer (M1).

M1 provides only this allowlist module (no package generator/UI).
It prevents leakage of key material, raw_hmac, and unmasked source text.
"""

from __future__ import annotations

from typing import Any

# Fields that must never be exported/logged/prompted.
FORBIDDEN_KEYS = {
    "raw_hmac",
    "key_bytes",
    "key",
    "raw_text",
    "unmasked_text",
    "secret",
    "password",
}


def _is_forbidden_key(key: str) -> bool:
    k = key.lower()
    if k in FORBIDDEN_KEYS:
        return True
    # conservative: any key containing raw_hmac or key_bytes
    if "raw_hmac" in k or "key_bytes" in k:
        return True
    # do not export private key material fields
    if k == "key" or k.endswith("_key_bytes"):
        return True
    return False


def sanitize_for_export(value: Any, *, allowlist: list[str] | None = None) -> Any:
    """Return a sanitized copy safe for M1-owned export/log/prompt payload surfaces.

    - Drops forbidden keys (raw_hmac, key_bytes/raw key material, raw_text/unmasked_text).
    - If allowlist is provided, only keeps dict keys in allowlist (and still drops forbidden).
    - Recurses through dict/list/tuple structures.
    """
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            ks = str(k)
            if _is_forbidden_key(ks):
                continue
            if allowlist is not None and ks not in allowlist:
                continue
            out[ks] = sanitize_for_export(v, allowlist=None)
        return out
    if isinstance(value, list):
        return [sanitize_for_export(v, allowlist=None) for v in value]
    if isinstance(value, tuple):
        return [sanitize_for_export(v, allowlist=None) for v in value]
    # primitives / other objects: return as-is (caller should pass JSON-safe structures)
    return value
