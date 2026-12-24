"""Deterministic evidence-based diagnosis for T5."""

from .config import (
    ConfidenceConfig,
    ConfidenceThreshold,
    DIAGNOSIS_CONFIG_SCHEMA_VERSION,
    DiagnosisConfig,
    DiagnosisConfigError,
    EligibilityConfig,
    load_diagnosis_config,
    parse_diagnosis_config,
)
from .engine import DEFAULT_DIAGNOSIS_CONFIG_PATH, DiagnosisEngine, run_diagnosis
from .models import (
    ComponentAttribution,
    ConfidenceGrade,
    DIAGNOSIS_SCHEMA_VERSION,
    DiagnosisClaim,
    DiagnosisEvidenceReference,
    DiagnosisResult,
    DiagnosisStatus,
    HypothesisAssessment,
    InvestigationReference,
    canonical_json_bytes,
    deterministic_claim_id,
)

__all__ = [
    "ComponentAttribution",
    "ConfidenceConfig",
    "ConfidenceGrade",
    "ConfidenceThreshold",
    "DEFAULT_DIAGNOSIS_CONFIG_PATH",
    "DIAGNOSIS_CONFIG_SCHEMA_VERSION",
    "DIAGNOSIS_SCHEMA_VERSION",
    "DiagnosisClaim",
    "DiagnosisConfig",
    "DiagnosisConfigError",
    "DiagnosisEngine",
    "DiagnosisEvidenceReference",
    "DiagnosisResult",
    "DiagnosisStatus",
    "EligibilityConfig",
    "HypothesisAssessment",
    "InvestigationReference",
    "canonical_json_bytes",
    "deterministic_claim_id",
    "load_diagnosis_config",
    "parse_diagnosis_config",
    "run_diagnosis",
]
