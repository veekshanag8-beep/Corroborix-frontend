"""Server-side settings. Nothing here can be changed by an API request."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

CONFIG_ENV = "CORROBORIX_CONFIG"
ARTIFACT_DIR_ENV = "CORROBORIX_ARTIFACT_DIR"
CORS_ENV = "CORROBORIX_CORS_ORIGINS"

DEFAULT_CONFIG = "examples/live.yaml"
DEFAULT_CORS_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")


@dataclass(frozen=True)
class DashboardSettings:
    config_path: str = DEFAULT_CONFIG
    # None: use live.output_dir from the configuration, as the CLI does.
    artifact_dir: str | None = None
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "DashboardSettings":
        values = os.environ if env is None else env
        origins = tuple(
            item.strip().rstrip("/")
            for item in values.get(CORS_ENV, "").split(",")
            if item.strip()
        )
        if "*" in origins:
            raise ValueError(f"{CORS_ENV} must list explicit origins, not '*'")
        return cls(
            config_path=values.get(CONFIG_ENV, "").strip() or DEFAULT_CONFIG,
            artifact_dir=values.get(ARTIFACT_DIR_ENV, "").strip() or None,
            cors_origins=origins or DEFAULT_CORS_ORIGINS,
        )
