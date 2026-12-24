"""Read-only dashboard adapter.

It reads persisted live-run artifacts and queries telemetry through the existing
read-only gateway. It never runs an investigation, writes a file, changes the live
condition state or controls the demo service.
"""

from .router import build_router
from .service import DashboardService
from .settings import DashboardSettings

__all__ = ["DashboardService", "DashboardSettings", "build_router"]
