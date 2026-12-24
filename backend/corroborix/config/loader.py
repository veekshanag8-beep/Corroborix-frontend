"""Config loader."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from .schema import AppConfig


def load_config(path: str | Path) -> AppConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("config root must be a mapping")
    return AppConfig.model_validate(data)


def config_hash(config: AppConfig) -> str:
    """Deterministic hash of validated config."""
    payload = config.model_dump(mode="json", exclude_none=False)
    # Run, incident and fact ids derive from this hash. The report-only fragility
    # analysis must not change them, and the live artifact records its settings.
    if payload.get("live"):
        payload["live"].pop("fragility", None)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
