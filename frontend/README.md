# Corroborix frontend

Incident investigation dashboard for **Corroborix: Independence-Aware Root Cause Analysis** (SHAASTRA 2027).

React + TypeScript + Vite + Tailwind CSS v4 + Recharts + React Flow + Lucide.

> **Status: built against MOCK data.** The backend repository was not available while this was written, so every
> type in `src/types/corroborix.ts` and every endpoint in `src/services/api/index.ts` is a *proposal*. In mock mode
> the UI labels all data as mock (banner, header badge, per-card tags) and never presents it as live.

## Run it (Windows, PowerShell)

Requires Node.js 20+ (`winget install OpenJS.NodeJS.LTS`).

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

Other commands:

```powershell
npm run build      # type-check + production build into dist/
npm run typecheck  # TypeScript only
npm test           # vitest unit tests
npm run preview    # serve the production build
```

## Configuration

Copy `.env.example` to `.env`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `VITE_DATA_MODE` | `mock` | `mock` uses the bundled demo scenario. `api` calls the backend. Failures are shown as errors and are **never** replaced by mock data. |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | FastAPI base URL. Check it against the backend's uvicorn config. |

### Running with the backend

```powershell
# terminal 1: backend (adjust to the real entry point)
uvicorn corroborix.api:app --port 8000

# terminal 2: frontend
cd frontend
$env:VITE_DATA_MODE = "api"; $env:VITE_API_BASE_URL = "http://127.0.0.1:8000"; npm run dev
```

The backend must allow CORS from `http://localhost:5173`.

## Pages

| Route | Page | Answers |
| --- | --- | --- |
| `/` | Overview | What is failing, where, current grade, independent origins, stability |
| `/monitoring` | Live Monitoring | Pool utilisation, p95 latency, 5xx rate vs thresholds; triggered rules; data state (live / last known / unavailable / mock) |
| `/incidents` | Incidents | Search and filter; open investigation, diagnosis, integrity; export JSON report |
| `/investigation/:id` | Investigation | Timeline of stages actually reported, evidence explorer with lineage, extracted facts |
| `/diagnosis/:id` | Root Cause Diagnosis | Root cause, ordinal grade with policy rationale, supporting / contradicting / missing evidence, assumptions, coverage, competing hypotheses, **abstention** |
| `/integrity/:id` | Evidence Integrity | Provenance graph (origin → source → evidence → hypothesis), shared-origin collapse, independence classes, fragility / removal tests |
| `/audit` | Audit Trail | Gateway reads, blocked and rejected operations, read-only verification (shown only if every read reports it) |
| `/settings` | Settings | Read-only configuration and connectivity |

There are no remediation, restart, rollback or config-changing controls anywhere.

## Honesty rules the UI enforces

- Confidence is shown as an ordinal grade (HIGH / MEDIUM / LOW / NONE). It is never a percentage.
- Independence comes from each evidence record's `independence` field. It is never inferred from source names.
  `UNKNOWN` is drawn dashed and grey, and never as independent.
- Effective-origin counts and fragility come only from the backend's fragility result. If it is missing, the page says
  so and shows no score.
- Abstentions are shown prominently with reason, missing evidence, uncertainty and next steps. No root cause is substituted.
- A failed request clears the data and shows an error. Mock data is never used as a fallback in `api` mode.

## Architecture

```
src/
  types/corroborix.ts        UI models (map backend schemas onto these)
  services/api/
    index.ts                 the only place that calls the backend; also builds the export report
    client.ts                fetch wrapper, DATA_MODE, ApiError
    mock/                    demonstration scenario (telemetry, incidents, audit, system)
  hooks/                     useApi, refresh context, incident selection
  utils/                     formatting, provenance graph builder (+ tests)
  components/
    layout/ common/ charts/ dashboard/ incidents/ investigation/ diagnosis/ evidence/
  pages/                     one file per route
```

## Backend endpoints needed

None of these were confirmed against the real FastAPI app. They are the smallest set the UI needs. Paths and shapes
can change: adjust `src/services/api/index.ts` only.

| Method & path | Used by | Returns (type in `src/types/corroborix.ts`) |
| --- | --- | --- |
| `GET /api/incidents` | Overview, Incidents, all pickers | `IncidentSummary[]` |
| `GET /api/incidents/{id}/investigation` | Investigation, Diagnosis, Integrity | `Investigation` (timeline, evidence with lineage + independence, facts, sources, origins) |
| `GET /api/incidents/{id}/diagnosis` | Diagnosis, Overview spotlight | `Diagnosis` (incl. `abstention`, `gradeRationale`, `hypotheses`) |
| `GET /api/incidents/{id}/fragility` | Integrity, Overview spotlight | `FragilityResult` (`available: false` + reason when not computed) |
| `GET /api/telemetry?window=60m` | Overview, Monitoring, sidebar | `TelemetrySnapshot` (series with thresholds, observations, triggered rules, component health, Prometheus status) |
| `GET /api/audit[?incident_id=]` | Audit | `AuditEvent[]` with `readOnlyVerified` |
| `GET /api/activity` | Overview | `ActivityEvent[]` |
| `GET /api/system` | Settings | `SystemInfo` |

Smallest FastAPI addition, if the backend already writes a live report JSON: serve that file's sections through these
read-only `GET` routes and enable `CORSMiddleware` for `http://localhost:5173`. No write endpoints are needed.

## Mock scenario

- **INC-2041** (SEV-1, diagnosed **MEDIUM**): connection leak in checkout-service v2.14.0. 6 supporting records, but
  3 come from one origin (pgbouncer stats), so 3 effective origins, 1 verified. The grade is capped at MEDIUM. Fragile:
  2 load-bearing items.
- **INC-2039** (SEV-2, **abstained**): 3 records, all from search-api's own histogram, so 1 origin. No root cause.
  Fragility is not computed.
- **INC-2033** (SEV-3, **investigation running**): partial evidence, no diagnosis yet.
- **INC-2036 / INC-2030**: resolved. They have no detailed report in the mock set, which exercises the empty states.

## Design system

Near-black and gold enterprise theme. All colours live in one place:

- `src/index.css` `@theme`: Tailwind tokens (`bg-canvas`, `bg-sidebar`, `bg-surface`, `bg-raised`, `border-line`, `text-fg/muted/faint`, `accent`, `series2`, `danger`, `warn`, `ok`, `mock`) and type utilities (`ui-label`, `ui-page-title`, `ui-section-title`, `ui-card-title`, `ui-metric`, `ui-ts`).
- `src/theme/tokens.ts`: the same values for SVG / Recharts / React Flow (`COLOR`, `CHART`).
- `src/components/charts/chartKit.tsx`: shared axis ticks, series colours and tooltip.

| Role | Value |
|---|---|
| Canvas / sidebar / card / elevated / border | `#0B0B0C` / `#101012` / `#151517` / `#1F1F22` / `#2A2A2E` |
| Accent (actions, active state, primary series) | `#D9A75B` |
| Secondary series | `#8FA3B8` |
| Critical / warning / success | `#EF5350` / `#F59E42` / `#5CC98B` |
| Text primary / secondary / muted | `#F2F2F2` / `#A1A1AA` / `#808089` |

Gold is never used for severity. Severity, status and health always pair colour with text or shape.
Fonts: Geist and Geist Mono from Google Fonts, with system fallbacks when offline.
