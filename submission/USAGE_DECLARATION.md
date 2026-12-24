# Usage declaration

This file declares the AI tools and third-party software used for Corroborix.

## AI in the software

Corroborix does not use an AI model when it runs. Detection, hypothesis tests, grades and stability results come from fixed rules and configuration. Every recorded run states `llm_used: false`. No AI service or API key is needed.

## AI used to build it

| Tool | Used for |
| --- | --- |
| Claude (Anthropic), through Claude Code | Joining the backend and dashboard: the read-only dashboard API, the dashboard's connection to it, related tests, the setup and demo scripts, the CI workflow, packaging and the README |
| Claude (Anthropic) | The dashboard's near-black and gold theme |
| Claude (Anthropic), through Claude Code | The documents in this `submission` folder. The approval packages and reasoning traces were generated from the recorded run files. |

No AI tools other than Claude were used.

## Third-party software

| Part | Software |
| --- | --- |
| Backend | Python, FastAPI, Uvicorn, PyYAML, Pydantic |
| Backend development | pytest, HTTPX, Ruff, mypy, uv |
| Dashboard | React, React Router, React Flow, Recharts, Lucide, Tailwind CSS |
| Dashboard development | TypeScript, Vite, Vitest, Testing Library, jsdom |
| Demo | Prometheus |
| Fonts | Google Fonts, loaded by the browser |

Exact versions are in `backend/uv.lock` and `frontend/package-lock.json`.

## Data

All telemetry comes from the local demo service in this repository. It is scripted demo data. No customer, company or personal data was used.

## Team

**Team name:** Cocobutter

| Member | Role | College | Year | Major |
| --- | --- | --- | --- | --- |
| Gandlaparthi Veekshana | Team leader | NMIT | 1st year | ECE |
| Mithal P Shetty | Member | RV | Final year | CSE |

**Confirmed by:** Gandlaparthi Veekshana, 24 December 2026
