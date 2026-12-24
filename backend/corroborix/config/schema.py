"""Strict configuration schema for Corroborix.

M1 implements loading/validation and M1-used sections (masking, keystore, output).
The schema is full-compatible at top-level and rejects unknown fields.
Future sections are explicitly optional where semantics are not implemented in M1.
""" 

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .live_schema import LiveIntegrationConfig


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunConfig(StrictModel):
    mode: Literal["LIVE", "REPLAY"] = "LIVE"
    wall_clock_s: int = Field(default=900, ge=1)
    max_tokens: int | None = Field(default=None, ge=1)
    max_tool_calls: int | None = Field(default=None, ge=1)
    seed: int | None = None


class ModelConfig(StrictModel):
    provider: str | None = None
    model_id: str | None = None
    version: str | None = None
    temperature: float = 0
    prompt_dir: str | None = None
    prompt_hashes: dict[str, str] | None = None


class GradingProfile(StrictModel):
    c_low: int = 1
    c_medium: int = 2
    c_high: int = 3


class ScenariosConfig(StrictModel):
    max_evaluated: int | None = Field(default=None, ge=0)


class GradingConfig(StrictModel):
    profile: GradingProfile = Field(default_factory=GradingProfile)
    max_hypotheses: int | None = Field(default=None, ge=1)
    scenarios: ScenariosConfig = Field(default_factory=ScenariosConfig)


class BoundsConfig(StrictModel):
    node_budget: int | None = Field(default=None, ge=0)


class KindConfig(StrictModel):
    removal_eligible: bool


class PredicatesConfig(StrictModel):
    registry_file: str | None = None
    polarity_bearing: list[str] = Field(default_factory=list)
    symptom_predicates: list[str] = Field(default_factory=list)


class ObligationsConfig(StrictModel):
    template_dir: str | None = None
    generic_fallback: str = "generic.yaml"
    domains: list[str] = Field(default_factory=list)


class TriageConfig(StrictModel):
    severity_rubric: dict[str, object] | None = None
    false_alarm_thresholds: dict[str, object] | None = None
    grouping_window_s: int | None = Field(default=None, ge=0)


class MaskingConfig(StrictModel):
    patterns_file: str | None = None
    entropy_threshold: float = Field(default=4.5, gt=0)


class GatewayConfig(StrictModel):
    allowlist_verbs: list[str] = Field(default_factory=list)
    sources: dict[str, object] = Field(default_factory=dict)
    credentials_ref: str | None = None


class KeystoreConfig(StrictModel):
    mode: Literal["MEMORY", "FILE"] = "MEMORY"
    path: str | None = None


class GateMinima(StrictModel):
    bundles: int = 20
    facts: int = 100
    items: int = 30
    max_share: float = 0.20


class GateConfig(StrictModel):
    z: float = 1.645
    rho_floor: float = 0.05
    bootstrap_B: int = 10000
    seed: int | None = None
    minima: GateMinima = Field(default_factory=GateMinima)


class OutputConfig(StrictModel):
    dir: str = "output"
    export_allowlist: list[str] = Field(default_factory=list)


class AppConfig(StrictModel):
    run: RunConfig = Field(default_factory=RunConfig)
    model: ModelConfig | None = None
    grading: GradingConfig | None = None
    bounds: BoundsConfig | None = None
    kinds: dict[str, KindConfig] = Field(default_factory=dict)
    predicates: PredicatesConfig | None = None
    obligations: ObligationsConfig | None = None
    triage: TriageConfig | None = None
    masking: MaskingConfig = Field(default_factory=MaskingConfig)
    gateway: GatewayConfig | None = None
    keystore: KeystoreConfig = Field(default_factory=KeystoreConfig)
    gate: GateConfig | None = None
    output: OutputConfig = Field(default_factory=OutputConfig)
    live: LiveIntegrationConfig | None = None
