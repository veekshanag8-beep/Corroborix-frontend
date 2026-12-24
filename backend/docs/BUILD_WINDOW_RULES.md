# Build Window and Licence Rules (M0 Record)

**Status:** PENDING CONFIRMATION

This file records the M0 build-window/licence confirmation required by `docs/IMPLEMENTATION_PLAN.md` (M0 acceptance: "Rules answer recorded"). No official competition rules are invented or assumed here.

## Record

| Item | Status | Value | Source / confirmation |
|---|---|---|---|
| Official build window (start/end) | PENDING CONFIRMATION | Not confirmed | No authoritative answer supplied yet |
| Submission deadline/timezone | PENDING CONFIRMATION | Not confirmed | No authoritative answer supplied yet |
| Whether coding is allowed now (2026-12-22 local workspace date) | PENDING CONFIRMATION | Not confirmed | No authoritative answer supplied yet |
| Required licence / licence constraints | PENDING CONFIRMATION | Not confirmed | No authoritative answer supplied yet |
| Team-size / collaboration constraints | PENDING CONFIRMATION | Not confirmed | No authoritative answer supplied yet |
| Restrictions on external code/templates/AI assistance | PENDING CONFIRMATION | Not confirmed | No authoritative answer supplied yet |
| Required submission packaging/layout/demo format | PENDING CONFIRMATION | Not confirmed | No authoritative answer supplied yet |
| "Must run in Docker" or equivalent rule | PENDING CONFIRMATION | Not confirmed | No authoritative answer supplied yet |

## M0 decision

- M0 skeleton work that does not conflict with unknown rules may proceed (repository/health-check skeleton only).
- The M0 acceptance criterion **"Rules answer recorded"** is considered **recorded as pending**, not verified as an authoritative confirmation.
- This item must be updated when the user provides an authoritative answer.

## Update log

- 2026-12-22: Created record. All rule fields set to PENDING CONFIRMATION because no authoritative confirmation was supplied.
- 2026-12-22: M0 Docker health-check verification reported by user as successful (`docker info` engine running; `docker compose up --build -d` built/started; `docker compose ps` showed `Up (healthy)`; `Invoke-RestMethod http://localhost:8000/health` returned status ok/service corroborix/level 1/version 0.0.1; `docker compose down` cleaned up). This does **not** verify build-window/licence rules.
