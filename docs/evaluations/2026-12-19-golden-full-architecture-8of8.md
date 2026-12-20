# Golden full-architecture evaluation (8/8 complete) — 2026-12-19

This evaluation completes the full **A → B → E → 4-specialist D** pipeline across **all 8 golden credit agreements** on OpenCode using **DeepSeek V4.1 Flash** (`B2` + `E1`, medium reasoning) and **DeepSeek V4 Pro** (`D2` across all four specialists: `core_terms`, `maturity_repayment`, `covenants`, `security_defaults`, high reasoning), scored strictly offline against the frozen 97-fact provisional Codex reference (`evaluations/ground_truth/extraction_drafts/2026-10-04/reference.draft.json`).

**8/8 golden documents completed end-to-end.** Across **95 assessed provisional facts** (out of 97 total; 2 have `unresolved` reference shapes), the deterministic offline scorer (`evaluations/extraction_scorer.py`) recorded:

- **Strict agreement:** **91 / 95 (95.8%)** (`011`: 14/14, `002`: 11/11, `003`: 13/13, `010`: 11/11, `057`: 8/8 — five agreements at 100.0% strict match)
- **Match + partial agreement:** **95 / 95 (100.0%)** (4 partial, **0 missing**, **0 contradictions**, **0 `pipeline_failed`**)
- **Provisional caveat:** This uses the unreviewed AI-assisted Codex draft (`reference_tier=provisional_ai_draft`, `scoring_eligible_for_certified_gold=false`), which covers `core_terms` only. Human review and expansion to `maturity_repayment`, `covenants`, and `security_defaults` remain pending before making a certified-gold accuracy claim.

---

## Engineering improvements verified before resuming

### 1. Lossless Stage D LLM wire compaction (`extraction_specialist.py`)
Profiling `012`'s 2026-12-16 `core_terms` request revealed **1.09M chars** (~721k input tokens, \$1.36 for 2 failed attempts), of which **460,842 chars (46%)** was raw Docling `table_data` cell-geometry JSON for 5 tables whose rendered text was only 8,321 chars (55× bloat), plus 96k chars of repeated `heading_path` dicts and 1.27× item duplication across overlapping topics.

`_compact_evidence_for_llm()` now compacts **only** the LLM wire payload (leaving persisted B5 `document.evidence.json`, `D2-evidence` debug snapshots, and D4 `result['source_evidence']` with full `table_data` completely unchanged):
- Omits raw `table_data` cell-geometry JSON while preserving clean rendered table text (with pipe-grid fallback if `text` is blank).
- Deduplicates repeated `item_id`s across overlapping topic groups, context, and `relevant_definitions` into a single canonical `evidence.items` map.
- Compacts `heading_path` dicts into plain heading-string lists and omits wire-only `container_path` noise.

**Measured before/after wire savings across saved 2026-12-16 Stage D requests** (`audit-20261219/wire_compaction_savings.json`):

| Doc | Before chars | After chars | Saved chars | Reduction |
| --- | ---: | ---: | ---: | ---: |
| `011` (all specialists) | 857,965 | 277,168 | 580,797 | **-67.7%** |
| `057` (all 4 specialists) | 2,932,129 | 1,616,277 | 1,315,852 | **-44.9%** |
| `010` (all 4 specialists) | 877,199 | 452,897 | 424,302 | **-48.4%** |
| `012` (`core_terms`) | 1,086,562 | 332,650 | 753,912 | **-69.4%** |
| **Total** | **5,753,855** | **2,678,992** | **3,074,863** | **-53.4%** |

**Live Stage D impact:** On `012`, all 4 specialists combined completed in **4 requests / 0 retries for \$0.5516** (less than half of what 1 failed `core_terms` specialist cost on Dec 16). Across the 5 newly completed documents, **`012`, `008`, `002`, and `003` all completed all 4 Stage D specialists in 4 Pro requests with 0 D3 validation retries**.

### 2. UI & tooling polish
- `src/credit_agreement_extractor/review.py`: extended `load_run_review()` snapshot regex to load Stage E (`E1`, `E1.1`, `E2`, `E3`) and `index`/`lookup`/`validation-error` snapshots alongside `A`/`B`/`C`/`D`.
- `src/credit_agreement_extractor/workbench.py`: added `--trace-root` CLI flag (defaulting to `tmp/runs`) and `build_parser()` so nested evaluation trace directories such as `tmp/runs/golden-e2e-deepseek-20261216/traces` can be inspected directly at `:60900`.

### 3. Reference isolation & execution notes
- Completed `011`, `057`, and `010` artifacts from 2026-12-16 were preserved untouched.
- Each resumed document (`012`, `067`, `008`, `002`, `003`) ran in an isolated Python subprocess with `sys.addaudithook` blocking any read of `evaluations/ground_truth/` or `offline-evaluation/` before importing `credit_agreement_extractor`.
- `002` and `003` staged only verified `docling-json-v3-rapidocr-en-hierarchy-sidecar-v1` Stage A + B1 source artifacts (zero copied model checkpoints).
- Initial 300s socket timeouts on `067`, `002`, and `003` during macOS overnight sleep were resolved by running with `OpenCodeClient(timeout_seconds=600, max_output_tokens=32768)` and `classification_max_concurrency=2` under `caffeinate -i`, reusing all validated B2/E1 checkpoints.

---

## Per-document results (8/8 completed)

| Doc | Status | Match | Partial | Missing | Unres. | Defs (E1) | Parties | Rel | Fac | Int | Mat | Rep | Call | Cov | Sec | Def/Rem | Cited | Final Exec USD | Cumul. USD |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `011` | completed | **14** | 0 | 0 | 0 | 61 | 6 | 2 | 1 | 3 | 3 | 5 | 1 | 26 | 3 | 14 | 95 | 0.5832 | 0.8637 |
| `002` | completed | **11** | 0 | 0 | 0 | 343 | 4 | 0 | 1 | 9 | 5 | 10 | 4 | 32 | 20 | 19 | 412 | 1.1569 | 1.1754 |
| `003` | completed | **13** | 0 | 0 | 0 | 731 | 26 | 24 | 1 | 7 | 14 | 12 | 6 | 70 | 18 | 15 | 324 | 2.2096 | 2.2410 |
| `008` | completed | **11** | 1 | 0 | 1 | 237 | 6 | 1 | 2 | 4 | 4 | 18 | 5 | 57 | 16 | 19 | 407 | 1.0120 | 1.1683 |
| `012` | completed | **9** | 1 | 0 | 0 | 213 | 16 | 0 | 1 | 7 | 7 | 14 | 3 | 17 | 9 | 12 | 170 | 0.5516 | 2.2501 |
| `010` | completed | **11** | 0 | 0 | 0 | 161 | 3 | 0 | 2 | 3 | 1 | 4 | 3 | 41 | 5 | 13 | 106 | 0.8083 | 0.8083 |
| `057` | completed | **8** | 0 | 0 | 0 | 680 | 4 | 1 | 1 | 4 | 2 | 8 | 6 | 31 | 25 | 24 | 244 | 2.5274 | 2.5274 |
| `067` | completed | **14** | 2 | 0 | 1 | 186 | 4 | 0 | 5 | 14 | 2 | 7 | 2 | 46 | 15 | 22 | 247 | 0.4924 | 1.0053 |
| **Total** | **8/8** | **91** | **4** | **0** | **2** | **2,612** | **69** | **28** | **14** | **51** | **38** | **78** | **30** | **320** | **111** | **138** | **2,005** | **\$9.3414** | **\$12.0395** |

- **New spend on 2026-12-19 (5 newly completed docs):** ~\$5.89 estimated (total cumulative across both Dec 16 + Dec 19 runs including retries: **\$12.0395** across 1,116 requests, 10.37M input / 6.30M output tokens). Timed-out/dropped requests (`unknown_cost_requests`: `002`=16, `003`=16, `008`=12, `012`=9, `067`=10, `057`=1) have unknown provider cost, not zero cost; estimates use dated `2026-12-16` OpenCode catalog rates, not invoices.
- **Total structured output across all 8 agreements:** 2,612 indexed definitions, 69 parties, 28 corporate relationships, 14 facilities, 51 interest/fee terms, 38 maturity terms, 78 repayment terms, 30 call-protection provisions, 320 covenants, 111 guarantee/security terms, and 138 default/remedy terms backed by **2,005 verified source citations**.

---

## Error & disagreement analysis

### Notable wins on hard agreements
- **`008` (129-page scanned/redacted BAA):** Every redacted pricing margin and commitment fee rate was left `null` (`[missing rate]`) rather than fabricated, while recovering both Facility A/B structures, 237 definitions, 57 covenants, and 19 default/remedy provisions.
- **`003` (395-page American Axle bridge credit agreement):** Completed in 4 Pro requests with 0 D3 retries, 13/13 strict match, 731 indexed definitions, 26 parties, 24 corporate relationships, and 70 covenants.
- **`057` (multi-instrument 8-K):** Correctly isolated the credit agreement exhibit from the separate indenture notes (8/8 strict match).

### All 4 `partial` facts (zero contradictions, zero missing)
1. **`008-F011` (`interest.default_increment`, expected `1%` / `0.01`):** Extracted in text/conditions/defaults rather than as a dedicated `interest` record with numeric `margin_rate=0.01`.
2. **`012-F007` (`interest_and_fees.rating_grid`, matched 11/13 numeric rates):** Extracted all 5 Facility Fee grid tiers (`0.070%`–`0.200%`) and all 5 Term SOFR/L/C grid tiers (`0.805%`–`1.300%`) plus Level 4 Base Rate (`0.100%`), omitting two Base Rate grid levels (`0.000%` / `0.300%`) from prose conditions.
3. **`067-F011` (`facility.aggregate_lender_commitments`, matched 2/3 amounts):** Extracted all 5 individual tranches (`term-a-loan` through `term-e-loan`, each with 3 `lender_commitments`) cleanly; the scorer's sum across tranches matched 2 of the 3 aggregate lender totals (`\$55.5M` / `\$1.5M` / `\$3.0M`).
4. **`067-F017` (`fees.unused_draw_periods`, matched 6/11 key terms):** Extracted all four `\$100,000` unused-commitment fees (`Second`/`Third`/`Fourth`/`Fifth Draw Period`) cleanly in `conditions`/`formula`, while the scorer checked for exact keyword tokens from the draft note.

### Both `unresolved` reference shapes (2/97)
- **`008-F003` (`parties.original_lenders`):** Draft expected value is `null` (redacted lender schedule), so the deterministic name matcher marks it `unresolved`.
- **`067-F004` (`relationships.fund_manager`):** Draft uses a custom `{manager, funds}` dict rather than the standard parent/child link shape.

---

## Local ignored evidence & verification

- `tmp/runs/golden-e2e-deepseek-20261216/offline-evaluation/{scores.json,report.md}`
- `tmp/runs/golden-e2e-deepseek-20261216/audit-20261219/{pre_integrity.json,wire_compaction_savings.json}`
- `tmp/runs/golden-e2e-deepseek-20261216/documents/<id>/{status.json,extraction.result.json}`
- `tmp/runs/golden-e2e-deepseek-20261216/traces/golden-ds-<id>/`
- Verified **477 passing tests** (`uv run --no-sync python -m pytest -q`), `git diff --check` clean, and 100% byte-identical SHA-256 integrity across all 107 `raw_documents/` and 26 `evaluations/ground_truth/` files.
