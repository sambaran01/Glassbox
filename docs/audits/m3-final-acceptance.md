# M3 final acceptance audit

**Disposition: Accepted and closed within the locally verified scope.** The
roadmap M3 exit criterion is satisfied: approved feature steps are represented
in the Decision Ledger and generated training pipeline, and transformed-data
exports are integrity checked and reproducible on the documented fixtures.
This audit resolves the previous Part 5.2 open item by adding recommendation
review/import into a separate pending plan, with approval required before
generated execution.

The status covers Windows local tests and the recorded synthetic fixtures. It
does not establish 1M–10M-row behavior, Linux/POSIX locking, cloud deployment,
or production reliability. See [benchmarks](../benchmarks.md) for measured
configurations and exact provenance.

## Requirement matrix

| Original requirement | Implementation and evidence | Limitation | Disposition |
|---|---|---|---|
| Evidence-driven discovery with deterministic recommendations and Ledger provenance | `features discover`; `tests/unit/test_feature_discovery.py`; `tests/unit/test_feature_discovery_cli.py::test_eda_export_then_feature_discovery_cli`; M3 Part 1 benchmark | Saved EDA evidence only; recommendations remain advisory | **Accepted** |
| Numerical, categorical, datetime and missingness transforms fit on training rows with frozen state and lineage | `FeaturePipeline`; transform and replay tests; Part 5.2 independent training-statistic oracles | Verified on bounded synthetic fixtures | **Accepted** |
| Advisory feature selection, redundancy, training-only association, and optional diagnostic importance | `features select`; `tests/unit/test_feature_selection.py`; Part 5.2 leakage boundaries | Training-time Mode B selection is deferred under Part 4's conditional scope | **Accepted**; Mode B **Deferred** |
| Approved explicit feature configuration executes in generated training/search | Plan identity, generated scripts, candidate/rung state isolation, package prediction; `tests/unit/test_plan_cli.py::test_plan_lifecycle_executes_exact_approved_configuration` | Mode A explicit output retention only | **Accepted** |
| Review and import selected discovery recommendations into executable plan configuration | `features recommendations list/import`; `tests/unit/test_plan_schema.py::test_recommendation_import_is_explicit_pending_and_deterministic`; `tests/unit/test_feature_discovery_cli.py::test_recommendation_import_requires_approval_before_generated_execution` | Only equivalent existing transforms map; parameterized or unsupported suggestions stay visible | **Accepted** |
| Import must preserve provenance and require approval | Artifact hash, exact AnalysisBundle identity, dataset/schema validation, Ledger entry, new pending draft, `plan-approve`, canonical plan hash | Hashes provide integrity, not signer authentication | **Accepted** |
| Generated training/search execute only approved operations and fit on permitted training rows | Focused imported-operation lifecycle; Part 5.2 standard/search fit-state checks | No recommendation artifact is loaded by generated code; search test remains bounded | **Accepted** |
| Portable raw-input prediction and replay preserve transformations and lineage | Imported-operation test predicts from raw Parquet, verifies manifest and lineage, and runs packaged `training.py` in a separate process; Part 5.2 replay | Same local Windows/Python dependency environment | **Accepted** |
| Cleaning is explicit, approval bound, and fitted on training only | Cleaning state and independent oracle checks in `tests/unit/test_plan_cli.py` and Part 5.2 lifecycle | Cleaning preserves rows; automatic row removal/deduplication is unsupported | **Accepted**; row deduplication **Deferred** |
| Transformed export is portable, integrity checked, and resource capped | Dense Parquet and capped assembled CSR NPZ; Part 5.2 equivalence, manifest and interruption tests | Sparse streaming export is not implemented | **Accepted**; sparse streaming **Deferred** |
| Baseline/engineered utility comparison is controlled and validation only | `features evaluate`; `tests/unit/test_feature_utility.py`; Part 5.2 shared split/model/config assertions | One validation comparison does not establish statistical significance or general benefit | **Accepted** |
| Partition contamination evidence is bounded, non-mutating, and avoids test labels | `features audit-partitions`; `tests/unit/test_contamination_audit.py`; Part 5.2 known duplicate placements | Predictor-row equality does not prove record identity; full-record test overlap audit is unavailable | **Accepted** for predictor-only diagnostic; full-record test audit **Deferred** |
| Export publication and recovery preserve valid artifacts | Staged atomic publication and forced-termination recovery test in Part 5.2 | Disk-full and exhaustive publication-boundary behavior remain unverified | **Accepted** for tested boundaries; other failures **Pending verification** |
| M3 local exit criterion | Final full suite and feature-import integration test below, plus clean-tree Part 5.2 lifecycle | No large-scale or cross-platform claim | **Accepted** within local scope |

## Recommendation import contract

The user workflow is **Discover → Review → Import → Edit → Approve → Train**.
The review command labels each candidate importable, needing configuration,
unsupported, or rejected. Import requires explicit IDs and parameter values
where needed. It verifies the artifact hash, saved AnalysisBundle identity,
registered dataset/schema identity, evidence references, source availability,
target/exclusion rules, and transform/source compatibility. It writes a new
atomic pending plan, preserves the source plan, records recommendation/evidence
lineage in the plan and Decision Ledger, and invalidates any prior approval.
Existing generated training/search paths execute only the approved plan. No
recommendation is automatically approved or applied at runtime.

Examples and mapping details are documented in
[feature-engineering.md](../feature-engineering.md#importing-discovery-recommendations-into-a-plan)
and [cli.md](../cli.md).

## Verification limits and deferred work

- Local Windows verification applies to recorded small synthetic datasets and
  configured budgets. The 5K adversarial lifecycle does not establish
  large-scale behavior.
- Cloud-scale 1M–10M-row validation, Linux/POSIX lock verification, and cloud
  deployment remain unverified.
- Sparse CSR export is assembled in memory under explicit caps; it is not
  streaming.
- Cleaning preserves partition membership; automatic row deduplication is not
  provided.
- Contamination auditing compares selected predictor values only and never
  reads test labels; full-record test overlap auditing is not provided.
- Disk-full recovery and exhaustive publication failure boundaries remain
  unverified.
- Mode B training-time automatic feature selection remains deferred under the
  conditional scope already documented in Part 4.
- M2 remains in progress: Lending Club H3 Logistic/LightGBM matrix, 33-row
  dataset-lineage discrepancy, cloud-scale validation, and Linux lock tests
  remain unresolved.

These limits do not contradict the documented M3 exit criterion; they bound the
claims made by this local M3 closure. Any future work above is a follow-up, not
an open mandatory M3 implementation item.

## Final verification record

After the final source change, the full suite completed with **462 passed,
2 skipped, 2 warnings in 559.73 seconds**. Ruff check passed; Ruff format
confirmed 239 files formatted; strict mypy passed on seven affected source
files. The warnings were sklearn warnings from degenerate/continuous-label
fixture cases. The added Windows coordinator regression test also passed, and
the simultaneous process-start test passed 30 consecutive focused runs after
the metadata-replacement retry was added. The retry handles a transient
Windows `PermissionError` while replacing diagnostic owner metadata; the OS
lock remains authoritative. No full-suite RSS was measured for this final
run. Earlier lifecycle and suite resource figures remain as recorded in the
Part 5.2 historical evidence.

The focused public workflow test is:

`tests/unit/test_feature_discovery_cli.py::test_recommendation_import_requires_approval_before_generated_execution`

It registers an 800-row deterministic fixture, runs EDA/discovery/review/import,
proves the source plan is unchanged and the draft remains pending, rejects
unapproved execution, approves the draft, executes generated training,
verifies packaged lineage/manifest, predicts from raw input, and replays the
packaged training script in a separate process.
