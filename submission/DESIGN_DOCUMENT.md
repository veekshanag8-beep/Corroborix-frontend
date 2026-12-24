# Corroborix design document

SHAASTRA 2027, IIT Madras. Self-Healing Platform (FedEx SMART Center), Level 1.

This document describes what is built. The longer documents in `backend/docs/` also describe planned parts that are not.

## 1. Problem and idea

During an incident, one underlying fault can produce many alerts, metric changes and log lines. A tool that counts each of them as a separate confirmation becomes more certain without learning anything new. A tool that must always name a cause also hides the cases where the evidence supports none.

Corroborix is a read-only root cause analysis (RCA) prototype built around three rules:

1. **Count origins, not records.** Evidence from the same source, emitter or lineage counts as one origin.
2. **Abstain when the evidence is weak.** "Insufficient evidence" is a valid result, and it comes with reasons.
3. **Show what the result depends on.** After a diagnosis, Corroborix removes evidence piece by piece and reports what would have changed.

Level 1 covers detection, investigation and diagnosis. Corroborix does not repair anything.

## 2. Architecture

```mermaid
flowchart LR
  D["Demo service"] --> P["Prometheus"]
  P -- "GET" --> T["Detect"]
  D -- "GET" --> I["Investigate"]
  subgraph Engine["RCA engine (run from the command line)"]
    T --> I --> G["Diagnose"] --> F["Test stability"]
  end
  F --> A[("Run file (JSON)")]
  A --> API["Dashboard API"]
  P -- "GET" --> API
  API -- "GET" --> UI["Dashboard"]
```

| Part | Location | Job |
| --- | --- | --- |
| Gateways | `backend/corroborix/gateway` | The only way to read evidence. Allow listed read operations and record each one. |
| Detection | `backend/corroborix/detection` | Apply configured rules to metric samples and open an incident. |
| Investigation | `backend/corroborix/investigation` | Read evidence, extract facts and test each hypothesis. |
| Independence | `backend/corroborix/independence.py` | Classify how evidence origins relate. |
| Diagnosis | `backend/corroborix/diagnosis` | Decide which hypotheses are eligible, grade the leader or abstain. |
| Stability | `backend/corroborix/fragility` | Repeat the diagnosis offline with evidence removed. |
| Live pipeline | `backend/corroborix/live` | Connect the steps, query Prometheus and write the run file. |
| Dashboard API | `backend/corroborix/dashboard` | Serve run files and current metrics through GET routes. |
| Dashboard | `frontend` | Show incidents, evidence, diagnosis, stability and the audit record. |

The backend uses Python 3.11, FastAPI and Pydantic. The dashboard uses React, TypeScript and Vite. Rules, hypotheses and grading limits are in YAML files under `backend/examples`, not in the code.

**Why the engine and dashboard are separate:** the dashboard only reads finished runs. Opening or refreshing it cannot start a diagnosis or change a result.

## 3. How a run works

**Detect.** Three rules are configured for the demo:

| Metric | Rule |
| --- | --- |
| Database connection pool use | At or above 0.9 |
| HTTP 5xx rate | At or above 0.05 |
| 95th percentile latency | Rises by 50% or more over its baseline, and is at least 20 ms |

**Investigate.** The engine reads logs, configuration, change history and metrics. Each read records its source, emitter, lineage, time and SHA-256 hash. Facts extracted from it keep a link to it, so any statement can be traced back to what was read.

**Test hypotheses.** Three general hypotheses are compared: resource saturation, a recent change, and a transient or false alarm. Each has checks that end in one of three ways:

- **Supports** or **contradicts**, with the facts responsible.
- **Unknown**, when the data cannot answer the question.

Unknown is never treated as "no". For example, an empty change list does not prove that nothing changed unless the source states what period it covers.

**Diagnose.** A hypothesis is eligible only if it has at least one supporting check backed by facts, at least one affected component, and no more than one contradicting check, two missing items and two open assumptions. If none is eligible, Corroborix abstains.

## 4. Confidence

Grades are ordered labels set by fixed rules. **They are not probabilities and have not been calibrated.**

| Grade | Main requirements in the shipped configuration |
| --- | --- |
| `LOW` | Eligible for diagnosis |
| `MEDIUM` | At most one contradicting check and one missing item |
| `HIGH` | Two independent origins, complete coverage, and no contradictions, missing items or open assumptions |

If a competing hypothesis could not be examined, the grade is capped at `LOW`, because an alternative that was never tested has not been ruled out.

**Independence** between two pieces of evidence has four states:

| State | Meaning |
| --- | --- |
| `DEPENDENT` | Same source, emitter or lineage, or a shared step in the recorded chain |
| `UNKNOWN` | The default. Never counted as independent. |
| `DECLARED_INDEPENDENT` | An operator says so. Not checked. |
| `VERIFIED_INDEPENDENT` | Proven. No verifier exists yet, so nothing reaches this state. |

In the shipped configuration a declaration cannot support `HIGH`, so `HIGH` cannot currently be reached. We kept that limit instead of weakening the rule.

## 5. Stability

Corroborix removes each fact, read, source, lineage, emitter and origin in turn and diagnoses again. The result is `UNSTABLE` if any removal changes the leading hypothesis, the grade or the decision to diagnose. The evidence responsible is listed as load-bearing.

This analysis is **report-only**: it never changes the diagnosis or its grade. A count such as "74 of 76 removals changed nothing" is an observation, not the chance that the diagnosis is right.

## 6. Results from two recorded runs

Both runs used the local demo with a scripted fault on 2026-12-24.

| | Connection pool exhaustion | Error burst |
| --- | --- | --- |
| Run | `run-dbfc5196de2dea64` | `run-4ebbf881af58b53e` |
| Signals | Pool use 0.97, 5xx rate 0.6, latency | 5xx rate 1.0, latency |
| Result | `DIAGNOSED`: resource saturation | `INSUFFICIENT_EVIDENCE` (abstained) |
| Grade | `LOW` (`MEDIUM` before caps) | `NONE` |
| Stability | `UNSTABLE`: 2 of 76 removals changed the result | `UNTESTED`: no diagnosis to test |

In the first run, the diagnosis rests on one origin: the demo process. Removing its metric stream makes Corroborix abstain. The grade stays `LOW` because the other two hypotheses could not be fully examined.

In the second run, pool use stayed in its healthy range, which contradicts resource saturation. Nothing supported the other hypotheses, so no cause was named.

See the [approval packages](approval_packages) and [reasoning traces](reasoning_traces) for both runs.

## 7. Safety

- **Read-only.** The live engine reads with HTTP GET on listed paths. The dashboard API has only GET routes.
- **Recorded.** Each run states how many reads were made, blocked and rejected. This is the gateway's own record, not an outside audit.
- **Contained.** An API request cannot name a file. Run files are read from one configured folder and checked first.
- **Local.** The API has no login and should stay on `127.0.0.1`.
- **Human decision.** The approval packages contain no fix and leave the decision blank. They were prepared from recorded runs for this submission. Generating them, and recording a decision, is not built into the software.

## 8. Testing

The backend suite covers detection, investigation, diagnosis, independence, stability, the gateways and the API. Two further tests run against a real Prometheus server. The dashboard has type checks, unit tests and page tests. GitHub Actions runs the backend and dashboard checks on every push, except the two Prometheus tests, which need a local Prometheus program.

## 9. Limitations

- The telemetry is a scripted local demo. It shows that the pipeline works, not that it finds unknown causes in real systems.
- All demo evidence comes from one process, so it has one origin.
- Correlation in time is not proof of cause, and the results say so.
- The latency rule is relative and can fire on a busy computer without a fault.
- The live pipeline does not mask logs. It should not be pointed at data that contains secrets.
- There is no language-model diagnosis, automated repair, background detection or production monitoring integration.

## 10. Next steps

A verifier for independent origins, masking in the live pipeline, grade calibration on labelled incidents, approval packages with recorded decisions inside the software, and adapters for real monitoring systems.
