# M3 Part 5.2 acceptance audit

> Historical snapshot before recommendation import/apply was delivered. Its
> then-current M3 In progress decision is superseded by the
> [final M3 acceptance audit](m3-final-acceptance.md).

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

## Final M3 closure reconciliation

The original roadmap M3 objective is “`glassbox clean`, explainable feature
discovery/recommendations, opt-in approved feature engineering, cleaned and
model-ready dataset export.” Its exit criterion is: “feature steps appear in
the ledger and in generated `preprocessing.py`; exports are reproducible.”
Those exit behaviors have local evidence in the Part 5.2 lifecycle and the
tests below. The more detailed active milestone still has one unchecked work
item, so the milestone is not closed absent a governance-approved amendment.

| Original requirement | Current implementation | Verification evidence | Limitation | Disposition |
|---|---|---|---|---|
| Explainable feature discovery and recommendation artifacts | Saved-evidence discovery, deterministic recommendation artifacts and Ledger decisions | Existing feature discovery CLI/unit tests; `test_plan_lifecycle_executes_exact_approved_configuration` | Recommendations remain advisory | **Accepted** |
| Train-fitted transforms with deterministic state and lineage | `FeaturePipeline`, structured fitted state, generated training/search execution | Feature pipeline tests; lifecycle independent fit checks and replay | Verified on deterministic fixtures, not large/wide data | **Accepted** |
| Advisory selection and redundancy evidence | Training-only Part 3 analysis; explicit Mode A output retention in plans | Selection tests; lifecycle explicit-selection assertions | Automatic training-time Mode B not delivered; original Part 4 permits deferral if semantics are not ready | **Deferred** |
| Recommendation import/apply requiring chosen IDs and provenance | No explicit import/apply operation in CLI | Identified in `docs/milestones/M3.md` Remaining M3 work, still unchecked | Original milestone work item remains open; no amendment authorizes removal | **Incomplete** |
| Approved feature configuration bound to plan identity | Transform, cleaning, exclusions and retained schema participate in approval identity | Plan mutation tests and lifecycle edits to execution fields | No digital-signature/authentication claim | **Accepted** |
| Generated training executes approved transformations and selection | Generated script fits and applies frozen configuration | Lifecycle generated training, output schema, state identity, package inference | Trusted local estimator artifact remains joblib | **Accepted** |
| Generated search refits per candidate/rung on its allowed rows | Rung-specific cleaning and transform state | Lifecycle validates permitted subset identities and representative learned values | Bounded candidate/sample fixture only | **Accepted** |
| Portable raw-input inference/replay | Package runs frozen cleaning, transforms, selection and model | Generated package tests and isolated lifecycle replay; manifests and numerical results match | Tested environment/dependencies only | **Accepted** |
| Reproducible cleaned/model-ready exports | Dense batched Parquet and capped sparse CSR NPZ | Dense/sparse package tests; lifecycle export value and manifest checks | Sparse export is in-memory and capped; not streaming | **Accepted** |
| Validation-only baseline utility comparison | Matched generated-script arms; does not inspect test lockbox | Utility tests and lifecycle matching identities/metrics | Single fixture metric delta is not significance or universal utility | **Accepted** |
| Partition contamination diagnostic | Bounded predictor-only fingerprint audit | `tests/unit/test_contamination_audit.py`; lifecycle expected overlap counts | Does not establish record identity; no full-record test-label audit | **Accepted** for predictor-only diagnostic |
| Automatic row deduplication | Not implemented; pipeline preserves membership | Explicit scope and tests assert partitions/membership stay fixed | No approved dedup semantics | **Deferred** |
| Full-record cross-partition audit using test labels | Not implemented | Audit schema and test-label-free path verified | Requires separate lockbox authorization and policy | **Deferred** |
| Sparse streaming export | Not implemented | Capped CSR representation and width/resource rejection tests | Sparse export must assemble bounded matrix | **Deferred** |
| Export crash recovery and atomic publication | Owned staging cleanup under coordination lock; forced termination at sparse-write barrier | Lifecycle termination/restart test and export integrity assertions | Disk-full and every publication boundary are not tested | **Pending verification** for broader failure modes |
| Local Windows M3 acceptance | 5K seed-512 full public lifecycle, 2 GB/one thread | Clean-tree command and full-suite results in benchmark section above | Does not prove scale, Linux or cloud operation | **Accepted** within local fixture scope |
| 1M–10M scale, Linux/POSIX, cloud deployment | Not verified in this milestone run | No corresponding run recorded | M2 cloud/Linux/H3/data-lineage open items persist | **Deferred** to cloud/host validation |

### Closure decision

**M3 remains In progress.** The roadmap exit criterion has strong local fixture
evidence, and the implementation is ready for the next development phase.
However, the active M3 milestone lists recommendation import/apply as
unchecked work, and no previously approved amendment deferring that requirement
was found in the repository. This audit does not approve such an amendment.
Close M3 only after that item is delivered or governance explicitly amends the
milestone scope. Do not restart M3 implementation automatically; the next
development phase may proceed subject to that governance decision.

### M4 readiness (not started)

The roadmap's exact definition is:

> **M4 Out-of-core training** — Scope: shard writer, `BatchSource`, LightGBM
> `Sequence`, XGBoost external memory, SGD models, batched evaluation, planner
> mode selection. Exit criterion: a 2M-row run completes under a tight memory
> cap with metrics within tolerance of the in-memory run.

Existing DataEngine/Parquet, resource budgets, planning, generated execution,
and replay provide foundations; they do not satisfy M4. Deferred recommendation
import/apply does not block out-of-core data-source design. A suitable first
deliverable is the `BatchSource` contract plus a bounded shard writer with
deterministic ordering/identity and small correctness tests, before trainer
adapters. This is a recommendation, not M4 implementation.
