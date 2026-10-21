# ADR-0017: Versioned evaluation evidence and prediction provenance

- Status: Accepted
- Date: 2026-10-20

## Context

Model diagnostics summarize evaluation behavior, but row-level predictions
need their own strict contract before a failure-analysis workflow can make
traceable claims. The evidence must come from the generated `training.py` that
actually ran, bind to the registered dataset and approved plan, and remain
bounded for large validation partitions. Historical packages cannot recover
row-level predictions or their original row assignments from metrics alone.

## Decision

Approved, generated `IN_MEMORY` or `SAMPLED` training emits a deterministic validation
prediction export capped at 20,000 rows. It stores original actual and
predicted labels or numeric regression values, the physical source Parquet row
ordinal, the evaluation position, and an evaluation row ID derived from the
dataset fingerprint, split identity, partition, and source row ordinal.
Classification probabilities are included only when the fitted estimator
actually exposes `predict_proba`; their columns retain their class ordering.
Regression evidence is numeric and finite and never includes probabilities.

The version-1 `metadata/evaluation-evidence.json` manifest binds the export to
the logical dataset SHA-256 and schema, approved plan identity and packaged
plan metadata SHA-256, model artifact SHA-256, executed generated-source
SHA-256, split identity and assignment artifact SHA-256, and prediction
artifact SHA-256 and size. Its own canonical integrity digest is checked. The
normal package manifest covers every evidence file and the package is
published through the existing staged atomic package builder.
The manifest also names the experiment, winning model, and primary evaluation
metric so consumers can bind row evidence to the same recorded run result.
The approved candidate identity is distinct from the actual estimator class
observed by generated training. This distinction is required for the legacy
`logistic` candidate, which constructs `Ridge` for regression tasks; reports
render `Ridge (candidate: logistic)` using `estimator_class`/`display_name` so
the fitted estimator and approved key remain explicit.

Only the validation partition is exported in F1-A. It is held out from model
fitting, but may have participated in approved threshold selection or early
stopping; it is not the final test lockbox. Evidence consumers must preserve
that scope.

Out-of-core runs are explicitly unsupported until their prediction path can
bind each returned prediction to a stable physical source row. Runs without an
approved plan are also marked unsupported. Packages created before this
contract report a historical unsupported state; evidence is never
backfilled from diagnostics, split seeds, metrics, or model replay.

## Alternatives considered

- Reconstruct predictions by loading a packaged estimator: rejected because
  that would create new execution evidence outside the original generated
  training run.
- Export every validation prediction: rejected because the evidence artifact
  must remain bounded as validation partitions grow. Existing full validation
  predictions used by reproducibility verification remain unchanged.
- Treat sampled out-of-core outputs as fully traceable: rejected until the
  producer preserves the exact source-row mapping for each returned row.
- Extend the historical diagnostics schema in place: rejected because old
  packages must remain readable and unsupported rather than appear upgraded.

## Consequences

F1-A uses the generated training template and existing package/provenance
seams; it adds no training engine and does not alter approved plans. The
current evidence reader validates package integrity, manifest bindings,
classification/regression contracts, deterministic coverage, row identity,
and exact position-to-row mapping in the held-out assignments. A durable job's trusted package-manifest
digest remains the external trust anchor described in ADR-0016. Historical and
unsupported outputs remain visibly unavailable. Cross-validation evidence,
out-of-core row-level prediction provenance, and failure analysis are outside
this stage.
