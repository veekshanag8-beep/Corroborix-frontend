# DECISION_REGISTER.md
Accepted decisions, assumptions, limitations and rejected alternatives. Claim classes: P proven under stated assumptions, S specification requiring implementation validation, H heuristic or empirical, L known limitation. **Nothing here has been implemented or tested.**

## 1. Accepted decisions
| ID | Decision | Class |
|---|---|---|
| D-01 | Read-only against all investigated systems; human gate mandatory; own-store writes allowed | S |
| D-02 | Plain investigation loop; deterministic code computes grades, the LLM only proposes | S |
| D-03 | D/I/U relations; U never counted as independent; I only by named rules | S |
| D-04 | Bounds are clique-based: lower = largest I-clique, upper = D-independent set (exact) or D-clique cover (fallback) | P |
| D-05 | Grade = min(G0, f_grade); G0 = min(C,E,N,K,D) | S |
| D-06 | Leader key (G0, sym_coverage, -unexplained), F-free in all states; ties AMBIGUOUS | P/S |
| D-07 | Grade fragility (f_grade_status, f_grade) over R_grade with N pinned; REMOVE only | S |
| D-08 | Diagnostic fragility (f_diag_status, f_diag) over R_diag, unpinned, REMOVE and FLIP | S |
| D-09 | Verdict = INSUFFICIENT if ambiguous, else min(G0(L), f_grade(L), f_diag); caps are not additive | S |
| D-10 | DIR direction child to parent; closure removes descendants (any dep_kind, any-parent), never ancestors | P |
| D-11 | One-hop SYM neighbourhood; Cl applied once | S/L |
| D-12 | Materialised dependence: ancestor/descendant and shared retrieved ancestor; common descendant is not dependence | S |
| D-13 | Source group is a removal unit only; independence is counted by I-cliques | S |
| D-14 | Ancestor-removal eligibility waiver | P |
| D-15 | ROBUST requires lambda(S_h) >= 2 and every critical obligation lambda_o >= 2 | S |
| D-16 | Relevance and scenario generation use P_h (support plus premise items) | P (F-1) |
| D-17 | Symptom-based coverage; Disputed symptoms excluded and flagged | S/H |
| D-18 | Collapse is run-scoped and pairwise. Eligibility requires conflict compatibility; equal `emitter_id`, `kind`, `origin_root_id`, `source_group_id`, `canon_hash`, and `masked_regions`; equal logical `key_id` at every mask count under D-01; same-key `raw_hmac` equality when masked; and `RefetchProof OR KeyProof`. `source_id` and `locator` are required to match only where the applicable `RefetchProof` requires them; they are not general record-key collapse requirements. Same-run equality of `source_id` and `locator` is not required when `KeyProof` alone supplies identity proof. D-01 applies to every token scheme and grouping phase. Every emitted group must be pairwise eligible, with no transitivity or first-seen representative. | S |
| D-19 | raw_hmac in ledger only, key per run, destroyed at finalisation, never exported | S |
| D-20 | Identity tokens and conflict classification are unchanged by persisted key scoping. Verified Items use `CONFLICT_F2`; one-record-key non-conflict and UNKNOWN Items use `RECORD_KEY`; keyless or multi-record-key non-conflict Items use `REFETCH`. Token bytes do not contain `key_id`. A multi-key REFETCH Item means multiple emitter `record_key` values under one logical `key_id`, not multiple key IDs. | S |
| D-21 | Extraction gate: four exclusive states with fixed precedence; 0.90 and 20 bundles retained | S/H |
| D-22 | CPE conditional: exact mode, H1 to H5 | P (conditional) |
| D-23 | Obligation templates are data, monotone, with generic fallback (PDF Rule 5) | S |
| D-24 | Stack: Python 3.11, Pydantic v2, SQLite, FastAPI, Jinja2, pytest, Docker Compose; PyYAML and hypothesis justified | S |
| D-25 | `UNKNOWN_INCOMPARABLE` is both a conflict classification and a grouping constraint. UNKNOWN records may group only in the same conflict group with equal logical `key_id`, after same-key HMAC equality when masked, all other eligibility checks, and identity proof. The Item retains UNKNOWN, `identity_conflict=false`, the conflict group, no block ID, and no F-2 token; it uses `RECORD_KEY`. Different key IDs never merge. UNKNOWN alone creates or erases no I/D/U relation. | S |
| D-26 | Persistence is run-scoped and append-only: composite `(run_id, item_id)` and occurrence keys, canonical sorted unique `record_keys`/`retrieval_ids`, composite FKs, immutable collapse outputs, and lifecycle `OPEN -> COLLAPSED -> FINALIZED` with write-once `collapsed_at` and terminal finalization. Keyless `NONE` requires REFETCH with basis `NONE` or `REFETCH_IDENTICAL`. The independent verifier checks every mapped occurrence's stored logical `key_id` directly against the Item's group-wide `logical_key_id` and rejects mixed-key Items and manipulated cross-key mappings, regardless of whether stored scope and Item IDs are syntactically valid; composite foreign keys alone do not enforce this semantic condition. | S |
| D-27 | Metadata aggregation uses no first-seen representative. Members must agree on `kind`, `origin_root_id`, and `source_group_id`. `masked_text` is the canonical text matching `canon_hash`; `role_flags` is a sorted distinct union; `removal_eligible` derives solely from kind config; `flip_eligible` is true iff every member independently qualifies; `injection_suspected` and `possible_copy` are logical ORs; `event_time` and `span` are the common value iff all agree, otherwise null; `retrieval_ids` is sorted distinct; `collapsed_count` counts occurrences. | S |
| D-28 | F-13: different logical `key_id` values prevent collapse at every mask count and for every token scheme and grouping phase, including REFETCH, zero-mask `NONE`, and positive-mask UNKNOWN. Mismatches produce separate Items and a redacted `KEY_ID_MISMATCH`; HMAC values are never compared across key IDs. This eligibility rule is independent of conflict classification; a zero-mask block contains no key ID or HMAC and cannot establish conflict or key equality. | S |
| D-29 | When export is implemented, exported Item JSON includes explicit `run_id`; conflict-group IDs, conflict-block IDs, identity-token internals, and raw HMACs remain internal and are not added to the export allowlist. B1 adds no export feature and does not modify the allowlist. | S |
| D-30 | Evidence identity remains `SHA256(enc_text(emitter_id) \|\| enc_bytes(identity_token) \|\| enc_text(canon_hash))`. Persisted `item_id` is `lowercase_hex(SHA256(enc_text("corroborix.item_scope.v1") \|\| enc_bytes(evidence_item_id) \|\| enc_bytes(separation_scope)))`, with canonical length-prefixed fields and explicit presence markers. One group-wide logical `key_id` is included; empty strings are forbidden and never encode null. `run_id` is not directly encoded. When present, run-scoped `conflict_group_id_hex` and `conflict_block_id_hex` may make `UNKNOWN_INCOMPARABLE` and `VERIFIED` Item IDs run-dependent; cross-run equality of conflict Item IDs is not guaranteed. A `NONE` Item omits both fields and is cross-run deterministic when all identity-bearing inputs and logical key ID are unchanged. Group/block IDs remain in scope to preserve conflict classification and block identity; `(run_id, item_id)` remains the persistence key. | S |
| D-31 | Because different logical key IDs never collapse under D-01, persisted Item identity is logically key-scoped. “Item IDs independent of key” applies to the frozen identity token and evidence identity, not to persisted key-scoped `item_id`. A true key rotation to a different logical key ID may change classification, conflict block IDs, persisted Item IDs, and membership; it never reopens or mutates an old run. | S |

**B1 documentation baseline — owner implementation approval pending.** D-18, D-20, and D-25 through D-31 record the latest B1 specification amendments for document consistency. Inclusion here does not authorize B1, mark any pending owner decision resolved, or confirm build-window/licence rules.

## 2. Naming changes recorded
`f_status` renamed `f_grade_status`. `f_diag` changed from a boolean to a level (true maps to HIGH). Leader term `coverage` renamed `sym_coverage`; absence-coverage records renamed `abs_cov` (formerly Cov_h). `H2'` now: no SYM touching old items and no DIR edge with new parent and old child. Earlier text "at least two source groups" replaced by independence witnesses. A legacy "0.05 disagreement UNSTABLE" gate rule was removed earlier (bounds 0.97 and 0.91 both pass).

## 3. Assumptions
| ID | Assumption | Class |
|---|---|---|
| AS-01 | Asserted D and I relations are correct; bounds soundness depends on it | H |
| AS-02 | Item kinds fix removal eligibility and flip eligibility | S |
| AS-03 | Incidents follow a single-failure model for robustness testing | L |
| AS-04 | rho_floor 0.05, z 1.645, minima (20, 100, 30, 0.20) | H |
| AS-05 | Production profile (1,2,3) and all budgets are uncalibrated | H |
| AS-06 | Masking patterns and entropy heuristic catch most secrets | H |
| AS-07 | Injection detector is heuristic; the structural barrier is the defence | H/S |
| AS-08 | Triage thresholds and severity rubric are configurable heuristics | H |

## 4. Known limitations
- Joint failure of independent origins is not tested (single-origin scenarios only).
- SYM is one hop; an eligible SYM hub can make ROBUST over-conservative.
- Fallback bounds are sound but not monotone: CPE not claimed, f_diag capped at INCOMPLETE.
- CPE excludes contradictions, new ancestry, relation changes, verdict, leader and f_diag.
- f_diag may flag artefacts of non-monotone unpinned G0 (conservative).
- Gate bounds have no formal coverage; 20 bundles cannot give a correlation-free guarantee for a perfect score (worst case needs >=25).
- Unmasked-text zeroisation is best effort; raw_hmac confidentiality depends on key secrecy.
- Evidence with no lineage metadata yields mostly U relations and conservative grades.

## 5. Explicitly rejected alternatives
| Rejected | Reason |
|---|---|
| Union-find or connected-component source groups | D is not transitive; would erase distinctions and merge independent items |
| Sibling closure (removing x removes y) | Wrong direction semantics; failure of a child does not imply failure of a sibling |
| Colouring of the D graph as an upper bound | Invalid (three items, no D edges) |
| Selecting the leader with f_grade | Recursion and inconsistent comparison between states |
| Group counts as independence | Groups are removal units; siblings are in separate groups yet D |
| Reliability override for single-source evidence | Unverifiable authority claims |
| Time proximity as a collapse basis | Repeats are not duplicates; no proof of identity |
| Storing unmasked text or exporting raw_hmac | Violates Rule 7 |
| Key-ordered conflict ordinals | Ids would vary with key and order (F-2) |
| Treating text equality as I or as D | Identical text is neither independent nor dependent origin evidence |
| Relevance by S_h only | Misses premise and gating items (F-1) |
| Multi-agent framework, NetworkX, extra databases | Not justified by any requirement |
| Precomputed verdicts or LLM caches presented as fresh | Violates Rule 3; REPLAY mode is labelled |
| Weakening the 0.90 gate threshold | Not allowed; INSUFFICIENT_SAMPLE or UNSTABLE are used instead |

## 6. Open items that are implementation or calibration work, not specification contradictions
Adopt the frozen component definitions in code; confirm hackathon build-window rules; calibrate profile, thresholds and budgets on development incidents; run the extraction gate; run and fix the catalog tests; write the 4-page design document from this spec. **B1 implementation is NOT AUTHORIZED; M2 is NOT STARTED.** The retention/omission of `raw_equal_verified` (D-08 from the owner decision sheet) remains pending owner confirmation and no production finalization or key retirement is authorized.

## 7. Phase 4 project decisions (2026-12-23)
Approved by the project owner with the F0 review, except where an entry says otherwise. These are project decisions, not specification requirements. Where they differ from the specification, the difference is intentional and recorded here. Phase 4 work proceeds in steps F1 to F5; **F1 to F5 are implemented.** Live runs include the analysis when `live.fragility.enabled` is set.

| ID | Decision | Differs from |
|---|---|---|
| P4-01 | The Phase 4 subset of M2 and M5 (relations, closure, bounds, removal fragility) may proceed without B1. B1 stays NOT AUTHORIZED. | Plan section 10: M2 depends on B1 |
| P4-02 | Same-source, same-emitter and same-lineage evidence stays `DEPENDENT` when counting independence, but does not form SYM edges for removal closure. Such groups are removed as separate units. | Spec 7.1: such pairs are U |
| P4-03 | Removing any record makes its source incomplete, so absence can no longer be concluded from it. | Stricter than spec 8.4 |
| P4-04 | Fragility is report-only and never changes the diagnosis or its grade. | D-07 to D-09, spec 8.7 |
| P4-05 | The status is named `removal_stability_status`; it requires the leader and the exact grade to be unchanged. It is not `f_diag_status`. FLIP is deferred because facts have no polarity. | D-08, spec 8.6 |
| P4-06 | An exhausted budget gives `INCOMPLETE` and a null score, with `instability_found` reported separately. | Spec 8.6: UNSTABLE takes precedence |
| P4-07 | Only `VERIFIED_INDEPENDENT` pairs count towards the lower bound. | Spec 7.1: declared pairs may be I |
| P4-08 | Relations are built over Facts, because the live pipeline does not produce collapsed Items. | Spec 7: relations over Items |
| P4-09 | The robustness fraction (survived / evaluated) is a project metric. It is not in the specification and is not a probability. | New |
| P4-10 | (Approved 2026-12-23, after F2.) Facts read from the same source record (same retrieval and `Fact.record_ref`) are linked symmetrically, so they are removed together. | New; applies spec 7.2 SYM edges |
| P4-11 | (Approved 2026-12-23, after F2.) A detected signal descends from the retrieved sample it was computed from only when retrieval, component, metric and time all match. Otherwise it is a root with its inputs listed as unresolved. | New |
| P4-12 | (Approved 2026-12-23, after F3.) When evidence is removed, a predicate keeps its outcome or becomes UNKNOWN. It never takes a new definite outcome, even if the remaining evidence alone would give one. | Stricter than spec 8.4; applies restriction 12 |
| P4-13 | (Approved 2026-12-23, after F3.) A retrieval that held no facts is still a removable unit, because its "nothing found" is evidence. The manifest is not removable: it lists sources and is not evidence about the incident. | New |
| P4-14 | (Approved 2026-12-23, after F3.) The share of removals that keep the same leading hypothesis is reported beside the strict survival fraction, as a separate number. | New |
| P4-15 | (Approved 2026-12-24, after F4.) If the baseline abstains, removals are still evaluated and `instability_found` is reported, but the status is `UNTESTED` and both fractions are null. | New |
| P4-16 | (Approved 2026-12-24, after F4.) A challenge that would erase a known dependence, such as withdrawing an emitter chain with a shared hop, is refused and listed as not applicable. | New; applies restriction 4 |
| P4-17 | (Approved 2026-12-24, after F5.) `live.fragility` is excluded from the configuration hash, so run, incident and fact ids are the same with the analysis on or off. The artifact records the setting and budget. | New |
| P4-18 | (Approved 2026-12-24, after F5.) If the analysis fails, the diagnosis is still reported, with only the error type and an unknown stability. | New |
