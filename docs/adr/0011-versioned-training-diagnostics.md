# ADR-0011: Versioned diagnostics from approved generated training

- Status: Accepted
- Date: 2026-10-17

## Context

Glassbox users need to inspect how an approved model behaved across its data
partitions, which classes it confused, how regression errors were distributed,
and which transformed features a supported estimator uses. These records must
come from the actual generated training execution and preserve the existing
single-use held-out test evaluation. They must remain bounded for larger runs
and safely downloadable through the existing manifest-verified artifact API.

## Decision

The approved generated `training.py` writes a version-1 diagnostics document
alongside its model outputs. It records dataset/schema, experiment, approved
plan, model/configuration, training-job, split and metric provenance. In-memory
execution records deterministic bounded training samples, validation results,
native estimator history when available, and estimator-native feature
importance where supported. Out-of-core execution reports exact split counts
and class support from the existing partition metadata, and identifies sampled
prediction diagnostics as sampled when the trainer returns only a bounded
validation prediction sample. The existing final test evaluator appends test
diagnostics only when it performs its normal one-use test evaluation.

The report is packaged at `metadata/diagnostics.json`; an available full native
importance listing is separately packaged at
`metadata/feature-importance.json`. The API exposes these only through fixed
artifact identifiers after manifest verification. The existing experiment
workspace renders the persisted report; it does not calculate or reconstruct
training diagnostics in the browser.

Learning curves are shown only from history already emitted by the estimator
fit. There is no second fit. Feature importance uses explicitly named native
methods and is not described as causal attribution. No SHAP computation or
global explanation library is added.

## Alternatives considered

- Refit models on learning-curve subsets: rejected because it would create a
  second training path and additional resource use outside the approved run.
- Recompute reports from packaged models on API reads: rejected because it
  would execute model code during artifact access and could not prove the
  values describe the approved execution.
- Add SHAP or permutation attribution by default: rejected because those
  analyses add substantial compute and may exceed existing resource budgets.

## Consequences

The report is reproducible evidence bound to the generated run and can be
checked against the package manifest. Plot samples are bounded and explicitly
scoped; full partition metrics remain those produced by existing evaluation.
Some estimators do not persist iteration history or a native importance
method, and some out-of-core trainers expose only sampled validation
predictions. The UI reports those limits rather than manufacturing curves or
full-partition predictions. The report schema is versioned and future readers
must reject or label unsupported schema versions.
