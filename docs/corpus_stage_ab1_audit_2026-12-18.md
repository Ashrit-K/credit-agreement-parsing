# Full-Corpus Stage A + Stage B1 Stress Test & Parser Audit — 2026-12-18

This report documents a 100% local, zero-API-cost stress test and parser fidelity audit across **all 107 preserved source files** in `raw_documents/` (**57 PDFs** + **50 HTML/HTM files**, spanning ~72 distinct agreements). Every file was processed sequentially in an isolated Python subprocess (`max_workers=1`, `1800s` per-file timeout) through Stage A (`convert_document`, default `use_hierarchy=True`) and Stage B1 (`build_chunks`), plus an in-memory `use_hierarchy=False` (`build_chunk_document(..., hierarchy=None)`) fallback check.

## Executive summary

- **Pass rate:** **107/107 (100%)** passed Stage A, **107/107 (100%)** passed Stage B1, and **107/107 (100%)** passed the in-memory A10-disabled B1 fallback check — zero crashes, zero timeouts, zero invariant violations.
- **Cache warming:** **98 fresh conversions** (50 PDFs + 48 HTML/HTM) and **9 cache hits** (7 PDFs + 2 HTML/HTM). All 107 files now have warm Stage A (`tmp/converted/`) and Stage B1 (`tmp/stage_b/`) caches.
- **Gzip SEC HTML normalization:** **25/50** `.htm` files were gzip-compressed and transparently decompressed without touching `raw_documents/`; **25/50** were plain HTML.
- **Scale processed:** **9,218 PDF pages**, **226,599 canonical reading-order leaves**, **48.52M canonical body characters**, and **10,989 B1 chunks** (9,127 PDF + 1,862 HTML).
- **Compute time:** Stage A cumulative CPU/wall time across the 98 fresh files was **17,838.3s** (~4h 57m active compute; **17,662.7s** PDF + **175.6s** HTML; total overnight elapsed wall time included macOS sleep/idle intervals); Stage B1 cumulative time was **11.7s** across all 107 files.
- **B1 chunk size & B2 batch-safety:** **0/10,989 chunks** exceed the 24,000-character B2 batch budget (max chunk across the entire corpus is **12,456 chars** in `057_Radio_One_2015_Credit_Agreement_8-K.pdf`).
- **Critical bug found & fixed (TDD):** `_walk_body_refs()` in `src/credit_agreement_extractor/hierarchy.py` only descended into `#/groups/` children and skipped `children` nested under `#/texts/` heading/title nodes. In Docling HTML exports for `013_cbre-ex10_1.htm` and `075_CBRE_2025_364-Day_Revolving_Credit_Agreement.htm`, this silently dropped **98% of both agreements** (501,878 chars + 51 tables in `013`; 411,602 chars + 35 tables in `075`). Fixed with two new regression tests in `tests/test_hierarchy.py` without changing `_CONVERSION_PROFILE`, `_CHUNKING_PROFILE`, or any golden PDF outputs.
- **Known `010` omission mystery closed:** Both `#/texts/97` (`1.735%` Fixed-Rate definition, page 11) and `#/texts/336` (Clause 2.1(a) `$25,000,000` Fixed-Rate Term Loan, page 19) **are 100% present and in exact reading order** (`ro_idx=204 → 205 → 206`) in the current `v3` canonical JSON and B1 chunks — explaining why the Dec 16 full-architecture run scored **11/11 (100%)** on `010`.
- **Upstream Docling HTML truncation identified:** `012_tmb-20250627xex10d1.htm` loses **~67%** of its text inside Docling's HTML backend (`stripped_text=379,135` vs. `document.md=124,606`), whereas `012_tmb-20250627xex10d1.pdf` retains 100% of the agreement.
- **Immutability & tests:** Post-run SHA-256 verification confirmed **0 added, 0 removed, 0 modified files** across all 107 files in `raw_documents/` and 26 files in `evaluations/ground_truth/`. Full test suite passes (**472 passed**).

---

## Stage A conversion & timing breakdown

| Format | Files | Fresh | Cached | Gzip normalized | Stage A OK | Cumulative Stage A time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| HTML / HTM | 50 | 48 | 2 | 25 / 50 | 50 / 50 | 175.6s (~3.7s/fresh file) |
| PDF | 57 | 50 | 7 | N/A | 57 / 57 | 17,662.7s (~353s/fresh PDF) |
| **Total** | **107** | **98** | **9** | **25** | **107 / 107** | **17,838.3s** |

### Slowest fresh PDF conversions
| Document | Pages | File size | Stage A elapsed |
| --- | ---: | ---: | ---: |
| `048_0001193125-22-206686.pdf` | 490 | 2,090 KB | 1,198.0s |
| `059_Denbury_2020_Credit_Agreement_8-K.pdf` | 382 | 11,873 KB | 983.3s |
| `006_0001104659-18-037241.pdf` | 190 | 1,502 KB | 982.1s |
| `039_exhibit103-ablcreditagreem.pdf` | 285 | 955 KB | 748.3s |
| `061_Blackstone_PES_2024_Credit_Agreement_10-Q.pdf` | 241 | 793 KB | 664.3s |

### Empty body pages & empty-grid tables
- **Empty body pages (PDF):** 16/57 PDFs have at least one canonical page with zero body items — led by `018_exhibit104termloanagreement.pdf` (27/232 pages), `017_exhibit101creditagreement.pdf` (3/244), `037` (2/169), `042` (2/113), and 12 PDFs with 1 empty page each (signature/cover/blank divider pages; none triggered a `pdftotext` silent-drop alert).
- **Empty-grid tables (HTML only):** 9/50 HTML files contain 1–3 empty layout tables (`072`: 3/31, `047`: 2/61, `036`: 2/4, `037`: 2/8, `065`: 2/18, `019`: 2/3, `029`: 1/9, `014`: 1/52, `076`: 1/14). **0/57 PDFs** produced an empty-grid table.

---

## Stage A10 hierarchy warnings & heading statistics

| Warning code | Total occurrences | Documents affected | Notes |
| --- | ---: | ---: | --- |
| `skipped_levels` | 819 | 56 / 107 | 56/57 PDFs (Docling inferred heading levels jump e.g. 0→2 or 2→5) |
| `no_headings` | 48 | 48 / 107 | 48/50 HTML files have no Docling `section_header` items (`013` and `075` recovered nested headings after the `_walk_body_refs` fix) |
| `flat_levels` | 3 | 3 / 107 | 1 PDF + 2 HTML files (`013`, `075`) with all headings at a single depth |
| `non_monotonic_pages` | 0 | 0 / 107 | Zero non-monotonic heading-page inversions across all 9,218 PDF pages |

- **PDF headings:** min = 2, median = 130, max = 407, max depth = 5.
- **HTML headings:** min = 1 (in `013`/`075` post-fix; 0 in the 48 `no_headings` HTML files), max = 138.

---

## Stage B1 chunking invariants & A10-disabled fallback parity

Every invariant passed on **107/107** files:

| Invariant | Result |
| --- | --- |
| `build_chunks()` succeeds (`stage_b1_status == "ok"`) | **107 / 107** |
| Exact 1-to-1 leaf coverage (`flattened == hierarchy["reading_order"]`, no duplicates) | **107 / 107** |
| Contiguous `previous_chunk_id` / `next_chunk_id` / `sequence_index` chain | **107 / 107** |
| In-memory `build_chunk_document(canonical, hierarchy=None)` succeeds | **107 / 107** |
| A10-disabled `source_reading_order == A10 reading_order` | **107 / 107** |
| A10-disabled all `heading_path == []` and valid neighbor chain | **107 / 107** |
| Chunks exceeding 24,000 chars (B2 batch-limit outliers) | **0 / 10,989** |

- **Chunk size distribution:** median-of-medians is **3,148 chars** (PDF, page-first) and **11,734 chars** (HTML, 12,000-char heading-aware fallback).
- **Largest chunks corpus-wide:** `057_Radio_One_2015_Credit_Agreement_8-K.pdf` (12,456 chars), followed by `022`/`023`/`047`/`025` HTML files capped cleanly at 12,000 chars.

---

## All-57-PDF `pdftotext` vs. Docling coverage audit

Comparing `/opt/homebrew/bin/pdftotext <pdf> -` page-by-page against canonical `document.docling.json` body text:

1. **Scanned / image-only PDFs (2/57 — relying on RapidOCR):**
   - `008_BAA_Redacted_Facility_Agreement.pdf`: `pdftotext = 0` chars → Docling RapidOCR recovered **293,318 body chars** across 129 pages.
   - `050_Cirrus_Logic_Credit_Agreement.pdf`: `pdftotext = 0` chars → Docling RapidOCR recovered **445,798 body chars** across 185 pages.
2. **Born-digital PDFs (55/57):**
   - `docling_body_chars / pdftotext_chars` ratio: **min = 0.998, median = 1.005, max = 1.056** — extraordinarily high end-to-end text retention across all 55 born-digital PDFs.
   - **Substantive `furniture` drops:** **0/57 PDFs** had substantive body paragraphs (>=80 chars) misclassified into `furniture`.
   - **Silent-drop pages flagged:** **1 page out of 9,218** across all 55 born-digital PDFs:
     - `043_d346985dex101.pdf` **page 109** (Assignment and Assumption Exhibit F-3 form table): `pdftotext = 847` chars, `docling_body = 16` chars (`word_recall = 0.05`). Root cause: Docling classified the rotated/boxed form schedule as `#/pictures/0`, nesting 158 single-character/fragment `#/texts/922..1080` items under `parent = #/pictures/0` (not `#/body`). Overall `043` ratio remains `0.998` (`341,065 / 341,680` chars).

---

## Paired PDF vs. HTML parity audit (35 pairs)

All 35 paired agreements (`012`–`047`, `054`) were compared after applying the `hierarchy.py` fix to `013_cbre-ex10_1.htm`:

- **Word parity:** **32/35 pairs** have `word_ratio` in **`0.956–1.013`** (virtually identical text extraction between PDF and HTML, including `013` jumping from `62.28` pre-fix to **`0.9986`** post-fix!).
- **Three `word_ratio` outliers (all explained):**
  - `012` (`word_ratio = 3.039`): **upstream Docling HTML truncation** — `012_tmb-20250627xex10d1.htm` has 379,135 stripped HTML text chars, but Docling's HTML converter exports only 124,606 Markdown chars (`0.33x`). The PDF counterpart (`012_tmb-20250627xex10d1.pdf`) retains 100% of the agreement.
  - `031` (`word_ratio = 0.913`) & `032` (`word_ratio = 0.887`): `pdftotext` matches Docling PDF at 98.7% (`735,533 / 745,534`) and 99.3% (`10,061 / 10,134`); the PDF-vs-HTML delta reflects HTML layout/spacer markup or exhibit formatting rather than PDF drops.
- **Table count differences (`pdf_tables < htm_tables` in 28/35 pairs):** SEC EDGAR HTML filings heavily use `<table>` tags for visual indentation, headers, and signature blocks (e.g. `017`: 678 HTML tables vs. 35 PDF tables; `023`: 187 vs. 19; `016`: 157 vs. 22) that Docling's PDF layout engine properly emits as normal paragraphs/lists. Text and numeric recall stay near `1.00`.
- **Numeric recall outliers (`023`, `043`):**
  - `023` (`pct_recall = 0.56`): spot-checking `0.350%` confirmed `0.350` **is** present in `023`'s PDF canonical JSON (formatted without an adjacent `%` sign in a separate table column).
  - `043` (`money_recall = 0.75`, `pct_recall = 0.41`): spot-checking `$12,825,000,000` confirmed it is absent even from raw `pdftotext` on `043_d346985dex101.pdf` (`in_pdftotext=False`, `in_htm_docling=True`) — the paired `.pdf` and `.htm` files in `raw_documents/` differ in exhibit content.

<details>
<summary>Full 35-pair PDF vs. HTML parity table</summary>

| Prefix | Word ratio (PDF/HTM) | Char ratio | Tables (PDF/HTM) | Section recall | `$` recall | `%` recall | Flags |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 012 | 3.0392 | 3.0345 | 8 / 1 | 1.000 | 1.000 | 1.000 | HTM truncated by Docling |
| 013 | 0.9986 | 0.9974 | 25 / 57 | 1.000 | 1.000 | 1.000 | `table_drop(25/57)` (fixed from 62.28!) |
| 014 | 0.9762 | 0.9728 | 13 / 52 | 1.000 | 1.000 | 1.000 | `table_drop(13/52)` |
| 015 | 0.9890 | 0.9809 | 11 / 42 | 1.000 | 1.000 | 1.000 | `table_drop(11/42)` |
| 016 | 0.9957 | 0.9925 | 22 / 157 | 1.000 | 1.000 | 1.000 | `table_drop(22/157)` |
| 017 | 0.9905 | 0.9827 | 35 / 678 | 0.688 | 1.000 | 1.000 | `table_drop(35/678)` |
| 018 | 0.9995 | 0.9973 | 45 / 113 | 1.000 | 1.000 | 1.000 | `table_drop(45/113)` |
| 019 | 0.9984 | 0.9960 | 2 / 3 | 1.000 | 1.000 | 1.000 | `table_drop(2/3)` |
| 020 | 0.9763 | 0.9615 | 8 / 40 | 1.000 | 1.000 | 1.000 | `table_drop(8/40)` |
| 021 | 0.9993 | 0.9977 | 4 / 118 | 1.000 | 1.000 | 1.000 | `table_drop(4/118)` |
| 022 | 0.9968 | 0.9918 | 6 / 30 | 1.000 | 1.000 | 1.000 | `table_drop(6/30)` |
| 023 | 0.9686 | 0.9531 | 19 / 187 | 0.988 | 0.963 | 0.556 | `table_drop(19/187)`, `pct_recall(0.56)` |
| 024 | 0.9895 | 0.9794 | 1 / 22 | 1.000 | 1.000 | 1.000 | `table_drop(1/22)` |
| 025 | 0.9987 | 0.9993 | 13 / 0 | 1.000 | 1.000 | 1.000 | — |
| 026 | 0.9863 | 0.9734 | 3 / 29 | 1.000 | 1.000 | 1.000 | `table_drop(3/29)` |
| 027 | 0.9965 | 0.9968 | 9 / 26 | 1.000 | 1.000 | 1.000 | `table_drop(9/26)` |
| 028 | 0.9989 | 0.9978 | 5 / 17 | 1.000 | 1.000 | 1.000 | `table_drop(5/17)` |
| 029 | 0.9670 | 0.9619 | 9 / 9 | 1.000 | 1.000 | 1.000 | — |
| 030 | 0.9941 | 0.9895 | 2 / 12 | 1.000 | 1.000 | 1.000 | `table_drop(2/12)` |
| 031 | 0.9134 | 0.9042 | 49 / 95 | 1.000 | 1.000 | 1.000 | `word_drop(0.913)`, `table_drop(49/95)` |
| 032 | 0.8869 | 0.8514 | 0 / 15 | 1.000 | 1.000 | — | `word_drop(0.887)`, `table_drop(0/15)` |
| 033 | 0.9822 | 0.9858 | 7 / 32 | 1.000 | 1.000 | 1.000 | `table_drop(7/32)` |
| 034 | 0.9921 | 0.9837 | 12 / 134 | 1.000 | 1.000 | 1.000 | `table_drop(12/134)` |
| 035 | 0.9560 | 0.9360 | 0 / 15 | 1.000 | — | — | `table_drop(0/15)` |
| 036 | 0.9820 | 0.9712 | 2 / 4 | 1.000 | 1.000 | 1.000 | `table_drop(2/4)` |
| 037 | 0.9837 | 0.9773 | 7 / 8 | 1.000 | 1.000 | 1.000 | — |
| 038 | 0.9992 | 0.9977 | 6 / 27 | 1.000 | 1.000 | 1.000 | `table_drop(6/27)` |
| 039 | 0.9851 | 0.9817 | 51 / 160 | 1.000 | 1.000 | 0.977 | `table_drop(51/160)` |
| 040 | 1.0131 | 0.9447 | 19 / 81 | 1.000 | 1.000 | — | `table_drop(19/81)` |
| 041 | 0.9869 | 0.9843 | 14 / 62 | 1.000 | 1.000 | 1.000 | `table_drop(14/62)` |
| 042 | 0.9828 | 0.9715 | 5 / 4 | 1.000 | 1.000 | 1.000 | — |
| 043 | 0.9977 | 0.9986 | 4 / 0 | 1.000 | 0.750 | 0.406 | `money_recall(0.75)`, `pct_recall(0.41)` |
| 044 | 0.9757 | 0.9616 | 5 / 9 | 1.000 | 1.000 | 1.000 | `table_drop(5/9)` |
| 047 | 1.0000 | 1.0016 | 13 / 61 | 1.000 | 1.000 | 1.000 | `table_drop(13/61)` |
| 054 | 0.9968 | 1.0010 | 4 / 45 | 1.000 | 1.000 | 1.000 | `table_drop(4/45)` |

</details>

---

## Root-cause diagnosis of `010_KYN-Term-Loan-Agreement-Dated-8.6.21.pdf`

`docs/extraction_reference_drafts.md` (2026-10-04) noted that inspected canonical text for `010` appeared to omit the `$25,000,000` fixed-rate tranche (`Clause 2.1(a)` / `1.735%`). Direct inspection against `pdftotext`, `pypdfium2`, `document.docling.json`, `document.hierarchy.json`, and `document.chunks.json` shows:

- **Page 11 (`chunk-000011`, `ro_idx=101`):** `#/texts/97` is present in canonical body and B1 chunks: `"'Fixed-Rate': means a rate per annum equal to 1.735%."`
- **Page 19 (`chunk-000019`, `ro_idx=204 → 205 → 206`):**
  - `#/texts/196` (`ro_idx=204`): `"2.1 Term Loans."`
  - `#/texts/336` (`ro_idx=205`): `"(a) Fixed-Rate Term Loan. Subject to the terms and conditions hereof, the Lender agrees to make a term loan (the 'Fixed-Rate Loan') to the Borrower on the Closing Date in a principal amount equal to $25,000,000..."`
  - `#/texts/197` (`ro_idx=206`): `"(b) Floating Rate Term Loan..."`
- **Root cause of the Oct 4 observation:** Docling assigned Clause 2.1(a) a non-contiguous `self_ref` (`#/texts/336` between `#/texts/196` and `#/texts/197`), so any array-index scan of `texts[195:200]` misses it, whereas `hierarchy["reading_order"]` and B1 chunks place `#/texts/336` in exact logical order (`ro_idx=205`). No silent drop exists in current `v3` Stage A/B1 output — corroborated by the 2026-12-16 live evaluation scoring **11/11 (100%)** on `010`.
- **Sibling corpus check:** Across all 55 born-digital PDFs, **0 other agreements** suffered a body-text omission of a core pricing/tranche clause in `document.docling.json` (only `043` page 109's Assignment Exhibit F-3 form schedule was grouped under `#/pictures/0`).

---

## Safe general fix applied

### `hierarchy.py` (`_walk_body_refs`) — descend into `#/texts/` children
- **Root cause:** Docling HTML exports (`013_cbre-ex10_1.htm`, `075_CBRE_2025_364-Day_Revolving_Credit_Agreement.htm`) nest child `#/texts/`, `#/groups/`, and `#/tables/` items under `#/texts/` `title` / heading nodes. `_walk_body_refs()` previously descended only into `#/groups/`, dropping 98% of both HTML documents in both A10-enabled and A10-disabled modes.
- **Fix:** Updated `_walk_body_refs()` in `src/credit_agreement_extractor/hierarchy.py` to also descend into `#/texts/` nodes that have non-empty `children` (with cycle detection), keeping `is_container=False` so the text node remains a leaf in `reading_order` and `container_path` stays restricted to `#/body` and `#/groups/*`. `#/tables/` children are intentionally not descended (already rendered in `table.data.grid`).
- **Scope & safety:** Zero PDFs in the 57-PDF corpus have `#/texts/` children; `_CONVERSION_PROFILE`, `_CHUNKING_PROFILE`, valid schemas, and all golden PDF caches remain 100% unchanged.
- **Verification:**
  - Added two failing-then-passing TDD tests in `tests/test_hierarchy.py`: `test_traverses_children_nested_under_text_items` and `test_rejects_text_reference_cycle`.
  - Re-ran `013_cbre-ex10_1.htm` (`9,283 → 529,264` body chars, `1 → 54` chunks, PDF/HTM word ratio `62.28 → 0.9986`) and `075_CBRE_2025_364-Day_Revolving_Credit_Agreement.htm` (`7,787 → 435,842` body chars, `1 → 46` chunks).
  - Full test suite: **472 passed** (`uv run --no-sync python -m pytest -q`).

---

## Prioritized next steps

1. **Prefer PDF over HTML when both exist for `012`-style filings:** Document or guard against Docling's upstream HTML truncation on `012_tmb-20250627xex10d1.htm` (33% text retention vs. 100% on `012_tmb-20250627xex10d1.pdf`), e.g. by surfacing a Stage A diagnostic warning when HTML Markdown length is `<50%` of stripped source HTML text.
2. **Resume the remaining 5/8 golden live extractions (`012`, `067`, `008`, `002`, `003`):** Now that the \$10 OpenCode balance is live and both DeepSeek V4 models passed health checks, all Stage A/B1 caches and prior B2/E1 checkpoints are warm for low-cost resumption.
3. **Human-review & promote the 97-fact golden extraction reference (`:60902`)** and expand reference coverage to the 3 newer Stage D specialists (`maturity_repayment`, `covenants`, `security_defaults`).

## Local ignored evidence

- `tmp/runs/corpus-stage-ab1-audit-20261218/pre_integrity.json`
- `tmp/runs/corpus-stage-ab1-audit-20261218/results.jsonl`
- `tmp/runs/corpus-stage-ab1-audit-20261218/diagnostics.json`
