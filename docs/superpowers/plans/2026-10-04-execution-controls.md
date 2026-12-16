# Execution Controls Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans task-by-task, with test-first implementation and verification checkpoints. Work in the existing main checkout as requested; preserve unrelated changes. No paid model calls, corpus changes or automatic commit/push.

**Goal:** Make fresh end-to-end runs safe and distinguish restarted executions in telemetry.

**Architecture:** Preserve the default shared caches. A fresh runner invocation allocates a unique directory under the generated root's `executions/`; all existing stage APIs receive artifacts in that isolated tree. One execution ID belongs to each top-level trace context and is inherited by nested/concurrent calls. Analytics uses execution plus call identity; the live stage projection shows the latest execution without deleting history.

**Tech stack:** Python 3.11, uv, pathlib/tempfile, existing JSONL telemetry, local HTML workbench.

## Constraints

- No new LLM, taxonomy, extraction topology or model-default changes.
- Never overwrite source documents, reference labels or saved provider responses.
- Fresh outputs are retained even on failure; another invocation gets another directory.
- Historical telemetry without execution IDs remains readable as `legacy`.
- Keep basic/debug boundaries and credential/hidden-reasoning redaction unchanged.
- Leave judgment-dependent evaluation and deferred backlog work untouched.

## Task 1: Repair registry rendering

Files: `docs/build_backlog.md`, new `tests/test_backlog_format.py`.

- [x] Remove the empty line inside the registry. Assert all registry rows are contiguous and have exactly six cells, including the header/separator; do not rewrite historical evidence sections.
- [x] Register both execution-control items as in progress with this plan.

## Task 2: Fresh whole-pipeline execution

Files: `runner.py`, `workbench.py`, `workbench.html`, `tests/test_runner.py`, `tests/test_workbench.py`, `tests/test_workbench_html.py`.

Interface: `run_pipeline(..., reuse_cache: bool = True) -> dict`.

- [x] Write failing tests: default roots unchanged; two fresh calls using the same run ID have different roots; old caches stay byte-identical; classify/map receive newly built artifacts; invalid non-boolean fails before stage work.
- [x] Run `uv run --no-sync python -m pytest tests/test_runner.py -q`, confirm expected failures.
- [x] Use `tempfile.mkdtemp(prefix='execution-', dir=root/'executions')` after creating the executions parent; point A/B/D roots into that folder. Emit a `pipeline_cache_policy` event with `reuse_cache` and the generated root. B2 checkpoint lookup already follows its B1 artifact path, so isolated B1 implies no old checkpoints.
- [x] Add `reuse_cache=True` to server settings and strict bool validation. HTML adds a checked `Reuse cache` toggle and submits its value; no additional prose.
- [x] Add offline end-to-end tests using existing converter/provider test doubles to verify a fresh second run actually converts/classifies again while a reuse run does not. Check old artifact bytes after all runs.

## Task 3: Execution identity and accurate restart projection

Files: `tracing.py`, `workbench_data.py`, `tests/test_tracing.py`, `tests/test_workbench.py`.

- [x] Write failing tests for distinct top-level execution IDs under one run ID, shared nested IDs, snapshot metadata and a failed first execution followed by a successful identical-batch second execution.
- [x] Generate `RunTrace.execution_id = uuid4().hex`. Include it in every event and debug `_trace`, after untrusted data/context so callers cannot replace it.
- [x] Key analytics failure spans by `(execution_id, span_id)` and failed attempts by `(execution_id, source_sha256, batch_id, attempt, attempt_id)`. Add `by_execution_id` while retaining run totals and existing model/stage/source aggregates. Historical missing IDs use `legacy`.
- [x] Have `project_stages()` process the latest recorded execution when execution IDs exist; return all saved events unchanged elsewhere. Legacy projection remains unchanged. Add restart regression covering an old failed/running stage and a new completed stage.
- [x] Verify copied concurrent contexts still share execution identity and preserve distinct batch/attempt IDs.

## Task 4: Verification and documentation

- [x] Run focused tests, then `UV_CACHE_DIR=/private/tmp/credit-parser-uv-cache uv run --no-sync python -m pytest -q` (local socket tests may require sandbox escalation). Run `git diff --check` and HTML JavaScript syntax checks.
- [x] Mark backlog entries implemented only after acceptance; document usage in README, pipeline document and AGENTS without changing diagram component IDs or D1 architecture.
- [x] Inspect diffs for unrelated changes and verify source/reference stores remain untouched. Record test counts and any verification limitations. Do not start a paid document run.

## Review

The earlier user-approved fresh-cache requirement is implemented without destructive replacement. Restart correlation adds metadata, not provider calls. The latest instruction authorizes these clear items; evaluation design and deferred work are not included.
