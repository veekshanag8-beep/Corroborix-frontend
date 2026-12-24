# Usage declaration

This file declares the AI tools and third-party software used for Corroborix.

> **Not complete.** The team must fill in the parts marked "To be completed by the team" before submitting.

## AI in the software

Corroborix does not use an AI model when it runs. Detection, hypothesis tests, grades and stability results come from fixed rules and configuration. Every recorded run states `llm_used: false`. No AI service or API key is needed.

## AI used to build it

| Tool | Used for |
| --- | --- |
| Claude (Anthropic), through Claude Code | Joining the backend and dashboard: the read-only dashboard API, the dashboard's connection to it, related tests, the setup and demo scripts, the CI workflow, packaging and the README |
| Claude (Anthropic), through Claude Code | The documents in this `submission` folder. The approval packages and reasoning traces were generated from the recorded run files. |

**To be completed by the team**

- AI tools used for the original RCA engine and its design documents, and what they were used for:
- AI tools used for the original dashboard, and what they were used for:
- What the team wrote, reviewed and tested:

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

**To be completed by the team**

- Team name and members:
- Confirmed by, and date:
