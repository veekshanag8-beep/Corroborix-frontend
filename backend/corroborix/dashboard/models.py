"""Response models of the dashboard API. Engine models are reused where they fit."""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import Field

from corroborix.detection.models import Comparator, ReadOnlyAuditSummary, RuleType
from corroborix.diagnosis.models import (
    CompetingHypothesis,
    ComponentAttribution,
    ConfidenceGrade,
    HypothesisAssessment,
)
from corroborix.fragility.models import (
    BoundsResult,
    ChallengeSummary,
    DiagnosisEffect,
    DiagnosisSummary,
    Fraction,
    LoadBearingEvidence,
    RemovalCounts,
    RemovalStability,
)
from corroborix.independence import IndependenceState
from corroborix.investigation.models import (
    CollectedEvidence,
    ComponentRelationship,
    FactClassification,
    HypothesisEvaluation,
    HypothesisLink,
    InvestigationAuditSummary,
    InvestigationIssue,
    MissingEvidence,
)
from corroborix.schemas.common import StrictModel

DASHBOARD_SCHEMA_VERSION = "corroborix-dashboard-v1"

# live: read from the running telemetry source for this request
# artifact: read from a persisted live-run artifact
# last_known: real telemetry, but not current
# not_run: the incident is recorded, but this analysis was never run for it
# unavailable: there is nothing truthful to return; ``notice`` says why
DataState = Literal["live", "artifact", "last_known", "not_run", "unavailable"]
ConnectionStatus = Literal["connected", "disconnected", "unknown"]
ConditionStatus = Literal["ACTIVE", "RESOLVED", "NOT_TRACKED", "UNKNOWN"]
DiagnosisOutcome = Literal["DIAGNOSED", "ABSTAINED", "NOT_RUN"]

T = TypeVar("T")


class Envelope(StrictModel, Generic[T]):
    schema_version: Literal["corroborix-dashboard-v1"] = DASHBOARD_SCHEMA_VERSION
    state: DataState
    generated_at: str
    as_of: str | None = None  # when the underlying data was recorded
    notice: str | None = None
    data: T | None = None


# ── Telemetry ────────────────────────────────────────────────────────────────


class MetricPoint(StrictModel):
    t: str
    value: float


class RuleView(StrictModel):
    rule_id: str
    rule_type: RuleType
    metric: str
    comparator: Comparator
    threshold: float
    severity: str
    title: str | None = None
    # False for rate rules, whose threshold is a relative or absolute increase and so
    # cannot be compared with a metric value.
    fixed_limit: bool
    condition: str


class SeriesView(StrictModel):
    metric: str
    component: str
    unit: str | None = None
    description: str | None = None
    query: str
    points: list[MetricPoint]


class SignalView(StrictModel):
    detection_id: str
    rule_id: str
    rule_type: RuleType
    title: str | None = None
    metric: str
    component: str
    observed_at: str
    value: float
    unit: str | None = None
    comparator: Comparator
    threshold: float
    previous_value: float | None = None
    severity: str
    incident_id: str | None = None
    run_id: str | None = None


class PrometheusView(StrictModel):
    status: ConnectionStatus
    url: str
    newest_sample_at: str | None = None
    detail: str | None = None


class DetectorView(StrictModel):
    """The real detector applied to the current lookback window, without saving state."""

    evaluated: bool
    evaluated_at: str | None = None
    lookback_s: float | None = None
    firing: list[SignalView] = Field(default_factory=list)
    incomplete_metrics: list[str] = Field(default_factory=list)
    not_evaluated_reason: str | None = None


class ComponentView(StrictModel):
    component: str
    status: Literal["healthy", "degraded", "critical", "unknown"]
    note: str


class TelemetryPayload(StrictModel):
    prometheus: PrometheusView
    window_start: str
    window_end: str
    step_s: float | None
    series: list[SeriesView]
    rules: list[RuleView]
    detector: DetectorView
    recorded_signals: list[SignalView]
    components: list[ComponentView]


# ── Incidents and activity ───────────────────────────────────────────────────


class IncidentView(StrictModel):
    incident_id: str
    run_id: str
    title: str
    summary: str
    status: str
    severity: str
    affected_components: list[str]
    started_at: str
    detected_at: str
    recorded_at: str
    detection_rule_ids: list[str]
    source_mode: str
    input_kind: str
    investigated: bool
    diagnosis_status: DiagnosisOutcome
    confidence_grade: ConfidenceGrade | None = None
    condition_status: ConditionStatus
    condition_note: str
    condition_changed_at: str | None = None


class LatestRun(StrictModel):
    run_id: str
    recorded_at: str
    outcome: Literal["INVESTIGATED", "NO_NEW_INCIDENT"]
    incident_id: str | None = None


class InvalidArtifactView(StrictModel):
    name: str
    reason: str


class ArtifactAvailability(StrictModel):
    location: str
    directory_exists: bool
    valid: int
    invalid: list[InvalidArtifactView]
    not_read: int
    runs_without_new_incident: int
    latest_run: LatestRun | None = None


class IncidentsPayload(StrictModel):
    incidents: list[IncidentView]
    artifacts: ArtifactAvailability


class ActivityView(StrictModel):
    id: str
    t: str
    kind: Literal["signal", "incident", "resolution", "diagnosis", "abstention", "run"]
    text: str
    incident_id: str | None = None
    run_id: str


class ActivityPayload(StrictModel):
    events: list[ActivityView]
    truncated: bool = False


# ── Investigation ────────────────────────────────────────────────────────────


class EvidenceIndependence(StrictModel):
    state: IndependenceState
    explanation: str
    shares_origin_with: list[str] = Field(default_factory=list)


class EvidenceView(CollectedEvidence):
    independence: EvidenceIndependence


class FactView(StrictModel):
    fact_id: str
    fact_type: str
    classification: FactClassification
    component: str | None = None
    timestamp: str | None = None
    statement: str
    retrieval_ids: list[str]


class StageView(StrictModel):
    stage: Literal[
        "signal_detected",
        "incident_created",
        "evidence_collected",
        "facts_extracted",
        "hypotheses_evaluated",
        "diagnosis",
        "abstention",
    ]
    t: str | None  # None: the backend records no time for this stage
    title: str
    detail: str


class InvestigationPayload(StrictModel):
    incident: IncidentView
    signals: list[SignalView]
    stages: list[StageView]
    evidence: list[EvidenceView]
    facts: list[FactView]
    hypotheses: list[HypothesisEvaluation]
    supporting_evidence: list[HypothesisLink]
    contradicting_evidence: list[HypothesisLink]
    missing_evidence: list[MissingEvidence]
    assumptions: list[str]
    component_relationships: list[ComponentRelationship]
    issues: list[InvestigationIssue]
    limitations: list[str]
    read_only_audit: InvestigationAuditSummary


# ── Diagnosis ────────────────────────────────────────────────────────────────


class DiagnosisFactView(StrictModel):
    fact_id: str
    fact_type: str
    classification: FactClassification
    timestamp: str | None = None
    retrieval_ids: list[str]


class ClaimView(StrictModel):
    claim_id: str
    claim_type: str
    statement: str


class DiagnosisPayload(StrictModel):
    incident_id: str
    run_id: str
    status: Literal["DIAGNOSED", "INSUFFICIENT_EVIDENCE"]
    leading_hypothesis_id: str | None
    leading_hypothesis_label: str | None
    affected_components: list[ComponentAttribution]
    confidence_grade: ConfidenceGrade
    confidence_explanation: str
    uncapped_confidence_grade: ConfidenceGrade
    confidence_cap_reasons: list[str]
    supporting_evidence: list[DiagnosisFactView]
    contradicting_evidence: list[DiagnosisFactView]
    missing_evidence: list[MissingEvidence]
    assumptions: list[str]
    abstention_reasons: list[str]
    hypothesis_assessments: list[HypothesisAssessment]
    competing_hypotheses: list[CompetingHypothesis]
    claims: list[ClaimView]
    limitations: list[str]
    llm_used: bool
    b1_complete: bool


# ── Fragility ────────────────────────────────────────────────────────────────


class CorroborationView(StrictModel):
    """Counts the diagnosis itself recorded for its leading hypothesis."""

    supporting_facts: int
    supporting_retrievals: int
    supporting_lineages: int
    effective_origins: int
    verified_independent_origins: int


class PerturbationView(StrictModel):
    perturbation_id: str
    kind: str
    target: str
    explanation: str
    same_effect_as: list[str]
    removed_count: int
    remaining_count: int
    effect: DiagnosisEffect | None
    not_evaluated_reason: str | None = None


class FragilityPayload(StrictModel):
    incident_id: str
    report_only: Literal[True] = True
    is_probability: Literal[False] = False
    status: RemovalStability | None
    not_run_reason: str | None = None
    status_reason: str | None = None
    condition: str | None = None
    metric_label: str | None = None
    baseline: DiagnosisSummary | None = None
    counts: RemovalCounts | None = None
    robustness_fraction: Fraction | None = None
    same_leader_fraction: Fraction | None = None
    independence_bounds: BoundsResult | None = None
    load_bearing_evidence: list[LoadBearingEvidence] = Field(default_factory=list)
    perturbations: list[PerturbationView] = Field(default_factory=list)
    challenges: ChallengeSummary | None = None
    corroboration: CorroborationView | None = None
    limitations: list[str] = Field(default_factory=list)


# ── Audit and system ─────────────────────────────────────────────────────────


class RetrievalView(StrictModel):
    id: str
    t: str
    run_id: str
    incident_id: str | None = None
    retrieval_id: str | None = None
    stage: Literal["detection", "investigation"]
    operation: str
    purpose: str
    source_id: str
    locator: str
    raw_sha256: str
    read_only_verified: bool


class RunAudit(StrictModel):
    run_id: str
    incident_id: str | None = None
    recorded_at: str
    detection: ReadOnlyAuditSummary
    investigation: InvestigationAuditSummary | None = None


class AuditPayload(StrictModel):
    audit_mode: str
    all_retrievals_read_only_verified: bool
    gateway_calls: int
    blocked_attempts: int
    rejected_calls: int
    refusals_itemised: Literal[False] = False  # artifacts record counts only
    runs: list[RunAudit]
    retrievals: list[RetrievalView]
    truncated: bool = False


class ServiceCheck(StrictModel):
    name: str
    kind: str
    url: str
    status: ConnectionStatus
    detail: str
    checked_at: str | None = None


class SettingView(StrictModel):
    key: str
    value: str
    hint: str | None = None


class SystemPayload(StrictModel):
    service: str
    version: str
    status: Literal["ok", "degraded"]
    configuration: str
    configuration_error: str | None = None
    integration_mode: str | None = None
    data_source: str | None = None
    prometheus: ServiceCheck | None = None
    demo_service: ServiceCheck | None = None
    artifacts: ArtifactAvailability | None = None
    active_conditions: int | None = None
    last_artifact_at: str | None = None
    detection_rules: list[RuleView] = Field(default_factory=list)
    settings: list[SettingView] = Field(default_factory=list)
    deferred_features: list[str] = Field(default_factory=list)
