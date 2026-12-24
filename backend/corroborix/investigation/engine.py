"""Gateway-backed evidence investigation and competing-hypothesis evaluation (T4)."""

from __future__ import annotations

import fnmatch
import json
import math
import re
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from corroborix.detection.models import Incident, timestamp_sort_key
from corroborix.gateway import GatewayError, GatewayResult, ReadOnlyGateway
from corroborix.schemas.enums import Purpose

from corroborix.detection.rules import compare
from corroborix.independence import IndependenceConfig, independent_count
from corroborix.investigation.coverage import (
    PREFIX as HISTORY_UNPROVEN,
)
from corroborix.investigation.coverage import ChangeCoverage, read_change_coverage
from .config import (
    METRIC_KINDS,
    DerivationRule,
    HypothesisTemplates,
    PredicateRule,
    SourceRule,
    WhereCondition,
    load_hypothesis_templates,
)
from .extractors import PARSERS
from .metric_checks import evaluate_metric_predicate
from .models import (
    CollectedEvidence,
    ComponentRelationship,
    Fact,
    HypothesisEvaluation,
    HypothesisLink,
    IncidentReference,
    InvestigationAuditSummary,
    InvestigationEvidenceRef,
    InvestigationIssue,
    InvestigationResult,
    MissingEvidence,
    TimelineEntry,
    canonical_json,
    deterministic_fact_id,
)
from .snapshot import (
    MANIFEST_RULE_ID,
    CapturedRetrieval,
    InvestigationSnapshot,
    SnapshotError,
)

MANIFEST_LOCATOR = "manifest.json"
MANIFEST_SCHEMA_VERSION = "mvp-bundle-v1"
LIVE_MANIFEST_SCHEMA_VERSION = "mvp-live-evidence-manifest-v1"
INPUT_KIND = "recorded_replay_bundle"
LIVE_INPUT_KIND = "live_telemetry_http"
LIVE_MANIFEST_SOURCE_ID = "live-evidence-manifest"
DEFAULT_TEMPLATES_PATH = (
    Path(__file__).resolve().parents[2] / "examples" / "hypotheses.yaml"
)
INCIDENT_RULE_ID = "incident-detection"
WITHHELD_NOTE = "Evidence was withheld for this evaluation; it is not evidence of absence."
_STATEMENT_FIELD = re.compile(r"\{(left|right)\.([A-Za-z0-9_.-]+)\}")


def _non_blank(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _dedupe_issues(issues: list[InvestigationIssue]) -> list[InvestigationIssue]:
    unique: dict[str, InvestigationIssue] = {}
    for issue in issues:
        key = canonical_json(issue.model_dump(mode="json"))
        unique.setdefault(key, issue)
    return sorted(
        unique.values(),
        key=lambda item: (
            item.code,
            item.source_rule_id or "",
            item.locator or "",
            item.record_ref or "",
            item.message,
            canonical_json(item.details),
        ),
    )


def _dedupe_missing(items: list[MissingEvidence]) -> list[MissingEvidence]:
    unique: dict[str, MissingEvidence] = {}
    for item in items:
        key = canonical_json(item.model_dump(mode="json"))
        unique.setdefault(key, item)
    return sorted(
        unique.values(),
        key=lambda item: (
            item.evidence_type,
            item.evidence_id,
            item.fact_type or "",
            item.reason,
        ),
    )


def _unique_refs(
    refs: list[InvestigationEvidenceRef],
) -> list[InvestigationEvidenceRef]:
    unique: dict[str, InvestigationEvidenceRef] = {}
    for ref in refs:
        unique.setdefault(ref.retrieval_id, ref)
    return [unique[key] for key in sorted(unique)]


def _timeline_sort_key(timestamp: str) -> str:
    try:
        return timestamp_sort_key(timestamp)
    except ValueError:
        return timestamp


def _fact_sort_key(fact: Fact) -> tuple[str, str, str, str, str]:
    return (
        fact.fact_type,
        fact.component or "",
        _timeline_sort_key(fact.timestamp) if fact.timestamp else "",
        fact.fact_id,
        fact.classification,
    )


def _attr(fact: Fact, field: str) -> Any:
    current: Any = fact.attributes
    for part in field.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            current = None
            break
    if current is None and field in {"timestamp", "component", "value", "fact_type"}:
        return getattr(fact, field)
    return current


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    parsed = float(value)
    return parsed if math.isfinite(parsed) else None


_RESOURCE_TOKEN = re.compile(r"[A-Za-z0-9]+")
_RESOURCE_ALIASES = {
    "db": "database",
    "dbs": "database",
    "databases": "database",
    "conn": "connection",
    "conns": "connection",
    "connections": "connection",
}
_GENERIC_RESOURCE_TOKENS = {
    "api",
    "app",
    "application",
    "config",
    "configuration",
    "http",
    "https",
    "listen",
    "max",
    "min",
    "ms",
    "p50",
    "p95",
    "p99",
    "pipeline",
    "port",
    "rate",
    "request",
    "response",
    "s",
    "service",
    "status",
    "timeout",
    "worker",
}


def _resource_tokens(value: Any) -> set[str]:
    """Return normalized resource-domain tokens for generic token matching."""
    if value is None:
        return set()
    tokens: set[str] = set()
    for raw in _RESOURCE_TOKEN.findall(str(value).lower()):
        token = _RESOURCE_ALIASES.get(raw, raw)
        if token.endswith("ies") and len(token) > 4:
            token = f"{token[:-3]}y"
        elif token.endswith("s") and not token.endswith("ss") and len(token) > 3:
            token = token[:-1]
        token = _RESOURCE_ALIASES.get(token, token)
        if token and token not in _GENERIC_RESOURCE_TOKENS:
            tokens.add(token)
    return tokens


def _normalized_scalar(value: Any) -> tuple[str, Any]:
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if math.isfinite(number):
            return ("number", number)
    if isinstance(value, str):
        stripped = value.strip()
        try:
            number = float(stripped)
        except ValueError:
            return ("text", stripped.casefold())
        if math.isfinite(number):
            return ("number", number)
        return ("text", stripped.casefold())
    if value is None:
        return ("none", None)
    return ("json", canonical_json(value))


def _observation_key(fact: Fact) -> str:
    attributes = {
        key: value
        for key, value in fact.attributes.items()
        if key not in {"line_number", "series_index", "sample_index"}
    }
    return canonical_json(
        [fact.fact_type, fact.component, fact.timestamp, fact.value, attributes]
    )


def _dedupe_observations(facts: list[Fact]) -> list[Fact]:
    unique: dict[str, Fact] = {}
    for fact in sorted(facts, key=lambda item: item.fact_id):
        unique.setdefault(_observation_key(fact), fact)
    return list(unique.values())


def _provenance_sets(facts: list[Fact]) -> tuple[set[str], set[str]]:
    sources: set[str] = set()
    lineages: set[str] = set()
    for fact in facts:
        for ref in fact.evidence_refs:
            sources.add(ref.source_id)
            lineages.add(ref.lineage_id or ref.source_id)
    return sources, lineages


_WINDOW_OPS = {
    "within_s_before_first_detection",
    "no_older_than_s_before_first_detection",
}
_FIRST_DETECTION_OPS = _WINDOW_OPS | {"after_first_detection"}
# Fact types read from a rolling stream, whose start may not reach back far enough.
_STREAM_FACT_TYPES = {"log_event"}
_ABNORMAL_LEVELS = {"WARN", "ERROR"}


def _instant(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp to UTC, or None if missing or invalid."""

    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(timestamp_sort_key(value).replace("Z", "+00:00"))
    except ValueError:
        return None


@dataclass
class PredicateOutcome:
    status: Literal["MATCH", "CONTRADICT", "UNKNOWN"]
    matched_facts: list[Fact]
    explanation: str
    coverage_complete: bool
    base_rule_ids: list[str]
    missing_rule_ids: list[str]


# A recovery statement is accepted only in a closed, plain form. Any other wording
# (negated, hedged, partial, conditional or simply unfamiliar) is not an affirmation.
_RECOVERY_SUBJECT_WORDS = frozenset(
    "the service system application app api server instance component connection "
    "connections pool database db queue cache dependency latency".split()
)


def _is_recovery_condition(condition: WhereCondition) -> bool:
    return (
        condition.op == "contains"
        and condition.field == "message"
        and str(condition.value).lower() == "recovered"
    )


def _affirms_recovery(message: Any, component: str | None) -> bool:
    if not isinstance(message, str):
        return False
    words = message.strip().lower().rstrip(".!").split()
    if words[-2:] == ["recovered:", "true"]:
        words[-2:] = ["recovered"]
    elif words[-1:] in (["recovered=true"], ["successfully"]):
        words[-1:] = ["recovered"] if words[-1] == "recovered=true" else []
    if not words or words.pop() != "recovered":
        return False
    if words[-1:] == ["now"]:
        words.pop()
    if words[-1:] in (["has"], ["have"]):
        words.pop()
        if not words:
            return False
    allowed = _RECOVERY_SUBJECT_WORDS | {(component or "").lower()}
    return all(word in allowed for word in words)


class InvestigationEngine:
    """Collect evidence and evaluate competing hypotheses through a read-only gateway."""

    def __init__(
        self,
        incident: Incident,
        gateway: ReadOnlyGateway | None,
        templates: HypothesisTemplates,
        *,
        manifest_locator: str = MANIFEST_LOCATOR,
        manifest_source_id: str | None = None,
        independence: IndependenceConfig | None = None,
    ) -> None:
        # No configuration means every distinct pair of origins stays UNKNOWN.
        self._independence = independence or IndependenceConfig()
        self._incident = incident
        self._gateway = gateway
        self._templates = templates
        self._rules = templates.investigation
        self._manifest_locator = manifest_locator
        self._manifest_source_id = (
            manifest_source_id
            if manifest_source_id is not None
            else (
                "bundle-manifest"
                if manifest_locator == MANIFEST_LOCATOR
                else LIVE_MANIFEST_SOURCE_ID
            )
        )

    def _first_detection(self) -> tuple[str, datetime] | None:
        """Earliest triggering observation, or None if any timestamp is unusable."""

        parsed = [
            (instant, signal.observed_at)
            for signal in self._incident.triggering_signals
            if (instant := _instant(signal.observed_at)) is not None
        ]
        if not parsed or len(parsed) != len(self._incident.triggering_signals):
            return None
        instant, raw = min(parsed)
        return raw, instant

    def run(self) -> InvestigationResult:
        return self.evaluate(self.capture())

    def capture(self) -> InvestigationSnapshot:
        """Perform every retrieval and freeze the outcomes. Nothing else reads."""

        if self._gateway is None:
            raise SnapshotError("capturing evidence requires a gateway")
        audit_start = len(self._gateway.audit_events)
        manifest = self._capture_retrieval(
            MANIFEST_RULE_ID, 0, self._manifest_locator, source_id=self._manifest_source_id
        )
        retrievals = [manifest]
        # Parsed here only to learn which sources to read; evaluation parses it again.
        sources_by_kind = self._collect_manifest(manifest, [], [], [])[1]
        for rule in self._rules.source_rules:
            if not rule.enabled or sources_by_kind is None:
                continue
            for index, entry in enumerate(self._select_sources(rule, sources_by_kind)):
                retrievals.append(
                    self._capture_retrieval(
                        rule.id,
                        index,
                        entry["locator"],
                        source_id=entry.get("source_id"),
                        emitter_id=entry.get("emitter_id"),
                        lineage_id=entry.get("lineage_id"),
                    )
                )
        return InvestigationSnapshot.build(
            incident=self._incident,
            templates=self._templates,
            independence=self._independence,
            manifest_locator=self._manifest_locator,
            manifest_source_id=self._manifest_source_id,
            retrievals=retrievals,
            audit_events=self._gateway.audit_events[audit_start:],
        )

    def _capture_retrieval(
        self,
        source_rule_id: str,
        entry_index: int,
        locator: str,
        *,
        source_id: str | None,
        emitter_id: str | None = None,
        lineage_id: str | None = None,
    ) -> CapturedRetrieval:
        assert self._gateway is not None
        try:
            result: GatewayResult = self._gateway.call(
                "read_text",
                locator,
                source_id=source_id,
                purpose=Purpose.DISCOVER,
                emitter_id=emitter_id,
                lineage_id=lineage_id,
            )
        except GatewayError as exc:
            return CapturedRetrieval(
                source_rule_id, entry_index, error_type=type(exc).__name__, error=str(exc)
            )
        return CapturedRetrieval(
            source_rule_id, entry_index, provenance=result.provenance, content=result.content
        )

    @staticmethod
    def evaluate(
        snapshot: InvestigationSnapshot,
        *,
        withheld_facts: Collection[str] = (),
        withheld_retrievals: Collection[str] = (),
        withdrawn_coverage: Collection[str] = (),
    ) -> InvestigationResult:
        """Rebuild an investigation from a snapshot alone, without any retrieval.

        Each call uses a new engine, without a gateway, over private input copies,
        so evaluations cannot affect one another or the caller's objects.

        Withheld facts are treated as not available, never as absent. The incident and
        its first detection time stay fixed. See ``_withhold``.

        ``withdrawn_coverage`` names change-history retrievals whose own claim to be
        complete is not trusted. Their records are kept.
        """

        inputs = snapshot.inputs()
        engine = InvestigationEngine(
            inputs.incident,
            None,
            inputs.templates,
            manifest_locator=snapshot.manifest_locator,
            manifest_source_id=snapshot.manifest_source_id,
            independence=inputs.independence,
        )
        return engine._evaluate(
            snapshot,
            inputs.audit_events,
            frozenset(withheld_facts),
            frozenset(withheld_retrievals),
            frozenset(withdrawn_coverage),
        )

    def _evaluate(
        self,
        snapshot: InvestigationSnapshot,
        audit_events: tuple[dict[str, Any], ...],
        withheld_facts: frozenset[str],
        withheld_retrievals: frozenset[str],
        withdrawn_coverage: frozenset[str],
    ) -> InvestigationResult:
        self._change_coverage: dict[str, list[ChangeCoverage]] = defaultdict(list)
        self._withdrawn_coverage = withdrawn_coverage
        change_rules = {
            rule.id for rule in self._rules.source_rules if rule.parser == "change_records"
        }
        issues: list[InvestigationIssue] = []
        missing: list[MissingEvidence] = []
        evidence: list[CollectedEvidence] = []
        facts: list[Fact] = []
        source_success: dict[str, bool] = {INCIDENT_RULE_ID: True}
        missing_source_locs: dict[str, list[str]] = defaultdict(list)

        facts.extend(self._incident_facts())
        facts_by_rule = {INCIDENT_RULE_ID: {fact.fact_id for fact in facts}}

        (
            manifest_evidence,
            sources_by_kind,
            manifest_input_kind,
            manifest_run_mode,
            manifest_live,
        ) = self._collect_manifest(
            snapshot.retrieval(MANIFEST_RULE_ID, 0), evidence, issues, missing
        )
        del manifest_evidence

        for rule in self._rules.source_rules:
            if not rule.enabled:
                continue
            if sources_by_kind is None:
                source_success[rule.id] = False
                locators = [rule.locator] if rule.locator else []
                self._record_missing_source(
                    rule,
                    "Bundle manifest was unavailable, so source selection could not run.",
                    locators,
                    missing,
                    missing_source_locs,
                )
                issues.append(
                    InvestigationIssue(
                        code="SOURCE_SELECTION_UNAVAILABLE",
                        message="Source rule could not select evidence without a valid manifest.",
                        source_rule_id=rule.id,
                        locator=rule.locator,
                    )
                )
                continue
            entries = self._select_sources(rule, sources_by_kind)
            if not entries:
                source_success[rule.id] = False
                locators = [rule.locator] if rule.locator else []
                self._record_missing_source(
                    rule,
                    "No manifest source matched the configured source rule.",
                    locators,
                    missing,
                    missing_source_locs,
                )
                issues.append(
                    InvestigationIssue(
                        code="MISSING_EVIDENCE_SOURCE",
                        message="No manifest source matched the configured source rule.",
                        source_rule_id=rule.id,
                        locator=rule.locator,
                        details={
                            "source_kind": rule.source_kind,
                            "locator_glob": rule.locator_glob,
                        },
                    )
                )
                continue

            rule_complete = True
            facts_before = len(facts)
            for index, entry in enumerate(entries):
                retrieved = self._read_source_entry(
                    snapshot.retrieval(rule.id, index),
                    entry,
                    rule,
                    evidence,
                    facts,
                    issues,
                    missing,
                    missing_source_locs,
                )
                if not retrieved:
                    rule_complete = False
            source_success[rule.id] = rule_complete
            facts_by_rule[rule.id] = {fact.fact_id for fact in facts[facts_before:]}

        histories = {item.retrieval_id for item in evidence if item.source_rule_id in change_rules}
        if unknown := withdrawn_coverage - histories:
            raise SnapshotError(f"no change history was read in: {', '.join(sorted(unknown))}")
        inherited_evidence_count = self._carry_forward_incident_evidence(evidence)
        facts.extend(self._derive_facts(facts, issues))
        facts = sorted(facts, key=_fact_sort_key)
        relationships, related_components = self._infer_component_relationships(facts)

        outcomes = {
            predicate.id: self._evaluate_predicate(
                predicate, facts, source_success, related_components
            )
            for predicate in self._rules.predicates
        }
        if withheld_facts or withheld_retrievals:
            facts, relationships, outcomes = self._withhold(
                withheld_facts,
                withheld_retrievals,
                facts,
                facts_by_rule,
                related_components,
                outcomes,
                source_success,
                evidence,
                missing,
                missing_source_locs,
            )
        hypotheses, supporting, contradicting, predicate_missing, assumptions = (
            self._evaluate_hypotheses(outcomes, source_success, missing_source_locs)
        )
        missing.extend(predicate_missing)

        timeline = self._build_timeline(facts)
        limitations = [
            "This investigation result evaluates competing evidence-linked hypotheses; "
            "it does not select a final root cause or assign confidence.",
            (
                "Evidence was retrieved from configured live telemetry endpoints through "
                "the read-only gateway using HTTP GET; it is limited to the endpoints "
                "retrieved for this run and is not a production monitoring platform."
                if manifest_live
                else "Evidence was retrieved from a recorded replay bundle through the "
                "read-only gateway; live integration is not implemented."
            ),
            "Absence-sensitive predicates are only resolved when all configured sources "
            "for the relevant fact type were retrieved and parsed completely. "
            "Absence of a change also requires validated coverage metadata from the "
            "change-history source; an empty or successful response is not enough.",
            "Related components are inferred only from collected resource references "
            "and shared resource tokens; correlation does not establish causation.",
            "Time windows are measured back from first detection (the earliest "
            "triggering observation). Incident onset is not estimated, and an "
            "observation falling inside a window is not evidence that it caused "
            "the incident.",
            "Duplicate observations are collapsed by content and provenance; predicates "
            "requiring independent corroboration resolve to UNKNOWN unless distinct "
            "sources and lineages are established. This is not the complete B1 "
            "independence model.",
        ]
        if len(hypotheses) < 2:
            limitations.append(
                f"Only {len(hypotheses)} hypothesis template(s) are configured; "
                "no additional competing hypothesis was manufactured."
            )
        if inherited_evidence_count:
            limitations.append(
                f"{inherited_evidence_count} incident retrieval(s) from the detected "
                "incident's T3 read-only provenance are carried forward as evidence "
                "without re-fetching; the investigation gateway audit counts only "
                "new retrievals performed by this run."
            )
        if withheld_facts or withheld_retrievals:
            limitations.append(
                f"{WITHHELD_NOTE} {len(withheld_facts)} fact(s) and "
                f"{len(withheld_retrievals)} retrieval(s) without facts were withheld. "
                "Conditional on the original detected incident and detection window."
            )
        supportable = [item for item in hypotheses if item.supporting_evidence]
        if len(supportable) < 2:
            statuses = "; ".join(
                f"{item.hypothesis_id}={item.status} "
                f"(supporting={len(item.supporting_evidence)}, "
                f"raw contradicting links={len(item.contradicting_evidence)}, "
                f"missing={len(item.missing_evidence)})"
                for item in hypotheses
            )
            limitations.append(
                f"Only {len(supportable)} of {len(hypotheses)} configured "
                "hypothesis(es) are supportable by available evidence: "
                f"{statuses or 'no hypotheses configured'}. "
                "No additional hypothesis was manufactured; unresolved predicates "
                "and missing evidence are reported explicitly."
            )

        return InvestigationResult(
            run_id=self._incident.run_id,
            incident_id=self._incident.incident_id,
            input_kind=manifest_input_kind,
            run_mode=manifest_run_mode,  # type: ignore[arg-type]
            live_integration=manifest_live,
            incident=self._incident_reference(),
            evidence=sorted(
                evidence,
                key=lambda item: (
                    item.retrieval_id,
                    item.acquired_by,
                    item.source_rule_id,
                    item.purpose,
                ),
            ),
            evidence_timeline=timeline,
            component_relationships=relationships,
            facts=facts,
            hypotheses=hypotheses,
            supporting_evidence=sorted(
                supporting, key=lambda item: (item.hypothesis_id, item.predicate_id)
            ),
            contradicting_evidence=sorted(
                contradicting, key=lambda item: (item.hypothesis_id, item.predicate_id)
            ),
            missing_evidence=_dedupe_missing(missing),
            unresolved_assumptions=sorted(set(assumptions)),
            issues=_dedupe_issues(issues),
            limitations=limitations,
            read_only_audit=self._summarise_audit(
                audit_events,
                inherited_evidence_count=inherited_evidence_count,
                evidence=evidence,
            ),
        )

    def _withhold(
        self,
        withheld_facts: frozenset[str],
        withheld_retrievals: frozenset[str],
        facts: list[Fact],
        facts_by_rule: dict[str, set[str]],
        related_components: set[str],
        outcomes: dict[str, PredicateOutcome],
        source_success: dict[str, bool],
        evidence: list[CollectedEvidence],
        missing: list[MissingEvidence],
        missing_source_locs: dict[str, list[str]],
    ) -> tuple[list[Fact], list[ComponentRelationship], dict[str, PredicateOutcome]]:
        """Evaluate again without some evidence, never reading its absence as a finding.

        Every source that loses anything becomes incomplete. Relationships and predicates
        are rebuilt from the remaining facts, then checked against the outcomes on all
        the evidence: an outcome can be kept or become UNKNOWN, and nothing else.
        """

        if unknown := withheld_facts - {fact.fact_id for fact in facts}:
            raise SnapshotError(f"cannot withhold unknown fact(s): {', '.join(sorted(unknown))}")
        kept = [fact for fact in facts if fact.fact_id not in withheld_facts]
        for fact in kept:
            if withheld_facts & set(fact.input_fact_ids):
                raise SnapshotError(
                    f"fact {fact.fact_id} is derived from withheld evidence but was kept"
                )
        collected = {item.retrieval_id for item in evidence if item.source_rule_id in facts_by_rule}
        in_use = {ref.retrieval_id for fact in kept for ref in fact.evidence_refs}
        if unknown := withheld_retrievals - collected:
            raise SnapshotError(f"cannot withhold unknown retrieval(s): {', '.join(sorted(unknown))}")
        if partial := withheld_retrievals & in_use:
            raise SnapshotError(
                f"withheld retrieval(s) still have facts: {', '.join(sorted(partial))}"
            )

        retrievals_of = {
            fact.fact_id: {ref.retrieval_id for ref in fact.evidence_refs} for fact in facts
        }
        lost_locators: dict[str, set[str]] = defaultdict(set)
        for index, item in enumerate(evidence):
            lost = sum(
                item.retrieval_id in retrievals_of[fact_id]
                for fact_id in withheld_facts & facts_by_rule.get(item.source_rule_id, set())
            )
            if lost or item.retrieval_id in withheld_retrievals:
                lost_locators[item.source_rule_id].add(item.locator)
                evidence[index] = item.model_copy(
                    update={"complete": False, "fact_count": item.fact_count - lost}
                )
        lost_rules = {
            rule_id
            for rule_id, fact_ids in facts_by_rule.items()
            if fact_ids & withheld_facts or rule_id in lost_locators
        }
        source_rules = {rule.id: rule for rule in self._rules.source_rules}
        for rule_id in sorted(lost_rules):
            source_success[rule_id] = False
            if rule_id in source_rules:
                self._record_missing_source(
                    source_rules[rule_id],
                    WITHHELD_NOTE,
                    sorted(lost_locators[rule_id]),
                    missing,
                    missing_source_locs,
                )
            else:
                missing.append(
                    MissingEvidence(
                        evidence_type="source",
                        evidence_id=rule_id,
                        reason=WITHHELD_NOTE,
                        source_rule_ids=[rule_id],
                    )
                )

        relationships, remaining_components = self._infer_component_relationships(kept)
        lost_types = {fact.fact_type for fact in facts if fact.fact_id in withheld_facts}
        lost_components = related_components - remaining_components
        rebuilt = {
            predicate.id: self._outcome_after_withholding(
                predicate,
                outcomes[predicate.id],
                self._evaluate_predicate(predicate, kept, source_success, remaining_components),
                lost_rules,
                lost_types,
                lost_components,
            )
            for predicate in self._rules.predicates
        }
        return kept, relationships, rebuilt

    def _outcome_after_withholding(
        self,
        predicate: PredicateRule,
        before: PredicateOutcome,
        after: PredicateOutcome,
        lost_rules: set[str],
        lost_types: set[str],
        lost_components: set[str],
    ) -> PredicateOutcome:
        """Keep an outcome only if the remaining evidence can still justify it."""

        if after.status == "UNKNOWN":
            return after
        where = [*predicate.where, *(item for rel in predicate.related for item in rel.where)]
        fact_types = {predicate.fact_type, *(item.fact_type for item in predicate.related)}
        if predicate.log_correlation is not None:
            fact_types.add("log_event")
        if predicate.kind in METRIC_KINDS:
            fact_types.add("detected_signal")
        after_detection = any(item.op == "after_first_detection" for item in predicate.where)
        if after_detection:
            # Recovery is also judged from metrics, and any later record could dispute it.
            fact_types |= {"metric_sample", "detected_signal"}
        needed_rules = set().union(*(self._rules.base_source_rule_ids(t) for t in fact_types))
        absence_status = {
            "exists": {"CONTRADICT"},
            "not_exists": {"MATCH"},
            "metric_breach": {"CONTRADICT"},
            "metric_within_range": {"MATCH"},
            "log_precedes_metric_breach": {"CONTRADICT"},
        }[predicate.kind]
        if predicate.absent:
            absence_status = {"MATCH", "CONTRADICT"}
        relies_on_absence = after_detection or after.status in absence_status
        if after.status != before.status:
            reason = "the remaining evidence alone would give a different answer"
        elif relies_on_absence and (needed_rules & lost_rules or fact_types & lost_types):
            reason = "this answer needs complete evidence"
        elif lost_components and (
            relies_on_absence or any(item.op == "not_in_relevant_components" for item in where)
        ):
            reason = "the set of related components is no longer known"
        elif any(fact.component in lost_components for fact in after.matched_facts):
            reason = "a matching component can no longer be linked to the incident"
        else:
            return after
        return PredicateOutcome(
            status="UNKNOWN",
            matched_facts=after.matched_facts,
            explanation=f"Not established because evidence was withheld: {reason}.",
            coverage_complete=False,
            base_rule_ids=after.base_rule_ids,
            missing_rule_ids=sorted(needed_rules & lost_rules),
        )

    def _carry_forward_incident_evidence(
        self, evidence: list[CollectedEvidence]
    ) -> int:
        counts: dict[tuple[Any, ...], int] = {}
        refs: dict[tuple[Any, ...], InvestigationEvidenceRef] = {}
        for signal in self._incident.triggering_signals:
            ref = InvestigationEvidenceRef.from_detection_ref(
                signal.evidence_ref
            )
            signature = (
                ref.retrieval_id,
                ref.source_id,
                ref.locator,
                ref.operation,
                ref.purpose,
                ref.retrieved_at,
                ref.raw_sha256,
                ref.emitter_id,
                ref.lineage_id,
                ref.read_only_verified,
            )
            refs.setdefault(signature, ref)
            counts[signature] = counts.get(signature, 0) + 1
        existing = {
            (
                item.retrieval_id,
                item.source_id,
                item.locator,
                item.operation,
                item.purpose,
                item.retrieved_at,
                item.raw_sha256,
                item.emitter_id,
                item.lineage_id,
                item.read_only_verified,
            )
            for item in evidence
        }
        inherited: list[CollectedEvidence] = []
        for signature in sorted(
            refs, key=lambda value: tuple("" if part is None else str(part) for part in value)
        ):
            if signature in existing:
                continue
            ref = refs[signature]
            inherited.append(
                CollectedEvidence(
                    retrieval_id=ref.retrieval_id,
                    source_rule_id=INCIDENT_RULE_ID,
                    source_id=ref.source_id,
                    locator=ref.locator,
                    purpose=ref.purpose,
                    retrieved_at=ref.retrieved_at,
                    raw_sha256=ref.raw_sha256,
                    emitter_id=ref.emitter_id,
                    lineage_id=ref.lineage_id,
                    read_only_verified=ref.read_only_verified,
                    acquired_by="incident_detection",
                    parser="incident_detection",
                    complete=True,
                    fact_count=counts[signature],
                )
            )
        evidence.extend(inherited)
        return len(inherited)

    def _incident_reference(self) -> IncidentReference:
        incident = self._incident
        return IncidentReference(
            incident_id=incident.incident_id,
            run_id=incident.run_id,
            status=incident.status,
            severity=incident.severity,
            affected_components=list(incident.affected_components),
            started_at=incident.started_at,
            detected_at=incident.detected_at,
            first_detection_at=(first[0] if (first := self._first_detection()) else None),
            detection_rule_ids=list(incident.detection_rule_ids),
            input_kind=incident.input_kind,
            run_mode=incident.run_mode,
        )

    def _incident_facts(self) -> list[Fact]:
        facts: list[Fact] = []
        for signal in self._incident.triggering_signals:
            evidence_ref = InvestigationEvidenceRef.from_detection_ref(signal.evidence_ref)
            attributes = {
                "metric": signal.metric,
                "value": signal.value,
                "threshold": signal.threshold,
                "comparator": signal.comparator,
                "baseline": signal.baseline,
                "previous_value": signal.previous_value,
                "rule_id": signal.rule_id,
                "rule_type": signal.rule_type,
                "severity": signal.severity,
                "origin": signal.origin,
                "unit": signal.unit,
                "description": signal.description,
                "detection_id": signal.detection_id,
            }
            derivation = (
                f"detection {signal.detection_id}: {signal.metric}="
                f"{signal.value} satisfies {signal.comparator} {signal.threshold} "
                f"under rule {signal.rule_id}"
            )
            identity = f"detection:{signal.detection_id}|{signal.observation_ref}"
            facts.append(
                Fact(
                    fact_id=deterministic_fact_id(
                        self._incident.run_id,
                        self._incident.incident_id,
                        "detected_signal",
                        "DERIVED",
                        identity,
                    ),
                    fact_type="detected_signal",
                    classification="DERIVED",
                    value=signal.value,
                    attributes=attributes,
                    component=signal.component,
                    timestamp=signal.observed_at,
                    evidence_refs=[evidence_ref],
                    source_locators=[evidence_ref.locator],
                    extraction_method="incident_detected_signal",
                    input_fact_ids=[],
                    input_references=[f"detection:{signal.detection_id}"],
                    derivation=derivation,
                )
            )
        return facts

    def _collect_manifest(
        self,
        captured: CapturedRetrieval,
        evidence: list[CollectedEvidence],
        issues: list[InvestigationIssue],
        missing: list[MissingEvidence],
    ) -> tuple[
        CollectedEvidence | None,
        dict[str, list[dict[str, Any]]] | None,
        str,
        Literal["LIVE", "REPLAY"],
        bool,
    ]:
        manifest_locator = self._manifest_locator
        manifest_source_id = self._manifest_source_id
        default_live = manifest_source_id == LIVE_MANIFEST_SOURCE_ID
        actual_input_kind = LIVE_INPUT_KIND if default_live else INPUT_KIND
        actual_run_mode: Literal["LIVE", "REPLAY"] = (
            "LIVE" if default_live else "REPLAY"
        )
        actual_live_integration = default_live

        def failed() -> tuple[
            None,
            None,
            str,
            Literal["LIVE", "REPLAY"],
            bool,
        ]:
            return (
                None,
                None,
                actual_input_kind,
                actual_run_mode,
                actual_live_integration,
            )

        if captured.provenance is None:
            issues.append(
                InvestigationIssue(
                    code="EVIDENCE_UNAVAILABLE",
                    message="Bundle manifest could not be read through the gateway.",
                    source_rule_id="manifest-discovery",
                    source_id=manifest_source_id,
                    locator=manifest_locator,
                    details={"error_type": captured.error_type, "error": captured.error},
                )
            )
            missing.append(
                MissingEvidence(
                    evidence_type="source",
                    evidence_id="manifest-discovery",
                    reason="Bundle manifest could not be read through the gateway.",
                    source_rule_ids=["manifest-discovery"],
                    locators=[manifest_locator],
                )
            )
            return failed()

        ref = InvestigationEvidenceRef.from_provenance(captured.provenance)
        complete = False
        sources_by_kind: dict[str, list[dict[str, Any]]] | None = None
        try:
            payload = json.loads(captured.content or "")
        except json.JSONDecodeError as exc:
            issues.append(
                InvestigationIssue(
                    code="MALFORMED_EVIDENCE",
                    message="Bundle manifest is not valid JSON.",
                    source_rule_id="manifest-discovery",
                    retrieval_id=ref.retrieval_id,
                    source_id=ref.source_id,
                    locator=ref.locator,
                    details={
                        "line": exc.lineno,
                        "column": exc.colno,
                        "error": exc.msg,
                    },
                )
            )
            payload = None
        if payload is not None:
            if not isinstance(payload, dict):
                issues.append(
                    InvestigationIssue(
                        code="MALFORMED_EVIDENCE",
                        message="Bundle manifest root must be a JSON object.",
                        source_rule_id="manifest-discovery",
                        retrieval_id=ref.retrieval_id,
                        source_id=ref.source_id,
                        locator=ref.locator,
                    )
                )
            else:
                schema_version = payload.get("schema_version")
                schema_supported = schema_version in {
                    MANIFEST_SCHEMA_VERSION,
                    LIVE_MANIFEST_SCHEMA_VERSION,
                }
                if schema_version == LIVE_MANIFEST_SCHEMA_VERSION:
                    actual_input_kind = LIVE_INPUT_KIND
                    actual_run_mode = "LIVE"
                    actual_live_integration = True
                    declared_kind = payload.get("input_kind")
                    if declared_kind is not None and declared_kind != LIVE_INPUT_KIND:
                        issues.append(
                            InvestigationIssue(
                                code="INPUT_KIND_MISMATCH",
                                message=(
                                    "Live evidence manifest declared an input_kind "
                                    "that does not match its schema."
                                ),
                                source_rule_id="manifest-discovery",
                                retrieval_id=ref.retrieval_id,
                                source_id=ref.source_id,
                                locator=ref.locator,
                                details={
                                    "declared": str(declared_kind),
                                    "actual": LIVE_INPUT_KIND,
                                },
                            )
                        )
                    if payload.get("live_integration") is False:
                        issues.append(
                            InvestigationIssue(
                                code="LIVE_INTEGRATION_MISMATCH",
                                message=(
                                    "Live evidence manifest declared live_integration=false."
                                ),
                                source_rule_id="manifest-discovery",
                                retrieval_id=ref.retrieval_id,
                                source_id=ref.source_id,
                                locator=ref.locator,
                            )
                        )
                elif schema_version == MANIFEST_SCHEMA_VERSION:
                    actual_input_kind = INPUT_KIND
                    actual_run_mode = "REPLAY"
                    actual_live_integration = False
                else:
                    issues.append(
                        InvestigationIssue(
                            code="UNSUPPORTED_EVIDENCE_SCHEMA",
                            message="Bundle manifest has an unsupported schema version.",
                            source_rule_id="manifest-discovery",
                            retrieval_id=ref.retrieval_id,
                            source_id=ref.source_id,
                            locator=ref.locator,
                            details={
                                "expected": [
                                    MANIFEST_SCHEMA_VERSION,
                                    LIVE_MANIFEST_SCHEMA_VERSION,
                                ]
                            },
                        )
                    )
                if schema_supported:
                    raw_sources = payload.get("sources")
                    if not isinstance(raw_sources, list):
                        issues.append(
                            InvestigationIssue(
                                code="MALFORMED_EVIDENCE",
                                message="Bundle manifest field 'sources' must be a list.",
                                source_rule_id="manifest-discovery",
                                retrieval_id=ref.retrieval_id,
                                source_id=ref.source_id,
                                locator=ref.locator,
                                record_ref="sources",
                            )
                        )
                    else:
                        complete = True
                        sources_by_kind = defaultdict(list)
                        for index, entry in enumerate(raw_sources):
                            if not isinstance(entry, dict):
                                complete = False
                                issues.append(
                                    InvestigationIssue(
                                        code="MALFORMED_EVIDENCE_RECORD",
                                        message=(
                                            "Bundle manifest source entry must be an object."
                                        ),
                                        source_rule_id="manifest-discovery",
                                        retrieval_id=ref.retrieval_id,
                                        source_id=ref.source_id,
                                        locator=ref.locator,
                                        record_ref=f"sources[{index}]",
                                    )
                                )
                                continue
                            locator = _non_blank(entry.get("locator"))
                            kind = _non_blank(entry.get("kind"))
                            if locator is None or kind is None:
                                complete = False
                                issues.append(
                                    InvestigationIssue(
                                        code="MALFORMED_EVIDENCE_RECORD",
                                        message=(
                                            "Bundle manifest source requires locator and kind."
                                        ),
                                        source_rule_id="manifest-discovery",
                                        retrieval_id=ref.retrieval_id,
                                        source_id=ref.source_id,
                                        locator=ref.locator,
                                        record_ref=f"sources[{index}]",
                                    )
                                )
                                continue
                            normalized = {
                                "locator": locator,
                                "source_id": _non_blank(entry.get("source_id")),
                                "emitter_id": _non_blank(entry.get("emitter_id")),
                                "lineage_id": _non_blank(entry.get("lineage_id")),
                            }
                            sources_by_kind[kind].append(normalized)

        artifact = CollectedEvidence(
            retrieval_id=ref.retrieval_id,
            source_rule_id="manifest-discovery",
            source_id=ref.source_id,
            locator=ref.locator,
            purpose=ref.purpose,
            retrieved_at=ref.retrieved_at,
            raw_sha256=ref.raw_sha256,
            emitter_id=ref.emitter_id,
            lineage_id=ref.lineage_id,
            read_only_verified=ref.read_only_verified,
            parser="json_manifest",
            complete=complete,
            fact_count=0,
        )
        evidence.append(artifact)
        if not complete:
            missing.append(
                MissingEvidence(
                    evidence_type="source",
                    evidence_id="manifest-discovery",
                    reason="Bundle manifest was incomplete or malformed.",
                    source_rule_ids=["manifest-discovery"],
                    locators=[ref.locator],
                )
            )
        return (
            artifact,
            dict(sources_by_kind) if sources_by_kind is not None else None,
            actual_input_kind,
            actual_run_mode,
            actual_live_integration,
        )

    @staticmethod
    def _select_sources(
        rule: SourceRule, sources_by_kind: dict[str, list[dict[str, Any]]]
    ) -> list[dict[str, Any]]:
        entries = list(sources_by_kind.get(rule.source_kind, []))
        if rule.locator is not None:
            normalized = rule.locator.replace("\\", "/").strip("/")
            entries = [
                entry
                for entry in entries
                if entry["locator"].replace("\\", "/").strip("/") == normalized
            ]
        elif rule.locator_glob is not None:
            entries = [
                entry
                for entry in entries
                if fnmatch.fnmatchcase(entry["locator"], rule.locator_glob)
            ]
        return sorted(entries, key=lambda entry: (entry["locator"], entry["source_id"] or ""))

    @staticmethod
    def _record_missing_source(
        rule: SourceRule,
        reason: str,
        locators: list[str],
        missing: list[MissingEvidence],
        missing_source_locs: dict[str, list[str]],
    ) -> None:
        unique_locators = sorted({locator for locator in locators if locator})
        if unique_locators:
            missing_source_locs[rule.id] = sorted(
                set(missing_source_locs.get(rule.id, [])) | set(unique_locators)
            )
        missing.append(
            MissingEvidence(
                evidence_type="source",
                evidence_id=rule.id,
                reason=reason,
                fact_type=rule.fact_type,
                source_rule_ids=[rule.id],
                locators=unique_locators,
            )
        )

    def _read_source_entry(
        self,
        captured: CapturedRetrieval,
        entry: dict[str, Any],
        rule: SourceRule,
        evidence: list[CollectedEvidence],
        facts: list[Fact],
        issues: list[InvestigationIssue],
        missing: list[MissingEvidence],
        missing_source_locs: dict[str, list[str]],
    ) -> bool:
        locator = entry["locator"]
        source_id = entry.get("source_id")
        if captured.provenance is None:
            issues.append(
                InvestigationIssue(
                    code="EVIDENCE_UNAVAILABLE",
                    message="Configured evidence could not be read through the gateway.",
                    source_rule_id=rule.id,
                    source_id=source_id,
                    locator=locator,
                    details={"error_type": captured.error_type, "error": captured.error},
                )
            )
            self._record_missing_source(
                rule,
                "Configured evidence could not be read through the gateway.",
                [locator],
                missing,
                missing_source_locs,
            )
            return False

        ref = InvestigationEvidenceRef.from_provenance(captured.provenance)
        outcome = PARSERS[rule.parser](
            captured.content or "",
            evidence=ref,
            source_rule=rule,
            run_id=self._incident.run_id,
            incident_id=self._incident.incident_id,
        )
        facts.extend(outcome.facts)
        issues.extend(outcome.issues)
        if rule.parser == "change_records":
            self._change_coverage[rule.id].append(
                ChangeCoverage(problem="the source's claim to be complete is not trusted here")
                if ref.retrieval_id in self._withdrawn_coverage
                else read_change_coverage(captured.content or "")
            )
        evidence.append(
            CollectedEvidence(
                retrieval_id=ref.retrieval_id,
                source_rule_id=rule.id,
                source_id=ref.source_id,
                locator=ref.locator,
                purpose=ref.purpose,
                retrieved_at=ref.retrieved_at,
                raw_sha256=ref.raw_sha256,
                emitter_id=ref.emitter_id,
                lineage_id=ref.lineage_id,
                read_only_verified=ref.read_only_verified,
                parser=rule.parser,
                complete=outcome.complete,
                fact_count=len(outcome.facts),
            )
        )
        if not outcome.complete:
            self._record_missing_source(
                rule,
                "Evidence was retrieved but could not be fully and safely parsed.",
                [ref.locator],
                missing,
                missing_source_locs,
            )
            return False
        return True

    def _derive_facts(self, facts: list[Fact], issues: list[InvestigationIssue]) -> list[Fact]:
        working = list(facts)
        derived: list[Fact] = []
        for derivation in self._rules.derivations:
            left_facts = sorted(
                (fact for fact in working if fact.fact_type == derivation.left_fact_type),
                key=lambda fact: fact.fact_id,
            )
            right_facts = sorted(
                (fact for fact in working if fact.fact_type == derivation.right_fact_type),
                key=lambda fact: fact.fact_id,
            )
            for left in left_facts:
                for right in right_facts:
                    if left.fact_id == right.fact_id:
                        continue
                    if _attr(left, derivation.left_field) != _attr(
                        right, derivation.right_field
                    ):
                        continue
                    derived_fact = self._build_derived_fact(
                        derivation, left, right, issues
                    )
                    if derived_fact is not None:
                        derived.append(derived_fact)
                        working.append(derived_fact)
        return derived

    def _build_derived_fact(
        self,
        derivation: DerivationRule,
        left: Fact,
        right: Fact,
        issues: list[InvestigationIssue],
    ) -> Fact | None:
        side_facts = {"left": left, "right": right}
        attributes: dict[str, Any] = {}
        for key, ref in derivation.attributes.items():
            side, field = ref.split(".", 1)
            value = _attr(side_facts[side], field)
            if value is None:
                issues.append(
                    InvestigationIssue(
                        code="DERIVATION_INPUT_FIELD_MISSING",
                        message="Derivation input fact lacked a configured attribute.",
                        record_ref=derivation.id,
                        details={"attribute": key, "source_ref": ref},
                    )
                )
                return None
            attributes[key] = value

        missing_template_field = False

        def replace(match: re.Match[str]) -> str:
            nonlocal missing_template_field
            side, field = match.groups()
            value = _attr(side_facts[side], field)
            if value is None:
                missing_template_field = True
                return ""
            return str(value)

        statement = _STATEMENT_FIELD.sub(replace, derivation.statement)
        if missing_template_field:
            issues.append(
                InvestigationIssue(
                    code="DERIVATION_INPUT_FIELD_MISSING",
                    message="Derivation statement referenced a missing input field.",
                    record_ref=derivation.id,
                )
            )
            return None

        component = None
        if derivation.component_from is not None:
            component = side_facts[derivation.component_from].component
        timestamp = None
        if derivation.timestamp_from is not None:
            timestamp = side_facts[derivation.timestamp_from].timestamp
        refs = _unique_refs([*left.evidence_refs, *right.evidence_refs])
        material = f"{derivation.id}|{left.fact_id}|{right.fact_id}"
        return Fact(
            fact_id=deterministic_fact_id(
                self._incident.run_id,
                self._incident.incident_id,
                derivation.output_fact_type,
                "DERIVED",
                material,
            ),
            fact_type=derivation.output_fact_type,
            classification="DERIVED",
            value=statement,
            attributes=attributes,
            component=component,
            timestamp=timestamp,
            evidence_refs=refs,
            source_locators=sorted({ref.locator for ref in refs}),
            extraction_method=f"derivation:{derivation.id}",
            input_fact_ids=[left.fact_id, right.fact_id],
            derivation=(
                f"{derivation.id}: deterministic {derivation.kind} join on "
                f"{derivation.left_fact_type}.{derivation.left_field} == "
                f"{derivation.right_fact_type}.{derivation.right_field}"
            ),
        )

    def _infer_component_relationships(
        self, facts: list[Fact]
    ) -> tuple[list[ComponentRelationship], set[str]]:
        incident_components = set(self._incident.affected_components)
        candidates = sorted(
            {
                fact.component
                for fact in facts
                if fact.component and fact.component not in incident_components
            }
        )
        incident_facts = [
            fact for fact in facts if fact.component in incident_components
        ]
        grouped: dict[tuple[str, str], dict[str, Any]] = {}
        for candidate in candidates:
            candidate_tokens = _resource_tokens(candidate)
            candidate_name = candidate.casefold()
            for fact in incident_facts:
                shared: set[str] = set()
                basis: str | None = None
                value = fact.value
                if fact.fact_type == "config_value":
                    path = _attr(fact, "path")
                    shared = _resource_tokens(path) & candidate_tokens
                    if (
                        isinstance(value, str)
                        and candidate_name
                        and candidate_name in value.casefold()
                    ):
                        basis = f"config value references component '{candidate}'"
                    elif shared:
                        basis = (
                            "shared resource token(s) with config path: "
                            + ", ".join(sorted(shared))
                        )
                elif fact.fact_type in {"change_event", "change_config_match"}:
                    parameter = _attr(fact, "parameter")
                    shared = _resource_tokens(parameter) & candidate_tokens
                    if shared:
                        basis = (
                            "shared resource token(s) with changed parameter: "
                            + ", ".join(sorted(shared))
                        )
                if basis is None:
                    continue
                assert fact.component is not None
                key = (fact.component, candidate)
                entry = grouped.setdefault(
                    key,
                    {
                        "basis": set(),
                        "shared_tokens": set(),
                        "fact_ids": set(),
                        "retrieval_ids": set(),
                    },
                )
                entry["basis"].add(basis)
                entry["shared_tokens"].update(shared)
                entry["fact_ids"].add(fact.fact_id)
                entry["retrieval_ids"].update(
                    ref.retrieval_id for ref in fact.evidence_refs
                )

        relationships: list[ComponentRelationship] = []
        related_components: set[str] = set(incident_components)
        for (incident_component, related_component), entry in sorted(grouped.items()):
            related_components.add(related_component)
            relationships.append(
                ComponentRelationship(
                    incident_component=incident_component,
                    related_component=related_component,
                    basis="; ".join(sorted(entry["basis"])),
                    shared_tokens=sorted(entry["shared_tokens"]),
                    evidence_fact_ids=sorted(entry["fact_ids"]),
                    evidence_retrieval_ids=sorted(entry["retrieval_ids"]),
                )
            )
        return relationships, related_components

    def _condition_matches(
        self,
        fact: Fact,
        condition: WhereCondition,
        related_components: set[str],
    ) -> bool:
        incident = self._incident
        actual = _attr(fact, condition.field)
        if condition.op in {
            "before_incident_started_at",
            "before_incident_detected_at",
            "on_or_before_incident_started_at",
        }:
            if fact.timestamp is None:
                return False
            try:
                fact_key = timestamp_sort_key(fact.timestamp)
                if condition.op == "before_incident_detected_at":
                    reference = timestamp_sort_key(incident.detected_at)
                else:
                    reference = timestamp_sort_key(incident.started_at)
            except ValueError:
                return False
            if condition.op == "before_incident_started_at":
                return fact_key < reference
            if condition.op == "before_incident_detected_at":
                return fact_key < reference
            return fact_key <= reference

        if condition.op in _FIRST_DETECTION_OPS:
            first = self._first_detection()
            observed = _instant(fact.timestamp)
            if first is None or observed is None:
                return False
            if condition.op == "after_first_detection":
                return observed > first[1]
            age_s = (first[1] - observed).total_seconds()
            if condition.op == "within_s_before_first_detection":
                # Strictly before first detection; the far boundary is included.
                return 0 < age_s <= float(condition.value)
            # Staleness bound only: observations at or after detection also count.
            return age_s <= float(condition.value)

        if condition.op in {
            "in_incident_components",
            "not_in_incident_components",
        }:
            if fact.component is None:
                return False
            present = fact.component in incident.affected_components
            return present if condition.op == "in_incident_components" else not present

        if condition.op in {
            "in_relevant_components",
            "not_in_relevant_components",
        }:
            if fact.component is None:
                return False
            present = fact.component in related_components
            return (
                present
                if condition.op == "in_relevant_components"
                else not present
            )

        if condition.op == "eq":
            return actual == condition.value
        if condition.op == "neq":
            return actual != condition.value
        if condition.op == "in":
            return actual in condition.value
        if condition.op == "not_in":
            return actual not in condition.value
        if condition.op == "contains":
            if _is_recovery_condition(condition):
                # A substring test would read "not recovered" as recovery.
                return _affirms_recovery(actual, fact.component)
            if isinstance(actual, str):
                return str(condition.value) in actual
            if isinstance(actual, (list, tuple, set, dict)):
                return condition.value in actual
            return False
        if condition.op == "glob":
            return actual is not None and fnmatch.fnmatchcase(
                str(actual), str(condition.value)
            )
        if condition.op in {"gte_field", "lte_field"}:
            left = _number(actual)
            right = _number(_attr(fact, condition.other_field or ""))
            if left is None or right is None:
                return False
            return left >= right if condition.op == "gte_field" else left <= right
        if condition.op in {"eq_field", "neq_field"}:
            if actual is None or condition.other_field is None:
                return False
            other = _attr(fact, condition.other_field)
            if other is None:
                return False
            equal = _normalized_scalar(actual) == _normalized_scalar(other)
            return equal if condition.op == "eq_field" else not equal
        return False

    def _related_facts_for(
        self,
        fact: Fact,
        predicate: PredicateRule,
        facts: list[Fact],
        related_components: set[str],
    ) -> list[Fact] | None:
        if not predicate.related:
            return []
        related: list[Fact] = []
        for condition in predicate.related:
            main_tokens = _resource_tokens(_attr(fact, condition.main_field))
            matches: list[Fact] = []
            for other in facts:
                if other.fact_id == fact.fact_id:
                    continue
                if other.fact_type != condition.fact_type:
                    continue
                if not all(
                    self._condition_matches(other, where, related_components)
                    for where in condition.where
                ):
                    continue
                other_tokens = _resource_tokens(_attr(other, condition.field))
                if len(main_tokens & other_tokens) >= condition.min_shared_tokens:
                    matches.append(other)
            if not matches:
                return None
            related.extend(matches)
        return related

    def _temporal_gap(
        self,
        fact_type: str,
        where: list[WhereCondition],
        facts: list[Fact],
        related_components: set[str],
    ) -> str | None:
        """Why the available timeline cannot show that nothing matched, if it cannot."""

        temporal = [item for item in where if item.op in _FIRST_DETECTION_OPS]
        if not temporal:
            return None
        first = self._first_detection()
        if first is None:
            return "first detection time is missing or invalid"
        candidates = [fact for fact in facts if fact.fact_type == fact_type]
        others = [item for item in where if item.op not in _FIRST_DETECTION_OPS]
        if any(
            _instant(fact.timestamp) is None
            and all(self._condition_matches(fact, item, related_components) for item in others)
            for fact in candidates
        ):
            return f"a relevant {fact_type} has a missing or invalid timestamp"
        windows = [float(item.value) for item in temporal if item.op in _WINDOW_OPS]
        if windows and fact_type in _STREAM_FACT_TYPES:
            instants = [t for fact in candidates if (t := _instant(fact.timestamp)) is not None]
            if not instants or (first[1] - min(instants)).total_seconds() < max(windows):
                return (
                    f"retrieved {fact_type} records do not reach back "
                    f"{max(windows):g}s before first detection"
                )
        return None

    def _persisting_after_detection(
        self, fact_type: str, facts: list[Fact], related_components: set[str]
    ) -> list[Fact]:
        """Abnormal observations on relevant components after first detection."""

        first = self._first_detection()
        if first is None:
            return []
        return [
            fact
            for fact in facts
            if fact.fact_type == fact_type
            and fact.component in related_components
            and _attr(fact, "level") in _ABNORMAL_LEVELS
            and (observed := _instant(fact.timestamp)) is not None
            and observed > first[1]
        ]

    def _disputed_recovery(
        self,
        fact_type: str,
        facts: list[Fact],
        related_components: set[str],
        affirmed: list[Fact],
    ) -> list[Fact]:
        """Recovery mentions that are not affirmations and are not superseded by one."""

        first = self._first_detection()
        if first is None:
            return []
        latest = max(
            (t for fact in affirmed if (t := _instant(fact.timestamp)) is not None),
            default=None,
        )
        disputes = []
        for fact in facts:
            message = _attr(fact, "message")
            if (
                fact.fact_type != fact_type
                or fact.component not in related_components
                or not isinstance(message, str)
                or "recover" not in message.lower()
                or _affirms_recovery(message, fact.component)
            ):
                continue
            observed = _instant(fact.timestamp)
            if observed is not None and observed <= first[1]:
                continue
            if observed is None or latest is None or observed >= latest:
                disputes.append(fact)
        return disputes

    def _observed_after_detection(
        self, fact_types: set[str], facts: list[Fact], related_components: set[str]
    ) -> float:
        """Seconds of records after first detection, taken from their timestamps."""

        first = self._first_detection()
        if first is None:
            return 0.0
        ages = [
            (observed - first[1]).total_seconds()
            for fact in facts
            if fact.fact_type in fact_types
            and fact.component in related_components
            and (observed := _instant(fact.timestamp)) is not None
        ]
        return max([0.0, *ages])

    def _metric_recovery(
        self, predicate: PredicateRule, facts: list[Fact], related_components: set[str]
    ) -> tuple[str, list[Fact]]:
        """Compare the latest sample of each detected metric with its detection.

        Returns "abnormal", "recovered" or "unknown" with the samples used. Every
        detected metric must be assessable and back to claim "recovered".
        """

        first = self._first_detection()
        if first is None:
            return "unknown", []
        abnormal: dict[str, Fact] = {}
        returned: dict[str, Fact] = {}
        unassessed = False
        signals = [
            fact
            for fact in facts
            if fact.fact_type == "detected_signal" and fact.component in related_components
        ]
        for signal in signals:
            samples = [
                (observed, fact.fact_id, fact)
                for fact in facts
                if fact.fact_type == "metric_sample"
                and fact.component == signal.component
                and _attr(fact, "metric") == _attr(signal, "metric")
                and (observed := _instant(fact.timestamp)) is not None
                and (observed - first[1]).total_seconds() >= predicate.min_observation_s
            ]
            if not samples:
                unassessed = True
                continue
            latest = max(samples, key=lambda item: item[:2])[2]
            state = self._sample_state(signal, latest, predicate.recovery_tolerance)
            if state is None:
                unassessed = True
            else:
                (abnormal if state else returned)[latest.fact_id] = latest
        if abnormal:
            return "abnormal", [abnormal[key] for key in sorted(abnormal)]
        if returned and not unassessed:
            return "recovered", [returned[key] for key in sorted(returned)]
        return "unknown", []

    @staticmethod
    def _sample_state(signal: Fact, sample: Fact, tolerance: float) -> bool | None:
        """True if still abnormal, False if returned, None if it cannot be judged."""

        value = _number(sample.value)
        detected = _number(_attr(signal, "value"))
        threshold = _number(_attr(signal, "threshold"))
        comparator = _attr(signal, "comparator")
        rate_rule = _attr(signal, "rule_type") == "rate_of_change"
        baseline = _number(_attr(signal, "baseline"))
        if rate_rule and baseline is None:
            baseline = _number(_attr(signal, "previous_value"))
        if value is None:
            return None
        if not rate_rule:
            # An absolute threshold: still crossing it means still abnormal.
            if threshold is None or comparator not in {"gt", "gte", "lt", "lte", "eq"}:
                return None
            if compare(value, comparator, threshold):
                return True
            if baseline is None:
                return False
        if baseline is None or detected is None or detected == baseline:
            return None
        return abs(value - baseline) > tolerance * abs(detected - baseline)

    def _recovery_outcome(
        self,
        predicate: PredicateRule,
        facts: list[Fact],
        related_components: set[str],
        matched_facts: list[Fact],
        match_count: int,
        base_rule_ids: list[str],
        missing_rule_ids: list[str],
    ) -> PredicateOutcome | None:
        """Decide an after-detection predicate, or None to keep the ordinary match."""

        complete = bool(base_rule_ids) and not missing_rule_ids

        def outcome(status: str, matched: list[Fact], text: str) -> PredicateOutcome:
            return PredicateOutcome(
                status=status,
                matched_facts=sorted(matched, key=lambda item: item.fact_id),
                explanation=text,
                coverage_complete=complete and status != "UNKNOWN",
                base_rule_ids=base_rule_ids,
                missing_rule_ids=missing_rule_ids if status == "UNKNOWN" else [],
            )

        window_s = self._observed_after_detection(
            {predicate.fact_type, "metric_sample"}, facts, related_components
        )
        if window_s < predicate.min_observation_s:
            return outcome(
                "UNKNOWN",
                matched_facts,
                f"Recovery is not examined: records cover {window_s:g}s after first "
                f"detection, below the required {predicate.min_observation_s:g}s.",
            )
        matched_enough = match_count >= predicate.min_count
        disputes: list[Fact] = []
        if any(_is_recovery_condition(item) for item in predicate.where):
            disputes = self._disputed_recovery(
                predicate.fact_type, facts, related_components, matched_facts
            )
        if predicate.kind != "exists":
            if match_count:
                return None
            return outcome(
                "UNKNOWN",
                matched_facts,
                "The available timeline after first detection cannot establish absence.",
            )
        metric_state, samples = self._metric_recovery(predicate, facts, related_components)
        if metric_state == "abnormal":
            if matched_enough:
                return outcome(
                    "UNKNOWN",
                    [*matched_facts, *samples],
                    "Recovery is unresolved: a matching record exists, but measured "
                    "metrics are still abnormal.",
                )
            return outcome(
                "CONTRADICT",
                samples,
                f"Not recovered: {len(samples)} detected metric(s) are still abnormal at "
                f"least {predicate.min_observation_s:g}s after first detection.",
            )
        persisting = self._persisting_after_detection(
            predicate.fact_type, facts, related_components
        )
        persisting = _dedupe_observations(persisting)
        times = [instant for fact in persisting if (instant := _instant(fact.timestamp))]
        sustained = (
            len(persisting) >= predicate.min_persisting_observations
            and (max(times) - min(times)).total_seconds() >= predicate.min_observation_s
        )
        if disputes and (matched_enough or metric_state == "recovered"):
            return outcome(
                "UNKNOWN",
                [*matched_facts, *disputes],
                "Recovery is unresolved: a record mentions recovery without plainly "
                "affirming it, and no later record does.",
            )
        if matched_enough:
            latest = max(
                (t for fact in matched_facts if (t := _instant(fact.timestamp)) is not None),
                default=None,
            )
            if latest and any(t > latest for t in times):
                return outcome(
                    "UNKNOWN",
                    [*matched_facts, *persisting],
                    "Recovery is unresolved: abnormal records follow the matching record.",
                )
            return None
        if metric_state == "recovered" and not sustained and complete:
            return outcome(
                "MATCH",
                samples,
                f"Measured recovery: every detected metric returned toward baseline at "
                f"least {predicate.min_observation_s:g}s after first detection.",
            )
        if metric_state == "unknown" and sustained and complete:
            return outcome(
                "CONTRADICT",
                persisting,
                f"Not recovered: {len(persisting)} abnormal {predicate.fact_type} "
                f"observations span at least {predicate.min_observation_s:g}s after "
                "first detection.",
            )
        return outcome(
            "UNKNOWN",
            matched_facts,
            "Recovery is not established: metrics and records after first detection are "
            "missing, conflicting or too sparse to show recovery or persistence.",
        )

    def _observed_span(self, facts: list[Fact], window_s: float) -> float:
        first = self._first_detection()
        if first is None:
            return 0.0
        times = [
            observed
            for fact in facts
            if (observed := _instant(fact.timestamp)) is not None
            and 0 <= (observed - first[1]).total_seconds() <= window_s
        ]
        return (max(times) - min(times)).total_seconds() if times else 0.0

    def _evaluate_predicate(
        self,
        predicate: PredicateRule,
        facts: list[Fact],
        source_success: dict[str, bool],
        related_components: set[str],
    ) -> PredicateOutcome:
        base_rule_ids = sorted(
            self._rules.base_source_rule_ids(predicate.fact_type)
        )
        missing_rule_ids = [
            rule_id
            for rule_id in base_rule_ids
            if not source_success.get(rule_id, False)
        ]
        coverage_complete = bool(base_rule_ids) and not missing_rule_ids
        if predicate.kind in METRIC_KINDS:
            return self._metric_outcome(
                predicate, facts, source_success, related_components
            )
        primary: list[Fact] = []
        related_all: list[Fact] = []
        blocked_on_related = False
        for fact in facts:
            if fact.fact_type != predicate.fact_type:
                continue
            if not all(
                self._condition_matches(fact, condition, related_components)
                for condition in predicate.where
            ):
                continue
            related = self._related_facts_for(
                fact, predicate, facts, related_components
            )
            if related is None:
                blocked_on_related = True
                continue
            primary.append(fact)
            related_all.extend(related)

        unique_primary = sorted(
            _dedupe_observations(primary), key=lambda item: item.fact_id
        )
        unique_related = sorted(
            _dedupe_observations(related_all), key=lambda item: item.fact_id
        )
        matched_by_id = {
            fact.fact_id: fact for fact in [*unique_primary, *unique_related]
        }
        matched_facts = [matched_by_id[key] for key in sorted(matched_by_id)]
        match_count = len(unique_primary)

        gaps = [
            gap
            for fact_type, where in [
                (predicate.fact_type, predicate.where),
                # Related windows only matter if a primary fact reached them.
                *(
                    (item.fact_type, item.where)
                    for item in predicate.related
                    if blocked_on_related
                ),
            ]
            if (gap := self._temporal_gap(fact_type, where, facts, related_components))
        ]
        looks_after = any(item.op == "after_first_detection" for item in predicate.where)
        below_count = match_count == 0 if predicate.kind == "not_exists" else (
            match_count < predicate.min_count
        )
        if looks_after:
            recovery = self._recovery_outcome(
                predicate,
                facts,
                related_components,
                matched_facts,
                match_count,
                base_rule_ids,
                missing_rule_ids,
            )
            if recovery is not None:
                return recovery
        if predicate.min_span_s is not None and below_count:
            window_s = self._observed_after_detection(
                {predicate.fact_type, "log_event", "metric_sample"}, facts, related_components
            )
            if window_s < predicate.min_span_s:
                return PredicateOutcome(
                    status="UNKNOWN",
                    matched_facts=matched_facts,
                    explanation=(
                        f"Persistence is not examined: records cover {window_s:g}s after "
                        f"first detection, below the required {predicate.min_span_s:g}s."
                    ),
                    coverage_complete=False,
                    base_rule_ids=base_rule_ids,
                    missing_rule_ids=missing_rule_ids,
                )
        if below_count and coverage_complete and gaps:
            return PredicateOutcome(
                status="UNKNOWN",
                matched_facts=matched_facts,
                explanation=(
                    "Not enough matching observations, but absence is not established: "
                    + "; ".join(sorted(set(gaps)))
                    + "."
                ),
                coverage_complete=False,
                base_rule_ids=base_rule_ids,
                missing_rule_ids=[],
            )

        if predicate.absent:
            return self._conjunction_outcome(
                predicate,
                facts,
                related_components,
                matched_facts,
                match_count,
                base_rule_ids,
                missing_rule_ids,
            )

        history_note = ""
        if below_count and coverage_complete:
            history_gaps, history_note = self._change_history_check(
                predicate, blocked_on_related, related_components
            )
            if history_gaps:
                return PredicateOutcome(
                    status="UNKNOWN",
                    matched_facts=matched_facts,
                    explanation=(
                        f"{HISTORY_UNPROVEN}: {'; '.join(history_gaps)}. Retrieval "
                        "succeeded, but that does not show that no change occurred."
                    ),
                    coverage_complete=False,
                    base_rule_ids=base_rule_ids,
                    missing_rule_ids=[],
                )

        if predicate.kind == "not_exists":
            if match_count:
                return PredicateOutcome(
                    status="CONTRADICT",
                    matched_facts=matched_facts,
                    explanation=(
                        f"Absence predicate failed because {match_count} distinct "
                        f"matching {predicate.fact_type} observation(s) were found."
                    ),
                    coverage_complete=coverage_complete,
                    base_rule_ids=base_rule_ids,
                    missing_rule_ids=missing_rule_ids,
                )
            if coverage_complete:
                return PredicateOutcome(
                    status="MATCH",
                    matched_facts=[],
                    explanation=(
                        f"No matching {predicate.fact_type} observations were found and "
                        "all configured sources for this fact type were retrieved and "
                        "parsed completely."
                        f"{history_note}"
                    ),
                    coverage_complete=True,
                    base_rule_ids=base_rule_ids,
                    missing_rule_ids=[],
                )
            return PredicateOutcome(
                status="UNKNOWN",
                matched_facts=[],
                explanation=(
                    "No matching observations were found, but absence is not "
                    "established because source coverage is incomplete "
                    f"(missing rules: {', '.join(missing_rule_ids)})."
                ),
                coverage_complete=False,
                base_rule_ids=base_rule_ids,
                missing_rule_ids=missing_rule_ids,
            )

        if predicate.require_independent_sources and match_count:
            sources, lineages = _provenance_sets(unique_primary)
            independent = independent_count(
                unique_primary,
                self._independence,
                include_declared=self._independence.declared_may_support_high,
            )
            if independent < predicate.min_count:
                return PredicateOutcome(
                    status="UNKNOWN",
                    matched_facts=matched_facts,
                    explanation=(
                        f"Found {match_count} distinct matching observation(s), but "
                        f"genuine independence could not be established: "
                        f"{len(sources)} distinct source(s) and {len(lineages)} "
                        "distinct lineage(s), which do not by themselves show "
                        f"independence; effective origin count {independent}, required "
                        f"{predicate.min_count}. "
                        "Independence is not assumed."
                    ),
                    coverage_complete=coverage_complete,
                    base_rule_ids=base_rule_ids,
                    missing_rule_ids=missing_rule_ids,
                )

        if match_count >= predicate.min_count and predicate.min_span_s is not None:
            span_s = self._observed_span(unique_primary, predicate.observation_window_s)
            if span_s < predicate.min_span_s:
                return PredicateOutcome(
                    status="UNKNOWN",
                    matched_facts=matched_facts,
                    explanation=(
                        f"Persistence is not established: the matching observations span "
                        f"{span_s:g}s within {predicate.observation_window_s:g}s after first "
                        f"detection, below the required {predicate.min_span_s:g}s."
                    ),
                    coverage_complete=False,
                    base_rule_ids=base_rule_ids,
                    missing_rule_ids=[],
                )

        if match_count >= predicate.min_count:
            declared_note = (
                " Independence here rests on operator-declared, unverified assertions."
                if predicate.require_independent_sources
                and independent_count(
                    unique_primary, self._independence, include_declared=False
                )
                < predicate.min_count
                else ""
            )
            related_note = (
                f"; {len(unique_related)} related fact(s) also matched"
                if unique_related
                else ""
            )
            return PredicateOutcome(
                status="MATCH",
                matched_facts=matched_facts,
                explanation=(
                    f"Found {match_count} distinct matching {predicate.fact_type} "
                    f"observation(s) (required {predicate.min_count}){related_note}."
                    f"{declared_note}"
                ),
                coverage_complete=coverage_complete,
                base_rule_ids=base_rule_ids,
                missing_rule_ids=missing_rule_ids,
            )
        if coverage_complete:
            return PredicateOutcome(
                status="CONTRADICT",
                matched_facts=matched_facts,
                explanation=(
                    f"Found {match_count} distinct matching {predicate.fact_type} "
                    f"observation(s), below required count {predicate.min_count}, "
                    "with complete configured-source coverage."
                    f"{history_note}"
                ),
                coverage_complete=True,
                base_rule_ids=base_rule_ids,
                missing_rule_ids=[],
            )
        return PredicateOutcome(
            status="UNKNOWN",
            matched_facts=matched_facts,
            explanation=(
                f"Found {match_count} distinct matching {predicate.fact_type} "
                f"observation(s), below required count {predicate.min_count}, and "
                "source coverage is incomplete "
                f"(missing rules: {', '.join(missing_rule_ids)})."
            ),
            coverage_complete=False,
            base_rule_ids=base_rule_ids,
            missing_rule_ids=missing_rule_ids,
        )

    def _metric_outcome(
        self,
        predicate: PredicateRule,
        facts: list[Fact],
        source_success: dict[str, bool],
        related_components: set[str],
    ) -> PredicateOutcome:
        # Detections are read too: they can show a crossing the samples missed.
        fact_types = [predicate.fact_type, "detected_signal"]
        if predicate.log_correlation is not None:
            fact_types.append("log_event")
        rules = {t: self._rules.base_source_rule_ids(t) for t in fact_types}
        covered = {
            t: bool(ids) and all(source_success.get(i, False) for i in ids)
            for t, ids in rules.items()
        }
        first = self._first_detection()
        verdict = evaluate_metric_predicate(
            predicate,
            facts,
            first=first[1] if first else None,
            instant=_instant,
            matches_where=lambda fact: all(
                self._condition_matches(fact, item, related_components)
                for item in predicate.where
            ),
            tokens=_resource_tokens,
            related_components=related_components,
            affected_components=set(self._incident.affected_components),
            metrics_covered=covered["metric_sample"] and covered["detected_signal"],
            logs_covered=covered.get("log_event", True),
        )
        base = sorted(set().union(*rules.values()))
        return PredicateOutcome(
            status=verdict.status,
            matched_facts=sorted(
                _dedupe_observations(verdict.facts), key=lambda item: item.fact_id
            ),
            explanation=verdict.explanation,
            coverage_complete=verdict.complete,
            base_rule_ids=base,
            missing_rule_ids=[i for i in base if not source_success.get(i, False)],
        )

    def _conjunction_outcome(
        self,
        predicate: PredicateRule,
        facts: list[Fact],
        related_components: set[str],
        matched_facts: list[Fact],
        match_count: int,
        base_rule_ids: list[str],
        missing_rule_ids: list[str],
    ) -> PredicateOutcome:
        """``exists`` with ``absent``: something matched AND nothing matched ``absent``."""

        def outcome(
            status: str, matched: list[Fact], text: str, complete: bool
        ) -> PredicateOutcome:
            return PredicateOutcome(
                status=status,
                matched_facts=sorted(matched, key=lambda item: item.fact_id),
                explanation=text,
                coverage_complete=complete,
                base_rule_ids=base_rule_ids,
                missing_rule_ids=missing_rule_ids,
            )

        candidates = [fact for fact in facts if fact.fact_type == predicate.fact_type]
        blockers = [
            fact
            for fact in candidates
            if all(
                self._condition_matches(fact, item, related_components)
                for item in predicate.absent
            )
        ]
        complete = bool(base_rule_ids) and not missing_rule_ids
        if blockers:
            return outcome(
                "CONTRADICT",
                blockers,
                f"{len(blockers)} {predicate.fact_type} observation(s) that must be absent "
                "were found.",
                complete,
            )
        if not complete:
            return outcome(
                "UNKNOWN", matched_facts, "Absence needs complete source coverage.", False
            )
        gaps = {
            gap
            for where in (predicate.where, predicate.absent)
            if (
                gap := self._temporal_gap(predicate.fact_type, where, facts, related_components)
            )
        }
        if any(fact.component is None for fact in candidates):
            gaps.add(f"a {predicate.fact_type} names no component")
        # With no match, "none exists" covers every component, not only the relevant ones.
        claimed = related_components if match_count >= predicate.min_count else {"*"}
        conditions = [*predicate.where, *predicate.absent]
        windows = [float(c.value) for c in conditions if c.op in _WINDOW_OPS]
        first = self._first_detection()
        periods: set[str] = set()
        for rule in self._rules.source_rules:
            if rule.parser != "change_records" or rule.id not in base_rule_ids:
                continue
            histories = self._change_coverage.get(rule.id, [])
            if not histories:
                gaps.add("no change-history response is available")
            for history in histories:
                if history.problem is not None:
                    gaps.add(history.problem)
                elif first is None or not windows:
                    gaps.add("no bounded time window can be checked against coverage")
                elif gap := history.gap(first[1], max(windows), claimed):
                    gaps.add(gap)
                else:
                    periods.add(history.describe())
        if gaps:
            return outcome(
                "UNKNOWN",
                matched_facts,
                f"{HISTORY_UNPROVEN}: {'; '.join(sorted(gaps))}.",
                False,
            )
        note = f" Source-declared coverage: {', '.join(sorted(periods))}." if periods else ""
        if match_count >= predicate.min_count:
            return outcome(
                "MATCH",
                matched_facts,
                f"Found {match_count} matching observation(s) and none that must be absent."
                f"{note}",
                True,
            )
        return outcome(
            "CONTRADICT", [], f"Complete coverage holds no matching observation.{note}", True
        )

    def _change_history_check(
        self,
        predicate: PredicateRule,
        blocked_on_related: bool,
        related_components: set[str],
    ) -> tuple[list[str], str]:
        """Gaps in (and a note on) change history that an absence claim relies on."""

        claims = [(predicate.fact_type, predicate.where)]
        if blocked_on_related:
            claims += [(item.fact_type, item.where) for item in predicate.related]
        first = self._first_detection()
        gaps: set[str] = set()
        periods: set[str] = set()
        for fact_type, where in claims:
            windows = [float(item.value) for item in where if item.op in _WINDOW_OPS]
            for rule in self._rules.source_rules:
                if rule.parser != "change_records":
                    continue
                if rule.id not in self._rules.base_source_rule_ids(fact_type):
                    continue
                histories = self._change_coverage.get(rule.id, [])
                if not histories:
                    gaps.add("no change-history response is available")
                for history in histories:
                    if history.problem is not None:
                        gaps.add(history.problem)
                    elif first is None or not windows:
                        gaps.add("no bounded time window can be checked against coverage")
                    elif gap := history.gap(first[1], max(windows), related_components):
                        gaps.add(gap)
                    else:
                        periods.add(history.describe())
        note = (
            " Change-history coverage is declared by the source (not independently "
            f"verified): {', '.join(sorted(periods))}."
            if periods
            else ""
        )
        return sorted(gaps), note

    def _missing_locators(
        self,
        rule_ids: list[str],
        missing_source_locs: dict[str, list[str]],
    ) -> list[str]:
        locators: set[str] = set()
        by_id = {rule.id: rule for rule in self._rules.source_rules}
        for rule_id in rule_ids:
            locators.update(missing_source_locs.get(rule_id, []))
            rule = by_id.get(rule_id)
            if rule is not None and rule.locator:
                locators.add(rule.locator)
        return sorted(locators)

    def _evaluate_hypotheses(
        self,
        outcomes: dict[str, PredicateOutcome],
        source_success: dict[str, bool],
        missing_source_locs: dict[str, list[str]],
    ) -> tuple[
        list[HypothesisEvaluation],
        list[HypothesisLink],
        list[HypothesisLink],
        list[MissingEvidence],
        list[str],
    ]:
        del source_success
        predicates = {rule.id: rule for rule in self._rules.predicates}
        hypotheses: list[HypothesisEvaluation] = []
        all_supporting: list[HypothesisLink] = []
        all_contradicting: list[HypothesisLink] = []
        all_missing: list[MissingEvidence] = []
        all_assumptions: list[str] = []

        for template in self._templates.hypotheses:
            supporting: list[HypothesisLink] = []
            contradicting: list[HypothesisLink] = []
            missing: list[MissingEvidence] = []
            assumptions: list[str] = []
            unresolved_counters: list[str] = []

            def handle(ref: Any, role: Literal["support", "contradict"]) -> None:
                predicate = predicates[ref.predicate]
                outcome = outcomes[predicate.id]
                description = (
                    ref.description or predicate.description or predicate.id
                )
                if outcome.status == "UNKNOWN":
                    if role == "contradict":
                        unresolved_counters.append(predicate.id)
                    locators = self._missing_locators(
                        outcome.missing_rule_ids, missing_source_locs
                    )
                    missing.append(
                        MissingEvidence(
                            evidence_type="predicate",
                            evidence_id=predicate.id,
                            reason=outcome.explanation,
                            fact_type=predicate.fact_type,
                            source_rule_ids=outcome.missing_rule_ids,
                            locators=locators,
                        )
                    )
                    assumptions.append(
                        f"Hypothesis '{template.id}' leaves predicate "
                        f"'{predicate.id}' unresolved: {outcome.explanation}"
                    )
                    return

                if role == "support":
                    if outcome.status == "MATCH":
                        relationship = "supports"
                        explanation = (
                            f"Support predicate '{predicate.id}' matched: "
                            f"{outcome.explanation}"
                        )
                    else:
                        relationship = "contradicts"
                        explanation = (
                            f"Support predicate '{predicate.id}' was contradicted by "
                            f"complete coverage: {outcome.explanation}"
                        )
                else:
                    if outcome.status == "CONTRADICT":
                        # A failed counter-indicator is not positive support for the
                        # hypothesis, and absence of a configuration key must not be
                        # converted into evidence for it.
                        return
                    if predicate.fact_type == "config_value":
                        # A configured value is not a measurement, and predicates
                        # cannot compare it with an observed load, so it cannot
                        # argue against a cause.
                        return
                    relationship = "contradicts"
                    explanation = (
                        f"Contradicting predicate '{predicate.id}' matched: "
                        f"{outcome.explanation}"
                    )

                retrieval_ids = sorted(
                    {
                        evidence.retrieval_id
                        for fact in outcome.matched_facts
                        for evidence in fact.evidence_refs
                    }
                )
                link = HypothesisLink(
                    hypothesis_id=template.id,
                    predicate_id=predicate.id,
                    relationship=relationship,  # type: ignore[arg-type]
                    description=description,
                    explanation=explanation,
                    fact_ids=[fact.fact_id for fact in outcome.matched_facts],
                    evidence_retrieval_ids=retrieval_ids,
                    source_rule_ids=outcome.base_rule_ids,
                    coverage_complete=outcome.coverage_complete,
                    implied_by=predicate.implied_by,
                    absence_implied=self._rules.absence_implied(predicate.id),
                )
                if relationship == "supports":
                    supporting.append(link)
                    all_supporting.append(link)
                else:
                    contradicting.append(link)
                    all_contradicting.append(link)

            for ref in template.supports:
                handle(ref, "support")
            for ref in template.contradicts:
                handle(ref, "contradict")

            supporting.sort(key=lambda item: (item.predicate_id, item.relationship))
            contradicting.sort(key=lambda item: (item.predicate_id, item.relationship))
            missing = _dedupe_missing(missing)
            if supporting and contradicting:
                status: Any = "MIXED_EVIDENCE"
            elif contradicting:
                status = "CONTRADICTED_BY_AVAILABLE_EVIDENCE"
            elif supporting:
                status = "SUPPORTED_BY_AVAILABLE_EVIDENCE"
            else:
                status = "UNRESOLVED"
            hypotheses.append(
                HypothesisEvaluation(
                    hypothesis_id=template.id,
                    label=template.label,
                    cause_category=template.cause_category,
                    status=status,
                    supporting_evidence=supporting,
                    contradicting_evidence=contradicting,
                    missing_evidence=missing,
                    unresolved_assumptions=sorted(set(assumptions)),
                    unresolved_counter_predicate_ids=sorted(unresolved_counters),
                )
            )
            all_missing.extend(missing)
            all_assumptions.extend(assumptions)

        return (
            hypotheses,
            all_supporting,
            all_contradicting,
            all_missing,
            all_assumptions,
        )

    @staticmethod
    def _build_timeline(facts: list[Fact]) -> list[TimelineEntry]:
        timeline: list[TimelineEntry] = []
        for fact in facts:
            if fact.timestamp is None:
                continue
            if isinstance(fact.value, str):
                statement = fact.value
            else:
                statement = f"{fact.fact_type}={canonical_json(fact.value)}"
            timeline.append(
                TimelineEntry(
                    timestamp=fact.timestamp,
                    fact_id=fact.fact_id,
                    fact_type=fact.fact_type,
                    classification=fact.classification,
                    component=fact.component,
                    statement=statement,
                    evidence_retrieval_ids=sorted(
                        {ref.retrieval_id for ref in fact.evidence_refs}
                    ),
                )
            )
        return sorted(
            timeline,
            key=lambda entry: (
                _timeline_sort_key(entry.timestamp),
                entry.fact_id,
                entry.fact_type,
            ),
        )

    @staticmethod
    def _summarise_audit(
        audit_events: tuple[dict[str, Any], ...],
        *,
        inherited_evidence_count: int,
        evidence: list[CollectedEvidence],
    ) -> InvestigationAuditSummary:
        tool_calls = [
            event for event in audit_events if event.get("event") == "TOOL_CALL"
        ]
        blocked_attempts = sum(
            1
            for event in audit_events
            if event.get("event") == "WRITE_ATTEMPT_BLOCKED"
        )
        rejected_calls = sum(
            1
            for event in audit_events
            if event.get("event")
            in {"OPERATION_NOT_ALLOWED", "PATH_REJECTED", "TARGET_ERROR"}
        )
        return InvestigationAuditSummary(
            gateway_calls=len(tool_calls),
            inherited_evidence_count=inherited_evidence_count,
            blocked_attempts=blocked_attempts,
            rejected_calls=rejected_calls,
            all_retrievals_read_only_verified=all(
                event.get("read_only_verified") is True for event in tool_calls
            )
            and all(item.read_only_verified for item in evidence),
        )


def run_investigation(
    incident: Incident,
    gateway: ReadOnlyGateway,
    *,
    templates_path: str | Path = DEFAULT_TEMPLATES_PATH,
    templates: HypothesisTemplates | None = None,
    manifest_locator: str = MANIFEST_LOCATOR,
    manifest_source_id: str | None = None,
    independence: IndependenceConfig | None = None,
) -> InvestigationResult:
    """Investigate one T3 incident using only read-only gateway retrievals.

    The returned object contains evidence-linked competing hypotheses, never a
    final diagnosis or confidence score. Live integrations pass the demo
    evidence manifest locator (for example ``/manifest.json``) explicitly.
    """
    return evaluate_snapshot(
        capture_investigation(
            incident,
            gateway,
            templates_path=templates_path,
            templates=templates,
            manifest_locator=manifest_locator,
            manifest_source_id=manifest_source_id,
            independence=independence,
        )
    )


def capture_investigation(
    incident: Incident,
    gateway: ReadOnlyGateway,
    *,
    templates_path: str | Path = DEFAULT_TEMPLATES_PATH,
    templates: HypothesisTemplates | None = None,
    manifest_locator: str = MANIFEST_LOCATOR,
    manifest_source_id: str | None = None,
    independence: IndependenceConfig | None = None,
) -> InvestigationSnapshot:
    """Retrieve all evidence for one incident and freeze it for evaluation."""
    if not isinstance(incident, Incident):
        raise TypeError("incident must be a corroborix.detection.Incident")
    if not isinstance(gateway, ReadOnlyGateway):
        raise TypeError("gateway must be a read-only gateway implementation")
    loaded = (
        load_hypothesis_templates(templates_path)
        if templates is None
        else templates
    )
    if not isinstance(loaded, HypothesisTemplates):
        raise TypeError("templates must be a HypothesisTemplates instance")
    return InvestigationEngine(
        incident,
        gateway,
        loaded,
        manifest_locator=manifest_locator,
        manifest_source_id=manifest_source_id,
        independence=independence,
    ).capture()


def evaluate_snapshot(
    snapshot: InvestigationSnapshot,
    *,
    withheld_facts: Collection[str] = (),
    withheld_retrievals: Collection[str] = (),
    withdrawn_coverage: Collection[str] = (),
) -> InvestigationResult:
    """Rebuild the investigation result from captured evidence, without retrieval.

    Withheld evidence can only keep a predicate's outcome or make it UNKNOWN.
    ``withheld_retrievals`` names retrievals of which no fact remains, and
    ``withdrawn_coverage`` change histories whose claim to be complete is not trusted.
    """

    return InvestigationEngine.evaluate(
        snapshot,
        withheld_facts=withheld_facts,
        withheld_retrievals=withheld_retrievals,
        withdrawn_coverage=withdrawn_coverage,
    )


__all__ = [
    "InvestigationEngine",
    "capture_investigation",
    "evaluate_snapshot",
    "run_investigation",
]
