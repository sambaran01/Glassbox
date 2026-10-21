# ROADMAP.md

Milestones for Glassbox. Weeks assume part-time work and are guides, not promises. Each milestone ends with a demo and a measurable exit criterion. Status values: Not started, In progress, Done.

## Principles

- Layer 1 (core library + CLI) is finished before Layer 3 (API, UI, cloud) begins.
- Benchmarks start in M0 and run in CI from then on.
- Each milestone must leave the repository in a working, tested state.

## Milestones

| ID | Name | Weeks | Status |
|---|---|---|---|
| M0 | Foundations and benchmark harness | 1 | Done |
| M1 | Walking skeleton | 2-4 | Done |
| M2 | Intelligence | 5-7 | In progress |
| M3 | Data products (clean, features) | 8-9 | Done |
| M4 | Out-of-core training | 10-12 | Done |
| M5 | Reproducibility and plugins | 13-14 | Done |
| M6 | Service layer (API, jobs, UI) | 15-17 | In progress (hosted PostgreSQL passed; browser training failure unresolved) |
| M7 | Cloud and operations | 18-20 | Not started |

### M0 Foundations and benchmark harness

Scope: repo tooling, CI, `ResourceBudget`, config, logging, errors, synthetic data generator, benchmark harness.
Exit criterion: DuckDB scans a 2M-row Parquet under a fixed memory limit and the peak RSS is recorded in `docs/benchmarks.md`.
Details: [docs/milestones/M0.md](docs/milestones/M0.md).

### M1 Walking skeleton

Scope: ingestion (CSV to Parquet), dataset registry and hashes, profiler, column classifier, minimal ledger, problem-type detection, basic preprocessing, LightGBM and logistic in memory, generate-then-execute `training.py`, basic package.
Exit criterion: `glassbox run data.csv --target y` produces a runnable artifact on 2M rows within budget.
Details: [docs/milestones/M1.md](docs/milestones/M1.md).
Measured exit: all 10 100K/1M/2M runs at 2/3 GB succeeded; 2M maximum process-tree RSS was 1,935.6 MB at 3 GB and 1,487.2 MB at 2 GB, both below the 85% watchdog threshold. The 2M generated-package rerun matched validation metrics and predictions exactly. Results are in [docs/benchmarks.md](docs/benchmarks.md).

### M2 Intelligence

Scope: cost-model planner, full analyzer set, leakage tiers 1-3, split strategies, successive halving, metrics with bootstrap CIs, static HTML report.
Exit criterion: complete report and ledger; fault-injection suite passes; failed analyzers never break a run.

### M3 Data products

Scope: `glassbox clean`, explainable feature discovery/recommendations, opt-in approved feature engineering, cleaned and model-ready dataset export. Part 1 currently recommends only; it does not execute transformations.
Exit criterion: feature steps appear in the ledger and in generated `preprocessing.py`; exports are reproducible.
Details: [docs/milestones/M3.md](docs/milestones/M3.md).

### M4 Out-of-core training

Scope: shard writer, `BatchSource`, LightGBM `Sequence`, XGBoost external memory, SGD models, batched evaluation, planner mode selection.
Exit criterion: a 2M-row run completes under a tight memory cap with metrics within tolerance of the in-memory run.
M4 is complete against the original 2M-row criterion. The Windows 11/Python 3.12 SGD workflow completed 2,000,000 rows under the frozen 2 GiB watchdog configuration, and a full-scale in-memory ordered-update reference met the predeclared tolerances. The user reports the Ubuntu/POSIX integration job succeeded (run `38716262384`, job `116359572214`); run-specific commit and JUnit metadata were unavailable for independent verification. See [the final acceptance audit](docs/audits/m4-final-acceptance.md). The 2M evidence applies to SGD only; LightGBM/XGBoost are integration-verified on smaller fixtures, and their native Dataset/histogram memory remains estimated rather than hard-bounded. Sampled RSS and the process watchdog do not establish an OS-enforced memory cap.

### M5 Reproducibility and plugins

Scope: manifest with SHA-256 hashes, `glassbox verify`, tiers T1/T2/T3, presets, trainer and analyzer plugin registry via entry points, `.pkl` export.
Exit criterion: a package reproduces on a clean machine at tier T2; an example third-party trainer plugin works.
Details: [M5 milestone](docs/milestones/M5.md).
Part 1 provides offline integrity verification and explicit generated-source
reproduction for in-memory and colocated out-of-core single-model packages.
Part 2 adds entry-point trainer and analyzer plugins, with an independently
installed CPU in-memory trainer demonstrated through the public lifecycle and
namespaced analyzer integration; OOC trainer plugins and plugin search are not
supported. Part 3 adds strict version-1 experiment presets and optional
sidecar-hashed `.pkl` exports for compatible sklearn pipelines and SGD.
Hosted clean-machine T2 reproduction and the separately installed third-party
trainer lifecycle passed in GitHub Actions run
[38873459401](https://github.com/sambaran01/Glassbox/actions/runs/38873459401).
The trainer/plugin acceptance checks passed; the workflow's supplementary
analyzer smoke assertion failed because it expected the ingest `columns` field
to contain names when the public ingest report returns the count. The analyzer
output itself was namespaced and target-free. M5 is Done against its original
exit criterion; see the [final acceptance audit](docs/audits/m5-final-acceptance.md)
for run details and the remaining analyzer workflow assertion correction.

### M6 Service layer

Scope: PostgreSQL metadata, `JobQueue`, FastAPI, SSE progress, minimal React UI, Docker Compose with profiles.
Exit criterion: the full flow works through the browser using the same core.
Details and phased implementation: [M6 milestone](docs/milestones/M6.md).
The original exit criterion, “the full flow works through the browser using the
same core,” passed in local Phase 5 acceptance against Chromium, React, FastAPI,
PostgreSQL 16, a separate worker, and existing Glassbox execution. Hosted run
[M6 PostgreSQL #8](https://github.com/sambaran01/Glassbox/actions/runs/39393266091)
passed 9 tests. Hosted browser run
[#9](https://github.com/sambaran01/Glassbox/actions/runs/39393266136) confirmed
SSE reconnection after API recreation and passed its PostgreSQL and
service/worker/API regression suites, but the final training job failed with
`TRAINER_ERROR`; its persisted candidate-level failure details were not
included. M6 remains in progress pending a successful hosted browser training
flow. See [`docs/testing.md`](docs/testing.md) for H3-E11 evidence.

The Leakage & Shortcut Detection Engine is tracked as staged work within the
service layer. L1 evidence contracts, L2 detectors, L3-A durable scan jobs and
artifacts, L3-B verified decisions and immutable pending revisions, L3-C the
project workspace/API, and local L3-D browser acceptance have passed their
documented checkpoints. H1 repaired generated runtime/package configuration
identity and added exact byte/hash replay assertions. The three generated
script failures in the initial suite were resolved by preserving the normalized
runtime configuration used at execution. Four LightGBM OOC cases remained
resource-admission rejections; the production guard was not weakened. A full
Python run with PostgreSQL integration enabled then passed (682 passed, 8
skipped, 2 warnings). H2 added the shared PostgreSQL metadata adapter and an
explicit dry-run-first SQLite import. A current-code Bike Sharing browser run
used a fresh isolated schema on the Compose PostgreSQL server and passed the
scan, artifact verification, correction, approval and refresh workflow. It
matched 17,379/17,379 rows and preserved the approved plan. A separate
disposable PostgreSQL instance passed restart persistence and expired-lease
recovery checks. Wide synthetic 20-column scans ran at 100K, 1M and 2M rows;
the 100K split labels were synthetic, while 1M/2M lacked splits. These results
do not establish full 2M split-bound detector coverage. H3-D scanner
integration is now exercised end to end on a synthetic dataset: a real
generated training job emitted verified split/event artifacts, and a durable
leakage job detected conflicting-label feature duplicates across partitions
and passed the train-only pipeline audit in SQLite and PostgreSQL. A
current-source Compose Playwright run also passed the real Bike Sharing
correction workflow and responsive checks at 375/768/1280/1536px. That browser
scan was pre-training, so its split/pipeline checks correctly remained
unsupported. The full Python suite passed 692 tests, with 25 skipped and 2
warnings. The 100K/1M/2M provenance helper benchmark measures artifact capture
and verification primitives only; a paired training-overhead comparison,
deliberately leaky generated execution, and full 2M split-bound detector run
remain unverified. Historical runs without original evidence remain
unsupported. Hosted PostgreSQL worker acceptance passed in H3-E11, while the
final browser training acceptance is still unresolved. F1 development is on
`feature/f1-model-failure-lab`; F1-A and F1-B are complete locally, and F1-C is
implemented locally with live browser/service acceptance pending. Current-source generated binary/multiclass/regression
evidence and analysis, the deliberately underperforming model fixture, and the
20K export/analysis benchmark passed. M6 remains In Progress until the hosted
browser flow passes.

H3-A documented the actual in-memory and out-of-core order and introduced
strict, versioned contracts for compact assignments and runtime events. H3-B
now captures and packages actual assignments for generated in-memory and
supported out-of-core runs, with coordinator identity comparison and a durable
training-job/package checksum reference. H3-C now records actual split,
preprocessing fit, transform, model fit, and validation events; coordinator and
worker checks bind them to the executed script, job, plan, and dataset.
Historical packages are unchanged. The H3-D implementation allows leakage
scans to opt into verified new-run evidence for the exact selected plan and
dataset. The worker re-verifies package, split, and pipeline-event evidence,
then supplies mmap-backed assignments and a distinct verified event adapter
to the existing detectors. Scans without selected evidence continue to report
those checks unsupported. Synthetic training-to-scan, real Bike Sharing
browser, and provenance artifact microbenchmark evidence are recorded in
`docs/leakage-engine.md`. H3-E1 has passed clean and deliberately leaky
generated training-to-scan acceptance against SQLite and an isolated
PostgreSQL schema. The clean pipeline audit passed; the leaky scan confirmed
the actual train-plus-validation preprocessing fit from verified execution
events and artifact checksums. A prior attempt at 0.38 GiB available was
skipped by the unchanged 0.50 GiB admission floor. H3-E2 also measured paired
generated-script training on small classification, small regression, 10K
classification, and 1M-row classification workloads (three repetitions each)
with prediction and metric equivalence. Durable worker/package and out-of-core
overhead remain unmeasured. H3-E3 passed fault-injected provenance integrity
and retry coverage, plus isolated PostgreSQL worker crash-recovery and
cancellation tests. Final regression/browser verification remains. Do not
mark H3 complete until those gates pass. On 2026-10-18 the full Python suite
reached 29% before host available memory fell to 0.39 GiB; multiple failure
markers appeared, but interruption prevented a final count or test-name
summary. Nine PostgreSQL job integration tests passed in isolated schemas.
The real Compose Bike Sharing job found the expected 17,379-row identity; its
exclusion decision and approved revision persisted. A read-only Playwright
continuation verified refreshed evidence/Ledger state and responsive widths,
though the original Playwright command did not report completion. A subsequent
formal PostgreSQL-backed Playwright run passed 1/1 and captured screenshots at
375, 768, 1280, and 1536 px. Thirteen PostgreSQL job/workspace/metadata tests
also passed in isolated schemas. Two full Python-suite attempts then
completed. The first had 710 passes, 23 skips, and
one Windows publication failure, which led to platform-aware atomic
publication. The second had 703 passes, 24 skips, and 10 resource-sensitive
failures: nine operations hit 0.50–0.60 GiB admission floors and one sampled
process-tree benchmark assertion failed under low memory. All ten affected
cases passed in a focused rerun after host recovery. Four native LightGBM
lifecycle cases still require 1.81 GB. H3-E4 remains incomplete; admission
was not bypassed.

H3-E4 test reliability follow-up inspected the complete prior JUnit report.
Nine failures were test workflows started below measured production/model
admission requirements (0.41–0.54 GiB available); the remaining failure was
an unsupported fixed-gap assertion comparing lifetime per-process working-set
peaks to a concurrent process-tree sample. Resource-heavy tests now preflight
measured requirements before work, with strict CI mode to fail rather than
skip on provisioned runners. Runtime failures remain failures. The process-tree
benchmark harness cleans up its owned child processes when interrupted, and
contradictory plan CLI options validate before admission. CI includes a strict
Ubuntu 24.04 full suite with PostgreSQL 16, a strict OOC job, and a Windows
publication job. Local memory samples ranged from 0.50 GiB to 2.05 GiB; a
later sample was 1,611,300,864 bytes, below the 1,811,952,000–1,811,964,096
byte LightGBM prerequisite. Focused resource/publication/process-cleanup tests
passed; frontend unit tests passed (53). The full suite was not started after
the reliability changes. Docker Desktop was inaccessible, and no PostgreSQL
test URL was configured. Frontend typecheck/lint/build, Playwright, fresh
PostgreSQL integration, and hosted CI remain unverified. The broad Windows unit
attempt stalled before the first API request during Proactor socket-pair setup;
the faulthandler trace was in stdlib `socket.accept`, so this was recorded as
incomplete environment-limited execution, not a pass. H3-E4 is still blocked
pending a zero-failure full-suite run with PostgreSQL and all four LightGBM
cases on a qualified, stable host. One LightGBM case was checked once and
preflight-skipped at 1.55 GiB; the remaining three were not run.

The published remediation at `1b56e1d55f5004fa33e7e9b3de0781e713caa0dd` ran as
CI #30. Linux OOC passed (63 passed, no skips, including all four LightGBM
lifecycle variants) and Windows publication passed (38 passed). The PostgreSQL
16 full suite reported 741 passed, 1 skipped, and 2 unresolved golden failures.
The general checks job failed to collect API tests because FastAPI was missing;
local commit `93d7c94` added the `service` extra and was later published and
hosted-verified in CI #34. M6 browser #7 timed out waiting for an SSE `Last-Event-ID`
after API recreation, and M5 acceptance #12 failed during T2 replay with no
diagnostic printed. H3-E remains incomplete; see [`docs/testing.md`](docs/testing.md).

H3-E11's approved commits and diagnostic follow-up were published as
`5c608e5828d73d345c3c1cf115ab70a48d0d7c19`. CI #34 passed Linux OOC (63 tests,
no skips, including all four strict LightGBM lifecycle variants), the full
PostgreSQL 16 suite (753 passed, 1 skipped, 0 failed), Windows artifact
publication (38 passed), and standard checks (717 passed, 15 skipped, 22
deselected). M5 clean-machine acceptance #15 passed canonical build, T2 replay,
and plugin lifecycle under the v1 binary-score policy; M6 PostgreSQL #9 passed
9 tests. M6 browser #10 reconnected successfully but training failed with
`TRAINER_ERROR`. The bounded query found a failed metadata run, a still-created
experiment, and no candidate rows; the inner failure remains unknown. Frontend
tests, lint, typecheck, and build passed locally on this revision. H3-E remains
incomplete. At this H3-E11 snapshot, F1-A local acceptance was complete and
F1-B had not started. See
[`docs/testing.md`](docs/testing.md) for
run links and the remaining M6 diagnostic blocker.

### F1 Model Failure Lab

Status: **F1-A/B/C locally complete; F1-D in progress and locally incomplete; F1-E not started**. F1-C adds
an experiment-scoped interactive view and durable read-only analysis job. The
API derives feature eligibility from the verified package's approved plan,
enforces server-owned sensitive/identifier rules and an operator blocklist at
submission and report read, and prevents the browser from re-enabling excluded
fields. Reports remain separate from immutable F1-A packages and display
measurements as observed associations, never causes.

Local acceptance passed through SQLite for real approved generated binary,
multiclass, regression, and deliberately underperforming binary training. Each
run reached verified F1-A evidence, durable F1-B work, report retrieval, and the
React Failure Lab in cached Chromium. The underperforming fixture's independently
measured held-out band and the engine's nearby cohort finding are recorded in
[`docs/testing.md`](docs/testing.md). Browser checks covered cohort-to-row
references, label order, residual metrics, server feature restrictions,
refresh/no-retraining behavior, and 375/768/1280/1536 px layouts. The broad
Windows unit suite passed (786 passed, 9 skipped); frontend tests, lint,
typecheck, build, focused API tests, Ruff, formatting, and mypy passed.

Docker/WSL and PostgreSQL 16 were unavailable; no hosted F1-C workflow ran.
The API has no user/tenant authentication, and no 20K service/concurrent-load
benchmark was run. Historical and out-of-core evidence remain unsupported.
These limits do not invalidate the local SQLite/browser acceptance, but do not
establish PostgreSQL, hosted, multi-user, or production-scale behavior. H3-E
M6 browser training `TRAINER_ERROR` remains an independent release blocker.
See [`docs/testing.md`](docs/testing.md), [`docs/benchmarks.md`](docs/benchmarks.md),
and ADR-0018.

F1-D adds the `glassbox.model-comparison/1` verifier/report, exact stable-row
alignment, paired classification/regression metrics and bounded uncertainty,
F1-B segment comparisons, immutable artifact and row-index publication,
durable SQLite jobs/API, and the Compare Models view. Focused backend/frontend
checks and one real binary pair through the SQLite worker and system-Chrome UI
passed. A current-source Chrome flow submitted the comparison, waited for the
durable worker, opened segment-filtered held-out rows, and refreshed the
persisted report without retraining. The pair's
fitted model/prediction bytes were identical, so its zero difference is only a
repeatability control, not evidence of superiority. Both available runs are
from the same experiment; a real cross-experiment pair, real multiclass and
regression pairs, a 20K paired benchmark, PostgreSQL 16, and hosted CI remain
unverified. The broader Windows unit suite stalled at its API health/readiness
fixture and was interrupted; focused test results are recorded in
[`docs/testing.md`](docs/testing.md). The F1-D7 resource check found
674,070,528 bytes available, below the unchanged training budget, so no new
model-pair training was attempted. H3-E M6 `TRAINER_ERROR` remains a separate
release blocker. See
[the F1-D acceptance record](docs/testing.md#f1-d-verified-model-comparison-2026-10-21)
and [ADR-0019](docs/adr/0019-verified-model-comparison.md). Do not start F1-E
until F1-D's local completion criteria are met.

### M7 Cloud and operations

Scope: S3 and SQS adapters, ECS/Fargate, RDS, Terraform, CloudWatch, release pipeline.
Exit criterion: one-command deploy; the 2M-row benchmark repeated on cloud with a published table.

## Later (not scheduled)

Optuna tuning, SHAP-based attribution, drift monitoring using stored profiles, Polars engine, AWS Batch, multi-user roles, text and time-series support. Versioned native model diagnostics and estimator-native feature importance are available for supported generated training runs; they do not imply SHAP or causal attribution.

## Changing the roadmap

Update this file and STATE.md together. Record structural changes with an ADR.
