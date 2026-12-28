# Credit Agreement Parser — Project Instructions

## Mission

Build a system that accepts a credit agreement PDF and returns structured JSON. Target information includes:

- Borrower and lender details
- Interest terms and interest-payment terms
- Principal, repayment, and amortization terms
- Call protection
- Covenants and other material agreement terms

LLMs are intended to participate in topic classification and legal-term extraction. The current architecture is a staged pipeline; autonomous-agent or hybrid orchestration remains an open later decision and must not be assumed.

## Current Architecture Snapshot

The authoritative numbered architecture and implementation status live in `docs/conversion_pipeline.md`. Preserve its conventions:

- Solid boxes and arrows are implemented and tested.
- Dashed boxes and arrows are pending.
- Purple boxes are LLM or other cognitive steps.
- Sequential canonical IDs (`stages.py`) follow execution order:
  - **Stage 1 (`S1`, `S1.1`–`S1.11`, `S1.3a`)**: Convert *(legacy `A`, `A1`–`A11`, `A3.1`)*
  - **Stage 2 (`S2.1`–`S2.5`)**: Chunk (`S2.1`), LLM classify (`S2.2`), Topic map (`S2.3`), Retrieve (`S2.4`), Package (`S2.5`) *(legacy `B1`–`B5`)*
  - **Stage 3 (`S3.1`–`S3.4`)**: Definitions LLM index (`S3.1`), Validate/save (`S3.2`), Match (`S3.3`), Bounded lookup (`S3.4`) *(legacy `E1`, `E1.1`, `E2`, `E3`)*
  - **Stage 4 (`S4.1`–`S4.4`)**: Orchestrate (`S4.1`), 4 Specialists (`S4.2`), Validate (`S4.3`), Persist (`S4.4`) *(legacy `D1`–`D4`)*
  - **Shared (`LLM`)**: Cross-cutting OpenCode LLM Gateway *(legacy `C`; diagram `LLM.1`–`LLM.6`)*
- On-disk cache/checkpoint paths (`tmp/converted/`, `tmp/stage_b/`, `tmp/stage_d/`,
  `a10-disabled/`, `stage-b-v2/`, `b2-checkpoints/`, `e1-checkpoints/`) and
  `pipeline_layout='stage-b-v2'` stay unchanged so zero existing caches or paid
  checkpoints are invalidated. Readers (`tracing.py`, `review.py`,
  `workbench_data.py`, `workbench.py`, `workbench.html`, `review.html`) accept
  both canonical `S1–S4`/`LLM` and legacy `A/B/E/D/C` saved runs, while
  preserving historical unmarked runs (`B2` heuristics, `B3` classification,
  `B4` map). Preserve historical plans and evaluation reports untouched.

Implemented Stage A behavior currently includes:

- Python 3.11 and uv-based development.
- `convert_document(path)` support for PDF, HTML, and HTM input.
- Local Docling conversion, with English RapidOCR available for PDFs.
- A5's Docling PDF pipeline includes heading-hierarchy inference and parsed-page
  generation, recorded in the manifest and conversion profile.
- Gzip magic-byte detection and temporary decompression for compressed SEC `.htm` files.
- Canonical JSON, Markdown and final manifest under
  `tmp/converted/<source-sha256>/` by default, including versioned
  `document.hierarchy.json`: A10 defaults on. Explicit
  `convert_document(..., use_hierarchy=False)` writes three artifacts under
  `tmp/converted/<source-sha256>/a10-disabled/`.
- A development-only cache shortcut keyed by source SHA-256 and conversion
  profile/mode that validates three disabled-mode or four enabled-mode artifacts.
  Disabled manifests explicitly declare the sidecar disabled and its filename
  null; `hierarchy_json_path=None`. Never bypass a missing enabled sidecar.
- A10's pure, independently tested canonical-JSON hierarchy transformation in
  `hierarchy.py`.
- A11's integration of A10 after canonical serialization, deterministic
  sidecar persistence, manifest-last completion boundary, and enriched
  `ConversionArtifact` return contract.

Implemented Stage B behavior currently includes:

- B1's pure `build_chunk_document()` transformation and public
  `build_chunks(conversion_artifact)` persistence wrapper in `chunking.py`.
- Separate schema-versioned output under
  `tmp/stage_b/<source-sha256>/document.chunks.json` when enabled, or its
  `a10-disabled/` subdirectory when disabled, separate from Stage A artifacts.
- Page-first PDF chunks, a 12,000-character heading-aware fallback for
  page-less HTML, and no overlapping source items.
- Atomic canonical leaves, tables, and explicit Docling lists, with original
  and normalized source wording, page provenance, A10 heading paths, container
  ancestry, deterministic chunk IDs, and neighbor links.
- A development cache keyed by source identity, chunking profile/mode, canonical
  JSON hash and nullable hierarchy hash. B1's canonical-reference fallback
  retains reading order, original content, pages and container/list ancestry
  with empty heading paths; it never invokes the A10 builder. B2/B3 and
  saved review support either mode. Human annotation explicitly enables A10 to
  keep existing catalogs stable. A5 inference is unchanged; this toggle is not
  a fix for fragmented text or an accuracy claim.

For A10:

- Preserve Docling container ancestry, reading order, generic numeric heading paths, and canonical page provenance.
- Keep `document.docling.json` canonical and unchanged; do not build a replacement document or custom PDF-layout parser.
- Treat hierarchy as optional context that can never discard, reorder, or summarize source content.
- Limit initial hierarchy warnings to `no_headings`, `flat_levels`, `skipped_levels`, and `non_monotonic_pages`.
- Treat broken references, malformed heading levels, and cycles as errors rather than warnings.

B1, B2 and B3 are implemented. `reflect_topics(chunks, *, ...)` performs
B2 LLM passage classification directly from B1 source chunks: DeepSeek V4.1 Flash/medium by default
(OpenCode retired `deepseek-v4-flash`), up to five chunks/24,000 evidence characters per batch,
explicit `core_item_ids`, verified item citations, strict `json_schema` output,
bounded retries with sanitized `validation_feedback` on attempt 2, and hash/settings-keyed
validated checkpoints. Current APIs remove
`classify_chunks`, `TopicSignalsArtifact`, phrase rules, signals inputs and `use_b2`.
The shared versioned flat nine-topic vocabulary (`credit-topics-v3`, folding
legacy `interest_and_fees.pik_toggle` into `interest_and_fees` and
`repayment_and_prepayment.call_protection` into `repayment_and_prepayment`)
lives in `topic_taxonomy.py`, with read-only v1/v2 compatibility for saved
classifications, topic maps, retrieval, Stage 4 extraction, and human annotations.
Profiles/results and checkpoint identity declare `pipeline_layout='stage-b-v2'`;
current checkpoints use `b2-checkpoints` and never silently reuse historical ones.
Current classification/map files live under `tmp/stage_b/<source-sha256>/stage-b-v2/`
or `<source-sha256>/a10-disabled/stage-b-v2/`; B1 retains its parent location and
historical classifier/map files remain untouched.

Independent batches run with configurable `max_concurrency=5` by default;
`max_concurrency=1` runs sequentially. Each batch has at most two attempts.
Failure stops scheduling, preserves successful in-flight checkpoints, and never
finalizes partial output. Classifications remain in source order; concurrency
does not invalidate policy checkpoints. Copied trace contexts and serialized
JSONL writes preserve batch/attempt attribution, with unique debug attempt IDs.
Sanitized `_trace` snapshot metadata retains run/span/stage/batch/attempt
identity. The saved reviewer pairs B2 exchanges by attempt ID and C boundaries
by span ID; it must not pair concurrent calls by log adjacency.
B2's `b2-passage-classification-v1` prompt consumes shared, versioned topic definitions
from `topic_taxonomy.py`; definition hashes invalidate checkpoint
reuse independently of unchanged topic IDs.
No possible-label bucket or Jev/verifier layer. B3's
`build_topic_map()` validates classifications and persists a deterministic
topic-to-passage index, not summaries. B4/B5 are implemented through
`retrieve_evidence(topic_map, chunks, *, topics, conversion=None, ...)`.
Only approved taxonomy IDs are accepted; downstream extraction owns cognitive
topic resolution. Retrieve all exact mapped groups without ranking/truncation;
return empty matches explicitly. B5 resolves original evidence/context wording,
pages, headings and containers. Tables require matching hash-verified canonical
Stage A JSON. No new model call, no source rewrite, no question interpretation.
New schema-v2 maps bind semantic B1 JSON with `chunks_document_sha256`; old
schema-v2 maps must be rebuilt offline by B3. Schema-v1 remains reviewer-only
and is not reinterpreted. Request-specific packets persist adjacent to the map
under `evidence/<request-hash>/document.evidence.json`; basic/debug traces cover
B4/B5 and the `topic_evidence` composition. No cache shortcut initially.

The original passage-level refinement (historical B3/B4 numbering) is documented in
`docs/superpowers/plans/2026-10-01-b3-b4-passage-evidence.md`.
Keep B1 packaging unchanged; use the existing B2 call to select coherent
topic-specific groups with separate direct-evidence and supporting-context
IDs, then let B3 index them. Schema-v2 outputs are `document.topic-passages.json`
and `document.topic-passage-map.json`; historical schema-v1 citations and files
remain unchanged and readable, not reinterpreted as passage roles. Default
`boundary_context_groups=1` supplies neighboring atomic groups without text
truncation; every group needs core direct evidence and canonical per-target
scope. Packet/schema/boundary hashes invalidate checkpoints; B3 recomputes
provenance and deduplicates exact groups only. The reviewer foregrounds original
evidence with separate expandable context, full chunks and heading/page metadata.
Do not add another classification layer without approval.

The shared paragraph/table source-item resolver is deferred in the backlog.
The narrow B2/B3 neighbor-table handoff is implemented through optional
`conversion=`: validate source/canonical hashes and use B1's native table renderer
for missing neighbor text only. B3 binds the same canonical input and packet hash;
runner wires both and exposes `classification_max_concurrency=5` by default.
Core tables use B1 joined content; absent/mismatched selected table context remains
an explicit pre-call input error. Do not silently discard it or expand into an
unapproved whole-neighbor-chunk fallback. B1 and canonical Stage A stay unchanged.

Stage C is a cross-cutting LLM interface, not a sequential document-processing stage. It routes OpenCode requests through explicit, tested model-to-API mappings. The agreed default is `gpt-5.6-luna` with medium reasoning, with call-time overrides for model, reasoning effort, and API style. Support Responses, Chat Completions and Qwen Messages adapters. Qwen Messages supports none/high; high maps explicitly to a 16,000-token thinking budget with a 32,768 total output cap. Reject unsupported Messages tiers. Responses/Chat accept xhigh without substitution; Claude support is not required. Every purple LLM box uses this shared transport contract with its own system prompt, evidence, and response schema; do not route document artifacts through C in the pipeline diagram.

Stage C's `OpenCodeClient` is implemented with protocol-aware OpenCode inference
routing (`https://opencode.ai/inference/openai/v1` for Responses/Chat Completions
and `/inference/anthropic/v1` for Messages while keeping `OpenCodeSettings.base_url`
compatible), strict `json_schema` enforcement (stripping wire regex `pattern` for
constrained decoders while retaining Python Pydantic validation), `300s`/`32768`
defaults, and dated `2026-12-16` DeepSeek V4.1 Flash / V4 Pro catalog pricing.

Stage E (`definitions.py`: `E1`, `E1.1`, `E2`, `E3`) is implemented: `E1` indexes
defined terms from `contract_definitions` passages once per document (`deepseek-v4.1-flash`,
checkpointed/cached, zero-LLM fast path when empty, with adaptive timeout splitting
into deterministic `-s1`/`-s2` checkpoints and single-group effort step-down), `E1.1` validates citations and
attaches original B5 wording, `E2` matches relevant definitions (+ 1-hop cross-refs)
to each specialist's clauses, and `E3` supports bounded on-demand lookup with explicit
`not_found` flagging.

Stage D's fixed Python orchestrator is implemented through
`extract_credit_terms(topic_map, chunks, *, conversion=None, ...)` and the
`credit-extract` CLI (`__main__.py`). Four bounded specialists cover the full mission:
`core_terms` (parties, corporate links, facilities, interest/fees) runs first, then
`maturity_repayment` (maturity/extension, repayment/amortization, call protection),
`covenants` (financial, affirmative, negative, reporting), and `security_defaults`
(guarantees/collateral, events of default/remedies) run in parallel with cross-referenced
party/facility IDs, Stage E definitions, and strict D3 validation. Validated per-specialist
outputs persist under `<execution_dir>/specialists/` to support explicit opt-in
`resume_execution_dir` recovery after partial failures while normal `run_pipeline(..., reuse_cache=True)`
calls still run fresh Stage 4 extraction. Defaults are DeepSeek V4 Pro/high; `specialists=(...)`
supports targeted subsets.

The latest live OpenRouter validation of the compacted pipeline (`s2.2-compact-v1`,
`s3.1-compact-v1`, `s4.2-compact-v2`) and flat 9-topic `credit-topics-v3` taxonomy
is recorded in `docs/evaluations/2026-12-28-openrouter-compaction-and-v3-eval.md`:
4/4 golden documents (`011`, `010`, `057`, `012`) completed under `sys.addaudithook`
isolation for \$2.22660 total cumulative billed USD (vs. \$3.00 cap; -65.5% vs. Dec 19
OpenCode cumulative, -59.9% input tokens, `057` Form 8-K indenture bleed 41→0, `010` 22/22,
`057` 19/19, 1,134/1,134 citations resolved, 0 leaked hidden reasoning keys).
Earlier evaluations are preserved in
`docs/evaluations/2026-12-20-precision-fixes-and-heldout-battletest.md`,
`docs/evaluations/2026-12-19-golden-full-architecture-8of8.md`, and
`docs/evaluations/2026-12-16-golden-full-architecture.md`.

The earlier eight-source end-to-end evaluation is preserved in
`docs/evaluations/2026-10-06-golden-end-to-end.md`.

## Source Documents

- `raw_documents/pdf/` and `raw_documents/htm/` are the preserved source corpus and ground truth.
- Treat source documents as immutable. Do not delete, rename, overwrite, or silently transform them.
- Put generated text, intermediate files, and extraction results outside `raw_documents/`.
- Ask before adding, replacing, or removing corpus documents.

## Extraction Quality

- Keep evidence with extracted facts when available: document, page, section, and concise source excerpt.
- Distinguish missing, uncertain, and not-applicable values; do not invent values or confuse absence with zero or false.
- Prefer transparent normalization while retaining source wording needed to verify the result.
- Avoid document-specific hardcoding. Check behavior across materially different agreements before treating a rule as general.

## Working Method

- Work in small, reviewable steps; define and validate one outcome at a time.
- For material behavior or architecture changes, clarify requirements and agree on a short design before implementation.
- Keep PDF parsing, legal-term extraction, LLM reasoning, JSON validation, and evidence capture as independently testable concerns where practical.
- Use representative documents and regression checks as the corpus grows; report uncertainty and observed failure cases.
- Do not treat a pending diagram component as implemented until its acceptance checks pass and the diagram and backlog are updated.
- Do not select a final extraction schema or agent topology before evidence and user agreement support that decision.

## Build Tracking

Whole-pipeline execution controls: `run_pipeline(..., reuse_cache=True)` is the
default; `reuse_cache=False` isolates the complete A/B/D chain under a new
`tmp/executions/execution-*/` tree, preserving old caches/checkpoints/results.
The workbench exposes the same boolean. D extraction is not cached/replayed.
Every top-level trace invocation has a fresh `execution_id`, inherited by
nested stages and copied concurrent contexts. Events and debug `_trace` carry
it; analytics correlates failures by execution/span/attempt and adds
`by_execution_id`. Latest-execution stage/batch projections do not erase history.
Legacy traces lacking the ID remain readable. Do not identify executions by
`run_id` alone or make paid calls merely to test these controls.

The saved-run HTML reviewer (`review.py` / `review.html`) is read-only and
separate from pipeline execution. Use actual logged A/B1–B3/C inputs, outputs
and events; join item IDs to original text/pages/table cells/heading context.
Current B2/B3 review uses final citations; historical unmarked runs retain
old B2 saved rule matches and B3/B4 labels, and
unclassified chunks stay visible. Never substitute sample data or infer
unrecorded substep progress.

The local `workbench.py` / `workbench.html` runs real Stage 1–4 jobs and reuses
the read-only reviewer. Launch with `uv run --no-sync python -m
credit_agreement_extractor.workbench --port 60900` (optional `--trace-root`);
open `http://127.0.0.1:60900`.
Only registered corpus PDFs are accepted. One background document job and an
exclusive controller lock prevent competing execution/restart recovery.
Launch requires a same-origin token-bearing POST; selection/polling never starts
work. UI defaults are `S2.2` Flash/medium, `S4.2` Pro/high, `S1.10`/debug on,
plus selectable `provider` (`opencode` | `openrouter`, defaulting to `LLM_PROVIDER`)
with preset canonical models or custom OpenRouter `vendor/model` slugs and
`gateway`/`upstream_provider`/reported-vs-estimated cost surfacing.
The general `LLM` Gateway configuration is unchanged. Source files and human
labels remain untouched.
Actual `S1.1`–`S1.11` boundaries (and legacy `A1`–`A11`), including
cache/format/hierarchy skips, feed progress; `S1.5`/`S1.6` configure, `S1.8`
converts. Never fabricate Docling per-page percentages.
Saved layouts keep historical stage IDs for unmarked pre-`stage-b-v2` runs and
normalize legacy `stage-b-v2` runs seamlessly onto the `S1`–`S4` + `LLM` rail;
live debug-off events still refresh.
Artifacts, model attempts, `S4.3` diagnostics and original cited source pages are
inspectable. Never expose credentials or hidden reasoning. Phoenix remains deferred.

- `docs/conversion_pipeline.md` is the authoritative architecture and status diagram.
- `docs/build_backlog.md` is the registry for agreed but unimplemented components.
- `docs/superpowers/plans/2026-09-29-a10-hierarchy-sidecar.md` is the approved A5/A10/A11 implementation plan.
- `docs/superpowers/plans/2026-09-30-b1-page-first-chunking.md` is the approved B1 implementation plan.
- `docs/superpowers/plans/2026-10-01-b3-topic-reflection.md` records the B3/B4 and local telemetry build.
- When a tracked component begins or finishes, update the backlog and pipeline diagram in the same change.

## Human ground truth boundary

The separate `annotation.py` / `annotation.html` app reviews the approved sources
in `evaluations/golden_documents.json`. Human passage labels persist only under
ignored `evaluations/ground_truth/`. Never read these labels in conversion,
chunking, classification, mapping, model transport, prompts, retrieval, or
extraction. Candidate runs use only source artifacts, shared taxonomy and source
evidence. Evaluation scoring may compare saved results with human labels only
after model execution. Do not seed classification or a model request with reviewed labels.
Unreviewed passages are not negative labels. Keep source/catalog fingerprints
and taxonomy versions attached to all human decisions.
Taxonomy v2 adds `contract_definitions`. Preserve legacy v1 labels and all
record fields; `reviewed_topics` explicitly records coverage. Old reviews do
not establish a negative for the new category. Loading is read-only; saves
require current taxonomy and revision checks. Never reset human review data
when changing the taxonomy. Back up and verify existing records first.

## Project Note

The eight-source end-to-end evaluation is recorded in
`docs/evaluations/2026-10-06-golden-end-to-end.md`. Original default attempts
failed on table context, then the documented DeepSeek Chat route returned 404.
An explicitly announced Luna medium/high Responses variant completed 1/8;
011 matched 14 provisional facts, while 83 facts remain unassessed after failures.
229 working-variant requests cost an estimated $0.632514; diagnostic/route-failed
attempts are separate with unknown-cost caveats. All 261 document request bodies
passed independent source-only reconstruction. This does not change production
model defaults or establish overall extraction accuracy. Preserve 192 validated
checkpoints; new JSON-output/scope changes require their own controlled evaluation.

Maintain project context in the Obsidian note: [Credit Agreement Parser](file:///Users/ashrit/Library/Mobile%20Documents/iCloud~md~obsidian/Documents/Obsidian_ashrit/Projects/Credit%20Agreement%20Parser.md).
