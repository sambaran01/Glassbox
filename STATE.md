# STATE.md

## GitHub and fresh-clone audit (2026-11-02)

Audited GitHub `main` and an independent clone at `81e3fe2`. The clone installed
with Python 3.12 and the CI constraints, and the frontend passed typecheck,
lint, production build, and 65 tests. A synthetic dataset completed ingest,
profile, EDA, Decision Ledger, approved-plan training, and artifact packaging.
The browser upload and EDA job completed through the separate worker. The
Windows non-slow Python run reached a resource admission failure when host
availability fell below the test's 0.58 GiB requirement; that test passed alone
after availability recovered to 0.93 GiB, so the full suite is not verified on
this host. Docker Compose built and started the API, worker, web, and PostgreSQL
services in the clone using alternate localhost ports because port 5432 was
unavailable; API readiness, web HTTP 200, and PostgreSQL readiness passed.
Terraform 1.16.5 formatting, init without backend, and validation passed.
Onboarding examples and CI triggers were corrected in the working tree, but
hosted checks have not run for these unpushed changes. GitHub's repository is
private. Push review is blocked because existing outgoing commits contain
binary design-review screenshots and history rewriting is prohibited.

## README architecture diagram rendering (2026-10-23)

Replaced the root README's Mermaid embed with a static SVG so the GitHub page
does not depend on Mermaid's rich-display renderer. The editable source remains
in `docs/architecture-runtime.mmd`; the README references the checked-in SVG.

## Responsive workspace header (2026-10-23)

Reserved a bounded action column in the shared workspace header so long
breadcrumbs cannot crowd the search and theme controls. The search label can
shrink, while the theme control keeps a fixed hit area; mobile search remains
icon-only. Playwright geometry checks cover 375, 427, 560, 681, 768, and
1536px. The targeted browser check, frontend typecheck, lint, and production
build passed.

## Project detail workspace redesign (2026-10-23)

Refined the project detail view around a cleaned title/date header, one compact
dataset identity line, equal-width wrapped workflow steps with explicit states,
an amber historical-target caution, and human-readable Decision Ledger entries
with collapsed raw keys and confidence bars. Replaced the three narrow run,
script, and package panels with one tabbed Latest run panel; the script tab now
shows a copyable syntax-colored preview and the package tab uses a compact file
table. Findings, history, and settings were simplified without changing model
or API behavior. The attribution link now lives under Settings → About Glassbox.

Validation on the local project route: 79 Vitest tests, TypeScript typecheck,
ESLint, and production build passed. The project workspace Playwright review
passed at 375, 768, 1024, 1280, 1440, and 1536px with no horizontal page
overflow; it recorded 14 successful API requests and no browser or API errors.
The browser review used the local acceptance workspace and did not change its
stored data.

## Projects workspace refinement (2026-10-23)

The project index now uses compact two-line rows with aligned status, target,
date, and arrow columns. Workflow summaries include EDA, plan, and training
steps; training completion is shown only when a Verified trust event matches
the project, dataset, and current plan. The list has status filters, sorting,
list/grid views, a data-backed ⌘K project search, a loading skeleton, a useful
empty state, inline create validation, and the existing create toast. The
sidebar now has quieter project navigation, clearer section labels, a demo
workspace identity, and an accessible collapse control.

The browser fixture covers five distinct names and Draft, EDA reviewed, Plan
approved, Running, Failed, and missing-target states. Frontend validation
passed: 77 Vitest tests, typecheck, lint, production build, and the Projects
Playwright acceptance at 375px, 768px, and 1280px. The persisted local
acceptance project records were left untouched; realistic variety is in tests.

## Workspace review workflow polish (2026-10-23)

Updated the Projects list to present generated acceptance names and hash-based
upload filenames in a shorter readable form, with the recorded update date shown
separately. Existing project records were not renamed or deleted. Workflow
badges are derived from linked job evidence: EDA requires a successful report
for the current target; approval requires the selected current plan to be
approved for that target. Missing evidence stays Draft; failed evidence lookups
are shown as unavailable rather than guessed. A stale plan is not current.

Project, dataset, job, and table rows now have more padding and hover feedback
without per-row dividers. The workspace uses canvas, panel, and raised surfaces
with subtle borders, stronger primary actions, custom select arrows, visible
focus rings, 150ms transitions, and reduced-motion support. Date/name helpers,
workflow semantics, and the Projects view have regression coverage. Frontend
validation passed 72 tests serially, lint, production build, and a Playwright
review at 375px, 768px, and 1280px. A run that launched all checks concurrently
had one transient App workflow assertion timeout; the test passed alone, and
the complete serial suite passed after the concurrent processes stopped.

## Workspace UI polish (2026-10-23)

Polished the shared React workspace presentation without changing routes or
application behavior. Page titles, navigation groups, project cards, project
rows, metrics, form controls, tables, and status badges now have clearer visual
hierarchy and more comfortable reading sizes. Workspace eyebrow labels use
sentence case; primary actions and panels use restrained, flat surfaces.

Follow-up visual review fixed link-style buttons that rendered icons and labels
as wrapped inline content, brand copy that crowded the New Project action, and
the tagline card extending beyond the collapsed sidebar. The project pipeline
keeps horizontal scrolling with smooth motion while hiding its browser scrollbar.
The local browser review verified the project heading, brand spacing, and
collapsed navigation at desktop size.

Reviewed the Projects page and an existing Bike Sharing project in the local
browser at desktop and mobile viewports. `npm run build` and `npm run lint`
passed. Browser review used a database containing historical acceptance
fixtures; their names are test records, not curated demo content. No backend,
cloud infrastructure, or ML behavior changed.

## Current release verification (2026-10-22)

Local `main` contains real-world benchmarks and persistent artifact-trust
history at `91acd43c`; hosted verification was recorded at `794c17d6`. All
four UCI benchmark runs passed; the report and raw measurements are under
`docs/audits/`. Focused Python/trust tests (91), the FastAPI workflow,
PostgreSQL 16 integration (13), frontend checks (65 unit tests), Terraform
static validation, and local Compose M6 browser acceptance passed. The local
M6 flow passed upload through prediction and confirmed restart persistence. A
local T2 replay test was skipped by the unchanged admission guard because only
0.72 GiB was available (1.25 GiB required).

Hosted clean-machine T2 replay, PostgreSQL workers, and M6 browser acceptance
passed on source commit `794c17d6` (M5 #34, PostgreSQL #19, browser #34). CI
#78 passed Windows publication, Linux POSIX/out-of-core, lint, format, mypy,
the standard Python suite (868 passed, 15 skipped, 26 deselected), and the full
PostgreSQL-backed Python suite (908 passed, 1 skipped). A docs-only follow-up
records these results. No AWS provider-backed plan, apply, destroy, or live
deployment check was run.
Historical release snapshots below may describe prior branches or the earlier
M6 training failure. The current local M6 browser pass is recorded in
[`docs/audits/release-verification-v1.0.md`](docs/audits/release-verification-v1.0.md);
do not treat historical failures as current evidence or local validation as
proof of a live AWS deployment.

## Root README guide (2026-10-22)

Replaced the stale root README with an end-to-end project guide: setup for
Windows and Unix-like systems, CLI and browser workflows, Compose and
configuration, architecture, storage, tests, security boundaries, known
limitations, and AWS deployment/teardown. The real-world benchmark summary
records Dummy, scikit-learn, and Glassbox metrics, runtime, and sampled RSS for
Adult Income, Bike Sharing, Bank Marketing, and Covertype; methodology and raw
measurements remain in `docs/audits/`. The GitHub `main` license metadata and
`LICENSE` both identify Apache-2.0. README local links and anchors were checked;
no application code or cloud resources were changed for this documentation
update.

## AWS lifecycle commands (2026-10-22)

Added `scripts/deploy-aws.ps1` and `scripts/destroy-aws.ps1` as one-command plan, review, and confirmed apply workflows. Destroy removes the Terraform-managed EBS data volume; the external PostgreSQL password SecureString remains outside the Terraform stack.

## AWS demo dataset limit (2026-10-22)

The 45,211-row `bank-full.csv` was rejected with HTTP 413 by the explicit 10,000-row AWS demo cap, although its 4.6 MB size fit the 10 MiB upload limit. The AWS Compose overlay now requests a 100,000-row cap. The new pinned release must be deployed before this is effective on EC2; the upload size, column, concurrency, and public training restrictions remain in place.

## AWS first-deployment incident (2026-10-22)

The first CloudFront deployment exposed a startup mismatch: AWS Compose set `GLASSBOX_MEMORY_GB=1` for API and worker, while `Settings` requires at least 2 GiB. PostgreSQL initialized, but the API restart loop blocked worker and NGINX startup, producing a CloudFront 504. The AWS overlay now uses 2 GiB for both services. A non-destructive host recovery and reviewed release update are required for the live instance; do not replace EC2 or delete the data volume.

After the API became healthy, bootstrap remained in its health loop because it checks localhost port 4173 while the public origin publishes 8080. The AWS overlay now also publishes 4173 on host loopback only, preserving the existing bootstrap contract without opening another public port.

The subsequent API probe of localhost port 8000 also failed: Docker reported a configured host binding but no published port while the API had only internal Docker networks. The AWS overlay now attaches the API to the edge bridge, allowing its existing loopback host binding to work. The worker and database remain on internal-only networks.

The existing EC2 was recovered through SSM without replacing the instance or formatting EBS. A temporary root-owned host helper patches the old pinned overlay after hash verification so restarts remain functional until a reviewed Terraform release update is approved. Systemd and all four long-running containers are healthy; CloudFront serves the authenticated frontend and API, synthetic upload/ingest/EDA succeeded, public training and oversize uploads were rejected, and the ingestion record survived a controlled service restart. The committed overlay still needs deployment through a reviewed Terraform plan; the temporary helper should be removed after that release is confirmed.

## AWS CloudFront demo update (2026-10-22)

The active AWS deployment source uses CloudFront's default HTTPS hostname, an edge invite gate, NGINX origin-token verification, and the existing restricted public-demo API mode. It is a shared workspace. Generated-code training and dependent public workflows remain disabled pending a defensible sandbox. The origin hop is HTTP. Terraform validation is local evidence only; no new CloudFront/EC2 deployment or live acceptance has occurred. See ADR 0024 and `infra/terraform/aws/README.md`.

Living status of the Glassbox project. Update this file at the end of every working session or task. Agents read it first.

**Last updated:** 2026-10-23
**Current milestone:** F1-E remains locally complete within its verified SQLite/API/worker/browser scope. F1-R cleanup remains on `release/glassbox-consolidation`, based on F1 commit `f483eed297b43cf21f1c253257fc0433895a0e1f`; 27,496 audited generated artifacts are removed from the release tree. Both hosted CI runs for `ca9cead46ff97a71225bffe932b307b18c8908b2` passed Ruff, format, mypy, Linux OOC, Windows publication, standard checks (819 passed, 15 skipped, 26 deselected), and PostgreSQL full suite (859 passed, 1 skipped). The M6 PostgreSQL and M5 clean-machine acceptances also passed. M6 browser run `39627771923` still fails with `TRAINER_ERROR` before candidate rows; the exception was suppressed by `--quiet`. A regression fix now preserves quiet-mode errors for the next hosted diagnostic run. The release is not merge-ready; `main` is unchanged and no branches were deleted.
**Overall status:** M0, M1, M3, M4, and M5 are complete within their documented evidence scopes. M2 local functional requirements are verified, including per-home coordination and crash recovery; cloud/host validation, Lending Club H3, and the 33-row lineage discrepancy remain pending. M4's 2M-row Windows SGD acceptance and full-scale in-memory comparison passed under its documented watchdog configuration. The user reports Ubuntu/POSIX integration success (run 38716262384); run-specific evidence was not independently verified. LightGBM/XGBoost 2M behavior is not established, and native Dataset/histogram estimates are not hard memory guarantees.

## M7 AWS Terraform foundation (2026-10-22)

The dedicated `infra/aws-terraform-deployment` branch adds Terraform for a
restricted single-host AWS demonstration of the existing Compose runtime.
This preserves the current PostgreSQL queue, same-host SQLite coordination,
and shared Glassbox home rather than claiming ECS/multi-host compatibility.
The proposed stack uses one `t3a.large`, an encrypted persistent gp3 data
volume, a private S3 source archive plus the Terraform-reviewed Compose
overlay, SSM-only operator access, and CloudWatch
logs. The API has no authentication and generated code is not an OS sandbox;
the deployment is unsuitable for public or multi-user use. Local Terraform
format/init/validation passed with AWS provider 6.70.0. Checkov reported 49
passed, 0 failed, and 12 documented cost/scope skips. A provider-backed,
read-only plan in `us-east-1` resolved the current Ubuntu AMI and showed 26
resources to add, 0 changes, and 0 destroys; it was not applied. No AWS
resources were provisioned. Actual deployment, application acceptance,
backup recovery, and cloud benchmarking remain open; M7 is In Progress.

### M7 readiness review follow-up (2026-10-22)

The PR #3 final review found and fixed three deployment defects: the EC2
bootstrap did not activate Compose's `web` profile; CloudWatch
`DescribeLogStreams` used a stream ARN instead of a log-group ARN; and a
mutable overlay S3 key could pair a new app SHA with stale Compose settings on
restart. Bootstrap now verifies an embedded source commit and a content-hashed
overlay referenced by standard SSM parameters. Compose builds are serialized,
and the Windows PowerShell secret helper explicitly requests a Standard
parameter tier. Added ignores for Terraform state/plans and documented state
handling plus short-lived deployment/rollback/teardown steps.

Final local Terraform fmt, backend-free init, and validate passed in the
isolated fresh worktree. A provider-backed read-only plan using the configured
shared AWS profile contains 27 creates, no changes, and no destroys. The plan confirms
zero SG ingress and only TCP 80/443 egress. Compose configuration, Windows
PowerShell syntax, mocked secret-request generation, and deterministic package
SHA verification passed. This revision must still pass its hosted Checkov and
CI runs. No AWS resource was applied; real AWS service restart, restore, and
application acceptance remain unverified, so M7 remains In Progress.

### Hyderabad preflight follow-up (2026-10-22)

The isolated `infra/aws-hyderabad-deployment` branch is based on freshly
fetched `origin/main` at `cafe66aee9ace5465c7dc859e23e4b64ff2e2253`; the
user's separate checkout contains pre-existing frontend/documentation changes
and was left untouched. The target account was verified as 876982715945 in
`ap-south-2`. EC2 reports `t3.large` offered in all three available AZs and
rejects `t3a.large`; the selected x86_64 2-vCPU/8-GiB host, regional Canonical
Ubuntu 24.04 AMI, 16-vCPU quota, current usage, and absent SSM DB parameter
were checked with read-only AWS APIs. IAM simulation allowed the 63 tested
Terraform, secret, and Session Manager actions, subject to its wildcard
resource/context limitation. The only authorized AWS mutation was creating
`/glassbox-demo/postgres-password`; metadata confirms a Standard SecureString
using `alias/aws/ssm`, and its value was never retrieved or printed.

Region defaults, example tfvars, account-safe non-overwriting secret helper,
release pin, costs, architecture documentation, and ADR-0022 were updated.
AWS CLI v2.38.4 is installed but its directory is not on the current shell's
PATH; Terraform 1.16.5, Docker 29.8.2 / Compose 5.5.1, PowerShell 7.6.5, and
Git are available. The Session Manager plugin and local Checkov executable are
not installed. The plugin's official Windows installer requires administrator
rights. Terraform fmt, backend-free init, validate, merged Compose config,
PowerShell parsing, release packaging, and the focused deployment-config test
passed. The ZIP marker, Terraform release ref, and planned SSM release ref all
match `cafe66aee9ace5465c7dc859e23e4b64ff2e2253`; the ZIP SHA-256 is
`7221E21328C9B70C47D538262A9805F0E1431BD87E45C5545421EBA67EA2E05D`.

A fresh provider-backed Hyderabad plan contains 27 creates, 0 updates, and 0
destroys, including `t3.large`, the pinned AMI, 30 GiB encrypted root and
100 GiB encrypted data EBS, private release S3, SSM references, and CloudWatch
logs. The planned instance security group has no ingress and only TCP 80/443
egress. Local plans, state, and the release ZIP are ignored by Git. The data
volume is deleted by Terraform destroy; docs require backup and explicit
review first. Estimated cost is about $81.61/month or $6.00 for 48 hours,
using Hyderabad rates and 730-hour monthly proration, excluding tax, unusual
egress, snapshots, and support.

No infrastructure was applied and application acceptance was not run. Hosted
Checkov/CI remains pending the draft PR; the existing M6 hosted browser
training failure remains unresolved. M7 remains In Progress until the short
AWS deployment, end-to-end acceptance, and recovery/backup tests are completed.

## Summary

M5 Parts 1–3 passed their original hosted acceptance in run 38878005806 on commit `27be2eeec066b70523397048cd9baf6c9efd0a1a`. On H3-E11 revision `5c608e5828d73d345c3c1cf115ab70a48d0d7c19`, hosted CI #34 passed Linux OOC, the full PostgreSQL 16 suite, Windows publication, and standard checks; M5 T2 v2 and M6 PostgreSQL workers also passed. The M6 browser run reconnected after API recreation but training failed with `TRAINER_ERROR`. Its bounded diagnostic query found a failed metadata run and a still-created experiment, but no candidate rows; the service error remains an empty-stderr subprocess exit. **H3-E remains incomplete; M6 remains In Progress.** F1-A through F1-E are locally complete within the evidence and runtime scopes recorded below. The current F1-R release matrix is appended at the end of this file.
M5 Parts 1–3 passed their original hosted acceptance in run 38878005806 on commit `27be2eeec066b70523397048cd9baf6c9efd0a1a`. On H3-E11 revision `5c608e5828d73d345c3c1cf115ab70a48d0d7c19`, hosted CI #34 passed Linux OOC, the full PostgreSQL 16 suite, Windows publication, and standard checks; M5 T2 v2 and M6 PostgreSQL workers also passed. The M6 browser run reconnected after API recreation but training failed with `TRAINER_ERROR`. Its bounded diagnostic query found a failed metadata run and a still-created experiment, but no candidate rows; the service error remains an empty-stderr subprocess exit. **H3-E remains incomplete; M6 remains In Progress.** F1-A/B/C/D/E are locally complete within their documented evidence scopes. PostgreSQL 16, hosted CI, broad suite, and H3-E remain separate release gates; see the F1-E2 acceptance below.

## F1-A acceptance (2026-10-20)

The user-created branch `feature/f1-model-failure-lab` is based on
`5c608e5828d73d345c3c1cf115ab70a48d0d7c19`. F1-A implements a versioned
evaluation manifest and deterministic, bounded held-out predictions from the
executed generated training script. Approved binary, multiclass, and regression
generated training plus the 20,000-row export and integrity tests passed after
the no-plan guard. A serialization check found that transient preprocessing
timings changed model bytes; generated training now removes those fields only
while serializing and restores them for run-info. Six paired large-run models
then had identical hashes. Regression uses the Ridge estimator behind the
legacy `logistic` candidate key; explicit estimator-class metadata now
distinguishes the fitted model from that key.

The final current-source approved binary, multiclass, and regression
integrations passed with strict resource gating, as did the 20,000-row
benchmark, focused integrity and no-plan tests, Ruff, format, and mypy. The
report records the approved `logistic` candidate separately from the actual
regression Ridge estimator. F1-A is complete locally. Historical and
out-of-core evidence remain unsupported; the broad unit-suite attempt is
incomplete because of a Windows Proactor socket-pair stall. No hosted F1
workflow was run. The M6 browser training failure remains an H3-E release
blocker, not an F1 development blocker. At this F1-A checkpoint F1-B had not
started; see the later F1-B local acceptance record below. No commit or push
was made. See [`docs/testing.md`](docs/testing.md) for test commands and
limitations.

## F1-B local acceptance (2026-10-20)

F1-B is locally complete on the user-created `feature/f1-model-failure-lab`
branch at base revision `5c608e5828d73d345c3c1cf115ab70a48d0d7c19`. The new
read-only `glassbox.reporting.analyze_model_failures` API reuses the F1-A
verifier, binds its version-1 report to complete evidence and configuration
identity, and verifies the registered dataset before scanning held-out rows.
Classification metrics reconcile with ordered confusion matrices and per-class
counts; regression metrics reconcile with actual continuous predictions.
Numeric/category cohort search is bounded and exclusion-aware. Wilson and
Newcombe-Wilson intervals, pooled-proportion tests with expected-count guards,
Holm correction, regression uncertainty estimates, confidence/calibration, and
held-out row references are covered. Findings are measured associations, not
causal claims.

Final local evidence: 45 focused unit tests passed; approved real generated
binary, multiclass, and regression analysis passed (3 tests); the
independently-known underperforming numeric-band fixture passed; and the actual
20,000-row export/analysis benchmark passed. Ruff, formatting, mypy, and
`py_compile` passed on the changed Python files. The 20K report was 40,114
bytes, analyzed in 0.619 seconds, and had 325,201,920 bytes of 10 ms sampled
peak process RSS. The regression estimator was `Ridge`; binary and multiclass
used LogisticRegression. Report hashes and full identities are in
[`docs/testing.md`](docs/testing.md).

The full `tests/unit` suite was not claimed as passing because the known Windows
Proactor socket-pair stall remains. Hosted F1-B, Docker, PostgreSQL, and browser
acceptance were not run. F1-C has not started, and no commit, push, merge, or
branch change was made. H3-E M6 browser training acceptance remains an
independent release blocker.

## F1-C initial implementation checkpoint (2026-10-20; superseded below)

The experiment Failure Lab view displays the hash-verified F1-B report:
global and class/residual metrics, confidence and calibration, ranked cohort
associations with support and uncertainty, held-out row references, and
evidence provenance. Analysis is submitted through an experiment-scoped durable
job. The API resolves the package and dataset from the successful training
job, verifies F1-A evidence, derives features from the approved plan, and
enforces server-side sensitive/identifier name exclusions and an operator
blocklist. The worker re-verifies the package and atomically publishes an
independent report. Stored report reads recheck job identity and current
feature eligibility. Raw feature values are not copied into the UI, and the
UI states that cohort associations do not show causation.

Focused API-policy/worker/report tests passed (31); frontend typecheck, lint,
56 Vitest tests, and production build passed. Mypy and Python compilation passed.
The Playwright test is registered, and a real verified F1-A binary report was
prepared for its HTTP-stubbed flow, but the browser could not launch: pinned
Chromium was absent, installed Edge closed before creating a page, and the
project-local Chromium download failed DNS resolution. The available CLI
package has no durable API training-job binding. A real SQLite API/worker
integration attempt stalled before reporting a result and was interrupted. A
separate isolated localhost service completed synthetic upload/ingestion, then
the approved-plan job failed with `MEMORY_LIMIT` at 339,804,160 bytes available
against its configured 2 GiB budget. It did not reach training, F1-B analysis,
or report retrieval; the budget and training guard were not changed. F1-C
browser/live-service acceptance is therefore pending. H3-E
M6 browser `TRAINER_ERROR` and hosted acceptance remain release blockers.

## H3-E10 latest verification (2026-10-20)

The four reviewed commits were published to `verification/h3-e-final`; the branch
was at `77740be10f4f61e53ec0c26cc42ce4ae23fd402f`. Hosted run
[#32](https://github.com/sambaran01/Glassbox/actions/runs/39386749555) passed
Linux OOC (63 passed, no skips, including all four strict LightGBM lifecycle
variants) and Windows artifact publication. PostgreSQL 16 reported 742 passed,
2 failed, 1 skipped; both failures were platform-sensitive skewness goldens.
Ruff, formatting, strict mypy, and FastAPI test collection passed; the checks
job failed only on its golden test. M5 v1 run
[#13](https://github.com/sambaran01/Glassbox/actions/runs/39386749569) passed
with exact metrics and predictions, which does not exercise the newly approved
v2 contract. The manually dispatched M6 PostgreSQL workflow
[#7](https://github.com/sambaran01/Glassbox/actions/runs/39388232532) passed.
M6 browser run [#8](https://github.com/sambaran01/Glassbox/actions/runs/39386749535)
confirmed the `Last-Event-ID` reconnect after API recreation, then the training
worker failed with `TRAINER_ERROR`; its underlying error was not retained in
the artifact. The browser wait now reports terminal job failure immediately,
and the workflow captures failed training rows from `service_jobs` on failure.

Controlled M5 experiments found identical inputs, schema/order, preprocessing,
feature matrices, and artifacts; the earliest divergence was fitted
LogisticRegression coefficients under CPU-specific OpenBLAS vectorization.
The approved scoped policy is versioned `glassbox.t2.binary-score.v1`: T2
binary `score` uses `rtol=4e-6`, `atol=1e-12`; class labels remain exact and
non-finite predictions fail. Artifact hashes, plan/data identity, schema,
preprocessing, splits, and provenance remain strict. At this H3-E10 checkpoint,
the v2 spec and verifier awaited fresh hosted acceptance; the later published
verification is recorded below.

The prior Windows SQLite failure text was not preserved, so its exact failure
cannot be independently reproduced. The user's default `.glassbox` folder has
an allowlisted NTFS ACL, but it is outside the sandbox's writable roots; a
workspace-local `GLASSBOX_HOME` lets SQLite proceed. The available evidence
points to sandbox write confinement, not a changed SQLite database or a
verified application defect. The existing user database was left untouched.

Local verification after these changes: focused Python tests passed (39 passed,
1 skipped); frontend Vitest passed (53), lint, typecheck, build, and Playwright
test discovery passed. Ruff/format, core/engine and changed-verifier mypy, and
`git diff --check` passed. A new local 6,000-row M5 v2 package passed integrity
and T2 with all nine metric and 1,200 prediction values exact; the report
recorded `glassbox.t2.binary-score.v1`. Its first T2 invocation hit a sandbox
`WinError 5` cleaning the default AppData temp directory; repository-local
`TEMP`/`TMP`/`TMPDIR` made it pass. At this H3-E10 checkpoint, no follow-up had
been published. The later published follow-up is recorded below; H3-E remains
incomplete and F1 has not started.

## H3-E11 hosted verification update (2026-10-20)

The approved H3-E11 commits and the diagnostic follow-up were published at
`5c608e5828d73d345c3c1cf115ab70a48d0d7c19` on
`verification/h3-e-final`. CI #34
([run](https://github.com/sambaran01/Glassbox/actions/runs/39395809808)) passed
Linux OOC (63 passed, no skips, strict resource prerequisites; all four
LightGBM direct-training and search/replay classification/regression variants),
the full PostgreSQL 16 suite (753 passed, 1 skipped, 0 failed, 8 warnings in
926.66 s), Windows publication (38 passed), and standard checks (717 passed,
15 skipped, 22 deselected; Ruff, format, strict mypy, and collection passed).
Both EDA/profile golden tests passed without fixture changes.

M5 clean-machine acceptance #15
([run](https://github.com/sambaran01/Glassbox/actions/runs/39396083714)) passed
canonical bundle build, T2 replay, and independent plugin lifecycle. The v1
binary-score policy preserved exact labels and reported maximum score
differences of `1.1920928955078125e-7` absolute and
`2.8569632765940425e-6` relative (`rtol=4e-6`, `atol=1e-12`). Package,
artifact, schema, preprocessing, and provenance checks passed. M6 PostgreSQL
workers #9 ([run](https://github.com/sambaran01/Glassbox/actions/runs/39396176899))
passed 9 tests with 6 warnings.

M6 browser acceptance #10
([run](https://github.com/sambaran01/Glassbox/actions/runs/39395809800)) passed
its PostgreSQL integration (9 passed, 6 warnings) and service/worker/API
regressions (11 passed), and the SSE reconnect completed. Its single browser
test then failed when training job `c22c75cb93a644cbbb4ab05d7c873d98` entered
`TRAINER_ERROR`. The new query found metadata run
`a756fa691e15419b8c6339688ccc9c75` failed while experiment `EXP-2026-00001`
was still `created`; there were no model, rung, or candidate rows. The service
error remains `Subprocess exited with code 1:` with empty stderr. The failure
is bounded to before candidate records were created, but the exact inner
operation and traceback remain unknown. No speculative worker fix was made.

On this revision, local frontend verification passed: 53 tests, lint,
typecheck, and production build. No separate hosted frontend workflow exists.
H3-E remains incomplete and F1 has not started.

## Current status

- Public Glassbox design system and landing page (2026-10-18): original
  cinematic imagery and the supplied cube logo now anchor `/` and `/welcome`;
  `/workspace` preserves the product overview route. Funnel Display, Geist,
  JetBrains Mono and a credited Flaticon Uicons registry share the blue/cyan
  system across the marketing page and application. Real UI screenshots include
  provenance. Responsive captures cover 375, 768, 1280 and 1536 pixels; hosted
  M6 acceptance remains pending. Frontend verification passed (53 tests,
  typecheck, lint, and build); the landing-page Playwright test passed at six
  widths through 1920px. The real synthetic CSV browser flow reached plan
  approval, but its training worker returned `TRAINER_ERROR`, so the final
  result screen could not be verified. This visual task made no training or API
  changes.

- Leakage & Shortcut Detection Stages L3-B/C and L3-D local checkpoint (2026-10-17): L3-B decision
  actions, append-only Ledger integration, immutable pending revisions, and
  approval compatibility are complete. L3-C adds explicit compare-and-swap
  project-plan selection, project-scoped APIs, and the integrated workspace.
  Local L3-D browser acceptance passed the real Bike Sharing workflow through
  upload/ingestion, the PostgreSQL durable job queue and separate worker,
  verified artifact, browser
  review, exclusion, pending revision, approval, Ledger history, and refresh.
  The verified `cnt = casual + registered` finding matched 17,379/17,379 rows;
  two unsupported checks remained visibly incomplete because this was a
  pre-training scan with no authenticated run selected. The original plan file
  SHA-256 matched before and after (`b5bc020e...bbd070`); no training ran.
  PostgreSQL durable-job/workspace integration passed (10 tests). Playwright
  passed against the Compose app and captured 375/768/1280/1536 screenshots.
  Frontend tests passed (48), with typecheck, lint, and build passing. The
  narrow synthetic 100K/1M/2M scan measurements and real worker measurements
  are documented in `docs/leakage-engine.md`. H3-D now wires verified run
  evidence into the scanner. Actual SQLite and PostgreSQL training-job-to-scan
  acceptance passed on synthetic data. The current-source Compose browser flow
  passed the real Bike Sharing correction workflow after the documented,
  additive SQLite-to-PostgreSQL metadata import; the SQLite source remains
  intact. The browser pre-training scan correctly left split/pipeline checks
  unsupported. The latest full Python suite passed 692, skipped 25, and
  reported 2 warnings in 1,248.02 seconds. Provenance primitive costs are
  measured at 100K/1M/2M, but paired total-training overhead and full 2M
  split-bound scanning remain unverified.
  M6 remains in progress pending hosted acceptance; Model Failure Lab stages
  remain pending.

- L3-D hardening H1/H2 (2026-10-17): H1 fixed generated package configuration
  replay so the packaged runtime configuration is the exact normalized config
  used by the executed script; strengthened executable/package SHA-256 and
  canonical plan identity assertions. Four LightGBM out-of-core cases were
  correctly rejected by production resource admission, so those integration
  lifecycle tests now declare a measured host-memory prerequisite while a
  deterministic rejection test keeps the guard covered. The H1 full suite
  passed (661 passed, 21 skipped). H2 added the PostgreSQL metadata adapter to
  the same SQLAlchemy store implementation used by SQLite, selected explicitly
  for PostgreSQL service deployments. Local SQLite remains the default.
  SQLite-to-PostgreSQL row migration is explicit, dry-run by default,
  transactional, identity-checked, conflict-detecting, and preserves the
  source file. Isolated PostgreSQL integration passed (13 tests); SQLite
  metadata/API regressions passed (37 passed, 2 skipped). A measured 0.75 GiB
  preflight now keeps the resource-dependent worker CLI lifecycle test from
  starting below its host headroom requirement; deterministic
  resource-rejection coverage remains, and production admission is unchanged.
  The four LightGBM OOC parameter cases were individually collected as skips:
  available memory was about 1.392 GB against their 1.812 GB prerequisite, so
  no native LightGBM training was attempted.
  A full Python rerun with PostgreSQL integration enabled passed: 682 passed,
  8 skipped, 2 warnings in 1,302.37 seconds. At that H1/H2 baseline, exact
  historical row assignments and an independently anchored run-to-artifact
  digest were absent. H3-D later added opt-in consumption of verified new-run
  artifacts; historical checks and integrated acceptance remain pending.
  Caller-supplied pipeline records can no longer produce passed coverage when
  no violation is reported.

- Leakage L3-D H4 hardening (2026-10-17): re-ran the real Bike Sharing
  correction through current FastAPI/worker/React code with both project
  metadata and durable jobs in an isolated PostgreSQL schema. The scanner
  confirmed `cnt = casual + registered` on 17,379/17,379 eligible rows, the
  artifact checksums were independently verified, and the correction was
  approved with Ledger state persisting after refresh. The historical approved
  plan SHA-256 remained `b5bc020e...bbd070`. The run used the live Compose
  PostgreSQL server but a fresh test schema and a static proxy for the current
  frontend build; Compose web/API images were not replaced. A disposable
  PostgreSQL 16 instance was restarted separately: project/dataset metadata,
  Ledger, and a claimed job persisted; expired-lease recovery retried and
  completed the job. Wide 20-column synthetic benchmarks ran at 100K
  split-bound (synthetic labels), 1M, and 2M rows; detailed measurements and
  incomplete coverage are documented in `docs/leakage-engine.md`. At that H4
  browser run, no training job was selected. H3-D now wires authenticated new
  execution evidence into scan jobs. H3-E1 then passed clean and deliberately
  leaky generated training-to-scan acceptance against SQLite and an isolated
  PostgreSQL schema. The clean audit passed; the leaky scan confirmed the
  train-plus-validation preprocessing fit from verified execution events and
  package checksums. The earlier 0.38 GiB attempt was skipped by the unchanged
  0.50 GiB admission floor. H3-E2 paired generated-training measurements also
  passed on small classification, small regression, 10K classification, and
  1M-row classification workloads (three pairs each). Predictions and metrics
  were equivalent. The 1M median process-wall delta was +10.10%, with observed
  run-to-run variation; this is a local result, not a universal guarantee.
  H3-E3 passed fault-injected split/event publication, artifact corruption,
  ordering/binding, legacy-package, and retry checks (34 focused tests), plus
  isolated PostgreSQL worker crash-recovery and cancellation tests (2 passed).
  H3-E4 remains incomplete. The real Compose Bike Sharing job verified
  17,379/17,379 arithmetic matches; its exclusion decision and approved
  revision persisted. A read-only browser continuation verified refreshed
  Ledger/evidence at 375, 768, 1280, and 1536 px with no horizontal overflow;
  the original Playwright command did not return a pass summary. A subsequent
  formal PostgreSQL-backed Playwright rerun passed 1/1 and captured four
  viewport screenshots. Thirteen PostgreSQL job/workspace/metadata tests also
  passed in isolated schemas after publication changes. Two full
  Python-suite runs completed: first 710 passed, 23 skipped, one Windows
  publication failure; after the portability fix, 703 passed, 24 skipped, and
  10 resource-sensitive failures. All ten affected tests passed in a focused
  rerun with recovered memory. Four native LightGBM lifecycle tests remain
  unexecuted because their 1.81 GB admission prerequisite was not met. No
   resource guard was changed. The follow-up inspected the JUnit failure list:
   nine tests entered generated CLI/worker workflows below their admission or
   model-estimate requirement; scoped preflight helpers now measure the
   requirement before work and support strict CI mode. Post-start failures are
   never converted to skips. The benchmark's fixed 40 MiB assertion was
   replaced with a metric-consistent lifetime-peak/concurrent-sample invariant.
   The generic benchmark subprocess harness now cleans up only its owned
   process tree on interruption, with a child cleanup regression test. Invalid
   plan mode conflicts are rejected before resource admission. CI now defines
   a strict full Python suite with PostgreSQL 16 and a strict Linux OOC job.
   Available-memory samples started at 0.50 GiB, briefly held at 2.02–2.05
   GiB, then fell to 1.63 GiB; the latest was 1,611,300,864 bytes, below the
   1,811,952,000-byte LightGBM minimum. The post-change full suite was not
   started. No PostgreSQL URL was configured and Docker's named pipe was
   inaccessible. Focused reliability regressions passed (9 in the final
   combined run, 18 in the coordinator/batch-source group, and the enhanced
   process-tree cleanup test separately); frontend tests passed (53). Ruff,
   format, strict mypy, workflow YAML parsing, frontend typecheck/lint, and
   `git diff --check` passed. One LightGBM case was checked once and
   preflight-skipped at 1.55 GiB; three were not attempted. Frontend build,
   PostgreSQL, Playwright, and full-suite verification remain unverified. A
   broad unit run and isolated API test
   stalled before the first request in Windows Proactor socket-pair setup; the
   faulthandler trace was in stdlib `socket.accept`, and the owned test process
   was stopped. CI adds strict full-suite/PostgreSQL,
   OOC, and Windows atomic-publication jobs.
   H3-E4 remains incomplete; see `docs/testing.md` and
   `docs/training-provenance.md`.
  The first hosted Actions run on published commit `239f460cf12becdd3e8172748c23b4c50800a51b`
  (CI run [#29](https://github.com/sambaran01/Glassbox/actions/runs/39290569408))
  did not pass. Linux OOC reported 61 passed and one POSIX publication failure;
  its LightGBM task cases ran without resource skips. The PostgreSQL 16 full
  suite reported 723 passed, 1 skipped, and 19 failed in 795.35 seconds. Sixteen
  failures were test subprocesses using the four-thread default on two-core
  runners; one was the same POSIX publication error; two golden-profile tests
  differed from their checked-in fixtures. Windows publication reported 36
  passed and one resource-admission failure. The standard checks stopped at a
  Ruff E501 in `scripts/prepare_brand.py`. The M6 browser run failed because its
  test used text fill on a native target `<select>`; the M6 PostgreSQL job
  passed 9 tests. Local fixes now set explicit one-thread budgets in the
  affected tests, normalize POSIX `ENOTEMPTY` to `FileExistsError`, correct the
  native-select test action, and format the reported long line. Twenty
  affected Python tests pass locally; Ruff, format, core/engine mypy, frontend
  tests (53), typecheck, lint, and build pass. The two hosted golden mismatches
  remain unresolved; no fixtures were rewritten. Fresh hosted results are
  required for this local remediation, so H3-E remains incomplete.
  Hosted CI run #30 is not green; M6 remains In progress. See
  `docs/training-provenance.md`.
  Follow-up verification on published commit `1b56e1d` passed Linux OOC
  (63 passed, no skips; all four LightGBM lifecycle cases ran) and Windows
  publication (38 passed). PostgreSQL 16 full pytest reported 741 passed,
  1 skipped, and 2 golden failures. The standard checks job had seven
  collection errors because FastAPI was not installed; local commit `93d7c94`
  adds the service extra but is not published. M6 browser #7 timed out waiting
  for the SSE reconnect header after API recreation. H3-E remains incomplete.
  H3-E9 confirmed that commits `93d7c94` and `a032265` are published on
  `verification/h3-e-final`; the remote branch matched `a032265` before local
  remediation. Hosted CI #31 on `a032265`
  ([run](https://github.com/sambaran01/Glassbox/actions/runs/39309393394))
  passed Linux OOC (including the four LightGBM lifecycle cases) and Windows
  artifact publication. PostgreSQL 16 and checks still failed only on the two
  EDA/profile golden tests; the `.[service]` install fix is confirmed because
  API tests collected and ran. The fixture mismatch is dependency-driven:
  current local NumPy/PyArrow are 2.5.3/25.0.1, while the hosted acceptance
  environment used 2.5.4/26.0.0; generated Parquet hashes and generated values
  therefore differed. Local CI constraints now pin the fixture baseline without
  changing the golden files.
  M6 browser #7
  ([run](https://github.com/sambaran01/Glassbox/actions/runs/39299055394))
  received queued/running SSE snapshots, then a terminal `FAILED` event before
  any reconnect request. The terminal event closes the client stream, making
  the old reconnect assertion race with training. The browser regression now
  holds the job queued while recreating the API and checks the exact event ID
  on the next request before resuming the worker.
  M5 clean-machine run #12
  ([run](https://github.com/sambaran01/Glassbox/actions/runs/39299055644))
  still fails T2 prediction replay: metrics match exactly, but float32 `score`
  values differ by up to `1.1920928955078125e-7` across Linux runner kernels
  despite matching package versions. CI now prints the verifier summary and
  JSON report on failure. Its strict comparison policy remains unchanged, so
  this T2 blocker still needs a resolution and fresh hosted verification.
  Local EDA/profile golden tests, M5 acceptance contracts, and prediction
  comparison tests passed. Frontend tests (53), lint, typecheck, production
  build, Ruff, format, and core/engine mypy passed. The Windows API unit test
  could not start its Proactor event loop because sandboxed socket-pair setup
  stalled; hosted run #31 covered those API tests. The local fast-unit run then
  stopped at `test_run_orchestration_writes_expected_json` because Windows
  performance counters are disabled (`PdhAddEnglishCounterW failed`), after 47
  tests passed and 18 slow tests were deselected. H3-E remains incomplete and
  F1 has not started.

- Leakage & Shortcut Detection Stage L3-A (2026-10-17): the existing durable
  worker now accepts a validated `leakage_scan` job for a registered project
  dataset. A watched subprocess rechecks dataset and optional plan identities,
  invokes L2, and atomically publishes job-scoped scan, provenance, and
  checksum manifest files. Publication is retry-safe and verification rejects
  tampering. Focused SQLite queue/subprocess tests passed. At L3-A no
  authenticated split or execution facts were bound; H3-D adds an optional
  verified training-job binding, while scans without it keep those checks
  unsupported. L3-B/C/D acceptance is documented above; hosted CI remains
  pending.

- Leakage & Shortcut Detection Stage L3-C (2026-10-17): made the existing
  `ProjectPlanHead` the explicit current-plan pointer without adding a second
  plan registry. New project routes list and validate plans, select by
  optimistic identity, submit durable scans, return only verified findings and
  coverage, preview actual exclusion diffs, append four distinct Ledger
  decisions, retrieve pending revisions, and queue the existing approval job.
  The integrated workspace shows real job status, evidence, limitations,
  explicit predictor choices, plan diff, approval state, and review history.
  SQLite API-to-worker correction/approval tests and an isolated PostgreSQL
  queue version passed. Frontend component, typecheck, lint, and build passed.
  L3-D Playwright, responsive screenshots, and resource measurements passed;
  see `docs/leakage-engine.md` for the exact evidence and limitations.

- H3 provenance contract (2026-10-17): audited the generated in-memory and
  out-of-core execution paths and added strict version-1 execution manifest,
  split-artifact reference, and pipeline-event contracts. The documented row
  identity is the physical row ordinal in the immutable registered Parquet
  dataset, bound to dataset/schema fingerprints; assignments use a compact
  one-byte-per-source-row format that distinguishes filtered, train,
  train-not-fitted, validation, test, and omitted rows. Checksum verification
  is explicitly anchored to the controlled runner's durable successful job
  record, since package hashes alone do not prove claims. Focused contract and
  corruption tests pass (now 5). H3-B subsequently added actual split capture;
  H3-C and H3-D later added execution events and verified leakage-job
  consumption, with their current acceptance and remaining limits recorded
  below.

- H3-B split capture (2026-10-17): generated in-memory training writes a
  one-byte-per-registered-Parquet-row assignment artifact, including rows
  filtered by target validity, each actual partition, and train rows not used
  by a bounded sample. The coordinator recomputes and compares the split
  identity and assignment checksum against its own split result before
  packaging. Out-of-core training records the same assignments from the split
  object used to create verified train/validation/test shards, after final test
  evaluation opens the test lockbox. This covers generated in-memory/sampled
  and supported out-of-core executions; it does not retrofit historical
  packages. The existing worker now records a verified package-manifest SHA-256
  and job identity in successful training results as an external trust anchor.
  Plan-aware in-memory, temporal/group split, and SGD out-of-core artifact and
  replay tests pass. H3-C emits run-bound split, preprocessing fit,
  transformation, model fit, and validation events from the generated runtime
  and out-of-core fitting functions. The coordinator validates sequence and
  provenance bindings before packaging; the worker rejects packages that do
  not match the approved plan, registered dataset, and durable job. In-memory
  and SGD out-of-core replay tests pass, along with artifact tamper tests.

- H3-D provenance integration (2026-10-18): the leakage API lists successful
  runs for the exact selected plan and binds a selected durable training job
  to a new scan only after verifying package, split, and event evidence. The
  scanner child re-verifies those bindings, streams mmap-backed assignments
  into contamination analysis, and supplies a distinct verified runtime-event
  adapter to the pipeline audit. Actual generated training followed by a
  durable leakage scan passed in SQLite and PostgreSQL on a 120-row synthetic
  classification fixture; the scanner found cross-partition feature-vector
  duplicates with conflicting labels and passed the train-only pipeline audit.
  The real Bike Sharing Playwright flow passed against current Compose source
  and PostgreSQL metadata: 17,379/17,379 `cnt = casual + registered` rows,
  approved correction, unchanged base plan, Ledger persistence after refresh,
  and screenshots at 375/768/1280/1536px. No training run was selected in that
  browser scan, so its split and pipeline checks remained unsupported. The
  full Python suite passed 692 with 25 skips and 2 warnings. A reproducible
  provenance-primitive benchmark now covers 100K/1M/2M assignment artifact
  operations. Paired generated-training capture-on/off measurements are
  recorded in `docs/audits/` and described in `docs/training-provenance.md`.
  H3 remains incomplete pending full 2M split-bound scanner coverage, final
  regression/browser verification,
  and hosted CI; historical packages remain unchanged and unsupported without
  original evidence.

- Leakage & Shortcut Detection Stage L2 (2026-10-17): added a read-only,
  versioned Parquet scanner with bounded deterministic arithmetic discovery,
  full-file identity verification, disk-backed cross-partition byte equality,
  advisory proxy/identifier/temporal checks, parsed temporal split overlap,
  and a caller-supplied pipeline record adapter. The real Bike Sharing hour
  source produced confirmed `cnt = casual + registered` evidence on all
  17,379 eligible rows; an excluded-predictor rerun emitted no active
  reconstruction finding. Synthetic 100K/1M/2M scans and measured peak RSS
  are in `docs/leakage-engine.md`. Focused adversarial tests and existing
  contamination/plan/IR/diagnostic regressions passed. L2 is analysis-only:
  persisted split and execution evidence must be authenticated by L3; no
  queue, API, Ledger, plan revision, UI, or artifact publication was changed.
  M6 remains In progress.

- Leakage & Model Failure Lab Stage L1 (2026-10-17): audited existing EDA
  leakage screening, predictor overlap audit, immutable plan approval,
  generated diagnostics, queue, API, and workspace. Added additive versioned
  contracts for leakage findings, scan limits, failure analysis limits, and
  partition-scoped diagnostic provenance; see ADR-0013 and the staged design.
  Focused tests (6), Ruff, and strict mypy passed. This stage adds no detector,
  job, API, prediction index, or UI and makes no new scale claim. Next stages:
  L2 core detectors, L3 workflow, F1/F2 diagnostics, F3 UI, V acceptance.
  M6 remains In progress.

- Plan-aware training generation Stage C (2026-10-17): connected the approved
  IR to plan-aware-v2 generation for Dummy, Logistic, Random Forest,
  HistGradientBoosting, and LightGBM in-memory/sampled single-model runs.
  Source specialization removes unselected model/task branches, publishes the
  approved values in Python literals, and uses Ruff 0.16.10 to format the
  result. Out-of-core, successive-halving, plugins, and unvalidated models are
  explicitly tagged `legacy-v1`. Orchestration records `generator.json`, checks
  the exact script hash after monitored execution, and verifies package source
  byte identity; manifest v1 remains unchanged. Regression, binary, and
  multiclass Logistic scripts matched legacy metrics, split identity, and
  feature schema on fingerprinted deterministic Parquet fixtures; package
  integrity and raw-input prediction passed. The supported source matrix
  passed for all five built-ins. The approved out-of-core SGD compatibility
  workflow passed. The LightGBM Sequence lifecycle was attempted for binary
  and regression; both were rejected at planning because 1,275,093,184 bytes
  were required while the host exposed 865,693,696 and 882,450,432 bytes.
  Training did not start and resource admission was not changed. Full
  cross-product differential coverage, including sampled variation, remaining
  feature/cleaning operations, sufficient-memory LightGBM OOC, search, and
  plugin behavior, remains pending. No notebook, frontend, or historical
  artifact was changed. M6 remains In progress.

- Bike Sharing correctness and workspace review (2026-10-17): audited the live
  17,379-row Bike Sharing project and its persisted plans/jobs rather than
  assuming the screenshot's labels referred to one run. The current project
  target is `casual`; its new target-aware EDA correctly classifies it as
  regression and found `casual = cnt - registered` in all 17,379 compared
  rows. The finding is review-only and requires acknowledgement; nothing was
  automatically excluded or retrained. The historical successful classifier
  is a different run for `weekday`; its perfect scores are attributable to
  `dteday` encoding the weekday target and must not be read as casual results.
  Historical package and plan remain unchanged. The UI now separates current
  target evidence from historical run results, marks cleaning/evaluation only
  when their own persisted evidence exists, fixes histogram axis values, and
  uses independent 12-column primary/evidence stacks to prevent ledger text
  wrapping and bento holes. Real Chromium screenshots and layout checks passed
  at 375, 768, 1024, 1280, 1440, and 1536px in light mode plus desktop dark
  mode; no horizontal overflow, and the longest ledger summary stayed on one
  line. Frontend tests
  passed (47); focused leakage tests passed (17), Ruff and strict mypy passed.
  A tablet hash chip was moved to a bounded second row after the first browser
  measurement found a 15px page overflow at 768px. The same review fixed an
  older mobile flex-order rule that placed navigation below the sidebar footer.
  The drawer is now checked open/closed at 375px. The existing Playwright
  upload-to-generated-training smoke was rerun against the real local
  PostgreSQL/worker stack: its separate 120-row synthetic experiment succeeded
  (training job `0795a99941ce433fa8123fdab26c16d6`, 15.18 s, 501.9 MB sampled
  peak RSS). No Bike Sharing plan or model was changed or retrained.
  Project-open profiling found 16 API paths; target-aware gating removed
  historical diagnostics and a redundant package Ledger request, leaving 14
  distinct paths. Local API timings varied (about 0.5–1.55 s for remaining
  reports), so no response-time improvement is claimed.
  The original target-selection actor cannot be established from project
  metadata because it records the current value but not its edit history. No
  current-target Bike Sharing model was trained. M6 remains In progress.

- Plan generation flow (2026-10-17): the reported disabled button was gated
  because the existing Bike Sharing EDA report had no target analysis, while
  the selected target must match a successful EDA report containing both
  target and leakage analysis. Added an in-place **Run EDA for selected target**
  action with queue/failure state and job tracking. On the real PostgreSQL,
  worker, and browser stack, target-aware EDA for `cnt` completed on 17,379 Bike
  Sharing rows; after explicitly excluding flagged columns and acknowledging
  the review, plan generation returned a successful durable job and opened its
  review page. Frontend typecheck, lint, tests, and Compose production build
  passed. M6 remains In progress.

- Dataset target selector (2026-10-17): replaced free-text target entry on the
  dataset detail workflow with a dropdown populated from the registered
  processed schema and logical types. The dataset detail API returns the
  schema through bounded, symlink-safe inspection under `GLASSBOX_HOME`;
  unavailable/oversized schema is reported while non-targeted EDA remains
  available. Focused API tests passed (9), frontend tests passed (43), and
  TypeScript, ESLint, production build, Ruff, and strict mypy passed. Rebuilt
  the local Compose API/web services and confirmed in Chromium that all three
  registered columns appear and selecting the actual `target` enables
  target-aware EDA. M6 remains In progress.

- Screenshot-aligned project workstation (2026-10-17): refined the existing
  dataset-backed project route to follow the supplied ML workspace reference:
  compact brand/navigation, project breadcrumb and metadata, a seven-stage
  pipeline, dataset overview beside the Decision Ledger, tabbed persisted EDA,
  model comparison, ranked model, recorded findings, execution snapshot, and
  exact training/package artifacts. Histograms, frequencies, correlations,
  missing-value summaries, findings, run scores, and feature importance are
  rendered only when present in Glassbox records; an unprocessed workspace
  shows explicit empty states. Added regression assertions for the analysis
  tabs and recorded ranking. Frontend typecheck, lint, unit tests, and build
  passed. Rebuilt the local Compose web service without removing volumes and
  inspected the project route in Chromium; this registered dataset has no
  linked EDA report, so its actual screen correctly remains in the pre-EDA
  state. M6 remains In progress.

- Precision ML workspace implementation (2026-10-17): added migration-managed
  dataset-anchored Projects and thin API endpoints, then wired a responsive
  React project workspace, model registry, reports, settings, documentation,
  and recent-record search to existing Glassbox APIs. A local Compose rebuild
  completed and health checks passed after explicitly preserving
  `POSTGRES_PORT=15432`. Chromium rendered Overview in both themes and the
  dataset-backed workspace at 1024, 1280, 1440, and 1920 CSS pixels; mobile
  width 389 had no document overflow. The selected 17,379-row registered
  dataset had no linked EDA report, so the UI showed an explicit empty state
  instead of invented statistics. Frontend typecheck, ESLint, 43 Vitest tests,
  production build, zero-vulnerability npm audit, focused API tests (9), Ruff,
  and strict mypy passed. The Phase 4 Playwright smoke passed, and the real M6
  browser acceptance passed against PostgreSQL 16 and the separate worker,
  including API restart/SSE reconnect, integrity verification, raw prediction,
  invalid-schema failure, and queued cancellation. Its fixture was seed
  `137236721`, dataset `eff2c7c323cfb840fccf568b5fe7142957a0517069f18fc50e6d12be28eac115`,
  experiment `EXP-2026-00063`, and integrity-verified package manifest
  `d7dd1f13643716bbac8e38f8c7ab9a779751604612645a2d2f7632171224efcb`.
  The 513.01 kB minified shared JS chunk still triggers Vite's 500 kB advisory.
  Full pytest and full Compose volume recreation were not rerun in this UI task;
  the prior M6 acceptance evidence remains separately recorded below. Hosted
  PostgreSQL/browser CI is still pending. M6 remains In progress.

- Model diagnostics extension (2026-10-17): approved generated training now
  persists schema-v1, provenance-bound diagnostics and supported native feature
  importance into the package before manifest creation. Diagnostics include
  recorded split support, bounded deterministic training/plot samples,
  validation and post-selection test evidence, cautious generalization signals,
  confusion/residual views, and estimator history only when the actual fit
  provides it. Out-of-core sampled validation predictions are explicitly
  marked while standard full-partition metrics remain separate. A new
  experiment Diagnostics tab renders the manifest-verified report and optional
  full importance artifact. A fresh Iris CSV was run through Chromium, React,
  FastAPI, PostgreSQL 16, the separate worker, and generated training; the
  diagnostics tab rendered its manifest-verified report. Target-aware EDA
  flagged the numeric `target` alias and the approved plan explicitly excluded
  it. Test accuracy was 0.9333 and macro-F1 0.9327; native coefficient
  importance was available and Logistic iteration history was truthfully
  unavailable. The focused Python selection passed 67 tests, including the
  API-to-worker artifact checks. The M6 browser acceptance passed locally
  against PostgreSQL 16, including API restart/SSE reconnection, integrity
  verification, raw prediction, invalid-schema failure, cancellation, and
  container recreation with persistent volumes. A full Python suite completed
  with 605 passed, 14 skipped, and two host-memory admission failures; both
  exact failures passed in isolation when memory headroom was available. The
  unchanged admission checks failed closed during the full run. Hosted CI
  remains unverified. ADR-0011 records the scope. M6 remains In progress.

- M5 final acceptance: Hosted Ubuntu run 38878005806 tested commit `27be2eeec066b70523397048cd9baf6c9efd0a1a` on Ubuntu 24.04.5/Python 3.12.15. Both canonical and replay/plugin jobs passed, including corrected analyzer assertion. Canonical T2 executed generated `source/training.py` and compared all 1,200 validation rows with zero prediction and metric differences under frozen `rtol=1e-10`, `atol=1e-12`. The separately installed `glassbox-example-plugins` 0.1.0 trainer passed approved generated training, package publication, 6,000-row raw prediction, integrity, and T2 replay. The analyzer produced namespaced streaming output without target access. See `docs/audits/m5-final-acceptance.md` for run and artifact details.
- M5 Part 3: Versioned experiment presets and explicit portable pickle export are implemented. Preset provenance binds through the planner and approval; compatible sklearn pipelines and SGD artifacts use an external SHA-256 sidecar verified without deserialization. Classification, regression, and out-of-core SGD public workflows passed. Native LightGBM/XGBoost exports and unsupported transformations fail closed.
- M5 Part 2: Installed trainer/analyzer plugins use entry points and existing registries/schedulers. Metadata discovery is lazy; selected plugins run through approved generated training, resource admission, package verification, and namespaced EDA. The CPU in-memory example trainer is independently packaged; out-of-core plugins and plugin search remain unsupported.
- M5 Part 1: Public glassbox verify supports offline integrity and explicit T1/T2/T3. T2 replay uses approved generated source and exact registered dataset evidence. Moved out-of-core packages and search replay can report missing evidence according to existing constraints.
- M4: Done. The 2M-row Windows SGD acceptance and full-scale ordered-update in-memory comparison passed under the documented watchdog configuration; this does not establish 2M support for every backend.
- M2: Local functional requirements are verified. Cloud/host validation, Lending Club H3, and the 33-row lineage discrepancy remain open.
- M6 Phase 1: `JobQueue` protocol, durable SQLite job records, atomic exclusive claims, ownership-checked updates, 64 KiB capped JSON metadata, and cancellation/failure states are implemented. On Windows 11/Python 3.12, focused tests passed (16); final full pytest passed (568 passed, 5 skipped, 2 warnings in 1,049.65 seconds). An earlier run had two transient LightGBM OOC admission rejections; the final run passed without changing admission. Ruff, affected-module strict mypy, documentation links, and diff checks passed. No hosted Ubuntu run has exercised Phase 1. See [M6](docs/milestones/M6.md).
- M6 Phase 2 (implemented; local PostgreSQL acceptance passed, hosted acceptance pending): PostgreSQL JSONB queue/migrations, `SKIP LOCKED` claims, server-clock leases, ownership/idempotency/recovery rules, optional psycopg extra, allowlisted monitored worker workflows, and `jobs`/`worker` CLI commands are implemented. Local PostgreSQL 16 integration tests passed **9 tests**, including concurrent migrations/claims, ownership, leases/recovery, cancellation, rollback, idempotency, crash, and worker/API execution. The PostgreSQL 16 GitHub Actions workflow has not run because the M6 commits remain unpushed. Dataset metadata and artifacts still use `GLASSBOX_HOME`; multi-host storage/coordination is not claimed. See [M6](docs/milestones/M6.md) and [job execution](docs/jobs.md).

## M6 Phase 3 update (2026-10-16)

Phase 2 implementation is complete, but PostgreSQL acceptance remains pending:
the PostgreSQL workflow is local and unpushed, GitHub CLI is unavailable, and
no hosted run is available to inspect. No real PostgreSQL pass is claimed.

Phase 3 implements the optional FastAPI app factory over the existing queue,
job, dataset, and experiment/run routes, bounded CSV/Parquet upload that queues
ingestion, worker-backed plan generation/validation/approval, approved
training, verification and prediction, safe results, and latest-snapshot SSE.
Workers remain separately managed. The API defaults to localhost and has no
authentication; it is documented for trusted local/protected-network use.

Windows 11/Python 3.12 verification: **7 API unit tests passed**; public
HTTP-to-worker flow passed in **58.35 seconds**. Full pytest passed: **590
passed, 10 skipped, 2 warnings** in 1,225.83 seconds. PostgreSQL integration
suite: **7 skipped** because `GLASSBOX_TEST_POSTGRES_URL` is unavailable.
Ruff check/format, strict mypy on API, worker, and CLI modules, changed-doc
local links, and `git diff --check` passed. Hosted PostgreSQL acceptance remains
pending because the workflow changes are unpushed.
The Phase 4 React UI and Compose profiles are complete. Phase 5 has passed
locally; hosted acceptance remains pending.

- M6 Phase 4: React/TypeScript/Vite browser client, existing-API workflow screens, SSE status with reconnect and polling fallback, Playwright real-backend smoke, and pinned single-host Compose images/profiles are implemented. Phase 5 acceptance completed the real workflow through prediction, exercised failure/cancellation paths, and verified API/worker/database/web recreation with persistent named volumes. See the [M6 milestone record](docs/milestones/M6.md). Hosted PostgreSQL and browser acceptance workflows remain pending.
- M6 Phase 4 UI refinement (2026-10-16): standardized existing screens on Tailwind tokens and local shadcn-style components, with light/dark themes, a responsive collapsible sidebar, route breadcrumbs, compact data tables/tabs, expandable Decision Ledger evidence, plan approval review, and cancellation confirmation. No API contract or workflow execution changed. Refined desktop, dark, and mobile views were inspected with real Compose data.
- M6 Phase 5 (2026-10-16): independent browser acceptance passed locally against real Chromium, React, FastAPI, PostgreSQL 16, the separate worker, generated training, package integrity verification, and raw-input prediction. SSE recovered after an API restart; queued cancellation stayed cancelled; volume-preserving container recreation retained dataset, jobs, and artifacts. PostgreSQL integration passed 9 tests. Full Windows pytest was **584 passed, 14 skipped, 4 failed**; two resource-admission rejections and two host-load-sensitive tests are detailed in `docs/milestones/M6.md`, with focused follow-ups recorded there. No resource threshold was weakened. **M6 locally accepted — hosted CI pending.** M6 remains In progress until hosted PostgreSQL and browser workflows run.
- Result and artifact UX follow-up (2026-10-17): Chromium reproduced the original successful ingestion job `c13c064c893d4297aa13277cb482cf58` stuck on “Loading safe result summary…”. The typed result query was intentionally disabled for ingestion, remained pending with an idle fetch status, and the UI treated `isPending` alone as active loading. The page made no summary request. Successful jobs now fetch their durable job summary independently of typed ML reports, and distinguish fetch, error, unavailable, and empty states. The original job now shows its actual 150-row, 6-column registered dataset, bounded schema and ingestion telemetry, and a working **Open dataset** link across refresh. Job-scoped fixed-identifier artifact downloads are manifest checked; the exact executed `training.py` and package ZIP were downloaded in Chromium and checked against the package manifest. Historical Bike/Bank plans and ledger artifacts are discoverable, and all three tested packages show the integrity-versus-model-trust warning. The leakage-affected historical Bike package is retained and warned about; Glassbox still has no durable artifact invalidation/trust record. Full pytest passed **593, skipped 14**; local PostgreSQL integration passed **9**; the Playwright smoke and full browser acceptance passed against Compose/PostgreSQL with persistence recreation enabled. Frontend typecheck, ESLint, Vitest (24), build, npm audit, Ruff, format, strict mypy, and changed-doc link checks passed. Hosted PostgreSQL/browser CI remains pending, so M6 remains In Progress.
- UI evidence refinement (2026-10-17): added bundled Geist/Geist Mono typography, a restrained cobalt accent over warm neutral light/dark palettes, and a readable EDA report for persisted profiles, analyzer modes, column statistics, categorical frequencies, target/correlation evidence, findings, and expandable Decision Ledger entries. Experiment tabs now separate the frozen configuration from executed preprocessing metadata and show persisted provenance without inventing intermediate history. Training script and package downloads are visually primary, and finite recorded validation/test metrics are visible without opening the full JSON. The JSON preview uses a fixed artifact allowlist and 1 MiB preview limit; unknown nested EDA shapes stay available in a collapsed structured view. Real Compose screenshots were inspected at 375, 768, 1280, and 1536 CSS pixels in light mode and at mobile/desktop in dark mode; HTML/body width matched viewport and Chromium reported no page/console errors. Focused EDA, artifact API, and metric presentation tests added. The Phase 4 Playwright smoke and M6 full browser acceptance passed locally against real Compose after explicitly setting `POSTGRES_PORT=15432`; hosted CI remains pending. M6 remains In progress.

- Precision ML Workstation refinement (2026-10-17): replaced the Overview banner and four metric cards with an integrated count strip, made recent job activity the main table, and moved datasets and experiments into compact secondary lists. Real source filenames are preferred when stored upload metadata is available; hash-shaped fallback names no longer masquerade as filenames, and full dataset/job identities remain available. The shell now defaults to near-black cool neutrals, amber accent, Geist typography, and reduced chrome while retaining the light-theme toggle. Existing React/API state and workflow calls are unchanged. Reviewed the production Compose UI in Chromium at 1280, 1440, 1920, and 1024px for Overview, and at 1440px for Datasets, Experiments, Jobs, and Predictions; all had no page errors or viewport overflow. Frontend typecheck, ESLint, Vitest (**31 passed**), and production build passed. Screenshots are in the local Codex visualization output. M6 remains In Progress; hosted acceptance is unchanged.

## Done

- [x] Problem definition and scope ([docs/vision.md](docs/vision.md))
- [x] Requirements ([docs/requirements.md](docs/requirements.md))
- [x] Architecture and module layering ([docs/architecture.md](docs/architecture.md))
- [x] Design docs for engine, EDA, ledger, features, training, artifacts, reproducibility
- [x] ADRs 0001-0006
- [x] Repository skeleton and documentation set
- [x] M0: package/core foundations, DataEngine, deterministic generator, benchmark harness, validation, CI and measured results
- [x] M0 exit criterion: 2M-row `row_count_schema` at 3 GB took 1.568 seconds with 108.2 MB sampled peak RSS and 0.00 MB peak temp directory, measured on code commit `3d7db61702e115745ce2fd02235f2c08f106f1c8` with a clean working tree; results are committed in `aec8029`
- [x] M1 part 1: magic-byte validation, streaming CSV-to-Parquet conversion, type fallback decisions, source/schema/dataset hashes, atomic local registration, storage protocol, and `glassbox ingest`
- [x] M1 ingestion benchmarks: 100K-2M CSV ingestion and dataset hashing at 3 GB, 1 GB, and 0.5 GB; corrected results are in `benchmarks/results/latest.json` and [docs/benchmarks.md](docs/benchmarks.md)
- [x] M1 part 2: append-only Decision Ledger, in-memory and SQLite stores, metadata migrations, ingestion registration bridge, and dataset/ledger CLI commands
- [x] M1 part 3: batched ledger appends, typed batched profiler, profile-only cache, column classifier, classification ledger entries, and `glassbox profile`
- [x] M1 profiling benchmark: 100K-2M at 3 GB and 2 GB, three 2M runs per budget, cache-hit timing, and 2M ground-truth validation; results are in [docs/benchmarks.md](docs/benchmarks.md)
- [x] M1 part 4: problem type detection and ledgered metric/imbalance decisions; deterministic train/validation/test split core with one-use test lockbox; frozen linear/GBDT preprocessing specs, planner, train-fitted transformers, builder, projected feature loader, and `glassbox plan`
- [x] M1 part 5: frozen experiment specs, Dummy/Logistic/LightGBM trainers, evaluation and validation-only model comparison, experiment tracking tables, and models/experiments CLI
- [x] M1 part 6 implementation: portable generated training/preprocessing/evaluation/predict scripts, process-tree runner, one-time test evaluation, artifact manifest and `glassbox run` / `glassbox predict`
- [x] M1 generated-code checks: hostile feature names remain in JSON, generated training reruns with identical fixture metrics/predictions, package manifest verifies, and chunked package prediction works
- [x] M1 orchestration integration: all three generated trainers are exercised on a 20K generated dataset; a failed model still permits a dummy package
- [x] Logistic validation threshold tuning uses sorted cumulative counts rather than rescanning every prediction for every score candidate; a 200K-score regression test covers the scalable path
- [x] M1 exit criterion: 10 clean-tree 100K/1M/2M trials at 2/3 GB succeeded; at 2M, max process-tree RSS was 1,935.6 MB at 3 GB and 1,487.2 MB at 2 GB, below the 85% watchdog threshold. The 2M LightGBM package-source rerun matched validation metrics and the 1,000-row prediction sample exactly in 78.775 s; results were measured on clean commit `f5daa7b`.
- [x] M1 memory regression correction: bounded linear scaling and a recalibrated estimator passed all 36 trainer/size peak checks; all 12 clean-tree 100K-2M end-to-end runs completed without a watchdog kill.
- [x] Real-data hardening follow-up: trailing footer evidence/removal, per-column type fallback, null-token settings, source-hash fast re-ingest, lenient mode, date-string formats, safe bounded CLI output and cancellation handling.
- [x] Lending Club verification: 2,260,699 rows × 151 columns ingested in 58.360 s at 986.8 MB peak RSS; two terminal rows removed. Profile completed at configured 3 GB in 84.536 s (2,306.8 MB peak); full results are in [docs/benchmarks.md](docs/benchmarks.md).
- [x] M2 part 1 implementation: exact distribution/category engine methods, cost-model planner, cache-aware scheduler, numerical and categorical analyzers, ledger stages, and `glassbox eda`.
- [x] M2 part 1 benchmark: 36 clean-tree analyzer runs on commit `012ef500dd64e789abcbf1153a41541a58cd089e`; all 16 size/budget cost checks passed, peak RSS/budget was 0.169, and the 2M `eda_all` median was 5.755 s at 2 GB / 5.710 s at 3 GB. The 2M sampled-vs-exact maximum absolute error was 0.136903 (categorical entropy); median was 0.000147 over 1,536 comparisons.
- [x] H3 partial real-data verification: all 16 binary plans completed; eight original multi-model configurations were resource-skipped with measured host requirements; excluded 2 GB and no-exclusion 3 GB dummy-only runs completed with generated package prediction and exact source replay checks. See [the H3 audit](docs/audits/lending-club-model-runs.md).
- [x] M2 part 2 advanced analyzers: datetime, target, data quality, and bounded mixed-type association integrated with the existing planner, scheduler, cache, Ledger, DataEngine, and EDA CLI; synthetic reference, CLI, cache, resource, and regression coverage added.
- [x] M2 part 2 clean-tree benchmark: 60 cold/cache-hit analyzer invocations across 100K/1M/2M rows, 50 columns, and 2 GB/3 GB budgets succeeded on clean commit `208d47b`; max process-tree RSS was 362.6 MiB. Full matrix and estimates are in [docs/benchmarks.md](docs/benchmarks.md).
- [x] Lending Club bounded EDA follow-up: binary subset measured at 1,345,310 × 151 with exact `loan_status` counts and sampled `%b-%Y`, missingness, and association evidence. H3 model training was not run. The audit-home full Parquet has 2,260,701 rows versus the prior H4 fresh-ingest record of 2,260,668; this 33-row discrepancy remains unresolved.
- [x] Correlation pair accounting fix: a pair-cap regression exposed a negative reported evaluated-pair count; fixed and versioned advanced analyzer caches before the final benchmark run.
- [x] Final M2 Part 2 verification: 301 passed, 2 skipped in 350.40 s; Ruff check and format verification passed; strict mypy passed on 30 checked source files.
- [x] M2 part 3: review-only three-tier leakage analyzer, pattern/metadata prioritization, temporal and group split strategies, frozen generated training/evaluation integration, partition identity, CLI controls, and focused test coverage.
- [x] M2 part 3 clean-tree lightweight benchmark: 36 leakage/temporal/group operations at 10K/50K/100K and 2 GB/3 GB all succeeded on `cef661c71fc24435e503a2b51af74fd49483284`; max process-tree RSS was 245.5 MiB. Cold leakage analysis measured 0.778–1.511 s; temporal/group helper construction measured 0.003–0.093 s.
- [x] Bounded Lending Club leakage follow-up on clean `2795084e68a6a42bea1ab41a6ebd0a93e2ceb38d` used the existing 1,345,310-row binary subset and completed a 20,220-row sample screen in 0.997 s at 2 GB. Configured payment, hardship, settlement, identifier, and `issue_d` fields were prioritized; the profiler evidence records `%b-%Y` coverage 1.0 on a 10,000-value sample. No model training or test evaluation was run.
- [x] M2 part 3 leakage probe split-identity follow-up: cache-versioned analyzer v2 passed 12 clean-tree synthetic leakage runs on `57195ac4e13d515f45541fb38262bea784986ebc`; all succeeded, max process-tree RSS 245.0 MiB. The same version-2 Lending Club screen took 1.188 analyzer seconds at 20,220 sampled rows and recorded its deterministic split digest.
- [x] M2 part 3 final verification: 314 passed, 2 skipped in 391.92 s; Ruff check/format passed; strict mypy passed on 53 checked source files and the benchmark runner passed its strict targeted check. Generated temporal/group reruns retained identical validation metrics, partition digests, and package predictions on test-only fixture rows.
- [x] M2 part 4 local implementation: deterministic nested successive-halving search, resource eligibility, Random Forest and HistGradientBoosting trainers, validation/final one-use test bootstrap intervals, CLI controls and ledger/metadata evidence. Candidate fitting and the multi-round coordinator both execute generated scripts.
- [x] M2 part 4 clean-tree 10K/50K/100K benchmark on `ef5c75f24325357177fd738c750884e51661c2ae`: all six successive-halving runs (2 GB/3 GB at each size) succeeded. Peak RSS was 504.648–739.668 MiB; highest RSS/budget was 0.3612. Selected-model validation AP by size was 0.295661, 0.326378 and 0.333407. Full measurements and calibration caveat are in [docs/benchmarks.md](docs/benchmarks.md).
- [x] M2 Part 4 follow-up: the generated standalone `source/search.py` now coordinates and executes the complete successive-halving search and its one-use test evaluation. A 3K-row isolated package replay reproduced both rounds, candidate subset identities, validation/bootstrap results, winner, test metrics, and 100 held-out predictions exactly. Candidate timeout cleanup and failure-state fault injection are covered. Focused replay measurements and the dirty-tree provenance are in [docs/benchmarks.md](docs/benchmarks.md).
- [x] M2 Part 6 reviewable plan gate: versioned safe `plan.yaml` exports canonical `ExperimentConfig` candidates; typed overrides and approvals are Ledgered; shared settings update atomically across candidates; executable identity binds dataset/schema and candidate settings; `run --plan` is gated and executes those exact configs; package manifests and offline reports expose plan provenance. The 5K lifecycle and isolated training replay are tested.
- [x] M2 Part 7 reusable EDA presets: strict safe version-1 `quick`, `thorough` and custom YAML configs resolve through the existing EDA planner, keep explicit CLI overrides, and record stable identity/configuration in bundle metadata and the Ledger.
- [x] M2 Part 7 recovery follow-up: corrupted analyzer cache is Ledgered and recomputed; package publication is staged and renamed only after the manifest is complete; injected conversion interruption cleans staging without registration.
- [x] M2 Part 7 clean-tree reliability benchmark on `76e677f931dde3ed84a764ad8ca1fb447fd54271`: 5K standard approved EDA/report/train/replay plus separate two-round search completed in 33.8483411 s at 445.21484375 MiB process-tree peak RSS; replay metrics/predictions/partition identity and package manifest matched. Peak sampled temp use was 30,441 bytes. Details in [the audit](docs/audits/m2-reliability-audit.md).
- [x] M2 Part 6 benchmark on code commit `7abcbaeed1cbea66aa50d2bbd411a122db667ec5` (dirty docs tree): 5K × 3 plan generation 0.484793 s, validation 0.103037 s, approval 0.124890 s, canonicalization 0.000383 s, approved training 9.178773 s, isolated replay 2.695668 s; whole workflow 16.660677 s / 413.695 MiB. Replay validation metrics, predictions, and partition identity matched; manifest passed. See [docs/benchmarks.md](docs/benchmarks.md).
- [x] Final M2 Part 6 full test run after implementation changes: 368 passed, 2 skipped in 477.32 s; one existing scikit-learn single-label confusion-matrix warning. Ruff check/format and strict mypy passed on affected source modules.
- [x] Corrected memory-calibration interpretation for shared-hash Dummy worker measurements. Runner-shared hash checks are now labeled phase-mismatched; a same-rung 3K comparison measured a 16.05 MiB hash-phase difference plus remaining conservative featureless-preprocessing estimation. Safety gates are unchanged; large-row Dummy recalibration remains unverified.
- [x] Offline HTML reporting: reports render from saved AnalysisBundles, persisted experiment metadata, and package JSON; Decision Ledger entries are schema-validated and expandable; report content is escaped, deterministic, offline, and bounded. The 50/150/500-column synthetic benchmark and an existing generated-package smoke test are recorded in [docs/benchmarks.md](docs/benchmarks.md).
- [x] M2 Part 7.1: Windows OS-backed per-home CLI lock with PID/operation diagnostics, resource admission and persisted lifecycle events; generated training/search children inherit parent ownership without reacquiring. Ingest, dataset and package staging carry atomic ownership sidecars; startup recovery is boundary-checked, reparse-safe and preserves ambiguity. Package manifests are verified before publication. Fault tests cover contention, simultaneous starts, exception/forced-termination release and staging recovery.
- [x] M2 Part 7.1 clean-tree 5K workflow on `8e35d02b3b150408412927ab57dd5b59adcd80d2`: EDA, approved generated training, isolated replay and separate halving search completed in 37.7149666999976 s at 445.0859375 MiB peak process-tree RSS; stage recovery 0.02430669999739621 s; manifest/replay matched. Full pytest after implementation: 392 passed, 2 skipped.
- [x] M3 Part 1: added saved-EDA-evidence-only numeric, categorical, datetime, missingness and bounded interaction recommendations; leakage/exclusion propagation; strict versioned artifacts and Decision Ledger entries; `glassbox features discover`; deterministic 5K CLI coverage. No transforms are fitted or applied and no plan is changed.
- [x] M3 Part 1 clean-tree saved-evidence benchmark on `db7a1679db23d00b4094e7ca15e084ad88deeda7` (`dirty=false`): 10K rows at 50/150/500 evidence columns took 0.03170759999920847 / 0.11448830000153976 / 0.35946830000466434 s in discovery; peak process-tree RSS was 62.265625 / 77.18359375 / 88.7265625 MiB. Detailed outputs are in [docs/benchmarks.md](docs/benchmarks.md).
- [x] M3 Part 1 final verification after the last code/test change: 402 passed, 2 skipped in 479.58 s, with one existing scikit-learn single-label confusion-matrix warning; Ruff check/format and strict mypy on the feature package and changed CLI module passed.
- [x] M3 Part 2: strict transform specs, train-only fit and immutable transform, numeric/categorical/datetime/missingness operations, sparse one-hot/hashing, stable feature names/lineage, leakage/exclusion propagation, and integrity-checked JSON fitted state. `glassbox features transform` consumes explicit train/validation/optional-test Parquet partitions; generated M2 preprocessing is unchanged.
- [x] M3 Part 2 focused tests: 13 passed for train-only statistics, unseen values, deterministic hashing and datetime extraction, lineage, state tampering/replay, target/exclusion checks, missing-token collisions, immutable spec snapshot, dense/sparse one-hot, caps and CLI output.
- [x] M3 Part 2 final full pytest after the final source change: 415 passed, 2 skipped in 482.25 s; one existing scikit-learn single-label confusion-matrix warning. Ruff check and format passed; strict mypy passed on the affected features package, CLI module and benchmark runner.
- [x] M3 Part 2 clean-tree benchmark on commit `8d3a090d214a6146cbcc297e8082d09844fe72c1` (`dirty=false`): 7,500-row fixture at 2 GB, one thread; fit 0.0180050 s, three-partition transform 0.0357916 s, restore/replay 0.0070746 s, peak RSS 104,493,056 B, estimated pipeline peak 1,556,208 B, 138 output features, sparse output, 60,394-byte state; restored validation output matched including NaNs. Details in [docs/benchmarks.md](docs/benchmarks.md).
- [x] M3 Part 3 advisory feature selection: strict versioned selection configuration/artifact; train-only constant, near-constant and binary-prevalence review; bounded Pearson redundancy; seeded mutual information, classification F-score/chi-square and regression F-regression; opt-in fitted-estimator permutation diagnostics; lineage/leakage/exclusion enforcement; Decision Ledger evidence; `glassbox features select` reads only an explicit training partition. Results remain advisory and do not edit plans or generated code.
- [x] M3 Part 3 final verification: full repository pytest passed (423 passed, 2 skipped, 1 existing scikit-learn single-label confusion-matrix warning) in 480.65 s. `ruff check .` passed; `ruff format --check .` confirmed 226 files formatted; strict mypy passed on the features package, CLI module and benchmark script (9 source files).
- [x] M3 Part 3 clean-tree benchmark on `73189efefd0ebe10c14f8cafec14daeacfe0f6ee` (`dirty=false`): 7,500 rows, fixed 5,250/1,125/1,125 train/validation/test partition, seed 913, 2 GB/1 thread. Selection used only the 5,250 training rows and took 0.6817304 s; repeat took 0.6422415 s with identical artifact identity. Output width 47, 1,000 pairs evaluated, 1 redundancy group, 43 retain and 4 review/remove recommendations, 60,199-byte artifact; restore/hash validation passed. The 1,125 test rows were partitioned but never read. Process-tree peak RSS 184,131,584 B (9,183,232 B over baseline) versus 3,026,096 B estimated selection peak. See [docs/benchmarks.md](docs/benchmarks.md).
- [x] M3 Part 4: strict approval-bound feature config, generated standard training and candidate/rung execution, exact explicit output selection (Mode A), packaged JSON fitted state/lineage, raw-input inference, resource estimates, Decision Ledger evidence, offline report section, and isolated standard/search replay. Training-only selection policy Mode B is deferred.
- [x] M3 Part 4 approved 5K-row workflow: approved plan, two-round successive halving, different training-subset and fitted-state identities by rung, raw-input package prediction, manifest, training/search replay, and report verification. Recorded measurements are in [docs/benchmarks.md](docs/benchmarks.md#m3-part-4--approved-feature-integration); local check was run on a dirty development tree.
- [x] M3 Part 5 approved cleaning: versioned strict cleaning config participates in approval identity; train-only imputation and explicit invalid/infinity/bounds rules run inside generated training/search scripts; frozen JSON state and lineage are packaged and applied to raw prediction inputs. Rows are preserved; deduplication is unsupported.
- [x] M3 Part 5 package export and utility comparison: `glassbox features export` writes dense batched Parquet or capped assembled sparse CSR NPZ with integrity manifest; `glassbox features evaluate` runs baseline and approved engineered generated scripts on the same dataset/split/model, validation-only, with failures/resources recorded in the Ledger. Reports accept matching integrity-checked export and utility evidence.
- [x] M3 Part 5 clean-tree workflow on `db9ae466bbe3c52df36326cb5839200792b8c5b0` (`dirty=false`): 5,000-row Windows 11 / Python 3.12.10 fixture, 2 GB/one thread. Lifecycle test 44.9999061 s; outer process-tree 50.3975157 s and 488,996,864 B peak RSS. Baseline and engineered Logistic arms shared a 3,000/1,000 train/validation partition and both had ROC-AUC 0.8632310763187475. Full measurements are in [docs/benchmarks.md](docs/benchmarks.md#m3-part-5--cleaning-export-and-utility).
- [x] M3 Part 5 final full pytest after source changes: 437 passed, 2 skipped, one existing scikit-learn single-label confusion-matrix warning in 543.42 s. Ruff check and format passed; strict mypy passed on 21 affected source files.
- [x] M3 recommendation review/import: `glassbox features recommendations list` validates and explains importability; `import` requires selected IDs, creates a separate pending plan, verifies recommendation/EDA/dataset/schema identities, records Ledger provenance, and preserves the source plan. Explicit approval is required before generated training/search can execute imported transforms. The public CLI lifecycle verifies package lineage/manifest, raw prediction and generated replay.
- [x] M3 local acceptance closure: see [final acceptance audit](docs/audits/m3-final-acceptance.md). M3 is Done within locally verified Windows fixtures. Mode B, automatic deduplication, full-record test overlap auditing and sparse streaming export remain deferred or unsupported; M2 cloud/Linux/H3/data-lineage items remain open.
- [x] M3 final verification after the last source change: 462 passed, 2 skipped, 2 sklearn fixture warnings in 559.73 s; `ruff check .` passed; `ruff format --check .` confirmed 239 files formatted; strict mypy passed on seven affected source files. The Windows cross-process coordinator race had a transient `PermissionError` replacing diagnostic owner metadata; a bounded retry plus regression test now passes, and 30 focused simultaneous-start runs passed.
- [x] M4 Part 1: versioned `BatchSource` over verified Parquet shard collections; bounded Arrow shard writing for full registered datasets or caller-supplied existing split row indices; stable source-row ordering, manifest hashes, no-overwrite atomic sibling publication, and existing coordinator-based abandoned-stage recovery. CLI shards/verifies full registered datasets (`all`); split membership must be supplied through the Python API because Glassbox does not persist reusable split indices for the CLI.
- [x] M4 Part 1 verification: 470 passed, 2 skipped, 2 warnings in 573.80 s after the final source change; `ruff check .`, `ruff format --check .`, strict mypy on affected `core`, `engine`, `ingest`, `orchestration`, and artifact-generator modules passed. Focused BatchSource, split-membership, CLI, corruption, resource-cap, staging-recovery, and generated-script portability tests passed. Clean-tree Windows 11 10K benchmark on `c7e39992ba3e7c6e2e1c6265c1f779bfb47adbd2` (`dirty=false`) measured 104.09 MiB process-tree RSS; full details and caveats are in [docs/benchmarks.md](docs/benchmarks.md#m4-part-1-bounded-shards-and-batchsource).
- [x] M4 Part 2: approved plan selects binary incremental `SGDClassifier` or `SGDRegressor`; generated `training.py` consumes verified training/validation `BatchSource`s, fits streaming mean imputation/standard scaling/missingness state only on training, performs deterministic ordered multi-epoch `partial_fit`, batches validation predictions, and packages frozen preprocessing state for raw-input inference. Unsupported preprocessing, multiclass, and M3 feature/cleaning operations reject rather than silently falling back.
- [x] M4 Part 2 final full-suite verification after all source changes: 483 passed, 2 skipped, 2 existing scikit-learn warnings in 578.52 s. `ruff check .`, `ruff format --check .`, and strict mypy on 16 affected source modules passed; focused OOC/plan/comparison integration coverage passed. Clean-tree Windows 11/Python 3.12.10 10K benchmark on `ea48864cede2a0cec696a9f68cd385e4f8384d03` (`dirty=false`), 2 GB/one thread: outer wall 30.12 s, peak RSS 428.31 MiB. Ordered `partial_fit` reference coefficient, prediction, and metric differences were zero. See [the benchmark record](docs/benchmarks.md#m4-part-2-incremental-sgd).
- [x] M4 Part 3: explicit approved `OUT_OF_CORE` LightGBM binary/regression plans use LightGBM 4.7.0's public `Sequence` interface over verified train/validation shards. A bounded deterministic row-group index/cache feeds numeric/boolean projections; train-only mean/scale/missingness state, exact admitted validation metrics, package inference, and isolated generated replay are integrated. Unsupported categorical/datetime/M3 transforms, multiclass, and unsupported params reject; no in-memory fallback is allowed.
- [x] M4 Part 3 final full-suite verification: 489 passed, 2 skipped, 2 existing warnings in 615.32 s. Ruff check/format and strict mypy on 10 affected source modules passed. The run initially found an SGD import-scope regression; it was fixed before this passing run.
- [x] M4 Part 3 clean-tree Windows 11/Python 3.12.10/LightGBM 4.7.0 benchmark on `90fa9b55df1a31fc30defaff4fe3745122df5e98` (`dirty=false`): separate 10K binary and regression CLI workflows, 2 GB and one thread. Both used 6K train / 2K validation rows; process-tree outer wall 31.55 s and sampled peak RSS 441.00 MiB. The original 1,720.82 MiB working-set value was a sum of per-process lifetime peaks, not a concurrent measurement; see the corrected Part 5 rerun. In-memory reference predictions differed by 0.0 under predeclared `rtol=1e-8, atol=1e-8`; package manifests and isolated replay state identities verified. See [the benchmark record](docs/benchmarks.md#m4-part-3-lightgbm-sequence-2026-10-14).
- [x] M4 Part 4 implementation: optional XGBoost 3.1.1 uses public `DataIter`/`ExtMemQuantileDMatrix` with CPU `hist` over verified training shards. Explicit approved binary-classification/regression generated plans execute training and batched validation, training-only incremental numeric preprocessing, isolated temporary cache directories, conservative memory/scratch-disk admission, UBJ packaging, raw-input inference, and isolated generated replay. Categorical/datetime/M3 preprocessing, multiclass, GPU, custom objectives, and automatic trainer substitution are rejected. External memory does not guarantee bounded native RAM.
- [x] M4 Part 4: clean-tree XGBoost 3.1.1 external-memory benchmark on `c385f0e5953fca0e74491b47bf04d8dd7aa45d5a` (`dirty=false`): 10K binary/regression public CLI workflows, 2 GB, one thread; outer wall 32.687 s, sampled process-tree RSS 448.67 MiB, observed run cache 81,904 / 81,888 bytes (both cleaned), and exact in-memory-reference predictions. The original 1,738.61 MiB working-set value was a sum of individual process lifetime peaks, not a concurrent measurement. See the corrected Part 5 rerun and full-suite results in [benchmark evidence](docs/benchmarks.md#m4-part-5-memory-accounting-and-lifecycle-admission).
- [x] M4 Part 5: corrected sampled concurrent RSS/working-set accounting, per-process lifetime peak reporting, and host available-memory sampling; fixed watchdog traversal so previously observed child processes remain monitored after their parent exits. Added a test-only admission precondition for generated native lifecycle tests; production admission and watchdog limits are unchanged. Full pytest: 495 passed, 2 skipped in 672.52 s. Ruff check/format and strict mypy on changed modules passed. Clean-tree 10K Windows reruns at `77ec0a5a279786ce7e3b8cc19ddf0d697bc5ec2b` (`dirty=false`) measured 441.94 MiB LightGBM and 445.41 MiB XGBoost sampled process-tree RSS and working set. Linux/POSIX runtime verification remains pending. See [M4 Part 5 evidence](docs/benchmarks.md#corrected-clean-tree-backend-measurements).
- [x] M4 Part 6: registered trainer capabilities define mode eligibility. New plans request `auto`, `in_memory`, or `out_of_core`; estimates, configured limits, planning-time RAM/scratch snapshots, alternatives, assumptions, and frozen resolution are recorded in the Ledger and approval-bound plan. Generated execution uses only the approved resolution and may fail runtime admission without switching. `--out-of-core` remains compatible; legacy plans without a mode decision preserve prior identity and behavior. See [ADR-0009](docs/adr/0009-approval-bound-training-mode-planning.md).
- [x] M4 Part 6 verification: full pytest **508 passed, 2 skipped, 2 warnings in 734.74 s**; Ruff check/format passed; strict mypy passed on 14 affected modules. Focused mode/schema/generated-path tests: 48 passed in 75.30 s. Clean-tree 5K planner snapshots on `ad5ab3f8b200b8a12b30a0f4480896d027c74046` resolved Logistic auto to in-memory (376,700,354-byte estimate, 0.272 s plan) and SGD auto to out-of-core (335,715,392-byte estimate, 0.231 s plan), at 2 GiB/one thread. A 10K generated mode lifecycle test (auto in-memory Logistic/LightGBM and auto OOC SGD) took 38.20 s outer wall / 428.70 MiB sampled process-tree RSS; the clean 10K SGD package/replay benchmark on that commit took 35.14 s / 425.63 MiB. See [Part 6 evidence](docs/benchmarks.md#m4-part-6-resource-aware-mode-planning).
- [x] M4 Part 7 implementation and verification: fixed approval-bound model/task search spaces integrate the existing successive-halving scheduler for explicit OOC SGD, LightGBM, and XGBoost. Sequential generated candidate/rung processes use fresh train-only preprocessing/model state, verified train/validation source identities, per-rung estimates/admission, isolated XGBoost caches, deferred test evaluation, and runtime enforcement of approved memory/thread/time limits. Candidate caps are four and rung caps eight; promotions retrain from scratch. Six public approved CLI workflows (binary/regression × backend), reference comparisons, raw-input prediction, isolated replay, and resource failure/watchdog tests pass. Full pytest: **525 passed, 2 skipped, 2 warnings in 979.42 s**; Ruff check and format passed; strict mypy passed on eight affected source modules. Clean-tree 5K Windows benchmark passed for all three backends; see [benchmark evidence](docs/benchmarks.md#m4-part-7--clean-tree-out-of-core-search-2026-10-15).

## In progress

- [x] M6 Phase 1: local durable job queue seam and lifecycle.
- [x] M6 Phase 2 implementation and local PostgreSQL 16 acceptance (9 integration tests); hosted workflow pending.
- [x] M6 Phase 3: optional FastAPI service and durable snapshot SSE; local Windows HTTP-to-worker acceptance passed.
- [x] M6 Phase 4 implementation: React browser workspace and Docker Compose local deployment.
- [x] M6 Phase 5 local acceptance: browser workflow, package integrity, prediction, PostgreSQL, cancellation, and restart persistence passed locally. Hosted CI remains pending; M6 stays In progress.
- [x] Real-world dataset validation on Windows 11/Python 3.12: all 12 discovered tabular inputs received an explicit disposition; 10 trainable variants completed actual approved worker training, package integrity verification, and raw-input prediction. A browser retest exposed unsafe targetless plan generation; the UI now requires target-aware EDA and records explicit user exclusions in frozen plans. Corrected Bike day regression and Bank full binary/medium-size plans completed training through Chromium; Wine Red previously completed browser verification and prediction. Dataset inventory, metrics, resource observations, limitations, and six fixed defects are recorded in [the campaign report](docs/benchmarks/real-world-datasets.md).
- [!] Earlier full pytest for the real-data follow-up: **594 passed, 12 skipped, 1 failed** in 1,192.92 s. One LightGBM binary approved out-of-core admission check observed 1,267,806,208 bytes versus the unchanged 1,275,081,088-byte requirement and failed closed. The exact test passed in isolation in 45.67 s when 2.05 GiB was available. No admission thresholds were weakened; see the later diagnostics follow-up below for the latest full-suite result.
- [x] Workflow-fix verification: focused API tests **8 passed**, frontend typecheck/lint/unit tests (**19 passed**), production build, and `npm audit` (0 vulnerabilities) passed. The Phase 4 smoke and M6 Playwright acceptance passed against actual Chromium, React, FastAPI, PostgreSQL 16, and the separate worker; the acceptance recreated services while retaining volumes. Corrected Bike day and Bank full target-aware browser plans completed approved generated training. No hosted workflow was run.

- M2 remains in progress for cloud/host pressure at scale, Lending Club H3, and the 33-row lineage discrepancy. POSIX coordinator tests are included in the user-reported M4 Ubuntu job; its run metadata was unavailable for independent inspection. See [M2 reliability audit](docs/audits/m2-reliability-audit.md).

### M4 implementation status

The roadmap defines **M4 Out-of-core training** as: “Scope: shard writer,
`BatchSource`, LightGBM `Sequence`, XGBoost external memory, SGD models,
batched evaluation, planner mode selection. Exit criterion: a 2M-row run
completes under a tight memory cap with metrics within tolerance of the
in-memory run.” Existing DataEngine/Parquet, resource-budget, planner,
generated-training, and reproducibility components are foundations, not proof
of the M4 exit criterion. Parts 1–6 implement verified Parquet shards/
`BatchSource`, generated incremental SGD, LightGBM Sequence, XGBoost
external-memory training, corrected sampled process-tree diagnostics, and
approval-bound mode selection. Native
Dataset/bin/histogram storage can still be substantial; estimates are not hard
bounds. M4 Part 8 then measured the exact 2M-row Windows OOC SGD workflow and
its full-scale in-memory ordered-update reference; coefficients, predictions,
probabilities, and metrics met frozen tolerances. The measured RSS and complete
acceptance evidence are in [the final audit](docs/audits/m4-final-acceptance.md)
and [benchmarks](docs/benchmarks.md).
The user reports that the Ubuntu Linux/POSIX integration job passed;
run-specific SHA and JUnit results could not be independently inspected. M4 is
**Done** for its documented exit criterion. The 2M claim applies to this SGD
configuration only; no 2M LightGBM/XGBoost claim is made. The watchdog is not
an OS-enforced hard cap, and sampled RSS may miss short-lived peaks.

## Deferred and unresolved backlog

1. **M2 data lineage:** resolve the 33-row Lending Club discrepancy
   (2,260,701 versus 2,260,668) without rewriting source evidence.
2. **M2 cloud/host validation:** host pressure at scale, cloud-scale 1M+
   workloads, and the Lending Club H3 Logistic/LightGBM matrix. POSIX
   coordinator behavior is covered by the user-reported M4 CI job; its run
   metadata was not independently verified.
3. **M3 follow-up backlog (not M3 closure blockers):** dataset-wide duplicate detection,
   row deduplication, full-record test overlap, sparse streaming export,
   disk-full and exhaustive publication-boundary recovery. Mode B remains
   deferred as allowed in the Part 4 scope.

## Decisions made

| ADR | Decision |
|---|---|
| [0001](docs/adr/0001-duckdb-parquet-engine.md) | DuckDB + Parquet + PyArrow as the data engine |
| [0002](docs/adr/0002-layered-library-first.md) | Library + CLI first; API, UI, cloud later |
| [0003](docs/adr/0003-generate-then-execute.md) | Generated `training.py` is the executed experiment |
| [0004](docs/adr/0004-sqlite-first-metadata.md) | SQLite first, PostgreSQL later, behind `MetadataStore` |
| [0005](docs/adr/0005-training-modes-and-out-of-core.md) | In-memory, sampled and out-of-core training modes |
| [0006](docs/adr/0006-venv-and-requirements-txt.md) | `venv` + `requirements.txt` for dependency management |
| [0007](docs/adr/0007-leakage-screening-and-target-aware-splits.md) | Review-only bounded leakage tiers; explicit temporal/group split semantics; combined constraint rejected |
| [0008](docs/adr/0008-xgboost-external-memory.md) | Explicit generated XGBoost external-memory training with XGBoost 3.1.1 |
| M0 audit | DuckDB `approx_count_distinct` had 6.9574% median and 33.8569% maximum relative error on this data; use exact counts for decisions. Approximate counts for float columns may be used as a screening signal only. |
| M1 ingestion | `source_filename` is escaped metadata only; storage paths use the dataset hash. Named conversion conflicts retry only that column as VARCHAR; whole-file `all_varchar` is a warning-level last resort. Fast re-ingest keys source SHA-256 plus footer/null/lenient/version options. |
| M2 part 1 cost model | Numerical estimate is 0.6 s + 0.137 s per million row-columns; categorical estimate is 0.11 s + 0.045 s per million row-columns, calibrated on local 100K–2M synthetic data. See docs/benchmarks.md for measured validation. |
| M1 memory calibration | DuckDB's `memory_limit` is `memory_gb * Settings.duckdb_memory_fraction`; the fraction is configurable from 0.3 to 0.9 and defaults to 0.7. The supported `ResourceBudget` minimum is 2 GB: 1 GB failed the all-scenario/RSS criterion; at 2 GB and 0.7 all four measured scenarios succeeded without spills and stayed below 0.85 RSS/budget. |
| M1 metadata | SQLite migrations are packaged with the metadata module and applied on store open. Ingestion runs use the minimal generic `runs` table; experiment-specific tables are deferred. |
| M1 profiling | Integer/string/boolean/date/timestamp cardinalities are exact; float/decimal approximate counts are marked and excluded from decisions. Classifier overrides are ledgered as appended overrides. |
| M1 experiments | LightGBM uses validation data for early stopping with patience 50; class weights remain unset to preserve observed class prevalence. Validation metrics alone choose a model; ties resolve by model name. Current scikit-learn retains float32 LogisticRegression coefficients; calibrated estimates reserve solver workspace. |
| M1 artifacts | Validation F1 threshold selection sorts the validation scores once and uses cumulative positive counts, preserving the highest-threshold tie break in O(n log n) instead of evaluating every threshold against all rows. |
| M1 generated execution | `training.py` is the only production training path; all selected models use the same deterministic nested train sample and full validation set. `evaluation.py --final` claims a one-use marker before reading test rows. |
| M2 approved plans | Executable identity hashes schema version, registered dataset/schema fingerprints and all candidate `ExperimentConfig` fields. Approval is an integrity binding, not an authenticated signature. `run --plan` is gated; legacy `run DATASET --target ...` remains intentionally ungated. |
| M1 modeling | Problem, split and preprocessing choices are frozen JSON-safe specs; learned transformer state is fitted on train only. The calibrated process peak estimate is checked against 70% of budget; out-of-core behavior is deferred to M4. The dummy estimate includes the source hash scan. |
| Preprocessing calibration | Linear quantile fitting uses a deterministic 100,000-row training subsample and at most 1,000 quantiles; other numeric-like columns use train-fitted standard scaling. Transforms use float32 batches with sparse CSR one-hot when wide. The process-tree estimator passed the 1.0-1.6x range at 100K, 500K, 1M and 2M for dummy, logistic and LightGBM (36 recorded model/trial checks). The planner caps estimates at 70% of budget and selects a nested sample with a 50,000-row minimum. |
| Profiler performance audit | High-cardinality validation compares exact cardinalities with the uniform occupancy expectation `levels * (1 - exp(-nonnull_rows / levels))` at 10% tolerance; approximate sketches are not suitable for that validation at small row counts. Approximate profile counts are clamped to non-null rows but remain marked approximate. |
| Profiler performance audit | Reuse one deterministic Arrow sample for sampled mode shares, cache classifier evidence and identifier-excluded duplicates by the full relevant inputs, and skip the full-row duplicate scan when an exact unique column proves there are no full-row duplicates. Golden fixtures change only with explained profiling behavior changes. |

## Open questions

- The profile schema currently exposes 1% and 99% quantiles; numerical histograms use those available bounds rather than 0.5% and 99.5%. Extend the profile quantile set in a later schema change if the tighter histogram range is required.

- Lending Club's mid-file padded summaries are not removed by auto footer detection, per its trailing-only contract; should M2 ingestion offer a user-reviewed malformed/domain-summary row analyzer?
- How should sampled CSV inference widen columns that are null in the initial sample but numeric later? Current full-file DuckDB oracle found twelve secondary-applicant columns of this kind; whole-file `sample_size=-1` costs about 1,941 MB peak RSS.
- Current `glassbox profile` default budget (2 GB) cannot complete the 2.26M-row Lending Club profile. A configured 3 GB run succeeds at about 2.31 GB RSS. Decide later whether profiling commands should expose an explicit budget option or choose a safe dataset-aware default.

- Lending Club model validation with `issue_d` was not run. M2 Part 3 now supports chronological splits and profiler evidence identifies `%b-%Y`, but temporal ordering alone does not prove that each predictor was available at loan issue; H3 model training remains resource-blocked.
- Portable subprocess controls enforce timeout and sampled process-tree RSS only. Network isolation and OS-specific rlimits/job objects are not implemented in M1.

- Generator metadata roles `leaky` and `temporal_leaky` are compared to BOOLEAN and DATETIME respectively because the generator's metadata describes their leakage purpose while the current classifier only assigns underlying column types; the target maps to TARGET.
- Profile cache filenames use the first 20 hex characters of validated profiler/config hashes to keep paths usable on Windows; full hash inputs still determine the cache key material.
- `glassbox plan` retains the M1 `spec.json` preview; `--output-yaml` additionally exports a pending review plan. Executable edits require revalidation and explicit reapproval. The approval hash is not a digital signature or proof of approver identity.
- The approval guarantee applies only to `glassbox run --plan`; legacy runs without a plan remain ungated for backwards compatibility.
- Combined temporal and group splitting is explicitly unsupported because no bounded assignment guarantees both constraints. Group splitting does not guarantee class stratification; temporal splitting rejects missing or invalid timestamps instead of falling back.

- License (Apache-2.0)?
- Minimum Python version is Python >=3.11 as requested; maintain Python 3.11 compatibility.
- Trainer/experiment benchmark wall time is the fit operation after profile/classify/plan/split setup; measured subprocess peak RSS includes setup. 2M runs use three repetitions and report median operation time and maximum process-tree RSS.
- ResourceBudget uses finite `memory_gb >= 2.0` and positive finite `time_minutes`, and an integer `threads >= 1`; watchdog memory threshold is returned in GB as 85% of the configured memory.
- Deterministic sampling uses DuckDB `file_row_number` (available in the installed DuckDB 1.5.6); results are tied to Parquet row order and are not invariant to rewriting rows in a different order.
- Generator duplicates copy all feature values and missingness but assign a new `customer_id`, reconciling duplicate feature rows with the required unique identifier.
- The generator keeps all 44 required special columns when `--cols` is smaller than 44; requested and effective counts are both written to the metadata sidecar.
- The final benchmark run used the checked-in `data/synth_2m.parquet`; process-tree RSS was sampled every 50 ms with the Windows peak-working-set cross-check. Its JSON records code commit `3d7db61702e115745ce2fd02235f2c08f106f1c8` and a clean working tree.
- DuckDB approximate distinct counts differed from exact counts by more than 2% on 32/50 columns; median relative error was 6.9574%, maximum 33.8569%, and `customer_id` was underestimated by 6.6537%. Exact all-column counts took 5.404 s / 825.8 MB at 3 GB and 5.237 s / 675.7 MB at 1 GB. The sidecar contains no true distinct-count fields.
- Fresh-process baseline RSS for import + engine setup + a 10-row count was 105.566-107.234 MB across three runs (median 105.707 MB). DuckDB `memory_limit` bounds DuckDB buffers, not process RSS. The M1 watchdog kills at 85% of the budget, so DuckDB is configured to 70% of the budget after calibration. The supported minimum is now 2 GB.
- Historical M1 ingestion runs at 0.5 GB peaked at 733.0 MB RSS for 2M-row CSV ingestion and 635.0 MB for dataset hashing. Those earlier measurements used a 60% DuckDB cap and pre-buffered dataset hashing; they are not supported-budget guarantees.
- `exact_duplicates` spilled 154.03 MB at 1 GB and 438.81-498.56 MB at 0.5/0.25 GB; its 1 GB run peaked at 1,027.97 MB RSS, slightly above the configured DuckDB limit. It failed with typed `MEMORY_LIMIT` at 0.1 GB after writing temp files. `exact_distinct_all` spilled twice and failed once at 0.5 GB, then failed in every trial at 0.25/0.1 GB.
- Corrected correlation validation found 30 undefined pairs, all involving `constant_value`; there were no unexpected NaNs or symmetry/range failures. The seven additional values flagged by the earlier strict range check are diagonal self-correlations for `normal_03`, `normal_05`, `normal_09`, `normal_15`, `support_tickets`, `zero_inflated_count`, and `filler_numeric_01`, each `1.0000000000000002`; the 2.22e-16 overshoot is within the corrected 1e-9 tolerance.
- Which real dataset will be used for the demo besides synthetic data? YES
- Primary development OS (affects path handling and subprocess limits; `resource` limits are Unix-only)? WINDOWS 11
- Will the React UI be needed for the portfolio, or is CLI + HTML report enough? REACT UI NEEDED
- CSV ingestion assumes comma-delimited records and a header row. DuckDB uses a 100,000-row inference sample; malformed rows fail with DuckDB's diagnostic unless explicit `lenient=True` is used.
- `schema_hash` uses ordered Arrow logical types and field nullability. `dataset_hash` feeds fixed 65,536-row Arrow IPC column batches into SHA-256 across Parquet row-group boundaries; CSV and Parquet identities differ when CSV inference changes a logical dtype.
- CSV conversion is a write operation beyond the read-only `DataEngine` protocol, exposed on `DuckDBEngine`; the protocol remains read-only.
- SQLite does not preserve timezone offsets in `DateTime` values; ledger reads interpret stored timestamp values as UTC. All writer timestamps are normalized to UTC before insertion.
- Ingestion registration uses the escaped `source_filename` as `datasets.name` because the current ingest report has no separate display-name field. The SQLite `runs` table stays generic/minimal until experiment-specific metadata is implemented.
- Dataset hashing must construct `ParquetFile(pre_buffer=False)`: PyArrow's default pre-buffering accumulated source column buffers across a file (2M/4M end RSS 638.7/804.1 MB). The bounded reader retains the same hash with end RSS 221.5/216.7 MB and Arrow pool high-water mark 102.7 MB; Arrow allocated bytes at completion are zero.
- Calibration: no tested fraction (0.5, 0.6, 0.7) met the all-scenario success/no-spill and <=0.85 RSS/budget criterion at 1 GB. At 0.5, exact distinct and duplicate scans spilled; at 0.6 exact distinct failed typed; at 0.7 exact duplicates spilled and peaked at 870.7 MB (0.8503 ratio). At 2 GB with 0.7 all four measured scenarios succeeded without spills; max peak RSS was 984.3 MB (0.481 ratio). Calibration values and clean-tree provenance are in [docs/benchmarks.md](docs/benchmarks.md).

## Known risks

- H3 verification on this host completed all 16 binary plans, but the eight original multi-model runs had only 1,919.4–2,250.6 MiB available versus 2,439.6–4,590.0 MiB required. An early dummy probe was stopped when host available RAM fell below 256 MiB. No new Logistic/LightGBM leakage comparison or learning curve is supported by this evidence.
- M2 Part 3 leakage findings are review signals, not proof or automatic exclusions. The local screen is capped at 30 candidate features, 20,000 sampled rows, and 20 probes; broader or scale claims require a focused audit and deferred cloud measurement. It has not produced Lending Club validation-vs-test model comparisons.
- Temporal/group construction passed deterministic fixture replay, but local performance evidence stops at 100K rows. The split helpers are not planner-managed analyzers and the combined temporal-plus-group constraint is explicitly unsupported; group splitting does not preserve class proportions by guarantee.
- The registered H3 full multiclass dataset has 2,260,701 rows, while the separate H4 fresh ingest has 2,260,668. Resolve that lineage before retrying the full multiclass case. A real-data dummy package previously ignored its tuned threshold at prediction; commit `a413b43` fixed and verified this, but earlier generated packages require regeneration.

- Lending Club ingest now meets the measured 90 s / 1.5 GB target at 2 GB configured memory on this host, but the real-file harness records DuckDB spilling 808.5 MiB to temporary storage. The full-file schema oracle reports one explained type difference: `id` is `VARCHAR` in DuckDB's `sample_size=-1` inference because it sees sparse summary rows and `BIGINT` in Glassbox after their removal. See `docs/audits/lending-club-audit.md`.

- H3 clean-tree Lending Club matrix: commit `2ceb32e1958e6fddb36eea0db22b1ef5fc6975e` remained clean across 24 independently gated plan/run operations. Every operation reached 20 RAM checks and skipped before launching Glassbox; available RAM at skip ranged from 1.726 to 2.105 GiB, below the 2 GB operation requirement of 3.363 GiB. The later M2 Part 3 EDA screen does not change this status: no H3 model metrics, packages, or learning-curve evidence were produced. See [docs/audits/lending-club-model-runs.md](docs/audits/lending-club-model-runs.md), the [bounded leakage follow-up](docs/audits/lending-club-audit.md#m2-part-3-configured-leakage-screen), and ignored results under `benchmarks/results/audit/`.
- Historical real-data hardening findings: LC-01 was fixed for null/whitespace target handling; LC-06 improved warmed profile/classification cache hits; LC-09 added safe, lineage-preserving derive. Round-3 generated classification now encodes string labels for LightGBM, but the H3 clean-tree matrix did not launch, so fresh real-data trainer compatibility remains unverified.
- Historical H2 Lending Club metrics remain useful context only: the no-exclusion 2 GB attempt reported Logistic validation AP 0.999485, while an excluded 2 GB Dummy/Logistic run used 218,034 rows and reported validation/test AP 0.395149 / 0.400200. H2 LightGBM string-label failures predate Round-3 label encoding. These values are not H3 results; the fresh H3 matrix skipped every command at RAM preflight, so no H3 leakage effect or model comparison exists.
- The corrected real-data loader normalizes string boolean values such as `Y/N`; before this fix the generated linear/GDBT loaders failed on `debt_settlement_flag` (`ValueError: could not convert string to float: 'N'` / `TypeError: Need to pass bool-like values`). Regression coverage exists in the portable preprocessing tests.
- `glassbox derive` is streaming and filters/projections are safely bound, but its current user filter grammar intentionally supports only comparisons, membership and null checks; arbitrary expressions and row-wise transformations remain unsupported.
- Historical H2 package prediction created adjacent Python bytecode; Round-3 manifest verification now ignores only `__pycache__` and `*.pyc`. Fresh H3 package prediction and manifest verification did not run because the matrix produced no package.
- Real-data audit follow-up: LC-03 per-column fallback, LC-05 terminal encoding, LC-07 trailing footer handling, LC-10 bounded output, and the date-string portion of LC-04 are implemented. LC-08 is improved versus the audit measurement (58.360 s / 986.8 MB versus 64.34 s / 1,254.9 MB), but CSV conversion remains a substantial cost. Numeric-looking semantic strings such as `term` and `emp_length` are intentionally not cast in this task.
- The classifier still assigns `next_pymnt_d` to NEAR_CONSTANT before DATETIME even though `%b-%Y` parses at 100%; evidence retains the detected date format.
- The default 2 GB profile budget fails with typed `MEMORY_LIMIT` on the 2,260,699-row/151-column Lending Club dataset during the duplicate scan. Setting `GLASSBOX_MEMORY_GB=3` succeeds at about 2.31 GB RSS, within the 3 GB watchdog threshold.
- The Lending Club full-file schema oracle now agrees on 150 of 151 columns. The remaining `id` difference is explained by the source's sparse summary records; Glassbox removes these before typing. The exact measured comparison is in `docs/audits/lending-club-audit.md`.
- The input includes two additional padded policy-total rows around lines 421,097-421,098. They are outside the trailing block and remain in the ingested file by design; the end-only footer detector must not remove middle records.

- The generated-code runner enforces timeout and sampled process-tree RSS but does not enforce network isolation or OS-specific resource limits.
- M2 Part 7.1 exercised Windows per-home locking and conservative stage recovery. POSIX lock behavior and real host-pressure behavior remain cloud/Linux verification; locks on network filesystems are not claimed.

- The latest memory model is calibrated on the synthetic workload and this Windows/Python/library environment. It is not a guarantee for different dtypes, encoders, sklearn versions or datasets; keep watching measured process-tree peaks as workloads change.
- Dummy memory estimates remain deliberately conservative: on the recorded 3K replay they were 359.16–363.54 MiB versus worker peaks of 171.13–188.30 MiB. The generic featureless preprocessing baseline and the once-per-search hash phase are now separately visible in reports. Do not lower the 70% planner or 85% watchdog from this small fixture; collect comparable worker measurements at larger sizes first.

- Exact duplicate scans and exact string/integer cardinalities remain major profile costs when no complete unique column proves that full-row duplicates are zero; the 2M identifier-excluded duplicate count still requires an exact scan.
- The profiler performance audit found approximate high-cardinality estimates are the source of the old 20K validator warning. At 20K rows, `email_domain_id` had 1,008 nulls, 18,992 non-null values, 15,729 exact distinct values (0.828191 unique ratio); `merchant_id` had 2,049 nulls, 17,951 non-null values, 15,003 exact distinct values (0.835775). Uniform occupancy expectations were 15,801.46 and 15,081.98. At 2M rows, both exact counts were 50,000. The generator is uniform and unchanged; validation now checks exact counts with the occupancy formula and 10% tolerance.
- The classifier correctly does not call `email_domain_id` or `merchant_id` identifiers at 20K: the exact non-null unique ratios (0.828191 and 0.835775) are below the configured 0.99 identifier threshold. Their identifier-like names alone are insufficient.
- `approx_count_distinct` can overestimate beyond the non-null row count; profile counts are now clamped while retaining `distinct_is_exact=false`.
- Profile timing records include sampled in-process RSS. The exact identifier-excluded duplicate aggregation is still the largest remaining RSS stage; profile/cache code keeps no per-row result lists on the optimized path.
- Clean-tree profiling took 34.206 s median at 2M/3 GB and 31.872 s at 2M/2 GB; stage timings show identifier-excluded duplicate aggregation peaked at 1,056.5 MB. RSS remained near the old ~1.06 GB 2M level after optimizations because that exact DuckDB aggregate dominates; this is below the 2 GB nominal budget's 85% watchdog threshold (1,054.5/2,048 = 0.515), and is within the 3 GB budget. At 1M/2 GB, maximum RSS was 648.0 MB versus the prior 707.5 MB result. PyArrow retained zero allocated bytes at process end with a 16.3 MB pool high-water mark; RSS start/end at 2M was about 73/170 MB, so Python-held Arrow data does not explain the ~1.06 GB stage peak.

- Out-of-core training (M4) is the highest-effort item; keep it behind the `BatchSource` interface.
- Subprocess memory limits differ on Windows; plan a watchdog (psutil) fallback.
- Reproducibility is tiered (T1/T2/T3); never claim bit-exact results across machines.
- `approx_count_distinct` is inaccurate on this synthetic dataset (median relative error 6.9574%, maximum 33.8569%). The profiler must use exact counts for decisions; approximate float cardinalities are acceptable only as a screening signal.
- The M0 correlation audit passed after excluding the 30 undefined values involving the constant column; no unexpected undefined pairs, diagonal failures, or symmetry failures remained.
- Lending Club real-data audit (2026-10-09): ingestion accepted two padded funding-summary footer rows and fell back all 151 columns to VARCHAR; profile/classify peaked around 1.7 GB and the default Windows console encoding caused a UnicodeEncodeError until PYTHONUTF8 was enabled.
- A direct `glassbox profile` capture against the Lending Club binary derivative did not produce output before the observation window ended; at the last live check the output file was empty and available RAM had fallen below 2 GiB. The bounded leakage analyzer completed separately using existing profile evidence; retry a standalone full profile only with monitored host headroom.
- The binary Lending Club runs at 2 GB and 3 GB could not find an eligible trainer for even the 50,000-row minimum after excluding identified payment, servicing, hardship and settlement fields; no model metrics/artifact were produced. This dataset remains unsupported by the current all-in-memory plan path.
- Manual 200K association screen found strong post-outcome signals (`next_pymnt_d` NMI 0.7826, `out_prncp` stump accuracy lift 0.3880) and a 38.4% shared missingness pattern in later-vintage bureau fields. The numeric stump screen is in-sample and is evidence for leakage review, not an unbiased predictive metric.
- The real-data audit’s projected leakage scan took 102.96 s and peaked at 3,725.0 MB RSS even though it projected one column at a time; the process-level memory cost of repeated DuckDB scans / Windows runtime remains high and should be measured before scaling this audit method further.
- H3 clean-tree model verification is incomplete: the matrix recorded 24 independent preflights, each waited 20 checks, and all skipped before launch because available RAM ranged from 1.726 to 2.105 GiB. Do not treat historical H2 metrics as H3 measurements.
- The local M2 Part 4 synthetic search benchmark succeeded at 10K–100K, but it is not large-data or real Lending Club verification. Search orchestration currently coordinates separate generated candidate/rung scripts; a single portable artifact replay of the full coordinator remains outstanding. The dummy memory estimate exceeded measured worker RSS beyond benchmark calibration tolerance because it includes hash-scan costs already avoided by shared runner hash verification.
- M3 Part 4 integration is measured only on a 5K-row synthetic Windows run. Mode A explicit selection is supported; learned Mode B selection is deferred. Transform output sizing is conservative and not a memory guarantee; legacy preprocessor lineage is recorded at output-group granularity. No Lending Club feature-engineering run or large/wide workload was performed.
- Fresh label-encoded 3-model Lending Club runs, leakage artifacts, package verification, and real-file analyzer cost-model validation still require an adequately resourced measurement. Existing source-level fixes and historical audits do not establish those fresh results.

## Round-3 implementation notes

- Generated classification code now encodes labels using the ordered class list stored in `config.json`; predictions and class probabilities are mapped back to original labels. Hostile labels remain JSON data, never Python source.
- CSV conversion now uses DuckDB typed-read rejection to identify sparse interior summary records, validates sparse shape before removal, and promotes VARCHAR columns only when every non-null value satisfies the strict numeric grammar. Fixture coverage includes interior summaries, sparse numerics, leading-zero codes and a string target.
- Wide duplicate counts use dual salted 64-bit hashes; narrow tables and explicit exact requests retain exact grouping. Sampled category entropy uses Miller-Madow correction and is labeled approximate.
- The runner verifies dataset identity once before training scripts and exposes that state in run metadata. Generated subprocesses use `-B` and `PYTHONDONTWRITEBYTECODE`; manifest verification ignores only Python bytecode/cache artifacts.
- These code changes are not yet accompanied by round-3 Lending Club timings, run metrics or real-file EDA measurements; prior audit data remain historical.
- Round-3 measurements are now available for a fresh local ingest, profile and full/binary EDA, but they were taken with a dirty worktree before the follow-up batching/cost-model commit. Ingest was 184.35 s / 1,911.2 MB for 2,260,668 rows; full profile was 71.35 s / 910.7 MB; full EDA was 21.11 s / 318.9 MB and binary EDA 60.68 s / 743.7 MB. The original CSV has 33 sparse summary records meeting the configured removal rule, so it does not produce the task's expected 2,260,697 row count.
- Round-3 training matrix remains unmeasured: available RAM did not provide safe headroom for the requested 2–4 GB process budgets. Do not treat historical H2 results as round-3 evidence.
- Fresh full profile/EDA measurement is not clean-tree evidence and did not meet the profile targets (60 s and 1.2 GB); EDA numerical analysis takes 16.23 s on the full schema. Ingestion target (<90 s and <1.5 GB) was also missed.
- Sampled process-tree RSS can exceed DuckDB's `memory_limit` and the nominal ResourceBudget because the DuckDB limit covers its buffers, not the full Python/Arrow process. The 0.5 GB ingestion/hash results above are a concrete example.
- Preprocessing benchmark stage runs currently include unmeasured profile/classify/plan setup in the subprocess RSS peak; operation wall times and in-process stage RSS are reported separately. Do not interpret process-level peak RSS as the isolated stage peak.
- The 1 GB calibration failed the no-spill and <=0.85 RSS/budget criterion at fractions 0.5, 0.6, and 0.7; the supported minimum was raised to 2 GB, where fraction 0.7 passed all four scenarios without spilling.
- The corrected clean-tree matrix on `6088b3dd479bcd8bf4aa549e33085b6c04059c86` completed all 12 runs. Maximum whole-run RSS was 1,928.2 MB at 3 GB (0.628 ratio) and 1,528.1 MB at 2 GB (0.746); no trial crossed 85%, no logistic job was killed, and maximum observed watchdog overshoot was 0 MB. All 36 estimate/peak comparisons were within 1.0-1.6x.
- `approx_count_distinct` expected range for high-cardinality columns uses the generator's documented 50,000 levels and intended null rate; the metadata sidecar records role/null rate but not the cardinality count.
- M3 Part 3 has only a clean 7,500-row synthetic measurement. Pearson redundancy is capped/sampled, and sparse mixed mutual-information inputs use a capped dense view. Neither these estimates nor the 2 GB fixture calibrate large/wide datasets; no Lending Club feature-selection run was performed.

## Benchmarks

M0-M1 results are carried forward in [docs/benchmarks.md](docs/benchmarks.md). The corrected matrix is in [benchmarks/results/latest.json](benchmarks/results/latest.json), measured on clean code commit `6088b3dd479bcd8bf4aa549e33085b6c04059c86`. All 12 trials succeeded. At 2M, the shared train sample was 956,569 rows at 3 GB and 563,508 at 2 GB; Logistic validation AP was 0.334728 and 0.334677, converged in 28 and 27 iterations. A 2M generated-source replay matched validation metrics exactly in 36.624 s; prediction equality was not measured for this task.

## How to update this file

Move finished items to **Done**, refresh **Next up**, record new decisions with an ADR link, add open questions, and bump **Last updated**.

## Latest F1-C acceptance recovery (2026-10-20)

F1-C is **complete locally** on the existing feature branch. The real SQLite
API/worker integration passed binary, multiclass, regression, and a 4,000-row
deliberately underperforming binary dataset. The latter's independent held-out
`40 <= signal < 50` check measured 47/86 errors (54.65%) versus 0/714 outside;
F1-B found a nearby 43/80 error cohort versus 4/720 in its complement. Cached
Chromium loaded the persisted report through the actual Uvicorn API for all
four scenarios, exercised the cohort-to-row path where failures existed, and
passed four viewport checks with no browser errors. The target feature was
rejected server-side; an unknown experiment could not use a valid training-job
ID. The application does not implement user/tenant authentication.

Validation: 786 unit tests passed, 9 skipped, 2 warnings (15m 15s); 43 focused
Failure Lab/API tests passed; generated API integration passed 3 original task
variants, a post-isolation binary rerun, and the underperforming case. Frontend
56 Vitest tests, Playwright report-rendering tests for all three task types,
lint, typecheck, and production build passed. Ruff, formatting, and mypy passed.
Detailed IDs, hashes, run measurements, screenshot paths, and exact commands
are in [`docs/testing.md`](docs/testing.md); small-fixture measurements are in
[`docs/benchmarks.md`](docs/benchmarks.md).

PostgreSQL 16, Docker/WSL, hosted F1 workflows, and multi-user authorization
were not verified. The existing H3-E M6 browser `TRAINER_ERROR` and missing
hosted acceptance remain release blockers. No F1-D work had started at this
F1-C checkpoint; see the newer F1-D record below for current worktree status.

## F1-D implementation checkpoint (2026-10-21)

F1-D is **locally complete**. The version-1 comparison engine
verifies F1-A packages before admission, binds reports to both complete run and
artifact identities, aligns only by stable evaluation-row identity, and
separates paired, aggregate-only, incompatible, and unsupported outcomes.
Different approved plans and generated sources are permitted and disclosed.
Classification transitions and per-class metrics, regression loss deltas,
paired uncertainty, bounded F1-B segment comparison, canonical report hashes,
atomic report/row-index publication, durable SQLite jobs, idempotent API
submission, verified reads, and the React Compare Models view are implemented.
The selected run pair and comparison ID persist in the URL. The browser
acceptance found and fixed provenance-hash and tablet-width overflow; table
panes now stay within the page width.

Real paired acceptance is currently binary only: two separate generated
LogisticRegression jobs, 800 exact shared validation rows, identical fitted
model and prediction bytes, 94.125% accuracy each, zero delta, 753 both-correct,
47 both-incorrect, and zero discordant pairs (McNemar undefined). One shared
F1-B exploratory segment had support 80, 53.75% errors in both runs, and no
paired improvements. The actual SQLite worker report hash is
`72a672b3fb2f153ee458498d554a5c60eaaf7bda49bd3cd5c1ff080581d3e090` and its
alignment hash is `e84ef6ec7661a4c1e4d21ae66e1004b5814419c0e1fc41d2da4ad01f1f0f1231`.
Real generated multiclass and regression *pairs* and a 20,000-row paired
comparison benchmark have not been run; individual F1-A task evidence and
synthetic unit tests do not satisfy those checks.

The local SQLite API accepted concurrent same-key requests as one comparison
job, the worker succeeded, result/row/segment reads verified, and report reads
did not add training jobs or alter either F1-A package. A current-source
follow-up verified the global successful-run list, separate per-run evidence
resolution, persisted report, and 25-row explorer through Uvicorn/Vite/system
Chrome. Job `7dc0f44d071644ad820a91f76a527ca9` produced a verified compatible
paired report for 800 rows with hash
`2be18f70a73a2fded89ee8e53820adf6a5d4519b63df6e8dc73dd43f28cf26e6` and
alignment hash `e84ef6ec7661a4c1e4d21ae66e1004b5814419c0e1fc41d2da4ad01f1f0f1231`.
The selector's two real jobs are both in `EXP-2026-00001`; cross-experiment
payload binding is unit/API tested, but no actual compatible cross-experiment
pair has run. Chrome 155.0.8059.85 passed 375/768/1280/1536px viewport checks
after responsive transitions settled, with no page/document overflow, console
errors, page errors, or unexpected failed requests. Current-source screenshots
and raw results are under
`.f1d-validation-20261020/cross-browser-20261021/`; the earlier segment-flow
screenshots remain under
`.f1d-validation-20261020/browser-f1d-acceptance-final3-20261021/`.

A current-source Chrome flow also submitted a durable comparison, waited for
worker completion, inspected segment-filtered rows, and refreshed the report at
375/768/1280/1536 px. Job `88e6597d244a4aa78826cf3bf4f90e16` succeeded with
report hash `72a672b3fb2f153ee458498d554a5c60eaaf7bda49bd3cd5c1ff080581d3e090`;
no training jobs were added, no viewport overflow occurred, and there were no
console/page errors or failed requests. See the current-source submission
record in `docs/testing.md`.

Focused validation: 35 Python tests passed; Ruff, formatting, and mypy passed;
61 frontend tests, lint, typecheck, and production build passed. The broader
`tests/unit` run stalled for over two minutes at the Windows API health/readiness
fixture without a test result and was interrupted; it is not counted as passing.
The first
800-row comparison worker reported 3.836s and 192.836 MiB sampled peak RSS;
the current-source follow-up worker reported 4.718s and 190.266 MiB. These
small-fixture values do not establish scale. The latest report and row-index
sizes were 108,873 and 656,863 bytes. Five current-source API reads took 0.950s
combined; page selection, report rendering, and four screenshots took 7.225s.
PostgreSQL 16 and hosted CI were not run. Real compatible multiclass and
regression pairs and a meaningful-size paired comparison remain unverified,
as does an actual cross-experiment pair; therefore F1-D is **INCOMPLETE**.
F1-E has not started. The F1-D7 resource preflight found 674,070,528 bytes
available, below the unchanged training precondition and configured 2 GiB
budget; no additional training was started. A read-only independent check of
job `88e6597d244a4aa78826cf3bf4f90e16` confirmed its report digest and matched
the 800-row accuracy, confusion, and transition totals. This is still only the
byte-identical binary control.
The host's default sandbox denies loopback socket access with WinError 10013;
the live browser acceptance succeeded with local-only elevated loopback access.
H3-E M6 `TRAINER_ERROR` remains an independent release blocker. No commit,
push, merge, staging, or branch change was made.

2026-10-21 recovery follow-up: available memory was 424,923,136 bytes, below
the unchanged generated-training prerequisite. A focused comparison/API pytest
attempt produced no result for 30 seconds and reduced available memory to
32,329,728 bytes; only that test process was interrupted. Docker could not
connect to the Desktop Linux engine, WSL returned `E_ACCESSDENIED`, and no
PostgreSQL connection was configured. A read-only saved-manifest inventory
found no qualifying compatible pair with different prediction artifacts. The
test attempt is recorded as interrupted in `docs/testing.md`.

2026-10-21 retry: Windows reported 994,603,008 bytes free of 8,301,043,712,
below the unchanged 1,342,177,280-byte generated-training prerequisite. The
local PostgreSQL port accepts connections, but `psql -w` cannot authenticate
without a configured password; server version and database access were not
verified. Docker Desktop's Linux engine remains unavailable and its WSL
distribution is stopped. Using the repository `.venv`,
`tests/unit/test_model_comparison.py` passed (15 tests) and
`tests/unit/test_model_comparison_api.py` passed (2 tests); targeted Ruff and
format checks passed. An initial invocation through global Python failed
collection because that interpreter did not have the package installed; this
was an environment invocation error, not a test failure. The unit-test runs
did not establish any new real-model acceptance. Free memory fell below the
training prerequisite after test execution, so no training, 20K comparison,
PostgreSQL workflow, or browser workflow was attempted. F1-D remains
**INCOMPLETE**; no source behavior or resource guard changed, and no Git
metadata operation was performed.
Two later idle samples fluctuated from a marginal 1,351,639,040 bytes free
(only 9,461,760 bytes above the prerequisite) to 706,318,336 bytes 15 seconds
later. No generated-training command was started during this transient window.

### F1-D generated varied-model acceptance update (2026-10-21, Linux)

The previous resource blocker was specific to the Windows environment. On the
Linux cloud runner, actual generated LogisticRegression and RandomForest
packages were trained from separate approved plans and experiments for
binary, multiclass, and regression tasks. The comparison engine verified the
F1-A artifacts and produced exact paired reports for all three, including a
20,000-row binary comparison. Binary accuracy was 0.64125 versus 0.91175;
multiclass accuracy was 0.90625 versus 0.85417 (96 rows; McNemar p=0.22656);
regression MAE was 1.73401 versus 1.92266 (96 rows; candidate worse), with 46
improved and 50 regressed rows. Detailed provenance, uncertainties, timing,
RSS, and report hashes are in `docs/testing.md` and `docs/benchmarks.md`.

Focused tests now include a parameterized generated-training comparison
integration test for binary, multiclass, and regression. Its first run exposed
an invalid test expectation that hashed the digest field into itself; after
switching to the report's canonical integrity verifier, all three generated
training cases passed (109.28 seconds). Two
POSIX atomic publication paths were also fixed to remove temporary source
files after hard-link publication; unit tests cover the cleanup. F1-D remains
incomplete because the varied pairs have not been run through durable API and
browser acceptance. PostgreSQL 16 and hosted CI remain release gates and were
not run. The generated run artifacts remain in the external onboarding
workspace, not the repository checkout. No F1-A/B/C regression was observed
in the focused comparison checks. F1-E has not started.

### F1-D8 live varied-model acceptance update (2026-10-21, Linux)

Closed the varied-model API/worker and browser acceptance gap using genuine
LogisticRegression and RandomForest models. Saved evidence was reused to
reproduce the same approved plan/model setup; because the saved packages did
not bind to durable training jobs, the six models were trained through the
SQLite API worker. The three comparison jobs succeeded, and their API reports
matched independent engine runs on the API-owned evidence. Binary (20,000
rows) accuracy was 64.125% versus 91.175%; the independent transition
reconciliation is `(6,177 candidate-only correct - 767 baseline-only correct)
/ 20,000 = 27.05 percentage points`. Multiclass (96 rows) accuracy was
90.625% versus 85.4167%; regression MAE was 1.734009 versus 1.922660, with 46
improved and 50 regressed rows. Exact report and alignment hashes and durable
job IDs are recorded in `docs/testing.md`.

Chrome verified the binary, multiclass, and regression screens from persisted
reports. Binary additionally verified F1-B segment navigation (4,000 matching
rows), all transition totals, provenance, refresh without resubmission, and
375/768/1280/1536 px layouts without overflow. Multiclass and regression row
filters reconciled to their durable API results. Live testing found and fixed
segment-membership ordering and percentage-rounding defects; regression tests
were added. Python focused tests (18), generated-training integration cases
(3), frontend tests (62), typecheck, lint, build, Ruff, format, and isolated-
`xgboost` mypy passed. PostgreSQL, hosted CI, and the broad suite were not run;
they remain separate release gates. F1-D is locally complete; F1-E has not
started at this historical F1-D checkpoint. H3-E M6 `TRAINER_ERROR` remains a separate release blocker.

## F1-E implementation checkpoint before E2 (2026-10-21)

F1-E implements the deterministic `glassbox.improvement-advice/1` engine and
rule registry, exact F1-A/B/D evidence admission, server-side F1-C feature
eligibility checks, structured investigative proposals, immutable report
hashes, durable SQLite jobs/API, and the Failure Lab Improve view. No proposal
is executable in this first version: safe draft plan review/approval is not
integrated, and advice never mutates plans or starts training.

Real varied-model binary, multiclass, and regression evidence passed current-
source API/worker generation. The binary 20K report reconciled its paired
transitions and produced a comparison-trade-off hypothesis, seven supported
cohort hypotheses, and one class-specific trade-off. Multiclass produced two
hypotheses; regression correctly returned zero recommendations. Chromium
loaded the persisted binary report, verified provenance and refresh behavior,
and had no overflow at required widths. Chromium also loaded the persisted
multiclass two-recommendation and regression/clean zero-recommendation views
through Uvicorn + Vite and refreshed them without browser errors. A separate
durable generated logistic run achieved 98.33% accuracy and correctly produced
`INSUFFICIENT_EVIDENCE` with zero recommendations. Regression
F1-B residual cohorts were all below their support rule and stayed advice-free,
even when the advisor support setting was lowered. A report-read policy bug
for regression target-range dimensions was fixed and covered. Concurrent
same-key submissions returned one durable job. Focused Python tests (39),
generated comparison integration (3 task cases in an earlier 40-test run),
frontend tests (63), typecheck, build, Ruff, and mypy passed. The 20K binary
advice worker measured 14.795 s / 250.59 MiB, with a 38,427-byte report; cached
API reads had 699 ms median latency. See
[`docs/testing.md`](docs/testing.md#f1-e-evidence-grounded-model-improvement-advisor-2026-10-21),
[`docs/benchmarks.md`](docs/benchmarks.md), and ADR-0020.

F1-E is locally complete within the SQLite/API/worker/browser scope recorded
below. At this point in the historical checkpoint, the adequately supported
positive regression path, broader security matrix, and regression browser
acceptance were still open; F1-E2 below closes those local criteria. PostgreSQL
16, hosted CI, broad Python suite, and H3-E M6 remain separate release gates.

## F1-E2 regression and security acceptance (2026-10-21)

F1-E2 closes the two previously open local criteria. A real approved Ridge
training run on the deterministic 8K nonlinear fixture produced 1,600 verified
validation rows. Independently joined F1-A predictions show the supported
upper-signal cohort (320 rows) at MAE 10.3445 versus 5.3601 in its 1,280-row
complement. F1-B retained its 30-row support rule and marked the difference
statistically supported. F1-E published four evidence-bound regression
investigations; two target-value strata are monitoring-only and are not treated
as input features. Exact run, plan, artifact, F1-B/F1-E hashes, and measured
uncertainty are recorded in `docs/testing.md`.

Uvicorn/SQLite worker and Chromium acceptance rendered the persisted
recommendations at 375/768/1280/1536 px without errors/overflow, preserved the
single advice job on refresh, and left the approved plan and training artifacts
unchanged. API/worker security probes rejected corrupt/stale F1-A/B/D evidence,
unapproved plans, mismatched report bindings, malformed requests, and blocked
features. A self-consistent F1-D report with changed dataset/split identity
exposed an incomplete binding; selected F1-D identity now matches the full
verified F1-A model, dataset/schema/target, plan, source, split, prediction, and
label identity. Ninety focused backend tests, one real positive regression
API/worker integration, and 63 frontend tests passed; typecheck, lint, build,
targeted Ruff, advisor mypy, compilation, and diff checks passed. Repository-
wide Ruff scanned generated scratch data and reported 42,466 unrelated findings;
targeted source/test Ruff checks passed. PostgreSQL 16, hosted CI, the broad
Python suite, and H3-E M6 remain separate release gates. No F2 work has begun.

## F1-R release-readiness matrix (2026-10-21)

| Gate | Status | Evidence |
|---|---|---|
| F1-A–F1-E local acceptance | PASS | Real generated binary, multiclass, regression, clean/insufficient-evidence, positive regression-advisor, varied-model comparison, API/worker, and Chromium acceptance remain recorded above and in `docs/testing.md`; current broad integration run passed 40 tests. |
| Broad Python suite | BLOCKED | Unit run under PyArrow 26.0.0: 816 passed, 2 skipped, 1 EDA golden failure; integration suite: 40 passed. The exact golden passes under repository-pinned PyArrow 25.0.1, but the full unit suite with pinned dependencies was interrupted before completion. |
| PostgreSQL 16 | BLOCKED | Isolated PostgreSQL 16: 13 database integration tests passed; a generated regression-advice API/worker flow also passed using PostgreSQL metadata and queue. Full F1-D comparison job acceptance on PostgreSQL was not run, so the full F1-A–F1-E gate is incomplete. |
| H3-E M6 training | FAIL | Hosted M6 run `39395809800` recorded `TRAINER_ERROR`, exit code 1 with empty stderr, before candidate records existed. Current local generated-training integrations pass; the exact hosted browser failure was not reproduced and its script hash/stdout/stderr/resource trace are unavailable. |
| Hosted CI | NOT RUN | Current uncommitted revision has no hosted run. |
| Authentication/authorization | BLOCKED | The application has no user-level authentication/authorization boundary; do not deploy for untrusted multi-user use. |
| Git checkpoint | BLOCKED | `.git` is mounted read-only in this Codex Cloud task. Nothing was staged or committed. All F1 work remains in the current worktree. |
| GitHub PR | BLOCKED | Git read-only `git ls-remote` works; GitHub API requests fail because the injected `GH_TOKEN` is invalid. No PR-creation tool is exposed to this task and no PR was verified. |

The feature branch remains `feature/f1-model-failure-lab` at
`72b079b96171a74838f16eedb0d95ad33e0a1395`. See the F1-R acceptance section in
[`docs/testing.md`](docs/testing.md#f1-r-release-hardening-2026-10-21) for
exact commands, counts, and publication instructions. No F2 work has begun.

## F1-R release cleanup update (2026-10-21)

The published F1 branch was fetched at `f483eed297b43cf21f1c253257fc0433895a0e1f`;
the independent `release/glassbox-consolidation` branch was created from that
commit without changing the existing feature branch. Its staged cleanup
removes 27,496 generated files (473,062,380 blob bytes) introduced by
`72b079b9`; the per-directory inventory is in
[`docs/audits/release-cleanup-artifact-inventory-2026-10-21.md`](docs/audits/release-cleanup-artifact-inventory-2026-10-21.md).
No source, tests, fixtures, docs, or maintained frontend assets were in the
removal set. Confirmed causes fixed: repository Ruff checking traversed
generated Python outputs; duplicate unit/integration test basenames collided
during Python collection; psutil attachment raced a short-lived Windows child
process; and CI's unpinned DuckDB 2.0.0 changed the EDA golden profile. The CI
constraints now pin DuckDB to the runtime lock's 1.5.6, and both EDA golden
tests pass locally. Hosted browser trainer root cause remains open. Commit
`ec92811e7b386e5eb2a5f271eb02fba12d1bfb32` was pushed and is available as
draft PR [#1](https://github.com/sambaran01/Glassbox/pull/1); `main` is
unchanged. Its first CI checks run failed only the unpinned-DuckDB golden;
subsequent push and PR reruns pass under the pinned DuckDB 1.5.6 constraints.

## F1-R browser diagnostic follow-up (2026-10-21)

The push and PR CI runs on `ca9cead46ff97a71225bffe932b307b18c8908b2`
both completed successfully. Each full PostgreSQL-backed suite reported
859 passed, 1 skipped, and 8 warnings; the standard suite reported 819 passed,
15 skipped, and 26 deselected. Linux POSIX/OOC passed 64 tests and Windows
publication passed 39. M6 PostgreSQL workers passed 9 tests (6 warnings), and
M5 clean-machine acceptance passed.

M6 browser acceptance `39627771923` passed its PostgreSQL and service/API
groups (9 and 15 tests, respectively) but failed the single browser workflow:
training job `e4151513c61245ffb3be71f5bd3e902f` exited 1 before candidate rows
were written. The worker's stored error contained only an empty-stderr exit
because the inner `glassbox run --quiet` command suppressed its exception
message. That error-reporting bug now has a regression test and a local fix;
the underlying application exception still requires a fresh hosted browser
run. Do not mark M6 complete or merge this release until the cause is
identified and all required checks pass.

## F1-R hosted trainer diagnosis and runtime fix (2026-10-21)

The browser run on diagnostic commit `e524453a38c4e8c55be6991c8eadd4cfa89d2b2b`
surfaced the failure hidden by quiet mode: `Ruff could not format generated
training.py: /.../python: No module named ruff`. The service Dockerfile installs
the hash-pinned `docker/requirements-runtime.lock`, which did not include Ruff,
even though plan-aware training invokes `python -m ruff format` at runtime.
The CLI exits before any candidate row is created, explaining the previous
`TRAINER_ERROR` with no candidate stdout/stderr.

The pending release fix adds Ruff 0.16.10 with its PyPI wheel hashes to the
runtime lock, retains bounded formatter stderr in raised diagnostics, and adds
lock/diagnostic regression tests. Focused local tests pass (28 tests, plus 3
cross-file regression cases); Ruff check and format pass for changed Python
files. Hosted run `39631419367` passed Windows publication and Linux POSIX/OOC;
Ruff, format, and mypy also passed. Both the non-slow suite (819 passed, 15
skipped, 26 deselected) and PostgreSQL-backed full suite (859 passed, 1
skipped, 8 warnings) had the same sole failure: `test_quiet_run_reports_failures`
used the default four-thread budget on a two-logical-CPU runner, so resource
admission stopped it before the test's mocked error. The test now explicitly
requests one thread, and the focused rerun passes. The browser rerun after
adding Ruff remains required. Do not merge until a fresh hosted run passes all
gates.

## F1-R final hosted verification (2026-10-21)

This supersedes the pending status above. Release commit
`ffe759471809efdf00e871b6f2044f776b851a26` is published on
`release/glassbox-consolidation`; PR [#1](https://github.com/sambaran01/Glassbox/pull/1)
remains draft. Both its push and pull-request CI runs passed: full
PostgreSQL-backed suite 862 passed, 1 skipped, 8 warnings; non-slow suite 822
passed, 15 skipped, 26 deselected, 1 warning; Linux POSIX/OOC 64 passed;
Windows atomic publication 39 passed. Ruff, formatting, and mypy passed.

Both M6 browser runs passed PostgreSQL acceptance (9 passed, 6 warnings),
service/worker/API regressions (15 passed), and independent browser acceptance
(1 passed). M6 PostgreSQL workers passed 9 tests (6 warnings). Both M5
clean-machine workflows passed bundle build, generated CLI training, T2 replay,
and independent plugin acceptance. The browser's former `TRAINER_ERROR` root
cause was missing Ruff in the hash-pinned service runtime lock; Ruff 0.16.10 is
now installed, and the real browser training flow succeeds.

F1 commit `f483eed297b43cf21f1c253257fc0433895a0e1f` is an ancestor of the
release head. The cleanup removes 27,496 audited generated files, with no
deletions under `src/`, `tests/`, `docs/`, maintained frontend assets, or
`.github/`; `uv.lock` is not tracked. Local focused regression tests passed
(30), Ruff/format and targeted mypy passed, and pip accepted the Ruff hashes.
The worktree is clean. `main` remains at `9b24ad2c0e2bb550b953a6c6b1bd60b482674563`;
no merge or branch deletion was performed. Release CI is green; the PR remains
draft pending the user's decision to consolidate.

## Precision Workstation UI implementation (2026-10-21)

Applied the approved dark graphite-and-copper visual direction to the React
workspace on `release/glassbox-consolidation`. The update consolidates theme
tokens, groups navigation by workflow, and aligns shared evidence and status
presentation with responsive and reduced-motion support. Frontend verification
passed: 64 tests, lint, typecheck, and production build. Backend, API contracts,
and ML behavior are unchanged. These changes are local and uncommitted; the
workspace API was unavailable during browser spot-checking.

## Precision Workstation blue refinement (2026-10-22)

Restored the blue interactive accent over graphite and neutral light surfaces,
standardized shared button and form-control states, and consolidated duplicate
focus rules into the shared control system. The mobile navigation now hides
off-canvas links from keyboard navigation and closes on Escape with focus
returned to its trigger. Removed the unused Funnel Display dependency; Geist
and JetBrains Mono remain the interface typefaces. Reviewed light upload layouts
at desktop, tablet, and mobile widths plus dark upload and overview states at
desktop; checked the mobile drawer, focus return, and disabled upload action.
Browser verification shows the real API is unavailable (502), so populated
service-backed workflows were not visually verified. Frontend tests passed
(65), along with lint,
typecheck, production build, and the responsive landing Playwright smoke (1).
No backend, API contract, persistence, or ML behavior changed; these refinements
remain local and uncommitted.

The note above records the initial blue-refinement checkpoint and is superseded
by the live-service acceptance section below.

## PR #2 final acceptance and stabilization (2026-10-22)

The dedicated `design/blue-precision-workstation` branch is based on
`origin/main` at `482d7c7abfee8d48aa75ea9c46121f4fd9533880`. Acceptance fixes
were committed in `cf6bff1bc8dd11b2886b4c16f2946e1e8b2818aa`; the draft PR is
[#2](https://github.com/sambaran01/Glassbox/pull/2). The implementation fixes
the M6 replay's configurable API base, includes selected F1-B report hashes in
comparison idempotency identity, and restores the responsive comparison metric
grid. It does not change model training behavior or public API schemas.

The isolated PostgreSQL-backed M6 workflow passed locally, including upload,
target-aware EDA, plan approval, generated training, artifact verification,
prediction, cancellation, and persistence across isolated Compose restarts.
Real browser flow, Failure Lab, populated two-run comparison, Improvement
Advisor, and artifact downloads also passed. The comparison used 51 compatible
held-out rows and tied at 47.06% accuracy; it is not evidence of improvement.
The Advisor returned two verified hypotheses and started no training.

Frontend lint, typecheck, build, and 65 tests passed; 17 focused Python tests,
Ruff check/format, and three Playwright tests passed. Populated comparison
captures are maintained under `docs/design-review/real-product/`. Viewports
390, 768, 1280, and 1440 had no document overflow; wide tables stayed within
their local scroll containers, and mobile Escape restored navigation focus.

GitHub CI passed on implementation commit `cf6bff1bc8dd11b2886b4c16f2946e1e8b2818aa`:
the Python 3.12 job reported 822 passed, 15 skipped, and 26 deselected; the
PostgreSQL suite reported 862 passed and 1 skipped; Windows publication passed
39 tests; Linux POSIX/OOC passed 64; M6 PostgreSQL acceptance passed 9 tests,
service regressions 15, and browser acceptance 1. M5 clean-machine bundle,
T2 replay, and plugin acceptance also passed. Run IDs and warnings are in
`docs/design-review/pr2-final-acceptance.md`. The documentation-only follow-up
must be checked at the PR head before readiness is recommended. Keep PR #2
draft until all current-head required checks pass. Do not merge main as part
of this acceptance.

## AWS public-demo implementation checkpoint (2026-10-22)

The previously provisioned 27-resource Glassbox demo stack was inspected and
destroyed using a reviewed provider-backed Terraform destroy plan. The empty
100 GiB application volume had no filesystem/signature or application data.
The separate `/glassbox-demo/postgres-password` SSM SecureString was preserved;
the old EC2 instance, volumes, VPC, IAM resources, bucket, CloudWatch group,
and Terraform-managed release parameters were verified absent. Local Terraform
state and the audited destroy plan remain ignored and available.

The public invited-demo implementation is complete on local `main`: Caddy
HTTPS is gated on a real DNS hostname and an SSM bcrypt allowlist; with no
domain configured, the security group has no ingress and Caddy is loopback-only
for SSM tunneling. Public API writes are deny-by-default, same-origin checked,
and rate-limited; uploads are limited to 10 MiB, 10,000 rows, and 100 columns;
one bounded job can run at a time. Training, generated-code verification,
prediction, Failure Lab, model comparison, and improvement-advice submissions
remain disabled in public mode pending a hardened sandbox. Local/private app
behavior and algorithms are unchanged. Compose's PostgreSQL and Glassbox-home
volumes explicitly bind to the encrypted data EBS mount; the Caddy readiness
check uses its container-loopback admin API and does not depend on DNS/TLS.

Local checks pass: 28 focused API/deployment tests, Ruff check/format, Terraform
fmt/init/validate, Checkov (52 passed, 0 failed, 14 documented skips), merged
Compose resolution, public and loopback Caddy validation, rendered bootstrap
and embedded helper Bash syntax, and PowerShell helper parsing. Local AWS SDK
read-only checks verified account `876982715945`, region `ap-south-2`, the
Canonical Ubuntu 24.04 x86_64 AMI, `t3.large` (2 vCPU/8 GiB) availability in
`ap-south-2a`, and a 16-vCPU On-Demand Standard quota. The existing PostgreSQL
SSM parameter was checked by metadata only and remains `SecureString`; the
Caddy invite parameter is absent. AWS CLI v2 and Session Manager plugin are not
installed on this workstation; AWS SDK identity and metadata calls succeeded.

No new public AWS resources have been applied. No domain or Caddy auth
SecureString has been created. The provider-backed public-stack plan contains
30 creates, 0 changes, and 0 destroys; with the empty domain setting it has no
ingress rules. The 100 GiB encrypted data volume, 30 GiB encrypted root,
`t3.large`, Hyderabad AZ, private S3 release objects, IAM, logs, SSM references,
and EIP were reviewed. The saved plan stays ignored under `.build/`. Repackage
and regenerate the plan after any Git change before applying it. Do not claim
public HTTPS or end-to-end cloud acceptance until the host is deployed and
externally tested.

### AWS release archive hygiene follow-up (2026-10-22)

Final plan review found the Git release archive included tracked `.audit_tmp`
test datasets and local database files. Added `.gitattributes` `export-ignore`
for that generated directory and added it to the Terraform workflow path
filter. Repackage the resulting commit and verify the archive omits `.audit_tmp`
before planning; keep the archive and plan under the ignored Terraform
`.build/` directory. No AWS resources were provisioned.

## Landing page transparency redesign (2026-10-22)

The public landing page now leads with the product and the core promise,
“Every AutoML decision, in view.” It shows real Glassbox captures, describes
the workflow from profiling through artifact verification, links to the
real-world benchmark report, and states where leakage evidence is incomplete.
Hosted-demo restrictions are explicit: training and generated-code execution
remain disabled because the process watchdog is not an OS sandbox. Workspace
screens, backend APIs, and ML behavior were not changed.

Frontend validation passed: 65 unit tests, lint, typecheck, production build,
and the responsive landing Playwright smoke. The browser smoke covered
navigation, tabs, assets, and workspace shell; the local FastAPI service was
unavailable, so API-backed browser workflows were not verified. Screenshots
and viewport measurements are in `docs/design-review/`. Desktop, tablet, and
mobile layouts have no horizontal overflow or broken images. The existing
unrelated `infra/terraform/aws/main.tf` edit was left untouched.
