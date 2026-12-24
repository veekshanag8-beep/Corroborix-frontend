"""Configuration-driven detection and incident creation (T3)."""

from .engine import DetectionEngine, DetectionConfigError, run_detection
from .models import (
    DETECTION_RULES_SCHEMA_VERSION,
    DETECTION_RUN_SCHEMA_VERSION,
    DetectedSignal,
    DetectionIssue,
    DetectionRule,
    DetectionRuleset,
    DetectionRunResult,
    EvidenceRef,
    Incident,
    Observation,
    ReadOnlyAuditSummary,
)
from .rules import evaluate_ruleset, load_detection_rules, parse_detection_rules

__all__ = [
    "DETECTION_RULES_SCHEMA_VERSION",
    "DETECTION_RUN_SCHEMA_VERSION",
    "DetectedSignal",
    "DetectionConfigError",
    "DetectionEngine",
    "DetectionIssue",
    "DetectionRule",
    "DetectionRuleset",
    "DetectionRunResult",
    "EvidenceRef",
    "Incident",
    "Observation",
    "ReadOnlyAuditSummary",
    "evaluate_ruleset",
    "load_detection_rules",
    "parse_detection_rules",
    "run_detection",
]
