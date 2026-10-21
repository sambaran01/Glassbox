# ADR-0018: Interactive verified Model Failure Lab

- Status: Accepted (local SQLite and browser acceptance passed; PostgreSQL and hosted acceptance pending)
- Date: 2026-10-20

## Context

F1-B can analyze a verified F1-A package, but practitioners need an interactive
way to inspect its measurements. The API must not trust browser-provided
artifact paths or exclusions, and a report produced under an older feature
policy must not re-expose cohorts that the current server policy blocks.

## Decision

Expose Failure Lab through experiment-scoped API routes and the existing durable
job queue and worker. The server resolves the registered dataset and package
from the successful training job, verifies F1-A evidence, and derives eligible
features from the immutable approved plan. The browser submits only a selected
training-job ID, a subset of those features, and bounded controls. The worker
re-verifies evidence, binds the report to the experiment and job, and publishes
an independent report artifact. It does not retrain, mutate the model package,
or change prediction evidence.

Eligibility policy `glassbox.failure-feature-eligibility/1` excludes the target,
plan exclusions, common sensitive/identifier name patterns, and an
operator-configured server blocklist. The browser cannot re-enable a blocked
field. Report reads check the evidence/job binding and validate cohort feature
names under the current server policy. Name-based checks do not classify
values or infer hidden field meaning; operators must configure domain-specific
sensitive and post-outcome columns. The Failure Lab reports observed and
exploratory associations and makes no causal claims.
The fixed report-derived `actual_class` dimension is permitted for class-wise
error summaries, and the fixed regression `target_value`/`target_range`
dimension is permitted for target-range outcome stratification. Neither is a
source feature or browser-selectable. Other target-derived dimensions fail
closed.

## Alternatives considered

- Let the browser provide the exclusions: rejected because a client can omit
  them or tamper with its request.
- Run analysis synchronously in the API: rejected because evidence scans are
  bounded but can still exceed request latency and need the existing worker
  timeout, retry, and cancellation handling.
- Mutate F1-A packages to store analyses: rejected because evidence is
  immutable and analyses need independent versioning and hashes.
- Return raw feature values with representative examples: rejected because
  examples need only verified source-row references; row contents remain behind
  existing dataset access controls.

## Consequences

The UI reuses F1-B reports and the existing job/result lifecycle. Server policy
is checked at both analysis submission and report retrieval. Policy defaults
are conservative for obvious name patterns but are not automated data
classification; deployment owners must maintain their blocklist. Local SQLite
acceptance passed for binary, multiclass, regression, and an independently
verified underperforming cohort through generated training, F1-A verification,
durable F1-B work, API retrieval, and Chromium rendering. Browser checks covered
all four required widths, label order, residual values, source-row references,
refresh, target-feature rejection, and no retraining on report reads. The
wrong-experiment training-job lookup returned 404. The application has no
user/tenant authentication layer; these checks do not establish multi-user
authorization. PostgreSQL 16 and hosted acceptance remain unverified, and no
20K service/concurrent-submission benchmark was run. H3-E M6 browser
`TRAINER_ERROR` remains a separate release blocker.
