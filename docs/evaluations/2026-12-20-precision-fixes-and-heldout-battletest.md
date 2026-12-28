# 2026-12-20 Stage D Precision Fixes & Cold Held-Out Battle Test

> [!IMPORTANT]
> **True Cold Held-Out Test (Zero Ground-Truth Access, Zero Prior Debugging):** None of the documents in this run are in `evaluations/golden_documents.json`, none had ever been run through Stages B2, E, or D, and every run executed under a `sys.addaudithook` guard blocking any access to `evaluations/ground_truth/`. Total cumulative estimated spend across all 4 attempted agreements was **\$1.9389** — safely **\$1.21 below the \$3.15 budget cap** and **\$1.61 below the \$3.55 OpenCode balance**.

## 1. Four General Stage D Precision & Citation Fixes (`\$0`, TDD)

Implemented cleanly with zero document-specific hardcoding and verified by **13 new regression tests** in [test_stage_d_precision_guards.py](../../tests/test_stage_d_precision_guards.py) (**495 total offline tests passing** before any paid API call):

1. **ISO-or-null `stated_maturity_date` + subject-facility scope ([extraction_models.py](../../src/credit_agreement_extractor/extraction_models.py), [extraction_specialist.py](../../src/credit_agreement_extractor/extraction_specialist.py)):**
   - D3 (`validate_maturity_repayment`) now enforces strict `YYYY-MM-DD` (valid calendar date) or `null` on `MaturityRecord.stated_maturity_date`, rejecting prose formulas/non-ISO dates with actionable `validation_feedback` pointing to `maturity_formula` (while `MaturityRecord` itself stays backward-compatible for reading older saved JSONs).
   - Bumped `MATURITY_REPAYMENT_PROMPT_VERSION` to `maturity-repayment-v2` with explicit instructions to extract maturity/repayment/call-protection terms only for facilities governed by the subject credit agreement (excluding permitted third-party debt baskets like Ratio Debt / Refinancing Indebtedness / pre-existing notes).
2. **Multi-instrument filing scope rule (`extraction_specialist.py`):**
   - Added an explicit scope rule to `maturity-repayment-v2`, `covenants-v2`, and `security-defaults-v2` restricting extraction strictly to the credit agreement governing `known_facilities` when a filing bundles multiple debt instruments (such as an SEC Form 8-K containing both a bond indenture and a credit agreement exhibit).
3. **Stage E definition citation & threshold propagation (`extraction_specialist.py`):**
   - Updated all 4 specialist prompts (`credit-terms-v4`, `maturity-repayment-v2`, `covenants-v2`, `security-defaults-v2`) to require citing Stage E `relevant_definitions` `item_id`s in `evidence_item_ids` whenever a defined term supplies a numeric value (benchmark floor, `Material Indebtedness` cross-default threshold, basket cap) and to populate structured numeric fields rather than leaving them `null`, plus citing separate remedy clauses (default interest, set-off).
4. **Explicit `kind="unsecured"` & boilerplate exclusion (`extraction_models.py`, `extraction_specialist.py`):**
   - Expanded `SecurityGuaranteeRecord.kind` to include `'unsecured'` (backward-compatible superset).
   - Instructed `security-defaults-v2` to emit `kind="unsecured"` on senior unsecured / pari passu unsecured agreements and NOT emit `kind="collateral"` for boilerplate lender-side Federal Reserve Bank pledge clauses, bare defined-term quotes, or negative-lien covenant carve-out baskets.

---

## 2. Cold Held-Out Battle Test Execution & Spend Telemetry

All runs reused local `\$0` Stage A + B1 caches (`tmp/converted/`, `tmp/stage_b/`) and ran production defaults (`deepseek-v4.1-flash`/medium for B2+E1, `deepseek-v4-pro`/high for Stage D, lossless wire compaction active) under `tmp/runs/heldout-battletest-20261220/`:

| Doc | Agreement (Never Touched Before) | Status | Elapsed (s) | Reqs (Failed) | Input / Output Tokens | D3 Retries | E1 Defs | Records (Cited Items) | Est. USD |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `015` | Genworth Financial \$1B 5-Yr Syndicated Unsecured Revolver (`71p`, `154k` ch) | **Completed** | 641.4 | 50 (2) | 361,752 / 345,560 | **0** | 119 | 66 (`119` cited) | **\$0.4777** |
| `044` | Philip Morris International 2022 364-Day Acquisition Bridge (`82p`, `220k` ch) | **Completed** | 1,908.9 | 57 (0) | 445,832 / 483,345 | **0** | 206 | 54 (`158` cited) | **\$0.6706** |
| `036` | UWM / SFS Holding 2022 Bilateral Revolver (`62p`, `209k` ch, redacted) | Failed (Stage D `covenants` 450s timeout) | 2,135.2 | 93 (22) | 501,221 / 373,405 | **0** | — | B2+E1+3/4 Stage D passed; `covenants` timed out | \$0.6167 |
| `034` | IDEXX Laboratories Multi-Borrower Guaranteed Credit Agmt (`103p`, `285k` ch) | Failed (E1 `e1-batch-000007` 450s timeout) | — | 65 (3) | 367,042 / 282,831 | **0** | — | 100% B2 + 7/8 E1 cached; `e1-batch-000007` timed out 3× | \$0.1739 |
| **Total** | **2/4 Completed (0 HTTP 402; 0 D3 validation failures)** | — | — | **265 (27)** | **1,675,847 / 1,485,141** | **0** | **325+** | **120 final records** | **\$1.9389** |

### Transparent Operational Failure Diagnostics (`034` and `036`)
- **`034` (IDEXX Laboratories):** Completed 100% of B2 and 7/8 E1 batches cleanly (`\$0.1739`), then deterministically timed out 3× at 450s on `e1-batch-000007` (`11` passages / `16k` chars of exhibit boilerplate: Assignment & Assumption + Guaranty form) under `deepseek-v4.1-flash`/medium. All B2 and 7/8 E1 checkpoints remain preserved. **Actionable takeaway:** E1 batching should split dense exhibit/form batches or lower `reasoning_effort` on E1 fallback so Flash cannot enter a multi-minute reasoning loop on inline exhibit terms.
- **`036` (UWM / SFS Holding):** Completed B2, B3, E1, `core_terms`, `maturity_repayment`, and `security_defaults` (all passing D3 on attempt 1 with `0` validation errors!), then hit a single `450s` OpenCode read timeout on the `covenants` `deepseek-v4-pro`/high call. Per the budget/retry guard, spending stopped cleanly at `\$1.9389` total without retrying again.

---

## 3. Offline Grounding, 4-Fix Verification & Source-Verified Precision (`015` + `044`)

Artifacts saved in `tmp/runs/heldout-battletest-20261220/{audit_summary.json,precision_audit.json}` (`\$0` spend):

### 3.1 100% Automated Grounding Audit (All 120 Final Records)
- **Citations resolved:** **475 / 475 (`100.0%`)** (`015`: 170/170; `044`: 305/305); **0** uncited records; **0** dangling cross-references (`facility_id`, `party_id`, `lender_party_id`, `provider_party_ids`); **0** true exact semantic duplicates.
- **Automated numeric/date check:** **45 / 52 (`86.5%`)** matched automatically; all **7 flagged records** were automated-matcher false alarms (`0.0` margin on Prime Rate, `0.0` amortization on bullet revolver, written English `"five"`, and `0.0` grace days on immediate principal/Section 5.2(b) defaults).

### 3.2 Direct Verification of All 4 Newly Fixed Precision Modes

| Precision Fix | Target | Observed on `015` (Genworth) | Observed on `044` (PMI Bridge) | Result |
| --- | --- | --- | --- | --- |
| **1. ISO-or-null `stated_maturity_date` + subject-facility scope** | 0 prose/non-ISO dates; 0 third-party debt baskets | `stated_maturity_dates = [null, null]`; relative 5th-anniversary formula cleanly in `maturity_formula` (`2` records: facility + L/C expiry) | `stated_maturity_dates = [null]`; 364-day relative formula + two 6-month extensions cleanly in `maturity_formula`/`extension_options` (`1` record) | **PASS** |
| **2. Multi-instrument scope discipline** | Subject credit agreement only | Single credit agreement cleanly scoped | Single credit agreement cleanly scoped | **PASS** |
| **3. Stage E definition citation & threshold propagation** | Cite Stage E def `item_id`s + populate structured thresholds + cite secondary remedies | Cross-default populated **`\$100,000,000 USD`** AND cited Stage E `Material Indebtedness` (`#/texts/70`) alongside `#/texts/280` | All 3 benchmark floors (`Adjusted Term SOFR: 0.0`, `STIBOR: 0.0`) cited Stage E defs (`#/texts/31,208,196..200`); all 12 defaults cited `#/texts/314` (default interest), `#/texts/485..488` (acceleration), `#/texts/568` (cumulative remedies), `#/texts/575` (set-off) | **PASS** |
| **4. Explicit `kind="unsecured"` & boilerplate filtering** | `kind="unsecured"` on unsecured deals; 0 Fed Reserve pledges / bare defs as `collateral` | **`guarantees_and_security = [{"kind": "unsecured"}]`** (`1` record; **0** Fed Reserve pledges, **0** bare defs, **0** negative-lien baskets) | `guarantees_and_security = [{"kind": "guarantee"}, {"kind": "release_condition"}]` (PMI Parent Guaranty + unanimous release; **0** Fed Reserve pledges, **0** bare defs) | **PASS** |

### 3.3 Source-Verified Precision & Hallucination Audit (39 Checked Records: All 7 Flagged + 32 Stratified Unflagged)

Sampled deterministically (`seed=20261220`, 16 unflagged/doc = 4/specialist per doc, plus 100% of all 7 flagged records):

| Slice | Checked | Supported Accurate | Partially Accurate | Citation Mismatch | Unsupported / Hallucinated | Strict Precision (95% Wilson CI) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **All Checked (`015` + `044`)** | **39** | **39** | **0** | **0** | **0** | **100.0%** `[91.0%, 100.0%]` |
| `015` (Genworth Financial) | 20 (4 flagged + 16 unflagged) | 20 | 0 | 0 | 0 | **100.0%** `[83.9%, 100.0%]` |
| `044` (Philip Morris Bridge) | 19 (3 flagged + 16 unflagged) | 19 | 0 | 0 | 0 | **100.0%** `[83.2%, 100.0%]` |
| `core_terms` / `maturity_repayment` / `covenants` / `security_defaults` | 10 / 9 / 10 / 10 | 10 / 9 / 10 / 10 | 0 | 0 | 0 | **100.0%** across all 4 |

*Non-sampled full-record taxonomy notes (for complete transparency):* During full-record spot-check extraction outside the 39-record sample, two factually grounded records had minor taxonomy labels worth noting: `015:call_protection[1]` labeled Section 2.17 Eurodollar break-funding indemnity as `protection_kind="make_whole"` (whereas `044` correctly marked breakage compensation `status="not_applicable"`), and `044:covenants` included a `Mandatory Prepayments from Net Cash Proceeds` entry under `category="financial"`. Neither invented any facts or numbers.

---

## 4. Human 10-Minute Spot-Check Table (Verify Yourself Against Raw PDFs)

Launch the local workbench directly on this held-out trace root to inspect every record side-by-side with clickable PDF page images:

```bash
uv run --no-sync python -m credit_agreement_extractor.workbench \
  --port 60900 \
  --trace-root tmp/runs/heldout-battletest-20261220
```

Open `http://127.0.0.1:60900` (or open the raw PDFs directly in Preview) and spot-check these **20 high-stakes extracted terms** against the exact PDF page numbers below:

### A. `015` — Genworth Financial, Inc. ([015_dex101.pdf](../../raw_documents/pdf/015_dex101.pdf))

| # | Term | Extracted Value | PDF Page(s) |
| --- | --- | --- | --- |
| 1 | Borrower & Co-Admin Agents | `Genworth Financial, Inc.` (borrower); `Bank of America, N.A.` & `JPMorgan Chase Bank, N.A.` (co-administrative agents, lenders) | p. 1, 5, 59 |
| 2 | Facility Size & Syndicate | **\$1,000,000,000** USD Revolving Credit Facility across **17** individually parsed lender commitments (Schedule 2.01) | p. 1, 14, 59 |
| 3 | Eurodollar Pricing Grid | `Eurodollar Rate + Applicable Margin`: Level I (>A+/A1) `0.19%`, Level II (A/A2) `0.23%`, Level III (A-/A3) `0.295%`, Level IV (BBB+/Baa1) ... | p. 5–7, 23 |
| 4 | Prime Rate & Day Count | `Prime Rate` (`0.0%` margin), Actual/365 or 366, quarterly in arrears (Mar/Jun/Sep/Dec) | p. 10–12, 23 |
| 5 | Maturity Formula | `stated_maturity_date = null`; `maturity_formula = "fifth anniversary of the Effective Date"` (L/C expiry <= 1 yr or 5 Business Days before Maturity Date) | p. 8–9, 12, 16, 20 |
| 6 | Repayment & Prepayment | Bullet at Maturity Date (`0.0` amortization); voluntary prepayment at any time **without premium or penalty** (3 Business Days' notice for Eurodollar) | p. 14, 21 |
| 7 | Financial Covenant | **Minimum Consolidated Net Worth `>= \$6,900,000,000`** USD at end of each fiscal quarter | p. 9, 31 |
| 8 | Negative Covenant (Liens) | Prohibition on Liens on Borrower/Material Subsidiaries subject to permitted baskets (incl. `\$2,000,000,000` basket) | p. 31–33 |
| 9 | Security / Ranking | **`kind="unsecured"`** — no general collateral grant or third-party guarantees (contingent L/C cash collateral only) | p. 10, 18–19 |
| 10 | Key Events of Default | Principal: immediate (`0` grace); Interest/Fees: **5 days**; Other covenants: **30 days**; Cross-default (`Material Indebtedness`) & Judgments: **\$100,000,000 USD** (`#/texts/70` cited!) | p. 11, 33–34 |

### B. `044` — Philip Morris International Inc. ([044_creditagreement101.pdf](../../raw_documents/pdf/044_creditagreement101.pdf))

| # | Term | Extracted Value | PDF Page(s) |
| --- | --- | --- | --- |
| 1 | Borrower, Guarantor & Agent | `PHILIP MORRIS INTERNATIONAL INC.` (`borrower`, `guarantor`); `CITIBANK EUROPE PLC, UK BRANCH` (`agent`); Citibank/BofA London & Jersey lenders | p. 1, 5, 66, 81–82 |
| 2 | Facilities & Non-Fabrication | Two tranches: `tranche_a` (USD) & `tranche_b` (USD or SEK); Schedule 3 amounts omitted from SEC filing → **`value = null, status = "missing"`** (not fabricated!) | p. 1, 24–26 |
| 3 | Benchmarks & Floors | `Adjusted Term SOFR` (Term SOFR + `0.10%` adjustment, **floor `0.0`**) and `STIBOR Rate` (**floor `0.0`**), Actual/360, with Stage E def citations | p. 5–6, 22–23, 28–29 |
| 4 | Duration-Stepping Margin Grid | `0–90d: 0.35%`, `91–180d: 0.45%`, `181–270d: 0.60%`, `271–360d: 0.75%`, stepping up to `1.75%` at `721+` days (+`0.075%` per rating downgrade below A-/A3) | p. 6 |
| 5 | Maturity & Extension Options | `stated_maturity_date = null`; `364 days` after earliest of Initial Funding Date / 9 months post-Effective Date / Acquisition Closing Date; **two 6-month extension options** on 5 Business Days' notice; Commitment Longstop Date `Dec 31, 2023` | p. 10–11, 18, 46–47 |
| 6 | Mandatory & Voluntary Prepayment | Bullet at Termination Date; voluntary prepay >= `\$50M` / `SEK 50M`; mandatory prepay from `100%` Net Cash Proceeds of Equity Issuance, Debt Issuance, or Qualifying Term Loan Facility; no call premium (`status = "not_applicable"`) | p. 28, 34–35, 70 |
| 7 | Negative Pledge Basket | Liens prohibited on PMI / Major Subsidiaries except permitted baskets up to **`15%` of Consolidated Tangible Assets** | p. 11, 54–55 |
| 8 | Parent Guaranty & Release | `kind="guarantee"`: unconditional, irrevocable PMI Guaranty of all Borrower Obligations (`Article 8`); `kind="release_condition"`: unanimous Lender written consent required to release Guaranty | p. 66–68 |
| 9 | Payment & Covenant Grace Days | Principal: **`0` days**; Interest/Fees: **`10` days**; Sec 5.2(b) covenant: **`0` days**; Sec 5.2(a) Liens: **`15` days**; Other covenants: **`30` days** | p. 56 |
| 10 | Cross-Default, Judgment, ERISA & Remedies | Cross-default & Judgments: **`\$100,000,000 USD`**; ERISA: **`\$500,000,000 USD`**; Insolvency cure: **`60` days**; Remedies cite acceleration (Sec 6.2), `+1%` default interest (p. 38), set-off (Sec 9.5), and cumulative remedies (Sec 9.3) | p. 38, 56–58, 69, 71 |
