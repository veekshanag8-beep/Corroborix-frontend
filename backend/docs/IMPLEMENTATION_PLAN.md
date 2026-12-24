# IMPLEMENTATION_PLAN.md
Corroborix Level 01 build plan. Specification: CORROBORIX_FINAL_SPEC.md. Tests: CORROBORIX_TEST_CATALOG.md. **Nothing below is implemented or tested.** Hackathon build-window rules and dates are "to be confirmed" in the problem statement; milestone M0 confirms them before any code is written. **B1 implementation is NOT AUTHORIZED and M2 is NOT STARTED.** This document records the B1 specification baseline; documentation inclusion does not authorize implementation.

## 1. Stack and dependencies
Python 3.11+, Pydantic v2, SQLite (stdlib `sqlite3`), FastAPI (+ uvicorn), Jinja2 with vanilla JS, pytest, Docker Compose.
Additional dependencies, each justified:
| Dependency | Why | Alternative rejected |
|---|---|---|
| PyYAML | Obligation templates and config as data files | JSON (poor for human-edited templates) |
| hypothesis (dev only) | Property tests: CPE generator, universe completeness, bounds vs brute force | Hand-rolled generators |
| LLM provider SDK (declared in usage declaration) | Typed fact and hypothesis proposals | None possible |
| ruff, mypy (dev only, optional) | Static checks | Skip |
Not used: NetworkX, pandas, numpy (bootstrap uses stdlib `random.Random(seed)`), message queues, extra databases, multi-agent frameworks.

## 2. Package structure
```
corroborix/
  config/        loader.py, schema.py            # YAML to Pydantic; config hash
  schemas/       item.py fact.py relation.py bounds.py grade.py fragility.py
                 hypothesis.py ledger.py gate.py package.py enums.py
  gateway/       tools.py allowlist.py readonly.py   # only way to touch investigated systems
  ledger/        ledger.py keystore.py
  masking/       masker.py patterns.py
  collapse/      collapse.py identity.py
  extract/       extractor.py validators.py registry.py
  triage/        detect.py group.py severity.py
  topology/      graph.py timeline.py
  hypotheses/    generator.py versions.py
  obligations/   loader.py predicates.py templates/*.yaml   # nine domains + generic.yaml
  independence/  relations.py materialise.py closure.py bounds.py verifier.py
  grading/       classes.py components.py leader.py scenarios.py
                 grade_fragility.py diag_fragility.py verdict.py
  probes/        candidates.py scoring.py loop.py
  package/       build.py render_html.py export_allowlist.py
  verify/        verifier.py security_checks.py
  api/           app.py routes.py                 # FastAPI
  ui/            templates/ static/               # Jinja2 + vanilla JS
  eval/          gate.py baselines.py metrics.py scorer.py forge.py
  trace/         trace.py audit.py
  llm/           client.py replay.py
  cli.py         # python -m corroborix.cli analyze <bundle>
tests/ (section 8)   docker/   docs/   Makefile   docker-compose.yml   README.md
```

## 3. Data models (Pydantic v2, `extra="forbid"`, frozen, lists sorted by id)
Enums: `Level {INSUFFICIENT, LOW, MEDIUM, HIGH}`; `RelType {D, I, U}`; `DForm {SYM, DIR}`; `DepKind {COPY, QUOTE, DERIVE, AGGREGATE}`; `Polarity {ASSERTS, DENIES}`; `Purpose {TRIAGE, DISCOVER, CONFIRM}`; `FGradeStatus {ROBUST, FRAGILE, UNTESTED, INCOMPLETE}`; `FDiagStatus {STABLE, UNSTABLE, UNTESTED, INCOMPLETE}`; `ScenarioKind {REMOVE_ITEM, REMOVE_GROUP, FLIP_ITEM}`; `GateState {PASS, FAIL, INSUFFICIENT_SAMPLE, UNSTABLE}`; `ConflictStatus {NONE, UNKNOWN_INCOMPARABLE, VERIFIED}`; `IdentityTokenScheme {RECORD_KEY, REFETCH, CONFLICT_F2}`.
| Model | Required fields (type) | Optional / notes |
|---|---|---|
| Item | `run_id` str; `item_id` str(64 hex); kind enum; `emitter_id` str; `origin_root_id` str; `source_group_id` str; `canon_hash` str(64 hex); `masked_text` str; `retrieval_ids` list[str] min 1; `span` or null; `role_flags`; `removal_eligible` bool; `flip_eligible` bool; `masked_regions` int >=0; `collapse_basis` enum; `conflict_status` enum; `logical_key_id` unsigned 64-bit; `identity_token_scheme` enum; `record_key` str or null; `record_keys` list[str]; `identity_conflict` bool; `injection_suspected` bool; `possible_copy` bool; `collapsed_count` int >=1 | `conflict_group_id_hex` nullable present for UNKNOWN/VERIFIED; `conflict_block_id_hex` nullable present only for VERIFIED; `record_key` null for REFETCH; `record_keys`, `retrieval_ids` sorted unique; `event_time {earliest, latest, skew_bound_s}` (None = unknown, never guessed). No `raw_hmac`; no caller-asserted collapse fields; `raw_equal_verified` status pending D-08. |
| RecordOccurrence | `run_id`; `record_occurrence_id`; `retrieval_id`; `source_id`; `locator`; `emitter_id`; kind; `origin_root_id`; `source_group_id`; `canon_hash`; normalised masked text; `masked_regions`; `raw_sha256`; `span_start`; `span_end`; `record_key` nullable; `logical_key_id` u64 | `raw_hmac` only when `masked_regions > 0`, ledger-only; append-only. |
| RecordClassification | `run_id`; `record_occurrence_id`; `conflict_status`; `conflict_group_id_hex` nullable; `conflict_block_id_hex` nullable; `identity_conflict` bool | One classification per occurrence; status-specific nullability. |
| Fact | fact_id; item_id; predicate; args dict; polarity; span (inside item); extractor_version | validated bool; adjudication (gate datasets only) |
| Relation | type; for SYM: a<b; for DIR: child_id, parent_id, dep_kind; basis enum; rule_id; evidence_refs (required for D and I) | Validation per spec 7.1 |
| BoundsResult | vertex_ids; lower int; upper int; mode {EXACT,FALLBACK}; lower_witness list; upper_cover list[list[str]]; alpha_witness list (exact); search_complete bool; nodes_expanded; node_budget | invariants: 0<=lower<=upper<=|V|; certificates verified |
| GradeResult | hypothesis_id; version; components {C,E,N,K,D, E_by_obligation}; g0; f_grade; grade; binding_components | f_grade, f_grade_status and reason live in FragilityResult |
| FragilityResult | r_grade list[ScenarioRef]; r_diag list[ScenarioRef]; skipped_irrelevant list; f_grade_status; f_grade (MEDIUM or HIGH); f_grade_reason; f_diag_status; f_diag (MEDIUM or HIGH); f_diag_reason; independence_witness {obligation_id: {lambda_o, clique}}; load_bearing_item_ids; load_bearing_group_ids; disputed_symptoms; approximate bool; probes | grade-fragility and diagnostic-fragility fields never share a name |
| VerdictResult | leader_id; ambiguous bool; base_grade; grade_after_grade_fragility; verdict_grade; binding_terms; grade_inversion_rivals | verdict_grade = INSUFFICIENT if ambiguous |
| Hypothesis | hypothesis_id; version; parent_version; domain; mechanism; predicted_symptoms list; absence_claims list; created_seq; content_hash; status; seed_item_ids; discovery_item_ids; confirmation_item_ids | Immutable; edits create versions |
| ExtractionGateResult | state; precedence_step; n_facts; n_items; n_bundles; p_hat; rho_hat; rho_used; deff; n_eff; wilson_lb; bootstrap_lb; bound_status {wilson, bootstrap}; qualifications; disagreement; worst_case_wilson_lb; max_bundle_share; cells; recall_sample; reasons; claim_scope | INSUFFICIENT_SAMPLE implies null bounds; PASS implies wilson_lb>=0.90 and (bootstrap_lb>=0.90 or qualification bootstrap_excluded_p1) |
| RetrievalLedger row | `run_id`; `retrieval_id`; `seq`; `source_id`; `locator`; `tool`; `purpose`; `raw_sha256`; `retrieved_at`; `read_only_verified`; logical `key_id`; records list | record occurrence: `record_occurrence_id`, span, `canon_hash`, normalised masked text, `masked_regions`, `raw_hmac` (export never; nullable, masked records only), `record_key`, `logical_key_id`; mapping to Item is via `occurrence_item_map`, not a mutable record field |

## 4. Interfaces and function contracts (signatures and obligations; no code)
- `gateway.call(tool, args, purpose) -> RetrievalRef`. Pre: tool in allowlist and verb read-only. Post: ledger row written. Write-class call: raises `WriteBlocked`, logs `WRITE_ATTEMPT_BLOCKED`.
- `masking.mask(text) -> (masked_text, masked_regions)`; deterministic.
- `collapse.run(records, run_id) -> CollapseResult(items, classifications, mappings)` performs no database writes. It validates every emitted group pairwise, applies conflict classification before grouping and the frozen token/identity rules, uses no first-seen representative, and returns the complete result for one-transaction persistence.
- `verify.identity(run_id)` independently recomputes mapping coverage, member-derived fields, generated tokens, persisted IDs, conflict compatibility, and key consistency. It checks every mapped occurrence's stored logical `key_id` against the Item's group-wide `logical_key_id` and rejects mixed-key Items or manipulated mappings even when stored Item ID/scope fields are syntactically valid. Composite foreign keys alone are not accepted as proof of this semantic invariant.
- `extract.propose(item, registry) -> list[Fact]`; invalid facts dropped, not repaired.
- `independence.build_relations(items, lineage) -> RelationSet` (validates, materialises); `closure.Cl(S, relations)`; `closure.FlipCl(i)`; `bounds.compute(V, relations, budget) -> BoundsResult`; `verifier.check(BoundsResult, relations) -> bool`.
- `grading.classify(item, h) -> {support, premise, contradict, context}` item-local (absence gating existential).
- `grading.base_grade(h, sigma) -> GradeResult`; `grading.leader(H, sigma) -> (leader|AMBIGUOUS)`.
- `scenarios.generate_grade(h, sigma) -> list[Scenario]` and `scenarios.generate_diag(H, sigma)`; deterministic order.
- `grade_fragility.evaluate(h, sigma, budget) -> (f_grade_status, f_grade, reason)`; `diag_fragility.evaluate(H, sigma, budget)`.
- `verdict.final(H, sigma) -> VerdictResult` implements spec 8.7 and nothing else.
- `probes.rank(sigma, H) -> list[Probe]`; hypothetical items exist only in memory.
- `package.build(run) -> (json, html)`; passes through `export_allowlist`.

## 5. Processing sequence
1. Create run, load config, snapshot hash. 2. Gateway ingests bundle (read-only), ledger rows, seq by sorted retrieval_id. 3. Mask. 4. Collapse to Items. 5. Extract and validate facts. 6. Triage: real vs false alarm, grouping, domain, severity, first affected component. 7. Topology and timeline. 8. Build relations (rules for I and D, materialise, validate). 9. Generate hypotheses (>=2 incl. counter-hypothesis), load obligation templates. 10. Gather evidence per obligation (purpose-tagged retrievals), re-extract. 11. Classify items, compute bounds, G0 per hypothesis, leader. 12. Generate and evaluate R_grade and R_diag within budget; f_grade, f_diag; verdict. 13. If verdict can still change and budget remains: rank probes, retrieve, loop back (recorded). 14. Verifier and security checks. 15. Build JSON and HTML package. 16. Stop at the human gate; record APPROVE, REJECT or REQUEST_MORE.

## 6. Database (SQLite, one file per run plus a shared approvals table)
**B1 new-format evidence schema (no migration of legacy data).** `schema_meta`; `runs(run_id PK, bundle_hash, config_hash, mode, status, started_at, ended_at, collapsed_at NULL, raw_hmac_finalized INTEGER NOT NULL DEFAULT 0)`; `retrieval_occurrences((run_id, retrieval_id) PK, seq, source_id, locator, tool, purpose, raw_sha256, retrieved_at, read_only_verified, key_id)`; `record_occurrences((run_id, record_occurrence_id) PK, (run_id, retrieval_id) FK, seq, source_id, locator, emitter_id, kind, origin_root_id, source_group_id, span_start, span_end, canon_hash, masked_text, masked_regions, raw_hmac NULL, record_key NULL, raw_sha256, logical_key_id)`; `record_classifications((run_id, record_occurrence_id) PK/FK, conflict_status, conflict_group_id_hex NULL, conflict_block_id_hex NULL, identity_conflict)`; `items((run_id, item_id) PK, kind, emitter_id, origin_root_id, source_group_id, canon_hash, masked_text, event_earliest, event_latest, skew_bound_s, removal_eligible, flip_eligible, collapse_basis, conflict_status, conflict_group_id_hex NULL, conflict_block_id_hex NULL, identity_token_scheme, logical_key_id, record_key NULL, record_keys_json, retrieval_ids_json, identity_conflict, masked_regions, injection_suspected, possible_copy, collapsed_count)`; `occurrence_item_map((run_id, record_occurrence_id) PK/FK, (run_id, item_id) FK)`; `operational_errors`. Composite primary/foreign keys are run-scoped; `record_keys_json` and `retrieval_ids_json` are canonical sorted unique arrays. `key_id`/`logical_key_id` use lossless signed-INTEGER storage and logical unsigned-u64 recovery and encoding. Keyless `NONE`/REFETCH Items require `record_key IS NULL`, scheme `REFETCH`, and `collapse_basis` in (`NONE`, `REFETCH_IDENTICAL`) for the keyless branch. Triggers enforce canonicality, one classification and one mapping per occurrence, immutable collapse outputs, write-once `collapsed_at`, legal `OPEN -> COLLAPSED -> FINALIZED` transitions, and terminal finalization; finalization sets `raw_hmac_finalized=1` and an AFTER trigger nulls that run's masked-region `raw_hmac` values. The package-plus-verifier completion precondition is external and cannot be proven by SQLite; direct SQL can bypass it, and B1 exposes no production finalization caller (fixture-only internal primitive). Every occurrence remains preserved and mapped to exactly one Item.
**Later-milestone tables (composite run scoping where applicable when implemented).** `facts(fact_id PK, item_id FK, predicate, args_json, polarity, span_start, span_end, extractor_version, validated)`; `relations(rel_id PK, run_id FK, type, form, a_or_child, b_or_parent, dep_kind, basis, rule_id, evidence_refs_json)`; `hypotheses(hypothesis_id, version, PK(hypothesis_id,version), run_id FK, parent_version, domain, mechanism, predicted_symptoms_json, absence_claims_json, created_seq, content_hash, status)`; `hyp_items(hypothesis_id, version, item_id FK, cls, obligation_ids_json, confirmation_eligible)`; `bounds_results(bounds_id PK, run_id FK, vertex_set_hash, lower, upper, mode, witness_json, cover_json, nodes)`; `scenarios(scenario_id PK, run_id FK, list {GRADE,DIAG}, kind, targets_json, closure_json, flipped_json, eligibility_waived)`; `scenario_results(scenario_id FK, hypothesis_id, version, g0, g0_pinned, leader, ambiguous, approximate)`; `grades(run_id, hypothesis_id, version, c,e,n,k,d,g0,f_grade,f_grade_status,f_grade_reason,grade)`; `fragility(run_id, f_diag_status, f_diag, f_diag_reason, approximate, disputed_json)`; `verdicts(run_id PK, leader_id, ambiguous, base_grade, verdict_grade, binding_json)`; `probes(probe_id, run_id FK, candidate_json, score, status)`; `trace_events(event_id PK, run_id FK, seq, type, payload_json)` (masked); `packages(package_id PK, run_id FK, json, html, sha256)`; `approvals(approval_id PK, package_id FK, decision, note, decided_at)`. Evaluation uses a separate DB: `gate_runs`, `adjudications`, `baseline_runs`. The key store is never a table.

## 7. Configuration (`corroborix.yaml`, validated by Pydantic; hash recorded in every package)
```
run:        {mode: LIVE|REPLAY, wall_clock_s: 900, max_tokens, max_tool_calls, seed}
model:      {provider, model_id, version, temperature: 0, prompt_dir, prompt_hashes}
grading:    {profile: {c_low, c_medium, c_high}, max_hypotheses, scenarios: {max_evaluated}}
bounds:     {node_budget}
kinds:      {<kind>: {removal_eligible: bool}}
predicates: {registry_file, polarity_bearing: [...], symptom_predicates: [...]}
obligations:{template_dir, generic_fallback: generic.yaml, domains: [nine ids]}
triage:     {severity_rubric, false_alarm_thresholds, grouping_window_s}
masking:    {patterns_file, entropy_threshold}
gateway:    {allowlist_verbs, sources: {...}, credentials_ref}
keystore:   {mode: MEMORY|FILE, path}
gate:       {z: 1.645, rho_floor: 0.05, bootstrap_B: 10000, seed, minima: {bundles:20, facts:100, items:30, max_share:0.20}}
output:     {dir, export_allowlist}
```
`kinds.<kind>.removal_eligible` is the sole derivation of Item `removal_eligible`; `flip_eligible` is evaluated independently for every member under specification section 4 and is true on an Item only when every member qualifies. Neither is a generic OR/AND aggregate of caller-supplied member flags. `raw_equal_verified` retention/omission remains pending owner decision D-08.

## 8. Logging, audit, errors
Trace events (JSONL plus table, always masked): `LLM_CALL`, `TOOL_CALL`, `WRITE_ATTEMPT_BLOCKED`, `INJECTION_FLAG`, `FACT_ACCEPTED`, `FACT_DROPPED`, `RELATION_ASSERTED`, `RELATION_DROPPED`, `HYPOTHESIS_OPENED|VERSIONED|CLOSED`, `LOOP_BACK`, `SCENARIO_EVALUATED|SKIPPED`, `BOUNDS_FALLBACK`, `KEY_ROTATED` (key_ids only), `RUN_STATE`, `HMAC_UNAVAILABLE` (redacted), `KEY_ID_MISMATCH` (redacted). `HMAC_UNAVAILABLE` aborts collapse before classification and records only run/occurrence identifiers and counts; `KEY_ID_MISMATCH` records no key bytes, raw HMAC values, or cross-key comparison. Exported reasoning trace = tools called, evidence returned (references), hypotheses opened and closed. Usage totals (model, version, tokens, tool calls, wall-clock) are accumulated automatically.
Run states: COMPLETED, COMPLETED_DEGRADED (an adapter failed), ABSTAINED (verdict INSUFFICIENT), BUDGET_EXHAUSTED, FAILED_INGEST, FAILED_SCHEMA, ABORTED_SECURITY (verifier failure). Every state still produces a package or an explicit failure record; no silent drops. LLM output that fails the schema is retried at most twice, then ignored.

## 9. Test layout and setup
```
tests/
  unit/        independence/ grading/ collapse/ masking/ gate/ templates/
  property/    cpe_monotonicity, universe_completeness, bounds_vs_bruteforce
  metamorphic/ reorder, duplicate, relation_change
  security/    readonly_canary, injection, masking_scan, export_scan
  spec/        one module per catalog group (MON, DIAG, VERD, BND, SCN, DEP, COV, GATE, COL, DET)
  fixtures/    hand-built fixtures named by catalog id
  e2e/         bundle -> package, forge demo
```
One-command setup: `docker compose up --build` builds the image, starts API and UI, and runs the self-check; `docker compose run corroborix analyze /bundles/<id>` runs one incident; `make test` runs pytest in the container. Pinned lockfile, no network at runtime except the approved model endpoint.

## 10. Milestones
| M | Deliverable | Depends on | Acceptance criteria |
|---|---|---|---|
| M0 | Confirm build-window and licence rules; repo, Compose, CI skeleton | none | Rules answer recorded; `docker compose up` shows a health check |
| M1 | baseline schemas, config, ledger, masking, collapse, keystore | M0 | SEC-04 passing; baseline test harness in place; amended COL/DET contract acceptance remains under B1 |
| B1 | Decision B duplicate-collapse remediation and independent identity verifier; **NOT AUTHORIZED** | M1 | COL-01..COL-20 and DET-01 pass in the approved Python 3.11 environment; B1 work packages below complete; M2 remains blocked |
| M2 | relations, materialise, closure, bounds, verifier | M1, B1 | DEP-01..DEP-07, DEP-13..15, BND-01..06 passing; bounds equal brute force on random graphs |
| M3 | gateway (read-only), extraction + validators, registry | M1 | SEC-01, SEC-02, EVID-01 draft; extractor drops invalid facts; gate harness runs |
| M4 | obligation templates (nine plus generic), hypotheses, versioning | M2, M3 | TPL-01, TPL-02, HC-01, MON-04 passing |
| M5 | grading: classes, components, leader, scenarios, grade and diag fragility, verdict | M2, M4 | MON-01..MON-10, DIAG-01..DIAG-11, VERD-01..VERD-07, SCN-01..SCN-13, DEP-08..DEP-12, DEP-16, COV-01..COV-08 passing |
| M6 | triage, topology, timeline | M3 | TRI-01 passing; first affected component with timing uncertainty |
| M7 | probes and adaptive loop | M5, M6 | Probe scoring uses only hypothetical in-memory items (SEC-06); loop-backs recorded |
| M8 | package (JSON, HTML), API, UI, verifier, approval gate | M5, M7 | PKG-01, PKG-02, ABS-01 passing; one-screen summary |
| M9 | eval: extraction gate, baselines, forge demo, usage declaration | M3, M8 | GATE-01..GATE-14 passing; baselines run on same model and budget; forge demo works from scratch copies |
| M10 | Level 02 (remediation recommendation fields, risks, validation, rollback) | M8 | Only after Level 01 evaluation; read-only boundary retained |
**Phase 4 project extension (2026-12-24).** A report-only subset of M2 and M5 (relations, ancestry, bounds, closure, removal stability) is implemented in `corroborix/fragility/`, over Facts and without B1. It does not complete M2 or M5: Items, `f_grade`, `f_diag`, FLIP scenarios and verdict caps are not implemented. See Decision Register section 7.

Level 01 critical path: M0, M1, B1, M2, M3, M4, M5, M6, M8, then M7 and M9. Design document (4 pages) and README are produced from this spec at M9.

### 10.1 B1 work packages and order (NOT AUTHORIZED)

No B1 work package starts until the pending owner approvals, authoritative-document baseline, and build-window/licence confirmation gates are explicitly satisfied. B1 excludes M2 relations/materialisation/closure/bounds, extraction, triage/topology, hypotheses, grading, package/UI/export features, and all remediation.

| Order | Work package | Required scope | Exit condition |
|---:|---|---|---|
| 0 | Decision and documentation gate | Record explicit owner approvals; confirm build-window/licence; ensure approved documentation baseline | No code before approval |
| 1 | Domain models and enums | `Item`, `RecordOccurrence`, `RecordClassification`, `CollapseResult`; conflict status/token-scheme enums; strict frozen schemas; no `raw_hmac` on Item; caller cannot assert collapse-derived fields | Model/invariant tests pass |
| 2 | Identity primitives and key codec | Preserve frozen encoders and evidence identity/token formulas; implement canonical `separation_scope` and persisted `item_id`; conflict group/block formulas; lossless SQLite signed storage and logical unsigned-u64 key-ID recovery; explicit optional presence markers and non-empty validation | Vector, boundary, null-vs-empty, and field-separation tests pass |
| 3 | New-format SQLite schema and triggers | Composite run-scoped PK/FKs; canonical sorted unique `record_keys`/`retrieval_ids`; keyless `NONE` REFETCH branch; immutable collapse outputs; write-once collapse marker; lifecycle and terminal-finalization triggers; run-scoped post-finalization HMAC nulling | Direct-SQL mutation, FK, lifecycle, and rollback tests pass |
| 4 | Conflict classification and grouping | Run-scoped classification before grouping; D-01 universal key-ID equality including REFETCH and zero-mask; `KeyProof` across differing `source_id`/`locator`; `RefetchProof` matching source/locator/raw/span; UNKNOWN rules; metadata aggregation; pairwise eligibility; phases and tokens with no first-seen representative; run-dependent conflict IDs and cross-run behavior for `NONE`, UNKNOWN, and VERIFIED | Conflict matrix, source/locator, run/replay, permutation, token, and metadata tests pass |
| 5 | Append-only ingestion and collapse persistence | Preserve every occurrence; lossless round-trip; atomic HMAC-failure abort before classification; canonical mappings; one-transaction collapse persistence; enforce persisted identity and conflict fields from builder | Repeat ingestion, coverage, rollback, and deterministic persistence tests pass |
| 6 | HMAC lifecycle and key boundary | Remove direct ledger key-byte access (minimal F-02 boundary); ledger consumes only approved HMAC results; fixture-only finalization primitive; no production finalization/key retirement; after-trigger HMAC retirement; conflict block ID survives finalization | Key-access scan, finalization, retention, and terminal tests pass |
| 7 | Independent verifier and replay | Recompute member counts, key/retrieval lists, canonical scope, generated IDs, tokens, conflict classification, metadata, and pairwise eligibility. Compare every mapped occurrence's stored logical `key_id` directly with the Item group-wide value; reject mixed-key Items, manipulated mappings, wrong-key remaps, and syntactically valid forged scopes; verify `KeyProof`/`RefetchProof` and run/replay behavior independently | Tamper, mixed-key, manipulated-mapping, replay, and post-finalization tests pass |
| 8 | B1 tests and security checks | Execute complete B1 matrix including COL-11..COL-20 plus revised COL/DET cases in the approved Python 3.11 container/CI; key-byte/raw-HMAC redaction; no conflict/token internals in export; no production finalization surface | Complete B1 matrix passes and reported with exact command/environment |

Existing accepted composite FKs, uniqueness constraints, lifecycle triggers, and the external package-plus-verifier finalization limitation remain. B1 adds no production finalization API, CLI, background caller, or package/export feature.

## 11. Risks to watch (not redesign)
Hidden-bundle formats may not expose lineage, leaving most relations U and grades mostly LOW or MEDIUM; the I-rules must be general and calibrated on development incidents only [H]. LLM extraction quality is unmeasured until the gate runs. Time and token budgets are unmeasured.
