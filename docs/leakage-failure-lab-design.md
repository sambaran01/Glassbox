# Leakage & Shortcuts and Model Failure Lab: staged design

## Existing capabilities

- Target-aware EDA offers review-only semantic, association, bounded probe,
  and sampled arithmetic findings. It does not silently exclude features.
- A separate audit compares predictor rows across caller-supplied fixed
  partitions; it does not read test labels or assert record identity.
- Plans bind dataset/schema identities and exclusions; approval is immutable.
- The generated training script is the executed path. Version-1 diagnostics
  include bounded train/validation/test evidence and native importance where
  available, packaged under the existing SHA-256 manifest.
- The persistent queue, worker, API, and React workspace already exist.

## Gaps and artifact changes

L2 now provides the read-only Parquet scanner and versioned result/coverage
models documented in [the scanner guide](leakage-engine.md). It does not
publish an artifact or connect to the queue, API, Ledger, or plan revision
workflow. Those remain L3. The original design below describes the intended
L3 artifact boundary.

L2 will verify arithmetic candidates with a complete bounded pass before
calling them confirmed, add structured proxy, identifier, temporal, duplicate,
and pipeline checks, and report skipped coverage. A separate leakage scan
artifact will contain versioned findings plus dataset/schema/target/split
identity, detector coverage, limits, and a manifest checksum. It will not
rewrite EDA bundles or old packages.

F1-A adds a version-1 evaluation-evidence manifest and a bounded Parquet
validation prediction export for approved generated `IN_MEMORY` or `SAMPLED`
runs. The export binds actual/predicted values to stable physical source rows,
deterministic evaluation row IDs, split identity, model/dataset/plan/source
SHA-256 values, and its own artifact digest. Out-of-core and historical cases
are explicitly unsupported where stable row-level provenance is unavailable.
See [evaluation evidence](evaluation-evidence.md) and
[ADR-0017](adr/0017-evaluation-evidence-prediction-provenance.md).

## F1-B verified model failure analysis

F1-B implements a read-only, deterministic analysis over a verified F1-A
package. `analyze_model_failures(package_root, dataset_path, config)` reruns the
F1-A verifier before loading prediction rows, verifies the registered source
dataset's logical and schema fingerprints, and joins only the exported held-out
source ordinals. It checks each source target against the corresponding
verified actual value. Missing, historical, unsupported, corrupt, or mismatched
evidence fails closed; there is no model replay or training-prediction fallback.
The result is a separate version-1 report with canonical JSON and a SHA-256
report hash. Analysis does not mutate the model package or prediction file.
The strict top-level contract contains the version, complete evidence identity,
analysis config, task-specific global metrics, per-class or regression
summaries, confidence analysis, bounded cohort findings, held-out example
references, limitations, provenance counts, and report hash. Classification
metrics must reconcile with the ordered confusion matrix and per-class counts;
regression summary fields must reconcile exactly. `canonical_bytes()` rejects
a report whose content no longer matches its hash.

Global metrics are verified descriptive measurements. Cohort search is a
deterministic, bounded association scan over inference features listed by the
approved plan. The target and plan-excluded columns are always omitted, and
callers can omit additional sensitive or prohibited columns through
`excluded_features`. The report contains no raw feature values in individual
examples; category values used to describe a cohort can still be sensitive, so
the caller must exclude such columns before analysis. Approved-plan membership
does not establish that an included field is free of post-outcome information.
The engine makes no causal claims.

Classification cohort proportions use Wilson intervals; cohort difference
intervals use the Newcombe-Wilson construction. Pooled two-proportion normal
tests are used only when expected cell counts are at least five;
Holm-Bonferroni correction covers all testable searched cohorts. Regression
cohort mean absolute-error intervals use a Welch standard error and normal
approximation. Findings that miss the configured support threshold or cannot
be tested are explicitly exploratory. ECE uses fixed-width top-label confidence
bins and is descriptive on the held-out validation sample, not a calibration
guarantee. Probability-dependent output is unsupported when verified
model-produced probabilities are absent; decision scores are never substituted.
Validation may have participated in early stopping or threshold selection and
is not represented as a final test-lockbox result.

`statistically_supported` means the configured minimum support was met, the
exploratory test passed Holm correction at the configured alpha, and the
measured direction was worse in the cohort. `exploratory` means a test was
available but did not meet that rule; `exploratory_low_expected_count` means
the proportion test's expected counts were too small; and
`insufficient_support` means the cohort or its complement missed the minimum.
These labels describe statistical evidence in the observed evaluation sample;
they do not imply causation or guarantee replication in another sample.

Defaults are 30 plan-listed features, 5 numeric bins, 8 categorical values per
feature, 100 pair intersections, 10 class labels and 1,000 class-recall
evaluations, 30 minimum cohort rows, 20 returned findings, and 30 examples.
Evidence is capped at 20,000 held-out rows. Schema maxima are 10 numeric bins,
20 categories, 200 intersections, 20 labels, 5,000 class-recall evaluations,
100 findings, and 100 examples. The estimated-memory limit defaults to 512 MiB
and the runtime limit to 300 seconds; both are explicit configurable admission
limits. Historical, unapproved, out-of-core, or otherwise unsupported cases
remain unsupported.
The existing `diagnostics.json` reader continues to accept historical schema
version 1. F1-B remains a local-only analysis engine; hosted F1 acceptance is
not inferred from local results.

## F1-C interactive Model Failure Lab

F1-C adds an experiment-scoped React view and durable worker job over a
successful training job. The browser supplies only a training-job identity,
bounded analysis controls, and a subset of server-approved cohort features.
The API resolves the registered dataset and package from that job, checks the
trusted package digest, reruns F1-A verification, and derives feature
eligibility from the immutable approved plan. Generic job submission cannot
create this job type. The worker repeats evidence verification, binds the
report to the selected experiment and training job, and publishes a separate
report artifact atomically without changing the package or predictions.

Feature eligibility is server-owned under
`glassbox.failure-feature-eligibility/1`. The policy excludes the target,
approved-plan exclusions, names matching built-in sensitive/identifier
patterns, and an operator-configured blocklist from
`GLASSBOX_FAILURE_ANALYSIS_BLOCKED_FEATURES` (a JSON string array). The browser
may narrow the returned set; selected names are checked again on submission.
Report retrieval checks both the report/job/evidence binding and cohort names
against the current server policy, so a valid old report cannot re-expose a
field blocked by the current policy. Name matching cannot detect sensitive
meaning hidden in an innocuous field name or values; operators must add
domain-specific fields to the server blocklist. This is eligibility control,
not an automated data-classification or privacy guarantee.

The report-derived `actual_class` grouping is a fixed class-label stratifier,
not a source feature and not a browser-selectable column. The server permits
this single engine-produced dimension so class-specific error summaries remain
visible; it cannot be used to add target-derived raw fields to cohort search.

The view presents held-out global metrics, confusion or residual summaries,
probability confidence/calibration where available, ranked cohort associations
with support and uncertainty, and source-row references for representative
held-out failures. It does not duplicate raw feature values in the report or
UI. Existing authorized dataset access is the path for inspecting a referenced
row. Descriptions distinguish verified descriptive measurements from
exploratory associations. Neither a cohort nor its feature is presented as a
cause or repair recommendation. The control contract caps 30 selected
features, 20 findings, 30 examples, 10 bins, 20 categorical values, and 100
pairwise intersections; the server fixes memory, thread, and runtime budgets.

The local implementation has focused policy, worker-binding, and UI tests.
The browser acceptance spec uses a stubbed API transport and can load an
actual verified F1-B report, but this Windows environment could not launch
Playwright Chromium or Edge. The available CLI-generated F1-A package is not
linked to a durable training job. A real SQLite API/worker integration attempt
stalled before reporting a result and was interrupted; the preceding memory
sample was above the unchanged generated-training precondition, but no live
API/worker chain was established. See [testing](testing.md). ADR-0018 records
the integration boundary. The H3-E M6 browser `TRAINER_ERROR` remains an
independent release blocker.

## Execution and resource boundaries

Heavy scans and diagnostics run in the existing worker under admission,
watchdog, cancellation, and retry-safe staging. Candidate rejection uses
deterministic samples; exact claims require full verification. The initial
contract caps scans at 30 columns, 200 pairs, 20,000 sample rows, two full
verification passes, 100,000 duplicate rows, 512 MiB estimated memory,
300 seconds, and 2 GiB temporary disk by default. The prediction index is
capped at 20,000 rows, server responses at 100 rows, and automatic slice
search at 200 candidates of depth two with at least 30 rows. Worker code must
report any unmet limit as partial coverage. These are admission defaults,
not measured 2M-row performance claims.

## API and UI integration

Use existing project/dataset and training-job identities. A scan submission
returns a durable job ID; reads return only artifacts bound to that project
and verified by manifest. Decision requests record actor and reason, append
Ledger entries, and create a pending plan revision; approval remains a
separate existing gate. Failure reads use typed filters, stable opaque row
references, bounded pagination, and allowlisted sort fields over a Parquet
index. No arbitrary expressions or paths enter SQL or artifact resolution.

Add **Leakage & Shortcuts** to the project workflow after target-aware EDA,
with status, evidence scope, coverage, and review actions. Add **Model Failure
Lab** to a successful run, scoped to a named partition and verified package.
The current diagnostics UI remains available for historical packages.

## Test strategy and stage gates

L1 tests contract identity, proof scope, limits, and partition coverage. L2
requires detector unit and fault tests plus Bike Sharing full-row evidence.
L3-A now uses the existing queue and worker subprocess for registered-dataset
scans and publishes checksum-verified, job-scoped artifacts. No authenticated
row assignment or executed-pipeline facts are supplied yet, so those checks
remain unsupported. L3-B adds verified, append-only review decisions and
pending plan revisions with a project revision head; see ADR-0014 and the
scanner guide. L3-C API/UI and L3-D browser acceptance remain open. F1/F2 require
classification and regression fixtures, parity against recorded metrics,
calibration and slice tests, artifact verification, and index pagination.
F3 requires responsive browser tests at 375, 768, 1280, and 1536 px. Stage V
requires real end-to-end runs and measured 1M/2M performance. Each stage is
reported separately; L1 is not feature completion.

## F1-C local acceptance recovery (2026-10-20)

F1-C now has local end-to-end evidence through SQLite: approved generated
binary, multiclass, regression, and deliberately underperforming binary runs
produced immutable F1-A packages, durable F1-B report jobs, and verified API
reads. Cached Chromium loaded those reports through the live API and React UI.
The underperforming case independently confirmed its held-out noisy signal band
before asserting the nearby exploratory report cohort. The full identities,
job states, test counts, and screenshots are recorded in
[`testing.md`](testing.md#f1-c-acceptance-recovery-2026-10-20).

The API separately permits only fixed engine-derived dimensions needed for
error stratification: `actual_class` with `class_label`, and `target_value`
with `target_range` for regression outcome ranges. These are generated from
verified predictions, never read from or exposed as source columns, and cannot
be submitted as selectable features. Every source feature still has to be in
the approved plan's inference-time feature set and pass the current server
eligibility policy. A target-feature submission was rejected with 422; a
cross-experiment training-job lookup was rejected with 404. This service has
no user/tenant authentication layer, and name-based blocking is not semantic
sensitive-data detection; deployment owners must keep domain-specific
blocklists and perimeter access controls.

SQLite and Chromium acceptance does not establish PostgreSQL 16 or hosted
behavior. No F1-C 20K service benchmark or simultaneous duplicate-submission
benchmark was run. H3-E M6 browser training `TRAINER_ERROR` remains an
independent release blocker, and F1-C local completion does not close it.

## F1-D Verified Model Comparison

The comparison engine consumes two **separately verified F1-A packages**.
Admission calls the existing evaluation-evidence verifier for each side and
binds the report to both training jobs/runs, experiment IDs, package-manifest,
evaluation-manifest, prediction, model, generated-source, approved-plan,
dataset, schema, split-assignment, and validation-membership hashes. Plans and
generated source may differ; these differences are recorded as disclosures,
not treated as evidence incompatibility.

### Compatibility and row alignment

The versioned result distinguishes `compatible_paired`,
`compatible_aggregate_only`, `incompatible`, and `unsupported`, with stable
reason codes and explanations. A paired result requires matching logical
dataset/schema, target semantics, task, row-identity scheme, verified held-out
membership, a one-to-one stable evaluation-row identity mapping, and exact
ground-truth equality for every pair. Matching row counts or physical
positions alone never establish a pair. Missing or ambiguous stable identity
can yield aggregate-only results; semantic mismatch, identity collisions, or
different truth for a matched identity reject paired analysis. Aggregate-only
reports contain standalone metrics only and never contain paired improvement
claims. The alignment digest includes both manifest identities and the
deterministic mapping; unmatched counts are retained rather than discarded.

The implementation is bounded by the F1-A 20,000-row evidence cap, a 32 MiB
row-index cap (16 KiB per row), 5,000,000 source-row scan default, 512 MiB
comparison memory budget, 300 second default runtime, 50 rows per transition,
10 returned segments, and 64 eligible segment features. Configuration is
strict and hashed into the report/idempotency identity. Artifact publication
uses the existing atomic no-replace primitive; reports and row indexes are
separate from the immutable F1-A package. Reads recheck artifact/report hashes,
both evidence identities, and current server-side segment eligibility.

### Paired measurements and uncertainty

Classification uses verified class order for both confusion matrices, class
metrics, and correctness transitions. Accuracy differences are candidate
minus baseline. McNemar's exact test is only defined when discordant outcomes
exist; zero discordances produce an explicit undefined state. The paired
accuracy interval and regression loss intervals use deterministic bounded
bootstrap resampling. Regression improvement is
`baseline_absolute_error - candidate_absolute_error`; positive means lower
candidate error. Values within the versioned absolute/relative unchanged
threshold (defaults `1e-12` / `1e-9`) are reported unchanged; original numeric
predictions remain untouched. Intervals describe the observed evaluation
sample and do not remove selection bias or establish causal superiority.

Segments are accepted only from the existing verified F1-B reports, whose
features are rechecked against the current plan-derived server eligibility
policy. Membership is recomputed from the registered source dataset and
verified row positions, not trusted from the report's counts. Segments selected
by F1-B evaluation outcomes remain labeled exploratory; their paired intervals
are not independent confirmatory evidence. No raw source feature values are
copied into comparison rows.

### Jobs, API, and UI

The API uses the existing durable worker and metadata/job queue. Its global
successful-run list is `GET /api/v1/model-comparison-runs`; it returns only
bounded job and experiment identities. The selected baseline and candidate
are resolved separately under their own experiments and evidence packages.
Submission is scoped to the baseline experiment at
`POST /api/v1/experiments/{experiment_id}/model-comparisons`; the server
resolves the candidate's experiment and dataset. List, report, row, and
segment reads are bounded and keyed by server-resolved job IDs. Clients cannot
pass paths. The request is idempotent over both model package digests and
comparison configuration; the worker is retry-safe and does not retrain. The
report and row explorer preserve stable ordering and server pagination. The
app has no user/tenant authorization layer; experiment scoping is a resource
lookup boundary, not multi-user security.

The React Compare Models view shows server-provided run identities and an
informational preflight, then treats the worker's verified compatibility
result as authoritative. It distinguishes aggregate-only and incompatible
outcomes from paired results, provides class/residual and segment views, and
opens paired rows without copying feature values. Baseline/candidate/job IDs
are URL state so refresh restores the selected report. It does not retrain,
change plans, modify evidence, recommend feature changes, or claim a cohort
caused an error.

### F1-D local evidence and limits

Focused Python/frontend checks passed, and a real 800-row binary pair passed
through SQLite worker/API and system Chrome. A current-source browser flow
submitted a comparison through the UI, waited for worker success, navigated to
segment-filtered held-out rows, and refreshed the report at 375, 768, 1280, and
1536 px. The two separately trained LogisticRegression artifacts were byte-identical, so
their zero-delta result validates repeatability only. API tests accept separate
experiment bindings, but an actual compatible pair across experiments has not
been run. Distinct real multiclass and regression pairs, a 20K paired workload,
PostgreSQL 16, and hosted CI remain unverified. F1-D remains locally incomplete
until real task pairs and meaningful-size performance are demonstrated. The
H3-E M6 browser `TRAINER_ERROR` remains a separate release blocker;
SQLite/F1-D acceptance does not close it.

At the F1-D7 resource preflight, only 674,070,528 bytes were available, below
the unchanged training precondition; no new model-pair training was attempted.
The existing same-model binary report was independently rechecked, but real
varied binary, multiclass, regression, cross-experiment, cohort-difference, and
20K paired acceptance remain open.

## F1-E evidence-grounded improvement advice

F1-E adds a deterministic, versioned rule engine over verified F1-A evidence
and optional, separately verified F1-B failure reports and F1-D paired
comparison reports. The rule registry is `glassbox.improvement-advice-rules/1`;
reports use `glassbox.improvement-advice/1`. Admission binds the selected
training job, run, actual estimator class, dataset/schema, approved plan,
generated source, split assignments, package, evaluation manifest, and
prediction hashes. Supplied F1-B/D artifacts must match their embedded report
hash and current source evidence. F1-D findings are admitted only when paired
and bound to the selected run. Server-side F1-C feature eligibility is
rechecked at generation and read time.

The bounded rule taxonomy covers possible model-capacity limitations,
class-specific errors, calibration, regression error, supported cohorts, and
comparison follow-ups. These are hypotheses, not causal diagnoses. Rules use
minimum support and observed metric thresholds, and evidence strength is
categorized as strong descriptive, exploratory, or insufficient; the engine
does not emit success probabilities. It can return zero recommendations with
`INSUFFICIENT_EVIDENCE`. Identity and report SHA-256 bind exact evidence,
configuration, and rule version using canonical JSON.

Every current proposal is investigative and requires a separately reviewed
approved plan. Suggestions are checked against registered trainer capabilities
and estimator parameters, but F1-E does not generate a draft plan because the
safe plan-diff and human approval path is not established here. There is no
training, plan mutation, or model-artifact mutation on advice submission or
retrieval. Proposals define a primary metric, guardrails, monitored cohorts,
paired-comparison requirement, minimum meaningful change, regression
tolerance, and uncertainty review. Repeated selection on the same validation
sample can overfit it; without a demonstrably untouched final test set,
follow-up conclusions remain exploratory.

F1-E reports avoid raw feature values and only reference eligible feature
dimensions. Historical or out-of-core evidence, missing predictions,
mismatched/corrupt/stale reports, unsupported tasks, and unpaired comparisons
fail closed. See [ADR-0020](adr/0020-evidence-grounded-improvement-advisor.md)
and the F1-E record in [testing](testing.md).

F1-E2 keeps F1-B's 30-row cohort support and demonstrates a positive regression
rule from a real approved Ridge training job on an 8,000-row deterministic
nonlinear fixture. The upper eligible signal cohort had 320 held-out rows and
MAE 10.3445 versus 5.3601 in its 1,280-row complement. The advisor proposes a
fixed-population comparison of registered estimators, with MAE/RMSE/R²,
cohort support, paired per-row error changes, regression guardrails, and
exploratory limitations. It does not claim a cause or expected gain.

F1-E's selected F1-D side must now match F1-A across model/run, dataset and
schema, target/task, approved plan, estimator/source, split identity and
assignments, prediction digest/row identity, and label mapping. Stale/corrupt
evidence fails through the durable worker without a successful report; persisted
recommendations are rechecked against current eligibility policy on read.
There is still no user-authentication boundary or comprehensive semantic
sensitive-data classifier. Local SQLite/API/worker and browser acceptance is
complete; PostgreSQL, hosted CI, the broad suite, and H3-E M6 remain separate
release gates.
