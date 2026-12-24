from __future__ import annotations

import re
from typing import Any

MASK_TOKEN_FMT = "[MASK:{cls}]"


def _is_probable_secret(value: str, entropy_threshold: float) -> bool:
    # Heuristic [H]: high-entropy long token-like strings.
    if len(value) < 20:
        return False
    if " " in value:
        return False
    classes = sum([
        any(c.islower() for c in value),
        any(c.isupper() for c in value),
        any(c.isdigit() for c in value),
        any(not c.isalnum() for c in value),
    ])
    # simple Shannon-ish proxy: variety and length
    unique = len(set(value))
    return classes >= 2 and unique >= max(10, int(len(value) * 0.45)) and (unique >= entropy_threshold * 3)


def mask_text(text: str, *, patterns: list[str] | None = None, entropy_threshold: float = 4.5) -> tuple[str, int]:
    """Deterministically mask configured patterns and entropy-heuristic tokens.

    Placeholders are [MASK:<class>] with no per-secret ordinal/hash.
    Returns (masked_text, masked_regions).
    """
    patterns = patterns or []
    masked = text
    masked_regions = 0

    # Configured patterns first (deterministic order).
    for idx, pat in enumerate(patterns):
        cls = f"pattern_{idx + 1}" if not pat.startswith("(?P<class>") else "pattern"
        # Allow named class via (?P<maskclass>...)
        m = re.search(r"\(\?P<maskclass>([^)]+)\)", pat)
        class_name = m.group(1) if m else cls
        regex = re.compile(pat)
        def _repl(_match: re.Match[str], _class_name: str = class_name) -> str:
            nonlocal masked_regions
            masked_regions += 1
            return MASK_TOKEN_FMT.format(cls=_class_name)
        masked, n = regex.subn(_repl, masked)
        # subn count already tracked by replacements; but replacement increments too; adjust
        # We incremented inside replacement, so no-op.

    # Entropy heuristic [H] for token-like secrets.
    def _entropy_repl(match: re.Match[str]) -> str:
        nonlocal masked_regions
        token = match.group(0)
        if _is_probable_secret(token, entropy_threshold):
            masked_regions += 1
            return MASK_TOKEN_FMT.format(cls="entropy")
        return token

    masked = re.sub(r"[A-Za-z0-9_\-=/+]{20,}", _entropy_repl, masked)
    return masked, masked_regions


def build_prompt_payload(masked_text: str, *, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build a safe prompt payload containing only masked text + safe metadata.

    Never includes raw_text, raw_hmac, or key material.
    """
    payload: dict[str, Any] = {"masked_text": masked_text}
    if metadata:
        # shallow copy; caller must not pass secrets
        for k, v in metadata.items():
            if k in {"raw_text", "raw_hmac", "key_bytes", "key"}:
                continue
            payload[k] = v
    return payload
