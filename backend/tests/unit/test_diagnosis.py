from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from simulated_verifier import simulated_verifier
from corroborix.detection import run_detection
from corroborix.diagnosis import (
    DiagnosisConfigError,
    DiagnosisResult,
    load_diagnosis_config,
    parse_diagnosis_config,
    run_diagnosis,
)
from corroborix.gateway import FileBundleGateway
from corroborix.investigation import (
    CollectedEvidence,
    Fact,
    HypothesisEvaluation,
    HypothesisLink,
    IncidentReference,
    InvestigationAuditSummary,
    InvestigationEvidenceRef,
    InvestigationResult,
    MissingEvidence,
    run_investigation,
)

import tests.unit.test_investigation as inv_helpers

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "mvp_incident"
CONFIG_PATH = REPO_ROOT / "examples" / "mvp.yaml"
DIAGNOSIS_CONFIG_PATH = REPO_ROOT / "examples" / "diagnosis.yaml"


def _fixed_clock() -> datetime:
    return datetime(2026, 1, 15, 9, 20, 0, tzinfo=timezone.utc)


def _disjoint_chains(investigation: InvestigationResult):
    """Shipped policy plus an explicit premise: every synthetic emitter has its own chain.

    Chains are operator assertions (DECLARED_INDEPENDENT), so HIGH also needs
    the explicit opt-in.

    Without recorded chains or declarations the relations stay UNKNOWN and the
    grade cannot reach HIGH.
    """

    config = load_diagnosis_config(DIAGNOSIS_CONFIG_PATH)
    chains = {
        ref.emitter_id: [ref.emitter_id]
        for fact in investigation.facts
        for ref in fact.evidence_refs
        if ref.emitter_id
    }
    independence = config.independence.model_copy(update={"emitter_chains": chains, "declared_may_support_high": True})
    return config.model_copy(update={"independence": independence})


def _evidence_item(
    retrieval_id: str,
    *,
    locator: str | None = None,
    acquired_by: str = "investigation_gateway",
) -> CollectedEvidence:
    return CollectedEvidence(
        retrieval_id=retrieval_id,
        source_rule_id=f"rule-{retrieval_id}",
        source_id=f"source-{retrieval_id}",
        locator=locator or f"evidence/{retrieval_id}.json",
        purpose=f"purpose-{retrieval_id}",
        retrieved_at="2026-02-01T10:00:00Z",
        raw_sha256=hashlib.sha256(retrieval_id.encode("utf-8")).hexdigest(),
        emitter_id=f"emitter-{retrieval_id}",
        lineage_id=f"lineage-{retrieval_id}",
        read_only_verified=True,
        acquired_by=acquired_by,
        parser="synthetic_test_parser",
        complete=True,
        fact_count=1,
    )


def _evidence_ref(evidence: CollectedEvidence) -> InvestigationEvidenceRef:
    return InvestigationEvidenceRef(
        retrieval_id=evidence.retrieval_id,
        source_id=evidence.source_id,
        locator=evidence.locator,
        operation=evidence.operation,
        purpose=evidence.purpose,
        retrieved_at=evidence.retrieved_at,
        raw_sha256=evidence.raw_sha256,
        emitter_id=evidence.emitter_id,
        lineage_id=evidence.lineage_id,
        read_only_verified=True,
    )


def _fact(
    fact_id: str,
    component: str | None,
    evidence: CollectedEvidence,
    *,
    classification: str = "OBSERVED",
    fact_type: str = "metric_sample",
    value: Any = 1,
) -> Fact:
    kwargs: dict[str, Any] = {}
    if classification == "DERIVED":
        kwargs["input_references"] = [evidence.retrieval_id]
        kwargs["derivation"] = "deterministic synthetic derivation"
    elif classification == "REPORTED":
        kwargs["reported_by"] = evidence.emitter_id or evidence.source_id
    return Fact(
        fact_id=fact_id,
        fact_type=fact_type,
        classification=classification,
        value=value,
        attributes={"metric": fact_type},
        component=component,
        timestamp="2026-02-01T09:00:00Z",
        evidence_refs=[_evidence_ref(evidence)],
        source_locators=[evidence.locator],
        extraction_method="synthetic_test_extractor",
        **kwargs,
    )


def _link(
    hypothesis_id: str,
    predicate_id: str,
    fact_ids: list[str],
    *,
    relationship: str = "supports",
    coverage_complete: bool = True,
) -> HypothesisLink:
    return HypothesisLink(
        hypothesis_id=hypothesis_id,
        predicate_id=predicate_id,
        relationship=relationship,  # type: ignore[arg-type]
        description=f"Synthetic predicate {predicate_id}.",
        explanation=f"Synthetic {relationship} explanation for {predicate_id}.",
        fact_ids=fact_ids,
        evidence_retrieval_ids=[],
        source_rule_ids=[f"rule-{predicate_id}"],
        coverage_complete=coverage_complete,
    )


def _missing(evidence_id: str) -> MissingEvidence:
    return MissingEvidence(
        evidence_type="predicate",
        evidence_id=evidence_id,
        reason=f"Synthetic missing required evidence for {evidence_id}.",
        fact_type="log_event",
        source_rule_ids=["rule-synthetic"],
        locators=["synthetic/source"],
    )


def _hypothesis(
    hypothesis_id: str,
    *,
    supports: list[HypothesisLink] | None = None,
    contradicts: list[HypothesisLink] | None = None,
    missing: list[MissingEvidence] | None = None,
    assumptions: list[str] | None = None,
    status: str | None = None,
) -> HypothesisEvaluation:
    supports = supports or []
    contradicts = contradicts or []
    if status is None:
        if supports and contradicts:
            status = "MIXED_EVIDENCE"
        elif contradicts:
            status = "CONTRADICTED_BY_AVAILABLE_EVIDENCE"
        elif supports:
            status = "SUPPORTED_BY_AVAILABLE_EVIDENCE"
        else:
            status = "UNRESOLVED"
    return HypothesisEvaluation(
        hypothesis_id=hypothesis_id,
        label=f"Synthetic hypothesis {hypothesis_id}",
        cause_category="synthetic_category",
        status=status,  # type: ignore[arg-type]
        supporting_evidence=supports,
        contradicting_evidence=contradicts,
        missing_evidence=missing or [],
        unresolved_assumptions=assumptions or [],
    )


def _result(
    *,
    affected_components: list[str],
    facts: list[Fact],
    evidence: list[CollectedEvidence],
    hypotheses: list[HypothesisEvaluation],
    incident_id: str = "inc-synthetic-diagnosis",
    run_id: str = "run-synthetic-diagnosis",
) -> InvestigationResult:
    return InvestigationResult(
        run_id=run_id,
        incident_id=incident_id,
        incident=IncidentReference(
            incident_id=incident_id,
            run_id=run_id,
            status="DETECTED",
            severity="high",
            affected_components=affected_components,
            started_at="2026-02-01T09:05:00Z",
            detected_at="2026-02-01T09:10:00Z",
            detection_rule_ids=["rule-synthetic"],
            input_kind="recorded_replay_bundle",
            run_mode="REPLAY",
        ),
        evidence=evidence,
        facts=facts,
        hypotheses=hypotheses,
        read_only_audit=InvestigationAuditSummary(
            gateway_calls=len(evidence),
            inherited_evidence_count=0,
            blocked_attempts=0,
            rejected_calls=0,
            all_retrievals_read_only_verified=True,
        ),
    )


def _support_bundle(
    prefix: str,
    *,
    component: str = "billing-api",
    second_component: str | None = None,
) -> tuple[list[CollectedEvidence], list[Fact], list[HypothesisLink]]:
    e1 = _evidence_item(f"{prefix}-ev1")
    e2 = _evidence_item(f"{prefix}-ev2")
    f1 = _fact(f"{prefix}-fact1", component, e1, value=0.91)
    f2 = _fact(
        f"{prefix}-fact2",
        second_component or component,
        e2,
        fact_type="log_event",
        value="resource pressure observed",
    )
    links = [
        _link(prefix, f"{prefix}-pred1", [f1.fact_id]),
        _link(prefix, f"{prefix}-pred2", [f2.fact_id]),
    ]
    return [e1, e2], [f1, f2], links


def _run_replay_fixture() -> InvestigationResult:
    detection_gateway = FileBundleGateway(
        FIXTURE_ROOT,
        ["list", "stat", "read_text"],
        clock=_fixed_clock,
    )
    detection = run_detection(CONFIG_PATH, gateway=detection_gateway)
    assert len(detection.incidents) == 1
    investigation_gateway = FileBundleGateway(
        FIXTURE_ROOT,
        ["list", "stat", "read_text"],
        clock=_fixed_clock,
    )
    return run_investigation(
        detection.incidents[0],
        investigation_gateway,
    )


def _diagnose_bundle(
    tmp_path: Path,
    name: str,
    overrides: dict[str, str],
    *,
    templates_path: str | Path | None = None,
) -> tuple[DiagnosisResult, InvestigationResult]:
    base = tmp_path / name
    base.mkdir()
    root = inv_helpers._write_bundle(base, file_overrides=overrides)
    incident = inv_helpers._incident_for(root, base)
    investigation, _ = inv_helpers._investigate(
        root,
        incident,
        templates_path=templates_path or inv_helpers.TEMPLATES_PATH,
    )
    return run_diagnosis(investigation), investigation


def _assert_claim_provenance(
    diagnosis: DiagnosisResult,
    investigation: InvestigationResult,
) -> None:
    evidence_by_retrieval: dict[str, list[CollectedEvidence]] = {}
    for item in investigation.evidence:
        evidence_by_retrieval.setdefault(item.retrieval_id, []).append(item)
    fact_ids = {fact.fact_id for fact in investigation.facts}
    for claim in diagnosis.claims:
        assert set(claim.evidence_fact_ids) <= fact_ids
        assert claim.evidence_retrieval_ids == sorted(
            set(claim.evidence_retrieval_ids)
        )
        if claim.evidence_fact_ids:
            assert claim.evidence_retrieval_ids
            assert claim.evidence_provenance
        for item in claim.evidence_provenance:
            assert item in evidence_by_retrieval.get(item.retrieval_id, [])
        assert {
            item.retrieval_id for item in claim.evidence_provenance
        } == set(claim.evidence_retrieval_ids)


def test_diagnoses_one_clearly_supported_hypothesis_with_evidence_based_confidence() -> None:
    with simulated_verifier():
        evidence, facts, links = _support_bundle("clear")
        derived_fact = _fact(
            "clear-fact1",
            "billing-api",
            evidence[0],
            classification="DERIVED",
            value=0.91,
        )
        reported_evidence = _evidence_item("clear-ev3")
        reported_fact = _fact(
            "clear-fact3",
            "billing-api",
            reported_evidence,
            classification="REPORTED",
            fact_type="log_event",
            value="reported resource pressure",
        )
        evidence = [*evidence, reported_evidence]
        facts = [derived_fact, facts[1], reported_fact]
        links.append(_link("clear", "clear-pred3", [reported_fact.fact_id]))
        hypothesis = _hypothesis("clear", supports=links)
        competitor = _hypothesis(
            "network_partition",
            missing=[_missing("network-check")],
        )
        investigation = _result(
            affected_components=["billing-api"],
            facts=facts,
            evidence=evidence,
            hypotheses=[hypothesis, competitor],
        )

        diagnosis = run_diagnosis(investigation, config=_disjoint_chains(investigation))

        assert diagnosis.status == "DIAGNOSED"
        # The evidence alone earns HIGH, but the competitor was never examined or refuted.
        assert diagnosis.uncapped_confidence_grade == "HIGH"
        assert diagnosis.confidence_grade == "LOW"
        assert "network_partition" in " ".join(diagnosis.confidence_cap_reasons)
        assert diagnosis.leading_hypothesis_id == "clear"
        assert diagnosis.leading_hypothesis_label == "Synthetic hypothesis clear"
        assert [item.component for item in diagnosis.affected_components] == [
            "billing-api"
        ]
        assert {item.classification for item in diagnosis.supporting_evidence} == {
            "OBSERVED",
            "REPORTED",
            "DERIVED",
        }
        for item in diagnosis.supporting_evidence:
            assert item.retrieval_ids
            assert item.evidence_provenance
            assert {
                evidence_item.retrieval_id
                for evidence_item in item.evidence_provenance
            } == set(item.retrieval_ids)
        assert not diagnosis.contradicting_evidence
        assert diagnosis.abstention_reasons == []
        assert {claim.claim_type for claim in diagnosis.claims} == {
            "affected_component",
            "confidence_grade",
            "leading_hypothesis",
        }
        for claim in diagnosis.claims:
            assert claim.evidence_fact_ids
            assert claim.evidence_retrieval_ids
            assert claim.evidence_provenance
            assert claim.evaluated_hypothesis_ids == [
                "clear",
                "network_partition",
            ]
        _assert_claim_provenance(diagnosis, investigation)
        assert diagnosis == run_diagnosis(investigation, config=_disjoint_chains(investigation))


def test_abstains_when_two_competing_hypotheses_are_similarly_supported() -> None:
    with simulated_verifier():
        e1 = _evidence_item("tie-a1")
        e2 = _evidence_item("tie-a2")
        e3 = _evidence_item("tie-b1")
        e4 = _evidence_item("tie-b2")
        fa1 = _fact("tie-fa1", "billing-api", e1)
        fa2 = _fact("tie-fa2", "billing-api", e2)
        fb1 = _fact("tie-fb1", "billing-api", e3)
        fb2 = _fact("tie-fb2", "billing-api", e4)
        hypothesis_a = _hypothesis(
            "cause_a",
            supports=[
                _link("cause_a", "a-pred1", [fa1.fact_id]),
                _link("cause_a", "a-pred2", [fa2.fact_id]),
            ],
        )
        hypothesis_b = _hypothesis(
            "cause_b",
            supports=[
                _link("cause_b", "b-pred1", [fb1.fact_id]),
                _link("cause_b", "b-pred2", [fb2.fact_id]),
            ],
        )
        investigation = _result(
            affected_components=["billing-api"],
            facts=[fa1, fa2, fb1, fb2],
            evidence=[e1, e2, e3, e4],
            hypotheses=[hypothesis_a, hypothesis_b],
        )

        diagnosis = run_diagnosis(investigation, config=_disjoint_chains(investigation))

        assert diagnosis.status == "INSUFFICIENT_EVIDENCE"
        assert diagnosis.confidence_grade == "NONE"
        assert diagnosis.leading_hypothesis_id is None
        assert diagnosis.leading_hypothesis_label is None
        assert diagnosis.affected_components == []
        assert diagnosis.supporting_evidence == []
        assert diagnosis.contradicting_evidence == []
        assert len(diagnosis.abstention_reasons) == 1
        assert "cause_a" in diagnosis.abstention_reasons[0]
        assert "cause_b" in diagnosis.abstention_reasons[0]
        assert "similarly supported" in diagnosis.abstention_reasons[0]
        grades = {
            item.hypothesis_id: item.confidence_if_selected
            for item in diagnosis.hypothesis_assessments
        }
        assert grades == {"cause_a": "HIGH", "cause_b": "HIGH"}
        assert [claim.claim_type for claim in diagnosis.claims] == ["abstention"]
        assert diagnosis.claims[0].evidence_fact_ids
        _assert_claim_provenance(diagnosis, investigation)


def test_contradictory_evidence_lowers_confidence_or_forces_abstention() -> None:
    evidence, facts, links = _support_bundle("single_contradiction")
    contradiction_fact = _fact(
        "contra-fact3", "billing-api", evidence[0], value="contradiction"
    )
    one_contradiction = _hypothesis(
        "single_contradiction",
        supports=links,
        contradicts=[
            _link(
                "single_contradiction",
                "counter-one",
                [contradiction_fact.fact_id],
                relationship="contradicts",
            )
        ],
    )
    one_investigation = _result(
        affected_components=["billing-api"],
        facts=[*facts, contradiction_fact],
        evidence=evidence,
        hypotheses=[one_contradiction],
    )

    reduced = run_diagnosis(one_investigation)
    assert reduced.status == "DIAGNOSED"
    assert reduced.confidence_grade == "MEDIUM"
    assert [item.fact_id for item in reduced.contradicting_evidence] == [
        contradiction_fact.fact_id
    ]

    second_evidence, second_facts, second_links = _support_bundle(
        "two_contradictions"
    )
    second_contradiction_fact = _fact(
        "contra-fact3b",
        "billing-api",
        second_evidence[0],
        value="contradiction",
    )
    absence_contradiction = _link(
        "two_contradictions",
        "counter-absence",
        [],
        relationship="contradicts",
        coverage_complete=True,
    )
    two_investigation = _result(
        affected_components=["billing-api"],
        facts=[*second_facts, second_contradiction_fact],
        evidence=second_evidence,
        hypotheses=[
            _hypothesis(
                "two_contradictions",
                supports=second_links,
                contradicts=[
                    _link(
                        "two_contradictions",
                        "counter-one",
                        [second_contradiction_fact.fact_id],
                        relationship="contradicts",
                    ),
                    absence_contradiction,
                ],
            )
        ],
    )

    withheld = run_diagnosis(two_investigation)
    assert withheld.status == "INSUFFICIENT_EVIDENCE"
    assert withheld.confidence_grade == "NONE"
    assert withheld.leading_hypothesis_id is None
    excluded = withheld.hypothesis_assessments[0]
    assert excluded.eligible_for_diagnosis is False
    assert any(
        "2 contradicting link(s) exceed maximum 1" in reason
        for reason in excluded.exclusion_reasons
    )


def test_missing_required_evidence_reduces_confidence_or_withholds_diagnosis() -> None:
    evidence, facts, links = _support_bundle("missing_one")
    reduced_investigation = _result(
        affected_components=["billing-api"],
        facts=facts,
        evidence=evidence,
        hypotheses=[
            _hypothesis(
                "missing_one",
                supports=links,
                missing=[_missing("required-context")],
            )
        ],
    )
    reduced = run_diagnosis(reduced_investigation)
    assert reduced.status == "DIAGNOSED"
    assert reduced.confidence_grade == "MEDIUM"
    assert [item.evidence_id for item in reduced.missing_evidence] == [
        "required-context"
    ]
    assert any(
        "missing evidence item(s)" in claim.statement
        for claim in reduced.claims
        if claim.claim_type == "confidence_grade"
    )

    many_evidence, many_facts, many_links = _support_bundle("missing_many")
    withheld_investigation = _result(
        affected_components=["billing-api"],
        facts=many_facts,
        evidence=many_evidence,
        hypotheses=[
            _hypothesis(
                "missing_many",
                supports=many_links,
                missing=[
                    _missing("missing-a"),
                    _missing("missing-b"),
                    _missing("missing-c"),
                ],
            )
        ],
    )
    withheld = run_diagnosis(withheld_investigation)
    assert withheld.status == "INSUFFICIENT_EVIDENCE"
    assert withheld.confidence_grade == "NONE"
    assert withheld.leading_hypothesis_id is None
    assert any(
        "3 missing evidence item(s) exceed maximum 2" in reason
        for reason in withheld.abstention_reasons[0].split(";")
    ) or any(
        "3 missing evidence item(s) exceed maximum 2" in reason
        for assessment in withheld.hypothesis_assessments
        for reason in assessment.exclusion_reasons
    )


def test_unrelated_component_evidence_is_not_attributed_or_counted() -> None:
    rel_e1 = _evidence_item("unrel-rel1")
    rel_e2 = _evidence_item("unrel-rel2")
    unrelated_evidence = _evidence_item("unrel-shadow")
    rel1 = _fact("unrel-fact-rel1", "payments-api", rel_e1)
    rel2 = _fact("unrel-fact-rel2", "payments-api", rel_e2)
    unrelated = _fact(
        "unrel-fact-shadow",
        "reporting-service",
        unrelated_evidence,
    )
    main = _hypothesis(
        "payments_pressure",
        supports=[
            _link(
                "payments_pressure",
                "mixed-link",
                [rel1.fact_id, unrelated.fact_id],
            ),
            _link("payments_pressure", "relevant-link", [rel2.fact_id]),
        ],
    )
    shadow = _hypothesis(
        "shadow_hypothesis",
        supports=[
            _link(
                "shadow_hypothesis",
                "shadow-link",
                [unrelated.fact_id],
            )
        ],
    )
    investigation = _result(
        affected_components=["payments-api"],
        facts=[rel1, rel2, unrelated],
        evidence=[rel_e1, rel_e2, unrelated_evidence],
        hypotheses=[main, shadow],
    )

    diagnosis = run_diagnosis(investigation)

    assert diagnosis.status == "DIAGNOSED"
    assert diagnosis.leading_hypothesis_id == "payments_pressure"
    assert [item.component for item in diagnosis.affected_components] == [
        "payments-api"
    ]
    assert {item.fact_id for item in diagnosis.supporting_evidence} == {
        rel1.fact_id,
        rel2.fact_id,
    }
    shadow_assessment = next(
        item
        for item in diagnosis.hypothesis_assessments
        if item.hypothesis_id == "shadow_hypothesis"
    )
    assert shadow_assessment.eligible_for_diagnosis is False
    assert shadow_assessment.attributed_components == []
    assert shadow_assessment.supporting_fact_ids == []
    assert "reporting-service" not in diagnosis.model_dump_json()
    for claim in diagnosis.claims:
        assert unrelated.fact_id not in claim.evidence_fact_ids
    _assert_claim_provenance(diagnosis, investigation)


def test_replay_fixture_abstains_and_preserves_provenance() -> None:
    investigation = _run_replay_fixture()

    diagnosis = run_diagnosis(investigation)

    assert diagnosis.incident_id == investigation.incident_id
    assert diagnosis.run_id == investigation.run_id
    assert diagnosis.status == "INSUFFICIENT_EVIDENCE"
    assert diagnosis.confidence_grade == "NONE"
    assert diagnosis.leading_hypothesis_id is None
    assert diagnosis.b1_complete is False
    assert diagnosis.llm_used is False
    assert diagnosis.live_integration is False
    top_grade = max(
        (
            item.confidence_if_selected
            for item in diagnosis.hypothesis_assessments
            if item.eligible_for_diagnosis
        ),
        key=lambda value: {"LOW": 1, "MEDIUM": 2, "HIGH": 3}[value],
    )
    top = [
        item.hypothesis_id
        for item in diagnosis.hypothesis_assessments
        if item.eligible_for_diagnosis
        and item.confidence_if_selected == top_grade
    ]
    assert len(top) >= 2
    assert any("Multiple hypotheses" in reason for reason in diagnosis.abstention_reasons)
    assert diagnosis.claims
    _assert_claim_provenance(diagnosis, investigation)
    provenance = [
        item
        for claim in diagnosis.claims
        for item in claim.evidence_provenance
    ]
    assert {item.acquired_by for item in provenance} == {
        "incident_detection",
        "investigation_gateway",
    }
    assert all(item.read_only_verified for item in provenance)
    assert diagnosis == run_diagnosis(investigation)


def test_duplicate_identical_observations_do_not_increase_confidence(
    tmp_path: Path,
) -> None:
    error_line = (
        "2026-01-15T09:10:00Z ERROR checkout-api instance=checkout-1 "
        '"cache connection pool exhausted status=503"\n'
    )
    single, single_inv = _diagnose_bundle(
        tmp_path,
        "single-observation",
        {
            "changes.json": inv_helpers._changes(
                parameter="database.max_connections",
                old_value="50",
                new_value="10",
            ),
            "logs/events.log": error_line,
        },
    )
    duplicate, duplicate_inv = _diagnose_bundle(
        tmp_path,
        "duplicate-observation",
        {
            "changes.json": inv_helpers._changes(
                parameter="database.max_connections",
                old_value="50",
                new_value="10",
            ),
            "logs/events.log": error_line + error_line,
        },
    )

    assert len(
        [fact for fact in single_inv.facts if fact.fact_type == "log_event"]
    ) == 1
    assert len(
        [
            fact
            for fact in duplicate_inv.facts
            if fact.fact_type == "log_event"
        ]
    ) == 2
    single_shape = [
        (
            item.hypothesis_id,
            item.eligible_for_diagnosis,
            item.confidence_if_selected,
            item.supporting_fact_count,
            item.distinct_retrieval_count,
            item.contradicting_link_count,
        )
        for item in single.hypothesis_assessments
    ]
    duplicate_shape = [
        (
            item.hypothesis_id,
            item.eligible_for_diagnosis,
            item.confidence_if_selected,
            item.supporting_fact_count,
            item.distinct_retrieval_count,
            item.contradicting_link_count,
        )
        for item in duplicate.hypothesis_assessments
    ]
    assert single_shape == duplicate_shape
    assert single.status == duplicate.status
    assert single.confidence_grade == duplicate.confidence_grade
    assert single.leading_hypothesis_id == duplicate.leading_hypothesis_id
    _assert_claim_provenance(single, single_inv)
    _assert_claim_provenance(duplicate, duplicate_inv)


def test_unseen_synthetic_incident_with_different_names_works(
    tmp_path: Path,
) -> None:
    with simulated_verifier():
        defaults = inv_helpers._default_files()
        signals = json.loads(defaults["signals.json"])
        for signal in signals["signals"]:
            signal["component"] = "billing-engine"
        metrics = json.loads(defaults["metrics.json"])
        for series in metrics["series"]:
            series["component"] = "billing-engine"
        billing_config = (
            "service:\n  name: billing-engine\n"
            "cache:\n  max_entries: 40\n"
            "database:\n  max_connections: 25\n"
            "  connection_url: billing-store.internal\n"
            "http:\n  listen_port: 9200\n"
        )
        logs = inv_helpers._RELEVANT_LOGS.replace(
            "checkout-api", "billing-engine"
        )
        payload = inv_helpers._fixture_template_payload()
        payload["hypotheses"] = [
            item
            for item in payload["hypotheses"]
            if item["id"] == "recent_change_regression"
        ]
        base = tmp_path / "unseen-billing"
        base.mkdir()
        templates_path = inv_helpers._write_templates(
            base, payload, name="unseen-templates.yaml"
        )
        overrides = {
            "signals.json": json.dumps(signals),
            "metrics.json": json.dumps(metrics),
            "changes.json": inv_helpers._changes(
                parameter="database.max_connections",
                old_value="250",
                new_value="25",
                component="billing-engine",
                change_id="chg-unseen-billing-1",
            ),
            "config/app.yaml": billing_config,
            "logs/events.log": logs,
        }
        manifest_sources = [
            {
                key: value.replace("checkout-api", "billing-engine")
                for key, value in source.items()
            }
            for source in inv_helpers._default_manifest_sources()
        ]
        root = inv_helpers._write_bundle(
            base,
            file_overrides=overrides,
            manifest_sources=manifest_sources,
        )
        incident = inv_helpers._incident_for(root, base)
        investigation, _ = inv_helpers._investigate(
            root,
            incident,
            templates_path=templates_path,
        )

        diagnosis = run_diagnosis(investigation, config=_disjoint_chains(investigation))

        assert incident.affected_components == ["billing-engine"]
        assert diagnosis.status == "DIAGNOSED"
        assert diagnosis.confidence_grade == "HIGH"
        assert diagnosis.leading_hypothesis_id == "recent_change_regression"
        assert [item.component for item in diagnosis.affected_components] == [
            "billing-engine"
        ]
        assert "orders-api" not in diagnosis.model_dump_json()
        assert "orders-db" not in diagnosis.model_dump_json()
        assert "checkout-api" not in diagnosis.model_dump_json()
        assert diagnosis == run_diagnosis(investigation, config=_disjoint_chains(investigation))
        _assert_claim_provenance(diagnosis, investigation)


def test_diagnosis_sources_do_not_embed_fixture_answers() -> None:
    diagnosis_sources = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(
            (REPO_ROOT / "corroborix" / "diagnosis").glob("*.py")
        )
    )
    for forbidden in [
        "inc-a8c99d1c62345da6",
        "orders-api",
        "orders-db",
        "recent_change_regression",
        "resource_saturation",
        "transient_or_false_alarm",
    ]:
        assert forbidden not in diagnosis_sources


def test_diagnosis_config_is_strict_and_ordered() -> None:
    config = load_diagnosis_config(DIAGNOSIS_CONFIG_PATH)
    assert config.schema_version == "mvp-diagnosis-config-v1"
    assert config.confidence.high.max_contradicting_links == 0
    assert config.eligibility.max_missing_evidence == 2
    with pytest.raises(DiagnosisConfigError):
        parse_diagnosis_config({"unexpected_field": True})
    with pytest.raises(DiagnosisConfigError):
        parse_diagnosis_config(
            {
                "confidence": {
                    "high": {"max_missing_evidence": 5},
                    "medium": {"max_missing_evidence": 1},
                }
            }
        )
