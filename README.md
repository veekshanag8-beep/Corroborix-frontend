# Corroborix: independence-aware root cause analysis

Corroborix is a read-only root cause analysis (RCA) prototype for SHAASTRA 2027, IIT Madras,
Self-Healing Platform (FedEx SMART Center), Level 1. It observes telemetry, detects anomalies,
gathers evidence, tests competing hypotheses, and reports a likely cause with an ordinal
confidence grade, or abstains.

**This is a local, live telemetry prototype. It is not a production monitoring platform.**

- [Quick start](#quick-start-windows-powershell)
- [How it works](#how-it-works)
- [API](#dashboard-api)
- [Tests](#tests)
- [Known limitations](#known-limitations)

**Submission documents**

- [Design document](submission/DESIGN_DOCUMENT.md)
- [Approval packages](submission/approval_packages): one for each recorded run, waiting for a human decision
- [Reasoning traces](submission/reasoning_traces): how each recorded run reached its result
- [Usage declaration](submission/USAGE_DECLARATION.md): AI tools and third-party software

## Problem

During an incident, many alerts, metrics and log lines often repeat one underlying observation.
Counting them as separate confirmations makes a diagnosis look stronger than it is. Tools that
always name a cause also hide the cases where the evidence does not support one.

## Solution

Corroborix records where every piece of evidence came from, groups evidence that shares an
origin, and lets that limit the confidence grade. It keeps contradicting and missing evidence
next to supporting evidence, and it abstains when no hypothesis is supported well enough.

**What is different:** three observations from one origin count as one confirmation, not three.
Afterwards, Corroborix removes evidence piece by piece and reports whether the diagnosis would
have survived.

## Quick start (Windows PowerShell)

You need:

| Tool | Version | Get it |
| --- | --- | --- |
| uv | current | https://docs.astral.sh/uv/ (it can also install Python 3.11) |
| Node.js | 20 or newer | https://nodejs.org |
| Prometheus | Windows build (tested: 3.17.0) | https://prometheus.io/download/ (extract the ZIP) |

Without uv, `setup.ps1` uses Python 3.11 or newer with pip.

Run everything from the `Corroborix_Final` folder. If Windows blocks the scripts, allow them for
the current window only:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
```

**1. Install** (once):

```powershell
.\scripts\setup.ps1
```

**2. Start** the demo telemetry service, Prometheus, the dashboard API and the dashboard:

```powershell
.\scripts\start.ps1 -PrometheusPath "C:\path\to\prometheus.exe"
```

**3. Open** http://127.0.0.1:5173. With no recorded run, the dashboard shows live telemetry and
an empty incident list. Starting the services never triggers a fault.

**4. Run the demonstration** in the same or another window:

```powershell
.\scripts\demo.ps1
```

This waits until no detection rule is firing, triggers `pool_exhaustion`, waits 25 seconds, runs
detection, investigation and diagnosis, writes the artifact and a report, and clears the fault. The dashboard refreshes every 15 seconds.

**5. See an abstention.** The script first waits for the metrics to recover:

```powershell
.\scripts\demo.ps1 -Scenario error_burst
```

**6. Stop** what `start.ps1` started:

```powershell
.\scripts\stop.ps1
```

| Scenario | Expected result |
| --- | --- |
| `pool_exhaustion` | `DIAGNOSED`, confidence `LOW`, `resource_saturation`, stability `UNSTABLE` |
| `error_burst` | `INSUFFICIENT_EVIDENCE` (abstained), stability `UNTESTED` |

`LOW` is the correct grade here, not a defect: every demo stream comes from one process, and two
alternatives cannot be examined.

### Look at the dashboard without a live run

A recorded sample of both scenarios is included. It is labelled as recorded data, never as live:

```powershell
.\scripts\start.ps1 -PrometheusPath "C:\path\to\prometheus.exe" -ArtifactDir backend\examples\sample_run
```

If the services already run, stop them first, because the API reads this setting when it starts.

### Start each part by hand

Use one terminal per service. All backend commands run from `backend`, because paths in the
configuration are relative to it.

```powershell
# Install
cd backend
uv sync --locked --extra dev
cd ..\frontend
npm ci
Copy-Item .env.example .env

# Terminal 1 (backend): demo telemetry on port 8100
uv run python -m corroborix.cli start-demo --config examples/live.yaml

# Terminal 2 (backend): Prometheus on port 9090
& "C:\path\to\prometheus.exe" --config.file=examples/prometheus.yml --web.listen-address=127.0.0.1:9090 --storage.tsdb.path="$env:TEMP\corroborix-prometheus"

# Terminal 3 (backend): dashboard API on port 8000
uv run python -m uvicorn corroborix.api.app:app --host 127.0.0.1 --port 8000

# Terminal 4 (frontend): dashboard on port 5173
npm run dev

# Terminal 5 (backend): trigger, wait, diagnose, report, clear
uv run python -m corroborix.cli fault-trigger --config examples/live.yaml --scenario pool_exhaustion
Start-Sleep -Seconds 25
uv run python -m corroborix.cli run --config examples/live.yaml --polls 8 --interval 1
uv run python -m corroborix.cli report-export --config examples/live.yaml --output-dir runs/live/reports
uv run python -m corroborix.cli fault-trigger --config examples/live.yaml --scenario pool_exhaustion --disable
```

`run` keeps its state in `backend\runs\live\state.json`. While a condition stays active, later
runs report `NO_NEW_INCIDENT` instead of opening it again. One run investigates only the first
new incident it finds.

## How it works

```mermaid
flowchart LR
  subgraph Demo["Local demo"]
    D["Demo service :8100"] --> P["Prometheus :9090"]
  end
  subgraph CLI["RCA engine (CLI run)"]
    T["Detect"] --> I["Investigate"] --> H["Diagnose"] --> F["Stability analysis"]
  end
  P -- "GET metrics" --> T
  D -- "GET logs, config, changes" --> I
  F --> A[("Run artifacts<br/>runs/live/*.json")]
  A --> API["Dashboard API :8000"]
  P -- "GET metrics" --> API
  API -- "GET only" --> UI["Dashboard :5173"]
```

The engine runs only when you call the CLI. The API and the dashboard read its artifacts and
Prometheus. They never run a diagnosis and never write anything.

### Evidence and provenance

1. **Detection** evaluates the configured rules on Prometheus samples and opens an incident.
2. **Retrieval** reads logs, configuration, changes and metrics through a gateway that allows
   HTTP GET on listed paths only. Each retrieval records its source, emitter, lineage, time and
   SHA-256 hash.
3. **Facts** are extracted from each retrieval and keep a link to it.
4. **Hypotheses** are tested against the facts. Each one collects supporting, contradicting and
   missing evidence. Evidence that could not be read is unavailable, never "absent".
5. **Diagnosis** applies the grading policy, or abstains with reasons.

### Independence

Evidence with the same source, emitter or lineage is `DEPENDENT` and counts as one origin.
Different names prove nothing, so the default is `UNKNOWN`. An operator can declare independence,
but only `VERIFIED_INDEPENDENT` evidence can support `HIGH`, and no verifier exists in this
version. `HIGH` is therefore unreachable by design.

### Fragility (stability)

After a diagnosis, Corroborix removes each fact, retrieval, source, lineage, emitter and origin in
turn and diagnoses again offline. `UNSTABLE` means at least one removal changed the leading
hypothesis or its grade; "load-bearing" evidence is what caused it.

The analysis is **report-only**: it never changes the diagnosis or grade. "74 of 76 removals
changed nothing" is an observed count, **not a probability** that the diagnosis is right.

## Project structure

```
Corroborix_Final/
  backend/                 Python: RCA engine, CLI and dashboard API
    corroborix/            engine packages; dashboard/ is the read-only API adapter
    examples/              live and rule configuration, prometheus.yml, sample_run/
    tests/                 unit, specification and integration tests
    docs/                  design documents (they also describe parts that are not built)
  frontend/                React dashboard
    src/services/api/      the only code that calls the API; mappers.ts maps its schemas
  scripts/                 setup, start, demo, stop (PowerShell)
  submission/              design document, approval packages, reasoning traces, usage declaration
  .github/workflows/ci.yml
```

**Backend:** Python 3.11+, FastAPI, Uvicorn, PyYAML, Pydantic; pytest and Ruff.
**Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Recharts, React Flow; Vitest.
**Telemetry:** Prometheus.

The dashboard was added to the existing engine as a separate package,
`backend/corroborix/dashboard`. The only existing backend source file that changed is
`corroborix/api/app.py`, which now also serves these routes. Detection, diagnosis, grading,
provenance and fragility code is unchanged. See [backend/README.md](backend/README.md) for the
engine's policies and [frontend/README.md](frontend/README.md) for the dashboard.

## Environment variables

Templates: `backend/.env.example` and `frontend/.env.example`. The backend reads real environment
variables, not a `.env` file. No secrets are needed.

| Variable | Used by | Default | Meaning |
| --- | --- | --- | --- |
| `CORROBORIX_CONFIG` | API | `examples/live.yaml` | Live configuration |
| `CORROBORIX_ARTIFACT_DIR` | API | `runs/live` | Folder with run artifacts |
| `CORROBORIX_CORS_ORIGINS` | API | `http://localhost:5173,http://127.0.0.1:5173` | Browser origins that may read the API |
| `PROMETHEUS_BIN` | `start.ps1`, tests | none | Path to `prometheus.exe` |
| `VITE_DATA_MODE` | Dashboard | `mock` if unset; `.env.example` sets `api` | `api` or `mock` |
| `VITE_API_BASE_URL` | Dashboard | `http://127.0.0.1:8000` | Dashboard API address |

In `api` mode a failed request is shown as an error and is **never** replaced by mock data. Mock
mode needs no backend and labels every page:

```powershell
cd frontend
$env:VITE_DATA_MODE = "mock"; npm run dev
```

## Dashboard API

All routes are `GET`. Interactive documentation: http://127.0.0.1:8000/docs.

| Route | Returns |
| --- | --- |
| `/health` | Service health |
| `/api/telemetry?window=60m` | Metric series from Prometheus, or the last recorded samples; rules firing |
| `/api/incidents` | Incidents found in the run artifacts |
| `/api/activity` | Events recorded by the runs |
| `/api/incidents/{id}/investigation` | Timeline, evidence, provenance, facts |
| `/api/incidents/{id}/diagnosis` | Diagnosis or abstention, with the grading reasons |
| `/api/incidents/{id}/fragility` | Report-only stability analysis |
| `/api/audit` | Gateway reads and refused operations |
| `/api/system` | Configuration in use, service status, artifact status |

Each `/api` answer says where its data came from:

| `state` | Meaning |
| --- | --- |
| `live` | Current samples from Prometheus |
| `artifact` | Read from a recorded run; `as_of` gives the time |
| `last_known` | Real samples that are not current |
| `not_run` | The incident is recorded, but this analysis was not run |
| `unavailable` | No data; `notice` gives the reason |

An unknown incident returns 404 and an invalid window returns 422.

## Tests

```powershell
# Backend
cd backend
uv run python -m pytest -q
uv run ruff check .

# Real Prometheus integration (skipped unless PROMETHEUS_BIN is set)
$env:PROMETHEUS_BIN = "C:\path\to\prometheus.exe"
uv run python -m pytest tests/integration/test_real_prometheus.py -v

# Frontend
cd ..\frontend
npm run typecheck
npm test
npm run build
```

Results of the final source on 2026-12-24 (Windows 10, Python 3.11.18, Prometheus 3.17.0,
Node.js 26.15.1):

| Check | Result |
| --- | --- |
| Backend tests (run in parallel groups) | 632 passed, 2 skipped (this account may not create symbolic links) |
| Real Prometheus tests | 2 passed |
| Ruff | clean |
| Frontend type check and production build | passed |
| Frontend tests | 81 passed |
| End to end | Both demo scenarios run with the scripts above and checked in the browser |

`npm ci` may warn that the esbuild install script was not run. The build and tests worked without
it.

## Security and read-only design

- The engine reads the investigated systems with HTTP GET on allow-listed paths. The API has only
  GET routes, and the dashboard has no control that changes anything.
- The demo service has unauthenticated `POST /_demo/...` routes that switch faults on and off. They
  exist only in the demo service, are called only by the `fault-trigger` command, and are not
  reachable through the API or dashboard. Keep the demo on `127.0.0.1`.
- API requests cannot name a file. Artifacts are read only from the configured folder, with checks
  on name, size and content. Invalid files are reported and skipped.
- The API has no login. Keep it on `127.0.0.1`. It is meant for one person on one computer.
- "Read-only verified" in the audit view is the gateway's own record, not an outside check.

## Known limitations

- **Telemetry is a scripted local demo.** It shows that the pipeline works, not that it can find
  unknown causes in real systems. No production monitoring platform is integrated.
- **No independence verification.** Nothing can reach `VERIFIED_INDEPENDENT`, so `HIGH` is
  unreachable. All demo evidence shares one origin.
- **Confidence is not calibrated.** Grades come from rules and are not probabilities.
- **Latency detection is relative.** On a busy computer, a jump from 16 ms to 50 ms can fire the
  latency rule without a fault. The dashboard then reports a firing rule. This is the engine's
  configured rule and was not changed.
- **Fragility is report-only** and tests only the listed removals. It does not test detection.
- **Evidence masking is not applied by the live pipeline.** Artifacts and exported Markdown or JSON
  reports can contain log text as it was read. The dashboard API masks fact statements with the
  configured patterns, which is not a guarantee. Do not point Corroborix at data with secrets.
- **Not implemented:** LLM-based diagnosis, automated remediation, runbooks, continuous background
  detection, and generating approval packages or recording decisions inside the software. The packages
  in `submission` were prepared from the recorded runs. A diagnosis exists only after someone runs the CLI.
- An incident's "resolved" state is updated only when a later `run` observes the recovery.
- The dashboard loads its fonts from Google Fonts and falls back to system fonts when offline.
- `docker compose` in `backend` starts only the API container. The image contains no configuration
  or artifacts, so its dashboard routes report that they are unavailable. The Docker files were not
  changed or tested during the dashboard integration.

## Future work

These are ideas, not features: a verifier for independent origins, masking inside the live
pipeline, grade calibration against labelled incidents, adapters for real monitoring systems, and
scheduled detection runs.

## License

No license file was supplied with the project, so none has been chosen here. Until the owners add
one, all rights are reserved by default. `backend/docs/BUILD_WINDOW_RULES.md` lists the
competition's licence and build-window rules as not yet confirmed.
