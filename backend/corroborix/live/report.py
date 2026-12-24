"""Machine-readable and human-readable reports for local live runs (T6)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import LiveRunArtifact

LIVE_REPORT_SCHEMA_VERSION = "corroborix-live-report-v1"


def _dump(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value


def _evidence_lists(
    result: Any,
) -> tuple[list[Any], list[Any], list[Any], list[str]]:
    if result is None:
        return [], [], [], []
    return (
        [_dump(item) for item in result.supporting_evidence],
        [_dump(item) for item in result.contradicting_evidence],
        [_dump(item) for item in result.missing_evidence],
        list(result.unresolved_assumptions),
    )


def _supporting_and_contradicting(
    artifact: LiveRunArtifact,
) -> tuple[list[Any], list[Any], list[Any], list[str], dict[str, Any] | None]:
    # The report's top-level evidence sections show the full investigated
    # support/contradiction picture, including competing hypotheses when T5
    # abstains. Diagnosis-specific evidence is preserved separately.
    investigation_lists = _evidence_lists(artifact.investigation)
    diagnosis_lists = (
        _evidence_lists(artifact.diagnosis)
        if artifact.diagnosis is not None
        else None
    )
    if artifact.investigation is not None:
        supporting, contradicting, missing, assumptions = investigation_lists
    else:
        supporting, contradicting, missing, assumptions = (
            diagnosis_lists if diagnosis_lists is not None else ([], [], [], [])
        )
    diagnosis_evidence = None
    if diagnosis_lists is not None:
        diagnosis_evidence = {
            "supporting_evidence": diagnosis_lists[0],
            "contradicting_evidence": diagnosis_lists[1],
            "missing_evidence": diagnosis_lists[2],
            "assumptions": diagnosis_lists[3],
        }
    return (
        supporting,
        contradicting,
        missing,
        assumptions,
        diagnosis_evidence,
    )


def _fraction(value: Any) -> dict[str, int] | None:
    return None if value is None else _dump(value)


def _fragility_payload(artifact: LiveRunArtifact) -> dict[str, Any]:
    """The stability analysis, kept apart from the diagnosis it describes."""

    section = artifact.fragility
    if section is None or section.result is None:
        return {
            "enabled": section is not None and section.enabled,
            "status": None,
            "not_run_reason": (
                "This run was recorded without a stability analysis."
                if section is None
                else section.not_run_reason
            ),
        }
    result = section.result
    stability, counts = result.removal_stability, result.removal_stability.counts
    bounds = result.supporting_bounds
    return {
        "enabled": True,
        "status": stability.status,
        "status_reason": stability.status_reason,
        "instability_found": stability.instability_found,
        "scope": "conditional_on_original_detected_incident",
        "condition": result.condition,
        "metric": "observed_perturbation_survival_fraction",
        "metric_label": result.metric,
        "is_probability": result.is_probability,
        "report_only": True,
        "baseline": _dump(result.baseline),
        **_dump(counts),
        "scenario_budget": result.scenario_budget,
        "unit_count": result.unit_count,
        "robustness_fraction": _fraction(stability.survival_fraction),
        "same_leader_fraction": _fraction(stability.leader_fraction),
        "independence_bounds": (
            None
            if bounds is None
            else {
                "of": "supporting facts of the leading hypothesis",
                "lower": bounds.lower,
                "upper": bounds.upper,
                "mode": bounds.mode,
                "lower_witness": list(bounds.lower_witness),
                "upper_witness": list(bounds.upper_witness),
                "upper_cover": [list(part) for part in bounds.upper_cover],
            }
        ),
        "load_bearing_evidence": [_dump(item) for item in result.load_bearing],
        "perturbations": [
            {
                "perturbation_id": item.scenario.scenario_id,
                "type": item.scenario.removal.kind,
                "target": item.scenario.removal.target,
                "reason": item.scenario.removal.explanation,
                "same_effect_as": [
                    {"type": unit.kind, "target": unit.target}
                    for unit in item.scenario.same_effect
                ],
                "removal_closure": [_dump(fact) for fact in item.scenario.removal.removed],
                "empty_retrieval_ids": list(item.scenario.removal.empty_retrieval_ids),
                "removed_count": len(item.scenario.removal.removed_ids),
                "baseline_count": item.scenario.removal.baseline_count,
                "remaining_count": item.scenario.removal.remaining_count,
                "evaluated": item.effect is not None,
                "not_evaluated_reason": item.not_evaluated_reason,
                "effect": _dump(item.effect),
            }
            for item in result.scenarios
        ],
        "challenges": _dump(result.challenges),
        "limitations": list(result.limitations),
    }


def build_live_report(artifact: LiveRunArtifact) -> dict[str, Any]:
    """Build the report payload from one persisted live run artifact."""
    detection_poll = artifact.incident_poll or artifact.poll
    detection = detection_poll.detection
    supporting, contradicting, missing, assumptions, diagnosis_evidence = (
        _supporting_and_contradicting(artifact)
    )

    components: list[dict[str, Any]] = []
    if artifact.incident is not None:
        for component in artifact.incident.affected_components:
            components.append({"component": component, "role": "affected"})
    if artifact.investigation is not None:
        for relationship in artifact.investigation.component_relationships:
            components.append(
                {
                    "component": relationship.related_component,
                    "role": "related",
                    "incident_component": relationship.incident_component,
                    "basis": relationship.basis,
                    "shared_tokens": list(relationship.shared_tokens),
                    "evidence_fact_ids": list(relationship.evidence_fact_ids),
                }
            )

    diagnosis_payload: dict[str, Any] | None = None
    confidence_payload: dict[str, Any] | None = None
    if artifact.diagnosis is not None:
        diagnosis = artifact.diagnosis
        confidence_payload = {
            "grade": diagnosis.confidence_grade,
            "explanation": diagnosis.confidence_explanation,
        }
        diagnosis_payload = {
            "status": diagnosis.status,
            "confidence_grade": diagnosis.confidence_grade,
            "confidence_explanation": diagnosis.confidence_explanation,
            "leading_hypothesis_id": diagnosis.leading_hypothesis_id,
            "leading_hypothesis_label": diagnosis.leading_hypothesis_label,
            "affected_components": [
                _dump(item) for item in diagnosis.affected_components
            ],
            "supporting_evidence": [
                _dump(item) for item in diagnosis.supporting_evidence
            ],
            "contradicting_evidence": [
                _dump(item) for item in diagnosis.contradicting_evidence
            ],
            "missing_evidence": [_dump(item) for item in diagnosis.missing_evidence],
            "unresolved_assumptions": list(diagnosis.unresolved_assumptions),
            "abstention_reasons": list(diagnosis.abstention_reasons),
            "hypothesis_assessments": [
                _dump(item) for item in diagnosis.hypothesis_assessments
            ],
            "claims": [_dump(item) for item in diagnosis.claims],
            "limitations": list(diagnosis.limitations),
            "live_integration": diagnosis.live_integration,
            "llm_used": diagnosis.llm_used,
            "b1_complete": diagnosis.b1_complete,
        }

    detection_audit = _dump(detection.read_only_audit)
    investigation_audit = (
        _dump(artifact.investigation.read_only_audit)
        if artifact.investigation is not None
        else None
    )
    audit_values = [detection_audit]
    if investigation_audit is not None:
        audit_values.append(investigation_audit)
    all_verified = all(
        bool(value.get("all_retrievals_read_only_verified")) for value in audit_values
    )
    blocked_attempts = sum(int(value.get("blocked_attempts", 0)) for value in audit_values)
    rejected_calls = sum(int(value.get("rejected_calls", 0)) for value in audit_values)

    query_provenance = [
        _dump(record) for record in detection_poll.queries
    ]
    investigation_evidence = (
        [_dump(item) for item in artifact.investigation.evidence]
        if artifact.investigation is not None
        else []
    )
    detection_evidence = [_dump(item) for item in detection.evidence_refs]

    report: dict[str, Any] = {
        "schema_version": LIVE_REPORT_SCHEMA_VERSION,
        "report_mode": artifact.run_mode,
        "run_mode": artifact.run_mode,
        "input_kind": artifact.input_kind,
        "live_integration": artifact.live_integration,
        "run_id": artifact.run_id,
        "incident_id": artifact.incident_id,
        "outcome": artifact.outcome,
        "created_at": artifact.created_at,
        "poll_count": artifact.poll_count,
        "detection": {
            "poll_id": detection_poll.poll_id,
            "polled_at": detection_poll.polled_at,
            "window_start": detection_poll.window_start,
            "window_end": detection_poll.window_end,
            "lookback_s": detection_poll.lookback_s,
            "step_s": detection_poll.step_s,
            "run_id": detection.run_id,
            "detected_signals": [
                _dump(item) for item in detection.detected_signals
            ],
            "incidents": [_dump(item) for item in detection.incidents],
            "new_incidents": [
                _dump(item) for item in detection_poll.new_incidents
            ],
            "suppressed_conditions": [
                _dump(item) for item in detection_poll.suppressed_conditions
            ],
            "retained_conditions": [
                _dump(item) for item in detection_poll.retained_conditions
            ],
            "resolved_conditions": [
                _dump(item) for item in detection_poll.resolved_conditions
            ],
            "active_condition_count": detection_poll.active_condition_count,
            "query_coverage": dict(detection_poll.query_coverage),
            "insufficient_data": detection_poll.insufficient_data,
            "insufficient_metrics": list(detection_poll.insufficient_metrics),
            "queries": query_provenance,
            "issues": [_dump(item) for item in detection_poll.issues],
            "read_only_audit": detection_audit,
        },
        "components": components,
        "incident_summary": (
            {
                "incident_id": artifact.incident.incident_id,
                "run_id": artifact.incident.run_id,
                "status": artifact.incident.status,
                "severity": artifact.incident.severity,
                "title": artifact.incident.title,
                "summary": artifact.incident.summary,
                "started_at": artifact.incident.started_at,
                "detected_at": artifact.incident.detected_at,
                "affected_components": list(artifact.incident.affected_components),
                "detection_rule_ids": list(artifact.incident.detection_rule_ids),
                "input_kind": artifact.incident.input_kind,
                "run_mode": artifact.incident.run_mode,
            }
            if artifact.incident is not None
            else None
        ),
        "diagnosis": diagnosis_payload,
        "confidence": confidence_payload,
        "fragility": _fragility_payload(artifact),
        "supporting_evidence": supporting,
        "contradicting_evidence": contradicting,
        "missing_evidence": missing,
        "assumptions": assumptions,
        "diagnosis_evidence": diagnosis_evidence,
        "investigation_evidence": (
            {
                "supporting_evidence": [
                    _dump(item) for item in artifact.investigation.supporting_evidence
                ],
                "contradicting_evidence": [
                    _dump(item) for item in artifact.investigation.contradicting_evidence
                ],
                "missing_evidence": [
                    _dump(item) for item in artifact.investigation.missing_evidence
                ],
                "assumptions": list(artifact.investigation.unresolved_assumptions),
                "hypotheses": [
                    _dump(item) for item in artifact.investigation.hypotheses
                ],
                "component_relationships": [
                    _dump(item)
                    for item in artifact.investigation.component_relationships
                ],
                "issues": [_dump(item) for item in artifact.investigation.issues],
                "limitations": list(artifact.investigation.limitations),
            }
            if artifact.investigation is not None
            else None
        ),
        "provenance": {
            "detection_evidence_refs": detection_evidence,
            "detection_queries": query_provenance,
            "investigation_evidence": investigation_evidence,
            "telemetry_stack": dict(artifact.telemetry_stack),
        },
        "read_only_audit": {
            "audit_mode": "read-only HTTP GET gateways",
            "detection": detection_audit,
            "investigation": investigation_audit,
            "all_retrievals_read_only_verified": all_verified,
            "blocked_attempts": blocked_attempts,
            "rejected_calls": rejected_calls,
        },
        "deferred_features": list(artifact.deferred_features),
        "artifact": _dump(artifact),
    }
    return report


def _md(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _fraction_text(value: dict[str, int] | None) -> str:
    return "none" if value is None else f"{value['numerator']}/{value['denominator']}"


def _outcome_text(value: dict[str, Any]) -> str:
    if value["leading_hypothesis_id"] is None:
        return "abstained"
    return f"{value['leading_hypothesis_id']}, {value['confidence_grade']}"


def _fragility_lines(section: dict[str, Any]) -> list[str]:
    lines = ["## Diagnosis stability (report-only)", ""]
    if section["status"] is None:
        return [*lines, f"Not evaluated: {_md(section['not_run_reason'])}", ""]
    bounds = section["independence_bounds"]
    lines += [
        "How the diagnosis above responds when evidence is removed. It does not change the "
        "diagnosis or its grade.",
        "",
        f"- **Status:** `{section['status']}`. {_md(section['status_reason'])}",
        f"- **Same leading hypothesis and exact grade:** "
        f"{_fraction_text(section['robustness_fraction'])} ({section['metric_label']})",
        f"- **Same leading hypothesis, any grade:** "
        f"{_fraction_text(section['same_leader_fraction'])}",
        f"- **Removals:** {section['applicable']} distinct, {section['evaluated']} evaluated, "
        f"{section['skipped']} skipped",
        "- **Independent origins behind the diagnosis:** "
        + ("not applicable" if bounds is None else f"{bounds['lower']} to {bounds['upper']}"),
        f"- **Scope:** {section['condition']}",
        "",
        "### Load-bearing evidence",
        "",
    ]
    if section["load_bearing_evidence"]:
        lines += ["| Category | Removed | Fact types | Result | Why |", "|---|---|---|---|---|"]
        lines += [
            f"| {item['category']} | {item['kind'].lower()} `{_md(item['target'])}` "
            f"| {_md(', '.join(item['fact_types']))} | {_md(_outcome_text(item['result']))} "
            f"| {_md(item['explanation'])} |"
            for item in section["load_bearing_evidence"]
        ]
    else:
        lines.append("No evaluated removal changed the diagnosis.")
    lines += ["", "### Trust challenges (not part of the fractions)", ""]
    for item in section["challenges"]["results"]:
        effect = item["effect"]
        outcome = (
            f"not applicable. {item['not_applicable_reason']}"
            if effect is None
            else ("no change" if effect["survived"] else _outcome_text(effect["diagnosis"]))
        )
        lines.append(f"- {_md(item['explanation'])} Result: {_md(outcome)}")
    if not section["challenges"]["results"]:
        lines.append("No declared independence or completeness claim could be withdrawn.")
    lines += ["", "### Limits of this analysis", ""]
    lines += [f"- {_md(item)}" for item in section["limitations"]]
    return [*lines, ""]


def render_live_report_markdown(report: dict[str, Any]) -> str:
    """Render one report dictionary as deterministic Markdown."""
    lines: list[str] = []
    lines.append("# Corroborix Live Run Report")
    lines.append("")
    lines.append(f"- **Report mode:** `{report['report_mode']}`")
    lines.append(f"- **Run ID:** `{report['run_id']}`")
    lines.append(f"- **Incident ID:** `{report.get('incident_id') or 'none'}`")
    lines.append(f"- **Input kind:** `{report['input_kind']}`")
    lines.append(f"- **Outcome:** `{report['outcome']}`")
    lines.append(f"- **Live integration:** `{str(report['live_integration']).lower()}`")
    lines.append(f"- **Created at:** `{report['created_at']}`")
    lines.append("")

    detection = report["detection"]
    lines.append("## Detection")
    lines.append("")
    lines.append(f"- **Poll ID:** `{detection['poll_id']}`")
    lines.append(f"- **Polled at:** `{detection['polled_at']}`")
    lines.append(
        f"- **Detection window:** `{detection['window_start']}` to "
        f"`{detection['window_end']}` (lookback {detection['lookback_s']}s, "
        f"step {detection['step_s']}s)"
    )
    lines.append(f"- **Active tracked conditions:** {detection['active_condition_count']}")
    lines.append(f"- **Insufficient data reported:** `{str(detection['insufficient_data']).lower()}`")
    if detection["insufficient_metrics"]:
        lines.append(
            "- **Metrics with incomplete coverage:** "
            + ", ".join(f"`{item}`" for item in detection["insufficient_metrics"])
        )
    lines.append(f"- **Suppressed continuing conditions:** {len(detection['suppressed_conditions'])}")
    lines.append(f"- **Retained incomplete conditions:** {len(detection['retained_conditions'])}")
    lines.append(f"- **Resolved conditions:** {len(detection['resolved_conditions'])}")
    lines.append("")

    lines.append("### Detected signals")
    lines.append("")
    if detection["detected_signals"]:
        lines.append(
            "| Rule | Metric | Component | Observed at | Value | Comparator | Threshold | Severity | Source timestamp |"
        )
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for signal in detection["detected_signals"]:
            lines.append(
                "| "
                + " | ".join(
                    [
                        _md(signal.get("rule_id")),
                        _md(signal.get("metric")),
                        _md(signal.get("component")),
                        _md(signal.get("observed_at")),
                        _md(signal.get("value")),
                        _md(signal.get("comparator")),
                        _md(signal.get("threshold")),
                        _md(signal.get("severity")),
                        _md(signal.get("source_timestamp")),
                    ]
                )
                + " |"
            )
    else:
        lines.append("No detected signals in this poll.")
    lines.append("")

    lines.append("### Live queries and coverage")
    lines.append("")
    if detection["queries"]:
        lines.append(
            "| Metric | Status | Samples | Source | Locator | Retrieved at | Raw SHA-256 |"
        )
        lines.append("|---|---|---|---|---|---|---|")
        for record in detection["queries"]:
            lines.append(
                "| "
                + " | ".join(
                    [
                        _md(record.get("metric")),
                        _md(record.get("status")),
                        _md(record.get("samples_collected")),
                        _md(record.get("source_id")),
                        _md(record.get("locator")),
                        _md(record.get("retrieved_at")),
                        _md(record.get("raw_sha256")),
                    ]
                )
                + " |"
            )
    else:
        lines.append("No live queries were recorded.")
    lines.append("")

    if detection["suppressed_conditions"]:
        lines.append("### Suppressed duplicate incidents")
        lines.append("")
        for item in detection["suppressed_conditions"]:
            lines.append(
                f"- Condition `{item.get('condition_key')}` on `{item.get('component')}` "
                f"suppressed at `{item.get('suppressed_at')}`; tracked by first incident "
                f"`{item.get('incident_id')}` (poll count {item.get('poll_count')})."
            )
        lines.append("")

    if detection["retained_conditions"]:
        lines.append("### Retained incomplete conditions")
        lines.append("")
        for item in detection["retained_conditions"]:
            lines.append(
                f"- Condition `{item.get('condition_key')}` retained: {item.get('reason')}"
            )
        lines.append("")

    if detection["issues"]:
        lines.append("### Detection issues")
        lines.append("")
        for item in detection["issues"]:
            lines.append(f"- `{item.get('code')}`: {item.get('message')}")
        lines.append("")

    lines.append("## Components")
    lines.append("")
    if report["components"]:
        for item in report["components"]:
            if item.get("role") == "related":
                lines.append(
                    f"- `{item.get('component')}` (related to "
                    f"`{item.get('incident_component')}`): {item.get('basis')}"
                )
            else:
                lines.append(f"- `{item.get('component')}` ({item.get('role')})")
    else:
        lines.append("No incident components were identified.")
    lines.append("")

    lines.append("## Diagnosis")
    lines.append("")
    diagnosis = report.get("diagnosis")
    if diagnosis is None:
        lines.append("Diagnosis was not run because no new live incident was created.")
    else:
        lines.append(f"- **Status:** `{diagnosis['status']}`")
        lines.append(f"- **Confidence grade:** `{diagnosis['confidence_grade']}`")
        lines.append(
            f"- **Leading hypothesis:** `{diagnosis.get('leading_hypothesis_id') or 'none'}`"
            + (
                f" — {diagnosis.get('leading_hypothesis_label')}"
                if diagnosis.get("leading_hypothesis_label")
                else ""
            )
        )
        lines.append(
            f"- **Confidence explanation:** {diagnosis.get('confidence_explanation')}"
        )
        lines.append(
            f"- **Live integration:** `{str(diagnosis.get('live_integration')).lower()}`"
        )
        lines.append(f"- **LLM used:** `{str(diagnosis.get('llm_used')).lower()}`")
        lines.append(f"- **B1 complete:** `{str(diagnosis.get('b1_complete')).lower()}`")
        diagnosis_evidence = report.get("diagnosis_evidence")
        if diagnosis_evidence is not None:
            lines.append(
                "- **Diagnosis-specific evidence counts:** "
                f"supporting={len(diagnosis_evidence.get('supporting_evidence', []))}, "
                f"contradicting facts={len(diagnosis_evidence.get('contradicting_evidence', []))}, "
                f"missing={len(diagnosis_evidence.get('missing_evidence', []))}, "
                f"assumptions={len(diagnosis_evidence.get('assumptions', []))}"
            )
        for item in diagnosis.get("hypothesis_assessments", []):
            if item.get("raw_contradicting_link_count"):
                skipped = item.get("redundant_contradiction_predicate_ids")
                lines.append(
                    f"- **Contradicting links for `{item['hypothesis_id']}`:** "
                    f"{item['contradicting_link_count']} effective (counted), "
                    f"{item['raw_contradicting_link_count']} raw"
                    + (f"; not counted again: {', '.join(skipped)}" if skipped else "")
                )
        if diagnosis.get("abstention_reasons"):
            lines.append("- **Abstention reasons:**")
            for reason in diagnosis["abstention_reasons"]:
                lines.append(f"  - {reason}")
        if diagnosis.get("limitations"):
            lines.append("- **Diagnosis limitations:**")
            for limitation in diagnosis["limitations"]:
                lines.append(f"  - {limitation}")
    lines.append("")

    lines += _fragility_lines(report["fragility"])

    lines.append("## Supporting evidence")
    lines.append("")
    if report["supporting_evidence"]:
        for item in report["supporting_evidence"]:
            lines.append(f"- `{json.dumps(item, sort_keys=True, ensure_ascii=False)}`")
    else:
        lines.append("None recorded.")
    lines.append("")

    lines.append("## Contradicting evidence")
    lines.append("")
    if report["contradicting_evidence"]:
        for item in report["contradicting_evidence"]:
            lines.append(f"- `{json.dumps(item, sort_keys=True, ensure_ascii=False)}`")
    else:
        lines.append("None recorded.")
    lines.append("")

    lines.append("## Missing evidence")
    lines.append("")
    if report["missing_evidence"]:
        for item in report["missing_evidence"]:
            lines.append(f"- `{json.dumps(item, sort_keys=True, ensure_ascii=False)}`")
    else:
        lines.append("None recorded.")
    lines.append("")

    lines.append("## Assumptions")
    lines.append("")
    if report["assumptions"]:
        for item in report["assumptions"]:
            lines.append(f"- {item}")
    else:
        lines.append("None recorded.")
    lines.append("")

    audit = report["read_only_audit"]
    lines.append("## Read-only audit")
    lines.append("")
    lines.append(f"- **Audit mode:** {audit['audit_mode']}")
    lines.append(
        "- **All retrievals read-only verified:** "
        f"`{str(audit['all_retrievals_read_only_verified']).lower()}`"
    )
    lines.append(f"- **Blocked attempts:** {audit['blocked_attempts']}")
    lines.append(f"- **Rejected calls:** {audit['rejected_calls']}")
    lines.append(f"- **Detection gateway calls:** {audit['detection']['gateway_calls']}")
    if audit.get("investigation") is not None:
        lines.append(
            f"- **Investigation gateway calls:** {audit['investigation']['gateway_calls']}"
        )
        lines.append(
            "- **Inherited incident retrievals:** "
            f"{audit['investigation']['inherited_evidence_count']}"
        )
    lines.append("")

    provenance = report["provenance"]
    lines.append("## Provenance")
    lines.append("")
    for key, value in sorted(provenance.get("telemetry_stack", {}).items()):
        lines.append(f"- **{key}:** {value}")
    lines.append(
        f"- **Detection evidence references recorded:** {len(provenance['detection_evidence_refs'])}"
    )
    lines.append(
        f"- **Investigation evidence retrievals recorded:** {len(provenance['investigation_evidence'])}"
    )
    for item in provenance["investigation_evidence"]:
        lines.append(
            f"  - `{item.get('retrieval_id')}` source=`{item.get('source_id')}` "
            f"locator=`{item.get('locator')}` retrieved_at=`{item.get('retrieved_at')}` "
            f"sha256=`{item.get('raw_sha256')}` read_only_verified="
            f"`{str(item.get('read_only_verified')).lower()}`"
        )
    lines.append("")

    lines.append("## Deferred features")
    lines.append("")
    for item in report["deferred_features"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def write_live_report(
    report: dict[str, Any],
    output_dir: str | Path,
    stem: str | None = None,
    *,
    formats: str = "both",
) -> dict[str, Path]:
    """Write report files and return the written paths by format."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    base = stem or f"{report['run_id']}.report"
    if formats not in {"json", "md", "both"}:
        raise ValueError("formats must be 'json', 'md' or 'both'")
    written: dict[str, Path] = {}
    if formats in {"json", "both"}:
        json_path = directory / f"{base}.json"
        payload = json.dumps(
            report, sort_keys=True, indent=2, ensure_ascii=False, default=str
        ) + "\n"
        temporary = json_path.with_name(json_path.name + ".tmp")
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(json_path)
        written["json"] = json_path
    if formats in {"md", "both"}:
        md_path = directory / f"{base}.md"
        md_text = render_live_report_markdown(report)
        temporary = md_path.with_name(md_path.name + ".tmp")
        temporary.write_text(md_text, encoding="utf-8")
        temporary.replace(md_path)
        written["md"] = md_path
    return written


__all__ = [
    "LIVE_REPORT_SCHEMA_VERSION",
    "build_live_report",
    "render_live_report_markdown",
    "write_live_report",
]
