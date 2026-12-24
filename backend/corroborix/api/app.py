"""FastAPI application: the health check and the read-only dashboard API.

This module contains no RCA logic. The dashboard routes only read what the CLI
recorded and query telemetry through the read-only gateway.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from corroborix import __version__
from corroborix.dashboard import DashboardService, DashboardSettings, build_router


def health() -> dict[str, str | int]:
    """Return a deterministic health response for M0 smoke checks."""
    return {
        "status": "ok",
        "service": "corroborix",
        "level": 1,
        "version": __version__,
    }


def create_app(settings: DashboardSettings | None = None) -> FastAPI:
    resolved = settings if settings is not None else DashboardSettings.from_env()
    application = FastAPI(title="Corroborix", version=__version__)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved.cors_origins),
        allow_methods=["GET"],
        allow_headers=["Accept"],
    )
    application.get("/health")(health)
    application.include_router(build_router(DashboardService(resolved)))
    return application


app = create_app()
