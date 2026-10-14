# M3 Part 5.1 baseline gap matrix

Baseline inspected at commit `26d8b94ebeb37038d74aeb991ecf38c4f7c3ccf6` on
2026-10-14. The tracked working tree was clean (`main...origin/main [ahead 6]`).
No Lending Club data or model run is part of this audit.

| Requirement | Existing implementation / evidence | Gap before Part 5.1 | Planned verification |
|---|---|---|---|
| M3 acceptance criteria | `docs/milestones/M3.md`; Parts 1–5 tests and benchmark notes | Explicit unresolved Mode B, recommendation import/apply, duplicate contamination, export faults; M3 remains in progress | Preserve status; attach exact test and artifact evidence |
| Train-only cleaning | `features.cleaning.CleaningPipeline`; `tests/unit/test_cleaning.py`; generated training/search templates | Existing unit fixture covers numeric median and categorical mode only; no measured rung statistics or broad datetime/high-cardinality fixture | Add isolation cases for mean/median/mode, invalids, all-null and rung-fitted state |
| Transform/exclusion boundaries | Feature pipeline, plan schema, approval identity tests | Need adversarial derived-exclusion and held-out behavior coverage through existing seams | Add explicit rejection/invariance tests; do not weaken advisory semantics |
| Duplicate contamination | No partition duplicate audit module/artifact | Missing | Add bounded label-free predictor fingerprint audit; no row changes; integrity artifact and ledger-compatible evidence |
| Dense/sparse export | `artifacts.feature_export`; package manifest and export sidecar verification | Existing lifecycle covers dense Parquet only; interruption/publication and sparse round-trip not demonstrated | Add dense and sparse tests plus injected writer/publication failures preserving existing destination |
| Utility comparison | `experiments.feature_utility`; integrity unit tests; lifecycle validation comparison | Corruption checks exist; negative/failure/comparability boundaries need explicit tests | Add controlled arm-equality, mismatch, failure, and no-test-access tests where existing APIs permit |
| Package/replay/report security | Package predictor, report renderer, manifest verification | Existing synthetic smoke is narrow; malicious values and corrupt optional evidence need focused coverage | Add bounded escaping, invalid evidence, and isolated raw-input replay assertions |
| Resource/process handling | Per-home lock, resource admission, watchdog | Part 5-specific caps/fault behavior only partially covered | Exercise caps and cleanup using small synthetic fixtures and injected failures |
| Benchmark timing provenance | `docs/benchmarks.md` reports 50.3975157 s under “Full pytest process-tree wall time”; benchmark JSON is `benchmarks/results/audit/m3-part5-lifecycle.json` | Label conflicts with actual command (one lifecycle test); full suite was 437 passed, 2 skipped in 543.42 s | Correct label and explain nested single-test measurement; retain original measured values |
| Clean-tree lifecycle | Clean commit `db9ae466bbe3c52df36326cb5839200792b8c5b0`, single 5K fixture | Does not include requested edge cases, duplicate audit, sparse export, or broader faults | Run only bounded verification supported by implementation; report unexecuted stages explicitly |

## Part 5.1 verification result

Final tracked source commit: `82e995f6d4db24bbccfa03831b80a85ce216c6a5`
(`working_tree_dirty=false` at the clean-tree lifecycle run). The full suite ran
after the final source change:
`453 passed, 2 skipped, 1 warning in 521.96 s`. Ruff check and format passed
(236 files); strict mypy passed on `cli/main.py`, `features/__init__.py`,
`features/contamination.py`, `features/cleaning.py`, `features/pipeline.py`,
`artifacts/feature_export.py`, and `experiments/feature_utility.py`.

| Requirement | Verification added or rerun | Result and boundary |
|---|---|---|
| Train-only cleaning | `test_mean_mode_and_invalid_policies_use_only_training_values`, held-out value/state tests; `test_plan_lifecycle_executes_exact_approved_configuration` asserts rung-specific cleaning medians and state identities | Passed; covers means/modes/constants/invalid numerics and different rung subsets; not a single comprehensive datetime/high-cardinality lifecycle fixture |
| Transform and exclusion boundary | datetime offset normalization, invalid/missing behavior, unseen sparse categories, excluded-derived-source tests in `test_feature_pipeline.py` | Passed; advisory warnings stay advisory; direct exclusion is enforced |
| Partition contamination | `tests/unit/test_contamination_audit.py` | 7 tests passed: within/cross partition counts, caps, schema/identity validation, hash collision exact check, no raw values, integrity/no-overwrite, CLI + Ledger. Predictor equality only; no test target read/full-record assertion |
| Dense/sparse export | `test_generated_feature_engineering_trains_and_predicts_from_raw_package` | Passed: CSR NPZ matches package matrix, width cap rejects, injected matrix/manifest writes leave no successful-looking destination, collision preserved, tampered hash rejected. Does not simulate forced OS termination or disk-full |
| Utility comparison | `tests/unit/test_feature_utility.py` | 3 controlled cases passed: negative delta retained, split mismatch has no comparison delta, failed arm preserved. No test-lockbox access; comparison integration itself remains the existing validation-only generated flow |
| Approval | `test_plan_schema.py` edited selected output invalidates approval | Passed; cleaning edit approval behavior was already covered in Part 5; no new stale-artifact provenance test |
| Replay/search isolation | `test_plan_lifecycle_executes_exact_approved_configuration`; package smoke in `test_experiment_core.py` | Passed: per-rung medians and state IDs checked, sparse raw-input package path covered. Existing isolated replay remains; not a comprehensive adversarial fixture |
| Report safety | Existing report escaping/attachment tests and full suite | Passed regression suite; oversized/corrupt contamination report presentation is not separately exercised |
| Resource safety | CLI contamination pre-read estimate and `require_estimated_headroom`; cap tests | Passed at focused-test level. Estimate is not process RSS; low-RAM host rejection is not measured under real pressure |
| Timing correction | `docs/benchmarks.md` historical Part 5 section | Corrected: 50.3975157 s / 488,996,864 B was one lifecycle pytest command; the 437-pass full suite was 543.42 s, with no full-suite RSS measurement |
| Final suite | `pytest -q` after last source change | 453 passed, 2 skipped, 1 existing sklearn warning in 521.96 s |

The clean-tree lifecycle rerun passed on the same commit: 1 test in 48.02 s;
test-internal workflow 43.4287458 s; outer process-tree wall 49.6563369 s and
peak RSS 489,984,000 B. It used 5,000 rows, 2 GB configured budget and one
thread. It verifies the established lifecycle smoke, not every new adversarial
case. The ignored output is
`benchmarks/results/audit/m3-part5.1-lifecycle.json`; detailed measurements
and the historical timing correction are in `docs/benchmarks.md`.

Part 5.1 does not close M3. Mode B policy selection, recommendation
import/apply, row removal/deduplication, full-record test overlap requiring
lockbox authorization, streaming sparse export, broad integrated
high-cardinality/datetime coverage, forced-kill/disk-full export recovery, and
scale/cloud verification remain incomplete or deferred. The prior 5K clean-tree
lifecycle smoke is not being described as a comprehensive adversarial run.
