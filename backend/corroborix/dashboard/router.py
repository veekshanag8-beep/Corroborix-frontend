"""GET-only routes of the dashboard API."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query

from .models import (
    ActivityPayload,
    AuditPayload,
    DiagnosisPayload,
    Envelope,
    FragilityPayload,
    IncidentsPayload,
    InvestigationPayload,
    SystemPayload,
    TelemetryPayload,
)
from .service import DashboardService, UnknownIncidentError
from .telemetry import WindowError

# An identifier is only compared with recorded ids; it is never used as a path.
IncidentId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,80}$")]


def _unknown() -> HTTPException:
    return HTTPException(status_code=404, detail="No recorded run contains this incident.")


def build_router(service: DashboardService) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["dashboard (read-only)"])

    @router.get("/telemetry")
    def telemetry(window: str = Query(default="60m", max_length=8)) -> Envelope[TelemetryPayload]:
        try:
            return service.telemetry(window)
        except WindowError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None

    @router.get("/incidents")
    def incidents() -> Envelope[IncidentsPayload]:
        return service.incidents()

    @router.get("/activity")
    def activity() -> Envelope[ActivityPayload]:
        return service.activity()

    @router.get("/incidents/{incident_id}/investigation")
    def investigation(incident_id: IncidentId) -> Envelope[InvestigationPayload]:
        try:
            return service.investigation(incident_id)
        except UnknownIncidentError:
            raise _unknown() from None

    @router.get("/incidents/{incident_id}/diagnosis")
    def diagnosis(incident_id: IncidentId) -> Envelope[DiagnosisPayload]:
        try:
            return service.diagnosis(incident_id)
        except UnknownIncidentError:
            raise _unknown() from None

    @router.get("/incidents/{incident_id}/fragility")
    def fragility(incident_id: IncidentId) -> Envelope[FragilityPayload]:
        try:
            return service.fragility(incident_id)
        except UnknownIncidentError:
            raise _unknown() from None

    @router.get("/audit")
    def audit(
        incident_id: str | None = Query(default=None, pattern=r"^[A-Za-z0-9_-]{1,80}$"),
    ) -> Envelope[AuditPayload]:
        try:
            return service.audit(incident_id)
        except UnknownIncidentError:
            raise _unknown() from None

    @router.get("/system")
    def system() -> Envelope[SystemPayload]:
        return service.system()

    return router


__all__ = ["build_router"]
