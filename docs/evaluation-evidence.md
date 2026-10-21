# Evaluation evidence and prediction provenance

F1-A adds an immutable, versioned evidence component to newly built model
packages. Its implementation follows [ADR-0017](adr/0017-evaluation-evidence-prediction-provenance.md)
and reuses the generated training, execution provenance, staged package
publication, and SHA-256 manifest paths.

## Package files

- `metadata/evaluation-evidence.json` contains the version-1 manifest.
- `metadata/evaluation-predictions.parquet` contains at most 20,000 rows for
  an approved generated `IN_MEMORY` or `SAMPLED` run. Sampled training still
  evaluates against its generated held-out validation partition.
- The existing `metadata/validation-predictions.parquet` remains unchanged
  and continues to serve exact reproducibility checks.

The package manifest hashes both new files. The evidence manifest has its own
canonical JSON integrity digest and includes the prediction file's SHA-256 and
size. Publication uses the existing sibling staging directory and atomic
package rename. Verification fails on package corruption, a changed evidence
artifact, or a broken provenance binding.

`model_name` and `candidate_identity` identify the approved trainer candidate.
The generated run also records the fully qualified fitted `estimator_class`;
the evidence manifest and `model.json` bind that value, while
`model.json.display_name` gives its class name for reports. For regression,
the legacy `logistic` candidate dispatches to `sklearn.linear_model.Ridge`.
The candidate key remains `logistic` for plan identity; it must not be
presented as a fitted LogisticRegression estimator. The HTML report renders
this case as `Ridge (candidate: logistic)` so the estimator and approved key
remain visible together.

The verifier checks each sampled source ordinal against its exact deterministic
position in the held-out assignment file. It scans that file in 1 MiB blocks;
the prediction table itself is capped at 20,000 rows.

## Version-1 prediction row contract

Each prediction row contains:

| Column | Meaning |
| --- | --- |
| `evaluation_position` | Position in generated validation prediction order, used to verify deterministic sampling. |
| `evaluation_row_id` | SHA-256 identity derived from dataset fingerprint, split identity, `validation`, and `source_row_id`. |
| `source_row_id` | Zero-based physical ordinal in the registered immutable Parquet dataset. |
| `actual` | Original held-out target value. |
| `predicted` | Prediction emitted by the fitted estimator. |
| `probability_N` | Optional class probability in the ordered class mapping recorded by the manifest. |

Classification values must belong to the approved class labels. Probability
columns appear only when `predict_proba` returned values during the generated
run; each row must be finite, within `[0, 1]`, and sum to one within an
absolute `1e-6` check. Regression actuals and predictions must be finite
numeric values and cannot carry probability columns.

The output is a complete validation partition up to 20,000 rows. Larger
partitions use the existing deterministic, sorted-without-replacement sampler
with the generated config seed and are marked `deterministic_sample`; the
manifest records both sampled and source partition row counts. Sampling never
changes the evaluation metrics or the existing full validation prediction
artifact.

## Manifest bindings

`evaluation-evidence.json` binds:

- The logical dataset fingerprint SHA-256 and schema fingerprint.
- The approved plan identity and SHA-256 of the exact packaged
  `metadata/plan.json` bytes.
- The winning model file SHA-256.
- Experiment ID, winning model name, and the primary validation metric.
- The executed generated `source/training.py` SHA-256.
- The held-out split identity and split assignment file SHA-256.
- The bounded prediction Parquet SHA-256 and byte size.
- Training run/job IDs, task type, training mode, partition, label order, and
  probability-column order.
- The fully qualified estimator class observed by generated training,
  separately from the approved candidate identity.

The dataset SHA is Glassbox's logical Parquet content fingerprint, which is
independent of Parquet row-group layout. A verified package manifest digest
from the controlled training job remains the trust anchor; the manifest's
self-checksum alone is not a cryptographic signature.

## Unsupported evidence

New runs without an approved plan and current out-of-core runs publish an
explicit `unsupported` state with a reason and no prediction export. F1-A does
not yet preserve physical source-row identities for out-of-core prediction
samples. Historical packages with no evidence manifest return
`unsupported: historical package predates evaluation evidence`; Glassbox does
not regenerate those predictions.

Validation is held out from model fitting, but existing early-stopping and
threshold-selection rules may consume it. F1-A does not export test-lockbox
predictions. F1-B consumes these packages through a separate read-only analysis
report; it does not rewrite, augment, or re-sign the original evidence package.
See [the failure-analysis design](leakage-failure-lab-design.md)
for admission rules, report semantics, statistical limits, and feature privacy.

F1-C exposes those read-only reports in an experiment-scoped Failure Lab.
Analysis submission resolves the package and dataset from a successful durable
training job. The server verifies F1-A evidence and approved-plan feature
eligibility before queueing; a browser can only narrow the eligible columns.
The worker publishes an independent hash-verified report. It does not rerun
training, change approved plans, or modify evaluation evidence. Historic or
unsupported packages remain unavailable. Local browser and live worker
acceptance limits are recorded in [testing](testing.md); this UI work does not
change the F1-A evidence contract.

## Local verification snapshot (2026-10-20)

Real generated approved-plan runs used 480-row datasets with 96 held-out rows
for binary classification, multiclass classification, and regression. They
compared evidence actuals and predictions against both registered source rows
and the generated validation Parquet, then repeated package verification.
Classification probabilities came from the fitted estimator and were checked
for shape, class ordering, finite `[0, 1]` values, normalization, and exact
agreement with generated validation scores. Regression evidence contained
finite numeric actuals/predictions without probability fields. The regression
candidate key was `logistic`, while its serialized fitted estimator was
`sklearn.linear_model._ridge.Ridge`; classification used
`sklearn.linear_model._logistic.LogisticRegression`.

The 1.2M-row/240K-held-out benchmark exported 20,000 rows from a 1,200,016-byte
assignment artifact. The export and all six paired model artifacts were
byte-stable across identical runs; detailed wall-time and peak-RSS results are
in [`benchmarks.md`](benchmarks.md). Atomic-write interruption, corruption,
identity, split, probability, class-order, stale-approval, artifact-swap, and
unsupported-metadata cases are covered by focused unit tests.

Fresh current-source generated training after adding explicit estimator-class
metadata passed for binary, multiclass, and regression under the unchanged
1.25 GiB precondition with strict resource gating enabled. The 20,000-row
benchmark and integrity tests also passed. Hosted CI, PostgreSQL, and browser
acceptance were not run for F1-A. The H3-E M6 browser training failure remains
a release blocker.

## F1-B generated-analysis acceptance (2026-10-20)

The version-1 analysis engine consumed the three fresh, approved generated
packages above, each with 96 validation rows. Reports were repeated with
identical hashes and aggregates were independently reconciled with the
exported held-out predictions. The report binds the package manifest,
evaluation manifest, predictions, dataset/schema, approved plan, fitted model,
generated source, and split assignment hashes. Full identities are in
[`testing.md`](testing.md#generated-report-identities).

| Task | Fitted estimator | Observed held-out results | F1-B report SHA-256 |
|---|---|---|---|
| Binary classification | `sklearn.linear_model._logistic.LogisticRegression` | 7/96 errors; 4 false positives, 3 false negatives; accuracy 0.927083. Two model-produced probability columns followed labels `no`, `yes`. | `9531a42c5c83b97cb0b77baa3a50c815eee1a0612635032c6563d7b13e25141d` |
| Multiclass classification | `sklearn.linear_model._logistic.LogisticRegression` | 13/96 errors; label order `class_a`, `class_b`, `class_c`; 3 model-produced probability columns in that order. | `c4efec2763f658640911cd2a830705479463064abdbc0a3aa753e8fd0f56f38b` |
| Regression | `sklearn.linear_model._ridge.Ridge` | MAE 0.151445; RMSE 0.188882; residual bias (predicted − actual) 0.030761. Probabilities are not applicable. | `799ebf26b80f3fd9f6bc51a0e77fd6d3f033e2816172b8552760b83a54d2c317` |

Classification confusion matrices and per-class counts reconciled exactly;
regression metrics were recalculated from the exported continuous values.
The regression approved candidate key remains `logistic`, but the actual
fitted estimator is Ridge. F1-B returns the report separately and does not
alter the verified model package or its prediction evidence.

The real 20,000-row analysis and paired export benchmark are recorded in
[`benchmarks.md`](benchmarks.md#f1-b-20000-row-failure-analysis). Focused local
tests passed; the broad unit suite, hosted CI, Docker/PostgreSQL, and browser
acceptance were not established for F1-B. H3-E M6 browser training remains a
release blocker.

## F1-C service acceptance evidence (2026-10-20)

The real SQLite API/worker acceptance completed approved generated training,
F1-A evidence publication and verification, durable F1-B analysis, and report
retrieval for binary, multiclass, regression, and a deliberately
underperforming binary model. The smoke cases had 80 source rows and 16 held-out
rows; the underperforming case had 4,000 source rows and 800 held-out rows.
Each package retained its immutable F1-A manifest and prediction Parquet. The
F1-B report is a separately hashed artifact; opening or refreshing it did not
retrain or alter F1-A evidence.

The underperforming run used the verified source rule `positive` for values
`signal >= 80` plus independently randomized labels in `40 <= signal < 50`.
Before comparing the analysis report, the held-out prediction artifact was
joined to its generated source positions: the known band had 47/86 errors
(54.65%) and its 714-row complement had 0 errors. F1-B reported a nearby
quantile band with 43/80 errors (53.75%) versus 4/720 (0.56%), 95% interval
`[0.4290, 0.6425]`, explicitly labeled `exploratory_low_expected_count`.
This supports a reproducible observed association, not a causal interpretation.

| Identity | SHA-256 |
|---|---|
| Underperforming dataset | `5aaf287f18e43c82df3d432e7aafb11cf53c9a1b69405d2b7168c417dc7640bd` |
| Schema | `67b101185167d79cec22174b3b07d2a08bfa6f92cea29367474481a58d293315` |
| Approved plan bytes | `ec146a69564bc5daf7479e74705dfba6ebeafdde4e22079b362f2abcca67ffae` |
| Approved plan identity | `9f5f4a018f217a9b187338a3f4802f26f36b04dcc47956a618624e09b10a7caf` |
| Model artifact | `b241eab34d8dd5bcd09b4550d97854811e7ec9357dd214e86b8b622eafe96940` |
| Generated training source | `2c9e531b9a32b20588a7b249202e8d306a9dcdd0c54c0471d8168f644846c490` |
| Split assignments | `dbca5d4a563729bbd030682a8180681a908cfc473048c0ecbeb3cf063543fc27` |
| Held-out prediction artifact | `9c0bb9589ce95146d0da029ca38cce94b12b5a76cfc4570d30b05c087c3ac624` |
| Evaluation manifest | `5e50c87ddad9368f98a2ec1d43e5415d0c17c6f870347a494c6280f42b8faa65` |
| Package manifest | `85199b8cba461896261c29ba9c66cde51849ad8ca965589b5cb31a52fcd6a6ab` |
| F1-B report | `b58a3a8f1067a7d50643e79cde2c8b14f94c1b0420791f32618da6d8b002a426` |

The smoke-task identities and API/worker/browser run records are in
[`testing.md`](testing.md#f1-c-acceptance-recovery-2026-10-20). Existing
historical and out-of-core evidence support remains unchanged. PostgreSQL 16
and hosted acceptance were unavailable; H3-E M6 browser training remains an
independent release blocker.

## F1-E advice admission

F1-E consumes the immutable version-1 F1-A package by exact manifest and
prediction digests. It verifies the approved plan and binds any F1-B or F1-D
input by both artifact digest and report identity; it never reconstructs
missing predictions. Advice is a separate hash-verified report, not a mutation
of the package or plan. Stale or unsupported evidence fails closed, and a
valid evidence set may yield zero recommendations. See [ADR-0020](adr/0020-evidence-grounded-improvement-advisor.md)
and the [F1-E design section](leakage-failure-lab-design.md#f1-e-evidence-grounded-improvement-advice).

F1-E2 exercised this contract with a generated 8,000-row regression dataset
and a real approved Ridge model. The prediction Parquet contained all 1,600
validation rows; cohort calculations were independently joined by the verified
`source_row_id`, not by table position. The report binds the package manifest,
evaluation manifest, prediction artifact, model, approved plan, generated
source, split identity/assignments, and exact F1-B report hashes. Mutated
prediction bytes/manifests/model/source and stale analysis reports were rejected
by the durable advisor worker. Details and identities are in the
[F1-E2 acceptance record](testing.md#f1-e2-regression-evidence-and-security-acceptance-2026-10-21).
