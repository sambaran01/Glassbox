# Model diagnostics

Glassbox records model diagnostics during the approved generated training
execution. The report is persisted in each supported training package as
`metadata/diagnostics.json`; when the estimator exposes a supported native
importance method, its complete ordered list is persisted as
`metadata/feature-importance.json`. The experiment workspace reads these
manifest-verified artifacts. It does not retrain a model or invent events on
page load.

## Provenance and partitions

Schema version 1 binds diagnostics to the registered dataset and schema,
experiment, approved plan identity, model configuration, training job, task,
training mode, split identity and selected primary metric. It describes the
actual train, validation, and test row counts and, for classification,
per-class support where available. Split reporting includes exclusions,
omissions, seed, strategy, stratification result, and the recorded limitations
of leakage checks and cross-validation.

Training diagnostics use a deterministic uniform sample of at most 2,000 rows
from the fitted training partition. The model is already fitted; this step
applies the existing fitted preprocessing/model to that bounded sample and
does not fit new transforms or a second estimator. Training diagnostic metrics
and the generalization comparison are therefore labelled with their sample
size. Validation metrics continue to come from the existing validation
evaluation. Some out-of-core trainers retain only bounded validation
predictions for confusion/residual plots; the report labels this
`sampled_validation_predictions` and records the source partition size. Exact
split counts and exact full-partition metrics are separately reported from the
trainer's normal evaluation.

The test lockbox is not accessed to build diagnostics during model selection.
The generated final evaluator appends test diagnostics only when it performs
the existing one-use final test evaluation. Classification counts and
regression statistics are scoped to the values available from that evaluation.
Regression residual plots and histograms are deterministic bounded samples;
partition metrics remain the values produced by the standard evaluator.

## Measurements and interpretation

- **Split/support:** exact recorded counts and classification support from the
  split context. This is not a row-overlap audit.
- **Learning history:** native per-iteration evaluation history persisted by
  the fitted estimator. If unavailable, Glassbox says so; it does not refit to
  synthesize a learning curve.
- **Classification:** confusion counts and per-class support/precision/recall/F1
  from the indicated prediction rows. Interactive matrices are capped at 50
  classes; higher-cardinality tasks retain support and per-class data while
  explicitly reporting the matrix as unavailable.
- **Regression:** actual/predicted points and residual histogram are bounded
  deterministic samples. Exact chunked residual summaries are used when the
  full partition predictions are available; sampled out-of-core predictions
  are clearly marked as sample-scoped.
- **Generalization:** measured train-validation metric gap and baseline
  comparison. The accuracy uncertainty threshold is a review signal, not a
  universal calibrated detector. Glassbox does not label other metrics as
  overfit/underfit without a supported rule.
- **Feature importance:** native LightGBM gain, XGBoost gain, tree impurity
  decrease, or mean absolute coefficient magnitude where supported. Names are
  in transformed feature space. These values measure model dependence under
  that estimator-specific method; they do not establish causality.

No SHAP values, permutation attributions, cross-validation curves, or
intermediate progress history are fabricated. Unsupported analyses include a
recorded reason.

## Access and integrity

The API lists and downloads diagnostics using fixed job artifact IDs. It
resolves the report only from a successful training package whose manifest
verifies, and streams the exact persisted bytes. The frontend never accepts a
filesystem path and does not load model/pickle files to render the report.
Download `diagnostics.json` or the optional full
`feature-importance.json` from the experiment's **Diagnostics** tab. These are
also available from the training job's artifact list when present.

## Resource impact and limitations

The training-side plot data is bounded to 2,000 rows/points; inline importance
is bounded to 100 entries, with the full list available as its separate JSON
artifact. Diagnostics reuse the approved fitted model and existing evaluation
outputs, add no training or test refit, and do not change the plan identity,
split, preprocessing, resource admission, or verification tolerance. Prediction
for the training sample and serialization add some run time and memory, but do
not materialize the original dataset. Out-of-core execution retains its
existing worker/watchdog and resource admission guarantees.

Diagnostics were added as an authorized M6 usability extension while the
original M6 exit criterion remains unchanged. See
[ADR-0011](adr/0011-versioned-training-diagnostics.md).
