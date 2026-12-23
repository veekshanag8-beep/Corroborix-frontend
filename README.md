# Corroborix — Independence-Aware Root Cause Analysis

Frontend dashboard for **Corroborix**, an evidence-driven root-cause analysis platform (SHAASTRA 2027).

Corroborix observes telemetry, opens incidents, investigates evidence through a **read-only** gateway, evaluates
competing hypotheses and assigns an **ordinal confidence grade** (HIGH / MEDIUM / LOW / NONE). It does not count
records blindly: evidence that shares an upstream origin counts as **one** confirmation, and the UI shows how fragile a
diagnosis is when individual evidence items are removed.

> *Five observations from one upstream origin are not necessarily five independent confirmations.*

## Status

- The frontend is complete and runs on a **clearly labelled mock dataset**.
- Backend integration is pending. The endpoints the UI expects are listed in
  [frontend/README.md](frontend/README.md#backend-endpoints-needed).

## Quick start (Windows, PowerShell)

Requires Node.js 20+.

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

## Pages

| Page | What it shows |
| --- | --- |
| Overview | Active incidents, the current diagnosis, independent origins, stability, key metrics |
| Live Monitoring | DB pool utilisation, p95 latency and HTTP 5xx rate against detection thresholds |
| Incidents | Searchable, filterable incident list with JSON report export |
| Investigation | Timeline, evidence explorer with lineage, extracted facts |
| Root Cause Diagnosis | Root cause, grade rationale, supporting / contradicting / missing evidence, competing hypotheses, abstentions |
| Evidence Integrity | Interactive provenance graph, independence classes, fragility and evidence-removal tests |
| Audit Trail | Every gateway read, blocked and rejected operation, and read-only verification |
| Settings | Read-only configuration and connectivity |

## Tech stack

React · TypeScript · Vite · Tailwind CSS · Recharts · React Flow · Lucide

## Safety

The dashboard is read-only. It has no remediation, restart, rollback or configuration-changing controls.

Full documentation: [frontend/README.md](frontend/README.md)
