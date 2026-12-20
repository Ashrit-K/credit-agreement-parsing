# 2026-12-20 Offline 4-Specialist Accuracy, Grounding & Citation-Fidelity Audit (8/8 Golden Agreements)

> [!IMPORTANT]
> **Provisional vs. Human-Certified Gold Boundary:** All recall and precision numbers in this report are **provisional estimates** derived strictly offline (\$0 OpenCode / zero LLM API calls) from the saved 8/8 golden extractions (`tmp/runs/golden-e2e-deepseek-20261216/`) against two AI-drafted reference packets (`reference.draft.json` v1 and strictly blind `reference.draft.v2.json`) plus direct source verification of 117 records. **Zero facts have been human-approved in the SQLite review store yet**, so `scoring_eligible_for_certified_gold` remains `false` and `Stage D extraction evaluations` remains `Pending` until human review and promotion via `extraction_review --promote`.

## 1. Executive Summary

- **Scope & Cost:** 100% local offline audit (`$0.00` OpenCode spend, 0 LLM calls) covering **all 4 Stage D specialists** (`core_terms`, `maturity_repayment`, `covenants`, `security_defaults`) across **all 8 completed golden agreements** (`011`, `002`, `003`, `008`, `012`, `010`, `057`, `067`) — **877 extracted records** and **2,720 item citations** total.
- **Blind Reference Discipline:** The new 97-fact v2 provisional reference (`evaluations/ground_truth/extraction_drafts/2026-12-20-full-specialists/reference.draft.v2.json`, covering `maturity_repayment`, `covenants`, and `security_defaults`) was drafted strictly from canonical `document.docling.json` and `document.chunks.json` and frozen (`sha256=c4282bf44feec4bd54f980867db1d4b7d84e7970f836eff0802865e15a694dfd`) in `v2_draft_freeze.json` **before opening any `extraction.result.json`**.
- **Provisional Recall (194 facts across all 4 specialists — 97 v1 + 97 blind v2; 192 assessed):**
  - **Combined deterministic scorer:** **184/192 strict match (`95.8%`)**, **189/192 match+partial (`98.4%`)**, 3 missing, 0 contradictions, 0 `pipeline_failed` (2 v1 `unresolved` shapes).
  - **v1 (`core_terms`, 95 assessed):** **91/95 strict (`95.8%`)**, **95/95 match+partial (`100.0%`)**, 0 missing.
  - **v2 (3 newer specialists, 97 assessed):** **93/97 strict (`95.9%`)**, **94/97 match+partial (`96.9%`)**, 1 partial, 3 missing. Manual adjudication of all 4 non-matches shows 2 are deterministic lexical-variant false negatives (`011-V2-F006`, `012-V2-F013`) and only **2 are genuine extractor gaps** (`003-V2-F011` cross-default `$200M` threshold unresolved from Stage E `Material Indebtedness`; `010-V2-F007` senior unsecured status omitted in `guarantees_and_security`), corresponding to **95/97 (`97.9%`)** adjudicated strict recall.
- **100% Automated Structural & Numeric/Date Grounding (all 877 records):**
  - **Citation resolution:** **2,720 / 2,720 (`100.0%`)** cited `evidence_item_ids` resolve in `source_evidence`; **0** uncited records; **0** dangling cross-references (`facility_id`, `party_id`, `lender_party_id`, `provider_party_ids`); **0** true exact semantic duplicates.
  - **Automated numeric & date check:** **249 / 270 (`92.2%`)** checkable numeric/date fields matched directly in their cited `source_evidence` text; **21 records flagged** for manual inspection.
- **Source-Verified Precision & Hallucination Audit (117 records: ALL 21 flagged + 96 stratified unflagged, 12/doc, 3/specialist, `seed=20261220`):**
  - **Hallucination rate:** **`0 / 117` (`0.0%`, 95% Wilson CI `[0.0%, 3.2%]`)**. Not a single fabricated number, date, party, covenant, or clause appeared across all 117 source-checked records.
  - **Factually faithful to filing:** **`116 / 117` (`99.1%`)** (population-weighted estimate **`99.0%`**); the single minor factual error was `067:call_protection[0]` labeling `"voluntary full prepayment under Section 2.2(c)"` instead of `Section 2.2(d)(i)` while getting the 5.00% Final Payment rate and all triggers right.
  - **Strict Credit-Agreement-Scoped Precision (penalizing scope bleed, prose-in-date misuse, boilerplate/definition noise, and missing secondary/Stage E citations):**
    - **All 117 checked (100% census of flagged stratum):** `92/117` (`78.6%`, 95% CI `[70.4%, 85.1%]`), `19` `partially_accurate` (`16.2%`), `6` `citation_mismatch` (`5.1%`).
    - **Unflagged stratified sample (96 records):** `84/96` (`87.5%`, 95% CI `[79.4%, 92.7%]`), `9` `partially_accurate` (`9.4%`), `3` `citation_mismatch` (`3.1%`).
    - **Population-weighted Horvitz–Thompson estimate across all 877 records:** **`86.3%` strict precision**, **`10.3%` partially accurate**, **`3.4%` citation mismatch**, **`0.0%` hallucinated**.

---

## 2. Per-Specialist Provisional Recall (v1 + Blind v2)

Scored offline with `evaluations/extraction_scorer.py` (`tmp/runs/golden-e2e-deepseek-20261216/offline-evaluation/` and `offline-evaluation-v2/`):

| Specialist | Reference Packet | Assessed Facts | Match | Partial | Missing | Strict Recall | Match+Partial | Genuine Extractor Gaps |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `core_terms` | v1 (`2026-10-04`, 97 facts, 2 unresolved) | 95 | 91 | 4 | 0 | **95.8%** | **100.0%** | 0 missing (4 partial: `008` redacted margin review note, `012` L/C sublimit notation, `067` Basic Rate/floor formula phrasing) |
| `maturity_repayment` | v2 blind (`2026-12-20`, 34 facts) | 34 | 34 | 0 | 0 | **100.0%** | **100.0%** | 0 |
| `covenants` | v2 blind (`2026-12-20`, 23 facts) | 23 | 22 | 0 | 1 | **95.7%** | **95.7%** | 0 (`011-V2-F006` is a reference synonym false-negative; `Liens Restriction` was extracted) |
| `security_defaults` | v2 blind (`2026-12-20`, 40 facts) | 40 | 37 | 1 | 2 | **92.5%** | **95.0%** | 2 (`003-V2-F011` cross-default `$200M` threshold null; `010-V2-F007` unsecured status omitted) |
| **Combined (4 specialists)** | **v1 + v2 (194 facts)** | **192** | **184** | **5** | **3** | **95.8%** | **98.4%** | **2 genuine v2 gaps (+ 4 v1 partials)** |

### Per-Document Recall Breakdown (All 8 Golden Agreements)

| Doc | Agreement | v1 Match/Assessed (`core_terms`) | v2 Match/Assessed (3 specialists) | Combined Strict | v2 Non-Matches & Root Cause |
| --- | --- | ---: | ---: | ---: | --- |
| `011` | Amerigo Standby Credit Agreement | 14/14 (100.0%) | 11/12 (91.7%) | 25/26 (96.2%) | `011-V2-F006` (`missing` in scorer): lexical synonym artifact (`Liens Restriction` extracted verbatim, reference listed `["lien", "encumbrance", "security"]`) |
| `002` | Informa UK Bridge Facility | 11/11 (100.0%) | 12/12 (100.0%) | 23/23 (100.0%) | None |
| `003` | American Axle First-Lien Bridge (395p) | 13/13 (100.0%) | 11/12 (91.7%) | 24/25 (96.0%) | `003-V2-F011` (`partial`): **genuine gap** — cross-default extracted without resolving `$200,000,000` from Stage E `Material Indebtedness` (`#/texts/344`) |
| `008` | BAA Redacted Facility (OCR) | 11/12 (91.7%) | 13/13 (100.0%) | 24/25 (96.0%) | None |
| `012` | Conagra Revolving Credit Agreement | 9/10 (90.0%) | 12/13 (92.3%) | 21/23 (91.3%) | `012-V2-F013` (`missing` in scorer): lexical variant artifact (all Section 8.02 remedies extracted as `"Automatic acceleration..."` / `"Cash collateralization..."` vs. reference keywords `"automatically"` / `"cash collateralize"`) |
| `010` | Kayne Anderson Term Loan | 11/11 (100.0%) | 10/11 (90.9%) | 21/22 (95.5%) | `010-V2-F007` (`missing`): **genuine gap** — Section 3.24 senior unsecured ranking (`#/texts/402`) omitted from `guarantees_and_security` |
| `057` | Radio One Credit Agreement (8-K) | 8/8 (100.0%) | 11/11 (100.0%) | 19/19 (100.0%) | None (all 11 Credit Agreement Exhibit 10.1 facts matched; note co-filed Notes Indenture scope bleed documented in Section 4) |
| `067` | RxSight / Oxford Loan & Security (HTML) | 14/16 (87.5%) | 13/13 (100.0%) | 27/29 (93.1%) | None |

---

## 3. Automated Grounding Audit (100% of 877 Records) & Source-Verified Precision (117 Records)

### 3.1 100% Automated Structural & Value-Grounding Audit

Saved in `tmp/runs/golden-e2e-deepseek-20261216/audit-20261220/automated_grounding.json`:

| Specialist | Total Records | Citations Resolved | Uncited Records | Dangling Cross-Refs | True Exact Dups | Checkable Values Matched | Grounding-Flagged Records |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `core_terms` | 162 | 584 / 584 (100%) | 0 | 0 | 0 | 93 / 96 (96.9%) | 3 |
| `maturity_repayment` | 146 | 409 / 409 (100%) | 0 | 0 | 0 | 14 / 28 (50.0%) | 14 |
| `covenants` | 320 | 761 / 761 (100%) | 0 | 0 | 0 | 66 / 70 (94.3%) | 4 |
| `security_defaults` | 249 | 966 / 966 (100%) | 0 | 0 | 0 | 76 / 76 (100.0%) | 0 |
| **Total** | **877** | **2,720 / 2,720 (100%)** | **0** | **0** | **0** | **249 / 270 (92.2%)** | **21** |

*Note on the 21 automated flags:* 8 of the 21 flags were **automated-check false alarms** on genuinely accurate records (`002:maturity_terms[0]` accurate date arithmetic `24 July 2024 + 12 Months = 24 July 2025`; 4 written English numerals `"ten"`, `"one"`, `"fifteen"` in `002`/`010`; Unicode fraction `"¼ of 1%"` in `057:repayment_terms[3]`; `103% -> 3%` premium and `"at par" -> 0%` in `003:call_protection[3..4]`). The remaining **13 of 21** uncovered real citation or schema/scope issues (detailed in Section 4).

### 3.2 Source-Verified Precision & Hallucination Breakdown (117 Audited Records)

Saved in `tmp/runs/golden-e2e-deepseek-20261216/audit-20261220/precision_audit.json` (100% census of all 21 flagged records + deterministic stratified sample of 96 unflagged records, 12/doc, 3/specialist, `seed=20261220`):

| Stratum / Specialist | Checked | Supported Accurate | Partially Accurate | Citation Mismatch | Unsupported / Hallucinated | Strict Precision (95% Wilson CI) | Factually Faithful to Filing |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Stratum 1: Automated-Flagged (100% census)** | 21 | 8 | 10 | 3 | **0** | 38.1% `[20.8%, 59.1%]` | 21/21 (100.0%) |
| **Stratum 2: Unflagged Stratified Sample** | 96 | 84 | 9 | 3 | **0** | **87.5%** `[79.4%, 92.7%]` | 95/96 (99.0%) |
| **All Checked (Unweighted)** | **117** | **92** | **19** | **6** | **0** | **78.6%** `[70.4%, 85.1%]` | **116/117 (99.1%)** |
| **Population-Weighted Estimate (N=877)** | — | — | — | — | — | **86.3%** (10.3% partial, 3.4% cite-gap) | **99.0%** |
| `core_terms` (all checked: 3 flagged + 24 unflagged) | 27 | 24 | 0 | 3 | 0 | 88.9% `[71.9%, 96.2%]` | 27/27 (100.0%) |
| `maturity_repayment` (14 flagged + 24 unflagged) | 38 | 24 | 14 | 0 | 0 | 63.2% `[47.3%, 76.6%]` | 37/38 (97.4%) |
| `covenants` (4 flagged + 24 unflagged) | 28 | 26 | 1 | 1 | 0 | 92.9% `[77.4%, 98.0%]` | 28/28 (100.0%) |
| `security_defaults` (0 flagged + 24 unflagged) | 24 | 18 | 4 | 2 | 0 | 75.0% `[55.1%, 88.0%]` | 24/24 (100.0%) |

**Key takeaway:** Hallucination is **0.0%** across all 117 audited records, and unflagged strict precision is **87.5%**. The gap between factual faithfulness (`99.0%`) and strict credit-agreement precision (`86.3%` weighted) is driven almost entirely by **four systemic, fixable prompt/schema failure modes** rather than fabrication.

---

## 4. Concrete Error Taxonomy (All Observed Failure Modes)

Every non-clean record found in the 117-record precision audit and the 97-fact blind v2 recall audit falls into six concrete categories:

### 4.1 Multi-Instrument SEC 8-K Scope Bleed (`057` — 41 of 106 total records; 6 of 117 audited records)
- **What happened:** `057_Radio_One_2015_Credit_Agreement_8-K.pdf` bundles both a **7.375% Senior Secured Notes Indenture** (pages 6–122) and the **Exhibit 10.1 Term Loan Credit Agreement** (pages 123–230). While `core_terms` stayed 100% inside the Credit Agreement (`10/10` records), the three newer specialists extracted **41 records from the Notes Indenture** alongside **55 from the Credit Agreement** (`maturity_terms`: 1/2, `repayment_terms`: 3/8, `call_protection`: 4/6, `covenants`: 13/31, `guarantees_and_security`: 11/25, `defaults_and_remedies`: 9/24).
- **Important nuance:** Zero records mixed the two instruments (`0` cross-contaminated records), and the model conscientiously set `facility_id: null` and appended `(Indenture)` to covenant names (e.g., `057:covenants[8]` `Limitation on Affiliate Transactions (Indenture)` citing `#/texts/902..906`, `057:call_protection[2]` 107.375% Notes equity clawback `#/texts/718`, `057:repayment_terms[0]` Notes bullet due April 15, 2022 `#/texts/725`). The model did what it wasn't told not to do.

### 4.2 Prose Formulas & Permitted Third-Party Debt Baskets Stuffed into `maturity_terms.stated_maturity_date` (`003` — 9 audited records; `012` — 1 record)
- **What happened:** In `003` (395-page American Axle Bridge Credit Agreement), `maturity_repayment` placed relative-date prose directly into `stated_maturity_date` (e.g., `003:maturity_terms[0]` `"first anniversary of the Closing Date"`, `003:maturity_terms[2]` full `Maturity Date` definition) AND extracted 6 permitted third-party debt basket maturity restrictions (`Alternative Incremental Facility Debt` `[8]`, `Credit Agreement Refinancing Indebtedness` `[9]`, `Permanent Acquisition Financing Indebtedness` `[10]`, `Permitted Refinancing Indebtedness` `[11]`, `Ratio Debt` `[12]`, pre-existing `Senior Notes due 2027/2028/2029` `[13]`) plus a `Certain Funds Period` waiver clause (`[7]`) as `maturity_terms` records with `facility_id: null`. Similarly, `012:call_protection[2]` extracted `Excluded Acquisition Debt` (<=101% redemption cap on future acquisition debt, properly marked `status: "uncertain"` and `facility_id: null`).
- **Minor format note:** `002:maturity_terms[0]` accurately computed `"24 July 2025"` from Signing Date (`24 July 2024`) + `12 Months`, but emitted prose date format rather than ISO `YYYY-MM-DD`.

### 4.3 Missing Stage E Definition & Secondary-Clause Citations (`citation_mismatch` — 6 of 117 audited records)
- **Stage E definition citation omission (`003:interest[0..2]`):** `benchmark_floor_rate` values (`0.01` for ABR, `0.0` for Term SOFR and Daily Simple RFR) are **100% factually accurate** per canonical definitions `#/texts/59` (`Alternate Base Rate` 1.00% floor) and `#/texts/286` (`Floor` = zero), which Stage E injected into the prompt — but the specialist omitted `#/texts/59` and `#/texts/286` from each record's `evidence_item_ids`.
- **Secondary clause/remedy citation omission (`010:defaults_and_remedies[5,10]`, `067:covenants[20]`):** In `010`, default triggers cited `#/texts/454`/`459` and acceleration `#/texts/285`, while appending real remedies (`Default interest at an additional 2% per annum`, `Set-off rights`) whose clauses (`#/texts/351`, `#/texts/470`) were omitted from `evidence_item_ids`. In `067:covenants[20]`, the summary incorporated real `Excluded Accounts` details (`$750,000` `xxx3771`, Merrill Lynch ZBA) from `#/texts/240` without citing `#/texts/240`.

### 4.4 Boilerplate / Definition Noise & Unsecured-Facility Misclassification (`008`, `010`, `012`)
- **`010-V2-F007` (v2 recall miss) & `012:guarantees_and_security[7]`:** On unsecured credit agreements (`010` Section 3.24 pari passu unsecured; `012` senior unsecured revolver), `security_defaults` classified boilerplate lender Federal Reserve pledge clauses (`012` Section 10.06(e) `#/texts/771`; `010` Section 9.6(e)) and negative-lien carve-out baskets (`010` Section 6.3) as `kind: "collateral"`, while omitting `010`'s explicit senior unsecured status altogether.
- **`008:guarantees_and_security[3]`:** Extracted the bare defined term `"Security"` (`#/texts/356`) as a `guarantees_and_security` record.

### 4.5 Unresolved Stage E Threshold in Cross-Default (`003-V2-F011` — v2 recall partial)
- `003`'s `security_defaults` specialist extracted both `Material Indebtedness` cross-default clauses (`Article VII (f)` and `(h)`) with `threshold_amount: null`, failing to populate `$200,000,000` from the `Material Indebtedness` definition (`#/texts/344`), whereas inline `$200,000,000` in the judgment default clause (`Article VII (l)`) was extracted cleanly.

### 4.6 Single Minor Subsection Mislabel (`067:call_protection[0]` — 1 of 117 audited records)
- Extracted the 5.00% Final Payment exit fee (`#/texts/565`, `#/texts/569`) and all triggers accurately, but listed `"voluntary full prepayment under Section 2.2(c)"` in `applies_to_triggers` — Section `2.2(c)` is Mandatory Prepayments on acceleration, whereas voluntary full prepayment is Section `2.2(d)(i)`.

---

## 5. Prioritized General Engineering Fixes (No Document-Specific Hardcoding)

1. **P0 — Enforce ISO `YYYY-MM-DD` (or `null`) on `MaturityRecord.stated_maturity_date` in D3 + prompt:** Reject prose descriptions in `stated_maturity_date` (require ISO date or `null`, putting relative-date formulas in `maturity_formula`) and instruct `maturity_repayment` to extract only facilities created by the subject credit agreement (excluding permitted future debt baskets such as Ratio Debt / Refinancing Indebtedness / pre-existing notes).
2. **P0 — Multi-instrument filing scope rule in Stage D specialist prompts:** When a filing (e.g., SEC Form 8-K) bundles a credit agreement with a separate bond indenture or ancillary instrument, instruct secondary specialists (`maturity_repayment`, `covenants`, `security_defaults`) to match `core_terms` scope and extract only obligations governing the extracted `facilities` (or explicitly tag non-credit-agreement exhibits for exclusion).
3. **P1 — Require citing Stage E definition `item_id`s whenever a defined term supplies a numeric field:** Update Stage D prompts (and optionally add a D3 warning/check) so whenever a floor rate, cross-default threshold (`Material Indebtedness`), or basket cap comes from a Stage E definition, the specialist MUST include that definition's `item_id` in `evidence_item_ids` and populate structured numeric fields (`threshold_amount`, `benchmark_floor_rate`) from Stage E definitions.
4. **P1 — Explicit `unsecured` handling & boilerplate filtering in `security_defaults`:** Add an explicit `unsecured` (or `ranking`) prompt rule so unsecured agreements emit a clean unsecured-ranking record instead of leaving unsecured status unrecorded, and explicitly exclude boilerplate lender-side Federal Reserve pledge clauses (`Section 9.6(e)` / `10.06(e)`), bare defined-term quotes, and negative-lien carve-out baskets from `kind="collateral"`.

---

## 6. Turning Provisional Estimates into Human-Certified Gold

Both `reference.draft.json` (v1, 97 `core_terms` facts) and `reference.draft.v2.json` (v2, 97 `maturity_repayment`/`covenants`/`security_defaults` facts) are compatible with the offline human review app (`src/credit_agreement_extractor/extraction_review.py`):

1. **Review & approve facts locally against original PDFs/HTMLs:**
   ```bash
   # Review v1 core_terms draft (default)
   uv run --no-sync python -m credit_agreement_extractor.extraction_review --port 60902

   # Review v2 maturity/covenants/security-defaults draft
   uv run --no-sync python -m credit_agreement_extractor.extraction_review \
     --draft evaluations/ground_truth/extraction_drafts/2026-12-20-full-specialists/reference.draft.v2.json \
     --port 60902
   ```
2. **Promote human-approved/edited decisions to a frozen certified-gold snapshot** (refuses with `ValueError` if 0 human-approved facts exist; re-verifies draft and source SHA-256 hashes):
   ```bash
   uv run --no-sync python -m credit_agreement_extractor.extraction_review \
     --draft evaluations/ground_truth/extraction_drafts/2026-12-20-full-specialists/reference.draft.v2.json \
     --promote evaluations/ground_truth/certified_gold/2026-12-20-v2-certified.json
   ```
3. **Score any run offline against the certified-gold snapshot** (`extraction_scorer.py` automatically reports `reference_tier: "human_approved"` and `scoring_eligible_for_certified_gold: true`):
   ```bash
   uv run --no-sync python evaluations/extraction_scorer.py \
     --reference evaluations/ground_truth/certified_gold/2026-12-20-v2-certified.json \
     --run-root tmp/runs/golden-e2e-deepseek-20261216
   ```

---

## 7. Artifact & Verification Summary

- **Local commits on `main` (not pushed):** `5506470` (Dec 18 `hierarchy.py` fix + corpus audit), `59f7a7f` (Dec 19 D2 wire compaction + UI polish + 8/8 golden eval).
- **Blind v2 reference draft:** `evaluations/ground_truth/extraction_drafts/2026-12-20-full-specialists/reference.draft.v2.json` (`sha256=c4282bf44feec4bd54f980867db1d4b7d84e7970f836eff0802865e15a694dfd`, frozen before opening any `extraction.result.json`).
- **Audit artifacts:** `tmp/runs/golden-e2e-deepseek-20261216/audit-20261220/{pre_integrity.json,v2_draft_freeze.json,automated_grounding.json,precision_audit.json}`, `offline-evaluation/`, `offline-evaluation-v2/`.
- **Offline tooling extensions (TDD):** `evaluations/extraction_scorer.py` (+ `tests/test_extraction_scorer.py`) and `src/credit_agreement_extractor/extraction_review.py` (+ `tests/test_extraction_review.py`).
- **Integrity:** Verified 100% byte-identical SHA-256 across all 107 `raw_documents/` files, all 26 pre-existing `evaluations/ground_truth/` files, frozen `reference.draft.v2.json`, and all 8 `extraction.result.json` files.
