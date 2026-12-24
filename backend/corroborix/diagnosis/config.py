"""Configuration-driven criteria for T5 diagnosis selection and confidence."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field, ValidationError, model_validator

from corroborix.independence import IndependenceConfig
from corroborix.schemas.common import StrictModel

DIAGNOSIS_CONFIG_SCHEMA_VERSION = "mvp-diagnosis-config-v1"


class DiagnosisConfigError(ValueError):
    """Raised when diagnosis configuration is missing or invalid."""


class EligibilityConfig(StrictModel):
    min_supporting_links: int = Field(default=1, ge=1)
    min_supporting_facts: int = Field(default=1, ge=1)
    min_attributed_components: int = Field(default=1, ge=1)
    max_contradicting_links: int = Field(default=1, ge=0)
    max_missing_evidence: int = Field(default=2, ge=0)
    max_unresolved_assumptions: int = Field(default=2, ge=0)


class ConfidenceThreshold(StrictModel):
    min_supporting_links: int = Field(default=1, ge=1)
    min_supporting_facts: int = Field(default=1, ge=1)
    min_distinct_retrievals: int = Field(default=1, ge=1)
    min_distinct_lineages: int = Field(default=1, ge=1)
    min_independent_origins: int = Field(default=1, ge=1)
    max_contradicting_links: int = Field(default=0, ge=0)
    max_missing_evidence: int = Field(default=0, ge=0)
    require_complete_support_coverage: bool = False
    require_no_unresolved_assumptions: bool = False


class HighConfidenceThreshold(ConfidenceThreshold):
    """HIGH always needs two origins, even when a custom section omits the field."""

    min_independent_origins: int = Field(default=2, ge=2)


class ConfidenceConfig(StrictModel):
    high: HighConfidenceThreshold = Field(
        default_factory=lambda: HighConfidenceThreshold(
            min_supporting_links=2,
            min_supporting_facts=2,
            min_distinct_retrievals=2,
            min_distinct_lineages=2,
            min_independent_origins=2,
            max_contradicting_links=0,
            max_missing_evidence=0,
            require_complete_support_coverage=True,
            require_no_unresolved_assumptions=True,
        )
    )
    medium: ConfidenceThreshold = Field(
        default_factory=lambda: ConfidenceThreshold(
            min_supporting_links=1,
            min_supporting_facts=1,
            min_distinct_retrievals=1,
            max_contradicting_links=1,
            max_missing_evidence=1,
            require_complete_support_coverage=False,
            require_no_unresolved_assumptions=False,
        )
    )

    @model_validator(mode="after")
    def _validate_ordering(self) -> "ConfidenceConfig":
        high = self.high
        medium = self.medium
        if high.min_supporting_links < medium.min_supporting_links:
            raise ValueError("high confidence cannot require fewer supporting links")
        if high.min_supporting_facts < medium.min_supporting_facts:
            raise ValueError("high confidence cannot require fewer supporting facts")
        if high.max_contradicting_links > medium.max_contradicting_links:
            raise ValueError("high confidence cannot allow more contradictions")
        if high.max_missing_evidence > medium.max_missing_evidence:
            raise ValueError("high confidence cannot allow more missing evidence")
        if high.min_independent_origins < medium.min_independent_origins:
            raise ValueError("high confidence cannot require fewer independent origins")
        return self


class DiagnosisConfig(StrictModel):
    schema_version: Literal["mvp-diagnosis-config-v1"] = (
        DIAGNOSIS_CONFIG_SCHEMA_VERSION
    )
    eligibility: EligibilityConfig = Field(default_factory=EligibilityConfig)
    confidence: ConfidenceConfig = Field(default_factory=ConfidenceConfig)
    independence: IndependenceConfig = Field(default_factory=IndependenceConfig)


def parse_diagnosis_config(payload: Any) -> DiagnosisConfig:
    if not isinstance(payload, dict):
        raise DiagnosisConfigError("diagnosis configuration root must be a mapping")
    try:
        return DiagnosisConfig.model_validate(payload)
    except ValidationError as exc:
        raise DiagnosisConfigError(
            f"invalid diagnosis configuration: {exc}"
        ) from exc


def load_diagnosis_config(path: str | Path) -> DiagnosisConfig:
    config_path = Path(path)
    try:
        raw = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DiagnosisConfigError(
            f"diagnosis configuration could not be read: {path}"
        ) from exc
    try:
        payload = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise DiagnosisConfigError(
            f"diagnosis configuration YAML is invalid: {path}"
        ) from exc
    return parse_diagnosis_config(payload)


__all__ = [
    "ConfidenceConfig",
    "ConfidenceThreshold",
    "DIAGNOSIS_CONFIG_SCHEMA_VERSION",
    "DiagnosisConfig",
    "DiagnosisConfigError",
    "EligibilityConfig",
    "load_diagnosis_config",
    "parse_diagnosis_config",
]
