"""Pure mappings from live-run artifacts to dashboard payloads.

Values are copied from the artifact. Where the backend recorded nothing, the result
says so instead of filling the gap.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence

from corroborix.detection.models import DetectedSignal, DetectionRule, Incident
from corroborix.investigation.models import CollectedEvidence, Fact, InvestigationEvidenceRef
from corroborix.live.models import LiveRunArtifact, LiveStateFile

from .artifacts import ArtifactScan
from .models import (
    ActivityPayload,
    ActivityView,
    ArtifactAvailability,
    AuditPayload,
    ClaimView,
    CorroborationView,
    DiagnosisFactView,
    DiagnosisPayload,
    EvidenceIndependence,
    EvidenceView,
    FactView,
    FragilityPayload,
    IncidentView,
    InvalidArtifactView,
    InvestigationPayload,
    LatestRun,
    PerturbationView,
    RetrievalView,
    RuleView,
    RunAudit,
    SignalView,
    StageView,
)

Mask = Callable[[str], str]
MAX_ACTIVITY = 100
MAX_RETRIEVALS = 500
COMPARATORS = {"gte": "≥", "gt": ">", "lte": "≤", "lt": "<", "eq": "="}


def rule_view(rule: DetectionRule) -> RuleView:
    symbol = COMPARATORS[rule.comparator]
    if rule.type == "rate_of_change":
        kind = "relative" if rule.mode == "relative_increase" else "absolute"
        condition = f"{kind} increase in {rule.metric} {symbol} {rule.threshold:g}"
        if rule.min_current_value is not None:
            condition += f", current value at least {rule.min_current_value:g}"
    else:
        condition = f"{rule.metric} {symbol} {rule.threshold:g}"
    return RuleView(
        rule_id=rule.id,
        rule_type=rule.type,
        metric=rule.metric,
        comparator=rule.comparator,
        threshold=rule.threshold,
        severity=rule.severity,
        title=rule.title,
        fixed_limit=rule.type != "rate_of_change",
        condition=condition,
    )


def signal_view(
    signal: DetectedSignal,
    *,
    titles: dict[str, str | None] | None = None,
    incident_id: str | None = None,
    run_id: str | None = None,
) -> SignalView:
    return SignalView(
        detection_id=signal.detection_id,
        rule_id=signal.rule_id,
        rule_type=signal.rule_type,
        title=(titles or {}).get(signal.rule_id),
        metric=signal.metric,
        component=signal.component,
        observed_at=signal.observed_at,
        value=signal.value,
        unit=signal.unit,
        comparator=signal.comparator,
        threshold=signal.threshold,
        previous_value=signal.previous_value,
        severity=signal.severity,
        incident_id=incident_id,
        run_id=run_id,
    )


def recorded_incidents(
    artifacts: Iterable[LiveRunArtifact],
) -> dict[str, tuple[LiveRunArtifact, Incident]]:
    """Every incident any run opened. A run investigates only the first of them."""

    found: dict[str, tuple[LiveRunArtifact, Incident]] = {}
    for artifact in artifacts:
        opened = [incident for poll in artifact.polls for incident in poll.new_incidents]
        if artifact.incident is not None:
            opened.insert(0, artifact.incident)
        for incident in opened:
            found.setdefault(incident.incident_id, (artifact, incident))
    return found


def _condition(
    incident_id: str, artifacts: Iterable[LiveRunArtifact], state: LiveStateFile | None
) -> tuple[str, str, str | None]:
    if state is not None:
        for condition in state.active.values():
            if condition.first_incident_id == incident_id:
                return (
                    "ACTIVE",
                    "Tracked as active by the last CLI poll. It is re-evaluated only when "
                    "the CLI polls again.",
                    condition.last_seen_at,
                )
    for artifact in artifacts:
        for poll in artifact.polls:
            for resolved in poll.resolved_conditions:
                if resolved.last_incident_id == incident_id:
                    return (
                        "RESOLVED",
                        f"Run {artifact.run_id} recorded that the condition cleared.",
                        resolved.resolved_at,
                    )
    if state is None:
        return "UNKNOWN", "No live state file is available, so its current state is unknown.", None
    return (
        "NOT_TRACKED",
        "Not in the live state file, and no artifact records when it cleared.",
        None,
    )


def incident_view(
    artifact: LiveRunArtifact,
    incident: Incident,
    artifacts: Iterable[LiveRunArtifact],
    state: LiveStateFile | None,
) -> IncidentView:
    investigated = artifact.incident_id == incident.incident_id
    diagnosis = artifact.diagnosis if investigated else None
    outcome = "NOT_RUN"
    if diagnosis is not None:
        outcome = "DIAGNOSED" if diagnosis.status == "DIAGNOSED" else "ABSTAINED"
    status, note, changed_at = _condition(incident.incident_id, artifacts, state)
    return IncidentView(
        incident_id=incident.incident_id,
        run_id=artifact.run_id,
        title=incident.title,
        summary=incident.summary,
        status=incident.status,
        severity=incident.severity,
        affected_components=incident.affected_components,
        started_at=incident.started_at,
        detected_at=incident.detected_at,
        recorded_at=artifact.created_at,
        detection_rule_ids=incident.detection_rule_ids,
        source_mode=incident.run_mode,
        input_kind=incident.input_kind,
        investigated=investigated and artifact.investigation is not None,
        diagnosis_status=outcome,
        confidence_grade=diagnosis.confidence_grade if diagnosis is not None else None,
        condition_status=status,
        condition_note=note,
        condition_changed_at=changed_at,
    )


def availability(scan: ArtifactScan, location: str) -> ArtifactAvailability:
    latest = scan.artifacts[0] if scan.artifacts else None
    return ArtifactAvailability(
        location=location,
        directory_exists=scan.directory_exists,
        valid=len(scan.artifacts),
        invalid=[InvalidArtifactView(name=i.name, reason=i.reason) for i in scan.invalid],
        not_read=scan.not_read,
        runs_without_new_incident=sum(a.outcome == "NO_NEW_INCIDENT" for a in scan.artifacts),
        latest_run=(
            LatestRun(
                run_id=latest.run_id,
                recorded_at=latest.created_at,
                outcome=latest.outcome,
                incident_id=latest.incident_id,
            )
            if latest is not None
            else None
        ),
    )


def activity(artifacts: Sequence[LiveRunArtifact]) -> ActivityPayload:
    """Events whose time the artifacts recorded. No time is estimated."""

    events: list[ActivityView] = []
    for artifact in artifacts:
        run = artifact.run_id
        for incident_id, (owner, incident) in recorded_incidents([artifact]).items():
            events.append(
                ActivityView(
                    id=f"{incident_id}:opened",
                    t=incident.detected_at,
                    kind="incident",
                    text=f"Incident opened: {incident.title}",
                    incident_id=incident_id,
                    run_id=owner.run_id,
                )
            )
            events += [
                ActivityView(
                    id=f"{incident_id}:{signal.detection_id}",
                    t=signal.observed_at,
                    kind="signal",
                    text=f"{signal.rule_id} fired on {signal.component} "
                    f"({signal.metric} = {signal.value:g})",
                    incident_id=incident_id,
                    run_id=run,
                )
                for signal in incident.triggering_signals
            ]
        for poll in artifact.polls:
            events += [
                ActivityView(
                    id=f"{resolved.condition_key}:{resolved.last_incident_id}:cleared",
                    t=resolved.resolved_at,
                    kind="resolution",
                    text=f"Condition cleared on {resolved.component}",
                    incident_id=resolved.last_incident_id,
                    run_id=run,
                )
                for resolved in poll.resolved_conditions
            ]
        diagnosis = artifact.diagnosis
        if diagnosis is None:
            kind, text = "run", "Run recorded: no new incident"
        elif diagnosis.status == "DIAGNOSED":
            kind = "diagnosis"
            text = (
                f"Run recorded: {diagnosis.leading_hypothesis_label} "
                f"({diagnosis.confidence_grade} confidence)"
            )
        else:
            kind, text = "abstention", "Run recorded: diagnosis withheld, insufficient evidence"
        events.append(
            ActivityView(
                id=f"{run}:recorded",
                t=artifact.created_at,
                kind=kind,
                text=text,
                incident_id=artifact.incident_id,
                run_id=run,
            )
        )
    events.sort(key=lambda item: (item.t, item.id), reverse=True)
    return ActivityPayload(events=events[:MAX_ACTIVITY], truncated=len(events) > MAX_ACTIVITY)


def _independence(
    item: CollectedEvidence, others: Sequence[CollectedEvidence], artifact: LiveRunArtifact
) -> EvidenceIndependence:
    """Classify from recorded provenance only; a missing label is never independence."""

    shared: dict[str, list[str]] = {}
    for label, attribute in (
        ("source", "source_id"),
        ("emitter", "emitter_id"),
        ("lineage", "lineage_id"),
    ):
        value = getattr(item, attribute)
        matches = [
            other.retrieval_id
            for other in others
            if other.retrieval_id != item.retrieval_id
            and value
            and getattr(other, attribute) == value
        ]
        if matches:
            shared[f"{label} {value}"] = matches
    if shared:
        ids = sorted({match for matches in shared.values() for match in matches})
        return EvidenceIndependence(
            state="DEPENDENT",
            explanation=f"Shares {' and '.join(shared)} with {len(ids)} other retrieval(s) "
            "in this run.",
            shares_origin_with=ids,
        )
    if not (item.emitter_id and item.lineage_id):
        return EvidenceIndependence(
            state="UNKNOWN",
            explanation="Its emitter or lineage was not recorded, so its origin is not established.",
        )
    relations = [
        relation
        for assessment in (
            artifact.diagnosis.hypothesis_assessments if artifact.diagnosis is not None else []
        )
        for relation in assessment.origin_relations
        if item.lineage_id in (relation.lineage_a, relation.lineage_b)
    ]
    order = ["DEPENDENT", "UNKNOWN", "DECLARED_INDEPENDENT", "VERIFIED_INDEPENDENT"]
    if relations:
        weakest = min(relations, key=lambda relation: order.index(relation.state))
        return EvidenceIndependence(
            state=weakest.state,
            explanation=f"Weakest relation the diagnosis recorded for lineage {item.lineage_id}: "
            f"{weakest.lineage_a} and {weakest.lineage_b} ({weakest.basis}).",
        )
    return EvidenceIndependence(
        state="UNKNOWN",
        explanation="It shares no recorded origin with other evidence, but nothing establishes "
        "that it is independent.",
    )


def _fact_statement(fact: Fact, timeline: dict[str, str]) -> str:
    if fact.fact_type == "config_value":
        return f"{fact.attributes.get('path')} = {fact.attributes.get('value')}"
    if fact.fact_id in timeline:
        return timeline[fact.fact_id]
    return fact.derivation or fact.fact_type.replace("_", " ")


def investigation(
    artifact: LiveRunArtifact, incident: IncidentView, mask: Mask
) -> InvestigationPayload:
    result = artifact.investigation
    assert result is not None and artifact.incident is not None
    signals = artifact.incident.triggering_signals
    diagnosis = artifact.diagnosis
    statements = {entry.fact_id: entry.statement for entry in result.evidence_timeline}
    collected = sorted(
        e.retrieved_at for e in result.evidence if e.acquired_by == "investigation_gateway"
    )
    stages = [
        StageView(
            stage="signal_detected",
            t=min((s.observed_at for s in signals), default=None),
            title=f"{len(signals)} signal(s) detected",
            detail=", ".join(sorted({s.rule_id for s in signals})),
        ),
        StageView(
            stage="incident_created",
            t=artifact.incident.detected_at,
            title="Incident opened",
            detail=artifact.incident.title,
        ),
        StageView(
            stage="evidence_collected",
            t=collected[0] if collected else None,
            title=f"{len(result.evidence)} retrievals available as evidence",
            detail=f"{result.read_only_audit.gateway_calls} new read-only call(s) and "
            f"{result.read_only_audit.inherited_evidence_count} carried over from detection.",
        ),
        StageView(
            stage="facts_extracted",
            t=None,
            title=f"{len(result.facts)} facts extracted",
            detail="Each fact keeps a reference to the retrieval it came from.",
        ),
        StageView(
            stage="hypotheses_evaluated",
            t=None,
            title=f"{len(result.hypotheses)} hypotheses evaluated",
            detail=", ".join(h.hypothesis_id for h in result.hypotheses),
        ),
    ]
    if diagnosis is not None:
        diagnosed = diagnosis.status == "DIAGNOSED"
        stages.append(
            StageView(
                stage="diagnosis" if diagnosed else "abstention",
                t=artifact.created_at,
                title=(
                    f"Diagnosis issued at {diagnosis.confidence_grade}"
                    if diagnosed
                    else "Diagnosis withheld"
                ),
                detail=(diagnosis.leading_hypothesis_label or "Insufficient evidence")
                + ". Time shown is when the run was recorded.",
            )
        )
    return InvestigationPayload(
        incident=incident,
        signals=[
            signal_view(s, incident_id=incident.incident_id, run_id=artifact.run_id)
            for s in signals
        ],
        stages=stages,
        evidence=[
            EvidenceView(
                **item.model_dump(), independence=_independence(item, result.evidence, artifact)
            )
            for item in result.evidence
        ],
        facts=[
            FactView(
                fact_id=fact.fact_id,
                fact_type=fact.fact_type,
                classification=fact.classification,
                component=fact.component,
                timestamp=fact.timestamp,
                statement=mask(_fact_statement(fact, statements)),
                retrieval_ids=sorted({ref.retrieval_id for ref in fact.evidence_refs}),
            )
            for fact in result.facts
        ],
        hypotheses=result.hypotheses,
        supporting_evidence=result.supporting_evidence,
        contradicting_evidence=result.contradicting_evidence,
        missing_evidence=result.missing_evidence,
        assumptions=result.unresolved_assumptions,
        component_relationships=result.component_relationships,
        issues=result.issues,
        limitations=result.limitations,
        read_only_audit=result.read_only_audit,
    )


def diagnosis(artifact: LiveRunArtifact) -> DiagnosisPayload:
    result = artifact.diagnosis
    assert result is not None

    def facts(items: Iterable) -> list[DiagnosisFactView]:
        return [
            DiagnosisFactView(
                fact_id=item.fact_id,
                fact_type=item.fact_type,
                classification=item.classification,
                timestamp=item.timestamp,
                retrieval_ids=item.retrieval_ids,
            )
            for item in items
        ]

    return DiagnosisPayload(
        incident_id=result.incident_id,
        run_id=result.run_id,
        status=result.status,
        leading_hypothesis_id=result.leading_hypothesis_id,
        leading_hypothesis_label=result.leading_hypothesis_label,
        affected_components=result.affected_components,
        confidence_grade=result.confidence_grade,
        confidence_explanation=result.confidence_explanation,
        uncapped_confidence_grade=result.uncapped_confidence_grade,
        confidence_cap_reasons=result.confidence_cap_reasons,
        supporting_evidence=facts(result.supporting_evidence),
        contradicting_evidence=facts(result.contradicting_evidence),
        missing_evidence=result.missing_evidence,
        assumptions=result.unresolved_assumptions,
        abstention_reasons=result.abstention_reasons,
        hypothesis_assessments=result.hypothesis_assessments,
        competing_hypotheses=result.competing_hypotheses,
        claims=[
            ClaimView(claim_id=c.claim_id, claim_type=c.claim_type, statement=c.statement)
            for c in result.claims
        ],
        limitations=result.limitations,
        llm_used=result.llm_used,
        b1_complete=result.b1_complete,
    )


def _corroboration(artifact: LiveRunArtifact) -> CorroborationView | None:
    result = artifact.diagnosis
    if result is None or result.leading_hypothesis_id is None:
        return None
    for item in result.hypothesis_assessments:
        if item.hypothesis_id == result.leading_hypothesis_id:
            return CorroborationView(
                supporting_facts=item.supporting_fact_count,
                supporting_retrievals=item.distinct_retrieval_count,
                supporting_lineages=item.distinct_lineage_count,
                effective_origins=item.effective_origin_count,
                verified_independent_origins=item.verified_independent_origin_count,
            )
    return None


def fragility(artifact: LiveRunArtifact, incident_id: str) -> FragilityPayload:
    section = artifact.fragility if artifact.incident_id == incident_id else None
    result = section.result if section is not None else None
    corroboration = _corroboration(artifact) if artifact.incident_id == incident_id else None
    if result is None:
        if artifact.incident_id != incident_id:
            reason = "This incident was detected but not investigated, so nothing was analysed."
        elif section is None:
            reason = "This run was recorded without a stability analysis."
        else:
            reason = section.not_run_reason
        return FragilityPayload(
            incident_id=incident_id,
            status=None,
            not_run_reason=reason,
            corroboration=corroboration,
        )
    stability = result.removal_stability
    return FragilityPayload(
        incident_id=incident_id,
        status=stability.status,
        status_reason=stability.status_reason,
        condition=result.condition,
        metric_label=result.metric,
        baseline=result.baseline,
        counts=stability.counts,
        robustness_fraction=stability.survival_fraction,
        same_leader_fraction=stability.leader_fraction,
        independence_bounds=result.supporting_bounds,
        load_bearing_evidence=list(result.load_bearing),
        perturbations=[
            PerturbationView(
                perturbation_id=item.scenario.scenario_id,
                kind=item.scenario.removal.kind,
                target=item.scenario.removal.target,
                explanation=item.scenario.removal.explanation,
                same_effect_as=[f"{u.kind} {u.target}" for u in item.scenario.same_effect],
                removed_count=len(item.scenario.removal.removed_ids),
                remaining_count=item.scenario.removal.remaining_count,
                effect=item.effect,
                not_evaluated_reason=item.not_evaluated_reason,
            )
            for item in result.scenarios
        ],
        challenges=result.challenges,
        corroboration=corroboration,
        limitations=list(result.limitations),
    )


def audit(artifacts: Sequence[LiveRunArtifact], incident_id: str | None = None) -> AuditPayload:
    selected = [a for a in artifacts if incident_id is None or a.incident_id == incident_id]
    retrievals: list[RetrievalView] = []
    summaries = []
    for artifact in selected:
        for index, poll in enumerate(artifact.polls):
            summaries.append(poll.detection.read_only_audit)
            retrievals += [
                RetrievalView(
                    id=f"{artifact.run_id}:p{index}:{number}",
                    t=ref.retrieved_at,
                    run_id=artifact.run_id,
                    incident_id=artifact.incident_id,
                    # Same identity the investigation uses, so the two can be matched.
                    retrieval_id=InvestigationEvidenceRef.from_detection_ref(ref).retrieval_id,
                    stage="detection",
                    operation=ref.operation,
                    purpose=ref.purpose,
                    source_id=ref.source_id,
                    locator=ref.locator,
                    raw_sha256=ref.raw_sha256,
                    read_only_verified=ref.read_only_verified,
                )
                for number, ref in enumerate(poll.detection.evidence_refs)
            ]
        if artifact.investigation is None:
            continue
        summaries.append(artifact.investigation.read_only_audit)
        retrievals += [
            RetrievalView(
                id=f"{artifact.run_id}:i:{number}",
                t=item.retrieved_at,
                run_id=artifact.run_id,
                incident_id=artifact.incident_id,
                retrieval_id=item.retrieval_id,
                stage="investigation",
                operation=item.operation,
                purpose=item.purpose,
                source_id=item.source_id,
                locator=item.locator,
                raw_sha256=item.raw_sha256,
                read_only_verified=item.read_only_verified,
            )
            for number, item in enumerate(artifact.investigation.evidence)
            # Carried-over retrievals are already listed under detection.
            if item.acquired_by == "investigation_gateway"
        ]
    retrievals.sort(key=lambda item: (item.t, item.id), reverse=True)
    return AuditPayload(
        audit_mode="read-only HTTP GET gateways",
        # With no retrieval there is nothing verified, so an empty audit is not "verified".
        all_retrievals_read_only_verified=bool(retrievals)
        and all(item.read_only_verified for item in retrievals)
        and all(item.all_retrievals_read_only_verified for item in summaries),
        gateway_calls=sum(item.gateway_calls for item in summaries),
        blocked_attempts=sum(item.blocked_attempts for item in summaries),
        rejected_calls=sum(item.rejected_calls for item in summaries),
        runs=[
            RunAudit(
                run_id=a.run_id,
                incident_id=a.incident_id,
                recorded_at=a.created_at,
                detection=(a.incident_poll or a.poll).detection.read_only_audit,
                investigation=(
                    a.investigation.read_only_audit if a.investigation is not None else None
                ),
            )
            for a in selected
        ],
        retrievals=retrievals[:MAX_RETRIEVALS],
        truncated=len(retrievals) > MAX_RETRIEVALS,
    )
