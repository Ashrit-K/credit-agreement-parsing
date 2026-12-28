# 2026-12-28 OpenRouter End-to-End Validation, Wire Compaction & Flat 9-Topic (`credit-topics-v3`) Evaluation

> [!IMPORTANT]
> **Strict Budget & Ground-Truth Discipline:** All live OpenRouter inference ran under a `sys.addaudithook` guard blocking any access to `evaluations/ground_truth/` or `offline-evaluation/` and under a strict **\$3.00 cumulative OpenRouter spend cap**. Total cumulative billed spend across Phase 2 smoke probes and all 4 golden documents (`011`, `010`, `057`, `012`, including Pass 1/2 upstream provider retries) was **\$2.22660** (`cost.kind == "reported"`, **\$0.7734 below the \$3.00 cap**; **\$1.93697** across clean succeeded calls only). All scoring uses provisional AI-assisted reference drafts (`reference_tier=provisional_ai_draft`, `scoring_eligible_for_certified_gold=false`); human review and promotion remain pending before making a certified-gold accuracy claim.

---

## 1. Executive Summary

- **4 / 4 Target Golden Documents Completed via OpenRouter:** **`011`**, **`010`**, **`057`** (230-page multi-instrument Form 8-K), and conditional **`012`** (qualified easily because spend was well under the \$2.20 threshold) all completed fresh **S2.2 → S2.3 → S3.1 → S3.2 → S4.1–S4.4** runs under `tmp/runs/openrouter-compaction-eval-20261228/`, reusing local \$0 Stage 1 + `S2.1` caches via isolated copies without touching `tmp/converted/`, `tmp/stage_b/`, or `tmp/stage_d/`.
- **Massive Compaction + OpenRouter Cost Savings (vs. Dec 19/20 OpenCode Baseline on the Same 4 Documents):**
  - **Billed USD:** **\$2.22528** cumulative across the 4 docs (**\$1.93697** clean succeeded calls; **\$2.22660** grand total with smoke) vs. **\$6.44947** Dec 19 cumulative estimated (**-65.5%** cumulative, **-70.0%** clean vs. Dec 19 cumulative; **-50.2%** cumulative / **-56.7%** clean vs. Dec 19 final-execution \$4.4705).
  - **`S2.2` batches:** **354 → 146 (-58.8%)** (`011`: 18→7, `010`: 45→24, `057`: 206→80, `012`: 85→35).
  - **`S3.1` batches:** **65 → 42 (-35.4%)** (`011`: 3→2, `010`: 10→8, `057`: 39→26, `012`: 13→6).
  - **Total input tokens:** **5,056,976 → 2,029,853 (-59.9%)** across all 4 docs.
  - **Aggregate provider latency:** **34,695s → 14,916s (-57.0%)** (`057` wall-clock dropped from 4,546s to ~1,600s combined across S2+S3+S4).
- **Provisional Recall & Major Precision Fix Confirmations:**
  - **v1 (`core_terms`, 43 assessed facts across 4 docs):** **42/43 strict (`97.7%`)**, **43/43 match+partial (`100.0%`)**, 0 missing (`012` improved **9/10 → 10/10**; `010` **11/11**; `057` **8/8**; `011` 13/14 + 1 partial on `011-F013` standby fee merged in `conditions`).
  - **v2 (`maturity_repayment`, `covenants`, `security_defaults`, 47 assessed facts):** **43/47 deterministic strict (`91.5%`)**, **47/47 (`100.0%`) adjudicated** (all 4 deterministic non-matches are verified present verbatim in the extracted JSON: `011-V2-F001` accurately moved the relative maturity rule out of `stated_maturity_date` into `maturity_formula`, and `011-V2-F006`, `011-V2-F012`, `012-V2-F013` are lexical-variant scorer artifacts).
  - **`010` Unsecured Fix Verified:** `010` improved from `21/22` (Dec 19) to **`22/22 (100.0%)`** (`11/11` v1 + `11/11` v2), emitting `guarantees_and_security = [{"kind": "unsecured"}]` with 0 boilerplate collateral noise.
  - **`057` Multi-Instrument Form 8-K Scope Fix Verified:** Indenture bleed dropped from **`41 / 106` (`38.7%`)** on Dec 19 to **`0 / 72` (`0.0%`)** indenture-only records across all 10 sections while scoring **`19 / 19 (100.0%)`** (`8/8` v1 + `11/11` v2)!
- **100% Automated Grounding & Security Audits:**
  - **1,134 / 1,134 (`100.0%`)** citations resolved across all 279 records; **0** uncited non-missing records; **0** dangling cross-references; **0** exact duplicates; **0** non-ISO `stated_maturity_date` values; **0** Eurodollar/SOFR breakage indemnities in `call_protection`; **0** mandatory prepayment sweeps in `covenants[category="financial"]`.
  - **226 / 226** `LLM-response-*.json` debug snapshots scanned: **0** leaked hidden reasoning keys (`reasoning`, `reasoning_content`, `reasoning_details`, `thinking`, `signature`, `encrypted_content`, `redacted_data`).

---

## 2. Phase 1 Offline Engineering Summary (`$0`, TDD)

Implemented before live OpenRouter validation (local commit `3046fdb`; **552/552 tests passing** under both default `.env` and `LLM_PROVIDER=opencode`, zero document-specific hardcoding):

1. **Workbench OpenRouter Controls & Telemetry Surfacing (`workbench.py`, `workbench.html`, `workbench_data.py`, `review.py`, `tracing.py`):**
   - Added optional `provider` (`opencode` | `openrouter`, dynamically defaulting to `LlmSettings().provider`) to `Workbench.start_job()`, `/api/config` (`defaults`, `providers`, `models_by_provider`, `openrouter_model_map`), and `workbench.html` (`#provider`).
   - Replaced rigid model `<select>` elements with accessible `<input list="model-presets">` controls backed by `<datalist id="model-presets">` supporting both preset canonical models and custom OpenRouter `vendor/model` slugs validated via `resolve_api_style(model, provider=provider)`.
   - Surfaced `gateway`, `upstream_provider`, `provider_model`, and reported vs. estimated USD cost (`Billed:` vs. `Est:`) in `summarize_run()`, paired Workbench exchanges, `review.py`, and the Workbench top metrics bar while keeping hidden reasoning excluded.
2. **`S3.1` Adaptive Timeout Splitting & Effort Step-Down (`definitions.py`):**
   - Fixes the Dec 20 `034` failure mode (`e1-batch-000007` 3× 450s Flash timeout): when an `S3.1` batch hits a retryable timeout/incomplete `LlmError`, multi-passage batches deterministically split into `-s1`/`-s2` sub-batches with per-child checkpoints (resumable without repaying finished children) and single-group timeouts step down `reasoning_effort` (`medium → low → minimal`, or `high → none` for Qwen Messages).
3. **Stage 4 Per-Specialist Persistence & Explicit Opt-In Resumption (`orchestrator.py`, `runner.py`):**
   - Fixes the Dec 20 `036` failure mode (3/4 specialists succeeded, 4th timed out): each validated specialist immediately persists atomically under `<execution_dir>/specialists/<name>.json` (keeping `manifest.json` as the strict completion boundary). Explicit opt-in `resume_execution_dir` revalidates fingerprints + D3 checks and reuses already-validated specialists with 0 LLM calls. Normal `run_pipeline(..., reuse_cache=True)` and `extract_credit_terms(...)` (without `resume_execution_dir`) strictly preserve fresh Stage 4 execution.
4. **Two Taxonomy Precision Guards (`extraction_specialist.py`):**
   - `maturity-repayment-v4`: excludes standard Eurodollar/SOFR break-funding indemnities from `call_protection` (`make_whole`) unless an actual prepayment premium exists.
   - `covenants-v4`: excludes mandatory prepayment sweeps (asset sale / debt / equity / ECF Net Cash Proceeds) from `covenants` (especially `category="financial"`).

---

## 3. OpenRouter Catalog, Transport Smoke & Upstream Routing Findings

### 3.1 Public Catalog & Endpoint Audit (`openrouter_catalog_audit.json`, `\$0`)
- Queried `https://openrouter.ai/api/v1/models` (**491** live models) and `/endpoints` for DeepSeek models:
  - **11 / 11** slugs in `OPENROUTER_MODEL_MAP` exist on OpenRouter and support `structured_outputs`, `response_format`, `reasoning`, and `include_reasoning`.
  - `deepseek/deepseek-v4.1-flash-1214`: **70** total endpoints, **32** FP8+ endpoints supporting both `structured_outputs` and `reasoning` (cheapest FP8: `Morph` \$0.045/\$0.27 per 1M tokens, `Doubleword` \$0.05/\$0.30, `Pareto Inference` \$0.0549/\$0.2196).
  - `deepseek/deepseek-v4-pro-0813`: **17** total endpoints, **8** FP8+ endpoints supporting both `structured_outputs` and `reasoning` (cheapest FP8: `Baidu` \$0.579/\$1.738 per 1M tokens, `DeepInfra` \$1.04/\$2.08, `Pearl Research` \$1.05/\$3.20, `CoreWeave` \$1.27/\$3.96).

### 3.2 Tiny Live Smoke Probes (`smoke-openrouter-20261228`, **\$0.001318 USD**)

| Model | Effort | Wire Model | Upstream (Quant) | Latency | Cost (`kind`) | Strict JSON | Hidden Reasoning Leaked |
| --- | --- | --- | --- | ---: | ---: | --- | ---: |
| `deepseek-v4.1-flash` | `medium` | `deepseek/deepseek-v4.1-flash-1214` | `Cloudflare` (`fp8`) | 1.36s | \$0.000022 (`reported`) | Pass (`Acme Corp.`, `0.0525`) | 0 |
| `deepseek-v4-pro` | `high` | `deepseek/deepseek-v4-pro-0813` | `DeepInfra` (`fp8`) | 9.21s | \$0.001296 (`reported`) | Pass (`Acme Corp.`, `0.0525`) | 0 |
| **Total Smoke** | — | — | — | **10.57s** | **\$0.001318** | **2/2 Pass** | **0** |

### 3.3 Empirical Upstream FP8 Provider Reliability Observed During Phase 3
Live multi-document execution surfaced real upstream provider differences on OpenRouter (all kept configurable via runtime `OPENROUTER_PROVIDER_IGNORE` without hardcoding blocklists in `llm.py`):
- **`Cloudflare` (`deepseek-v4.1-flash`, FP8):** Reliable on tiny smoke and small batches, but returned `finish_reason: "error"` with `content_len=0` (billed \$0.00) on **15 / 18 attempts (`83.3%` failure rate)** on larger `057` and `012` `S2.2` batches (wasting 35–217s per failed request). Excluding `Cloudflare` immediately restored 100% `S2.2`/`S3.1` reliability across `Pareto Inference`, `Morph`, `Parasail`, `SiliconFlow`, `Doubleword`, `Alchemy`, `InferenceNet`, and `Cohere`.
- **`Pearl Research` & `DeepInfra` (`deepseek-v4-pro`, FP8):** Each hit a constrained-decoder whitespace repetition loop (`"  \t\t  \t\t..."` to `max_tokens=32768`, `finish_reason="length"`) once under heavy prompts (`010` `core_terms` attempt 2 on `Pearl Research`: \$0.13778; `057` `core_terms` attempt 1 on `DeepInfra`: \$0.15053).
- **`CoreWeave` & `Baidu` (`deepseek-v4-pro`, FP8):** **100% reliability** across all routed Stage 4 calls (`CoreWeave`: blazing fast 77–125s/specialist; `Baidu`: lowest cost, e.g., `012` 69.4k-token `core_terms` in 205.5s for \$0.06619). Using `OpenRouterSettings(provider_ignore="Cloudflare,Pearl Research,DeepInfra")` completed `010`, `012`, and `057` cleanly.

---

## 4. Head-to-Head Comparison vs. Dec 19/20 OpenCode Baseline

### 4.1 Compaction, Requests, Tokens, Latency & Cost

| Doc | Run | `S2.2` Batches | `S3.1` Batches | Total Reqs (Fail) | Input Tokens (Cached) | Output Tokens | Provider Lat (s) | Billed / Est. USD (Clean / Cumul.) | Savings vs. Dec 19 Cumul. |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `011` | **Dec 28 OpenRouter v3** | **7** | **2** | **13 (0)** | **113,423** (2,624) | 132,273 | 1,454 | **\$0.2027 / \$0.2027** (`reported`) | **-76.5%** (-65.2% vs final) |
| `011` | Dec 19 OpenCode | 18 | 3 | 33 (0) | 498,902 (85,632) | 265,946 | 2,640 | \$0.5832 / \$0.8637 (`estimated`) | — |
| `010` | **Dec 28 OpenRouter v3** | **24** | **8** | **38 (1)** | **342,731** (19,200) | 287,983 | 2,370 | **\$0.5057 / \$0.6435** (`reported`) | **-20.4%** (-37.4% clean) |
| `010` | Dec 19 OpenCode | 45 | 10 | 59 (0) | 658,529 (40,320) | 318,185 | 3,062 | \$0.8083 / \$0.8083 (`estimated`) | — |
| `057` | **Dec 28 OpenRouter v3** | **80** | **26** | **120 (9)** | **1,171,589** (64,320) | 870,561 | 7,335 | **\$0.8246 / \$0.9751** (`reported`) | **-61.4%** (-67.4% clean) |
| `057` | Dec 19 OpenCode | 206 | 39 | 250 (1) | 2,364,051 (213,888) | 1,375,190 | 18,512 | \$2.5274 / \$2.5274 (`estimated`) | — |
| `012` | **Dec 28 OpenRouter v3** | **35** | **6** | **53 (7)** | **402,110** (22,976) | 383,150 | 3,756 | **\$0.4040 / \$0.4040** (`reported`) | **-82.0%** (-26.8% vs final) |
| `012` | Dec 19 OpenCode | 85 | 13 | 114 (9) | 1,535,494 (137,088) | 680,235 | 10,481 | \$0.5516 / \$2.2501 (`estimated`) | — |
| **4-Doc Total** | **Dec 28 OpenRouter v3** | **146 (-58.8%)** | **42 (-35.4%)** | **224 (17)** | **2,029,853 (-59.9%)** | **1,673,967 (-36.6%)** | **14,916 (-57.0%)** | **\$1.9370 / \$2.2253** (+ \$0.0013 smoke = **\$2.2266**) | **-65.5%** (-70.0% clean) |
| **4-Doc Total** | Dec 19 OpenCode | 354 | 65 | 456 (10) | 5,056,976 | 2,639,556 | 34,695 | \$4.4705 / \$6.4495 (`estimated`) | — |

### 4.2 Provisional Accuracy (v1 `core_terms` + Blind v2 3-Specialist Reference)

| Doc | Dec 28 v1 (`core_terms`) | Dec 19 v1 | Dec 28 v2 (3 specialists) | Dec 19 v2 | Dec 28 Combined (Determ.) | Dec 28 Adjudicated | Key Delta vs. Dec 19 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `011` | 13/14 (1 partial) | 14/14 | 9/12 (3 lex/format) | 11/12 | 22/26 (23 lenient) | **25/26** (26/26 lenient) | `011-V2-F001` moved formula out of `stated_maturity_date` (correct ISO rule); `011-F013` merged standby fee text in `conditions` |
| `010` | **11/11** | 11/11 | **11/11** | 10/11 | **22/22 (100.0%)** | **22/22 (100.0%)** | **Fixed `010-V2-F007`**: emitted `kind="unsecured"` cleanly |
| `057` | **8/8** | 8/8 | **11/11** | 11/11 | **19/19 (100.0%)** | **19/19 (100.0%)** | **Fixed Form 8-K scope**: 41→0 indenture-only records at 100% recall! |
| `012` | **10/10** | 9/10 | 12/13 (1 lex variant) | 12/13 | 22/23 (95.7%) | **23/23 (100.0%)** | **Fixed `012-F007`**: rating grid 100% strict match! |
| **4-Doc Total** | **42/43 (97.7% / 100% len.)** | 42/43 (97.7%) | **43/47 (91.5%)** | 44/47 (93.6%) | **85/90 (94.4%)** | **89/90 (98.9% / 100% len.)** | **Zero genuine v2 misses; 010 & 057 both 100%** |

---

## 5. 100% Automated Grounding Audit & `057` Form 8-K Scope Verification

Saved in `tmp/runs/openrouter-compaction-eval-20261228/automated_grounding.json`:

- **Total records across 4 docs:** **279** (`011`: 56, `010`: 75, `057`: 72, `012`: 76)
- **Citation resolution:** **1,134 / 1,134 (`100.0%`)** cited `evidence_item_ids` resolve in `source_evidence`; **0** uncited non-missing records; **0** dangling cross-references (`facility_id`, `party_id`, `lender_party_id`, `provider_party_ids`); **0** exact semantic duplicates; **0** non-ISO `stated_maturity_date` values.
- **Automated numeric grounding:** **82 / 98 (`83.7%`)** matched exact digits directly; all **16 flagged values** were verified matcher false alarms (**12** `grace_period_days = 0.0` for immediate defaults with no `"0"` in prose + **4** written English numerals `"fifteen"`, `"ten"`, `"five"` Business Days).
- **Taxonomy precision guards (Phase 1.4):** **0** Eurodollar/SOFR break-funding indemnities misclassified as `call_protection`; **0** mandatory prepayment sweeps duplicated under `covenants[category="financial"]`; `010` emitted `guarantees_and_security = [{"kind": "unsecured"}]`.
- **Explicit `057` Form 8-K Multi-Instrument Scope Verification** (pages 6–122 = 7.375% Senior Secured Notes Indenture; pages 123–230 = Exhibit 10.1 Term Loan Credit Agreement):

| Section (`057`) | Dec 19 Indenture Records | Dec 28 Credit Agreement (p. 123+) | Dec 28 Indenture-Only (p. 6–122) | Dec 28 Mixed (Cover + Ex. 10.1) |
| --- | ---: | ---: | ---: | ---: |
| `parties` | 0 | 3 | **0** | 1 (`TV One, LLC` guarantor citing 8-K cover + Ex. 10.1) |
| `relationships` | 0 | 0 | **0** | 1 (`Radio One → TV One` citing 8-K cover + Ex. 10.1) |
| `facilities` / `interest` | 0 | 4 | **0** | 0 |
| `maturity_terms` | 1 | 1 | **0** | 0 |
| `repayment_terms` | 3 | 8 | **0** | 0 |
| `call_protection` | 4 | 1 | **0** | 0 |
| `covenants` | 13 | 35 | **0** | 0 |
| `guarantees_and_security` | 11 | 4 | **0** | 0 |
| `defaults_and_remedies` | 9 | 14 | **0** | 0 |
| **Total (`057`)** | **41 / 106 (38.7%)** | **70 / 72** | **0 / 72 (0.0%)** | **2 / 72 (valid entity/link cross-citations)** |

---

## 6. Observed Failure Modes, Caveats & Remaining Follow-Ups

1. **OpenRouter upstream FP8 reliability variance:** `Cloudflare` (Flash `finish_reason="error"` on large batches) and `Pearl Research` / `DeepInfra` (occasional Pro constrained-decoder `\t\t` whitespace loop) were cleanly mitigated via runtime `OPENROUTER_PROVIDER_IGNORE="Cloudflare,Pearl Research,DeepInfra"`. No library defaults were hardcoded.
2. **Lookup-round transport retry follow-up:** Inside `BoundedExtractionSpecialist.run()` (`extraction_specialist.py`), the finalization loop retries retryable `LlmError` once, whereas the initial `need_definitions` lookup round currently raises immediately on retryable `LlmError` (such as `finish_reason="length"` on `057` Pass 2). Adding a single bounded transport retry on the lookup turn is a clean future reliability improvement.
3. **Provisional reference caveat:** Both v1 (`97` facts) and v2 (`97` facts) references remain unreviewed AI-assisted drafts (`scoring_eligible_for_certified_gold=false`). Human review and promotion via `credit_agreement_extractor.extraction_review --promote` remain pending.

---

## 7. Local Ignored Evidence & Integrity Verification

- `tmp/runs/openrouter-compaction-eval-20261228/{pre_integrity.json,post_integrity.json,openrouter_catalog_audit.json,smoke_results.json,run_manifest.json,automated_grounding.json,comparison_vs_dec19.json}`
- `tmp/runs/openrouter-compaction-eval-20261228/{offline-evaluation-v1,offline-evaluation-v2}/{scores.json,report.md}`
- `tmp/runs/openrouter-compaction-eval-20261228/traces/{smoke-openrouter-20261228,or-v3-011,or-v3-010,or-v3-057,or-v3-012}/`
- Verified 100% byte-identical SHA-256 preservation across all **108 `raw_documents/`** and **27 `evaluations/ground_truth/`** files, zero modifications to pre-existing caches under `tmp/converted/`, `tmp/stage_b/`, and `tmp/stage_d/`, **552 passing offline tests**, clean `git diff --check`, and clean secret scan across all local commits.
