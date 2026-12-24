from __future__ import annotations

import hashlib
import hmac
import unicodedata


def enc_bytes(value: bytes) -> bytes:
    return len(value).to_bytes(4, "big") + value


def enc_text(value: str) -> bytes:
    return enc_bytes(value.encode("utf-8"))


def enc_u64(value: int) -> bytes:
    if value < 0 or value >= 2**64:
        raise ValueError("u64 out of range")
    return int(value).to_bytes(8, "big", signed=False)


def normalize_masked_text(text: str) -> str:
    # NFC, LF line endings, trailing-whitespace trim (per line).
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip(" \t") for line in normalized.split("\n")]
    # trailing-whitespace trim across the whole normalized text (spec 3.3)
    return "\n".join(lines).rstrip(" \t\n")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canon_hash_hex(normalized_masked_text: str) -> str:
    return sha256_hex(enc_bytes(normalized_masked_text.encode("utf-8")))


def raw_hmac_hex(key: bytes, normalized_unmasked_text: str) -> str:
    return hmac.new(key, enc_bytes(normalized_unmasked_text.encode("utf-8")), hashlib.sha256).hexdigest()


def retrieval_id_hex(source_id: str, locator: str, raw_sha256_hex: str) -> str:
    # raw_sha256 is UTF-8 hexadecimal in canonical serialization/storage.
    return sha256_hex(enc_text(source_id) + enc_text(locator) + enc_text(raw_sha256_hex))


def identity_token_bytes(*, record_key: str | None, raw_sha256_hex: str, span_start: int, span_end: int, conflict: bool) -> bytes:
    if conflict:
        if record_key is None:
            raise ValueError("conflict identity token requires record_key")
        return enc_text(record_key) + enc_text(raw_sha256_hex) + enc_u64(span_start) + enc_u64(span_end)
    if record_key is not None:
        return enc_text(record_key)
    return enc_text(raw_sha256_hex) + enc_u64(span_start) + enc_u64(span_end)


def item_id_hex(emitter_id: str, identity_token: bytes, canon_hash: str) -> str:
    return sha256_hex(enc_text(emitter_id) + enc_bytes(identity_token) + enc_text(canon_hash))
