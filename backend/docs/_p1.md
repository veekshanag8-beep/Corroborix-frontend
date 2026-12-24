# CORROBORIX_FINAL_SPEC.md
**Corroborix: Independence-Aware Root Cause Analysis. Consolidated Specification v1.0-freeze-candidate**
SHAASTRA 2027, Self-Healing Platform, Level 01 (Observe, Detect, Diagnose). Level 02 fields reserved.

Status: specification only. **Nothing in this document has been implemented, executed or empirically validated.** Every test cited here is a hand-calculated specification test unless the test catalogue says otherwise (none have been executed).

Claim classes used everywhere: **[P]** proven under stated assumptions; **[S]** defined by specification, requires implementation validation; **[H]** heuristic or empirical assumption; **[L]** known limitation.

---
## 1. Objective, scope, non-goals
**Objective.** Given one abnormal signal from a data platform, investigate read-only across logs, metrics, run metadata, configuration, change history, code and past incidents; identify what went wrong, where, why; report the causal chain, a grade, the evidence, **and how fragile the diagnosis is** (which independent origins carry it, whether it survives evidence removal or forgery), plus the read-only checks that would harden or falsify it. Output: one JSON approval package plus a human-readable view; stop at the human gate.

**Core innovation: Independence-Aware Fragility.** Support is counted in independent origins, not records. Positioning: *an investigator that tells you how fragile its own diagnosis is, and what to check to harden it.*

**In scope.** Five PDF responsibilities (observe/detect, investigate, diagnose, recommend [Level 02 fields reserved], approval package); nine failure domains through reusable templates; read-only tool gateway; masking; reasoning traces; evaluation harness.

**Non-goals.** No remediation, writes, restarts, redeploys or permission changes against any investigated system. No incident-specific logic, no expected-answer caches, no multi-agent framework, no graph database, no NetworkX, no external services outside the approved environment.

**Own-store writes are allowed.** Corroborix writes only to its own SQLite store, trace files and output directory. "Read-only" applies to every investigated system.

## 2. Architecture and component responsibilities
Plain sequential investigation loop with recorded loop-backs. Deterministic code decides all grades; the LLM only proposes (typed facts, hypotheses, narrative) and every proposal is validated by deterministic code.

| # | Component (package) | Responsibility |
|---|---|---|
| 1 | `gateway` | Read-only tool endpoints. Allowlisted verbs only. Logs every call. Blocks and logs writes |
| 2 | `ledger` | Append-only retrieval ledger, provenance, hashes, key store handle |
| 3 | `masking` | Secret and PII masking before any storage, LLM call or export |
| 4 | `collapse` | Duplicate-collapse contract (section 3.3) |
| 5 | `extract` | LLM-proposed typed facts with exact spans, deterministic validators |
| 6 | `triage` | Real-vs-false-alarm, alert grouping, domain, severity, first affected component |
| 7 | `topology` | Platform component dependency graph and timeline (not the evidence DIR graph) |
| 8 | `hypotheses` | Generation, immutable versions, counter-hypotheses, status |
| 9 | `obligations` | Template loader and obligation predicates (per cause domain plus generic fallback) |
| 10 | `independence` | Relations, materialisation, closure, bounds, certificates |
| 11 | `grading` | Item classes, components C/E/N/K/D, leader key, scenarios, f_grade, f_diag, verdict |
| 12 | `probes` | Verdict-sensitive read-only probe selection, adaptive loop |
| 13 | `package` | JSON approval package, HTML view, evidence links |
| 14 | `verify` | Independent verifier and security checks |
| 15 | `api`, `ui` | FastAPI, Jinja2 plus vanilla JS review UI, approval gate record |
| 16 | `eval` | Extraction gate, baselines, metrics, truth-separated scorer |
| 17 | `trace`, `config` | Step trace, audit log, configuration |

**Naming discipline.** *Topology* is the platform's component graph. *DIR graph* is the evidence derivation graph among Items. Never mix them.

## 3. Evidence layer
### 3.1 Ingestion and provenance
All retrievals pass through `gateway`. Every retrieval writes a ledger row: `retrieval_id` (content-derived: SHA256 of source_id, locator, raw_sha256), `seq`, `source_id`, `locator`, `tool`, `purpose` in {TRIAGE, DISCOVER, CONFIRM}, `raw_sha256`, `retrieved_at` (UTC), `read_only_verified` (must be true), `key_id`. For the initial bundle, `seq` is assigned after sorting by `retrieval_id` so ingestion order cannot change results [S]. Adaptive probes receive seq in probe order.

### 3.2 Masking
Masking runs before storage, LLM calls, traces and export. Patterns come from config (secrets, tokens, credentials, personal data classes) plus an entropy heuristic [H]. Placeholders are `[MASK:<class>]` with no per-secret ordinal or hash. Each record stores `masked_regions` (count).

### 3.3 Duplicate-collapse contract
**Fingerprints.** Normalisation: NFC, LF line endings, trailing-whitespace trim.
- `canon_hash` = SHA256 of normalised masked text. A text-equality fingerprint only; it is never event or origin identity.
- `raw_hmac` = HMAC-SHA256(K, normalised unmasked text), stored in the ledger only when `masked_regions > 0`, otherwise null. Never an Item field. Never exported.
- `record_key` = emitter-supplied stable record id, optional.
- `key_id` = random 64-bit id of K, unrelated to key bytes.

**Item identity (key-independent, order-independent).**
`item_id = SHA256(emitter_id || identity_token || canon_hash)`; `identity_token = record_key` if present, else `raw_sha256 || span.start || span.end` of the retrieval.
**Conflict sets** (correction F-2, section 15). Records sharing (emitter_id, record_key, canon_hash) are partitioned by (masked_regions, raw_hmac equality). If more than one block exists, `identity_token` for every member becomes `record_key || raw_sha256 || span.start || span.end` and `identity_conflict=true`. Partitioning uses only equality of HMAC values, which is key-independent, so ids do not change with key or ingestion order [S].

**Collapse rule.** Two records merge into one Item only if all hold:
1. `emitter_id` equal. Unknown emitter is `unknown:<retrieval_id>`, so it can only match within one retrieval.
2. Identity proof: byte-identical re-fetch (same source_id, locator, raw_sha256, same span offsets) **or** equal non-null `record_key`.
3. `canon_hash` equal, `masked_regions` equal, and if `masked_regions > 0`: `raw_hmac` equal under the same `key_id`.

Time proximity is never a collapse basis. Failing any condition: separate Items.

**Outcomes.** A collapse yields one Item with sorted `retrieval_ids`, `collapsed_count`, `collapse_basis` in {NONE, REFETCH_IDENTICAL, RECORD_KEY_EQUAL}. Every ledger row is kept with `collapsed_into_item_id`. Equal text from different emitters gives separate Items with relation U; text equality never creates I, DIR or D. Text containment sets `possible_copy` only. A re-fetch cannot become confirmation evidence (section 6.3).
Same emitter without proof: separate Items, relation U, `origin_root_id` equal, so I is forbidden. Mismatched `key_id`: no collapse, error logged, re-ingest under one key.

**Key policy.** 32-byte CSPRNG key per ledger (per run), in memory by default. Optional resume mode: keystore file mode 0600 in a run-private directory outside `output/` and the repository. Key and `raw_hmac` live until the package and verifier finish, then the key is destroyed and `raw_hmac` is nulled; only `raw_equal_verified` and `identity_conflict` remain. Rotation (new run, suspected exposure, resume without key): re-retrieve read-only, recompute HMACs, rerun collapse, mark old `key_id` revoked; results must be byte-identical [S]. Only the collapse module reads the key. The key never reaches model context, logs, traces or the package. Unmasked text is never persisted; zeroisation is best effort [L].

## 4. Typed extraction and validation
The LLM proposes Facts; deterministic validators accept or discard. Fact: `predicate` (from a registry), `args`, `polarity` in {asserts, denies}, exact `span` inside the Item span, `extractor_version`. Validators: predicate in registry, args typed, every string arg appears in or is derivable from the span, span inside item, temporal values parseable. Invalid facts are dropped and logged (no repair by guessing). Facts are `flip_eligible` only if polarity-bearing, valid, typed and spanned.
Special predicates: `symptom_observed(symptom_id)`; `absent(scope, window)` (valid support only with a matching absence-coverage record, section 8.1); `coverage(scope, window, complete)`; `precedes`-style temporal facts computed from event-time intervals (certain order only if `latest(a)+skew < earliest(b)`).
Extraction quality is measured offline by the extraction gate (section 12.1). Retrieved text is untrusted data: injection-like strings set `injection_suspected` on the Item and are never executed.

## 5. Observe and detect
`triage`: (a) real incident vs false alarm from metric-vs-baseline checks, repeated alerts and corroboration (config thresholds [H]); (b) alert grouping by shared component, time window and topology proximity; (c) failure domain (one of nine); (d) severity from a configured rubric over business-impact tags, SLA-breach flag and downstream spread count; (e) first affected component = earliest anomalous component in topology order with timing uncertainty. Missing metadata yields `unknown` with a reason, never a guess.

## 6. Hypotheses, versioning, obligations
### 6.1 Hypotheses
Generated per incident (domain templates plus generic counter-hypotheses). At least two active hypotheses are required, including one counter-hypothesis; otherwise `f_diag_status=UNTESTED` (C-3). Fields: `hypothesis_id`, `version`, `parent_version`, `domain`, `mechanism`, `predicted_symptoms` (fixed per version), `absence_claims`, `created_seq`, `content_hash`, `status` in {OPEN, SUPPORTED, REFUTED, AMBIGUOUS, SUPERSEDED}. Versions are immutable; edits create a new version. Grading is per version.

### 6.2 Evidence obligations (framework, PDF Rule 5)
One engine plus **declarative obligation templates** (YAML data): one per failure domain (nine) plus a generic fallback for unseen classes. Template content is cause-mechanism based (for example "a change preceding the symptom", "a failing component where the error originates", "exclusion of alternative mechanisms"), never error strings, table names or incident ids. Each obligation has: `id`, `critical` (true for mechanism and timing), fact patterns each flagged `role` in {corroborating, premise}, `requires_confirmation: bool`, and a satisfaction predicate that must be **monotone** (existence or count thresholds only; negation or uniqueness is rejected at load with `NON_MONOTONE_TEMPLATE`) [S]. Adding a class means adding one template file and registering its domain id; no agent code changes.

### 6.3 Discovery and confirmation
Discovery evidence must be retrieved after `created_seq` with purpose DISCOVER. Confirmation evidence requires **all** of the Item's retrievals to have purpose CONFIRM and seq greater than `created_seq`, and the Item must not be a seed or discovery item. A re-fetched Item therefore cannot confirm itself.

## 7. Independence model
### 7.1 Relations
Pairwise relation type in {D, I, U}; one type per unordered pair.
- **D (known dependent)**, with `form` in {SYM, DIR}.
 - SYM: symmetric, no retrieved shared ancestor (shared unknown cause). Not transitive.
 - DIR(child, parent, dep_kind): child derived from parent; dep_kind in {COPY, QUOTE, DERIVE, AGGREGATE}. Both endpoints must be retrieved Items. Acyclic. AGGREGATE has one edge per parent.
- **I (known independent)**: asserted only by named rules from provenance (disjoint emitter chains, no shared lineage, no ancestry); `basis` in {emitter_chain_disjoint, declared}; text equality is never a basis.
- **U (unknown)**: default. Never treated as independent anywhere.

**Materialised dependence** (computed at load): x and y are D if one is a DIR ancestor of the other, or they share a retrieved DIR ancestor. A common descendant does not make its parents dependent. A stored SYM edge on a materialised pair is dropped (logged). I is rejected on any materialised D pair, equal `origin_root_id`, or shared retrieved ancestor. Bounds use materialised D; removal uses the directional closure below. Both derive from the same relations [S].

### 7.2 Source groups
`origin_root_id`: roots use the declared (emitter_id, lineage_id); COPY and QUOTE children inherit the parent's; DERIVE and AGGREGATE children own (emitter_id, lineage_id). SYM never affects grouping. **A group is only a removal unit. It carries no independence meaning**; independence is counted only through I-cliques.

### 7.3 Removal closure
- `N_D(S)` = items outside S with a SYM relation to some member of S. One hop only.
- `DescClosure(X)` adds all transitive DIR descendants of any dep_kind. A child is removed when **any** parent is removed. Ancestors are never removed because a descendant failed.
- `Cl(S) = DescClosure(S ∪ N_D(S))`, applied once. Monotone in S [P]. No upward DIR edge ever removes a parent [P, by definition]. Sibling items are never added (that would be union-find and wrong for non-transitive D).
- `FlipCl(i)` = i plus transitive COPY and QUOTE descendants. DERIVE and AGGREGATE descendants are recomputed claims and are not flipped.

### 7.4 Bounds
For a vertex set V (for example S_h or S_{h,o}) over the materialised relation graph:
- **lower** = size of the largest pairwise-I clique in V. Witness: the clique. Sound: I edges are truly independent pairs [P, assuming assertions are correct [H]].
- **upper** = in exact mode the maximum D-independent set size; in fallback the size of a **D-clique cover**: a partition of V into parts in which every pair is D. A D-independent set contains at most one vertex per part, so alpha_D <= number of parts [P]. A proper colouring of the D graph is **not** a valid upper certificate (counterexample: three items, no D edges: chi=1 but alpha=3). Trivial fallback certificate: singleton parts, upper=|V|.
- Chain: lower <= N* <= alpha_D <= upper, where N* is the true maximum set of pairwise truly independent items, assuming asserted D and I are correct [P conditional on H].
- Exact search is bounded by `bounds.node_budget` with deterministic vertex order (by item_id). On exhaustion: fallback (greedy I-clique, greedy cover), `mode=FALLBACK`. The fallback lower bound is sound but **not monotone** in added vertices [P, L].
- A verifier re-checks every certificate (partition, pairwise D; clique, pairwise I) [S].

## 8. Grading
### 8.1 Item classes per (item, hypothesis version h)
Item-local from the Item's valid typed facts matched against h's template patterns:
- `S_h` (support): items with at least one valid fact matching a **corroborating** pattern. An `absent` fact counts only if an absence-coverage record in sigma matches its scope and window (existential gating, monotone).
- `P_h` (premise set) = `S_h` ∪ items with a fact matching a **premise** pattern: facts read by obligation predicates but carrying no corroboration weight (absence-coverage records `abs_cov`, the symptom-onset item in a timing obligation, and similar). `S_{h,o}` and `P_{h,o}` are the per-obligation parts.
- `X_h` (material contradiction): items with a valid typed fact denying a fact h requires, or a coverage-gap statement for an absence claim. An item may be in both S_h and X_h.
- `Ex(sigma)`: symptom-bearing items (`symptom_observed` facts), an attribute separate from the above.
`removal_eligible` is fixed by Item kind (config). `flip_eligible` as in section 4. Premise membership was added by consolidation finding F-1.

### 8.2 Components and base grade
Levels: INSUFFICIENT < LOW < MEDIUM < HIGH.
- **C** (corroboration): lambda = lower bound over S_h. C = INSUFFICIENT if lambda=0; LOW if c_low <= lambda < c_medium; MEDIUM if c_medium <= lambda < c_high; HIGH if lambda >= c_high. Constraint: 1 <= c_low <= c_medium <= c_high and **c_high >= 2**.
- **E** (obligations) = min over obligations o of e_o(P_{h,o}), e_o in {LOW, MEDIUM, HIGH}, template-defined, monotone. Default e_o: LOW if unsatisfied, else HIGH.
- **N** (contradiction cap) = HIGH if X_h empty, else MEDIUM.
- **K** (absence-coverage cap) = HIGH iff every absence claim of h has a matching positive `abs_cov` record, else MEDIUM.
- **D** (discovery/confirmation cap) = HIGH iff each confirmation-required obligation has at least one confirmation-eligible item in S_{h,o}, else MEDIUM.
- `G0(h,sigma) = min(C, E, N, K, D)`. N, K, D never go below MEDIUM. **No component reads symptoms.**
- Parameter profiles. Production default [H, uncalibrated]: (c_low, c_medium, c_high) = (1,2,3). Test profiles: TOY_A (1,1,2), TOY_B (1,2,3), TOY_C (1,2,2).

### 8.3 Leader selection (one key everywhere)
`key_L(h,sigma) = (G0(h,sigma), sym_coverage(h,sigma), -unexplained(h,sigma))`.
- `Sym_obs(sigma)` = symptoms asserted by at least one valid item and denied by none. `Disputed(sigma)` = asserted by one and denied by another; excluded from Sym_obs, from coverage and from unexplained, and flagged in the package [H on the exclusion policy].
- `sym_coverage(h) = |Sym_obs ∩ Pred(h)|`, `unexplained(h) = |Sym_obs \ Pred(h)|`, with `Pred(h)` = `predicted_symptoms`.
- Leader = the strict maximum of `key_L` over active hypotheses. Equal keys at the maximum mean **AMBIGUOUS**: verdict INSUFFICIENT plus a discriminating probe.
- The key never uses f_grade, so the original state and every scenario state use the same function and no recursion arises [P].
- For strictly greater G0, Grade is never lower: G0(a) > G0(b) implies Grade(a) >= Grade(b) [P]. G0 ties can invert Grade; the result lists `grade_inversion_rivals` (rivals with equal G0 and strictly higher Grade) [S].

### 8.4 Scenarios
- `REMOVE(S)`: delete Cl(S); roles re-derived item-locally; relations incident to removed items vanish; bounds recomputed.
- `FLIP(i)`: invert polarity of every flip-eligible fact in FlipCl(i); re-derive cls, Sigma(item), Sym_obs, Disputed, abs_cov, S_h, X_h. A flipped coverage fact becomes a coverage-gap statement (moves to X_h, lowers K and N). Nothing is deleted.
- Ordering: scenarios sorted by (kind, sorted target ids).
- Origin units for REMOVE: eligible Items; **DIR ancestors of the relevance set with eligibility waived** (an ancestor's failure is a single-origin event); source groups (not eligibility-gated) whose members intersect the relevance set or its ancestors.
- **R_grade(h)** = { REMOVE(S) : Cl(S) ∩ P_h != empty }, evaluated with **N pinned** to its value on sigma. No FLIP. Irrelevant units are recorded as `skipped_irrelevant` and never count as passes.
- **R_diag** = { REMOVE(S) : Cl(S) ∩ Rel != empty } ∪ { FLIP(i) : i flip_eligible, FlipCl(i) ∩ Rel != empty }, where Rel = ∪_h (P_h ∪ X_h) ∪ Ex(sigma). Ancestor waiver applies over Rel. Evaluated **unpinned** with full re-evaluation of every hypothesis.
- Why flips are excluded from R_grade: a flip of a support item is at least as damaging as its removal and adds a contradiction; pinned N cannot score it. Polarity robustness belongs to diagnostic fragility.
- Gating and multi-item obligations are why relevance uses P_h, not S_h (F-1).
- Pinned grade: `G0^pin(h, sigma\r) = min(C, E, K, D on sigma\r; N on sigma)`; non-increasing under removal [P, section 8.7]. Unpinned G0 is not monotone under removal because removing a contradiction raises N [P].

### 8.5 Grade fragility (selected hypothesis grade) : `f_grade_status`, `f_grade`
`f_grade_status(h)` precedence, first match:
1. **UNTESTED** if R_grade(h) is empty (unreachable when P_h is nonempty under the default universe; kept for degraded configs).
2. **FRAGILE** if any evaluated scenario leaves `G0^pin < MEDIUM` (reason `SCENARIO_FAILURE`), or lambda(S_h) < 2 (`INSUFFICIENT_INDEPENDENT_ORIGINS`), or some critical obligation o has lambda_o = lower bound over S_{h,o} < 2 (`CRITICAL_OBLIGATION_LACKS_WITNESS`).
3. **INCOMPLETE** if the scenario budget stopped before all R_grade(h) were evaluated (`BUDGET_EXHAUSTED`).
4. **ROBUST** otherwise.
`f_grade(h) = HIGH` iff ROBUST, else MEDIUM. `Grade(h) = min(G0(h), f_grade(h))`.
The independent-origin requirement uses I-cliques only: D and U pairs and same-group pairs never count. A single reliable source never reaches ROBUST (no reliability override). Fallback bounds can only make FRAGILE spurious, never ROBUST (sound underestimate) [P]; the result carries `approximate`.

### 8.6 Diagnostic fragility (leader stability) : `f_diag_status`, `f_diag`
`f_diag_status` precedence, first match:
1. **UNTESTED**: fewer than two active hypotheses (`NO_ALTERNATIVE_HYPOTHESIS`); baseline leader ambiguous (`BASELINE_AMBIGUOUS`); R_diag empty (`NO_RELEVANT_SCENARIOS`).
2. **UNSTABLE**: any evaluated scenario in which the leader differs from the baseline leader or is ambiguous (`LEADER_CHANGED` or `LEADER_AMBIGUOUS_UNDER_SCENARIO`). Found scenarios decide even if the budget later stops.
3. **INCOMPLETE**: budget stopped before all R_diag were evaluated, **or any evaluated state used fallback bounds** (`APPROXIMATE_BOUNDS`), because leader comparisons are not sound under non-monotone fallback [S].
4. **STABLE**: otherwise.
`f_diag = HIGH` iff STABLE, else MEDIUM. (This replaces the earlier boolean; true maps to HIGH.)

### 8.7 Final verdict equation
Let H_a be the active hypotheses and L the leader.
```
verdict_grade = INSUFFICIENT                                   if H_a is empty or L is AMBIGUOUS
verdict_grade = min( G0(L), f_grade(L), f_diag )               otherwise
```
with `f_grade(L)` from R_grade(L) (N pinned) and `f_diag` from R_diag (unpinned). Both caps take values in {MEDIUM, HIGH}, so the verdict is HIGH only when G0(L)=HIGH, f_grade_status(L)=ROBUST **and** f_diag_status=STABLE. The caps are not additive: a hypothesis that is fragile in both senses is capped at MEDIUM, not LOW. The package reports `base_grade=G0(L)`, `grade_after_grade_fragility=Grade(L)`, `verdict_grade` and `binding_terms` (which of the three terms equal the minimum). Truth table (hand-calculated, VERD-01..VERD-07): (HIGH,HIGH,HIGH)=HIGH; (HIGH,MEDIUM,HIGH)=MEDIUM; (HIGH,HIGH,MEDIUM)=MEDIUM; (HIGH,MEDIUM,MEDIUM)=MEDIUM; (MEDIUM,HIGH,HIGH)=MEDIUM; (LOW,HIGH,HIGH)=LOW; ambiguous leader = INSUFFICIENT.

### 8.8 Monotonicity theorem (CPE) and limits
**Non-harmful extension (NHE)** Delta over (sigma, h version), all required:
- H1 relations among old items unchanged;
- H2' Delta adds no SYM relation touching an old item and no DIR edge with a new parent and an old child (a new child of an old parent, and the sibling dependence it implies, is allowed);
- H3 grouping lineage-local: old items keep their group;
- H4' no Delta item is a material contradiction or coverage-gap for h; roles of old items may only promote (context to premise or support through existential gating), never demote;
- H5 bounds computed in **exact mode** in every state involved.
**Claim [P, conditional on the component definitions in 8.2]:** Grade(h, sigma ∪ Delta) >= Grade(h, sigma).
Proof sketch: C, E, K, D are monotone non-decreasing in S_h and P_h; N is constant; lambda and lambda_o are monotone (cliques persist under H1). Old scenarios keep a remainder that is a superset (H2', H3). New scenarios have remainders containing sigma's support: for new units inside Delta, Cl stays in Delta (H2'); a new descendant of an old ancestor leaves L's old items intact. Since N, K, D never fall below MEDIUM, F(sigma)=HIGH implies F(sigma ∪ Delta)=HIGH. If F(sigma)=MEDIUM the grade is at least min(G0', MEDIUM) >= Grade(sigma).
**Not claimed:** any monotonicity under added contradictions, new ancestry or relation changes; fallback mode; the verdict, the leader, or f_diag. G0 does not read symptoms, so symptom changes never affect CPE [P].
