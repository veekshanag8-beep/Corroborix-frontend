"""F5: the stability analysis in live runs and reports. The diagnosis never changes."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import corroborix.live.runner as live_runner
from corroborix.config import AppConfig
from corroborix.config.loader import config_hash
from corroborix.fragility import evaluate_fragility
from corroborix.gateway import ReadOnlyGateway
from corroborix.live.models import LiveRunArtifact
from corroborix.live.report import (
    build_live_report,
    render_live_report_markdown,
    write_live_report,
)

from live_helpers import REPO_ROOT
from test_live_root_cause import _coverage, _run, _shipped_payload

pytestmark = pytest.mark.mocked_http


def _live(tmp_path: Path, scenario: str = "pool_exhaustion", options=None, **fragility: Any):
    payload = _shipped_payload()
    if fragility:
        payload["live"]["fragility"] = fragility
    tmp_path.mkdir(parents=True, exist_ok=True)
    return _run(tmp_path, scenario, payload=payload, **(options or {}))


def _without_ports(value: Any) -> str:
    text = json.dumps(value.model_dump(mode="json"), sort_keys=True)
    return re.sub(r"127\.0\.0\.1:\d+", "HOST", text)


@pytest.mark.parametrize(
    ("scenario", "options"),
    [
        ("pool_exhaustion", {}),
        ("pool_exhaustion", {"observe_s": 90, "coverage": _coverage()}),
        ("error_burst", {}),
    ],
)
def test_diagnosis_is_identical_with_the_analysis_on_or_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str, options: dict[str, Any]
) -> None:
    # The mock server's random port is part of the configuration, so fix the hash here.
    # That the setting itself is not hashed is tested separately below.
    monkeypatch.setattr(live_runner, "config_hash", lambda config: "0" * 64)
    on = _live(tmp_path / "on", scenario, options, enabled=True)
    off = _live(tmp_path / "off", scenario, options, enabled=False)
    for name in ("incident", "investigation", "diagnosis"):
        assert _without_ports(getattr(on, name)) == _without_ports(getattr(off, name))
    assert on.fragility.result is not None
    assert (off.fragility.enabled, off.fragility.result) == (False, None)
    assert "Disabled" in off.fragility.not_run_reason

    reports = [build_live_report(item) for item in (on, off)]
    for key in ("diagnosis", "confidence"):
        first, second = (json.dumps(item[key], sort_keys=True) for item in reports)
        assert first == second


def test_the_setting_does_not_change_run_or_fact_ids() -> None:
    payload = _shipped_payload()
    hashes = set()
    for setting in (None, {"enabled": True}, {"enabled": False, "max_scenarios": 3}):
        payload["live"].pop("fragility", None)
        if setting is not None:
            payload["live"]["fragility"] = setting
        hashes.add(config_hash(AppConfig.model_validate(payload)))
    assert len(hashes) == 1
    payload["live"]["telemetry"]["timeout_s"] = 9.0
    assert config_hash(AppConfig.model_validate(payload)) not in hashes


def test_analysis_is_off_unless_configured_and_on_in_the_shipped_demo() -> None:
    payload = _shipped_payload()
    assert AppConfig.model_validate(payload).live.fragility.enabled is True
    del payload["live"]["fragility"]
    assert AppConfig.model_validate(payload).live.fragility.enabled is False


def test_analysis_makes_no_request(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    entered = []

    def offline(*args: Any, **kwargs: Any):
        entered.append(True)
        with monkeypatch.context() as patch:

            def forbidden(*_: Any, **__: Any) -> None:
                raise AssertionError("the analysis must not make requests")

            patch.setattr(ReadOnlyGateway, "call", forbidden)
            patch.setattr("socket.socket.connect", forbidden)
            return evaluate_fragility(*args, **kwargs)

    monkeypatch.setattr(live_runner, "evaluate_fragility", offline)
    artifact = _live(tmp_path)  # also asserts that the servers saw only GET
    assert entered and artifact.fragility.result is not None


def test_a_failed_analysis_does_not_lose_the_diagnosis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("customer-secret")

    monkeypatch.setattr(live_runner, "evaluate_fragility", broken)
    artifact = _live(tmp_path)
    assert artifact.diagnosis.status == "DIAGNOSED"
    assert artifact.fragility.result is None
    assert "RuntimeError" in artifact.fragility.not_run_reason
    assert "customer-secret" not in artifact.model_dump_json()
    report = build_live_report(artifact)
    assert (report["fragility"]["enabled"], report["fragility"]["status"]) == (True, None)
    assert "stability is unknown" in render_live_report_markdown(report)


def test_no_incident_means_nothing_to_analyse(tmp_path: Path) -> None:
    artifact = _live(tmp_path, "latency_spike")
    assert artifact.outcome == "NO_NEW_INCIDENT"
    assert "no new diagnosis" in artifact.fragility.not_run_reason


def test_report_section_is_separate_and_complete(tmp_path: Path) -> None:
    artifact = _live(tmp_path)
    report = build_live_report(artifact)
    section, result = report["fragility"], artifact.fragility.result
    counts = result.removal_stability.counts
    assert section["status"] == "UNSTABLE"
    assert section["scope"] == "conditional_on_original_detected_incident"
    assert section["is_probability"] is False
    assert section["robustness_fraction"] == {
        "numerator": counts.survived,
        "denominator": counts.evaluated,
    }
    assert (section["skipped"], section["remaining"]) == (0, 0)
    assert section["independence_bounds"]["lower"] == 1
    assert len(section["perturbations"]) == section["applicable"]
    for item in section["perturbations"]:
        assert item["evaluated"] and item["effect"]["diagnosis"]
        assert len(item["removal_closure"]) == item["removed_count"]
        assert item["remaining_count"] == item["baseline_count"] - item["removed_count"]
    known = {fact.fact_id for fact in artifact.investigation.facts}
    lost = {x["fact_id"] for item in section["perturbations"] for x in item["removal_closure"]}
    assert lost == known  # every fact was removed at least once, and all ids resolve
    assert not any("fragil" in key for key in report["diagnosis"])
    # Log text stays in the evidence sections.
    logs = [f.attributes["message"] for f in artifact.investigation.facts if f.fact_type == "log_event"]
    assert logs and not [text for text in logs if text in json.dumps(section)]

    assert any("depends on how much evidence" in item for item in section["limitations"])

    markdown = render_live_report_markdown(report)
    fraction = f"{counts.survived}/{counts.evaluated}"
    assert f"exact grade:** {fraction} (Observed perturbation survival fraction" in markdown
    assert markdown.index("## Diagnosis\n") < markdown.index("## Diagnosis stability (report-only)")


def test_budget_from_configuration_gives_no_score(tmp_path: Path) -> None:
    artifact = _live(tmp_path, enabled=True, max_scenarios=2)
    section = build_live_report(artifact)["fragility"]
    assert (section["status"], section["robustness_fraction"]) == ("INCOMPLETE", None)
    assert (section["evaluated"], section["scenario_budget"]) == (2, 2)
    assert section["remaining"] == section["applicable"] - 2 > 0
    markdown = render_live_report_markdown(build_live_report(artifact))
    assert "exact grade:** none" in markdown


def test_abstention_is_reported_as_untested(tmp_path: Path) -> None:
    section = build_live_report(_live(tmp_path, "error_burst"))["fragility"]
    assert (section["status"], section["robustness_fraction"]) == ("UNTESTED", None)
    assert section["independence_bounds"] is None


def test_artifact_round_trip_and_older_artifacts(tmp_path: Path) -> None:
    artifact = _live(tmp_path)
    stored = (tmp_path / "out" / "latest.json").read_text(encoding="utf-8")
    loaded = LiveRunArtifact.model_validate_json(stored)
    assert loaded == artifact
    written = write_live_report(build_live_report(loaded), tmp_path / "reports")
    assert json.loads(written["json"].read_text(encoding="utf-8"))["fragility"]["status"]

    older = json.loads(stored)
    del older["fragility"]
    report = build_live_report(LiveRunArtifact.model_validate(older))
    assert "without a stability analysis" in report["fragility"]["not_run_reason"]
    assert "Not evaluated" in render_live_report_markdown(report)


def test_production_never_loads_test_code() -> None:
    script = (
        "import sys, corroborix.cli, corroborix.live.runner, corroborix.live.report\n"
        "print([m for m in sys.modules if 'simulated' in m or m.split('.')[0] in "
        "('tests', 'pytest')])"
    )
    done = subprocess.run(
        [sys.executable, "-c", script], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    )
    assert done.stdout.strip() == "[]"
    sources = (REPO_ROOT / "corroborix").rglob("*.py")
    assert not [p for p in sources if "simulated_verifier" in p.read_text(encoding="utf-8")]
