from __future__ import annotations

import hashlib
import json
import socket
from datetime import datetime, timezone
from typing import Any
from urllib.error import URLError

import pytest

from corroborix.gateway import (
    GatewayTargetError,
    HttpReadOnlyGateway,
    HttpStatusError,
    HttpTimeoutError,
    HttpUnavailableError,
    OperationNotAllowed,
    PathContainmentError,
    WriteBlocked,
)

from live_helpers import MockHttpServer, MockResponse


# Mocked: HTTP/Prometheus responses are fabricated locally; no real Prometheus.
pytestmark = pytest.mark.mocked_http

def _fixed_clock() -> datetime:
    return datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_get_only_success_preserves_provenance_and_audit() -> None:
    def responder(method: str, path: str, query: Any, headers: Any) -> MockResponse:
        del method, path, query, headers
        return MockResponse(status=200, body="hello world")

    with MockHttpServer(responder) as server:
        gateway = HttpReadOnlyGateway(
            server.base_url,
            allowed_paths=["/data"],
            timeout_s=1.0,
            clock=_fixed_clock,
        )
        result = gateway.call(
            "read_text",
            "/data",
            source_id="demo-source",
            purpose="TRIAGE",
            emitter_id="demo-emitter",
            lineage_id="demo-lineage",
        )
        assert result.content == "hello world"
        provenance = result.provenance
        assert provenance.source_id == "demo-source"
        assert provenance.locator == "/data"
        assert provenance.operation == "read_text"
        assert provenance.purpose == "TRIAGE"
        assert provenance.retrieved_at == "2026-12-23T12:00:00Z"
        assert provenance.raw_sha256 == hashlib.sha256(b"hello world").hexdigest()
        assert provenance.emitter_id == "demo-emitter"
        assert provenance.lineage_id == "demo-lineage"
        assert provenance.read_only_verified is True
        assert [request["method"] for request in server.requests] == ["GET"]
        events = gateway.audit_events
        assert [event["event"] for event in events] == ["TOOL_CALL"]
        assert events[0]["read_only_verified"] is True
        assert events[0]["raw_sha256"] == provenance.raw_sha256
        assert results_match_events(result, events)


def results_match_events(result: Any, events: tuple[dict[str, Any], ...]) -> bool:
    provenance = result.provenance
    return any(
        event.get("event") == "TOOL_CALL"
        and event.get("locator") == provenance.locator
        and event.get("raw_sha256") == provenance.raw_sha256
        and event.get("retrieved_at") == provenance.retrieved_at
        for event in events
    )


def test_non_read_operations_blocked_before_any_http_request() -> None:
    with MockHttpServer(lambda *args: MockResponse(status=200, body="never")) as server:
        gateway = HttpReadOnlyGateway(
            server.base_url,
            allowed_paths=["/data"],
            clock=_fixed_clock,
        )
        with pytest.raises(WriteBlocked):
            gateway.call("write_text", "/data")
        with pytest.raises(WriteBlocked):
            gateway.call("delete", "/data")
        with pytest.raises(OperationNotAllowed):
            gateway.call("list", "/data")
        assert server.requests == []
        kinds = [event["event"] for event in gateway.audit_events]
        assert kinds == [
            "WRITE_ATTEMPT_BLOCKED",
            "WRITE_ATTEMPT_BLOCKED",
            "OPERATION_NOT_ALLOWED",
        ]
        for event in gateway.audit_events:
            assert event["read_only_verified"] if "read_only_verified" in event else True


@pytest.mark.parametrize(
    "locator",
    [
        "http://127.0.0.1/other",
        "//127.0.0.1/data",
        "/../secret",
        "/%2e%2e/secret",
        "/not-allowlisted",
        "data",
        "/data#fragment",
        "/data\\evil",
        "/data\r\nX-Injected: yes",
    ],
)
def test_rejects_unsafe_or_non_allowlisted_locators(locator: str) -> None:
    with MockHttpServer(lambda *args: MockResponse(status=200, body="never")) as server:
        gateway = HttpReadOnlyGateway(
            server.base_url,
            allowed_paths=["/data"],
            clock=_fixed_clock,
        )
        with pytest.raises(PathContainmentError):
            gateway.call("read_text", locator)
        assert server.requests == []
        assert gateway.audit_events[-1]["event"] == "PATH_REJECTED"


def test_redirect_is_refused_and_never_followed() -> None:
    def responder(method: str, path: str, query: Any, headers: Any) -> MockResponse:
        del method, query, headers
        if path == "/start":
            return MockResponse(status=302, body="", headers={"Location": "/data"})
        if path == "/data":
            return MockResponse(status=200, body="should not be fetched")
        return MockResponse(status=404, body="missing")

    with MockHttpServer(responder) as server:
        gateway = HttpReadOnlyGateway(
            server.base_url,
            allowed_paths=["/start", "/data"],
            timeout_s=1.0,
            clock=_fixed_clock,
        )
        with pytest.raises(HttpStatusError):
            gateway.call("read_text", "/start")
        assert [request["path"] for request in server.requests] == ["/start"]
        assert gateway.audit_events[-1]["event"] == "TARGET_ERROR"


def test_timeout_and_unavailable_are_mapped_to_gateway_errors() -> None:
    def slow_responder(method: str, path: str, query: Any, headers: Any) -> MockResponse:
        del method, path, query, headers
        return MockResponse(status=200, body="slow", delay_s=0.4)

    with MockHttpServer(slow_responder) as server:
        gateway = HttpReadOnlyGateway(
            server.base_url,
            allowed_paths=["/slow"],
            timeout_s=0.05,
            clock=_fixed_clock,
        )
        with pytest.raises(HttpTimeoutError):
            gateway.call("read_text", "/slow")
        assert gateway.audit_events[-1]["event"] == "TARGET_ERROR"

    dead_url = f"http://127.0.0.1:{_free_port()}"
    unavailable = HttpReadOnlyGateway(
        dead_url,
        allowed_paths=["/data"],
        # Windows retries a refused loopback connect for about 2 s before
        # reporting it, so a shorter timeout is a genuine timeout there.
        timeout_s=10.0,
        clock=_fixed_clock,
    )
    with pytest.raises(HttpUnavailableError):
        unavailable.call("read_text", "/data")
    assert unavailable.audit_events[-1]["event"] == "TARGET_ERROR"


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (URLError(ConnectionRefusedError()), HttpUnavailableError),
        (URLError(TimeoutError()), HttpTimeoutError),
        (TimeoutError(), HttpTimeoutError),
        (ConnectionResetError(), HttpUnavailableError),
    ],
)
def test_transport_errors_are_classified_on_every_platform(
    failure: Exception, expected: type[Exception]
) -> None:
    class FailingOpener:
        def open(self, request: Any, timeout: float) -> Any:
            raise failure

    gateway = HttpReadOnlyGateway(
        "http://127.0.0.1:1", allowed_paths=["/data"], opener=FailingOpener()
    )
    with pytest.raises(expected):
        gateway.call("read_text", "/data")
    assert gateway.audit_events[-1]["event"] == "TARGET_ERROR"


def test_credentials_are_sent_but_never_leaked_in_provenance_or_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = "unit-secret-token-do-not-leak"
    monkeypatch.setenv("CORROBORIX_UNIT_TOKEN", token)

    def responder(method: str, path: str, query: Any, headers: Any) -> MockResponse:
        del method, query, headers
        if path == "/ok":
            return MockResponse(status=200, body="authorized")
        return MockResponse(status=503, body="unavailable")

    with MockHttpServer(responder) as server:
        gateway = HttpReadOnlyGateway(
            server.base_url,
            allowed_paths=["/ok", "/down"],
            credential_env="CORROBORIX_UNIT_TOKEN",
            clock=_fixed_clock,
        )
        assert token not in gateway.base_url
        result = gateway.call(
            "read_text", "/ok", source_id="demo", purpose="TRIAGE"
        )
        assert result.content == "authorized"
        assert server.requests[-1]["headers"]["authorization"] == f"Bearer {token}"
        assert token not in json.dumps(result.provenance.to_dict())
        assert token not in json.dumps(gateway.audit_events)

        with pytest.raises(HttpStatusError) as excinfo:
            gateway.call("read_text", "/down", source_id="demo", purpose="TRIAGE")
        assert token not in str(excinfo.value)
        assert token not in json.dumps(gateway.audit_events)

    monkeypatch.delenv("CORROBORIX_UNIT_TOKEN", raising=False)
    with pytest.raises(ValueError) as missing:
        HttpReadOnlyGateway(
            "http://127.0.0.1:1",
            allowed_paths=["/ok"],
            credential_env="CORROBORIX_UNIT_TOKEN",
        )
    assert "CORROBORIX_UNIT_TOKEN" in str(missing.value)


def test_oversized_response_is_rejected() -> None:
    def responder(method: str, path: str, query: Any, headers: Any) -> MockResponse:
        del method, path, query, headers
        return MockResponse(status=200, body="x" * 100)

    with MockHttpServer(responder) as server:
        gateway = HttpReadOnlyGateway(
            server.base_url,
            allowed_paths=["/large"],
            max_response_bytes=32,
            clock=_fixed_clock,
        )
        with pytest.raises(GatewayTargetError):
            gateway.call("read_text", "/large")
        assert gateway.audit_events[-1]["event"] == "TARGET_ERROR"


def test_non_utf8_response_is_rejected_as_target_error() -> None:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading

    class BinaryHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            del format, args

        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"\xff\xfe")

    server = ThreadingHTTPServer(("127.0.0.1", 0), BinaryHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        gateway = HttpReadOnlyGateway(
            f"http://{host}:{port}",
            allowed_paths=["/binary"],
            max_response_bytes=512,
            clock=_fixed_clock,
        )
        with pytest.raises(GatewayTargetError):
            gateway.call("read_text", "/binary")
        assert gateway.audit_events[-1]["event"] == "TARGET_ERROR"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)
