# M3 Part 5.2 acceptance audit

Audit date: 2026-10-14. Source baseline for the clean-tree lifecycle and final
full suite: `26b44e698fdd3075b018b2d6327427c0081c38d4` (tracked tree clean,
`main...origin/main [ahead 2]`). No push was performed. No Lending Club model
training, Linux run, disk-full test, or cloud-scale run was performed.

## Gap matrix and evidence

| Area | Evidence | Status and boundary |
|---|---|---|
| Feature discovery | Existing saved-evidence discovery tests and public `features discover` stage in `tests/unit/test_plan_cli.py::test_plan_lifecycle_executes_exact_approved_configuration` | Implemented and locally verified on fixtures; advisory only. |
| Transformations | `tests/unit/test_feature_pipeline.py`, generated package tests in `tests/unit/test_experiment_core.py::test_generated_feature_engineering_trains_and_predicts_from_raw_package`, and lifecycle assertions | Implemented and locally verified; lifecycle independently checks selected fitted values, fixed schema, UTC calendar output and lineage. |
| Selection | Existing training-only selection tests and lifecycle explicit retained output checks | Implemented and locally verified for advisory Part 3 and explicit Mode A. Mode B automatic training-time policy is deferred/incomplete. |
| Approval | Plan schema/mutation tests and lifecycle mutations for cleaning, operations, retained schema, exclusions, and resource budget | Implemented and locally verified; executable configuration edits invalidate the approved identity. |
| Generated training | `tests/unit/test_plan_cli.py::test_plan_lifecycle_executes_exact_approved_configuration` | Implemented and locally verified in public CLI lifecycle; generated script owns fitting and training. |
| Generated search | Same lifecycle, two rounds with representative serialized cleaning statistics checked against exact permitted subsets | Implemented and locally verified for tested fixture/candidates. No scale guarantee. |
| Training-only fit | `tests/unit/test_cleaning.py::test_mean_mode_and_invalid_policies_use_only_training_values`, `test_explicit_offset_datetime_format_normalizes_mixed_offsets_to_utc`, and lifecycle independent oracle assertions | Implemented and locally verified for representative numeric, category, clipping/scaling, and datetime values; not every operation has an independent oracle in the one E2E test. |
| Inference | `tests/unit/test_experiment_core.py::test_generated_feature_engineering_trains_and_predicts_from_raw_package` plus lifecycle raw-input prediction/replay | Implemented and locally verified in isolated package flow; model artifact remains under the documented trusted-joblib boundary. |
| Export | Same generated package test (dense Parquet and sparse CSR) and lifecycle sparse export; output values, schema, identity and manifest checked | Implemented and locally verified with limits. Sparse export is capped assembled CSR, not streaming. |
| Export recovery | Lifecycle force-terminates the actual CLI export process at a deterministic sparse-write barrier, restarts CLI, and verifies owned staging recovery, successful output integrity and no-overwrite behavior | Implemented and locally verified at this injected boundary. Other publish boundaries, disk-full and OS-level power-loss semantics are partially verified/unverified. |
| Utility evaluation | Lifecycle checks baseline/engineered shared configuration and validation metrics; `tests/unit/test_feature_utility.py::test_utility_comparison_preserves_negative_and_failure_evidence` covers negative/failure evidence | Implemented and locally verified as a validation-only comparison. One measured fixture delta is not significance or a reason to alter the plan. Test lockbox is not used. |
| Contamination | `tests/unit/test_contamination_audit.py` (counts, caps, identities, collision equality, no raw values, integrity/Ledger); E2E exact expected within/cross counts | Implemented and locally verified as predictor-value overlap only. No row removal, record identity claim, test-label access, or full-record audit. |
| Replay | Lifecycle isolated generated training and search replay; package identity, partition identity, selected outputs, metrics/predictions and manifests compared | Implemented and locally verified for deterministic numerical equivalence on the fixture; universal byte-identical artifacts are not claimed. |
| Reporting/security | Lifecycle report includes executed feature state, aggregate contamination evidence, export/utility identity and replay; HTML-like labels checked absent/escaped; existing report security tests | Implemented and locally verified for exercised evidence. Broad corrupt/oversized report-attachment matrix remains partially verified. |
| Resource limits | Lifecycle at 2 GB/one thread; existing width/categorical/export cap and planner tests; explicit infeasible plan rejected | Implemented and locally verified on simulated/small inputs. Estimates are not total RSS or physical-memory reservations. No real pressure/OOM test. |
| Adversarial fixture | `tests/unit/test_plan_cli.py::test_plan_lifecycle_executes_exact_approved_configuration` uses 5K rows, seed 512, explicit categories/dates/duplicates and both-class partitions | Implemented and locally verified. Partitions use the existing split contract and fixture-controlled placement; it does not independently validate production splitter behavior. |
| Dense and sparse representation | `tests/unit/test_experiment_core.py::test_generated_feature_engineering_trains_and_predicts_from_raw_package`; sparse in main lifecycle, dense in separate generated package | Implemented and locally verified. Dense is batched Parquet; sparse is capped memory-resident CSR NPZ. |
| Fault matrix | Existing cleaning, package publication, export writer/manifest injection, stale-stage restart and manifest corruption tests | Partially verified. No destructive disk exhaustion, Linux process termination, or forced kill at every atomic-publication boundary. |
| Scale / portability | Clean 5K Windows benchmark only | Cloud scale and Linux/POSIX lock branch are deferred; no extrapolation to 1M+ rows. |
| Full record duplicate handling / deduplication | Not present by explicit current API boundary; contamination scan hashes predictor rows only | Not implemented. No automatic deduplication; full-record test-label audit remains unavailable. |

## Clean-tree and full-suite evidence

On Windows 11 Home build `10.0.26300`, Python `3.12.10`, 8,301,043,712
physical RAM, 2 GB configured budget and one thread:

- Clean-tree command: `pytest -s -q tests/unit/test_plan_cli.py::test_plan_lifecycle_executes_exact_approved_configuration`
- Result: 1 passed in 63.23 s; internal workflow 59.86 s; outer process-tree
  64.97 s, peak RSS 535.41 MiB.
- Full suite after the final source change: 454 passed, 2 skipped, 2 warnings
  in 558.79 s. The outer full-suite process tree was 560.60 s and peaked at
  1,213.53 MiB. The warnings are sklearn metric warnings on degenerate fixture
  cases; neither caused a failure.
- `ruff check .`, `ruff format --check .` (236 files), and strict mypy on five
  affected source modules passed.
- Full benchmark measurements, dataset/split fingerprints, utility metrics,
  and artifact sizes: [benchmarks.md](../benchmarks.md#m3-part-52-adversarial-lifecycle).

The earlier Part 5 number 50.3975157 s / 488,996,864 B referred to the outer
process-tree sample around one lifecycle test, not a full-suite measurement.
The corresponding suite was 437 passed, 2 skipped in 543.42 s; full-suite RSS
was not recorded for that run. Part 5.2 records lifecycle and full-suite times
separately and captures the latter's process-tree RSS.

## M3 status decision

M3 remains **In progress**. The adversarial lifecycle closes important local
integration gaps but does not revise original scope or complete all documented
requirements. Training-time Mode B selection, explicit recommendation
import/apply, row deduplication, dataset-wide duplicate analysis, full-record
test overlap, and sparse streaming export remain unsupported or incomplete.
No broad cloud/scale or Linux verification is claimed. M2's cloud validation,
Linux/POSIX lock verification, Lending Club H3 model matrix, and 33-row dataset
lineage discrepancy remain unresolved.
