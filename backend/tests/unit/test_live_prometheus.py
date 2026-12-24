from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

import pytest

from corroborix.config.live_schema import LiveMetricQueryConfig
from corroborix.gateway import (
    GatewayTargetError,
    HttpTimeoutError,
    HttpUnavailableError,
    PathContainmentError,
    ReadOnlyGateway,
)
from corroborix.live.prometheus import PrometheusQueryClient

Handler = Callable[[str], str]


# Mocked: HTTP/Prometheus responses are fabricated locally; no real Prometheus.
pytestmark = pytest.mark.mocked_http

class FakeGateway(ReadOnlyGateway):
    def __init__(self, handler: Handler, *, clock: Any = None) -> None:
        super().__init__(allowed_operations=["read_text"], clock=clock)
        self.handler = handler
        self.calls: list[tuple[str, str]] = []

    def _resolve_locator(self, locator: str) -> tuple[str, Any]:
        if not locator.startswith("/") or ".." in locator:
            raise PathContainmentError("unsafe locator")
        return locator, locator

    def _perform(self, operation: str, target: Any) -> tuple[str, None, bytes]:
        self.calls.append((operation, target))
        outcome = self.handler(target)
        return outcome, None, outcome.encode("utf-8")

    def _metadata_for(self, normalized_locator: str) -> dict[str, Any]:
        del normalized_locator
        return {}


def _fixed_clock() -> datetime:
    return datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc)


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )


METRIC = LiveMetricQueryConfig(
    metric="db_connection_pool_utilization",
    query="corroborix_demo_db_connection_pool_utilization",
    component_label="component",
    unit="ratio",
    kind="gauge",
    description="Pool utilization.",
)


def _query(
    gateway: ReadOnlyGateway,
    *,
    source_id: str = "unit-prom",
    metric: LiveMetricQueryConfig = METRIC,
) -> Any:
    clock = _fixed_clock()
    end = clock.timestamp()
    start = end - 20.0
    client = PrometheusQueryClient(
        gateway,
        query_path="/api/v1/query_range",
        lookback_s=20.0,
        step_s=1.0,
        source_id=source_id,
        emitter_id="prom-http",
        lineage_id="prom-query",
    )
    return client.query_range(
        metric,
        window_start_epoch=start,
        window_end_epoch=end,
        window_start_iso=_iso(start),
        window_end_iso=_iso(end),
    )


def _matrix(
    samples: list[list[Any]],
    *,
    labels: dict[str, str] | None = None,
) -> str:
    return json.dumps(
        {
            "status": "success",
            "data": {
                "resultType": "matrix",
                "result": [
                    {
                        "metric": labels
                        if labels is not None
                        else {
                            "__name__": "corroborix_demo_db_connection_pool_utilization",
                            "component": "checkout-api",
                            "instance": "127.0.0.1:8100",
                        },
                        "values": samples,
                    }
                ],
            },
        }
    )


def test_query_range_preserves_original_timestamps_query_and_provenance() -> None:
    clock = _fixed_clock()
    end = clock.timestamp()
    start = end - 20.0
    first_ts = start + 1.0
    second_ts = end - 0.25
    body = _matrix([[round(first_ts, 3), "0.35"], [round(second_ts, 3), "0.97"]])
    gateway = FakeGateway(lambda locator: body, clock=_fixed_clock)
    result = _query(gateway)

    assert gateway.calls[0][0] == "read_text"
    params = parse_qs(urlsplit(gateway.calls[0][1]).query)
    assert params["query"] == ["corroborix_demo_db_connection_pool_utilization"]
    assert params["step"] == ["1"]
    assert float(params["start"][0]) == pytest.approx(start)
    assert float(params["end"][0]) == pytest.approx(end)

    record = result.record
    assert record.status == "success"
    assert record.samples_collected == 2
    assert record.metric == METRIC.metric
    assert record.query == METRIC.query
    assert record.source_id == "unit-prom"
    assert record.locator == gateway.calls[0][1]
    assert record.retrieved_at == "2026-12-23T12:00:00Z"
    assert record.raw_sha256 == hashlib.sha256(body.encode("utf-8")).hexdigest()
    assert record.issue_codes == []
    assert record.evidence_ref is not None
    assert record.evidence_ref.source_id == "unit-prom"
    assert record.evidence_ref.raw_sha256 == record.raw_sha256
    assert record.evidence_ref.read_only_verified is True
    assert record.evidence_ref.emitter_id == "prom-http"
    assert record.evidence_ref.lineage_id == "prom-query"

    assert result.issues == []
    assert [obs.value for obs in result.observations] == [0.35, 0.97]
    expected_timestamps = [_iso(first_ts), _iso(second_ts)]
    assert [obs.timestamp for obs in result.observations] == expected_timestamps
    assert [obs.source_timestamp for obs in result.observations] == expected_timestamps
    for obs in result.observations:
        assert obs.component == "checkout-api"
        assert obs.metric == "db_connection_pool_utilization"
        assert obs.origin == "metric_sample"
        assert obs.unit == "ratio"
        assert obs.kind == "gauge"
        assert obs.evidence_ref == record.evidence_ref
        assert obs.observation_key.startswith(
            "prometheus:unit-prom:db_connection_pool_utilization:checkout-api:"
        )
    assert len({obs.observation_key for obs in result.observations}) == 2


@pytest.mark.parametrize(
    ("body", "expected_status", "expected_code"),
    [
        ("not-json", "malformed", "MALFORMED_RESPONSE"),
        ("[]", "malformed", "MALFORMED_RESPONSE"),
        (
            json.dumps({"status": "error", "errorType": "bad_data", "error": "bad"}),
            "malformed",
            "PROMETHEUS_ERROR",
        ),
        (json.dumps({"status": "success", "data": []}), "malformed", "MALFORMED_RESPONSE"),
        (
            json.dumps(
                {
                    "status": "success",
                    "data": {"resultType": "vector", "result": []},
                }
            ),
            "malformed",
            "UNEXPECTED_RESULT_TYPE",
        ),
        (
            json.dumps(
                {
                    "status": "success",
                    "data": {"resultType": "matrix", "result": {}},
                }
            ),
            "malformed",
            "MALFORMED_RESPONSE",
        ),
        (
            json.dumps(
                {
                    "status": "success",
                    "data": {"resultType": "matrix", "result": []},
                }
            ),
            "empty",
            "NO_SERIES",
        ),
    ],
)
def test_malformed_and_empty_prometheus_responses_are_explicit(
    body: str, expected_status: str, expected_code: str
) -> None:
    gateway = FakeGateway(lambda locator: body, clock=_fixed_clock)
    result = _query(gateway)
    assert result.record.status == expected_status
    assert result.record.samples_collected == 0
    assert result.observations == []
    assert expected_code in {issue.code for issue in result.issues}
    assert result.record.issue_codes == sorted({issue.code for issue in result.issues})
    assert result.record.evidence_ref is not None
    assert result.record.evidence_ref.raw_sha256 == hashlib.sha256(
        body.encode("utf-8")
    ).hexdigest()


def test_missing_component_label_never_invents_component_or_zero_value() -> None:
    body = _matrix(
        [[round(_fixed_clock().timestamp() - 1.0, 3), "0.97"]],
        labels={"__name__": "corroborix_demo_db_connection_pool_utilization"},
    )
    gateway = FakeGateway(lambda locator: body, clock=_fixed_clock)
    result = _query(gateway)
    assert result.observations == []
    codes = {issue.code for issue in result.issues}
    assert "MISSING_COMPONENT_LABEL" in codes
    assert "NO_VALID_SAMPLES" in codes
    assert result.record.status == "partial"
    assert result.record.samples_collected == 0


def test_invalid_samples_are_reported_and_partial_valid_samples_retained() -> None:
    end = _fixed_clock().timestamp()
    body = _matrix(
        [
            [round(end - 5.0, 3), "NaN"],
            [round(end - 4.0, 3), "inf"],
            [round(end - 3.0, 3), "not-a-number"],
            [round(end - 2.0, 3), "0.97"],
            [round(end - 2.0, 3), "0.98"],
        ]
    )
    gateway = FakeGateway(lambda locator: body, clock=_fixed_clock)
    result = _query(gateway)
    assert result.record.status == "partial"
    assert [obs.value for obs in result.observations] == [0.97]
    codes = [issue.code for issue in result.issues]
    assert codes.count("INVALID_SAMPLE") == 3
    assert "DUPLICATE_SAMPLE" in codes


def test_all_invalid_samples_are_reported_as_missing_coverage() -> None:
    end = _fixed_clock().timestamp()
    body = _matrix([[round(end - 2.0, 3), "NaN"], [round(end - 1.0, 3), "inf"]])
    gateway = FakeGateway(lambda locator: body, clock=_fixed_clock)
    result = _query(gateway)
    assert result.record.status == "partial"
    assert result.observations == []
    codes = {issue.code for issue in result.issues}
    assert "INVALID_SAMPLE" in codes
    assert "NO_VALID_SAMPLES" in codes


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_code"),
    [
        (HttpTimeoutError("HTTP read-only request timed out"), "timeout", "SOURCE_TIMEOUT"),
        (HttpUnavailableError("HTTP endpoint unavailable"), "unavailable", "SOURCE_UNAVAILABLE"),
        (GatewayTargetError("HTTP response exceeds maximum size"), "unavailable", "SOURCE_UNAVAILABLE"),
    ],
)
def test_gateway_failures_become_explicit_query_status_without_evidence_ref(
    error: Exception, expected_status: str, expected_code: str
) -> None:
    def handler(locator: str) -> str:
        del locator
        raise error

    gateway = FakeGateway(handler, clock=_fixed_clock)
    result = _query(gateway)
    assert result.record.status == expected_status
    assert result.record.samples_collected == 0
    assert result.record.evidence_ref is None
    assert result.record.retrieved_at is None
    assert result.record.raw_sha256 is None
    assert result.record.issue_codes == [expected_code]
    assert result.observations == []
    assert [issue.code for issue in result.issues] == [expected_code]
