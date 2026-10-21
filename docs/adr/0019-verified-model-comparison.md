# ADR-0019: Verified paired model comparison

- Status: Accepted for local development (F1-D acceptance incomplete; PostgreSQL and hosted verification pending)
- Date: 2026-10-21

## Context

F1-A records bounded held-out predictions from the generated training script;
F1-B computes evidence-grounded failure measurements; F1-C exposes verified
reports. Practitioners also need to compare two fitted runs without retraining
or pretending that different evaluation rows form pairs. Comparison therefore
needs its own strict compatibility, alignment, statistical, persistence, and
report contract while reusing the existing F1-A verifier and durable worker.

## Decision

Add `glassbox.reporting.compare_verified_models` and the versioned
`glassbox.model-comparison/1` report. Both F1-A packages must pass the existing
package/evaluation verifier. The report binds each training run and its full
evidence identities, the analysis configuration/version, and a deterministic
report digest. Approved plan and generated-source hashes may differ and are
reported as provenance disclosures.

Only verified stable evaluation-row identities may be aligned. The engine
checks one-to-one mapping, exact ground truth, task/target semantics, dataset
and schema identity, validation membership, and classification label mapping.
It emits one of `compatible_paired`, `compatible_aggregate_only`,
`incompatible`, or `unsupported`, with deterministic reason codes. An
aggregate-only result has no paired changes or row-level improvement claims.
Row counts and positions alone never authorize pairing.

Classification reports ordered class metrics/confusions, paired correctness
transitions, exact McNemar when discordant pairs make it defined, and a bounded
deterministic paired interval. Regression reports MAE/RMSE/R² and per-row loss
changes; positive improvement means baseline absolute error minus candidate
absolute error. A strict versioned tolerance classifies unchanged regression
rows without modifying original predictions. Uncertainty is descriptive of
the observed evaluation sample, not causal evidence or a cure for model
selection bias.

Optional segments are drawn from hash-verified F1-B reports and are rechecked
against current server-side inference-feature eligibility. Membership is
recomputed from verified source positions. Outcome-selected segments remain
exploratory. The report and bounded row index are atomically published as
separate artifacts; existing artifacts are not overwritten. A bounded global
run-list API returns only successful job/experiment identities; each selected
run is then resolved against its own experiment, evidence package, and dataset.
Submission remains baseline-experiment scoped, with a separately verified
candidate identity. The API accepts no client filesystem paths and uses
existing durable jobs, idempotency, retry, and SQLite/PostgreSQL abstractions.
The UI preserves selected run/job IDs in the URL and reads real API reports
only.

## Alternatives considered

- Pair by evaluation position or equal row counts: rejected because distinct
  rows can occupy the same positions/count and yield false per-row claims.
- Require identical plan/source hashes: rejected because different approved
  models legitimately have different training plans and scripts.
- Silently intersect and discard unmatched rows: rejected because it hides a
  population change; unmatched counts and compatibility reasons are explicit.
- Run comparison synchronously in FastAPI: rejected because package
  verification, scans, and artifact publication belong in the existing
  bounded worker.
- Mutate the F1-A package or attach comparison output to its immutable
  evidence: rejected; the comparison is independently versioned and hashed.
- Treat F1-B cohort selection as confirmatory or causal: rejected because the
  segment may have been selected using the same evaluation outcomes.

## Consequences

The implementation reuses F1-A verification, F1-B report identities, the
existing durable worker and metadata store, and the Failure Lab UI. Default
comparison bounds include 20,000 evaluation rows, 512 MiB comparison memory,
300 seconds, 50 rows per transition, 10 segments, and 64 segment features.
These are safety/configuration limits, not measured scale guarantees.

Local unit/API, SQLite worker, and real system-Chrome acceptance passed for one
800-row binary pair. A current-source browser flow submitted a durable
comparison, waited for worker success, opened segment-filtered held-out rows,
and refreshed the report at all four required widths. The two generated
LogisticRegression models
and prediction artifacts were byte-identical, so the result validates exact
alignment and deterministic zero differences but not a meaningful model
change. API tests bind distinct experiments on the two sides, but no real
cross-experiment pair has run. Real multiclass and regression paired runs, a
20K paired benchmark, PostgreSQL 16, and hosted CI remain pending; F1-D is not
complete. The application does not implement user/tenant authentication. The
prior H3-E M6 browser
`TRAINER_ERROR` and missing hosted acceptance remain separate release
blockers.

The 2026-10-21 F1-D7 preflight found 674,070,528 bytes available, below the
unchanged generated-training and configured 2 GiB budgets. No new training was
started. A read-only recomputation confirmed the saved identical-model binary
report hash and its 800-row transition/confusion totals; this does not replace
the required varied-model task pairs or 20K paired benchmark.
