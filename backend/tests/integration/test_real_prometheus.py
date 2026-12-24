"""Real integration: demo service process + real Prometheus binary + live pipeline.

Opt-in. Set ``PROMETHEUS_BIN`` to a Prometheus executable; skipped when unset.
Nothing here is mocked. The fault itself is scripted by the demo service.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

from corroborix.live.control import trigger_demo_fault
from corroborix.live.runner import run_live

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = REPO_ROOT / "examples"
PROMETHEUS_BIN = os.environ.get("PROMETHEUS_BIN")

pytestmark = [
    pytest.mark.real_prometheus,
    pytest.mark.skipif(
        not PROMETHEUS_BIN, reason="set PROMETHEUS_BIN to run the real Prometheus test"
    ),
]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=2) as response:
        return response.read()


def _wait_for(check, what: str, timeout_s: float = 30.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except OSError:
            pass
        time.sleep(0.25)
    pytest.fail(f"timed out waiting for {what}")


def _query(base: str, expression: str) -> list:
    url = f"{base}/api/v1/query?" + urllib.parse.urlencode({"query": expression})
    return json.loads(_get(url))["data"]["result"]


@pytest.fixture
def stack(tmp_path: Path) -> Iterator[tuple[Path, str, str]]:
    # A configured but unusable binary must fail, never skip.
    assert Path(PROMETHEUS_BIN).is_file(), f"PROMETHEUS_BIN is not a file: {PROMETHEUS_BIN}"
    demo_port, prometheus_port = _free_port(), _free_port()
    demo_url = f"http://127.0.0.1:{demo_port}"
    prometheus_url = f"http://127.0.0.1:{prometheus_port}"

    payload = yaml.safe_load((EXAMPLES / "live.yaml").read_text(encoding="utf-8"))
    live = payload["live"]
    live["demo"]["base_url"] = demo_url
    live["telemetry"]["demo_base_url"] = demo_url
    live["telemetry"]["prometheus"]["base_url"] = prometheus_url
    payload["gateway"]["sources"]["live_demo"]["base_url"] = demo_url
    payload["masking"]["patterns_file"] = str(EXAMPLES / "live_patterns.yaml")
    live["detection_rules_file"] = str(EXAMPLES / "live_patterns.yaml")
    live["investigation_templates_file"] = str(EXAMPLES / "live_hypotheses.yaml")
    live["diagnosis_config_file"] = str(EXAMPLES / "diagnosis.yaml")
    config = tmp_path / "live.yaml"
    config.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    scrape = yaml.safe_load((EXAMPLES / "prometheus.yml").read_text(encoding="utf-8"))
    scrape["scrape_configs"][0]["static_configs"][0]["targets"] = [f"127.0.0.1:{demo_port}"]
    scrape_file = tmp_path / "prometheus.yml"
    scrape_file.write_text(yaml.safe_dump(scrape), encoding="utf-8")

    processes: list[subprocess.Popen] = []
    with (tmp_path / "processes.log").open("w") as log:
        try:
            processes.append(
                subprocess.Popen(
                    [sys.executable, "-m", "corroborix.cli", "start-demo", "--config", str(config),
                     "--port", str(demo_port)],
                    cwd=REPO_ROOT, stdout=log, stderr=log,
                )
            )
            _wait_for(lambda: bool(_get(f"{demo_url}/metrics")), "the demo service")
            processes.append(
                subprocess.Popen(
                    [PROMETHEUS_BIN, f"--config.file={scrape_file}",
                     f"--web.listen-address=127.0.0.1:{prometheus_port}",
                     f"--storage.tsdb.path={tmp_path / 'tsdb'}"],
                    stdout=log, stderr=log,
                )
            )
            _wait_for(
                lambda: any(r["value"][1] == "1" for r in _query(prometheus_url, "up")),
                "Prometheus to scrape the demo service",
            )
            yield config, demo_url, prometheus_url
        finally:
            for process in reversed(processes):
                process.terminate()
            for process in processes:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()


@pytest.mark.parametrize(
    ("scenario", "metric_query", "expected"),
    [
        (
            "pool_exhaustion",
            "corroborix_demo_db_connection_pool_utilization > 0.9",
            ("DIAGNOSED", "LOW", "resource_saturation"),
        ),
        (
            "error_burst",
            "corroborix_demo_http_5xx_rate > 0.5",
            ("INSUFFICIENT_EVIDENCE", "NONE", None),
        ),
    ],
)
def test_live_pipeline_against_real_prometheus(
    stack: tuple[Path, str, str],
    tmp_path: Path,
    scenario: str,
    metric_query: str,
    expected: tuple[str, str, str | None],
) -> None:
    config, demo_url, prometheus_url = stack
    trigger_demo_fault(demo_url, scenario)
    _wait_for(lambda: bool(_query(prometheus_url, metric_query)), "the fault to be scraped")
    time.sleep(3)  # let several faulty samples accumulate

    artifact = run_live(
        config,
        polls=4,
        interval_s=1,
        state_path=tmp_path / "state.json",
        output_dir=tmp_path / "out",
    )

    assert artifact.outcome == "INVESTIGATED"
    diagnosis = artifact.diagnosis
    assert (
        diagnosis.status,
        diagnosis.confidence_grade,
        diagnosis.leading_hypothesis_id,
    ) == expected
    incident = artifact.investigation.incident
    assert incident.first_detection_at == min(
        signal.observed_at for signal in artifact.incident.triggering_signals
    )
    for assessment in diagnosis.hypothesis_assessments:
        assert assessment.verified_independent_origin_count == 0
        assert all(r.state != "VERIFIED_INDEPENDENT" for r in assessment.origin_relations)
    if diagnosis.status == "DIAGNOSED":
        # No coverage is stated, and the run is too short to judge recovery.
        assert {c.hypothesis_id: c.examination_status for c in diagnosis.competing_hypotheses} == {
            "recent_change_regression": "NOT_EXAMINED",
            "transient_or_false_alarm": "NOT_EXAMINED",
        }
    refs = [ref for fact in artifact.investigation.facts for ref in fact.evidence_refs]
    assert any(ref.source_id == "local-prometheus" for ref in refs)
    assert all(ref.read_only_verified for ref in refs)

    # The shipped configuration also analyses the diagnosis offline, without changing it.
    result = artifact.fragility.result
    assert result is not None, artifact.fragility.not_run_reason
    assert result.baseline.leading_hypothesis_id == diagnosis.leading_hypothesis_id
    assert result.baseline.confidence_grade == diagnosis.confidence_grade
    stability = result.removal_stability
    assert stability.counts.skipped == 0 < stability.counts.evaluated
    diagnosed = diagnosis.status == "DIAGNOSED"
    assert stability.status == ("UNSTABLE" if diagnosed else "UNTESTED")
    assert (stability.survival_fraction is not None) == diagnosed
