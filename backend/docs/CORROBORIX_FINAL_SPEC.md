# CORROBORIX_FINAL_SPEC.md
**Corroborix: Independence-Aware Root Cause Analysis. Consolidated Specification v1.0-freeze-candidate**
SHAASTRA 2027, Self-Healing Platform, Level 01 (Observe, Detect, Diagnose). Level 02 fields reserved.

Status: specification only. **Documentation update: COMPLETE. B1 implementation: NOT AUTHORIZED. M2: NOT STARTED. Competition build-window/licence confirmation: PENDING.** **Nothing in this document has been implemented, executed or empirically validated.** Every test cited here is a hand-calculated specification test unless the test catalogue says otherwise (none have been executed).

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
**Fingerprints and encodings.** Normalisation: NFC, LF line endings, trailing-whitespace trim. Frozen encoders are `enc_bytes(b) = u32be(len(b)) || b`, `enc_text(s) = enc_bytes(UTF-8(s))`, and `enc_u64(v) = u64be(v)` for unsigned `v` in `[0, 2^64-1]`. Optional text uses an explicit presence marker: `enc_opt_text(None) = 0x00` and `enc_opt_text(s) = 0x01 || enc_text(s)` for non-empty `s`. Empty strings are forbidden for required and present values and never represent absence.

- `canon_hash` = SHA256 of normalised masked text. A text-equality fingerprint only; it is never event or origin identity.
- `raw_hmac` = HMAC-SHA256(K, normalised unmasked text), stored in the ledger only when `masked_regions > 0`, otherwise null. Never an Item field. Never exported.
- `record_key` = emitter-supplied stable record id, optional; exact non-empty emitter string, not trimmed or normalised.
- `key_id` = random unsigned 64-bit id of K, unrelated to key bytes. It is recovered as a logical unsigned value from SQLite signed-integer storage and encoded with `enc_u64`.

**Evidence identity and identity tokens.** The frozen evidence identity remains:
`evidence_item_id = SHA256(enc_text(emitter_id) || enc_bytes(identity_token) || enc_text(canon_hash))`, a 32-byte digest.
Identity tokens and schemes remain unchanged:
- `CONFLICT_F2` (verified conflict Items): `enc_text(record_key) || enc_text(raw_sha256_hex) || enc_u64(span_start) || enc_u64(span_end)`.
- `RECORD_KEY` (one-record-key non-conflict Items and UNKNOWN Items): `enc_text(record_key)`.
- `REFETCH` (keyless or multi-record-key non-conflict Items): `enc_text(raw_sha256_hex) || enc_u64(span_start) || enc_u64(span_end)`.
Token bytes do not contain `key_id`. UNKNOWN retains `RECORD_KEY`, no conflict-block ID, and no F-2 token.

**Conflict classification is run-scoped and precedes grouping.** Classification applies only within one `run_id` and only to records with non-null `record_key`. Records sharing `(run_id, emitter_id, record_key, canon_hash)` belong to one conflict group:
`conflict_group_id = SHA256(enc_text("corroborix.conflict_group.v1") || enc_text(run_id) || enc_text(emitter_id) || enc_text(record_key) || enc_text(canon_hash))`.
Conflict-group membership contains no mask, key ID, or HMAC and is not itself a conflict verdict. A block is identified within a group by:
`conflict_block_id = SHA256(enc_text("corroborix.conflict_block.v1") || enc_text(conflict_group_id_hex) || enc_u64(masked_regions) || [enc_u64(key_id) || enc_text(raw_hmac_hex) when masked_regions > 0])`.
When `masked_regions = 0`, the block preimage contains neither key ID nor HMAC; a zero-mask block cannot distinguish key IDs and is never evidence that different keys conflict. HMAC values are compared only between records with the same logical `key_id`; HMAC values from different key IDs are never compared.

Classification statuses:
- A group with one effective block is `NONE`.
- Multiple distinct mask counts establish distinct blocks. Under one logical key, multiple distinct blocks establish a verified conflict: every such block receives its persisted `conflict_block_id`, and its records are `VERIFIED` with `identity_conflict=true`.
- A mixed-key group whose key scopes each provide only one block and are not already distinct by mask is `UNKNOWN_INCOMPARABLE`. Different key IDs alone never establish `VERIFIED`. UNKNOWN records retain the conflict group, have no conflict-block ID, have `identity_conflict=false`, and record a redacted `KEY_ID_MISMATCH`.
- If one key has multiple verified blocks while another key has only one incomparable block, the verified blocks remain `VERIFIED` and the incomparable scope remains `UNKNOWN_INCOMPARABLE`; the statuses are not merge-compatible.

Conflict group/block identifiers are persisted according to the Item matrix: both null for `NONE`; group present and block null for UNKNOWN; both present for `VERIFIED`. Persisted block IDs survive finalization while `raw_hmac` is nulled. Missing or indeterminable HMAC for `masked_regions > 0` aborts the whole collapse before classification and writes a redacted `HMAC_UNAVAILABLE` operational event; occurrences remain preserved and retry is deterministic.

**Pairwise eligibility and grouping.** Candidate records are collapse-compatible only inside one run. Two records are eligible only if all applicable checks pass: conflict compatibility; equal `emitter_id`; equal `kind`; equal `origin_root_id`; equal `source_group_id`; equal `canon_hash`; equal `masked_regions`; equal logical `key_id` for every mask count, including zero (D-01/F-13); when `masked_regions > 0`, equal `raw_hmac` under that same logical key; and valid identity proof `RefetchProof OR KeyProof`. `RefetchProof(a,b)` holds iff `source_id`, `locator`, `raw_sha256`, `span_start`, and `span_end` are equal. `KeyProof(a,b)` holds iff both non-null `record_key` values are equal. `source_id` and `locator` are not general collapse-eligibility equalities. They are required to match only as components of `RefetchProof`. Equal non-null `record_key` supplies `KeyProof` without requiring equal `source_id` or `locator`.

Different logical `key_id` values never share an Item, at every `masked_regions` count and for every identity-token scheme, classification, and grouping phase, including REFETCH. Refetch proof is an identity-proof condition only; it is not an exception to key-ID equality. Every Item therefore has one group-wide `logical_key_id`, equal for all mapped members. No representative key ID is selected and no multi-key-ID set is stored.

Every emitted group must be pairwise eligible for every member pair. Transitive closure, connected components, and first-seen representatives are prohibited. `UNKNOWN_INCOMPARABLE` is both a classification and a grouping constraint: UNKNOWN records may group only within the same conflict group, with the same logical `key_id`, after same-key HMAC equality when masked, every base check, and valid identity proof. UNKNOWN alone establishes or erases no I, D, or U relation.

**Grouping phases, record keys, and tokens.** Phase 1 takes eligible refetch-equivalence groups; phase 2 groups remaining records by eligible record-key equivalence; phase 3 emits singletons. No first-seen representative is used. For `VERIFIED` Items the token is the F-2 composite under scheme `CONFLICT_F2`. For UNKNOWN, `|K| = 1`, scheme is `RECORD_KEY`, and token is `enc_text(record_key)`. For non-conflict Items: `|K| = 1` uses scheme `RECORD_KEY` with token `enc_text(record_key)`; `|K| = 0` or a multi-record-key refetch group uses scheme `REFETCH`, `record_key = NULL`, sorted distinct `record_keys`, and token `enc_text(raw_sha256_hex) || enc_u64(span_start) || enc_u64(span_end)`. In this specification a multi-key REFETCH Item means multiple emitter `record_key` values under one logical `key_id`, not multiple key IDs. `record_keys` is the sorted unique union of member record keys where applicable. Different F-2 tokens never share an Item; conflict and non-conflict records never share an Item.

**Collapse basis and outcomes.** `collapse_basis` is `REFETCH_IDENTICAL` for a phase-1 refetch group, `RECORD_KEY_EQUAL` for a phase-2 record-key group, and `NONE` for a singleton. Every occurrence/ledger row is kept and mapped to exactly one Item. Equal text from different emitters gives separate Items with relation U; text equality never creates I, DIR, or D. Text containment sets `possible_copy` only. A re-fetch cannot become confirmation evidence (section 6.3). Same emitter without identity proof gives separate Items with relation U; equal `origin_root_id` forbids I. A key-ID mismatch never collapses and records a redacted `KEY_ID_MISMATCH`.

**Item metadata aggregation.** No first-seen member value is selected. `masked_text` is the normalised masked text matching `canon_hash`; all members must have identical normalised masked text. `role_flags` is the sorted distinct union. `removal_eligible` is derived solely from `kinds[kind].removal_eligible` under the approved config, not OR/AND aggregated from members. `flip_eligible` is true iff every member independently satisfies section 4. `injection_suspected` and `possible_copy` are logical ORs. `event_time` is the exact common canonical event-time object iff all members agree, otherwise `NULL`; no hull, proximity, or inference is used. `span` is the common member span iff all agree, otherwise `NULL`. `retrieval_ids` is sorted and distinct. `collapsed_count` counts mapped occurrences. `identity_conflict` is true only for `VERIFIED`.

**Persisted Item identity and run scope.** Canonical `separation_scope` is:
`separation_scope = enc_text(identity_token_scheme) || enc_u64(logical_key_id) || enc_text(conflict_status) || enc_opt_text(conflict_group_id_hex) || enc_opt_text(conflict_block_id_hex) || enc_u64(masked_regions) || enc_text(kind) || enc_text(origin_root_id) || enc_text(source_group_id) || enc_refetch_proof_scope`.
`enc_refetch_proof_scope` is `0x00` when scheme is not REFETCH, and `0x01 || enc_text(source_id) || enc_text(locator)` when scheme is REFETCH, with source and locator non-empty. `conflict_group_id_hex` and `conflict_block_id_hex` are lowercase 64-character SHA-256 hex strings, present only as specified above. Required scope text is non-empty; optional conflict IDs use presence markers and empty strings never encode absence. `logical_key_id` is in `[0, 2^64-1]`; `masked_regions` is in `[0, 2^63-1]`. No collection is encoded in the scope; `record_keys` and `retrieval_ids` remain canonical aggregated Item fields.

Persisted Item identity is:
`item_id = lowercase_hex(SHA256(enc_text("corroborix.item_scope.v1") || enc_bytes(evidence_item_id) || enc_bytes(separation_scope)))`.
No key bytes, raw HMAC values, cross-key HMAC comparisons, random identifiers, insertion ordinals, first-seen suffixes, or direct `run_id` bytes enter this formula. Conflict group and block identifiers remain in the scope because they bind persisted Item identity to the approved classification and block identity.

`conflict_group_id` is run-scoped by its frozen formula, and `conflict_block_id` includes `conflict_group_id_hex`. The `run_id` is not directly encoded in persisted Item identity. Run-scoped conflict-group and conflict-block identifiers may make conflict Item IDs run-dependent. Cross-run equality of persisted Item IDs is not guaranteed for conflict Items. `UNKNOWN_INCOMPARABLE` Items include the run-scoped group ID and `VERIFIED` Items include both group and block IDs. `NONE` Items include neither; a `NONE` Item is cross-run deterministic when all its identity-bearing fields, including logical key ID and any required REFETCH proof scope, are unchanged. Item persistence remains keyed by `(run_id, item_id)`.

**Proof boundary and verifier key scope.** Equal `evidence_item_id` and equal `separation_scope` establish identity-scope compatibility only; they are necessary, not sufficient authorization to collapse. Every candidate pair must still pass conflict compatibility, all eligibility checks in this section, D-01 key-ID equality, same-key HMAC equality when masked, and `RefetchProof OR KeyProof`; grouping must follow the approved phase rules.

The independent verifier derives key-scope validity from every mapped occurrence, not only from the stored Item field. It must require one mapped group-wide logical `key_id`, confirm every mapped occurrence has that same key ID and that it equals the Item's persisted `logical_key_id`, and reject mixed-key Items or manipulated mappings even if the stored `item_id` and `separation_scope` appear syntactically valid.

**Key policy.** 32-byte CSPRNG key per ledger (per run), in memory by default. Optional resume mode: keystore file mode 0600 in a run-private directory outside `output/` and the repository. Only the approved collapse/key boundary reads key bytes; ledger ingestion, persistence, API, CLI, verifier, logs, and traces do not. B1 removes direct key-byte access from the ledger ingestion path; remaining keystore hardening is assigned to B5 and is not represented as closed. The key and `raw_hmac` live until the package and verifier finish. B1 exposes no production finalization or key-retirement path; internal finalization exists only for disposable fixture tests. The package-plus-verifier completion precondition is not database-enforced. After approved finalization, the run-scoped trigger nulls that run's masked-region `raw_hmac` values and sets the terminal flag; conflict status, conflict group/block identifiers, identity token/scheme, record keys, spans, retrieval IDs, counts, and `identity_conflict` remain. The retention or omission of `raw_equal_verified` remains pending owner decision D-08; no production finalization or key retirement is authorized. Unmasked text is never persisted; zeroisation is best effort [L]. Rotation to a different key uses a new run and read-only re-retrieval; persisted Item IDs and conflict block IDs are logically key-scoped and may change, as well as classification and membership. Rotation must never reopen or mutate an old run.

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

## 9. Adaptive investigation, probes, abstention
**Loop.** triage, hypotheses, evidence gathering (read-only tools), extraction, grading, then either probe or finish. Every loop-back is recorded with a reason. Stops when the verdict is HIGH with f_diag_status=STABLE, when no available probe can change the verdict, or when a budget is exhausted.
**Probe candidates** (read-only queries only): unsatisfied obligations; independent corroboration of load-bearing Items (a different emitter chain); discrimination of tied or top-two hypotheses; resolution of U relations (lineage lookups); coverage for absence claims.
**Probe score (verdict sensitivity).** For each candidate, simulate hypothetical outcomes {supports, contradicts, null-with-full-coverage} using `hypothetical=true` placeholder Items inside the same deterministic evaluation. Score = number of distinct verdict states reachable (leader, verdict_grade); tie-break by cost, then probe id. Hypothetical Items are never stored, exported or cited as evidence [S].
**Abstention.** If the leader is ambiguous, `verdict_grade=INSUFFICIENT`, or evidence is thin, the package states the missing obligations, the unresolved relations, and the ranked probes. A confident wrong answer is worse than an honest uncertain one.

## 10. Approval package
JSON (schema in the implementation plan) and a human view generated from the same object. One-screen summary first: what broke, where, why, grade, fragility (both f_grade_status and f_diag_status with reasons), what to check next; then expandable detail with evidence links to ledger spans. Required content: incident and triage result, hypotheses with versions, timeline, causal chain separating symptom from cause, evidence per claim (Item id, span, retrieval id), independence witnesses, scenarios evaluated and skipped, disputed symptoms, injection flags, masking summary, extraction-gate state for the extractor version, run mode (LIVE or REPLAY), usage totals, and reserved `remediation` (null, status `NOT_IN_LEVEL_01`). Gate: the human can APPROVE, REJECT or REQUEST_MORE_INVESTIGATION; the decision is stored in Corroborix's own store. The agent never marks anything applied. REQUEST_MORE creates a new linked run with the analyst note stored as untrusted data.

## 11. Security, privacy, read-only enforcement
- All investigated systems are accessed through `gateway` with an allowlist: HTTP GET/HEAD; SQL via read-only connections and a statement allowlist; object/file reads; git read commands. No shell. Any write-class call is blocked, logged as `WRITE_ATTEMPT_BLOCKED`, and the run continues. The deployment uses credentials that have no write permission (defence in depth) [S].
- Untrusted data: log lines, commit messages, tickets and source data are data. The LLM output is parsed only into typed schemas; the LLM cannot add tools, change config, or alter grades. A string that tries to redirect the agent is flagged (`injection_suspected`) and never obeyed; the flag detector is heuristic [H], the structural barrier is the defence [S].
- Masked text only is sent to the model; the model endpoint is inside the approved environment; no other outbound calls.
- Traces, logs, exports and UI pass through the export allowlist (no `raw_hmac`, no key, no unmasked text). When export is implemented, exported Item JSON includes explicit `run_id`; conflict-group IDs, conflict-block IDs, identity-token internals, and raw HMACs remain internal and are not added to the export allowlist. B1 adds no export feature and changes no allowlist.

## 12. Evaluation
### 12.1 Extraction gate (offline, per extractor version)
Unit: the incident bundle (cluster); facts nested in items nested in bundles. Minima: >=20 bundles, >=100 adjudicated facts, >=30 items, every one of the nine domains in >=1 bundle, max bundle share <=0.20; unresolved adjudications count as incorrect. Estimator: ratio p_hat = sum(correct)/sum(facts).
- **W**: Wilson lower bound on n_eff = n/DEFF, DEFF = 1 + (m_bar - 1) * rho_used, rho_used = max(rho_hat, 0.05) [H], one-sided z = 1.645.
- **B**: percentile cluster bootstrap over bundles, 10,000 resamples, fixed seed. Statuses: VALID, UNCOMPUTABLE, DEGENERATE_P1 (all facts correct; excluded benignly), DEGENERATE_OTHER (zero between-bundle variance with p_hat < 1).
- V = set of VALID bounds. **State precedence (first match):** (1) minima unmet: INSUFFICIENT_SAMPLE (bounds null); (2) V empty: UNSTABLE; (3) every bound in V < 0.90: FAIL; (4) every bound in V >= 0.90: PASS if V={W,B}, PASS with qualification `bootstrap_excluded_p1` if V={W} and B is DEGENERATE_P1, else UNSTABLE; (5) otherwise (one bound >= 0.90, one < 0.90): UNSTABLE. The partition is exclusive and exhaustive [P by construction]. `disagreement=|W-B|` is diagnostic only.
- Claims allowed: "on this adjudicated sample, the estimated lower bound on fact precision is >= 0.90 under a working correlation model." The gate offers **no formal coverage guarantee**: rho_hat comes from ~20 clusters; the percentile bootstrap undercovers with few clusters; min(W,B) has coverage at least that of the better bound **if** that bound's coverage held, which is not established [P for the inequality, H for application]. With p_hat=1 and one-sided z=1.645, a worst-case (fully correlated) bound needs >=25 bundles (20/(20+2.706)=0.881 for 20 bundles); 20 is kept as an operating minimum, not a guarantee [P arithmetic, H policy]. Recall is reported separately on a gold-labelled sample. Per-cell (evidence type, domain, format) results are informational; a cell with fewer than 10 facts is INSUFFICIENT_SAMPLE.

### 12.2 Benchmark and baselines
- Frozen test incidents authored independently of the implementers where possible (otherwise authored before implementation, hashed and frozen, and labelled self-authored), covering all nine domains, plus incidents with misleading, contradictory, duplicated and injected evidence. Development incidents are never used for the frozen set.
- Truth is stored outside the agent's runtime (separate directory not mounted in the agent container); a separate scorer process compares packages to truth.
- Baselines use the same model, data, tools and budget: B0 single-pass LLM RCA; B1 tool-using LLM agent with count-based confidence; B2 Corroborix without independence analysis (ablation: record counts replace I-cliques); B3 Corroborix without fragility caps.
- Metrics: root-cause component and mechanism accuracy (top-1, top-3); grade calibration (accuracy per verdict grade, Brier score); false-high rate (HIGH verdict and wrong); abstention precision; forgery response (fraction of forged-evidence variants whose verdict or fragility changes in the directionally correct way); extraction precision and recall; run-to-run stability; cost (tokens, tool calls, wall-clock against the 15-minute budget). Intervals are cluster-bootstrapped by incident; no result is presented before it has been run.
- Metamorphic forging suite: operators REMOVE, FLIP, DUPLICATE, ADD_CONTRADICTION, ADD_COPY_OF_EXISTING, REORDER. Checks are directional invariants (never "the verdict equals X"): adding a copy never raises the lower bound; reordering changes nothing.

## 13. Demo workflow, reproducibility, budgets
**Forge a Corroboration.** (1) Run on a bundle and show the package. (2) A judge edits or removes evidence in a **scratch copy** of the bundle (the original is never modified). (3) Corroborix re-runs from scratch; it receives no information about which field changed. (4) A post-hoc compare view diffs the two packages (grade, independence witnesses, fragility, probes). No verdict cache is used in LIVE mode.
**Reproducibility.** Pinned model id and version, temperature 0, seed where supported, prompts versioned and hashed, config snapshot hash, locked dependencies, container image digest, run manifest. Two levels: the deterministic core (typed facts to verdict) is byte-reproducible; LLM stages are best-effort in LIVE mode and exactly replayed in REPLAY mode (recorded LLM calls keyed by prompt hash; the package states `run_mode`). REPLAY is never presented as a fresh run.
**Budgets.** Default per incident: 15 minutes wall clock, token and tool-call caps, `scenarios.max_evaluated`, `bounds.node_budget`; all declared in config and totals auto-written to the usage declaration [H defaults].

## 14. Mathematical consistency audit
Classes: P proven under stated assumptions; S defined by spec, needs implementation validation; H heuristic or empirical; L known limitation.
| ID | Claim | Class | Basis / note |
|---|---|---|---|
| A-01 | lower <= N* <= alpha_D <= upper | P (conditional) | Holds if asserted D and I are correct; that correctness is H/L |
| A-02 | D-clique cover bounds alpha_D | P | One vertex per part |
| A-03 | Colouring the D graph is not a valid upper certificate | P | 3 items, no D edges: chi=1, alpha=3 |
| A-04 | Exact search completes within budget or flags fallback | S | |
| A-05 | Fallback bounds sound, fallback lower not monotone | P / L | Greedy order dependence |
| A-06 | One relation type per pair; I rejected on materialised D, same root, shared ancestor | S | Load validator |
| A-07 | SYM is not transitive; materialisation covers DIR only | P by definition / S | |
| A-08 | Common descendant does not make parents D | S | |
| A-09 | Cl monotone in S | P | Union and closure are monotone |
| A-10 | No DIR edge removes a parent | P by definition | A parent can still be removed through an unrelated SYM neighbour of a group member; that is not upward DIR |
| A-11 | Pairwise I does not imply survival of a single removal | P | c SYM to a and b, a-b I: Cl(c) removes both. Hence scenarios are needed in addition to witnesses |
| A-12 | Group counts carry no independence meaning | S | Groups are removal units only |
| A-13 | Ancestor waiver is necessary | P | DEP-08: removing p kills both siblings, REMOVE(x), REMOVE(y) pass |
| A-14 | Critical witness needed for U siblings | P | DEP-09: removals pass but lambda_o=1 |
| A-15 | Components C, E, K, D monotone in support; N constant under NHE | P (given definitions) | E requires monotone templates (S) |
| A-16 | G0^pin non-increasing under removal | P (exact mode) | |
| A-17 | Unpinned G0 not monotone under removal | P | MON-09 |
| A-18 | R_grade universe complete for single-origin failures relevant to P_h | S | Property test SCN-11 |
| A-19 | Relevance must use P_h, not S_h | P | Counterexample SCN-09, SCN-10 (finding F-1) |
| A-20 | Joint failure of independent origins is not tested | L | Single-failure model |
| A-21 | SYM neighbourhood is one hop; eligible SYM-hub items are over-conservative | L | Conservative direction |
| A-22 | G0 reads no symptoms, so CPE is unaffected by symptom items | P | Definition |
| A-23 | Coverage-only (symptom) evidence can change the leader | P | COV-01 |
| A-24 | Disputed-symptom exclusion policy | H | Alternative: denial wins |
| A-25 | key_L is F-free in all states; no recursion | P | |
| A-26 | Strictly greater G0 never gives lower Grade | P | G0 ties can invert (flagged) |
| A-27 | Ties give AMBIGUOUS, verdict INSUFFICIENT | S | |
| A-28 | f_diag compares leaders across unpinned states, may flag artefacts of non-monotone G0 | L | Conservative |
| A-29 | CPE under H1 to H5 | P (conditional) | Not in fallback mode (L) |
| A-30 | No monotonicity of verdict, leader, f_diag, or under relation changes | L | Stated non-claims |
| A-31 | Gate states exclusive and exhaustive | P by construction | |
| A-32 | Gate bounds have no formal coverage | L | |
| A-33 | min of two bounds covers at least as well as the better one | P (inequality) / H (use) | |
| A-34 | Evidence identities and tokens are independent of key bytes and ingestion order; key-scoped persisted Item IDs and run-scoped conflict identities follow section 3.3 and D-30/D-31 | S | Finding F-2 correction and identity amendment |
| A-35 | Collapse only on proven identity; text equality cannot raise lower bound | P given I-rules | |
| A-36 | raw_hmac confidentiality depends on key secrecy; low-entropy secrets | H / L | Key destroyed at finalisation |
| A-37 | Zeroisation of unmasked text | L | |
| A-38 | Verdict equation | S | Section 8.7 |
| A-39 | Leader-based f_diag unsound under fallback bounds | S | Rule: INCOMPLETE |

## 15. Consolidation findings (concrete corrections only)
- **F-1 (scenario-universe hole).** Smallest counterexample: mechanism items a, b (I), commits c1, c2 (I) and one symptom-onset item s needed by the timing obligation (premise only). With relevance defined by support S_h, REMOVE(s) is never generated: all tested removals pass, so ROBUST and HIGH, although one log carries timing. Correction: relevance and scenario generation use P_h (support plus premise items), C and the witnesses stay on S_h. Same fix covers `abs_cov` gating of absence support (SCN-10).
- **F-2 (key-dependent/order-dependent id).** The earlier `conflict_ordinal` ordered conflicting records and would vary with HMAC key material or ingestion order. Correction: conflict classification uses the run-scoped, domain-separated conflict-group and block identifiers in section 3.3; verified conflict Items use the frozen `CONFLICT_F2` token `record_key || raw_sha256 || span.start || span.end`, while UNKNOWN uses `RECORD_KEY` with no block or F-2 token. Persisted Item identity is the domain-separated key-scoped digest in section 3.3, not the former raw formula alone. Ingestion-order independence remains required; cross-run equality is not claimed for conflict Items whose run-scoped group/block identifiers differ.
- **Clarifications (not contradictions):** C-1 rename `f_status` to `f_grade_status` and make `f_diag` a level; C-2 ROBUST requires lambda(S_h) >= 2 and critical lambda_o >= 2 (replaces any group count); C-3 fewer than two hypotheses gives f_diag UNTESTED; C-4 any fallback evaluation gives f_diag INCOMPLETE; C-5 default e_o is two-level; C-6 leader term named `sym_coverage` and absence records `abs_cov` to separate the two uses of "coverage".
