# Human Annotation PDF Highlights Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement inline, with verification checkpoints. Do not dispatch subagents or commit without user authorization.

**Goal:** Show the selected canonical passage's recorded bounding boxes on the original PDF page without changing saved human decisions.

**Architecture:** Derive a read-only, item-keyed preview metadata map from canonical Docling provenance after computing the existing annotation catalog hash. Normalize boxes into top-left fractional page coordinates; the browser draws percentage-positioned overlays over the existing Poppler image. For multi-page items, provide a page selector. Never infer missing boxes.

**Tech Stack:** Python 3.11, uv, existing local HTTP server, Poppler, vanilla HTML/CSS/JavaScript. No new dependencies or model calls.

## Global Constraints

- Source PDFs and human-label JSON files are immutable for this feature.
- Preserve passage dictionaries, item order, catalog hashes, taxonomy, revisions, notes and save payloads.
- Backups: `/private/tmp/credit-human-labels-primary.72M0QD` and `/private/tmp/credit-human-labels-redundant.XbzTsX`; both were verified against the active files. Capture fresh copies if the user has continued saving.
- Preview metadata stays outside the hashed passage catalog and all model requests.
- Treat invalid/missing coordinates as a visible unavailable highlight, not as fabricated evidence.

## Task 1: Read-only normalized preview regions

Status: complete. The new coordinate tests failed before implementation;
coordinate and annotation regression checks then passed (24 tests).

Files: create `src/credit_agreement_extractor/annotation_regions.py`; modify `src/credit_agreement_extractor/annotation.py`; test `tests/test_annotation_regions.py` and `tests/test_annotation.py`.

- [x] Write tests for BOTTOMLEFT and TOPLEFT origins, multiple page regions, missing/malformed/invalid coordinates, and unchanged catalog identity/label bytes.
- [x] Run failing tests with `uv --cache-dir /private/tmp/uv-credit-agreement run --no-sync pytest -q tests/test_annotation_regions.py tests/test_annotation.py`.
- [x] Implement `build_preview_regions(canonical, item_ids)` returning `regions_by_item` and `warnings_by_item` maps. Read `pages[page_no].size` and leaf `prov[].bbox`; verify finite positive sizes, known origins and in-page boxes. Each region contains `page`, `left`, `top`, `width`, `height`, all coordinates normalized to [0, 1]. Keep separate recorded regions, including multi-page items.
- [x] Append `preview_regions` and `preview_warnings` to the returned document only after the original `passages` digest is computed. Do not change `AnnotationStore` or write to labels.
- [x] Run focused tests and confirm all existing annotation tests pass.

## Task 2: Display overlay and multi-page navigation

Status: complete. Verified 011 passage 2 against the original rendered page,
same-page updates, normalized alignment after resize, and passage 25's page
selector switching from page 3 to page 4 with a recorded highlight.

File: modify `src/credit_agreement_extractor/annotation.html`.

- [x] Add a relative image wrapper and absolute, pointer-transparent overlay. Draw one translucent bordered rectangle per valid region on the selected page using percentage coordinates.
- [x] Clear overlays immediately on document/page changes; wait for image loading before placement. Update highlights even when navigating between items on the same page.
- [x] Add an accessible page selector for multi-page passages. Default to the first source page. Keep source links, reading view and label controls unchanged.
- [x] Display a concise missing/invalid-coordinate message when no highlight can be drawn. Never fall back to guessed coordinates or text search.
- [x] Verify browser rendering on 011 with actual page images, paragraph changes and resize. Test multi-page and absent-coordinate behavior with disposable fixtures, never real-label writes.

## Task 3: Preservation and documentation

Status: complete. Full suite: 290 passed with `uv run --no-sync python -m pytest -q`.
The standalone `pytest` launcher did not expose the repository-root experimental
`evaluations` namespace; the module invocation passes without any code workaround.
Main server was gracefully restarted without reloading the user's active tab.
Fresh redundant backups and a preservation audit are under
`tmp/runs/annotation-highlight-backups-20261002.F5rdry/`. Every original saved
record and all four catalog hashes remain unchanged; new user saves during
verification were preserved. README, backlog and pipeline review notes updated.
Source PDFs and the label save schema were not edited. No commit/push requested.

- [x] Verify fresh backup SHA-256 fingerprints, catalog hashes and all record fields before and after the change. Account for legitimate user saves rather than restoring older backups.
- [x] Run the regression suite and `git diff --check`; make no model requests.
- [x] Update README and build backlog with verified behavior and limitations. Architecture numbering/status remains unchanged: this is a human-review feature, not a pipeline stage.
- [x] Restart only the annotation server after pending saves complete; report that a reload is needed and unsaved edits must be saved first.
