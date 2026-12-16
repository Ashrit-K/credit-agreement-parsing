# Document Conversion and Extraction Pipeline

This document is the authoritative view of the credit-agreement pipeline. The
diagram distinguishes what exists today from the architecture we have agreed to
build next.

## Python entry point

```python
from credit_agreement_extractor import build_chunks, convert_document

artifact = convert_document("raw_documents/pdf/example.pdf")
chunks = build_chunks(artifact)

print(artifact.docling_json_path)
print(artifact.hierarchy_json_path)  # A10 enabled by default; opt out with use_hierarchy=False
print(artifact.markdown_path)
print(artifact.manifest_path)
print(chunks.chunks_json_path)
```

The default output root is `tmp/converted/`. Each source is placed in a folder
named with its SHA-256 fingerprint. Callers do not calculate or supply this
fingerprint: the function calculates it from the source bytes. Repeating a call
with identical source bytes reuses a complete cached conversion only when its
conversion-profile identifier also matches the current settings.

The cache short circuit is currently a development optimization. A10 is
optional and enabled by default under `tmp/converted/<source-sha256>/`.
Explicit `use_hierarchy=False` outputs live under
`tmp/converted/<source-sha256>/a10-disabled/`. Mode-sensitive profiles and
manifest declarations prevent cross-mode reuse. Enabled mode requires all four
files and a valid schema-version-1 sidecar with the same source fingerprint;
disabled mode requires three files and an explicitly disabled sidecar record.
Production cache policy remains a separate decision.

The composed `run_pipeline(..., reuse_cache=False)` API and workbench **Reuse
cache** toggle implement explicit full reruns. Fresh invocations allocate a
unique `tmp/executions/execution-*/` artifact tree (or the equivalent under an
explicit generated root), so A runs through A4–A11 and B2 cannot read old
checkpoints. All new artifacts remain in that tree; no existing cache is deleted
or overwritten. Default `reuse_cache=True` retains the A3.1 shortcut and B2
checkpoint reuse, but D still extracts rather than replaying an old result.
This is an execution control, not a new numbered processing stage.

Each top-level trace has its own `execution_id`; nested stages and concurrent
calls inherit it. Events/debug metadata preserve the ID and analytics groups
costs, calls and failures by execution as well as by run/model. Restarted runs
cannot contaminate later calls with old failures. Workbench stage/batch progress
uses the latest execution, with all historical events and snapshots retained.
Legacy records without execution IDs remain readable. See the
[execution-controls plan](superpowers/plans/2026-10-04-execution-controls.md).

## Conversion artifact contract

The completed Stage A artifact contains four files by default, three with A10 disabled:

- `document.docling.json` is the canonical conversion. It remains unchanged
  after Docling exports it and retains Docling item identifiers and available
  provenance such as page numbers, character spans, and bounding boxes.
- `document.md` is a readable derivative for manual review and debugging. It is
  not the downstream source of truth.
- Optional `document.hierarchy.json` is the A10 sidecar. It adds generic heading
  paths and hierarchy-quality warnings keyed by canonical Docling item IDs. It
  does not copy or rewrite the complete document.
- `manifest.json` records source identity, converter version, OCR and heading-
  hierarchy configuration, conversion profile, gzip normalization, artifact
  names, and final conversion status.

Both modes are implemented and tested. When enabled, A10 builds and persists the
hierarchy mapping after canonical serialization; otherwise A9 routes directly
to A11. A11 writes the completed manifest last after every mode-required output
exists. Disabled mode returns `hierarchy_json_path=None` and records
`hierarchy_sidecar={"enabled": false, "status": "disabled"}` with a null
`artifacts.hierarchy_json`. A missing enabled sidecar is an error, not a bypass.

OCR is enabled only for PDF conversion. The manifest records configuration, not
a claim that OCR was necessary on a particular born-digital page; Docling's OCR
mode decides which page regions need recognition.

Several SEC-sourced `.htm` files are actually gzip streams. The function detects
the gzip signature from the bytes, creates a temporary plain-HTML copy for
Docling, and removes that copy afterward. It never rewrites the source file.

## Frozen hierarchy design

Optional-A10 ablation is implemented; see the [implementation plan](superpowers/plans/2026-10-02-optional-a10.md).
A10 now defaults on; use `convert_document(path, use_hierarchy=False)` to
run the explicit ablation without added heading paths.
This toggle does not disable A5's Docling inference or repair fragmented text.
Its accuracy benefit remains an evaluation question, not an implementation claim.
The completed 2026-10-02 011 joint A10/B2 ablation observed lower F1 for all
three tested models with both disabled than with only B2 disabled. This is
single-document evidence, with size-bounded batch packing also changing;
see the completed experiment in [build backlog](build_backlog.md). These observations motivate the A10-on default, but do not establish a
corpus-wide accuracy improvement.
A broader A10 on/off comparison completed on a new frozen set of 1,622
human/AI-assisted reviewed passages across five documents, using only DeepSeek
V4 Flash/medium, no heuristics and concurrency four. Source text/pages/container
ancestry/chunk membership passed parity checks. Four exactly matching A10-on
document results are reused without new paid calls; expanded 003 and all
A10-off targets use separate outputs. F1 on/off was 85.85%/84.80%, with recall
83.33%/81.52% and no-cache estimated costs $0.26429/$0.20716. Effects vary:
010/011/057 improved with A10; 002 improved without it; 003 was nearly flat.
Both independent audits passed, including all 234 exchanges and saved-label
preservation. Keep A10-on provisionally; one sample per mode, changed packing
and mixed human/AI references do not establish universal causality. A10's
default and the diagram's implementation status are unchanged.
Root: `tmp/runs/benchmark-golden-a10-deepseek-medium-20261003/`.

Within A5, Docling's built-in heading-hierarchy inference is enabled for PDF
conversion so the canonical export contains all structure Docling can recover.
A5 also enables parsed-page generation, records both settings in the manifest,
and uses a distinct conversion profile so older caches are not reused.

A10's pure builder consumes the canonical JSON and produces the in-memory
sidecar mapping with:

- generic heading depths and ancestor paths rather than legal-specific labels
  such as `Article`, `Section`, or `Clause`;
- mappings keyed by canonical IDs such as `#/texts/17` and `#/tables/3`;
- page provenance copied from the referenced canonical items;
- one small warning taxonomy: `no_headings`, `flat_levels`,
  `skipped_levels`, and `non_monotonic_pages`;
- explicit validation failures for broken references or cycles rather than
  treating corrupt structure as a warning.

Hierarchy is useful context, not an authority that can discard content. The
builder does not alter reading order, rewrite source text, infer legal meaning,
or remove items. When hierarchy is sparse or imperfect, Stage B still has the
canonical page-first reading order. Persisting this mapping as
`document.hierarchy.json` and adding it to Stage A's cache/artifact contract are
implemented through A11.

## B1 chunk artifact contract

B1 is implemented as a separate Stage B operation:

```python
chunks = build_chunks(artifact)
```

It reads canonical Docling JSON and the optional A10 sidecar and writes:

```text
tmp/stage_b/<source-sha256>/document.chunks.json
tmp/stage_b/<source-sha256>/a10-disabled/document.chunks.json  # explicit opt-out mode
```

The chunk artifact is schema-versioned and records its source fingerprint,
chunking profile, `inputs.use_hierarchy`, the canonical JSON hash and nullable
hierarchy JSON hash. It contains
deterministic chunk IDs, neighbor links, exact canonical item IDs, verified
pages, source wording, table renderings, hierarchy paths, and container/list
relationships. It does not duplicate bounding boxes or character spans; those
remain resolvable from canonical JSON through each retained item ID.

Without A10, B1 walks validated canonical body/group references for reading
order, pages and container/list ancestry. Heading items stay in source content,
but `heading_path=[]`. Broken references, cycles and repeated references still
fail. B2/B3 and saved-run review work in both modes; their outputs inherit
the separate B1 directory and input fingerprints. Annotation preparation stays
explicitly enabled to avoid changing existing human source catalogs.

PDFs use page-first boundaries. Large pages split only between atomic units,
while individual leaves, tables, and explicit Docling lists remain intact.
Fully page-less documents use heading-aware reading-order chunks targeting
12,000 characters. B1 creates no overlap and never fabricates page provenance.

The persisted file also acts as a development cache. A source, profile, schema,
or Stage A input-hash mismatch rebuilds only B1 and does not rerun Docling.

## Topic-map and evidence rule

The current layout is explicitly `stage-b-v2`: B1 chunks → B2 LLM passage
classification → B3 topic-map construction → B4 evidence retrieval →
B5 packaging. `reflect_topics(chunks, *, ...)` consumes source chunks
without heuristics; `classify_chunks`, `TopicSignalsArtifact`, phrase rules,
signals inputs and `use_b2` have been removed. Topic IDs/definitions, model
settings and passage evidence/context roles remain unchanged.

Historical unmarked runs keep their original IDs and saved labels: old B2
heuristics (or skipped), B3 classification and B4 map. The explicit mapping is
old B3 → current B2, old B4 → current B3, old pending B5 → current B4 and old
pending B6 → current B5; deleted heuristic B2 has no current counterpart.
Historical plans and evaluation reports retain their numbering. Profiles/results
include `pipeline_layout='stage-b-v2'` and current `b2-checkpoints` have distinct
identity; historical checkpoints are never silently reused.

## B2/B3 contracts and local observability

Human reference labels are authored in the separate local `annotation.py` /
`annotation.html` app, using original canonical passages from the approved golden
documents. They persist only in `evaluations/ground_truth/`; no processing stage
or purple LLM step reads them. Future evaluation compares completed independent
model runs with human labels afterward. The annotation surface is outside the
document-processing diagram; it does not change B1/B2/B3 contracts.
The 2026-10-03 reviewed-golden evaluation reuses this classifier on a frozen
reviewed-ID selection across five documents, with A10 enabled and no heuristic
stage. An experiment-only packet selector retains unreviewed source as context;
it exports no reference categories or review notes. Reference backups remain
outside inference inputs, and the worker blocks reference-file reads. Offline
scoring respects reviewed-topic coverage and includes saved Codex-assisted
decisions as requested. This is an evaluation adapter, not a new processing
component; it does not change the diagram's component IDs or status conventions.
Both DeepSeek V4 Flash efforts completed on the frozen 1,033 passages:
medium 86.71% micro-F1 versus xhigh 86.39%. The audit verified 188 source-only
requests, matching source/reference identities and preserved saved decisions.
Observed-cache estimates ($0.17661/$0.10834) are not controlled effort-cost
comparisons: xhigh ran second with much more cached input. Full metrics,
no-cache estimates and method caveats are saved in
`tmp/runs/benchmark-golden-deepseek-v4-20261003/offline-evaluation/comparison.json`.
A separate low-effort continuation uses the identical frozen source packets and
reviewed-ID population at concurrency four. It remains an offline evaluation
adapter, not a component change; results live under
`tmp/runs/benchmark-golden-deepseek-v4-low-20261003/`. Reference labels stay
outside inference and historical medium/xhigh artifacts are preserved.
The continuation and low/medium Luna queue are now terminal. Completed full-set
F1: DeepSeek medium 86.71%, xhigh 86.39%, low 84.86%; GPT-5.6 Luna medium
82.19%. GPT-5.6 Luna low and GPT-6 Luna low/medium stopped on output-contract
failures after bounded recovery, without partial accuracy rankings. All 541
document exchanges passed source-only request/preservation audits; independent
scoring and cache-read/write cost checks passed for completed settings.
The comparison, partial-spend accounting and SQL-backed visual data are under
`tmp/runs/benchmark-golden-luna-low-medium-20261003/offline-evaluation/`.
Cache effects, retry overhead and differing JSON-output enforcement prevent
causal model/effort claims. No production stage or diagram status changed.
The annotation PDF preview overlays recorded Docling bounding boxes for the
selected passage, with multi-page navigation and explicit unavailable-coordinate
messages. Geometry is separate read-only preview metadata, excluded from the
existing passage catalog hash and all model requests. This review enhancement
does not add a pipeline component or change any stage's implementation status.
Shared taxonomy v2 adds `contract_definitions` as a ninth top-level topic.
Explicit definitions can also carry substantive labels. Human annotation
coverage is per-topic: legacy reviews retain all saved decisions and leave the
new topic unknown until reviewed. No component IDs or implementation-status
lines change for this additive vocabulary update.

`reflect_topics(chunks, *, ...)` is implemented. It sends up to five chunks
per batch, bounded by 24,000 serialized packet characters (oversized packets
run alone), using `deepseek-v4-flash` with medium reasoning by default. Model,
reasoning effort, and API style can be overridden. Source text, table content,
heading context and bounded source neighbors reach the model.
The `b2-passage-classification-v1` prompt uses shared, versioned topic definitions from
`topic_taxonomy.py`, including boundaries between incidental party mentions,
payment defaults, interest terms, and prepayment premiums. Both the prompt and
definition hashes participate in checkpoint identity. Topic IDs and definitions are unchanged. Historical schema-v1 runs (including the original Amerigo run
and the later GPT-6-Luna/medium v2-prompt run) remain historical evidence, not
evaluations of schema-v2 passage selection. No live passage-level quality
improvement has been measured yet.

B2 validates one result per target chunk, approved topics only, and groups of
direct-evidence and supporting-context IDs in that target's explicit core,
heading and bounded-neighbor scope. Every group requires core direct evidence;
another target in the same request does not expand allowed IDs. It adds parents for approved
subtopics. There are no possible-topic buckets, confidence scores, Jev gates,
or second opinions. Two attempts maximum handle transient API or invalid-output
failures; authentication errors and model substitutions stop immediately.

Independent batches run in a bounded thread pool with `max_concurrency=5`
by default. A positive integer controls simultaneous batches; booleans are
rejected, and `max_concurrency=1` preserves sequential execution. Each batch
owns its two-attempt lifecycle and validated checkpoint. Copied trace contexts
retain B2 parent spans, batch/attempt settings and nested C attribution;
serialized JSONL appends and unique snapshot/attempt IDs support concurrent
debug exchanges. Injected clients must allow concurrent `complete()` calls.
Debug dictionaries and serialized dataclasses carry sanitized `_trace`
run/span/stage/batch/attempt metadata. The reviewer pairs B2 model attempts by
attempt ID and C boundaries by span ID, including out-of-order responses.
Final classifications are validated and persisted in source order, independent
of completion order. Failure stops new scheduling and cancels unstarted work;
in-flight calls may finish and save successful checkpoints. No partial final
artifact replaces a completed result. Concurrency changes do not invalidate
checkpoints, because evidence, batching and classification policy are unchanged.

Validated batches are checkpointed by input hashes and settings. Repeated calls
reuse matching checkpoints; `force=True` requests fresh classification. A failed
new run does not replace the last successfully completed result. B2 persists
`document.topic-passages.json` under `tmp/stage_b/<source-sha256>/stage-b-v2/`;
explicit A10 opt-out uses `<source-sha256>/a10-disabled/stage-b-v2/`.
B1 stays in its original parent directory. `build_topic_map(chunks,
classifications)` revalidates it and writes `document.topic-passage-map.json`
in the same layout directory, preserving historical files.
B3 indexes topic -> original passage groups in source order, deduplicating exact
group identities only. Both retain an explicit unclassified-target list. Legacy
schema-v1 input dispatch still writes `document.topic-map.json`; it does not
invent direct/context roles. B3 neither summarizes nor calls an LLM.

### Implemented B2/B3 passage-level refinement

The solid B2/B3 components now implement schema-v2 topic-specific groups with
separate `evidence_item_ids` and `context_item_ids`. B1 packaging and the single
B2 call remain unchanged. The default `boundary_context_groups=1` supplies one
atomic neighbor on each side; no text is truncated. Source-order IDs, stable
group identity, owner chunks and evidence/context pages are derived and verified
in code. Parent subtopics retain the same group roles. B3 recomputes provenance
and packet identity, retains nonidentical overlaps and indexes exact groups.
Review foregrounds selected passages with pages/headings and expandable context
and full source chunks. Schema, complete packet, boundary, prompt and definition
hashes prevent legacy checkpoint reuse. Implementation details are in the
[implementation plan](superpowers/plans/2026-10-01-b3-b4-passage-evidence.md).
No new numbered processing stage or additional LLM pass is introduced.

The shared paragraph/table source-item resolver is separately **deferred**.
The narrow neighboring-table handoff is now implemented: `reflect_topics(...,
conversion=...)` renders missing neighbor text with B1's existing native table
renderer after source/canonical-hash checks. Profiles bind that input, and
`build_topic_map(..., conversion=...)` verifies the same packet construction.
The runner supplies conversion to both. Missing/mismatched input still fails;
B1 and its full joined core rendering remain unchanged. Text-only profiles keep
their existing identity. This introduces no new numbered stage or model call.

Stage C's shared `OpenCodeClient` implements explicit model routing, Responses,
Chat Completions and Qwen Messages adapters, and the application User-Agent required by the
tested gateway. Its general reasoning default is medium; B2 explicitly selects
high. Unknown model routes need an explicit supported API-style override.
Tiny live checks passed for GPT-6 Luna/high, GPT-5.6 Luna/xhigh, DeepSeek V4
Flash/high, DeepSeek V4.1 Flash/high and Qwen3.8 Flash/high. These verify access,
not classification accuracy or a provider's internal effort implementation.
Responses/Chat forward `xhigh` unchanged. Qwen Messages supports `none` or
`high`; high explicitly uses a 16,000-token thinking budget and 32,768 total
output allowance, matching OpenCode's budget-style high variant. Unsupported
Messages tiers fail before requests. Model identities must match B2 requests.
Messages cache-read/write tokens are included in normalized input totals and
priced once. All response debug snapshots omit hidden reasoning and signatures.
`OpenCodeClient(timeout_seconds=60)` exposes a positive finite transport timeout.
The five-model 011 benchmark uses 300 seconds for high-effort responses; changing
this transport limit does not change model/prompt/evidence checkpoint identity.
Responses and Chat output allowances are configurable via
`OpenCodeClient(max_output_tokens=8192)`. The benchmark's GPT-5.6/xhigh and
DeepSeek V4.1/high recoveries use 32,768 after recorded outputs exhausted the
original allowance entirely on reasoning. Effective request limits and any
machine-only retry feedback are saved in recovery policies and C request traces;
the benchmark must disclose these interventions when comparing cost/accuracy.

The 2026-10-02 `jev-1.13` classification benchmark uses a separate experimental
System One transport in `evaluations/jev_benchmark.py`, not a production B2/C
adapter or a new diagram component. Each source item has independent approved
topic questions with a fixed 0.5 yes-probability cutoff, full owning-chunk context
and existing boundary context. No human labels enter those requests; scoring is
offline only. Native item decisions are compared with B2 direct-evidence item
labels, not claimed to reproduce B2 passage/context grouping. All probabilities
and measured usage persist; first-run trace consolidation and missing original
HTTP-envelope snapshots are explicitly documented in the saved recovery record.

All public pipeline/file APIs accept `debug=False`, `run_id=None`, and
`trace_root='tmp/runs'`. Use one run ID across separately called stages to link
them. Metadata and LLM usage/latency/cost are always appended to
`tmp/runs/<run-id>/events.jsonl`; `debug=True` also copies intermediate artifacts,
prompts, responses, and validation diagnostics under `debug/`. Secrets and
authorization headers are excluded; hidden model reasoning is not captured.
`summarize_run(run_id)` aggregates requests, retries, usage, costs, failures,
and latency by model/stage/document. Costs are reported only for explicit
amount/currency objects, otherwise estimated from dated gateway rates or unknown.
The default pricing snapshot covers Luna inputs up to 272K tokens, checked
2026-10-01; other models/tiers need explicit rates. Reasoning tokens are already
included in output totals and are not charged twice. These estimates are not bills.

Phoenix is deferred and is not a runtime dependency. B4/B5 retrieval and initial
Stage D extraction are implemented. Small smoke tests verify wiring, not legal
classification accuracy across the corpus.

Implemented B1 begins from canonical Docling items and builds page-first chunks. Page
boundaries guide chunk starts and ends, while tables remain atomic where
practical and lists are not split midway. Each chunk keeps its item IDs, page
numbers, neighboring chunk links, and any A10 heading path.

Every chunk reaches B2's batched LLM passage classification directly from B1.
Its final labels feed B3's provenance-preserving topic map;
neither may replace the underlying
source text with a summary. The map retrieves likely evidence for a requested
field, and request assembly sends that original evidence and its identifiers to
the extraction model.

The extraction model may cite retained item identifiers, but it must not invent
page numbers or coordinates. Application code resolves cited identifiers and
copies verified provenance into the structured result. Missing or uncertain
required fields remain explicit. Broader retrieval is a later bounded-policy
decision; the first Stage D does not automatically expand or read the full source.

Stage D uses one public fixed Python orchestrator and one specialist for parties,
facility amounts and interest/fees. `extract_credit_terms(topic_map, chunks, ...)`
accepts source artifact handles; the specialist requests approved taxonomy topics
through shared B4/B5 tools and makes a combined C call. Pydantic validates JSON;
Python validates source citations, entity references and supported rate arithmetic.
Parent-child links stay separate from agreement roles; numeric rates retain their
stated period, so monthly interest and one-time fees are not annualized silently.

`run_pipeline(path, ...)` directly calls D after successful B3 completion and emits
`topic_map_ready`. Standalone B3 remains free of hidden paid work. Saved maps can
enter D directly without reconversion/reclassification. Maximum two attempts;
auth, configuration or substitution failures stop. No resolver LLM, autonomous
loop, ground-truth inputs or external rate lookup. Missing values remain explicit.
Free-text formulas are never executed. Completed output and provenance manifest
persist in unique execution directories under `tmp/stage_d/<source-sha256>/`;
manifest-last completion and debug traces preserve errors and historical results.

Offline extraction-reference review is implemented separately at port 60902
(`extraction_review.py` / `extraction_review.html`): source preview, approve/edit,
reject/unsure, notes, missing facts and persistent revision history. It reads the
immutable AI draft, not live predictions; human decisions stay in ignored ground
truth storage and never enter A/B/C/D inputs. Reference promotion and extraction
accuracy scoring remain pending. See [review instructions](extraction_reference_drafts.md).

The end-to-end evaluation freezes 97 provisional Codex facts across all eight
golden sources and blocks inference workers from reading references. The fresh
baseline under `tmp/runs/golden-e2e-20261005/` recorded eight B2 table-input
failures before any paid call. A narrow canonical-table handoff now passes all
eight preflights and is wired through B2/B3; the broader resolver stays deferred.
Default DeepSeek recovery then reached C, where the documented Chat route
returned HTTP 404 for 32 attempts with unknown usage/cost. A separate explicit
GPT-5.6 Luna medium/high Responses variant finished under
`tmp/runs/golden-e2e-luna-responses-20261006/`; only 011 reached D4 and matched 14
provisional reference facts. Seven B2 output-contract failures left83 facts
unassessed. The variant recorded 229 calls/$0.632514 estimated; 192 validated
checkpoints remain reusable. Its inputs reuse
copies of the fresh A/B1 artifacts, while classification/extraction calls and
traces are new. Model defaults remain unchanged. The
[completed evaluation report](evaluations/2026-10-06-golden-end-to-end.md) includes
all costs, source/reference audits, error replay and limitations. No failed or
partial output receives an accuracy score.

The historical pending sleeve view and later abstract D1 are superseded by initial
D1–D4 below. More specialists and broader extraction/evaluations remain later work.
See the [design](superpowers/specs/2026-10-03-stage-d-extraction-design.md) and
[implementation plan](superpowers/plans/2026-10-03-stage-d-extraction.md).

Stage C is a cross-cutting interface rather than a step in the document data
flow. Every purple LLM box uses the shared routing and transport contract in
Stage C, while supplying its own system prompt, evidence, and response schema.
The diagram therefore keeps C isolated instead of routing document artifacts
through its adapter boxes.

## Pipeline

### B4/B5 downstream evidence entry point

`retrieve_evidence(topic_map, chunks, *, topics, conversion=None, debug=False,
run_id=None, trace_root="tmp/runs")` returns an `EvidenceArtifact` pointing to
the persisted readable JSON packet. B4 accepts only approved taxonomy IDs,
retrieves every mapped passage group for them and reports empty matches.
Downstream extraction resolves broad topics itself; no intermediate model.

B5 attaches original source text, separate evidence/context roles, pages,
headings and container ancestry. Tables use the existing canonical grid
renderer with a Stage A hash matching B1; no joined-page substitution.
There is no truncation, ranking, implicit parent expansion or LLM call.
The shared classifier/reviewer source-item resolver remains deferred.

New schema-v2 maps include `chunks_document_sha256`, binding their B1 content.
Rebuild older schema-v2 maps through deterministic B3 before retrieval; saved
classifications need not be rerun. Historical schema-v1 is not reinterpreted.
Packets persist beside the map at `evidence/<request-hash>/document.evidence.json`
with input fingerprints; distinct requests/maps/modes stay isolated. Basic
events record B4/B5, debug captures source inputs, selection and the final packet.
The packet can power a later visual topic explorer; existing HTML remains as-is.

Acceptance includes strict topic/hash/citation/group-order/provenance rejection,
full wording and context separation, canonical table cells, trace failures and
immutable input tests. A source-only saved 011 smoke packaged 8 parties, 11
facility/commitment and 8 interest groups (85 direct-evidence records) without
paid calls or human-label reads; this is wiring evidence, not an accuracy claim.

### Human review surface

The implemented read-only HTML exporter in `review.py` is an inspection surface,
not a new document-processing stage. It loads an existing debug run and exposes
A conversion artifacts, B1 source chunks, B2 final classifications and model
attempts, B3 topic assignments, and C
provider payloads/responses. Original source text, pages, tables and heading
context are displayed beside labels; clicking a citation focuses its source.
Unclassified chunks remain reviewable. Current B2/B3 runs show final passage
groups with direct evidence
prominent and supporting context/full chunks expandable. Historical runs show
explicitly legacy supporting citations without fabricated roles. Heading paths
are source provenance, displayed separately from model-selected context. Raw inputs, output artifacts
and events are expandable. Narrow browser panels use source/results switching;
wide browsers show them side-by-side.

Exports are snapshots, refreshed by rerunning the export command in README.
They do not run conversion/models or invent outputs for downstream D. The current
HTML reviewer exposes recorded B4/B5 packets and D extraction with original
cited source. Historical evaluation runs lack separately traced Stage A substeps;
new runs record actual A1–A11 boundaries. Phoenix remains deferred.

### Local execution and review interface — implemented

`workbench.py` serves `workbench.html` on `127.0.0.1:60900`. This interface is
outside the pipeline: it starts one real runner job, polls durable events and
reuses the saved reviewer. It never replaces pipeline artifacts with illustrative
data. A5/A6 progress denotes converter setup; A8 denotes conversion. Cache hits
record A3.1 and explicitly skip A4–A11. Unrecorded historical substeps remain unknown.
Debug adds actual inputs/outputs, model exchanges and validation diagnostics;
debug-off runs still show real events. The source PDF and verified citations are
available alongside readable artifacts. B2 batch counts preserve concurrent
attempt identities, not invented completion percentages.

UI defaults: B2 DeepSeek V4 Flash/medium, D2 DeepSeek V4 Pro/high, A10/debug on.
D2 remains one combined extraction call. Controls override B2 and D2 independently.
Only a deliberate launch spends API tokens; polling and history inspection are read-only.

```mermaid
flowchart LR
    U1["U1 — Select corpus PDF<br/>Configure models / debug"] --> U2["U2 — One-job controller"]
    U2 --> P["Existing A → B → D runner"]
    P --> U3["U3 — Recorded live progress"]
    U3 --> U4["U4 — Artifact / source inspector<br/>Saved run switching"]
    classDef implemented fill:#e8f4ea,stroke:#2f7d32,stroke-width:2px;
    class U1,U2,P,U3,U4 implemented;
```

Solid boxes/arrows indicate tested interface wiring. Purple inference remains
inside B2 and D2 in the authoritative pipeline diagram below; Stage C stays
cross-cutting, not an artifact-processing stage. The workbench is loopback-only,
has launch origin/token checks and exclusive controller ownership, and preserves
raw documents and ground-truth isolation.

### Architecture diagram

Status and cognitive work use separate visual signals:

- Capital letters identify major stages; numbers identify components within a
  stage, such as `A10` or `B2`.
- Solid borders and arrows mean implemented and tested.
- Dashed borders and arrows mean pending.
- Amber boxes identify provisional planned steps whose design is still subject
  to change.
- Purple boxes identify LLM or other cognitive inference steps, regardless of
  implementation status.

A10, A11, and B1 are implemented and tested. Their boxes and the A11-to-B1
connection are solid. B1-to-B2-to-B3 is solid; B2 is purple because it
uses an LLM (`deepseek-v4.1-flash` default, `b2-passage-classification-v2`,
strict `json_schema`, validation-feedback retry). B3-to-B4-to-B5 is solid.
Stage E (`E1`, `E1.1`, `E2`, `E3`) is implemented and tested: `E1` is solid
purple (batched LLM defined-term indexing using `deepseek-v4.1-flash`), while
`E1.1`, `E2`, and `E3` are solid green deterministic validation, matching, and
bounded on-demand lookup. Full 4-specialist Stage D (`D1–D4`: `core_terms`,
`maturity_repayment`, `covenants`, `security_defaults`) is implemented and
tested; `D2` is solid purple (`deepseek-v4-pro`/high default) and `D1`/`D3`/`D4`
are solid green. Shared `C1–C6` transport is implemented with protocol-aware
OpenCode inference URLs (`https://opencode.ai/inference/openai/v1` and
`/anthropic/v1`), strict `json_schema` enforcement (wire `pattern`-stripping
with full Python Pydantic checks), `300s`/`32768` defaults, and `2026-12-16`
dated DeepSeek catalog pricing. CLI entry point: `uv run credit-extract` or
`uv run python -m credit_agreement_extractor`. See the
[2026-12-16 full-architecture evaluation](evaluations/2026-12-16-golden-full-architecture.md).

```mermaid
flowchart TD
    subgraph A_GROUP["A — Document intake and conversion"]
        direction TB
        A1["A1 — Input path<br/>PDF / HTML / HTM"] --> A2["A2 — Validate input<br/>Calculate SHA-256"]
        A2 --> A3{"A3 — Valid cache?<br/>Development only"}
        A3 -->|Cache hit| A3_1["A3.1 — Return<br/>cached artifact"]
        A3 -->|Cache miss| A4{A4 — Document format router}
        A2 -.->|Production target| A4
        A4 -->|PDF| A5["A5 — Docling PDF<br/>OCR + heading inference"]
        A4 -->|HTML| A6[A6 — Docling HTML]
        A4 -->|Gzip HTML| A7[A7 — Decompress temporarily]
        A7 --> A6
        A5 --> A8[A8 — Canonical DoclingDocument]
        A6 --> A8
        A8 --> A9["A9 — Persist<br/>Docling JSON + Markdown"]
        A9 -->|Hierarchy on: default| A10[A10 — Hierarchy sidecar]
        A9 -->|Hierarchy off| A11
        A10 --> A11["A11 — Finalize manifest<br/>Return conversion artifact"]
    end

    subgraph B_GROUP["B — Topic-map construction and evidence retrieval"]
        direction TB
        B1["B1 — Page-first chunks<br/>Preserve source IDs"]
        B2["B2 — LLM classification<br/>Evidence + canonical table context"]
        B3[B3 — Topic-to-passage map]
        B4[B4 — Retrieve approved topics]
        B5["B5 — Package evidence<br/>Original text + provenance"]
        B1 --> B2
        B2 --> B3
        B3 --> B4
        B4 --> B5
    end

    subgraph C_GROUP["C — Shared LLM interface logistics — cross-cutting"]
        direction TB
        C1[C1 — Model defaults]
        C2[C2 — Call-time overrides]
        C3[C3 — OpenCode model router]
        C4[C4 — Responses API adapter]
        C5[C5 — Chat Completions API adapter]
        C6[C6 — Qwen Messages API adapter]
        C1 --> C3
        C2 --> C3
        C3 --> C4
        C3 --> C5
        C3 --> C6
    end

    subgraph E_GROUP["E — Contract definitions index and bounded lookup"]
        direction TB
        E1["E1 — Identify defined terms<br/>DeepSeek V4.1 Flash · strict JSON"]
        E1_1["E1.1 — Validate + save index<br/>Original B5 wording + provenance"]
        E2["E2 — Match relevant definitions<br/>Boundary match + 1-hop cross-refs"]
        E3["E3 — Bounded on-demand lookup<br/>Original text or explicit not_found"]
        E1 --> E1_1
        E1_1 --> E2
        E1_1 --> E3
    end

    subgraph D_GROUP["D — Orchestrated 4-specialist credit-term extraction"]
        direction TB
        D1["D1 — Orchestrator<br/>Validate job · core first · parallel secondary"]
        D2["D2 — Four bounded specialists<br/>Core · Maturity/Repay · Covenants · Security/Defaults"]
        D3["D3 — Validate<br/>Citations · IDs · cross-refs · Decimal rates"]
        D4["D4 — Persist result<br/>Return complete document JSON"]
        D1 --> D2
        D2 --> D3
        D3 --> D4
    end

    A11 --> B1
    A11 -->|Hash-bound table context| B2
    A11 -->|Same canonical input for validation| B3
    A3_1 -->|Cached artifact: dev only| B1
    B3 -->|Composed runner: topic map ready| D1
    B5 -->|contract_definitions| E1
    B5 -->|Substantive clauses| E2
    E2 -->|Relevant definitions + catalog| D2
    D2 -->|Bounded need_definitions| E3
    E3 -->|Original definitions or not_found| D2
    D2 -->|Approved topic IDs| B4
    B5 -->|Evidence packet| D2

    classDef implemented fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1f2937;
    classDef pending fill:#f3f4f6,stroke:#6b7280,stroke-width:2px,stroke-dasharray:6 4,color:#1f2937;
    classDef provisionalPending fill:#fff7ed,stroke:#ea580c,stroke-width:2px,stroke-dasharray:6 4,color:#1f2937;
    classDef cognitiveImplemented fill:#ede9fe,stroke:#7c3aed,stroke-width:2px,color:#1f2937;
    classDef cognitivePending fill:#ede9fe,stroke:#7c3aed,stroke-width:2px,stroke-dasharray:6 4,color:#1f2937;

    class A1,A2,A3,A3_1,A4,A5,A6,A7,A8,A9,A10,A11 implemented;
    class B1,B3,B4,B5,C1,C2,C3,C4,C5,C6,E1_1,E2,E3 implemented;
    class B2,E1 cognitiveImplemented;
    class D1,D3,D4 implemented;
    class D2 cognitiveImplemented;
```

The development cache shortcut returns through A3.1 only when all mode-required
files and their recorded identities validate, then hands that artifact to B1.
This A3.1-to-B1 shortcut is development-only; the target production route still
bypasses the cache through A4 and reaches B1 through A11.
On a cache miss, A9 writes canonical
JSON and Markdown, optionally A10 builds the sidecar, and A11 writes the
completed manifest last before returning the enriched artifact.

B1 runs separately through `build_chunks()`. It reuses a validated Stage B
artifact when possible; otherwise it deterministically rebuilds
`document.chunks.json` from canonical JSON and optional hierarchy. B1 is the solid
handoff from completed conversion into implemented B2/B3 topic mapping.
