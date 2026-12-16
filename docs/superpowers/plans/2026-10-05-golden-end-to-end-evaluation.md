# Golden end-to-end evaluation plan

**Goal:** Run all eight approved sources through A–D and compare final facts with
a frozen, provisional Codex reference, separating human-approved decisions.

**Architecture:** Preparation and scoring may read reference data; independent
worker processes may not. Source-only manifests contain paths and fingerprints,
never expected facts. Fresh A/B/D artifacts and debug traces preserve failures.

**Stack:** Existing Python 3.11/uv pipeline, SQLite backup, standard-library
experiment runner. No production prompt/schema changes or new packages.

## Constraints

- Seven PDFs and one HTML source, all from golden_documents.json.
- A10 on; B2 DeepSeek V4 Flash/medium; D2 DeepSeek V4 Pro/high.
- Sequential documents, existing bounded batch concurrency and retry policy.
- Fresh isolated output tree; no previous model output reused as a prediction.
- Never modify references, source documents or original review databases.
- Snapshot databases using SQLite backup, not unsafe live-file copying.
- Audit guard denies worker reference-file reads, including SQLite connections.
- Costs use saved dated model-specific prices; unknown usage/cost stays unknown.
- Partial references support fact agreement, not exhaustive precision/recall.
- No automatic paid reruns after a terminal document failure.

## Tasks

- [x] Test source-only manifest and reference-read guard using synthetic fixtures.
- [x] Implement experiment preparation and separate per-document worker; record
  source hashes, code hashes, settings, status, artifacts and telemetry.
- [x] Freeze draft plus human-review snapshots and redundant reference backups.
- [x] Run all eight source documents; preserve completed checkpoints and failures.
- [x] Compare each assessable reference fact with saved final output, retaining
  matching IDs, values, units/periods and evidence. Distinguish match, partial,
  contradiction, missing and unresolved; reject/skip decisions are excluded.
- [x] Separate human-approved and AI-only agreement and leave unlisted facts
  unassessed. Do not use arbitrary JSON IDs or formatting as correctness criteria.
- [x] Trace mismatches to source/conversion, classification/retrieval or extraction
  only where saved artifacts support attribution; otherwise mark cause uncertain.
- [x] Publish per-document comparison, cost/latency/retry summary, limitations,
  saved-result links and preservation audit; update backlog and project docs.

Execution is authorized in goal mode. The frozen AI draft remains marked
unreviewed/scoring-ineligible for certified gold; this experiment explicitly
reports provisional reference agreement without promoting it to approved gold.

Completed report: `docs/evaluations/2026-10-06-golden-end-to-end.md`. All eight
were attempted in each recorded phase. Working Luna variant completed one;
14 reference facts matched and 83 remain unassessed after seven B2 failures.
36 outputs replayed offline, 261 document requests audited against source-only
packets, 192 validated checkpoints preserved. Model defaults are unchanged.
Recorded cost $0.63252959 including the successful tiny probe; 35 failed
route/protocol attempts have unknown cost. No exhaustive accuracy claim.

## Execution evidence so far

- Frozen 97-fact reference, SQLite snapshot and redundant ZIP verified.
- Zero saved human extraction decisions at snapshot time; all initial facts are
  in the provisional AI tier. Later review saves remain independent.
- Source-only manifest, direct/URI reference access and report completeness
  checks passed. Focused evaluation/runner checks: 12 passed.
- 011 and 002 fail at B2's neighboring-table preflight with zero provider calls.
  Canonical JSON contains nonempty table cells; B1 table items have empty text.
  Local pure packet reconstruction reproduces the exact failure.
- 003's 395-page fresh conversion completed in 787.5 seconds and reproduced the
  same B2 failure with zero provider calls. The sequential queue moved to 008.
- Offline reporting now refuses incomplete queues, audits frozen/live reference
  preservation and records every fact affected by a failed extraction. Agreement
  remains null when no completed facts can be assessed.
- Source-only, in-memory table rendering passes packet construction for all three
  failures: 011 has 7 empty table items / 29 packets; 002 has 9 / 180; 003 has
  43 / 395. Original B1 files remain byte-identical and no model calls are made.
  Earlier selected-passage benchmarks applied this rendering during preparation;
  the current public composition does not. No production fix is applied here.
- 008 completed its local run in 409.6 seconds and reproduced the same B2
  failure with zero paid calls. Queue moved to 012. A 012 conversion warning
  about one unmatched table cell is saved without claiming a specific affected
  page or fact. Fact reports retain expected values and original support;
  successful judgments must resolve candidate JSON pointers to saved output.
