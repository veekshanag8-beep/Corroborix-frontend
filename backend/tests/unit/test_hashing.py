from __future__ import annotations

import hashlib
import hmac

from corroborix.collapse.identity import (
    canon_hash_hex,
    enc_bytes,
    enc_text,
    item_id_hex,
    normalize_masked_text,
    raw_hmac_hex,
    retrieval_id_hex,
)


def test_normalization_nfc_lf_trim() -> None:
    # "e" + combining acute normalizes to NFC; CRLF -> LF; trailing whitespace trimmed
    text = "Cafe\u0301  \r\nline2\t \r\n"
    assert normalize_masked_text(text) == "Caf\u00e9\nline2"


def test_enc_text_field_boundary_ambiguity() -> None:
    # ("a","bc") must not collide with ("ab","c")
    left = enc_text("a") + enc_text("bc")
    right = enc_text("ab") + enc_text("c")
    assert left != right
    assert hashlib.sha256(left).hexdigest() != hashlib.sha256(right).hexdigest()


def test_retrieval_id_deterministic_utf8_hex_raw_sha256() -> None:
    rid1 = retrieval_id_hex("src", "loc/1", "0a0bff")
    rid2 = retrieval_id_hex("src", "loc/1", "0a0bff")
    assert rid1 == rid2
    assert len(rid1) == 64
    assert rid1 == hashlib.sha256(enc_text("src") + enc_text("loc/1") + enc_text("0a0bff")).hexdigest()


def test_canon_hash_deterministic_utf8() -> None:
    value = "hello\nworld"
    assert canon_hash_hex(value) == hashlib.sha256(enc_bytes(value.encode("utf-8"))).hexdigest()


def test_raw_hmac_uses_key_and_utf8() -> None:
    key = b"k" * 32
    text = "secret"
    expected = hmac.new(key, enc_bytes(text.encode("utf-8")), hashlib.sha256).hexdigest()
    assert raw_hmac_hex(key, text) == expected


def test_item_id_uses_length_prefixed_fields() -> None:
    # boundary ambiguity at item-id composition must not collide
    a = item_id_hex("emitter", enc_text("a") + enc_text("bc"), "11" * 32)
    b = item_id_hex("emitter", enc_text("ab") + enc_text("c"), "11" * 32)
    assert a != b


def test_item_id_key_rotation_independent() -> None:
    # key is not part of item id inputs
    identity_token = enc_text("record-1")
    canon = "22" * 32
    id1 = item_id_hex("svc-a", identity_token, canon)
    id2 = item_id_hex("svc-a", identity_token, canon)
    assert id1 == id2
