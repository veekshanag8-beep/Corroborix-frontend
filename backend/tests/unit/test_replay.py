"""F1: offline replay rebuilds the investigation and diagnosis exactly."""

from __future__ import annotations

import ast
import dataclasses
import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest

import corroborix.live.runner as live_runner
from corroborix.diagnosis import load_diagnosis_config, run_diagnosis
from corroborix.diagnosis.engine import DiagnosisEngine
from corroborix.fragility import (
    ReplayInputs,
    ReplayMismatchError,
    ReplayOutcome,
    replay,
    replay_mismatches,
    verify_replay,
)
from corroborix.gateway import FileBundleGateway, GatewayTargetError, ReadOnlyGateway
from corroborix.investigation import (
    InvestigationEngine,
    SnapshotError,
    capture_investigation,
    evaluate_snapshot,
    load_hypothesis_templates,
    parse_hypothesis_templates,
    run_investigation,
)
from corroborix.investigation import engine as investigation_engine

from live_helpers import REPO_ROOT
from test_investigation import (
    HYPOTHESES_PATH,
    _default_files,
    _fixed_clock,
    _fixture_template_payload,
    _incident_for,
    _write_bundle,
)
from test_live_root_cause import _coverage, _run

DIAGNOSIS_CONFIG = REPO_ROOT / "examples" / "diagnosis.yaml"


def _gateway(root: Path) -> FileBundleGateway:
    return FileBundleGateway(root, ["read_text"], clock=_fixed_clock)


def _baseline(tmp_path: Path, **bundle: Any) -> tuple[ReplayInputs, ReplayOutcome, Path]:
    """Baseline from the ordinary entry points; inputs from a separate capture."""

    good = _write_bundle(tmp_path / "good")
    incident = _incident_for(good, tmp_path)
    root = _write_bundle(tmp_path / "case", **bundle) if bundle else good
    config = load_diagnosis_config(DIAGNOSIS_CONFIG)
    options = {"templates_path": HYPOTHESES_PATH, "independence": config.independence}
    investigation = run_investigation(incident, _gateway(root), **options)
    outcome = ReplayOutcome(investigation, run_diagnosis(investigation, config=config))
    snapshot = capture_investigation(incident, _gateway(root), **options)
    return ReplayInputs.build(snapshot, config), outcome, root


BUNDLES: dict[str, dict[str, Any]] = {
    "complete": {},
    "missing logs": {"file_overrides": {"logs/events.log": None}},
    "malformed changes": {"file_overrides": {"changes.json": "{not json"}},
    "partly malformed logs": {
        "file_overrides": {"logs/events.log": _default_files()["logs/events.log"] + "broken\n"}
    },
    "empty changes with coverage": {
        "file_overrides": {
            "changes.json": json.dumps(
                {
                    "schema_version": "mvp-changes-v1",
                    "changes": [],
                    "coverage": {
                        "complete": True,
                        "start": "2026-01-15T00:00:00Z",
                        "end": "2026-01-15T10:00:00Z",
                        "components": ["*"],
                    },
                }
            )
        }
    },
    "no sources": {"manifest_sources": []},
}


@pytest.mark.parametrize("case", BUNDLES)
def test_unperturbed_replay_matches_the_baseline_in_every_field(tmp_path: Path, case: str) -> None:
    inputs, baseline, root = _baseline(tmp_path, **BUNDLES[case])
    shutil.rmtree(root)  # nothing is left to read
    assert verify_replay(inputs, baseline) == baseline


def test_replay_matches_when_the_manifest_is_unavailable(tmp_path: Path) -> None:
    incident = _incident_for(_write_bundle(tmp_path), tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    baseline = run_investigation(incident, _gateway(empty))
    snapshot = capture_investigation(incident, _gateway(empty))
    assert [item.error_type for item in snapshot.retrievals] == ["GatewayTargetError"]
    assert evaluate_snapshot(snapshot) == baseline
    assert any(item.code == "EVIDENCE_UNAVAILABLE" for item in baseline.issues)


@pytest.mark.mocked_http
@pytest.mark.parametrize(
    ("scenario", "options"),
    [
        ("pool_exhaustion", {}),
        ("pool_exhaustion", {"observe_s": 90, "coverage": _coverage()}),
        ("pool_exhaustion", {"unavailable": ("/logs",)}),
        ("error_burst", {}),
        ("pool_exhaustion", {"unavailable": ("/manifest.json",)}),
    ],
)
def test_live_run_replays_after_the_services_are_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str, options: dict[str, Any]
) -> None:
    snapshots = []

    def recording(incident, gateway, **kwargs):
        snapshots.append(capture_investigation(incident, gateway, **kwargs))
        return snapshots[-1]

    monkeypatch.setattr(live_runner, "capture_investigation", recording)
    artifact = _run(tmp_path, scenario, **options)  # its HTTP server has now stopped
    [snapshot] = snapshots
    inputs = ReplayInputs.build(snapshot, load_diagnosis_config(DIAGNOSIS_CONFIG))
    verify_replay(inputs, ReplayOutcome(artifact.investigation, artifact.diagnosis))


def test_replay_makes_no_gateway_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    inputs, baseline, _ = _baseline(tmp_path)

    def forbidden(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("replay must not use a gateway")

    monkeypatch.setattr(ReadOnlyGateway, "call", forbidden)
    monkeypatch.setattr(ReadOnlyGateway, "audit_events", property(forbidden))
    replayed = verify_replay(inputs, baseline)
    # The audit describes the original retrievals; replay adds none.
    assert replayed.investigation.read_only_audit.gateway_calls == 5


def test_every_derived_stage_is_rebuilt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    inputs, _, _ = _baseline(tmp_path)
    seen: list[str] = []
    stages = [
        (InvestigationEngine, "_incident_facts"),
        (InvestigationEngine, "_read_source_entry"),
        (InvestigationEngine, "_derive_facts"),
        (InvestigationEngine, "_infer_component_relationships"),
        (InvestigationEngine, "_evaluate_predicate"),
        (InvestigationEngine, "_evaluate_hypotheses"),
        (DiagnosisEngine, "__init__"),
        (DiagnosisEngine, "_profile_for"),
        (DiagnosisEngine, "_attributions_for"),
    ]
    for owner, name in stages:

        def spy(self, *args, _name=name, _original=getattr(owner, name), **kwargs):
            seen.append(_name)
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(owner, name, spy)
    replay(inputs)
    first = list(seen)
    replay(inputs)
    assert set(first) == {name for _, name in stages}
    assert seen == first * 2


def test_changed_content_changes_the_rebuilt_state(tmp_path: Path) -> None:
    """Replay reads the snapshot, so it cannot be echoing the earlier result."""

    inputs, baseline, _ = _baseline(tmp_path)
    snapshot = inputs.snapshot
    failed = [
        dataclasses.replace(
            item, provenance=None, content=None, error_type="GatewayTargetError", error="gone"
        )
        if item.source_rule_id == "rule-logs"
        else item
        for item in snapshot.retrievals
    ]
    altered = dataclasses.replace(snapshot, retrievals=tuple(failed))
    result = replay(dataclasses.replace(inputs, snapshot=altered))
    assert any(fact.fact_type == "log_event" for fact in baseline.investigation.facts)
    assert not any(fact.fact_type == "log_event" for fact in result.investigation.facts)
    assert "rule-logs" in {item.evidence_id for item in result.investigation.missing_evidence}
    # An unread source leaves the absence question open instead of answering it.
    unresolved = {item.evidence_id for item in result.investigation.missing_evidence}
    assert "signal_isolated_without_corroboration" in unresolved
    verify_replay(inputs, baseline)


def _scramble(value: Any) -> None:
    """Destroy every mutable container reachable from a result."""

    if isinstance(value, dict):
        for item in list(value.values()):
            _scramble(item)
        value.clear()
    elif isinstance(value, list):
        for item in value:
            _scramble(item)
        value.clear()
    elif hasattr(type(value), "model_fields"):
        for name in type(value).model_fields:
            _scramble(getattr(value, name))


def test_mutating_results_and_inputs_cannot_reach_later_replays(tmp_path: Path) -> None:
    root = _write_bundle(tmp_path)
    incident = _incident_for(root, tmp_path)
    config = load_diagnosis_config(DIAGNOSIS_CONFIG)
    templates = load_hypothesis_templates(HYPOTHESES_PATH)
    snapshot = capture_investigation(incident, _gateway(root), templates=templates)
    inputs = ReplayInputs.build(snapshot, config)
    expected = replay(inputs)
    kept = [part.model_dump_json() for part in (expected.investigation, expected.diagnosis)]

    victim = replay(inputs)
    private = snapshot.inputs()
    for item in (
        victim.investigation,
        victim.diagnosis,
        incident,
        templates,
        config,
        private.incident,
        private.templates,
        inputs.diagnosis_config(),
    ):
        _scramble(item)
    assert not victim.investigation.facts and not incident.triggering_signals

    verify_replay(inputs, expected)
    assert kept == [
        part.model_dump_json() for part in (expected.investigation, expected.diagnosis)
    ]


def test_repeated_replay_is_byte_identical(tmp_path: Path) -> None:
    inputs, _, _ = _baseline(tmp_path)
    outputs = {
        result.investigation.model_dump_json() + result.diagnosis.model_dump_json()
        for result in (replay(inputs) for _ in range(5))
    }
    assert len(outputs) == 1


def test_mismatches_are_reported_and_never_hidden(tmp_path: Path) -> None:
    inputs, baseline, _ = _baseline(tmp_path)
    audit = baseline.investigation.read_only_audit.model_copy(update={"gateway_calls": 99})
    evidence = list(baseline.investigation.evidence)
    evidence[0] = evidence[0].model_copy(update={"retrieved_at": "2000-01-01T00:00:00Z"})
    changed = ReplayOutcome(
        baseline.investigation.model_copy(
            update={"read_only_audit": audit, "evidence": evidence}
        ),
        baseline.diagnosis.model_copy(update={"confidence_grade": "HIGH"}),
    )
    assert replay_mismatches(changed, baseline) == [
        "investigation.evidence[0].retrieved_at",
        "investigation.read_only_audit.gateway_calls",
        "diagnosis.confidence_grade",
    ]
    with pytest.raises(ReplayMismatchError, match="diagnosis.confidence_grade"):
        verify_replay(inputs, changed)


def test_snapshot_is_frozen_and_does_not_expose_unmasked_content(tmp_path: Path) -> None:
    inputs, _, _ = _baseline(tmp_path)
    snapshot = inputs.snapshot
    with pytest.raises(dataclasses.FrozenInstanceError):
        snapshot.retrievals = ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        snapshot.retrievals[0].content = "changed"
    assert "cache wait observed" in "".join(item.content or "" for item in snapshot.retrievals)
    assert "cache wait observed" not in repr(inputs)


def test_an_uncaptured_retrieval_is_an_error_not_an_absence(tmp_path: Path) -> None:
    inputs, _, _ = _baseline(tmp_path)
    partial = dataclasses.replace(inputs.snapshot, retrievals=inputs.snapshot.retrievals[:-1])
    with pytest.raises(SnapshotError, match="no retrieval"):
        evaluate_snapshot(partial)


def test_non_json_template_values_survive_capture(tmp_path: Path) -> None:
    payload = _fixture_template_payload()
    condition = {"field": "value", "op": "eq", "value": date(2026, 1, 15)}
    payload["investigation"]["predicates"][0]["where"].append(condition)
    templates = parse_hypothesis_templates(payload)
    root = _write_bundle(tmp_path)
    snapshot = capture_investigation(
        _incident_for(root, tmp_path), _gateway(root), templates=templates
    )
    assert snapshot.inputs().templates == templates


def test_capture_requires_a_gateway(tmp_path: Path) -> None:
    incident = _incident_for(_write_bundle(tmp_path), tmp_path)
    templates = load_hypothesis_templates(HYPOTHESES_PATH)
    with pytest.raises(SnapshotError, match="requires a gateway"):
        InvestigationEngine(incident, None, templates).capture()


def test_errors_other_than_gateway_errors_still_propagate(tmp_path: Path) -> None:
    root = _write_bundle(tmp_path)
    incident = _incident_for(root, tmp_path)

    class Broken(FileBundleGateway):
        def _perform(self, operation: str, target: Any):
            raise RuntimeError("not a gateway failure")

    with pytest.raises(RuntimeError, match="not a gateway failure"):
        run_investigation(incident, Broken(root, ["read_text"]))
    assert issubclass(GatewayTargetError, investigation_engine.GatewayError)


def test_replay_code_cannot_reach_gateways_or_test_verifiers() -> None:
    for path in (REPO_ROOT / "corroborix" / "fragility").glob("*.py"):
        imported = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        assert not [
            name
            for name in imported
            if name.startswith(("corroborix.gateway", "corroborix.live", "tests", "urllib", "http"))
            or "simulated" in name
        ]
