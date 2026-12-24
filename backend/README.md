# Corroborix

Corroborix is a read-only, rule-based root cause analysis prototype for the SHAASTRA 2027
Self-Healing Platform Hackathon (Level 1). It polls telemetry, detects abnormal signals,
gathers supporting and contradicting evidence, ranks competing hypotheses, and reports a likely
cause, affected component and ordinal confidence grade, or abstains.

It is a local demonstration, not a production monitoring platform.

This file covers the engine. For installation and the dashboard, see the [project README](../README.md).

## Implemented

- Python/FastAPI code with strict configuration and schemas.
- Read-only file and HTTP GET gateways, with evidence provenance.
- Configurable detection rules, evidence investigation and competing hypotheses.
- Deterministic diagnosis engine with ordinal confidence grading and stated uncertainty.
- A local FastAPI demo service, Prometheus polling and JSON diagnosis reports.
- Optional, report-only stability analysis of each diagnosis (see
  [Diagnosis stability](#diagnosis-stability)): offline replay, evidence ancestry, bounds on
  independent evidence, evidence removal, load-bearing evidence and trust challenges.
- A read-only dashboard API over the run artifacts and Prometheus (see [Dashboard API](#dashboard-api)).

Built and unit-tested, but **not used by the live pipeline**: evidence masking, duplicate
collapse and the SQLite evidence ledger. **Live log text is not masked**, so do not point the
pipeline at telemetry containing secrets or personal data.

## Not implemented

- Complete B1 independence analysis.
- FLIP (reversed evidence) testing.
- Specification verdict caps from fragility (`f_grade`, `f_diag`): the analysis is report-only.
- Detection fragility: the detected incident is always kept fixed.
- A verifier capable of establishing `VERIFIED_INDEPENDENT`.
- Production monitoring platform integration.
- Calibrated probabilistic confidence.
- LLM-based diagnosis.
- Automated remediation.

Logs and metrics from the demo process are classified as `DEPENDENT`.

## Authoritative documents

The design source of truth is in `docs/`:

- `docs/CORROBORIX_FINAL_SPEC.md`
- `docs/CORROBORIX_TEST_CATALOG.md`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/DECISION_REGISTER.md`

These documents describe the design, including parts that are not built. This README describes
what is implemented.

## Local development (Windows / Python 3.11+)

```powershell
uv sync --extra dev --frozen
uv run pytest
uv run ruff check .
```

Run the API (health check and dashboard routes; it does not perform diagnosis):

```powershell
uv run python -m uvicorn corroborix.api.app:app --host 127.0.0.1 --port 8000
```

Then check:

```powershell
curl http://localhost:8000/health
```

## Docker (health-check API only)

The image runs the API, not the diagnosis pipeline. It contains no configuration or artifacts, so
only `/health` is useful in it.

```powershell
docker compose up --build -d
docker compose ps
curl http://localhost:8000/health
docker compose down
```

The container healthcheck uses Python's standard library (not `curl`).

## Dashboard API

`corroborix/dashboard` is an adapter between the engine's output and the web dashboard. It only
reads, and no engine module imports it.

| Module | Purpose |
| --- | --- |
| `settings.py` | Environment variables and allowed CORS origins |
| `artifacts.py` | Finds and validates run artifacts in the configured folder |
| `telemetry.py` | Prometheus range queries and evaluation of the engine's own detection rules |
| `models.py`, `views.py` | Response models, and their construction from artifacts |
| `service.py`, `router.py` | Request handling; GET routes only |

The routes, response states and environment variables are listed in the
[project README](../README.md#dashboard-api). Tests: `tests/unit/test_dashboard_api.py`.

Fact statements are masked with the configured patterns before they are returned. The artifacts on
disk are not.

## Reproducibility

`uv.lock` pins Python dependencies for `uv sync --frozen`. The Docker image installs with `pip`
from `pyproject.toml`, does not use the lockfile and does not pin the base-image digest.

## Safety / boundaries

- Level 1 only. No automated remediation.
- The pipeline reads investigated systems with HTTP GET only. It writes its own state and report
  files; `--output-dir` and `--state-file` are not restricted to any folder.
- `fault-trigger` sends a POST to the demo service's unauthenticated `/_demo` endpoints. It is a
  separate CLI command that diagnosis never calls. Keep the demo bound to `127.0.0.1`.
- No secrets, raw HMAC keys, or unmasked evidence should be committed.

## Live demonstration (Windows PowerShell)

Run from the project root. Use three terminals; adjust the Prometheus folder path.

```powershell
# Terminal 1: demo service (restart it after any code or config change)
uv sync --extra dev
uv run python -m corroborix.cli start-demo --config examples/live.yaml

# Terminal 2: Prometheus
& "C:\path\to\prometheus-2.54.1.windows-amd64\prometheus.exe" --config.file=examples/prometheus.yml

# Terminal 3: inject the fault, wait about 25 s, run within about 3 minutes of injecting
uv run python -m corroborix.cli fault-trigger --config examples/live.yaml --scenario pool_exhaustion
Start-Sleep -Seconds 25
$out = "runs/live/demo-$(Get-Date -Format yyyyMMdd-HHmmss)"
uv run python -m corroborix.cli run --config examples/live.yaml --polls 8 --interval 1 --state-file "$out/state.json" --output-dir $out
$r = Get-Content "$out/latest.json" -Raw | ConvertFrom-Json
$r.diagnosis | Select-Object status, confidence_grade, leading_hypothesis_id
$r.fragility.result.removal_stability | ConvertTo-Json -Depth 3

# Optional: write a readable report (Markdown and JSON)
uv run python -m corroborix.cli report-export --config examples/live.yaml --artifact "$out/latest.json" --output-dir "$out/reports"
```

Expected: `DIAGNOSED`, `LOW`, `resource_saturation`. The grade before competition caps is
`MEDIUM`. `recent_change_regression` (no coverage stated) and `transient_or_false_alarm`
(recovery window too short) are `NOT_EXAMINED` and cap it. The metric and log streams share one process (`DEPENDENT`).

For the abstention demonstration, restart the demo service, use `--scenario error_burst`
and repeat: expected `INSUFFICIENT_EVIDENCE`.

The stability status is `UNSTABLE` in the first case and `UNTESTED` in the second (nothing to
score after abstaining).

A fresh `--state-file` matters: reusing one suppresses the incident (`NO_NEW_INCIDENT`).

### What the live demonstration does not show

- The demo service is scripted. It hardcodes pool utilization at 0.97 and writes a WARN line
  saying the pool is exhausted. The run proves the evidence pipeline and rules, not discovery of
  an unknown cause. It does not establish why the pool is exhausted.
- Metrics and logs are two streams of one process, not independent observers, so this demo
  cannot reach `HIGH`. Grades are rule grades, not probabilities.
- A matching change inside the window ties with saturation and the engine abstains. It cannot
  express that a change caused the saturation.
- Time windows count back from **first detection**, the earliest triggering observation. In live
  mode that is the Prometheus evaluation time of the poll that first saw the breach, which can be
  much later than onset. Onset is not estimated, and being inside a window is not causation.
- The window length (3600 s) is a configured value in the hypothesis YAML, not a derived one.
- The demo cannot show that no change occurred: it records only configured `change_records`,
  not runtime toggles, so it declares no coverage.
- A log line counts as recovery only in a plain form such as `recovered`, `recovered: true` or
  `connection pool has recovered`. Negated, hedged or unfamiliar wording leaves it unresolved,
  as does a later error or a later non-affirming mention of recovery. Real recovery messages
  in other wording are therefore missed.
- With logs unavailable, or with no observation after first detection, an alternative stays
  `NOT_EXAMINED` and the grade is `LOW`.
- `/logs` returns the last 200 lines, so the initial WARN ages out after about three minutes
  of failures and the grade drops.
- Log-to-resource relation is lexical: one shared token is enough.

## Independence and confidence policy

Evidence origins are related pairwise (configured in `examples/diagnosis.yaml`):

| State | Condition (basis) |
| --- | --- |
| `DEPENDENT` | Same source, emitter or lineage, or recorded chains share a hop |
| `UNKNOWN` | Default, or provenance missing. Distinct labels alone prove nothing |
| `DECLARED_INDEPENDENT` | Operator declaration, or operator-configured disjoint emitter chains |
| `VERIFIED_INDEPENDENT` | Reserved. **Nothing produces it**: no verifier is implemented |

`HIGH` needs two `VERIFIED_INDEPENDENT` origins. No verifier exists, so `HIGH` is currently
unreachable, and a config cannot set `high.min_independent_origins` below 2.
`declared_may_support_high` is still accepted but no longer enables `HIGH`. It only lets
declarations count for predicates that require independent sources, and in the effective
origin count used for `MEDIUM` and dominance. `high_relies_on_declared` is always false.

Recovery is unresolved until records cover `min_observation_s` (shipped: 60) after first
detection. After that, the latest sample of each detected metric decides it: still crossing its
threshold, or further from baseline than `recovery_tolerance` (default 0.2), means not
recovered. Without usable metrics, logs contradict recovery only with at least
`min_persisting_observations` (default 3) abnormal lines spanning `min_observation_s`.
Persistence needs matching observations spanning `min_span_s` (shipped: 30; also the default
for any rule counting two or more detected signals). Detection keeps one observation per
signal, so persistence is usually unresolved in live runs.

Predicates on `config_value` facts never count as contradictions: they cannot compare a
configured capacity with an observed load. Every demo stream, including Prometheus, reports the
emitter `corroborix-demo-process`, so they are `DEPENDENT` whatever the lineage labels say.

This departs from section 7.1 of `docs/CORROBORIX_FINAL_SPEC.md`, which lets disjoint emitter
chains assert independence: chains here are typed by an operator, so they stay declared.

Each competing hypothesis limits the leading grade. These limits are fixed, not configurable:

| Status | Meaning | Maximum grade |
| --- | --- | --- |
| `CONTRADICTED` | All its supporting predicates evaluated, none matched, something contradicts it | no cap |
| `INSUFFICIENT_SUPPORT` | Evaluated, has some support, not ruled out | `MEDIUM` |
| `NOT_EXAMINED` | Some possible support could not be evaluated, or nothing was | `LOW` |

`diagnosis.competing_hypotheses` lists each one with its status, limit and reason.

## Diagnosis stability

With `live.fragility.enabled: true` (as shipped in `examples/live.yaml`; the default is off), a
live run also asks how the finished diagnosis responds when evidence is removed. It works offline
on evidence already retrieved. It never changes the diagnosis, its grade or any run or fact id.

1. Every fact, and everything from one retrieval, source, lineage, emitter or origin, is removed
   in turn, together with whatever was derived from it. Equal removals count once.
2. The diagnosis is rebuilt without it. Removed evidence is unavailable, never absent, so a
   finding can be kept or become unresolved, but no new finding can appear.
3. The result is compared with the original leading hypothesis and exact grade.

| Status | Meaning |
| --- | --- |
| `STABLE` | Every removal kept the leading hypothesis and exact grade |
| `UNSTABLE` | At least one removal changed either, or caused abstention |
| `UNTESTED` | The original diagnosis abstained, or there was nothing to remove |
| `INCOMPLETE` | `max_scenarios` ran out. Partial counts are shown, but no score |

**Survived / evaluated is a Corroborix project metric, not a specification formula and not a
probability.** The report shows the share that kept the leading hypothesis beside it.

- The fraction depends on how much evidence was collected. Many similar log lines add removals
  that survive, so compare runs by their load-bearing evidence, not by their fractions.
- Removing any record makes its source incomplete. A `MEDIUM` diagnosis needs complete evidence,
  so nearly every removal can lower its grade even when the leading hypothesis stays the same.
- Results are conditional on the original incident and detection window.
- Only the listed removals are tested. Unlisted evidence may matter in combination.
- The lower bound on independent evidence cannot exceed 1, because no verifier exists.
- Trust challenges withdraw an independence declaration, an emitter chain or a completeness claim.
  They are counted separately.
- Replay snapshots hold unmasked evidence in memory and are never saved.

Section 7 of `docs/DECISION_REGISTER.md` lists where this differs from the specification.

## Change-history completeness

Retrieving `/changes` successfully does not show that nothing changed. An absence claim also
needs this statement from the source in the same response:

```json
"coverage": {"complete": true, "start": "2026-12-22T00:00:00Z",
             "end": "2026-12-23T10:00:00Z", "components": ["checkout-api"]}
```

It must reach back over the predicate window, extend to first detection, and list every
relevant component (or `"*"`). Otherwise the predicates are unresolved. Corroborix checks the
statement for consistency but cannot verify it, so only a source that records every change
should send it. Listed matching changes count as evidence with or without it.

`verified_independent_origin_count` is 0 because no verifier exists.
`declared_inclusive_origin_count` of 1 means a single effective origin, not corroboration.

## Timing

`within_s_before_first_detection: N` matches `first - N <= t < first`. The
`no_older_than_s_before_first_detection` operator is only a staleness bound (later observations
also match) and is used for isolation and corroboration checks, not for precedence.
`after_first_detection` is used for recovery. Missing or invalid timestamps never match.

"Nothing matched" is concluded only if the timeline can show it: a log-based window needs
retrieved logs reaching back the full window. A freshly started service therefore yields
unresolved predicates, not contradictions. Failing to see recovery contradicts it only when
`WARN`/`ERROR` lines are observed after first detection.

## Tests

```bash
uv run pytest                       # real Prometheus tests are skipped
uv run pytest -m mocked_http        # fabricated HTTP/Prometheus responses
PROMETHEUS_BIN=/path/to/prometheus uv run pytest -m real_prometheus -v
```

PowerShell: `$env:PROMETHEUS_BIN = "C:\path\to\prometheus.exe"`, then
`uv run pytest -m real_prometheus -v`.
