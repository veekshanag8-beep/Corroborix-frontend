"""Validation and loading for configurable T4 investigation templates."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field, ValidationError, field_validator, model_validator

from corroborix.schemas.common import StrictModel

from .models import (
    HYPOTHESIS_TEMPLATES_SCHEMA_VERSION,
    INVESTIGATION_RULES_SCHEMA_VERSION,
    canonical_json_bytes,
)

SourceParser = Literal["change_records", "log_lines", "yaml_config", "metric_samples"]
ConditionOperator = Literal[
    "eq",
    "neq",
    "in",
    "not_in",
    "contains",
    "glob",
    "before_incident_started_at",
    "before_incident_detected_at",
    "on_or_before_incident_started_at",
    "after_first_detection",
    "within_s_before_first_detection",
    "no_older_than_s_before_first_detection",
    "in_incident_components",
    "not_in_incident_components",
    "in_relevant_components",
    "not_in_relevant_components",
    "gte_field",
    "lte_field",
    "eq_field",
    "neq_field",
]
_PREDICATE_ATTRIBUTE_REF = re.compile(r"^(left|right)\.[A-Za-z0-9_.-]+$")
_VALUE_REQUIRED_OPS = {"eq", "neq", "in", "not_in", "contains", "glob"}
_FIELD_COMPARE_OPS = {"gte_field", "lte_field", "eq_field", "neq_field"}
_TEMPORAL_OPS = {
    "after_first_detection",
    "within_s_before_first_detection",
    "no_older_than_s_before_first_detection",
}
_BUILTIN_FACT_COVERAGE = {"detected_signal": {"incident-detection"}}


class InvestigationConfigError(ValueError):
    """Raised when investigation templates or rules are missing or invalid."""


def _non_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value.strip()


class SourceRule(StrictModel):
    id: str = Field(min_length=1)
    source_kind: str = Field(min_length=1)
    parser: SourceParser
    fact_type: str = Field(min_length=1)
    statement_fact_type: str | None = None
    locator: str | None = None
    locator_glob: str | None = None
    enabled: bool = True

    @field_validator(
        "id", "source_kind", "fact_type", "statement_fact_type", "locator", "locator_glob"
    )
    @classmethod
    def _validate_strings(cls, value: str | None) -> str | None:
        return None if value is None else _non_blank(value)

    @model_validator(mode="after")
    def _validate_parser_fields(self) -> "SourceRule":
        if self.locator is not None and self.locator_glob is not None:
            raise ValueError("source rule may set locator or locator_glob, not both")
        if self.statement_fact_type is not None:
            if self.parser != "change_records":
                raise ValueError(
                    "statement_fact_type is only supported for change_records sources"
                )
            if self.statement_fact_type == self.fact_type:
                raise ValueError("statement_fact_type must differ from fact_type")
        return self

    @property
    def produced_fact_types(self) -> tuple[str, ...]:
        if self.statement_fact_type is None:
            return (self.fact_type,)
        return (self.fact_type, self.statement_fact_type)


class DerivationRule(StrictModel):
    id: str = Field(min_length=1)
    kind: Literal["join_equality"] = "join_equality"
    output_fact_type: str = Field(min_length=1)
    classification: Literal["DERIVED"] = "DERIVED"
    left_fact_type: str = Field(min_length=1)
    left_field: str = Field(min_length=1)
    right_fact_type: str = Field(min_length=1)
    right_field: str = Field(min_length=1)
    attributes: dict[str, str] = Field(default_factory=dict)
    component_from: Literal["left", "right"] | None = "left"
    timestamp_from: Literal["left", "right"] | None = "left"
    statement: str = Field(min_length=1)

    @field_validator(
        "id",
        "output_fact_type",
        "left_fact_type",
        "left_field",
        "right_fact_type",
        "right_field",
        "statement",
    )
    @classmethod
    def _validate_text(cls, value: str) -> str:
        return _non_blank(value)

    @model_validator(mode="after")
    def _validate_attributes(self) -> "DerivationRule":
        for key, source_ref in self.attributes.items():
            if not key.strip():
                raise ValueError("derivation attribute names must not be blank")
            if not _PREDICATE_ATTRIBUTE_REF.match(source_ref):
                raise ValueError(
                    f"derivation attribute {key!r} must reference left.<field> or right.<field>"
                )
        return self


class WhereCondition(StrictModel):
    field: str = Field(min_length=1)
    op: ConditionOperator
    value: Any = None
    other_field: str | None = None

    @field_validator("field", "other_field")
    @classmethod
    def _validate_field(cls, value: str | None) -> str | None:
        return None if value is None else _non_blank(value)

    @model_validator(mode="after")
    def _validate_operator_arguments(self) -> "WhereCondition":
        if self.op in _VALUE_REQUIRED_OPS and self.value is None:
            raise ValueError(f"operator {self.op!r} requires a value")
        if self.op in {"in", "not_in"} and not isinstance(self.value, list):
            raise ValueError(f"operator {self.op!r} requires a list value")
        if self.op in {
            "within_s_before_first_detection",
            "no_older_than_s_before_first_detection",
        } and not (
            isinstance(self.value, (int, float))
            and not isinstance(self.value, bool)
            and 0 < self.value < float("inf")
        ):
            raise ValueError(f"operator {self.op!r} requires a positive number of seconds")
        if self.op in _FIELD_COMPARE_OPS and self.other_field is None:
            raise ValueError(f"operator {self.op!r} requires other_field")
        return self


class RelatedFactCondition(StrictModel):
    """Require a token-level resource relation to another observed fact."""

    fact_type: str = Field(min_length=1)
    field: str = Field(min_length=1)
    main_field: str = Field(min_length=1)
    where: list[WhereCondition] = Field(default_factory=list)
    min_shared_tokens: int = Field(default=1, ge=1)

    @field_validator("fact_type", "field", "main_field")
    @classmethod
    def _validate_text(cls, value: str) -> str:
        return _non_blank(value)


class MetricSelector(StrictModel):
    """Which metric series a metric predicate reads, and what its values mean.

    A sample is a breach if ``value <unhealthy_comparator> unhealthy_threshold``. It is
    healthy only inside [healthy_min, healthy_max]. A value that is neither shows
    neither saturation nor health. Units must equal ``unit`` exactly; nothing is converted.
    """

    metric: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    unhealthy_comparator: Literal["gte", "gt", "lte", "lt"]
    unhealthy_threshold: float = Field(allow_inf_nan=False)
    healthy_min: float | None = Field(default=None, allow_inf_nan=False)
    healthy_max: float | None = Field(default=None, allow_inf_nan=False)
    # Extra phrases that tie a log to this resource, besides words of the metric name.
    log_terms: list[str] = Field(default_factory=list)

    @field_validator("metric", "unit")
    @classmethod
    def _validate_text(cls, value: str) -> str:
        return _non_blank(value)

    @field_validator("log_terms")
    @classmethod
    def _validate_terms(cls, value: list[str]) -> list[str]:
        return [_non_blank(term) for term in value]

    @model_validator(mode="after")
    def _validate_ranges(self) -> "MetricSelector":
        low, high, limit = self.healthy_min, self.healthy_max, self.unhealthy_threshold
        upper_bad = self.unhealthy_comparator in {"gt", "gte"}
        near = high if upper_bad else low
        if near is None:
            bound = "healthy_max" if upper_bad else "healthy_min"
            raise ValueError(f"{self.unhealthy_comparator!r} requires {bound}")
        if low is not None and high is not None and low > high:
            raise ValueError("healthy_min cannot exceed healthy_max")
        if (upper_bad and near >= limit) or (not upper_bad and near <= limit):
            raise ValueError("the healthy range must not reach the unhealthy threshold")
        return self


class MetricCheck(StrictModel):
    """Sample window and sufficiency rules of a metric predicate."""

    selectors: list[MetricSelector] = Field(min_length=1)
    window_before_s: float = Field(gt=0, allow_inf_nan=False)
    window_after_s: float = Field(gt=0, allow_inf_nan=False)
    # Sufficiency: needed before any claim that a metric stayed healthy.
    min_samples: int = Field(default=3, ge=2)
    min_span_s: float = Field(gt=0, allow_inf_nan=False)
    max_gap_s: float = Field(gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _span_fits(self) -> "MetricCheck":
        if self.min_span_s > self.window_before_s + self.window_after_s:
            raise ValueError("min_span_s cannot exceed the sample window")
        return self


class LogCorrelation(StrictModel):
    """A log about the same component and resource, close in time to a breach."""

    levels: list[str] = Field(min_length=1)
    within_s_before_first_detection: float = Field(gt=0, allow_inf_nan=False)
    max_lag_s: float = Field(gt=0, allow_inf_nan=False)
    # Words a log must share with the metric name, capped at how many the name has.
    min_shared_tokens: int = Field(default=2, ge=1)


METRIC_KINDS = frozenset(
    {"metric_breach", "metric_within_range", "log_precedes_metric_breach"}
)


class PredicateRule(StrictModel):
    id: str = Field(min_length=1)
    kind: Literal[
        "exists",
        "not_exists",
        "metric_breach",
        "metric_within_range",
        "log_precedes_metric_breach",
    ]
    metric_check: MetricCheck | None = None
    log_correlation: LogCorrelation | None = None
    # ``exists`` only: additionally no fact of fact_type may satisfy all of these.
    absent: list[WhereCondition] = Field(default_factory=list)
    # A predicate whose contradiction restates this one's. In a hypothesis that both
    # contradict, this one is reported but not counted again. Operator-asserted.
    implied_by: str | None = None
    fact_type: str = Field(min_length=1)
    where: list[WhereCondition] = Field(default_factory=list)
    related: list[RelatedFactCondition] = Field(default_factory=list)
    min_count: int = Field(default=1, ge=1)
    require_independent_sources: bool = False
    description: str | None = None
    # Persistence: matches must span at least this long, inside the window after detection.
    min_span_s: float | None = Field(default=None, gt=0)
    observation_window_s: float = Field(default=3600, gt=0)
    # Recovery (predicates using after_first_detection): nothing is decided until the
    # records cover this long after first detection.
    min_observation_s: float = Field(default=60, gt=0)
    # Logs alone contradict recovery only with this many abnormal observations that
    # also span min_observation_s. Measured metrics are assessed separately.
    min_persisting_observations: int = Field(default=3, ge=2)
    # A metric has returned when its distance from baseline is at most this fraction
    # of the distance seen at detection.
    recovery_tolerance: float = Field(default=0.2, ge=0, lt=1)

    @field_validator("id", "fact_type", "description")
    @classmethod
    def _validate_text(cls, value: str | None) -> str | None:
        return None if value is None else _non_blank(value)

    # Two or more detected signals can all share one timestamp, so a rule that
    # counts them always needs a time span, even when the field is omitted.
    @model_validator(mode="before")
    @classmethod
    def _default_span(cls, data: Any) -> Any:
        if not isinstance(data, dict) or data.get("min_span_s") is not None:
            return data
        count, window = data.get("min_count"), data.get("observation_window_s", 3600)
        if (
            data.get("kind") == "exists"
            and data.get("fact_type") == "detected_signal"
            and isinstance(count, int)
            and count >= 2
            and isinstance(window, (int, float))
        ):
            return {**data, "min_span_s": min(30.0, window)}
        return data

    @model_validator(mode="after")
    def _validate_kind_arguments(self) -> "PredicateRule":
        metric_kind = self.kind in METRIC_KINDS
        if metric_kind != (self.metric_check is not None):
            raise ValueError("metric_check is required by, and only allowed on, metric kinds")
        correlates = self.kind == "log_precedes_metric_breach"
        if correlates != (self.log_correlation is not None):
            raise ValueError("log_correlation belongs to log_precedes_metric_breach only")
        if metric_kind:
            if self.fact_type != "metric_sample":
                raise ValueError("metric kinds read fact_type metric_sample")
            if self.related or self.require_independent_sources or self.min_count != 1:
                raise ValueError("metric kinds do not take related, min_count or independence")
            if any(item.op in _TEMPORAL_OPS for item in self.where):
                raise ValueError("metric kinds take their time window from metric_check")
        if self.absent and self.kind != "exists":
            raise ValueError("absent is only supported on exists predicates")
        return self

    @model_validator(mode="after")
    def _span_fits_window(self) -> "PredicateRule":
        if self.min_span_s is not None and self.min_span_s > self.observation_window_s:
            raise ValueError("min_span_s cannot exceed observation_window_s")
        return self


class InvestigationConfig(StrictModel):
    schema_version: Literal["mvp-investigation-rules-v1"] = (
        INVESTIGATION_RULES_SCHEMA_VERSION
    )
    source_rules: list[SourceRule] = Field(min_length=1)
    derivations: list[DerivationRule] = Field(default_factory=list)
    predicates: list[PredicateRule] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_references(self) -> "InvestigationConfig":
        source_ids = [rule.id for rule in self.source_rules]
        if len(set(source_ids)) != len(source_ids):
            raise ValueError("source rule ids must be unique")
        derivation_ids = [rule.id for rule in self.derivations]
        if len(set(derivation_ids)) != len(derivation_ids):
            raise ValueError("derivation ids must be unique")
        predicate_ids = [rule.id for rule in self.predicates]
        if len(set(predicate_ids)) != len(predicate_ids):
            raise ValueError("predicate ids must be unique")

        known_fact_types: set[str] = set(_BUILTIN_FACT_COVERAGE)
        for rule in self.source_rules:
            known_fact_types.update(rule.produced_fact_types)

        for derivation in self.derivations:
            for input_type in (derivation.left_fact_type, derivation.right_fact_type):
                if input_type not in known_fact_types:
                    raise ValueError(
                        f"derivation {derivation.id!r} references unknown fact type "
                        f"{input_type!r}"
                    )
            if derivation.output_fact_type in known_fact_types:
                raise ValueError(
                    f"derivation {derivation.id!r} output fact type "
                    f"{derivation.output_fact_type!r} is already produced"
                )
            known_fact_types.add(derivation.output_fact_type)

        prerequisites = {rule.id: rule.implied_by for rule in self.predicates}
        for start in prerequisites:
            seen = {start}
            current = prerequisites[start]
            while current is not None:
                if current not in prerequisites:
                    raise ValueError(f"implied_by references unknown predicate {current!r}")
                if current in seen:
                    raise ValueError(f"implied_by forms a cycle at predicate {current!r}")
                seen.add(current)
                current = prerequisites[current]

        for predicate in self.predicates:
            if predicate.fact_type not in known_fact_types:
                raise ValueError(
                    f"predicate {predicate.id!r} references unknown fact type "
                    f"{predicate.fact_type!r}"
                )
            if predicate.log_correlation and "log_event" not in known_fact_types:
                raise ValueError(f"predicate {predicate.id!r} needs a log_event source")
            for related in predicate.related:
                if related.fact_type not in known_fact_types:
                    raise ValueError(
                        f"predicate {predicate.id!r} related condition references "
                        f"unknown fact type {related.fact_type!r}"
                    )
        return self

    def absence_implied(self, predicate_id: str) -> bool:
        """True when finding nothing for the prerequisite leaves nothing for this one.

        Factless contradictions share no evidence that could be compared, so the
        relationship must be visible in the two definitions: both are ``exists``,
        this one keeps every condition of a plain prerequisite, and reads the same
        facts or facts derived from them.
        """

        rules = {rule.id: rule for rule in self.predicates}
        rule = rules[predicate_id]
        if rule.implied_by is None:
            return False
        base = rules[rule.implied_by]
        if rule.kind != "exists" or base.kind != "exists":
            return False
        if base.related or base.absent or base.require_independent_sources:
            return False
        if base.min_count != 1 or base.min_span_s is not None:
            return False
        if any(condition not in rule.where for condition in base.where):
            return False
        if rule.fact_type == base.fact_type:
            return True
        return any(
            derivation.output_fact_type == rule.fact_type
            and derivation.left_fact_type == base.fact_type
            and derivation.component_from == derivation.timestamp_from == "left"
            and all(item.field in {"component", "timestamp"} for item in base.where)
            for derivation in self.derivations
        )

    def source_rules_for_fact_type(self, fact_type: str) -> list[SourceRule]:
        return [
            rule
            for rule in self.source_rules
            if rule.enabled and fact_type in rule.produced_fact_types
        ]

    def base_source_rule_ids(self, fact_type: str) -> set[str]:
        """Return all source rules whose successful collection covers a fact type."""
        if fact_type in _BUILTIN_FACT_COVERAGE:
            return set(_BUILTIN_FACT_COVERAGE[fact_type])
        covered_by: set[str] = set()
        for rule in self.source_rules_for_fact_type(fact_type):
            covered_by.add(rule.id)
        if covered_by:
            return covered_by
        for derivation in self.derivations:
            if derivation.output_fact_type == fact_type:
                covered_by.update(
                    self.base_source_rule_ids(derivation.left_fact_type)
                )
                covered_by.update(
                    self.base_source_rule_ids(derivation.right_fact_type)
                )
        return covered_by


class HypothesisPredicateRef(StrictModel):
    predicate: str = Field(min_length=1)
    description: str | None = None

    @field_validator("predicate", "description")
    @classmethod
    def _validate_text(cls, value: str | None) -> str | None:
        return None if value is None else _non_blank(value)


class HypothesisTemplate(StrictModel):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    cause_category: str = Field(min_length=1)
    supports: list[HypothesisPredicateRef] = Field(min_length=1)
    contradicts: list[HypothesisPredicateRef] = Field(default_factory=list)

    @field_validator("id", "label", "cause_category")
    @classmethod
    def _validate_text(cls, value: str) -> str:
        return _non_blank(value)


class HypothesisTemplates(StrictModel):
    schema_version: Literal["mvp-hypothesis-templates-v1"] = (
        HYPOTHESIS_TEMPLATES_SCHEMA_VERSION
    )
    description: str | None = None
    investigation: InvestigationConfig
    hypotheses: list[HypothesisTemplate] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_hypotheses(self) -> "HypothesisTemplates":
        ids = [item.id for item in self.hypotheses]
        if len(set(ids)) != len(ids):
            raise ValueError("hypothesis template ids must be unique")
        predicate_ids = {rule.id for rule in self.investigation.predicates}
        for hypothesis in self.hypotheses:
            for ref in (*hypothesis.supports, *hypothesis.contradicts):
                if ref.predicate not in predicate_ids:
                    raise ValueError(
                        f"hypothesis {hypothesis.id!r} references undefined predicate "
                        f"{ref.predicate!r}"
                    )
            refs = [ref.predicate for ref in (*hypothesis.supports, *hypothesis.contradicts)]
            if len(set(refs)) != len(refs):
                raise ValueError(
                    f"hypothesis {hypothesis.id!r} repeats a predicate reference"
                )
        return self

    @property
    def digest(self) -> str:
        return hashlib.sha256(
            canonical_json_bytes(self.model_dump(mode="json"))
        ).hexdigest()


def parse_hypothesis_templates(payload: Any) -> HypothesisTemplates:
    if not isinstance(payload, dict):
        raise InvestigationConfigError("hypothesis templates root must be a mapping")
    try:
        return HypothesisTemplates.model_validate(payload)
    except ValidationError as exc:
        raise InvestigationConfigError(f"invalid hypothesis templates: {exc}") from exc


def load_hypothesis_templates(path: str | Path) -> HypothesisTemplates:
    templates_path = Path(path)
    try:
        raw = templates_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InvestigationConfigError(
            f"hypothesis templates could not be read: {path}"
        ) from exc
    try:
        payload = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise InvestigationConfigError(
            f"hypothesis templates YAML is invalid: {path}"
        ) from exc
    return parse_hypothesis_templates(payload)


__all__ = [
    "DerivationRule",
    "HypothesisPredicateRef",
    "HypothesisTemplate",
    "HypothesisTemplates",
    "InvestigationConfig",
    "InvestigationConfigError",
    "LogCorrelation",
    "METRIC_KINDS",
    "MetricCheck",
    "MetricSelector",
    "PredicateRule",
    "RelatedFactCondition",
    "SourceRule",
    "WhereCondition",
    "load_hypothesis_templates",
    "parse_hypothesis_templates",
]
