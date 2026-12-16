# Canonical neighboring-table handoff and evaluation recovery

The eight-source fresh baseline stopped at B2 before any paid call. Canonical
tables exist and B1 already renders them into joined core content; missing
neighbor text alone prevents the public composition from advancing. The narrow
fix supplies that same native table rendering as neighbor context from a
source/hash-matched ConversionArtifact. B1, canonical JSON, taxonomy and prompts
remain unchanged. The broader paragraph/table resolver remains deferred.

- [x] Test that source-matched neighboring table cells reach packets, immutable
  B1/core content is preserved, and absent/mismatched canonical input fails.
- [x] Add lazy B2 canonical-table resolution and bind its fingerprint in profile;
  B3 rebuilds the same packets with matching conversion input. Unchanged text-only
  profiles and historical results remain compatible.
- [x] Wire conversion through runner B2/B3; expose classification concurrency
  so the recovery uses four calls, honoring prior benchmark preference.
- [x] Preserve the eight failed baseline artifacts/report. Reuse their fresh
  A/B1 artifacts with current source/profile checks in a separate recovery run.
  All classification/extraction calls are new; references remain frozen/blocked.
- [x] Run all eight, assess successful final facts, retain terminal failures and
  log costs. Report cold conversion time separately from cached recovery time.

This is a source-input bugfix required to exercise the authorized A–D evaluation,
not a new classification layer or custom PDF parser. No source corpus or human
data edits, no model substitutions and no automatic unbounded paid reruns.

DeepSeek recovery reached C but its documented Chat Completions POST route
returned 404 for 32 attempts. Same-model Responses smoke returned
ModelProtocolUnsupported. The public catalog lists both requested DeepSeek
models; GPT-5.6 Luna's Responses smoke succeeded. A separate, explicitly
announced Luna medium/high evaluation is running without changing production
defaults. Its 011 run reached D4 (22 requests, 3 retries, $0.07250221 estimated).
All 14 frozen reference facts matched in an offline AI-assisted first review;
extra referenced lenders/facilities remain unassessed. All eight attempts are
terminal; seven stopped at B2 output validation. Full results and next decisions
are in `docs/evaluations/2026-10-06-golden-end-to-end.md`.
