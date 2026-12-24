# Recorded sample runs

Two real runs of the local demo, recorded on 2026-12-24 with Prometheus 3.17.0 and
`examples/live.yaml`. They are samples for viewing the dashboard, not live data, and contain only
demo telemetry.

| File | Demo fault | Result |
| --- | --- | --- |
| `run-dbfc5196de2dea64.json` | `pool_exhaustion` | Diagnosed, `LOW`, `resource_saturation` |
| `run-4ebbf881af58b53e.json` | `error_burst` | Abstained |

The matching `.report.md` files were written by `report-export`.
