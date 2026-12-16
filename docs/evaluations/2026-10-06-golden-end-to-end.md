# Golden end-to-end evaluation — 2026-10-06

The pipeline was attempted on all eight approved golden sources against the
same frozen 97-fact Codex draft. **Only 1/8 completed extraction (12.5%).**
The completed document, 011, matched all 14 reference facts. The other 83
reference facts are unassessed because their document runs failed; they are not
classified as wrong values. This is a provisional, AI-assisted agreement check,
not an exhaustive accuracy or precision estimate.

## Recorded configurations

1. Fresh A→D/default DeepSeek baseline: all eight stopped at B2 because selected
   neighboring tables had empty item text. Canonical table cells were present.
   No provider requests occurred. Cold local run time totaled 2,577.8 seconds.
2. Narrow table handoff fix: source/hash-matched canonical cells are rendered
   with B1's existing renderer, only for missing neighboring context. Core/B1
   wording is unchanged; B3 validates the same source/packet hash. All eight
   preflights passed, and 161 focused tests passed. The broad resolver stays deferred.
3. Default-model recovery: all eight reached C, but 32 attempted DeepSeek calls
   returned HTTP404. [OpenCode's catalog](https://opencode.ai/zen/v1/models)
   lists the models and [its docs](https://opencode.ai/docs/zen/) list the
   requested Chat Completions endpoint. The sanitized error says no POST route
   matches that URL. A same-model Responses probe returned ModelProtocolUnsupported.
4. Explicit working variant: GPT-5.6 Luna/medium classification and Luna/high
   extraction, Responses transport, concurrency four, five-second request-start
   spacing, maximum two attempts per batch. Production model defaults were not
   changed. Copied, hash-validated fresh A/B1 artifacts were reused; no prior
   model responses/checkpoints or reference values were supplied to inference.

## Working-variant results

| Document | Outcome | Reference comparison | Calls | Retries | Estimated USD | Recovery seconds |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 011 | D4 completed | 14/14 matched | 22 | 3 | 0.072502 | 175.5 |
| 002 | B2 output contract failed | 11 unassessed | 32 | 3 | 0.075320 | 166.3 |
| 003 | B2 output contract failed | 13 unassessed | 105 | 5 | 0.281324 | 536.1 |
| 008 | B2 output contract failed | 13 unassessed | 12 | 3 | 0.031112 | 76.7 |
| 012 | B2 output contract failed | 10 unassessed | 11 | 3 | 0.031579 | 73.6 |
| 010 | B2 invalid JSON | 11 unassessed | 21 | 4 | 0.048219 | 108.3 |
| 057 | B2 output contract failed | 8 unassessed | 9 | 2 | 0.023712 | 56.4 |
| 067 (HTML) | B2 output contract failed | 17 unassessed | 17 | 2 | 0.068746 | 105.3 |

Working variant: **229 calls, 25 retry calls, $0.63251399 estimated**, with complete
token/cost accounting. Four tiny diagnostic probes add $0.00001560 of known
estimated cost and three unknown-cost failures. Including 32 rejected DeepSeek
attempts: **265 requests total, $0.63252959 known estimates, 35 unknown-cost
requests**. Unknown does not mean free; no usage was returned for those errors.
Rates come from the dated 2026-10-02 gateway snapshot, not an invoice.

Recovery elapsed time totaled 1,298.3 seconds (21.6 minutes), including pacing,
retries and cache reads. Cold conversion and recovery times are separate; this
is not a fresh single-run latency benchmark. Concurrent request durations overlap
and must not be summed as wall time. Estimated spend includes failed validations.

## Error analysis and preservation

Offline replay of 36 failed classification outputs found:

- 20 groups lacked direct evidence from the target's core items.
- 4 had duplicate, overlapping or out-of-scope citations.
- 9 contained malformed JSON.
- 3 contained empty topic-group lists.

The saved responses were inspected without further model calls or silent repair.
**192 validated batch checkpoints remain available** for controlled continuation.
No partial classification/map was promoted to a completed result.

All **261 document request bodies** across recovery and the working variant were
checked against reconstructed source packets/shared taxonomy or persisted
retrieval evidence and the shared extraction schema. The audit does not read
reference files. Worker reference-file/SQLite guards were installed separately.
Source hashes, the frozen reference/ZIP, the original draft and prior extraction
review revisions passed preservation checks. Production code remained unchanged
during the working variant. Ground truth was used only for offline comparison.

The 14/14 result covers the frozen known facts in one document. Its additional
referenced lenders/facilities and expense term are unassessed. Seven failures,
partial reference coverage and zero human-approved extraction decisions in the
frozen snapshot prevent an overall extraction-accuracy claim. Conversion also
emitted unmatched-table-cell warnings whose affected facts are unknown.

## Evidence and next decisions

Local ignored artifacts:

- `tmp/runs/golden-e2e-20261005/offline-evaluation/comparison.json`: original failures.
- `tmp/runs/golden-e2e-table-bridge-20261006/offline-evaluation/comparison.json`: HTTP failures.
- `tmp/runs/golden-e2e-table-bridge-20261006/probes/`: diagnostic calls and safe metadata.
- `tmp/runs/golden-e2e-luna-responses-20261006/offline-evaluation/comparison.json`: all 97 fact outcomes and resolved candidate values.
- `offline-evaluation/assessments.json`: explicit AI-assisted judgments for 011.
- `offline-evaluation/request-boundary-audit.json`: source-only request reconstruction.
- `offline-evaluation/failure-replay.json`: exact failed-output validation replay.
- Each root retains source artifacts, debug exchanges, status, telemetry and reference backups.

Priorities suggested by this evidence: restore/check the documented DeepSeek
Chat route; evaluate native JSON-output enforcement for Responses; review the
core-versus-neighbor evidence contract/prompt before loosening validation; then
resume only required failed batches using preserved successful checkpoints.
No larger classification layer, schema expansion, default model change or
unbounded recovery was performed. References need human review and expansion
before exhaustive precision or reliable model rankings can be established.
