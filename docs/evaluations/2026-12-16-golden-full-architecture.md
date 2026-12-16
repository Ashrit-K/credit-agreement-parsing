# Golden full-architecture evaluation — 2026-12-16

This evaluation exercises the complete **A → B → E → 4-specialist D** pipeline on
OpenCode using **DeepSeek V4.1 Flash** (`B2` + `E1`) and **DeepSeek V4 Pro** (`D2`
across all four specialists), scored strictly offline against the frozen 97-fact
provisional Codex reference (`evaluations/ground_truth/extraction_drafts/2026-10-04/reference.draft.json`).

**3/8 golden documents (`011`, `057`, `010`) completed the full architecture end-to-end
before OpenCode returned HTTP 402 (account balance exhausted) on `008`.** Across the
33 assessed provisional facts on those 3 completed agreements, the automated offline
scorer recorded **33/33 strict matches (100.0%)**, 0 contradictions, and 0 missing
(`011`: 14/14, `057`: 8/8, `010`: 11/11). All 64 facts across the 5 unfinished
documents remain `pipeline_failed` (unassessed), never scored as wrong values.
This is a provisional, AI-assisted agreement check (`scoring_eligible_for_certified_gold=false`),
not an exhaustive human-certified accuracy claim.

## Configuration & Fixes Verified

1. **OpenCode protocol-aware inference routing (`llm.py`):** OpenCode retired
   `deepseek-v4-flash` and moved OpenAI-compatible inference endpoints to
   `https://opencode.ai/inference/openai/v1` (and Messages to `/inference/anthropic/v1`).
   `OpenCodeClient` now resolves those roots cleanly while keeping `OpenCodeSettings.base_url`
   backward-compatible, with dated `2026-12-16` catalog pricing for `deepseek-v4.1-flash`
   (\$0.12/\$0.48 per M, \$0.0024/M cached) and `deepseek-v4-pro` (\$1.74/\$3.48 per M,
   \$0.145/M cached), `timeout_seconds=300`, and `max_output_tokens=32768`.
2. **Strict `json_schema` enforcement without constrained-decoder truncation:**
   Both `responses` (`text.format`) and `chat_completions` (`response_format`) now enforce
   strict JSON Schema while stripping regex `pattern` on the wire (fixing a DeepSeek Flash
   constrained-decoder bug that anchored Pydantic's `\S` to 1 character) and retaining full
   Pydantic validation in Python (`E1.1`, `D3`).
3. **Stage B reliability (`b2-passage-classification-v2`):** Added explicit `core_item_ids`,
   clarified core-vs-neighbor scope, and added sanitized `validation_feedback` on attempt 2.
   **Result:** zero B2 output-contract failures across `011`, `012`, `057`, and `010`
   (versus 7/8 B2 aborts on 2026-10-06).
4. **Stage E (`E1 → E1.1 → E2 → E3`) definitions index & bounded lookup:** Indexed
   `contract_definitions` once per document with `deepseek-v4.1-flash` (61–680 terms),
   attaching original B5 source wording via `E1.1`, matching relevant + 1-hop definitions
   deterministically via `E2`, and exposing bounded `E3` lookup to Stage D.
5. **Full 4-specialist Stage D (`D1–D4`):** `core_terms` runs first to establish canonical
   party and facility IDs; `maturity_repayment`, `covenants`, and `security_defaults` then
   run in parallel with cross-reference validation in `D3` and actionable error diagnostics.
6. **Reference isolation:** Verified fresh Stage A/B1 artifacts from `2026-10-05` were copied
   into isolated root `tmp/runs/golden-e2e-deepseek-20261216/`; all B2, E1, and D2 calls were
   fresh under the `check_reference_access` audit guard. `raw_documents/` and
   `evaluations/ground_truth/` remained untouched.

## Per-document results

| Doc | Status | Provisional Score | Defs (E1) | Parties | Fac | Int | Mat | Rep | Call | Cov | Sec | Defs/Rem | Cited | Est USD | Notes |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 011 | completed | **14/14** (100%) | 61 | 6 | 1 | 3 | 3 | 5 | 1 | 26 | 3 | 14 | 95 | 0.5832 | +\$0.0520 cached B2; 0 retries in final exec |
| 057 | completed | **8/8** (100%) | 680 | 4 | 1 | 4 | 2 | 8 | 6 | 31 | 25 | 24 | 244 | 2.5274 | Multi-instrument 8-K; 250 reqs, 1 retry |
| 010 | completed | **11/11** (100%) | 161 | 3 | 2 | 3 | 1 | 4 | 3 | 41 | 5 | 13 | 106 | 0.8083 | 59 reqs, 0 retries; recovered both \$25M tranches + full SOFR/bps grid |
| 012 | failed (D3) | 10 unassessed | 213 | - | - | - | - | - | - | - | - | - | - | 1.6984 | Passed 100% B2 + E1; D3 `core_terms` `calculation` mismatch; checkpoints saved |
| 067 | failed (net) | 17 unassessed | - | - | - | - | - | - | - | - | - | - | - | 0.0976 | Transient `OpenCode connection failure` in B2; partial checkpoints saved |
| 008 | failed (402) | 13 unassessed | - | - | - | - | - | - | - | - | - | - | - | 0.1563 | `OpenCode HTTP 402` (balance exhausted) in B2; partial checkpoints saved |
| 002 | not_run | 11 unassessed | - | - | - | - | - | - | - | - | - | - | - | - | Not launched after HTTP 402 |
| 003 | not_run | 13 unassessed | - | - | - | - | - | - | - | - | - | - | - | - | Not launched after HTTP 402 |

- **Pooled provisional agreement (3 completed docs, 33 assessed facts):** **33/33 strict match (100.0%)**, 0 partial, 0 missing, 0 contradictions.
- **Estimated spend recorded in this run:** \$5.8712 across the 6 attempted documents (plus \$0.0520 initial `011` B2 and \$0.2286 earlier `011` diagnostic attempts prior to the D3/`pattern` fixes). Estimates use dated `2026-12-16` OpenCode catalog rates, not provider invoices.

## Failure analysis & resumption

- **`012` (D3 `core_terms`):** Passed every B2 and E1 batch (213 definitions cached). Attempt 1 set `total_rate.value=0.011` without a typed `calculation`; attempt 2 added `calculation` with a mismatched `margin_rate`. `credit-terms-v3` now explicitly instructs that every non-null `total_rate.value` requires a typed `calculation` matching the interest record's `margin_rate` and `benchmark_floor_rate`. Because `012`'s B2 and E1 artifacts are cached under `tmp/runs/golden-e2e-deepseek-20261216/documents/012/generated/`, resuming `012` skips B2 and E1 completely.
- **`067`, `008`, `002`, `003`:** All completed B2 batch checkpoints for `067` and `008` are preserved under `tmp/runs/golden-e2e-deepseek-20261216/`. Once the OpenCode balance is replenished, resuming `012`, `067`, `008`, `002`, and `003` will reuse all validated checkpoints automatically.

## Local ignored evidence

- `tmp/runs/golden-e2e-deepseek-20261216/offline-evaluation/scores.json`
- `tmp/runs/golden-e2e-deepseek-20261216/offline-evaluation/report.md`
- `tmp/runs/golden-e2e-deepseek-20261216/documents/<id>/{status.json,extraction.result.json}`
- `tmp/runs/golden-e2e-deepseek-20261216/traces/golden-ds-<id>/`
