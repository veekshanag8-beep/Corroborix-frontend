"""Safe parsers that turn gateway-retrieved evidence into normalized facts."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

import yaml

from corroborix.detection.models import timestamp_sort_key

from .config import SourceRule
from .models import (
    Fact,
    InvestigationEvidenceRef,
    InvestigationIssue,
    canonical_json,
    deterministic_fact_id,
)

CHANGES_SCHEMA_VERSION = "mvp-changes-v1"
METRICS_SCHEMA_VERSION = "mvp-metrics-v1"
_LOG_LINE = re.compile(r"^(\S+)\s+(\S+)\s+(\S+)\s+(.*)$")
_LOG_FIELD = re.compile(r"([A-Za-z_][A-Za-z0-9_.-]*)=(\"[^\"]*\"|\S+)")


@dataclass
class ParseOutcome:
    facts: list[Fact] = field(default_factory=list)
    issues: list[InvestigationIssue] = field(default_factory=list)
    complete: bool = True


def _non_blank(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    parsed = float(value)
    return parsed if math.isfinite(parsed) else None


def _valid_timestamp(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    try:
        timestamp_sort_key(raw)
    except ValueError:
        return None
    return raw


def _record_issue(
    evidence: InvestigationEvidenceRef,
    source_rule: SourceRule,
    code: str,
    message: str,
    *,
    record_ref: str | None = None,
    details: dict[str, Any] | None = None,
) -> InvestigationIssue:
    return InvestigationIssue(
        code=code,
        message=message,
        source_rule_id=source_rule.id,
        retrieval_id=evidence.retrieval_id,
        source_id=evidence.source_id,
        locator=evidence.locator,
        record_ref=record_ref,
        details=details or {},
    )


def _make_fact(
    *,
    run_id: str,
    incident_id: str,
    source_rule: SourceRule,
    evidence: InvestigationEvidenceRef,
    record_ref: str,
    fact_type: str,
    classification: str,
    value: Any,
    attributes: dict[str, Any],
    component: str | None,
    timestamp: str | None,
    extraction_method: str,
    reported_by: str | None = None,
    source_record_ref: str | None = None,
) -> Fact:
    identity = canonical_json(
        {
            "retrieval_id": evidence.retrieval_id,
            "source_rule_id": source_rule.id,
            "record_ref": record_ref,
            "extraction_method": extraction_method,
        }
    )
    return Fact(
        fact_id=deterministic_fact_id(
            run_id, incident_id, fact_type, classification, identity
        ),
        fact_type=fact_type,
        classification=classification,  # type: ignore[arg-type]
        value=value,
        attributes=attributes,
        component=component,
        timestamp=timestamp,
        evidence_refs=[evidence],
        source_locators=[evidence.locator],
        extraction_method=extraction_method,
        reported_by=reported_by,
        record_ref=source_record_ref or record_ref,
    )


def _load_json(
    content: str,
    *,
    evidence: InvestigationEvidenceRef,
    source_rule: SourceRule,
) -> tuple[Any | None, ParseOutcome]:
    outcome = ParseOutcome()
    try:
        return json.loads(content), outcome
    except json.JSONDecodeError as exc:
        outcome.complete = False
        outcome.issues.append(
            _record_issue(
                evidence,
                source_rule,
                "MALFORMED_EVIDENCE",
                "Retrieved JSON evidence could not be parsed.",
                details={
                    "line": exc.lineno,
                    "column": exc.colno,
                    "error": exc.msg,
                },
            )
        )
        return None, outcome


def parse_change_records(
    content: str,
    *,
    evidence: InvestigationEvidenceRef,
    source_rule: SourceRule,
    run_id: str,
    incident_id: str,
) -> ParseOutcome:
    payload, outcome = _load_json(
        content, evidence=evidence, source_rule=source_rule
    )
    if payload is None:
        return outcome
    if not isinstance(payload, dict):
        outcome.complete = False
        outcome.issues.append(
            _record_issue(
                evidence,
                source_rule,
                "MALFORMED_EVIDENCE",
                "Change-history evidence root must be a JSON object.",
            )
        )
        return outcome
    if payload.get("schema_version") != CHANGES_SCHEMA_VERSION:
        outcome.complete = False
        outcome.issues.append(
            _record_issue(
                evidence,
                source_rule,
                "UNSUPPORTED_EVIDENCE_SCHEMA",
                "Change-history evidence has an unsupported schema version.",
                details={"expected": CHANGES_SCHEMA_VERSION},
            )
        )
        return outcome
    records = payload.get("changes")
    if not isinstance(records, list):
        outcome.complete = False
        outcome.issues.append(
            _record_issue(
                evidence,
                source_rule,
                "MALFORMED_EVIDENCE",
                "Change-history field 'changes' must be a list.",
                record_ref="changes",
            )
        )
        return outcome

    required_text_fields = (
        "change_id",
        "component",
        "change_type",
        "parameter",
        "actor",
        "summary",
    )
    for index, record in enumerate(records):
        record_ref = f"changes[{index}]"
        if not isinstance(record, dict):
            outcome.complete = False
            outcome.issues.append(
                _record_issue(
                    evidence,
                    source_rule,
                    "MALFORMED_EVIDENCE_RECORD",
                    "Change record must be a JSON object.",
                    record_ref=record_ref,
                )
            )
            continue
        timestamp = _valid_timestamp(record.get("timestamp"))
        missing = [
            name for name in required_text_fields if _non_blank(record.get(name)) is None
        ]
        if "old_value" not in record or "new_value" not in record:
            missing.append("old_value/new_value")
        if timestamp is None:
            missing.append("timestamp")
        if missing:
            outcome.complete = False
            outcome.issues.append(
                _record_issue(
                    evidence,
                    source_rule,
                    "MALFORMED_EVIDENCE_RECORD",
                    "Change record is missing required typed fields.",
                    record_ref=record_ref,
                    details={"fields": sorted(missing)},
                )
            )
            continue

        change_id = str(record["change_id"]).strip()
        component = str(record["component"]).strip()
        attributes = dict(record)
        outcome.facts.append(
            _make_fact(
                run_id=run_id,
                incident_id=incident_id,
                source_rule=source_rule,
                evidence=evidence,
                record_ref=record_ref,
                fact_type=source_rule.fact_type,
                classification="OBSERVED",
                value=dict(record),
                attributes=attributes,
                component=component,
                timestamp=timestamp,
                extraction_method="change_records:record",
            )
        )
        if source_rule.statement_fact_type is not None:
            actor = str(record["actor"]).strip()
            outcome.facts.append(
                _make_fact(
                    run_id=run_id,
                    incident_id=incident_id,
                    source_rule=source_rule,
                    evidence=evidence,
                    record_ref=f"{record_ref}:summary",
                    fact_type=source_rule.statement_fact_type,
                    classification="REPORTED",
                    value=str(record["summary"]).strip(),
                    attributes={
                        "change_id": change_id,
                        "component": component,
                        "parameter": str(record["parameter"]).strip(),
                        "actor": actor,
                    },
                    component=component,
                    timestamp=timestamp,
                    extraction_method="change_records:statement",
                    reported_by=f"{actor} via {evidence.source_id}",
                    source_record_ref=record_ref,
                )
            )
    return outcome


def parse_log_lines(
    content: str,
    *,
    evidence: InvestigationEvidenceRef,
    source_rule: SourceRule,
    run_id: str,
    incident_id: str,
) -> ParseOutcome:
    outcome = ParseOutcome()
    for line_number, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        record_ref = f"line[{line_number}]"
        match = _LOG_LINE.match(line)
        if match is None:
            outcome.complete = False
            outcome.issues.append(
                _record_issue(
                    evidence,
                    source_rule,
                    "MALFORMED_EVIDENCE_RECORD",
                    "Log line does not have timestamp, level, component and message.",
                    record_ref=record_ref,
                )
            )
            continue
        raw_timestamp, level, component, message = match.groups()
        timestamp = _valid_timestamp(raw_timestamp)
        if timestamp is None:
            outcome.complete = False
            outcome.issues.append(
                _record_issue(
                    evidence,
                    source_rule,
                    "MALFORMED_EVIDENCE_RECORD",
                    "Log line timestamp is not a valid ISO-8601 value.",
                    record_ref=record_ref,
                )
            )
            continue
        fields = {
            key: value[1:-1] if value.startswith('"') and value.endswith('"') else value
            for key, value in _LOG_FIELD.findall(message)
        }
        attributes: dict[str, Any] = {
            "line_number": line_number,
            "timestamp": timestamp,
            "level": level,
            "component": component,
            "message": message,
            "fields": fields,
        }
        attributes.update({f"field_{key}": value for key, value in fields.items()})
        outcome.facts.append(
            _make_fact(
                run_id=run_id,
                incident_id=incident_id,
                source_rule=source_rule,
                evidence=evidence,
                record_ref=record_ref,
                fact_type=source_rule.fact_type,
                classification="OBSERVED",
                value=line,
                attributes=attributes,
                component=component,
                timestamp=timestamp,
                extraction_method="log_lines:line",
            )
        )
    return outcome


def _flatten_config(value: Any, prefix: str = "") -> list[tuple[str, Any]]:
    if isinstance(value, dict):
        flattened: list[tuple[str, Any]] = []
        for key in sorted(value, key=str):
            child_path = f"{prefix}.{key}" if prefix else str(key)
            flattened.extend(_flatten_config(value[key], child_path))
        return flattened
    return [(prefix, value)]


def parse_yaml_config(
    content: str,
    *,
    evidence: InvestigationEvidenceRef,
    source_rule: SourceRule,
    run_id: str,
    incident_id: str,
) -> ParseOutcome:
    outcome = ParseOutcome()
    try:
        payload = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        outcome.complete = False
        outcome.issues.append(
            _record_issue(
                evidence,
                source_rule,
                "MALFORMED_EVIDENCE",
                "Retrieved YAML configuration evidence could not be parsed.",
                details={"error": str(exc).splitlines()[0]},
            )
        )
        return outcome
    if not isinstance(payload, dict):
        outcome.complete = False
        outcome.issues.append(
            _record_issue(
                evidence,
                source_rule,
                "MALFORMED_EVIDENCE",
                "Configuration evidence root must be a mapping.",
            )
        )
        return outcome

    service = payload.get("service")
    component = None
    if isinstance(service, dict):
        component = _non_blank(service.get("name"))
    for path, value in _flatten_config(payload):
        if not path:
            continue
        outcome.facts.append(
            _make_fact(
                run_id=run_id,
                incident_id=incident_id,
                source_rule=source_rule,
                evidence=evidence,
                record_ref=f"config:{path}",
                fact_type=source_rule.fact_type,
                classification="OBSERVED",
                value=value,
                attributes={"path": path, "value": value},
                component=component,
                timestamp=None,
                extraction_method="yaml_config:flatten",
            )
        )
    return outcome


def parse_metric_samples(
    content: str,
    *,
    evidence: InvestigationEvidenceRef,
    source_rule: SourceRule,
    run_id: str,
    incident_id: str,
) -> ParseOutcome:
    payload, outcome = _load_json(
        content, evidence=evidence, source_rule=source_rule
    )
    if payload is None:
        return outcome
    if not isinstance(payload, dict):
        outcome.complete = False
        outcome.issues.append(
            _record_issue(
                evidence,
                source_rule,
                "MALFORMED_EVIDENCE",
                "Metric evidence root must be a JSON object.",
            )
        )
        return outcome
    if payload.get("schema_version") != METRICS_SCHEMA_VERSION:
        outcome.complete = False
        outcome.issues.append(
            _record_issue(
                evidence,
                source_rule,
                "UNSUPPORTED_EVIDENCE_SCHEMA",
                "Metric evidence has an unsupported schema version.",
                details={"expected": METRICS_SCHEMA_VERSION},
            )
        )
        return outcome
    series_list = payload.get("series")
    if not isinstance(series_list, list):
        outcome.complete = False
        outcome.issues.append(
            _record_issue(
                evidence,
                source_rule,
                "MALFORMED_EVIDENCE",
                "Metric evidence field 'series' must be a list.",
                record_ref="series",
            )
        )
        return outcome

    for series_index, series in enumerate(series_list):
        series_ref = f"series[{series_index}]"
        if not isinstance(series, dict):
            outcome.complete = False
            outcome.issues.append(
                _record_issue(
                    evidence,
                    source_rule,
                    "MALFORMED_EVIDENCE_RECORD",
                    "Metric series must be a JSON object.",
                    record_ref=series_ref,
                )
            )
            continue
        metric = _non_blank(series.get("name"))
        component = _non_blank(series.get("component"))
        samples = series.get("samples")
        if metric is None or component is None or not isinstance(samples, list):
            outcome.complete = False
            outcome.issues.append(
                _record_issue(
                    evidence,
                    source_rule,
                    "MALFORMED_EVIDENCE_RECORD",
                    "Metric series requires name, component and samples list.",
                    record_ref=series_ref,
                )
            )
            continue
        unit = _non_blank(series.get("unit"))
        for sample_index, sample in enumerate(samples):
            record_ref = f"{series_ref}.samples[{sample_index}]"
            if not isinstance(sample, dict):
                outcome.complete = False
                outcome.issues.append(
                    _record_issue(
                        evidence,
                        source_rule,
                        "MALFORMED_EVIDENCE_RECORD",
                        "Metric sample must be a JSON object.",
                        record_ref=record_ref,
                    )
                )
                continue
            timestamp = _valid_timestamp(sample.get("timestamp"))
            numeric_value = _finite_number(sample.get("value"))
            if timestamp is None or numeric_value is None:
                outcome.complete = False
                outcome.issues.append(
                    _record_issue(
                        evidence,
                        source_rule,
                        "MALFORMED_EVIDENCE_RECORD",
                        "Metric sample requires a valid timestamp and finite numeric value.",
                        record_ref=record_ref,
                    )
                )
                continue
            outcome.facts.append(
                _make_fact(
                    run_id=run_id,
                    incident_id=incident_id,
                    source_rule=source_rule,
                    evidence=evidence,
                    record_ref=record_ref,
                    fact_type=source_rule.fact_type,
                    classification="OBSERVED",
                    value=sample["value"],
                    attributes={
                        "metric": metric,
                        "component": component,
                        "unit": unit,
                        "value": sample["value"],
                        "series_index": series_index,
                        "sample_index": sample_index,
                    },
                    component=component,
                    timestamp=timestamp,
                    extraction_method="metric_samples:sample",
                )
            )
    return outcome


PARSERS = {
    "change_records": parse_change_records,
    "log_lines": parse_log_lines,
    "yaml_config": parse_yaml_config,
    "metric_samples": parse_metric_samples,
}


__all__ = ["PARSERS", "ParseOutcome", "parse_change_records", "parse_log_lines", "parse_metric_samples", "parse_yaml_config"]
