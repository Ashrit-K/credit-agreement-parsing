# Credit Agreement Parser Build Backlog

This registry tracks agreed components that have not yet been implemented. The
component IDs match the authoritative diagram in
[`conversion_pipeline.md`](conversion_pipeline.md).

## Status vocabulary

- **Pending:** design is sufficiently settled to plan or build, but the code is
  not implemented.
- **In progress:** implementation has started but has not met its acceptance
  criteria.
- **Implemented:** acceptance criteria and focused regression checks pass, and
  the pipeline diagram has been updated to a solid box and solid connections.
- **Blocked:** implementation cannot proceed without a named dependency or
  decision.
- **Deferred:** intentionally parked; not a current build dependency.

## Registry

| ID | Status | Component | Frozen outcome | Dependencies | Implementation plan |
| --- | --- | --- | --- | --- | --- |
| Pipeline workbench | Implemented | Local execution and debug HTML | Corpus PDF selection, one live job, trace-backed A/B/D component status, saved run switching, actual intermediate inputs/outputs and readable source/citations; independent model/effort controls, no fabricated progress. D2 defaults DeepSeek V4 Pro/high. | Runner, local traces, saved reviewer | [Workbench plan](superpowers/plans/2026-10-04-pipeline-workbench.md) |
| A5 | Implemented | Docling PDF conversion pipeline | Run local English OCR, enable Docling's built-in heading-hierarchy inference and parsed-page generation, and record the configuration in the conversion profile and manifest. Do not add a custom document-layout parser. | A4 document format router | [A10 hierarchy-sidecar plan](superpowers/plans/2026-09-29-a10-hierarchy-sidecar.md), Task 1 |
| A10 | Implemented | Build versioned hierarchy sidecar mapping | Transform unchanged canonical Docling JSON into a schema-versioned mapping keyed by canonical item IDs, with generic heading paths, page provenance, and the four frozen warning codes. Preserve source content and reading order; treat broken references and cycles as errors. | A5 and A9 canonical output | [A10 hierarchy-sidecar plan](superpowers/plans/2026-09-29-a10-hierarchy-sidecar.md), Task 2 |
| A11 | Implemented | Persist sidecar and finalize Stage A artifact | Call A10 by default after canonical serialization; retain explicit opt-out. Finalize the manifest after all mode-required artifacts exist, return a nullable hierarchy path, and validate mode-aware caches. | A9; optional A10 | [A10 hierarchy-sidecar plan](superpowers/plans/2026-09-29-a10-hierarchy-sidecar.md), Tasks 3-4 |
| B1 | Implemented | Build page-first provenance-preserving chunks | Consume the completed Stage A canonical JSON and optional hierarchy sidecar through a pure chunk builder plus persistence wrapper. Write mode-isolated chunks under `tmp/stage_b/<source-sha256>/`; use page boundaries for paged documents and a 12,000-character reading-order fallback for page-less documents; keep canonical leaves, tables, and explicit Docling lists atomic; preserve item IDs, source wording, hierarchy context, and deterministic neighbor links without overlap or invented provenance. | A11 completed Stage A artifact | [B1 page-first chunking plan](superpowers/plans/2026-09-30-b1-page-first-chunking.md) |
| B2 | Implemented | Batched LLM passage classification | `reflect_topics(chunks, *, ...)` consumes B1 source evidence directly; DeepSeek V4 Flash/medium by default, schema-v2 direct/context groups, bounded retries, default five concurrent batches and validated checkpoints under explicit `stage-b-v2` identity. No heuristic proposals. | B1, Stage C | [Stage B simplification](superpowers/plans/2026-10-02-stage-b-simplification.md); historical [passage plan](superpowers/plans/2026-10-01-b3-b4-passage-evidence.md) |
| B3 | Implemented | Topic map | Deterministic topic-to-passage index with verified roles/provenance and exact deduplication; historical schema-v1 remains readable; no summaries or LLM calls. | B2 | [Stage B simplification](superpowers/plans/2026-10-02-stage-b-simplification.md) |
| B2/B3 passage refinement | Implemented | Topic-specific passage groups | Preserve B1 packaging and direct-evidence/supporting-context roles. Classification selects coherent groups; map verifies and indexes them. Historical schema-v1 runs remain unchanged; no extra LLM pass. | B1, B2/B3, shared tracing | Historical [passage plan](superpowers/plans/2026-10-01-b3-b4-passage-evidence.md) |
| Shared source-item resolver | Deferred | Uniform paragraph/table evidence rendering | Reuse canonical source text/cells with Docling IDs, pages and headings in B2 input preparation and review. Keep B1 unchanged; agree on hash-verified Stage A contract before implementation. | Stage A, B1 provenance, B2, reviewer | User requested deferral on 2026-10-01 |
| Optional A10 ablation | Implemented | Explicit hierarchy opt-out with downstream fallback | A10 defaults on. `convert_document(..., use_hierarchy=False)` retains mode-aware A11/cache, canonical-reference B1 fallback and separate output paths without altering human-label catalogs. | A9, A11, B1, reviewer | [Optional A10 history](superpowers/plans/2026-10-02-optional-a10.md); [current simplification](superpowers/plans/2026-10-02-stage-b-simplification.md) |
| Stage B simplification | Implemented | A10-on default, remove heuristics and renumber B | B1 chunks → B2 LLM classification → B3 map; pending B4 retrieval / B5 packaging. Explicit current layout and historical run compatibility; preserve A10 opt-out. Acceptance passed: 271 commit-scope tests; historical/current reviewer coverage and independent review. | A10, classification, map, reviewer | [Implementation plan](superpowers/plans/2026-10-02-stage-b-simplification.md) |
| B2/B3 passage contract simplification | Deferred | Consider topic-specific item groups without evidence/context roles | Evaluate grouped `item_ids` against context interpretation, retrieval and historical compatibility before approval. Keep current roles unchanged. | B2/B3, evaluations | Backlog-only deferral on 2026-10-02; originally named B3/B4 |
| C1–C6 | Implemented | Shared OpenCode transport | Responses/Chat/Qwen Messages adapters, xhigh forwarding, overrides, normalized cache accounting and reasoning-safe telemetry; model defaults unchanged. | Credentials | Historical [transport plan](superpowers/plans/2026-10-01-b3-topic-reflection.md) |
| B4/B5 | Implemented | Strict topic retrieval and evidence packaging | `retrieve_evidence()` validates approved topic IDs and map/B1 fingerprints, retrieves all exact groups, resolves original evidence/context and table cells with verified provenance, and persists request-specific packets with traces. No resolver LLM, ranking or question filtering. | B3, B1; matching Stage A for tables | [Implementation plan](superpowers/plans/2026-10-03-b4-b5-evidence-retrieval.md) |
| D1–D4 | Implemented | Orchestrated parties, facilities and interest extraction | One public fixed-Python orchestrator coordinates one specialist with B4/B5 tools; validates the agreed cited JSON, entity references and decimal-rate arithmetic; persists complete results and debug traces. B3 completion hands off directly, with no orchestration LLM. | B3 readiness; B4/B5, C | [Stage D plan](superpowers/plans/2026-10-03-stage-d-extraction.md) |
| Stage D extraction evaluations | Pending | Human-reviewed field-level reference and error analysis | AI-assisted provisional drafts now cover all eight golden documents across all four specialists (97 v1 `core_terms` facts + 97 blind v2 `maturity_repayment`/`covenants`/`security_defaults` facts) with offline v1/v2 scoring, a 117-record precision/citation audit, and `extraction_review --promote`; human review and certified-gold promotion remain pending. Never supply reference answers to any pipeline/model stage. | D1–D4, human review | [Draft reference packet](extraction_reference_drafts.md); [2026-12-20 4-specialist audit](evaluations/2026-12-20-golden-4specialist-accuracy-audit.md) |
| Extraction reference review controls | Implemented | Separate offline human review app | Approve/edit/reject/unsure, notes, save-and-next, missing facts, original source preview and export; transactional SQLite revision history preserves immutable drafts and rejects stale saves. 38 focused tests passed; isolated browser save/reload checks. No automatic reference promotion. | AI draft packet | [Review plan](superpowers/plans/2026-10-05-extraction-reference-review.md) |
| Golden end-to-end baseline | Implemented | Eight-source evaluation and offline error analysis | All eight attempted against frozen references. Default baseline found table context failure; handoff fixed. DeepSeek Chat route returned 404. Explicit Luna medium/high variant completed 1/8: 14 known facts matched, 83 unassessed after failures. 229 working calls/$0.632514 estimated, plus separately accounted probes/unknown-cost failures. 261 document request bodies audited; 192 validated checkpoints retained. No overall accuracy claim or production model default change. Human gold/promotion remains pending. | A–D, provisional reference | [Completed report](evaluations/2026-10-06-golden-end-to-end.md) |
| B2/B3 neighboring-table handoff | Implemented | Render missing table context from canonical Stage A | Optional conversion input validates source and canonical hash; native B1 table rendering fills selected neighbor context only. Core/B1 content is unchanged, new profiles bind canonical input and B3 revalidates it. Runner wires conversion and exposes classifier concurrency. 161 focused checks passed and eight source-only preflights passed; 011 live run reached D4. Broader uniform resolver remains deferred. | A artifact, B1 | [Recovery plan](superpowers/plans/2026-10-06-b2-table-handoff-recovery.md) |
| Stage D richer retrieval/rate policies | Deferred | Additional specialists, field-level citations and conditional calculations | Evaluate targeted evidence broadening, per-attribute citations, negative benchmark rates, pricing-grid applicability and complex formulas before expanding the bounded initial specialist. | D extraction evaluations | — |
| B4/B5 visual topic explorer | Deferred | Human-readable topic-map visualization | Use B3 structure, B4 selections and B5 source text/provenance without new classification. Current saved-run HTML remains unchanged. | B4/B5 packets | — |
| Observability: Phoenix | Deferred | Trace UI | Revisit later; no classification/map dependency. | Local telemetry | — |
| Human topic annotation | Implemented | Golden passage label editor | Approved source queue, durable human saves/reload/export; human labels excluded from pipeline inputs. | Stage A | [Annotation plan](superpowers/plans/2026-10-01-human-topic-annotation.md) |
| Human review HTML | Implemented | Saved-run reviewer | Current A/B1–B5/C/D review and original historical stage labels, using actual saved source evidence and attempt identities. Local execution workbench now complements this read-only view. | Debug snapshots | [Simplification plan](superpowers/plans/2026-10-02-stage-b-simplification.md) |
| Telemetry restart correlation | Implemented | Distinguish executions within one run ID | Correlate failures with exact execution/call/span across run restarts; retain historical logs and show current execution progress. | Local events | [Plan](superpowers/plans/2026-10-04-execution-controls.md) |
| Fresh pipeline runs | Implemented | Explicit whole-pipeline cache bypass | `reuse_cache=False` rebuilds A through D under a unique generated execution directory, without deleting or overwriting previous caches. Dashboard exposes the same control. | Runner, workbench | [Plan](superpowers/plans/2026-10-04-execution-controls.md) |
| C/B2 reliability | Implemented | OpenCode inference routing, strict json_schema & B2 feedback | Protocol-aware `/inference/openai/v1` and `/inference/anthropic/v1` routing, strict `json_schema` (wire `pattern`-stripping), `300s`/`32768` defaults, `deepseek-v4.1-flash` B2 default, explicit `core_item_ids`, and attempt-2 validation feedback. | Stage C, B2 | [2026-12-16 report](evaluations/2026-12-16-golden-full-architecture.md) |
| E1–E3 | Implemented | Contract definitions index & bounded lookup | `build_definitions_index()` (`E1` batched LLM index + `E1.1` canonical B5 validation/cache), `select_relevant_definitions()` (`E2` boundary match + 1-hop cross-refs), and `lookup_definitions()` (`E3` bounded lookup + explicit `not_found`). | B4/B5, Stage C | [2026-12-16 report](evaluations/2026-12-16-golden-full-architecture.md) |
| D2 multi-specialist | Implemented | Full-mission 4-specialist Stage D extraction | `core_terms` runs first for canonical party/facility IDs; `maturity_repayment`, `covenants`, and `security_defaults` run in parallel with Stage E definitions, strict Pydantic/cross-reference validation in D3, and workbench/review views. | Stage E, D1–D4 | [2026-12-16 report](evaluations/2026-12-16-golden-full-architecture.md) |
| CLI entry point | Implemented | `credit-extract` / `python -m credit_agreement_extractor` | Standalone CLI running `run_pipeline()` with `-o`, `--model`, `--specialists`, `--fresh`, `--no-hierarchy`, `--no-definitions`, `--debug`, and `--summary`. | Runner, tracing | — |
| Offline provisional scorer | Implemented | Deterministic field-level provisional scorer | `evaluations/extraction_scorer.py` scores completed extractions strictly offline against the frozen provisional Codex draft, handling multi-tranche totals, `bps` pricing grids, redacted non-fabrication, and `pipeline_failed` separation. | Stage D outputs | [2026-12-16 report](evaluations/2026-12-16-golden-full-architecture.md) |
| Full-architecture 2026-12-16 eval | Implemented | Live DeepSeek full-architecture validation | 3/8 golden docs (`011`, `057`, `010`) completed A→B→E→4-specialist D before OpenCode HTTP 402 on `008`; 33/33 (100%) provisional strict matches; 61–680 E1 definitions indexed; B2/E1 checkpoints preserved for free resumption. | A–E, provisional ref | [2026-12-16 report](evaluations/2026-12-16-golden-full-architecture.md) |
| Stage D wire compaction & UI polish | Implemented | Lossless D2 LLM compaction, review Stage E & workbench `--trace-root` | Compact D2 wire payload (drop raw `table_data` geometry, dedup unique items into `evidence.items`, compact `heading_path`) cutting prompt chars 53.4% overall (-69.4% on `012`) while preserving B5/D4 contracts; load `E1–E3` snapshots in `review.py`; add `--trace-root` to `workbench.py`. | Stage D, review, workbench | [2026-12-19 8/8 report](evaluations/2026-12-19-golden-full-architecture-8of8.md) |
| Full-architecture 8/8 golden eval | Implemented | Complete 8/8 live DeepSeek full-architecture evaluation | All 8/8 golden docs completed A→B→E→4-specialist D with reference isolation: 91/95 strict match (95.8%), 95/95 match+partial (100.0%), 0 missing, 0 contradictions, 0 `pipeline_failed`; 2,612 E1 defs and 2,005 citations across all 10 sections. Human certification remains pending. | A–E, wire compaction, provisional ref | [2026-12-19 8/8 report](evaluations/2026-12-19-golden-full-architecture-8of8.md) |

Current registry IDs use `stage-b-v2`. Historical unmarked runs and the
verification evidence below retain old B2 heuristics, B3 classification and B4
map labels. Mapping: old B3 → B2, old B4 → B3, old B5 → B4, old B6 → B5;
heuristic B2 is removed from current APIs. The former Optional B2 bypass is
historical: current classification accepts chunks directly and has no `use_b2`.
Saved plans/reports remain history. The 011 ablations motivate this simplification
but do not prove a universal improvement or isolate stochastic/packing effects.

## Verification evidence

### 4-specialist offline accuracy, grounding & citation-fidelity audit — 2026-12-20

- Committed verified Dec 18–19 work locally on `main` (`5506470`, `59f7a7f`; not pushed) and snapshotted pre-run SHA-256 integrity across `raw_documents/` (107 files), `evaluations/ground_truth/` (26 files), and all 8 saved `extraction.result.json` outputs.
- Drafted and froze a strictly blind 97-fact provisional v2 reference packet (`evaluations/ground_truth/extraction_drafts/2026-12-20-full-specialists/reference.draft.v2.json`, `sha256=c4282bf44feec4bd54f980867db1d4b7d84e7970f836eff0802865e15a694dfd`) covering `maturity_repayment` (34), `covenants` (23), and `security_defaults` (40) across all 8 golden agreements before opening any `extraction.result.json`.
- Audited 100% of all **877 extracted records** across all 4 specialists (`$0` OpenCode / 0 LLM calls): **2,720/2,720 citations resolved (100%)**, 0 uncited records, 0 dangling cross-references, 0 true exact duplicates, and **249/270 (92.2%)** automated numeric/date value matches (21 flagged).
- Source-verified **117 records** (all 21 flagged + 96 stratified unflagged, 12/doc, 3/specialist, `seed=20261220`): **0/117 (0.0%) hallucinated** (95% Wilson upper bound `3.2%`), **116/117 (99.1%) factually faithful to the filing**, **87.5% unflagged strict precision** (**86.3%** population-weighted estimate, `10.3%` partially accurate, `3.4%` citation mismatch). Documented concrete error modes: `057` 8-K co-filed Notes Indenture scope bleed (41/106 records), `003` prose/third-party debt baskets in `stated_maturity_date`, missing Stage E definition citations (`003:interest[0..2]`), unsecured-facility boilerplate misclassification (`010`, `012`), unresolved `$200M` `Material Indebtedness` cross-default threshold (`003`), and one subsection mislabel (`067:call_protection[0]`).
- Extended `evaluations/extraction_scorer.py` (TDD in `tests/test_extraction_scorer.py`) for all 6 v2 field families, `by_specialist` reporting, and certified-gold tier detection while preserving v1 backward compatibility (**v1: 91/95 = 95.8% strict, 95/95 = 100.0% match+partial**; **v2: 93/97 = 95.9% strict, 94/97 = 96.9% match+partial**; **combined 184/192 = 95.8% strict**).
- Added `promote_certified_gold()` and `--promote` CLI flag (plus v2 draft support) to `src/credit_agreement_extractor/extraction_review.py` (TDD in `tests/test_extraction_review.py`), refusing to promote unreviewed drafts and failing closed on draft/source hash drift. `Stage D extraction evaluations` remains `Pending` until human review. Report: [2026-12-20 4-specialist audit](evaluations/2026-12-20-golden-4specialist-accuracy-audit.md).

### 8/8 golden completion, D2 wire compaction & UI polish — 2026-12-19

- Implemented lossless Stage D LLM wire compaction in `extraction_specialist.py`
  (`_compact_evidence_for_llm`, `_compact_wire_item`, `_render_table_fallback`,
  `WIRE_FORMAT_NOTE`) without altering persisted B5 `document.evidence.json`,
  `D2-evidence` debug snapshots, or D4 `result['source_evidence']`. Measured
  **5,753,855 → 2,678,992 chars (-53.4% overall; -69.4% on `012` `core_terms`)**
  across saved 2026-12-16 requests; 3 new unit/integration tests in
  `tests/test_wire_compaction.py`.
- Updated `review.py` snapshot regex to load Stage E (`E1`/`E1.1`/`E2`/`E3`)
  snapshots and added `--trace-root` + `build_parser()` to `workbench.py`, with
  focused TDD tests in `tests/test_review.py` and `tests/test_workbench.py`.
- Resumed and completed all 5 remaining golden agreements (`012`, `067`, `008`,
  `002`, `003`) under `tmp/runs/golden-e2e-deepseek-20261216/` with
  `sys.addaudithook` reference isolation and preserved B2/E1 checkpoints,
  reaching **8/8 completed** (`012`, `008`, `002`, and `003` each finished all
  4 Stage D specialists in 4 Pro requests / 0 D3 validation retries).
- Offline provisional scoring (`evaluations/extraction_scorer.py`): **91/95
  strict match (95.8%)**, **95/95 match+partial (100.0%)**, 0 missing, 0
  contradictions, 0 `pipeline_failed` (2 `unresolved` reference shapes:
  `008-F003`, `067-F004`). Five agreements (`011`, `002`, `003`, `010`, `057`)
  scored 100.0% strict match; `008` preserved redacted margins as `null`.
  Total new spend ~\$5.89 (grand cumulative Dec 16 + Dec 19: \$12.0395 across
  1,116 requests). Report:
  [2026-12-19 8/8 report](evaluations/2026-12-19-golden-full-architecture-8of8.md).
- Verified **477 passing tests** (`uv run --no-sync python -m pytest -q`),
  `git diff --check` clean, and 100% byte-identical SHA-256 integrity across
  `raw_documents/` (107 files) and `evaluations/ground_truth/` (26 files).

### Full architecture completion — 2026-12-16

- Fixed OpenCode transport routing (`https://opencode.ai/inference/openai/v1` and
  `/inference/anthropic/v1`), updated B2 default from retired `deepseek-v4-flash`
  to `deepseek-v4.1-flash`, added strict `json_schema` wire enforcement (stripping
  regex `pattern` for constrained decoders while preserving Pydantic validation in
  Python), added `core_item_ids` + attempt-2 `validation_feedback` to B2, and
  enriched D3 validation diagnostics with exact offending record IDs.
- Implemented Stage E (`definitions.py`: `E1`, `E1.1`, `E2`, `E3`) with zero-LLM
  empty-definitions fast path, hash-keyed checkpoints/caching, 1-hop cross-ref
  expansion, and bounded `E3` lookup wired into Stage D and workbench/review traces.
- Expanded Stage D to 4 bounded specialists (`core_terms`, `maturity_repayment`,
  `covenants`, `security_defaults`) coordinated by `D1` with concurrent secondary
  execution, cross-referenced `facility_id`/`provider_party_ids` D3 checks, and
  full workbench rendering across all 10 extraction sections.
- Added `credit-extract` CLI (`__main__.py` + `pyproject.toml` script) and
  deterministic offline provisional scorer (`evaluations/extraction_scorer.py`).
- Live DeepSeek validation (`docs/evaluations/2026-12-16-golden-full-architecture.md`):
  `011` (14/14, 61 E1 defs, 95 cited items), `057` (8/8, 680 E1 defs, 244 cited
  items), and `010` (11/11, 161 E1 defs, 106 cited items) completed full A→B→E→D
  with 33/33 (100.0%) strict provisional agreement and 0 B2 failures; `012` passed
  100% B2 + E1 (213 defs) before a D3 calculation mismatch; `067` hit a transient
  connection drop and `008` hit OpenCode HTTP 402 (balance exhausted), halting
  `002`/`003` with all checkpoints preserved. `raw_documents/` and
  `evaluations/ground_truth/` verified untouched.

### Fresh runs and execution correlation — 2026-10-04

- Repaired the registry's broken Markdown table by removing the blank line
  inside its rows; a regression checks contiguous rows and six columns.
- Added the default-on `reuse_cache` runner/server/UI control. Disabled reuse
  allocates a unique complete A/B/D artifact tree, including isolated B2
  checkpoints. Repeated fresh invocations never overwrite old caches/results.
- Offline real-stage integration covers both A10 modes: a second reuse run
  skips conversion/classification, while a fresh run repeats both and writes
  new canonical JSON, topic map and extraction. Original cache/source bytes
  remain unchanged.
- Events/debug snapshots now carry a distinct execution ID per top-level call.
  Nested/concurrent calls share it; analytics keeps run totals plus execution
  aggregates. Span/attempt failures and current stage/batch projections are
  execution-scoped. Historical logs remain readable and unchanged.
- Full working-tree suite: **428 passed**, including loopback HTTP tests and
  HTML JavaScript syntax checks. No paid calls or source/reference-store changes.
  Evaluation design and deferred architecture work remain parked.
- Separately fixed the reported corporate-role leak: prompt/schema guidance
  and validation reject compound labels such as `borrower_subsidiary`; generic
  `parent_party_id`/`child_party_id` relationships are retained. Historical
  provider responses/results were not rewritten.

### Local pipeline workbench — 2026-10-04

- Repurposed the actual saved reviewer inside a loopback execution shell: corpus
  PDF picker, independent model controls, one background job, current/historical
  run switching, connected A/B/D progress and source/citation inspection.
- Debug shows recorded inputs/outputs, Markdown/JSON, model exchanges, B4/B5
  original evidence, D3 retry diagnostics and final D results. Basic mode keeps
  events; missing captures are explicitly unavailable. No illustrative data.
- Actual A1–A11 traces preserve cache semantics; cache hits skip conversion steps.
  Exclusive process ownership, registered paths and same-origin launch checks
  prevent competing controllers and arbitrary-path execution.
- D2 defaults Pro/high, still one combined call; UI B2 defaults Flash/medium.
  No paid requests during this build. Model-selection extraction evals remain pending.
- Verification: 410 working-tree tests passed, including a real offline A/B/D
  integration with provider/converter test doubles; browser checked saved 011
  extraction, original PDF page links and current/historical run views. Independent
  re-review found no remaining important defects. The exact staged snapshot passed
  390 tests, independently of unrelated work; the staged credential scan passed.

### Stage D orchestrated extraction — 2026-10-04

- Fixed D1 orchestration, one D2 specialist for parties/facilities/interest-fees,
  D3 schema/citation/reference/arithmetic checks, D4 unique result and manifest-last
  completion. `run_pipeline` triggers D only after successful B3; standalone B3
  remains unchanged. Models/efforts can be overridden separately for B2 and D.
- 54 focused tests cover numeric fractions, parent-child role separation,
  status/citation/entity checks, deterministic totals, unresolved pricing inputs,
  bounded failures/retries, model/style identity, cost failure attribution,
  manifest persistence, source tables, both A10 modes and readiness handoff.
  Full local suite: 372 passed (includes unrelated working changes).
- Independent review reproduced uncited facilities, parent roles in agreement
  roles and uncertain-total arithmetic gaps; second review found unresolved
  calculation-input promotion and substitution telemetry gaps. Each has a
  failing-then-passing regression. Live smoke exposed role-case normalization,
  also reproduced and corrected with a regression.
- Source-only saved 011 smoke used GPT-5.6 Luna/medium, without reconversion,
  reclassification or human-label reads. Initial prompt completed after one
  validation retry: estimated $0.0271718 and 42.24s provider latency. Revised
  fee/period prompt produced two responses rejected for capitalized `Lender`:
  estimated $0.0276144 and 57.69s. Both live histories remain intact.
- After casing normalization, the second actual saved revised response was
  revalidated offline with exact system/schema/evidence matching; no new request.
  It yields six entities, one facility, monthly interest and annual/one-time fees.
  Total observed estimated spend across the two live checks: $0.0547862; four
  provider calls. Costs are dated gateway estimates, not invoices or accuracy scores.
- Final readable result and offline provenance are under
  `tmp/runs/stage-d-011-smoke-20261004/offline-revalidated/` and
  `offline-revalidation-provenance.json`. All original source/map/chunk/canonical
  artifacts verified byte-identical. Full extraction eval remains pending;
  record-level citations and simple nonnegative rate policies are initial scope.
- Pipeline D1/D3/D4 boxes are solid green; D2 is solid purple. C remains isolated,
  B4/B5 remain shared retrieval tools. The HTML reviewer and Phoenix stay unchanged.

### B4/B5 retrieval and evidence packaging — 2026-10-03

- Strict approved-topic selection, source-bound schema-v2 maps, canonical group
  identity/order/provenance checks and original evidence/context packaging.
- Request-specific persisted packets, separate B4/B5 spans and basic/debug
  public API traces; malformed input and source/table hash failures are covered.
- Saved source-only 011 smoke: 8 parties, 11 facility/commitment and 8 interest
  groups, 85 readable direct-evidence records; no model calls or ground-truth
  reads. Saved chunks/classifications verified byte-identical afterward.
- Exact staged snapshot: 298 passed; full local suite: 318 passed, including
  unrelated working changes left out of the commit. Independent review found a group-order
  validation gap; a failing regression reproduced it, and the correction passed.
- Abstract pending D1 replaces the detailed pending sleeve view. B4/B5 boxes and
  edges are solid; D remains dashed/purple. Existing HTML is unchanged; a visual
  explorer is deferred, supported by the new packet contract.

### Current Stage B simplification — 2026-10-02

- A10 defaults on; source-only B2 classifier replaces deleted heuristics, B3
  builds the map, and B4/B5 retrieval/packaging remain pending. Current profiles,
  outputs and entry telemetry use `stage-b-v2`; its nested output directory
  preserves historical artifacts and checkpoints.
- Current and historical reviewer layouts, failed/basic standalone map runs,
  concurrent exchange pairing and stale-proposal exclusion are regression-tested.
- Commit-scope suite: 271 tests passed. Full local workspace: 281 passed,
  including 10 unrelated experimental tests left outside this commit.
- Independent review's standalone-map layout finding was corrected and verified;
  no unresolved findings. `git diff --check` passed. No paid model calls.
- Reviewer JavaScript syntax/DOM checks passed. Real-browser visual inspection
  was unavailable because local-file navigation was rejected; no workaround used.

### Optional B2 — 2026-10-02

- Public B3 bypass tested without a B2 artifact and with stale/malformed unused
  signals, including debug capture. Enabled mode retains strict validation.
- Checkpoints separate enabled/disabled modes and reuse within a mode; B4
  consumes bypass output without schema changes. Reviewer ignores stale B2
  snapshots and explicitly marks B2 skipped.
- `uv run --no-sync python -m pytest -q`: **275 passed**. Plain `pytest` could
  not import the existing root-level `evaluations` package; module invocation
  includes the workspace root. Reviewer JavaScript syntax and diff checks pass.
- B1, model defaults, prompt/rubric, source corpus and historical runs unchanged;
  no paid calls, commit or push for this build.

### B3/B4 passage refinement — 2026-10-01

- Pure packet/strict response contracts, core direct evidence, role separation,
  parent normalization, stable group identities, separate page provenance,
  packet-sensitive caches and validated deterministic B4 indexing are covered.
- Browser checks on an explicitly synthetic developer fixture verified separate
  party/commitment passages, split-page evidence/context, canonical tables,
  heading paths, optional full chunks, topic/stage switching and raw records.
  A separately exported real historical run remains labeled legacy citations.
- Independent read-only review reported no critical/important issues; its
  heading-path display finding was fixed and checked in the browser.
- Full regression suite: **228 passed**; `git diff --check` clean.
- No paid passage rerun or semantic accuracy benchmark was performed. No
  corpus, historical-run, credential, commit or remote changes were made.
- Shared source-item resolver remains deferred; missing neighboring-table text
  fails before provider calls rather than producing incomplete evidence.

### Human topic annotation — 2026-10-01

PDF passage highlights — implemented 2026-10-02: original rendered PDF pages
show unfilled bright-red outlines with 8px display padding for the selected canonical item, using recorded Docling
page dimensions and provenance only. Multiple regions/pages remain separate;
a page selector and missing/invalid-coordinate messages support review. New
`annotation_regions.py` metadata is outside the unchanged passage catalog hash;
source PDFs, label payloads, taxonomy, revisions and notes are not migrated.
Verified all four active catalogs continue resolving their existing saved labels.
The user continued saving during the build; newer decisions were retained, not
replaced with older backups. Coordinate/preservation tests and existing suite:
290 passed via `uv run --no-sync python -m pytest -q`. Browser verification on
011 confirms paragraph alignment, same-page updates, resize and real multi-page
navigation. No model calls or human-label writes were made by verification.
Plan: [PDF highlight implementation](superpowers/plans/2026-10-02-annotation-pdf-highlights.md).
Fresh pre-restart copies and the record-level preservation audit:
`tmp/runs/annotation-highlight-backups-20261002.F5rdry/`. All preexisting
decisions (including notes/revisions/timestamps) matched the backups; additional
010 decisions saved by the user while verification ran were retained.

Reviewed golden-set A10 comparison — completed 2026-10-03:
User requested A10 on/off for all currently reviewed human/AI-assisted source
passages, using only DeepSeek V4 Flash/medium. Freeze a fresh reference snapshot
with redundant backups, keep A5 inference unchanged and heuristics absent, and
use the current B2 classifier/transport with concurrency four. Infer in a
reference-isolated process; retain all requests, attempts and checkpoints. Score
offline against the identical population in both modes, with per-document
results, cache-neutral estimates and request-packing caveats. Do not modify saved
decisions, sources or historical runs. Root:
`tmp/runs/benchmark-golden-a10-deepseek-medium-20261003/`.
Frozen population: 1,622 passages (010: 438; 011: 264; 002: 187; 003: 696;
057: 37). Identical A10-on inputs/settings allow free reuse of completed 010,
011, 002 and 057 outputs; newly reviewed 003 targets and all A10-off inputs
are evaluated separately. Pre-call checks verified canonical wording, pages,
container ancestry and chunk memberships unchanged across modes; seven focused
selection/parity/accounting tests passed. Historical experiment bytes preserved.
Both modes completed and independently audited. Pooled F1 on/off 85.85%/84.80%,
precision 88.52%/88.35%, recall 83.33%/81.52%, exact sets 77.62%/76.70%.
Per-document F1 on/off: 010 88.57%/87.23%; 011 75.92%/68.58%;
002 93.96%/97.07%; 003 85.52%/85.68%; 057 100%/92.31%.
Mixed effect supports retaining A10-on provisionally, not a universal benefit.
Observed estimates $0.26009/$0.20173; no-cache $0.26429/$0.20716 (+27.6% on).
Comparable totals include historical reused calls; new estimated spend $0.30074.
134/100 requests with 10/9 additional calls; initial packing 124/91 batches.
All 234 document exchanges/source hashes/reference backups and original saved
decisions verified; historical files unchanged and newer reviews retained.
299 tests passed, including explicit atomic-group parity checks. Saved `offline-evaluation/comparison.json` and `report.md`
under the root above document single-draw/mixed-reference/packing/cache caveats.

Reviewed golden-set low-effort continuation — evaluation closed 2026-10-03:
run DeepSeek V4 Flash `low` on the exact same frozen 1,033 reviewed passages
and source packets as the completed medium/xhigh experiment. A10 enabled,
no heuristic labels, concurrency four and five-second request-start spacing.
Separate output root: `tmp/runs/benchmark-golden-deepseek-v4-low-20261003/`.
Reuse guarded inference, checkpoints, debug responses and offline scoring;
do not read newer live labels to expand the target set. Preserve the original
experiment byte-for-byte. Compare scores and observed/no-cache estimates only
after all five documents complete and source/reference/request audits pass.
User-approved extension: also evaluate `gpt-5.6-luna` and `gpt-6-luna`, each
at low and medium, on those same frozen inputs. Sequential configuration queue,
concurrency four within each configuration. Separate root:
`tmp/runs/benchmark-golden-luna-low-medium-20261003/`. Final deliverable is a
concise visual accuracy/cost tradeoff, including cache-sensitive/no-cache
estimates, per-document consistency, retries and latency caveats; never mix
partial scores with completed rankings or feed references to inference.

Final results on the frozen 1,033 passages: DeepSeek V4 medium 86.71% F1,
xhigh 86.39%, low 84.86%; GPT-5.6 Luna medium 82.19%. Observed estimated
costs respectively $0.17661, $0.10834, $0.17703 and $0.31010; no-cache
estimates $0.18044, $0.16967, $0.18140 and $0.27480. Additional calls beyond
87 initial batches were 9, 5, 6 and 27. GPT-5.6 Luna low and GPT-6 Luna
low/medium remained incomplete after one bounded checkpoint recovery each:
27/45, 39/45 and 40/45 batches of document 010 validated; partial spend
$0.08776, $0.05821 and $0.07686. They receive no full-set accuracy score.
Malformed JSON and neighbor-only evidence violations were saved, not repaired
silently. Responses versus Chat JSON-output enforcement is a transport
confound; do not equate output-contract failure with classification accuracy.
All 541 document requests audited against exact source-only packets, source
hashes and frozen references; original records and historical runs preserved.
Independent score/cost recomputation passed for all completed settings, and
301 tests passed. One initial tiny probe has unknown cost, separate from
fully accounted document requests. Gateway estimates are not invoices.
Joint results: `tmp/runs/benchmark-golden-luna-low-medium-20261003/offline-evaluation/comparison.json`;
audit: `offline-evaluation/request-preservation-audit.json` in that root.
Next proposed check is structured-output parity before interpreting Luna
failures; no additional paid reruns or production transport changes approved.

Reviewed golden-set effort benchmark — completed 2026-10-03: compared
DeepSeek V4 Flash `medium` and `xhigh` across the frozen 1,033 reviewed passages
in 010, 011, 002, 003 and 057, accepting saved human and Codex-assisted decisions
as requested. A10 is enabled; no historical heuristic stage is invoked. Reuse
the current classifier's prompt, source packet construction, validation and
checkpoints with an experiment-only reviewed-ID target selector. Unreviewed
source items supply context but are not negatives. Reference categories/notes
never enter requests; the inference process is blocked from reading reference
paths. Models run sequentially, at concurrency four with five-second request
start spacing. Intermediate responses, attempts, costs and redundant reference
backups persist under `tmp/runs/benchmark-golden-deepseek-v4-20261003/`.
Do not treat this selected-target, mixed-reference evaluation as directly
comparable to the earlier all-passage, human-only 011 experiment. Medium:
86.71% micro-F1, 87.00% precision, 86.42% recall, 81.03% exact set agreement;
xhigh: 86.39% micro-F1, 85.92% precision, 86.87% recall, 80.45% exact agreement.
Estimated classification costs are $0.17660826 and $0.10833590, respectively;
xhigh benefited from warmed input caching. No-cache estimates are $0.18043802
and $0.16966838, not evidence that xhigh is intrinsically cheaper. All 174
batches finished; 96/92 requests included 9/5 validation-failed responses and
additional calls, respectively. Attempt-ID reconciliation avoids historical
resume-numbering overcounts in raw telemetry. No classification request has
unknown estimated cost; estimates use dated gateway rates, not invoices.
The independent completion audit verified all 188 source-only requests, source
and reference fingerprints, redundant backups, original label records and
newer saves. Tests: 294 passed. Saved comparison and audit:
`tmp/runs/benchmark-golden-deepseek-v4-20261003/offline-evaluation/comparison.json`
and `tmp/runs/benchmark-golden-deepseek-v4-20261003/completion-audit.json`.
No production classifier contract or diagram component status changed.

Benchmark recovery — 2026-10-02: five-model passage classification experiment
is complete under `tmp/runs/benchmark-011-five-20261002-v2/`. Original
60-second transport timeouts were reproduced; the client now accepts a tested
`timeout_seconds` setting (60 default, 300 for this experiment). Successful B3
checkpoints are reused, citation validation remains strict, and retries are
bounded. Frozen canonical table rendering enriches only isolated benchmark
inputs; the shared source-item resolver above remains deferred. Human labels
have two hash-identical backups outside inference inputs. Offline scores and
costs must not be presented as a full five-model ranking until runs complete.
Recorded incomplete Responses and length-finished Chat outputs also proved an
8,192-token reasoning allowance was insufficient for GPT-5.6/xhigh and DeepSeek
V4.1/high. Tested configurable output limits now permit 32,768 for those runs.
The experiment runner supplies saved model output and machine-only citation
constraints to validation retries, without human labels or extra adapter calls.
Recovery interventions are explicit; final reports must distinguish them from
unmodified initial requests and count failed-attempt/unknown costs.

Benchmark add-on — 2026-10-02: GPT-6.1 Sol/medium completed 18/18 batches on
the same frozen 011 source/taxonomy/base prompt. Five-way batch concurrency,
300-second timeout and 32,768-token allowance; 19 calls including one validation
retry, 107,946 input / 7,811 output tokens. Offline direct-evidence classification
micro-F1 0.70955, exact reviewed-label-set agreement 0.59091 across 264 passages.
Estimated benchmark cost USD 0.3479465 uses dated public OpenCode gateway rates,
not workspace-specific rates; separate tiny preflight cost USD 0.00014. All
requests, visible responses, checkpoints, outputs and disagreements are saved
under `tmp/runs/benchmark-011-five-20261002-v2/gpt-6-1-sol-medium/` and its traces.
These are single-document baseline results, not evidence of corpus-wide quality;
no rubric change or human-label mutation was made.

Jev benchmark add-on — 2026-10-02: completed 264/264 source-item classifications
using native `jev-1.13` System One questions, fixed probability cutoff 0.5 and
existing subtopic-to-parent normalization. Same frozen 011 source/taxonomy and
offline reviewer coverage; native per-item questions differ from generative B3
passage grouping. No production B3/C route or verifier layer was added.
F1 0.68817, precision 0.69565, recall 0.68085, exact match 0.55682: fifth of seven.
264 requests, zero failures/retries, 1,677,703 input / 62,304 output tokens;
dated public gateway estimate USD 0.070463526, excluding tiny preflight.
The first invocation omitted explicit trace kwargs: original per-call event
logs were consolidated without repeating paid calls. Checkpoint probabilities,
usage, latency and response IDs are intact; deterministic requests were
reconstructed, but original full HTTP debug envelopes were not captured.
Recovery provenance is disclosed in `trace-recovery.json`. Source human labels
and both reference backups are byte-identical. Separate `ranking-with-jev.json`
preserves the original six-model ranking. Ten experimental contract tests pass.
Implementation: [Jev benchmark plan](superpowers/plans/2026-10-02-jev-011-benchmark.md).

B2 ablation — completed 2026-10-02: user requested fresh 011 runs for DeepSeek
V4 Flash/high, DeepSeek V4.1 Flash/high and Qwen 3.8 Flash/high without B2.
The existing `reflect_topics(..., use_b2=False)` implementation is used unchanged;
43 B3 tests passed, including disabled-signal reads and checkpoint isolation.
Runs are separate under `tmp/runs/benchmark-011-no-b2-20261002/`, with models
sequential, one in-flight request, five-second post-response spacing and
30-second cooldown on HTTP 429. Preserve original assisted-run results and use
the same frozen source, taxonomy, base prompt, output budgets and offline reference.
All three completed 18/18 batches. DeepSeek V4 Flash: F1 0.71624 → 0.74694,
estimated USD 0.06946948, 18 calls, no retries. DeepSeek V4.1 Flash: F1
0.71343 → 0.75102, USD 0.20250196, 18 calls, no retries. Qwen 3.8 Flash:
F1 0.69474 → 0.72727, USD 0.03568989, 19 calls including one validation retry.
All new-run costs have recorded usage, unlike the incomplete historical cost
coverage. The 55 request snapshots verify empty proposals and no signals files.
Human labels and both frozen backups are byte-identical; original assisted
results remain untouched. Offline comparison and per-model disagreements are
saved under the new root. All three improved on this one document, but these
single draws do not isolate stochastic variation or prove a corpus-wide effect.

Jev B2 ablation — completed 2026-10-02: same native per-item questions and
0.5 cutoff as the earlier Jev run, but no B2 signals are read or supplied.
Separate run ID `jev-1-13-no-b2` under the existing ablation root; 264 source
passages, one in-flight request, five-second spacing, 30-second HTTP 429 cooldown,
bounded retries, debug HTTP exchanges and hash-keyed checkpoints. Earlier Jev
decisions and the three-model comparison remain unchanged. Offline scoring
wrote `comparison-with-jev.json` after completed inference. All 264 passages
completed without failed calls; 264 request snapshots verify empty proposals.
F1 0.68817 with B2 versus 0.68632 without; precision 0.67917, recall 0.69362.
Estimated cost USD 0.070154154, fully accounted, excluding separate preflight.
Human decisions and frozen redundant backups remain byte-identical. Jev's
single-run difference is essentially flat, unlike the improvements observed
for the three generative models; do not infer a corpus-wide causal effect.

Joint A10/B2 ablation — completed 2026-10-02: requested 011 repeats for DeepSeek
V4 Flash/high, DeepSeek V4.1 Flash/high and Qwen 3.8 Flash/high. Use existing B1
`build_chunk_document(canonical, hierarchy=None)` and B3 `use_b2=False` paths;
no production API change or repeat Docling conversion. Frozen canonical JSON
rebuild verifies all 264 source IDs, wording, pages, 29 chunk memberships and
atomic groups equal prior runs, while reconstructed heading paths are empty.
Saved requests verify neither A10 heading context nor B2 proposals are supplied.
Separate root `tmp/runs/benchmark-011-no-a10-no-b2-20261002/`; sequential models.
DeepSeek runs retain one in-flight request. Per the user's subsequent request,
Qwen used `max_concurrency=4`, with thread-safe five-second request-start
spacing, post-response spacing and bounded retries. Handoff waited for the
active model to finish; completed calls/checkpoints were reused without calls.
Retain historical assisted and B2-only-disabled results; score after each
completed model against the same frozen human reference without leaking labels.
Final both-disabled F1/cost estimates: V4 68.61%/$0.055541; V4.1
65.41%/$0.148170; Qwen 64.35%/$0.026385. B2-only-disabled F1 was respectively
74.69%, 75.10% and 72.73%. Both-disabled calls/retries: 13/1, 12/0 and 12/0;
all new-run costs are accounted estimates. Historical both-enabled costs have
1, 3 and 2 unknown-cost calls respectively. All 264 reviewed passages and
2,751 reviewed topic decisions use the same reference; active human labels
and both redundant backups remain byte-identical (SHA-256 `2594e629...ae095`).
Saved comparison: `tmp/runs/benchmark-011-no-a10-no-b2-20261002/offline-evaluation/comparison.json`.
These are single-document observations, not a causal accuracy guarantee:
removing heading context also changed size-bounded packing from 18 to 12
batches. Qwen completed in 154.55 seconds with four workers. Experimental
runner pacing checks plus B3 regression tests: 45 passed. No production
default, source document or human label changed for this benchmark.

Shared transport increment: C6 Qwen Messages and Responses/Chat `xhigh` are
implemented. All five requested model/effort combinations passed tiny live
checks; estimated combined cost USD 0.00025185 from 262 input/241 output tokens.
Logs: `tmp/runs/model-effort-checks-20261001/`. Full suite: 242 passed.
No agreement benchmark or human-label write was performed. Messages high is an
explicit 16k thinking-budget mapping, not a native provider effort guarantee.

Contract definitions update: implemented taxonomy/rules/definitions v2 and
per-topic human review coverage. Verified all 163 existing saved records against
two byte-identical backups; originals remain unchanged. Legacy decisions keep
labels, notes, revisions and timestamps; new-category absence remains unknown.
Stale taxonomy browser saves are rejected. Full suite: 233 passed.
Progress correction: existing saved reviews remain completed when topics are
added. No re-review badge or forced return to old passages; per-topic coverage
remains available for evaluation without resetting the user's progress.
Plan: [Contract definitions](superpowers/plans/2026-10-01-contract-definitions.md).

- Implemented as a separate localhost HTML app; approved eight-document queue,
  source PDF page/HTML preview, passage text/tables/context, multi-label controls,
  Save & next, previous/next, progress, reload and JSON export.
- Nine focused tests and 184 full-suite tests passed. Browser checks covered
  multi-label saves, reviewed-empty saves, navigation and reload using disposable
  labels; the actual human store remains unlabelled. Original PDF rendering works.
- Ground truth stays in `evaluations/ground_truth/`. B3 requests remain identical
  before/after human saves; human-label JSON is rejected as pipeline input.
- Plan: [Human annotation](superpowers/plans/2026-10-01-human-topic-annotation.md).
- Model scoring and any passage-level B3 redesign remain separate work.

### B3 bounded concurrency — 2026-10-01

- 175 integrated full-suite tests passed, including 14 new parameterized B3
  concurrency cases, a parallel C snapshot-identity test and 4 saved-review
  exchange-correlation/boundary-pairing checks.
- `max_concurrency` defaults to 5; positive integers are required, with 1
  providing sequential execution. Batching, v2 prompt, taxonomy, schema and
  model overrides are unchanged. Concurrency does not affect checkpoint reuse.
- Fake-client barriers/events prove overlapping calls bounded at 2, 3 and 5,
  default concurrency, source-order results after out-of-order completion,
  per-batch retry limits, sequential equivalence, failure/resume and preservation
  of the last completed output. No paid API calls were made.
- Failure stops scheduling; already running calls may complete and checkpoint.
  Final output requires all batches. Copied tracing contexts retain B3/C span
  ancestry, JSONL writes are synchronized, and unique attempt IDs correlate
  request/response/validation snapshots. Reserved `_trace` metadata identifies
  raw C exchanges, and the reviewer pairs C boundaries by span rather than
  independent latest values. Telemetry restart analytics remain
  deferred; this change adds durable exchange IDs without altering that summary.

### B3 topic-definition refinement — 2026-10-01

- 156 full-suite tests passed. New checks prove every approved topic definition
  reaches B3 and edits to definitions invalidate its validated checkpoints.
- `b3-reflection-v2` uses shared `credit-topic-definitions-v1` meanings with
  explicit boundaries. B2 rules, topic IDs, and B4 indexing remain unchanged.
- The saved Amerigo run used v1: B2 proposed 98 chunk-topic assignments; B3
  retained 51, removed 47, and added 9, leaving 60. B4 preserved all B3 labels
  and citation sets across all 29 chunks. Agreement is not accuracy.
- No paid v2 rerun yet. The HTML still shows the original saved run; manually
  reviewed additions/removals and a fresh v2 comparison remain next steps.

### Saved-run human review — 2026-10-01

- 154 full-suite tests passed, including 12 review tests for saved-file loading,
  path restrictions, missing-data behavior, source wording/pages, heading
  resolution, canonical table cells, unclassified chunks, safe script embedding with punctuation
  round-tripping, and distinct argument versus artifact snapshots.
- Real Amerigo export contains 29 chunks, 9 final interest chunks and 2
  unclassified chunks. Browser checks covered A artifact selection, B1/B2/B4
  views, source-citation focus, chunk navigation, C transport snapshots,
  pending-stage display, narrow-panel switching and desktop side-by-side layout.
- Snapshot content came entirely from the existing run. No new conversion,
  model calls or source edits; exported HTML contained no API key.
- This is read-only saved-run review, not live progress tracking or persisted
  reviewer judgments. A1–A11 were not independently instrumented in that run.

### B3/B4 and Stage C — 2026-10-01

- 142 full-suite tests passed. New checks cover routing, secret masking,
  debug snapshots, malformed provider envelopes, strict taxonomy/citations,
  exact chunk coverage, parent topics, batching, invalid-output/transient retries,
  auth failure without retry, checkpoint resume after partial failure,
  settings/input invalidation, model-substitution rejection, deterministic B4
  order including inherited headings, and local analytics.
- One live synthetic B3/B4 run returned `gpt-5.6-luna` and `effort=high`:
  423 input tokens, 110 output tokens (including 53 reasoning tokens), one
  request, 3.16 seconds. Interest and maturity labels cited the correct source
  items. These are wiring checks, not a corpus classification benchmark.
- The gateway returned no actual billed cost. Its recorded attempt remains
  unknown; the subsequently verified 2026-10-01 Luna rate snapshot estimates
  this usage at USD 0.0002166, not a billing assertion. Unknown models/tiers
  remain unknown unless explicit rates are supplied.
- Responses is live-verified; Chat Completions has fake-HTTP coverage only.
- Debug capture is available across existing and new public pipeline APIs.
  Local events and snapshots are under ignored `tmp/runs/`; keys never logged.
- Phoenix deferred. B5/B6 and Stage D are not implemented. Source corpus and
  existing staging imports were not modified; no paid corpus sweep performed.

## B2 build entry — 2026-10-01

- **Status:** Implemented.
- **Outcome:** Versioned eight-topic heuristic classification with PIK toggle
  and call-protection subtopics, unscored heuristic signals, source IDs,
  exact matched wording, and provisional labels for every B1 chunk.
- **Dependency:** B1; B3's LLM reflection is now implemented.
- **Plan:** [B2 topic signals](superpowers/plans/2026-10-01-b2-topic-signals.md).
- **Verification:** 29 focused tests and 98 full-suite tests passed. Real B1
  artifacts produced 180 PDF classifications (3 unmatched) and 11 HTM
  classifications (0 unmatched); every signal's item IDs resolved.
- **Observed limitation:** Common role and rate words label many chunks. These
  are unscored initial guesses, subject to B3's LLM reflection.


### A5 PDF hierarchy configuration — 2026-09-30

- `uv run --frozen pytest -q`: 24 tests passed.
- The real `convert_document()` path converted
  `raw_documents/pdf/032_d35588dex101.pdf` with conversion profile
  `docling-json-v2-rapidocr-en-heading-hierarchy`.
- Its manifest recorded hierarchy inference and parsed-page generation as
  enabled for PDF; HTML tests recorded both as disabled.
- The canonical export contained four `section_header` items across levels 1
  and 2, confirming the built-in Docling stage ran.
- The source SHA-256 remained
  `4a04d3830220aee2f07a2074d42a334141e6fe6d7bbc05d15221c2b1e9ecce13`.

### A10 pure transformation — 2026-09-30

- `uv run --frozen pytest tests/test_hierarchy.py -v`: 17 tests passed.
- `build_hierarchy_sidecar()` traverses canonical body/group references without
  loading Docling or touching disk. It preserves reading order, item IDs,
  container ancestry, generic heading paths, and canonical page provenance.
- Exact tests cover `no_headings`, `flat_levels`, `skipped_levels`, and
  `non_monotonic_pages`. Unresolved references, group cycles, malformed heading
  levels, and conflicting `self_ref` values fail validation.
- A read-only check successfully processed all four existing canonical
  artifacts, ranging from 38 to 2,863 reading-order items.
- A10 is **Implemented** and is now invoked by A11 after canonical
  serialization.

### A11 Stage A integration — 2026-09-30

- `UV_CACHE_DIR=.uv-cache uv run --frozen pytest -q`: 46 tests passed.
- `tests/test_conversion.py` verifies deterministic sidecar persistence,
  manifest-last completion, enriched artifact paths, and cache invalidation for
  missing, malformed, mismatched-source, or unsupported-schema sidecars.
- Four materially different PDFs completed with all four artifacts and valid
  source-linked sidecars:
  - `032_d35588dex101.pdf`: 80 reading-order items, 0 tables, 1
    `skipped_levels` warning;
  - `011_credit_agreement.pdf`: 264 reading-order items, 7 tables, 5
    `skipped_levels` warnings;
  - `002_Facility_Agreement.pdf`: 2,863 reading-order items, 9 tables, 14
    `skipped_levels` warnings; and
  - `051_ACCO_Brands_Third_Amended_Credit_Agreement.pdf`: 1,908
    reading-order items, 23 tables, 20 `skipped_levels` warnings.
- The facility agreement was regenerated from an empty cache under conversion
  profile `docling-json-v3-rapidocr-en-hierarchy-sidecar-v1`; a repeated call
  returned `cached=True` without changing any artifact modification time.
- The long composite filing produced a Docling table-matching warning for 3 of
  203 PDF cells. Conversion and hierarchy validation still completed, and the
  warning remains a recorded parser limitation rather than a document-specific
  repair rule.

### B1 page-first chunking — 2026-09-30

- `UV_CACHE_DIR=.uv-cache uv run --frozen pytest tests/test_chunking.py -q`:
  23 focused tests passed.
- `UV_CACHE_DIR=.uv-cache uv run --frozen pytest -q`: 69 tests passed.
- Tests cover source rendering, table grids, page boundaries, same-page splits,
  atomic multi-page lists and tables, page-less attachment, heading-aware HTML
  fallback, exact-once reading order, deterministic neighbor links, malformed
  provenance rejection, atomic persistence, and cache invalidation.
- `002_Facility_Agreement.pdf` produced 180 page-first chunks covering all
  2,863 source items exactly once, including 158 chunks with explicit list
  groups and 9 table items. Five chunks spanned pages because atomic source
  structures crossed page boundaries; no chunk exceeded 12,000 characters.
- `012_tmb-20250627xex10d1.htm` produced 11 page-less chunks covering all
  1,523 source items exactly once. Its largest chunk contained 11,998
  characters and no page number or coordinate was invented.
- Repeated public API calls returned `cached=True` for both documents without
  changing artifact modification times.

## A10 transformation acceptance summary

- `document.docling.json` is byte-for-byte unchanged by A10.
- The returned hierarchy mapping has an explicit schema version and source
  SHA-256.
- Text and table entries refer back to canonical Docling item IDs.
- Heading paths use generic numeric depth; they do not require the agreement to
  use words such as *Article*, *Section*, or *Clause*.
- Warning codes are limited initially to `no_headings`, `flat_levels`,
  `skipped_levels`, and `non_monotonic_pages`.
- Missing or cyclic references fail validation instead of producing a plausible
  but untrustworthy hierarchy.

## Optional A10 acceptance — 2026-10-02

- Default conversion skips A10 and finalizes three artifacts; explicit
  `use_hierarchy=True` retains the historical four-artifact mode and caches.
- B1 traverses canonical references without rebuilding heading paths in off
  mode. Both modes pass through B4 and saved-run review with B2 on or off.
- Modes have separate directories, profiles and fingerprints. Enabled missing
  sidecars fail rather than silently becoming disabled. Annotation preparation
  remains explicitly enabled; no corpus or ground-truth data was changed.
- Saved 011 produced identical 29 chunks and 264 source items in both modes:
  text, page provenance, order and atomic membership stayed unchanged, while
  disabled heading paths were empty. No LLM calls or accuracy claims.
- Verification: `uv run --no-sync python -m pytest -q`: 298 passed.
  Independent review found no critical/important issues; `git diff --check`
  passed. See the optional-A10 plan for implementation details.

## A11 integration acceptance summary

- `document.hierarchy.json` persists the A10 mapping deterministically.
- Enabled cache completeness requires the sidecar and matching profile;
  disabled mode requires its explicit manifest declaration instead.
- Stage A returns a `ConversionArtifact` that includes the sidecar path only
  after the manifest has been finalized successfully.
