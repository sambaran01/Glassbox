# Changelog

All notable changes to Glassbox are documented here. Format follows [Keep a Changelog](https://keepachangelog.com/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Added project status filters, name/row sorting, list/grid views, a responsive project skeleton and empty state, inline creation validation, and a compact EDA → Plan → Train indicator backed by current workflow evidence. The existing Ctrl/Cmd+K palette now searches projects and shows its ⌘K hint.
- Added project workflow badges derived from persisted evidence: a matching successful EDA report, or a selected current plan with approved status.
- Added durable, content-addressed `Verified`, `Superseded`, and `Invalidated` training-artifact trust history. Job history, comparison selection, Failure Lab, and package exports expose the evidence state without mutating immutable packages.
- Added paired real-world ML benchmarks for UCI Adult Income, Bike Sharing, Bank Marketing, and Covertype. Raw measurements and the reproducible summary are in `docs/audits/real-world-ml-benchmarks-v1.0.md` and `.json`.
- Added separate PowerShell commands for reviewing and confirming AWS deployment and teardown plans from the repository root.

### Verified
- The README architecture image is a well-formed SVG, and its editable Mermaid source passes parsing.
- The workspace header responsive check passed at 375px, 427px, 560px, 681px, 768px, and 1536px; it verifies breadcrumb/search spacing, search/theme separation, and that the theme control remains inside the viewport. Frontend typecheck, lint, and production build passed.
- Project-detail UI verification passed on the current source: 79 Vitest tests, TypeScript typecheck, ESLint, production build, and the project-workspace Playwright review at 375, 768, 1024, 1280, 1440, and 1536px. The browser run recorded 14 successful API requests, no browser/API errors, and no horizontal page overflow.
- The expanded Projects browser acceptance test passed with five distinct fixtures covering Draft, EDA reviewed, Plan approved, Running, Failed, and a missing target. It also checked row height, responsive overflow at 375px, 768px, and 1280px, filters, grid/list views, keyboard project search, focus styling, and creation form controls.
- All frontend checks passed after the workspace update: 77 Vitest tests, TypeScript typecheck, ESLint, and production build.
- Frontend checks passed for 72 Vitest tests, workspace lint/build, and the Projects-page Playwright review at 375px, 768px, and 1280px. The browser test covers readable record labels and dates, evidence-backed badges, row hover, spacing, and select/button styling.
- Hosted acceptance and CI passed on application source commit `794c17d6`: full PostgreSQL-backed Python suite (908 passed, 1 skipped), standard suite (868 passed, 15 skipped, 26 deselected), Linux out-of-core (64 passed), M5 replay/plugin, M6 PostgreSQL, and M6 browser workflows. Details and warning counts are in `docs/audits/release-verification-v1.0.md`.

### Changed
- Aligned the clean-clone quickstart and test dependencies with the constrained CI setup, corrected invalid CLI examples, added a synthetic-data quickstart, and expanded CI with frontend checks and main-branch Terraform static validation.
- Replaced the README's Mermaid embed with a static SVG so GitHub can display the runtime diagram without invoking its Mermaid renderer; kept the editable Mermaid source next to the image.
- Reorganized project details around a readable timestamp-free title, compact dataset identity, state-aware wrapped workflow steps, an amber historical-target caution, human-readable Decision Ledger entries, and one tabbed latest-run card with a code preview and manifest-backed package table. Run history and settings are denser and clearer, while training and data workflow behavior is unchanged.
- Compact project rows to a title and metadata line with aligned status, target, date, and navigation columns. Refined dark workspace surfaces to the three requested values and 6% borders; improved sidebar active state, section labels, demo identity, and collapse control. Existing project data was not edited.
- Cleaned acceptance-run labels and generated dataset filenames in the project list, moved recorded update dates out of project names, and replaced list dividers with padded hover rows. Workspace surfaces now use a quieter three-tone palette, 8%-opacity borders, 150ms interaction transitions, clearer keyboard focus, a custom select arrow, and reduced-motion handling. Stored project records remain unchanged.
- Refined the React workspace hierarchy with clearer page and panel headings, more readable project and dataset rows, larger form controls, sentence-case section labels, and calmer surfaces while preserving existing routes and workflows.
- Reworked the public landing page around Glassbox's transparent AutoML workflow,
  real product captures, evidence-backed benchmark context, and explicit hosted
  demo limits. The workspace and application behavior are unchanged.
- Replaced the stale root README with a project guide covering installation, CLI and browser workflows, configuration, architecture, real-world benchmark results, release evidence, AWS deployment, security, limitations, and the verified Apache-2.0 license.
- Raised the invited AWS demo dataset row cap from 10,000 to 100,000 so the 45,211-row Bank Marketing CSV can be uploaded. The separate 10 MiB upload cap, one-job concurrency limit, and public training restriction remain.

### Fixed
- Prevented long workspace breadcrumbs from crowding or pushing search/theme controls beyond the header by reserving a responsive action column and allowing the search label to shrink.
- Corrected shared action-link layout so icons and labels stay aligned on one line, prevented the sidebar brand from collapsing into the New Project action, hid the collapsed-rail tagline card, and removed the pipeline strip's visible horizontal scrollbar while keeping smooth horizontal scrolling.
- Corrected the AWS Compose API and worker resource budget to the application's 2 GiB minimum. The previous 1 GiB setting caused FastAPI startup validation to fail, leaving NGINX unstarted and CloudFront returning 504.
- Added the loopback web health port expected by the existing EC2 bootstrap, while keeping CloudFront ingress on port 8080.
- Attached the API to the Docker edge bridge so its existing `127.0.0.1:8000` health binding works on Ubuntu; the host bind remains loopback-only and EC2 ingress remains CloudFront-only.

### AWS CloudFront demo
- Replaced the Caddy/custom-domain edge with a Terraform-managed CloudFront default HTTPS hostname, edge invite gate, CloudFront-only EC2 ingress, and NGINX origin-token routing. Terraform now generates the invite and origin credentials, while preserving the separately managed PostgreSQL password. Public generated-code training restrictions remain in force.

### Added
- Added an invited-browser AWS deployment using the existing EC2, Docker
  Compose, PostgreSQL, API, worker, and React services behind pinned Caddy.
  Custom-domain HTTPS is gated by DNS and an explicit SSM auth allowlist;
  without a domain, all inbound access remains closed and SSM port forwarding
  is required. Public training, prediction, verification, and model-analysis
  submissions stay disabled because generated code has no hardened sandbox.
  Persistent services, datasets, jobs, artifacts, and Caddy state use encrypted
  EBS; source releases are immutable and private in S3.

### Changed
- Switched the restricted AWS demonstration defaults to Hyderabad
  (`ap-south-2`) and the region-supported x86_64 `t3.large`, and recalculated
  the regional cost estimate. Release packaging now keeps the ZIP marker,
  deployment overlay, and Terraform release SHA tied to one immutable commit.
  The demo-auth helper verifies account and metadata, accepts secure prompted
  passwords, stores only bcrypt hashes, and refuses replacement unless
  explicitly confirmed.
- Applied the Precision Workstation UI direction to the React workspace:
  consolidated semantic color tokens, restored a restrained blue accent,
  standardized shared control states, and aligned evidence presentation and
  responsive navigation to the dark graphite-and-blue system. No backend APIs,
  data contracts, or ML behavior changed.

### Fixed
- Replaced Ubuntu APT `awscli` installation with the HTTPS AWS CLI v2
  installer and pinned signing-key verification. Bootstrap validates Docker
  Compose, guards initialized EBS filesystems, waits for container health, and
  orders Docker after the persistent mount on reboot. The previously failed
  Terraform stack was reviewed and destroyed; its separate PostgreSQL
  SecureString was preserved. No replacement public stack has been applied.
- Restored explicit Docker named-volume bind mounts to the encrypted EBS data
  directories for PostgreSQL and Glassbox home, and changed Caddy readiness to
  use its private loopback admin API so HTTPS redirects cannot block startup.
  Added rendered bootstrap/nested-helper syntax checks and regression coverage
  for durable volumes and the Caddy health endpoint.
- Fixed AWS release bootstrap so Compose's profiled frontend starts, Compose
  builds serialize on the 8 GiB host, CloudWatch log permissions use the
  correct ARN scope, and the app archive plus deployment overlay are pinned and
  verified as a matching release. Added Terraform state/build ignores and a
  short-lived deployment, backup, rollback, and teardown checklist.
- Excluded tracked `.audit_tmp` test datasets and database files from Git
  release archives so deployment packages contain no generated test-run data;
  the Terraform PR workflow now runs when this archive policy changes.
- Bound model-comparison idempotency to selected F1-B report hashes, made the
  M6 replay API base configurable, and restored the comparison transition grid.
- Started release hardening from the published F1 implementation on a separate
  `release/glassbox-consolidation` branch. Removed 27,496 verified generated
  test/run artifacts (451.1 MiB) from the release tree while retaining source,
  tests, fixtures, docs, and frontend assets; added scoped ignores to prevent
  hidden run-output roots from being tracked again. Fixed Ruff import ordering,
  made duplicate test module names package-qualified for collection, handled
  a child process exiting before psutil attaches, and shortened an integration
  test's generated home-directory prefix for Windows path limits. Reproduced a
  CI EDA golden failure under unpinned DuckDB 2.0.0 and pinned CI DuckDB to the
  runtime lock's 1.5.6. Hosted browser acceptance still fails with an
  unclassified `TRAINER_ERROR`; the release is not merge-ready. See
  `docs/testing.md` and the artifact inventory.
- Kept `glassbox run --quiet` failure messages on stderr so worker-runner errors
  retain their cause in durable job diagnostics; added a CLI regression test.

### Added
- Added the F1-R release-readiness record across `STATE.md`, `ROADMAP.md`,
  `docs/testing.md`, and `docs/benchmarks.md`. The broad integration suite
  passed 40 tests, frontend and focused static checks passed, and isolated
  PostgreSQL 16 job/metadata acceptance passed 13 tests plus a real generated
  regression-advice API/worker case. The broad unit run used PyArrow 26.0.0
  instead of the CI-pinned 25.0.1 (816 passed, 2 skipped, 1 golden failure);
  the golden passes under 25.0.1, while a full pinned-dependency rerun was
  interrupted. Full PostgreSQL F1-D
  comparison-job acceptance and H3-E M6 remain open. No commit or PR was
  created because the Codex Cloud task mounts `.git` read-only and has no
  working authenticated GitHub API connection.
- Added the F1-E evidence-grounded improvement advisor. Its
  versioned deterministic rule engine admits verified F1-A evidence and
  optional hash-verified F1-B/D reports, rechecks server-owned eligible
  features, and publishes bounded investigative proposals through the
  existing SQLite durable worker and API. Proposals distinguish observations
  from hypotheses, disclose trade-offs and validation criteria, and never
  mutate approved plans or start training. The Failure Lab has a real-data
  Improve view with provenance and insufficiency states. Real generated
  binary, multiclass, regression, and clean-model cases have reached the
  durable SQLite API/worker. Chromium loaded all task reports and the zero-
  recommendation state; the 20K worker benchmark is recorded with report and
  API timings. F1-E2 demonstrated a positive regression recommendation from a
  real approved 8K-row Ridge run, passed persisted Chromium refresh at four
  viewport widths, and rejected stale/corrupt F1-A/B/D evidence and blocked
  feature bypasses through API/worker paths. Full selected-run F1-D identity
  binding was strengthened after an adversarial rehashed-report probe. F1-E is
  locally complete within SQLite/API/worker/browser scope. PostgreSQL 16,
  hosted CI, the broad suite, and H3-E M6 remain separate gates. See
  `docs/testing.md`, `docs/benchmarks.md`, and ADR-0020.
- Added F1-A version-1 evaluation evidence for approved generated in-memory and
  sampled training. Packages bind bounded held-out actual/predicted values and
  optional model-produced probabilities to dataset/schema, approved plan,
  winner/model artifact, generated source, split assignments, row identities,
  and run identity. The export is capped at 20,000 deterministically selected
  held-out rows and uses atomic Parquet publication. Run metadata and the HTML
  report distinguish the approved candidate key from the actual fitted
  estimator class. Historical
  and out-of-core predictions remain unsupported. Local integrity, generated
  training, and 20,000-row benchmark results are recorded in `docs/testing.md`;
  the broad unit-suite Windows Proactor attempt was incomplete. F1-A is
  complete locally.
- Added the F1-B deterministic failure-analysis API over verified F1-A
  evidence. It reports task-specific held-out metrics, class and regression
  errors, probability confidence/calibration where available, bounded
  approved-plan-filtered cohort associations, uncertainty and multiple-comparison
  status, and source-row-linked representative failures. The strict version-1
  report binds the full package/evidence identity and config in a repeatable
  SHA-256. It does not modify the model package or recommend retraining. Real
  generated task runs, an independently known failure-band fixture, focused
  integrity tests, and a 20,000-row analysis benchmark passed locally; see
  `docs/testing.md` and `docs/benchmarks.md`. Historical and out-of-core
  evidence remain unsupported. Hosted acceptance and the broad Windows unit
  suite remain unverified; H3-E M6 browser training remains a release blocker.
- Added the F1-C experiment Failure Lab view over verified F1-B reports, with
  global/class or residual metrics, confidence and calibration, cohort support
  and uncertainty, held-out row references, and evidence provenance. Analysis
  uses the existing durable worker and publishes a separate verified report
  without retraining or mutating evidence. Server-owned eligibility derives
  from the approved plan, blocks common sensitive/identifier name patterns and
  operator-configured fields, and is rechecked when reports are read; browser
  controls only narrow the eligible set. Cohort findings are explicitly
  observed associations, not causes. The initial local acceptance attempt was
  blocked by loopback restrictions and then by a valid `MEMORY_LIMIT` admission
  rejection; those guards were not changed. The later 2026-10-20 recovery used
  SQLite with sufficient available memory and passed real approved generated
  binary, multiclass, regression, and deliberately underperforming training
  through F1-A verification, durable F1-B analysis, API retrieval, and cached
  Chromium. It saved four responsive screenshots per scenario, rejected a
  target-feature request server-side, and did not retrain on report reads.
  `tests/unit` passed 786 tests with 9 skipped; frontend tests, lint, typecheck,
  build, and report-rendering browser tests passed. PostgreSQL 16, hosted F1-C,
  multi-user authorization, and 20K service performance remain unverified.
  The H3-E M6 browser `TRAINER_ERROR` remains a separate release blocker. See
  `docs/testing.md` and `docs/benchmarks.md`.
- Added the in-progress F1-D verified model comparison engine and Failure Lab
  view. It verifies both F1-A packages, aligns only by stable held-out row IDs,
  reports paired classification/regression changes with bounded uncertainty,
  reuses eligible F1-B segments, and publishes immutable report and row-index
  artifacts through the durable SQLite worker/API. A bounded global run list
  and separate per-experiment evidence resolution let the UI select runs
  without assuming both belong to the current experiment; reports remain
  baseline-scoped and worker-verified. Comparison selection and report identity
  survive refresh. Focused checks and real local binary SQLite/Chrome acceptance
  passed, including current-source selector/report reads at all four viewport
  widths. A current-source Chrome flow also submitted a durable comparison
  through the UI, waited for worker success, inspected segment-filtered held-out
  rows, and refreshed the report without retraining. A later Linux engine run
  verified distinct generated LogisticRegression/RandomForest pairs for
  binary, multiclass, and regression across separate experiments, including
  20,000 exact paired binary rows. The repeatable generated-training
  integration test passed for all three task types; results and report hashes
  are recorded in `docs/testing.md` and `docs/benchmarks.md`. These varied pairs have not
  passed through durable API submission or browser UI. PostgreSQL 16 and hosted
  CI remain unverified. The broader Windows unit suite stalled at API
  health/readiness and was interrupted; it is not counted as passing. F1-D is
  not complete; H3-E M6 `TRAINER_ERROR` remains a separate release blocker. See
  `docs/testing.md`, `docs/benchmarks.md`, and
  ADR-0019.
- Added the public Glassbox landing page, using original cinematic glass artwork,
  the supplied glass-cube logo and real workspace captures. Funnel Display,
  Geist and JetBrains Mono now define a shared navy/cyan brand system, and a
  credited Flaticon Uicons registry replaces the previous mixed icon imports.
  The landing page lives at `/` and `/welcome`; the workspace overview remains
  available at `/workspace`. Responsive screenshots and local browser checks
  are recorded in `docs/design-review/`.
- Added H3-D leakage-scan provenance integration. The project API can resolve
  successful training jobs for the explicitly selected plan, verify the durable
  package-manifest reference and bound split/event artifacts, and expose only
  verified job IDs to scan submission. The scan worker repeats the checks,
  streams partition labels from the compact artifact using mmap, and passes
  runtime events through a separate verified pipeline-audit adapter. Runs
  without original authenticated evidence remain unsupported. A generated
  120-row training run followed by a durable leakage scan passed in SQLite and
  PostgreSQL; the scanner found conflicting-label cross-partition duplicates
  and passed the train-only pipeline audit. The current Compose Bike Sharing
  browser workflow also passed through correction, approval and refresh. A
  100K/1M/2M artifact-primitive harness measures assignment writing and
  verification. H3-E later verified a deliberately leaky generated execution;
  paired total-training overhead remains pending.
- Added an isolated H3-E deliberate-leak acceptance fixture. Its test-only
  generator hook fits preprocessing on the actual train and validation rows,
  records both partitions as the fit boundary, and binds the instrumented
  executable's exact hash before the durable worker runs it. Clean and leaky
  training-to-scan tests passed against SQLite and an isolated PostgreSQL
  schema. Clean pipeline coverage passed; the leaky scan produced a confirmed
  `fit_outside_training_partition` finding from the verified runtime event.
  The prior 0.38 GiB attempt was skipped by the unchanged 0.50 GiB admission
  floor. H3-E1 is complete. Added a paired generated-training provenance
  benchmark for small classification, small regression, 10K classification,
  and 1M-row classification (three enabled/disabled pairs each). All pairs
  passed the existing admission guard and produced exact validation-prediction
  and metric equivalence. The 1M-row run measured 10.10% median process-wall
  delta and 8.04% generated-script time delta; observed variability is recorded
  and limits a general performance claim. Benchmark reports are in
  `docs/audits/`. Out-of-core and durable packaging overhead remain unmeasured.
  H3-E3 added split-write interruption/retry, partial event-write rejection,
  tamper, missing/duplicate/out-of-order event, identity mismatch, and legacy
  package compatibility checks. Thirty-four focused provenance/runner tests
  passed; isolated PostgreSQL worker crash-recovery and cancellation tests
  passed (2 tests). H3-E4 full regression and browser verification remain
  pending. The 2026-10-18 full-suite attempt progressed to 29% before host
  availability fell from 0.89 GiB to 0.39 GiB; quiet output showed failures,
  but interruption prevented a complete count or test-name summary. The
  restricted Windows asyncio attempt was separately stopped at socket-pair
  setup. Nine PostgreSQL job integration tests passed in isolated UUID schemas.
  The real Compose Bike Sharing job completed with 17,379/17,379 matches and
  the browser flow persisted its exclusion decision and approved revision. A
  read-only Playwright continuation verified the refreshed Ledger/evidence and
  four responsive widths without overflow; the original Playwright command
  was interrupted and produced no pass summary. A subsequent formal Playwright
  rerun passed 1/1 against the PostgreSQL-backed Compose app and captured four
  screenshots. Two full Python-suite runs
  subsequently completed. The first reported 710 passed, 23 skipped, and one
  Windows publication failure; file publication was made platform-aware. The
  second reported 703 passed, 24 skipped, and 10 resource-sensitive failures
  as host availability fell below 0.50–0.60 GiB. All ten cases passed in a
  focused rerun after host recovery. Four native LightGBM lifecycle tests
  remain pending their 1.81 GB admission prerequisite. No guard was weakened.
  After the publication changes, 13 PostgreSQL job/workspace/metadata tests
  passed in isolated UUID schemas.

### Fixed
- H3-E10 local follow-up: normalized only DuckDB `SKEWNESS()` output to 14
  decimal places (and bumped the profiler cache version) to absorb measured
  platform-specific last-bit aggregation differences without replacing golden
  fixtures with unnormalized platform output. M5 T2 now has an approved,
  versioned binary-classification score policy (`rtol=4e-6`, `atol=1e-12`),
  exact classification labels, finite-value rejection, and maximum-difference
  evidence; package integrity and provenance checks remain strict. The M6
  browser wait reports terminal worker failures immediately, and the hosted
  failure path now queries durable training error details. Focused Python tests
  passed (39 passed, 1 skipped); the local M5 v2 end-to-end replay passed with
  exact predictions and metrics. Frontend tests (53), lint, typecheck, and
  build passed. These changes and the reviewed H3-E11 commits were published on
  `verification/h3-e-final` at `5c608e5828d73d345c3c1cf115ab70a48d0d7c19`.
  CI #34 passed Linux OOC (63 tests, no skips, all four LightGBM lifecycle
  variants), the PostgreSQL 16 full suite (753 passed, 1 skipped, 0 failed),
  Windows publication (38 passed), and standard checks (717 passed, 15 skipped,
  22 deselected). The skewness/profile goldens passed without fixture changes.
  M5 clean-machine acceptance #15 passed T2 replay under
  `glassbox.t2.binary-score.v1`, with exact labels and maximum score differences
  of `1.1920928955078125e-7` absolute and `2.8569632765940425e-6` relative.
  M6 PostgreSQL workers #9 passed 9 tests. M6 browser acceptance #10 reconnected
  successfully, then failed during training with `TRAINER_ERROR`. The bounded
  diagnostic shows a failed metadata run and a still-created experiment with no
  candidate rows; the service error has an empty stderr, so the inner failure
  and traceback remain unknown. Local frontend tests (53), lint, typecheck, and
  build passed on this revision. H3-E remains incomplete; F1 has not started.
- H3-E9 remediation (later published in the H3-E11 commits): the full Python and checks jobs
  now constrain NumPy and PyArrow to the versions used by the checked-in EDA
  goldens, leaving the fixtures unchanged. The M6 browser test pauses its
  worker while the API is recreated, confirms a received SSE event ID is sent
  in the reconnect header, then resumes training. M5 T2 verification failures
  now print both the CLI summary and JSON report while preserving the command's
  exit status. Focused local golden, acceptance-contract, and prediction
  comparison tests passed; frontend tests, lint, typecheck, build, Ruff, format,
  and core/engine mypy passed. At that checkpoint M5 still showed float32 score
  drift up to `1.1920928955078125e-7` across hosted runner kernels. The approved
  scoped binary-score policy and later hosted results are recorded in the
  H3-E10/H3-E11 entry above; no resource or integrity guard was weakened.
- H3-E8 hosted verification on published commit
  `1b56e1d55f5004fa33e7e9b3de0781e713caa0dd` passed Linux OOC (63 tests,
  including all four LightGBM lifecycle variants, no skips) and Windows
  artifact publication (38 tests). PostgreSQL 16 full-suite execution reported
  741 passed, 1 skipped, and 2 unresolved EDA/profile golden failures; the
  standard checks job could not collect seven API modules because it omitted
  the FastAPI `service` extra. Local commit `93d7c94` corrects that install
  command and remains unpublished and unverified. M6 browser run #7 failed on
  the SSE reconnect-header timeout, while M5 acceptance #12 failed during T2
  replay without exposing its diagnostic. H3-E remains incomplete; see
  [`docs/testing.md`](docs/testing.md) for run links and details.
- Addressed confirmed failures from hosted H3-E8 run #29 at commit
  `239f460cf12becdd3e8172748c23b4c50800a51b`: constrained affected test-only
  CLI subprocesses to one thread on two-core runners, normalized POSIX staged
  directory `ENOTEMPTY` to `FileExistsError`, corrected the M6 Playwright
  native-select interaction, and wrapped the Ruff-reported brand-preparation
  line. The 20 affected Python tests pass locally; Ruff, format, core/engine
  mypy, 53 frontend tests, typecheck, lint, and production build pass. The
  hosted full suite still has two unresolved golden-fixture mismatches, and
  this remediation has not yet received fresh hosted verification. H3-E
  remains incomplete.
- Added measured, test-only memory preflights for the generated OOC, training
  mode, worker, shard, and leakage provenance workflows that previously began
  below the production admission floor. `GLASSBOX_REQUIRE_RESOURCE_TESTS=1`
  makes missing prerequisites fail in CI instead of silently skipping.
  Runtime failures remain failures, and production admission is unchanged.
- Corrected the process-tree benchmark test to assert the lifetime-peak versus
  concurrent-sample metric invariant instead of an unsupported fixed 40 MiB
  gap. The benchmark harness now terminates only its owned process tree when
  interrupted. Plan option conflicts are validated before resource admission
  so an invalid CLI request is not masked by host pressure.
- Added an Ubuntu 24.04 full Python suite job backed by PostgreSQL 16, with
  strict resource gates and JUnit artifact retention. Hosted execution remains
  unverified; local H3-E4 is still blocked by fluctuating available memory.
  Added a Windows Server 2022 publication/runner-cleanup test job alongside
  the POSIX and full-suite jobs.
- Fresh H3-E4 reliability checks passed: 9 combined resource/publication/CLI/
  cleanup tests, 18 coordinator and registered-shard tests, a separate
  parent/child process cleanup regression, and 53 frontend unit tests. Ruff,
  format, strict mypy, CI workflow YAML parsing, and `git diff --check` passed.
  The latest available-memory sample was 1,611,300,864 bytes, below the
  1,811,952,000-byte LightGBM floor; PostgreSQL was unavailable. The full
  Python suite, frontend typecheck/lint/build, and Playwright were not rerun.
  A broad unit attempt stalled before the API health test's first request in
  Windows Proactor socket-pair setup; its faulthandler trace ended in stdlib
  `socket.accept` and the test invocation was stopped. H3-E4 remains blocked;
  these focused results are not a substitute for a green full-suite result.
  One LightGBM case was preflight-skipped at 1.55 GiB; three were not
  attempted. Frontend typecheck and lint also passed.
- Added the H3-A versioned training provenance contract and trust model. It
  defines physical registered-Parquet row ordinals, compact one-byte split
  assignments, bound execution events, and external durable-job/package
  checksum verification. Historical runs are not retrofitted.
- Added H3-B actual split capture for generated in-memory and supported
  out-of-core runs. Split artifacts use one byte per registered Parquet row,
  retain target-filtered and omitted rows, bind to the dataset/plan/split
  identities, and are included in the package's existing SHA-256 manifest. The
  coordinator compares in-memory assignments to its split result; out-of-core
  assignments come from the split object used for verified shard creation.
  Successful worker training results now retain the verified package-manifest
  digest and training job ID as the external provenance reference. Historical
  packages remain unchanged; H3-D now consumes these artifacts when selected.
- Added H3-C execution-time pipeline event capture for generated in-memory
  and supported out-of-core training. Events record actual split, preprocessing
  fit boundaries, transformations, model fitting, and validation evaluation,
  with run/job, dataset, plan, canonical IR, and exact script bindings. The
  coordinator validates event schemas and bindings before packaging; the
  worker verifies provenance against the approved plan and dataset before
  completing the durable job. Artifact verification, generated in-memory, and
  SGD out-of-core replay tests pass. H3-D passes verified runtime events to
  the existing scanner audit.
- Added the PostgreSQL metadata adapter using the same SQLAlchemy store
  operations as SQLite. Service deployments can keep projects, datasets,
  current plan selections, approvals, leakage decisions, Decision Ledger
  entries, and jobs in PostgreSQL. Local workflows continue to default to
  SQLite; a configured PostgreSQL failure never falls back silently. Added an
  explicit dry-run-first, transactional SQLite-to-PostgreSQL metadata import
  that verifies row identities, rejects conflicts and queued local jobs, and
  preserves the SQLite source.
- Added H1 generated-script replay hardening: runtime config reconstruction no
  longer inserts non-normalized null sections; tests compare the exact
  executed, packaged, and replayed configurations and source hashes. Production
  memory admission was left intact; resource-dependent integration tests
  report unmet measured host prerequisites explicitly.
- Hardened the leakage pipeline audit so a caller-supplied record with no
  reported violation remains `incomplete` until independently authenticated;
  an unverified record can no longer yield passed/clean coverage. Added a
  measured headroom prerequisite to the worker CLI EDA integration lifecycle
  test after a full-suite run correctly rejected it at 0.48 GiB available
  versus the 0.50 GiB admission floor. Runtime admission is unchanged.
- Reproduced and resolved the seven H1 Python-suite failures. Three generated
  script/package replay failures came from package construction reserializing
  the winner config and restoring null sections omitted during generation;
  packaging now retains the exact normalized runtime `config.json`, and tests
  check executed, packaged, replayed source/config plus plan/IR identities. Four
  LightGBM out-of-core cases were correctly rejected by the unchanged memory
  admission guard (about 1.275 GB required, more than available); dependent
  lifecycle tests now have explicit measured host prerequisites alongside
  deterministic admission-rejection tests.
- Re-ran the full Python suite with PostgreSQL integration enabled:
  **682 passed, 8 skipped, 2 warnings in 1,302.37 seconds**. Added an H3
  safeguard so unverified pipeline facts cannot claim passed coverage without
  a reported violation. Exact historical row assignments and independently
  anchored execution facts remain unavailable; integrated split and pipeline
  checks remain unsupported.
- Revalidated the real Bike Sharing workflow with current PostgreSQL metadata,
  the durable PostgreSQL job queue, worker, current FastAPI code and current
  React production build. A fresh isolated PostgreSQL schema was used; a static
  proxy served the frontend, and the running Compose web/API images were not
  replaced. The finding again verified `cnt = casual + registered` on all
  17,379 eligible rows, then the reviewer created and approved a revision and
  confirmed Ledger persistence after refresh. Artifact checksums were
  independently verified; the historical approved plan SHA-256 remained
  `b5bc020e79e089aa252349b07fb6fe854bebb02c3e543f7a0ac5f9c114bbd070`.
  Screenshots cover 375, 768, 1280 and 1536 pixels. An isolated disposable
  PostgreSQL 16 restart check confirmed metadata/Ledger persistence and job
  lease recovery; the existing Compose database and volumes were untouched.
- Added a wide 20-column mixed synthetic benchmark: 100K split-bound (synthetic
  labels), 1M and 2M rows. The scanner checked arithmetic fully; split-bound
  duplicate analysis ran only on 100K, and duplicate coverage was unsupported
  on the no-split 1M/2M cases. See `docs/leakage-engine.md` for runtime, RSS,
  temporary-disk and artifact measurements. This does not establish full
  detector support for realistic split-bound 2M data.
- Added Stage L3-C's project-scoped Leakage & Shortcuts workspace and APIs.
  Projects explicitly select a dataset/target/task-validated plan revision with
  optimistic concurrency; scans bind that identity and recheck it in the
  existing worker. Verified findings, coverage, and provenance are served only
  after artifact checksum verification. Users can preview actual exclusion
  diffs, append distinct review decisions to the existing Decision Ledger,
  create immutable pending revisions, and queue approval through the existing
  plan approval job. SQLite API-to-worker and PostgreSQL queue correction
  tests, React component test, TypeScript check, lint, and production build
  passed. L3-D additionally measured the real worker and narrow 100K/1M/2M
  synthetic scans; see `docs/leakage-engine.md`.
- Added Stage L3-B backend review decisions for verified leakage findings.
  Dismissal, acknowledgement, and expected-relationship actions append to the
  existing Decision Ledger. Explicit feature exclusion creates a new pending,
  validated plan and structured executable diff, indexed transactionally with
  its Ledger event and project revision head. Existing approval and canonical
  IR gates remain in force. A real Bike Sharing backend acceptance verified
  the 17,379-row arithmetic identity and approved an isolated corrected plan;
  no model was retrained. Project APIs/workspace were added in L3-C; browser
  acceptance remains L3-D.
- Added Stage L3-A durable leakage jobs on the existing worker and queue.
  Registered dataset and optional plan identities are checked before scanning;
  successful jobs publish atomic, job-scoped evidence with SHA-256 verification
  and retry-safe identity checks. Split and executed-pipeline checks remain
  unsupported without authenticated records. Review actions and plan revisions
  were added in L3-B; project API/workspace and real browser acceptance passed
  in L3-C/L3-D.
- Added Stage L2's read-only Parquet leakage scanner. It discovers bounded
  arithmetic target relationships, verifies candidates over the full eligible
  dataset, audits exact cross-partition duplicates with canonical byte checks,
  and reports proxy, identifier, temporal, and pipeline risks with separate
  evidence status and detector coverage. The Bike Sharing hour source yielded
  a verified 17,379/17,379 `cnt = casual + registered` finding. The scanner
  does not change approved plans or training; workflow integration remains L3.
- Added Stage L1 contracts and design for Leakage & Shortcuts and Model
  Failure Lab. Versioned findings distinguish impact severity from evidence
  status and forbid confirmed claims from sampled or metadata-only checks.
  Diagnostic provenance distinguishes exact partition coverage from bounded
  samples. No new detection or failure analysis is active yet.
- Added `glassbox-training-ir/1`, a deterministic data-only IR compiled from
  one hash-approved plan configuration. It binds dataset and schema identity,
  approved exclusions, preprocessing, model, split, evaluation, resource
  requirements, runtime dependencies, and expected package outputs. Nested
  config is revalidated before canonical serialization; recorded plan decisions
  and overrides have a separate evidence digest.
- Added plan-aware-v2 generation for approved built-in Dummy, Logistic, Random
  Forest, HistGradientBoosting, and LightGBM single-model runs in in-memory or
  sampled mode. The validated IR drives deterministic source specialization;
  unselected estimator/task branches are pruned and the selected configuration
  is visible as source literals. Out-of-core, successive-halving, plugin, and
  unvalidated model cases report an explicit `legacy-v1` backend. The exact
  persisted script runs through the existing monitored subprocess and is
  checked byte-for-byte against its manifest-verified package copy. Approved
  packages gain additive `metadata/generator.json`; manifest v1 is unchanged.
  Focused execution comparisons passed for regression, binary classification,
  and multiclass classification, including raw-input package prediction. The
  expanded differential matrix and notebook stage remain pending.
- Added a training-code generation audit, current package-format note, and
  ADR-0012 documenting staged migration and historical package compatibility.
- Plan generation now provides an in-place **Run EDA for selected target**
  action when the current EDA report does not match the selected target. The
  plan remains locked until target-aware EDA completes and its leakage evidence
  is reviewed; EDA submission failures and worker failures are shown beside the
  action.
- Dataset target selection now uses a dropdown populated from the registered
  processed schema, including every available column name and logical type.
  Dataset detail reads the bounded schema metadata safely; unavailable schema
  is explained and leaves non-targeted EDA available.
- Screenshot-aligned project workstation: the existing project route now
  presents the dataset identity and seven-stage workflow above a dense analysis
  layout with persisted EDA tabs, Decision Ledger, model comparison, ranked
  model, recorded findings, execution snapshot, and training/package access.
  Visual summaries are sourced from persisted analyzer and experiment outputs;
  missing records remain explicit empty states. No API or training behavior
  changed.
- Dataset-anchored Projects workspaces: a metadata migration and project API
  bind each workspace to an immutable registered dataset version and
  schema-validate its optional target. The React workspace composes existing
  EDA, Decision Ledger, experiment, plan, queue snapshot, verified artifact,
  verification, prediction, and job-history records without a second workflow
  engine. Navigation adds Projects, Model Registry, Reports, Settings,
  Documentation, and recent-record search. A local reduced-motion-aware
  pointer spotlight adds a restrained effect to selected panels; no frontend
  dependency was added.
- Versioned model diagnostics are produced by the approved generated training
  execution and included in the manifest-verified package. The report records
  dataset/plan/model provenance, exact split metadata, bounded training and
  regression visual samples, classification confusion/support, measured
  generalization comparisons, native estimator history when available, and
  native feature importance where supported. The experiment workspace adds a
  Diagnostics tab with readable partition tables, accessible SVG plots,
  normalized/count confusion matrix controls, warnings, and fixed-ID JSON
  downloads. Out-of-core sampled prediction diagnostics are explicitly marked;
  no refit or SHAP computation is performed. See
  [model diagnostics](docs/model-diagnostics.md) and [ADR-0011](docs/adr/0011-versioned-training-diagnostics.md).
- Precision ML Workstation UI refinement: the Overview now leads with a compact
  record-count strip and recent-job table, followed by concise dataset and
  experiment lists. Dataset rows prefer recorded source filenames and retain
  the dataset hash; hash-shaped storage names use a neutral fallback. The
  workspace uses near-black surfaces, cool-neutral panels, Geist typography,
  and restrained indigo/violet action accents matching the current workstation
  reference while retaining its light-theme toggle. Sidebar, navigation, page
  sections, and tables share tighter spacing and hairline separators. Project
  routes load separately; the workspace dashboard and compact route chunk are
  covered by real Compose browser acceptance. A 1024px desktop breakpoint now
  stacks workspace panels and the pipeline tracker rather than compressing
  metrics into unreadable columns; the mobile search control no longer causes
  document overflow. The shared 513.01 kB JS chunk still exceeds Vite's
  500 kB advisory.
- Browser evidence and artifact refinement: EDA results now present recorded
  profiles, column quality, numerical summaries, categorical frequencies,
  target analysis, correlations, findings, and Decision Ledger entries in
  dedicated sections. Experiment workspaces distinguish frozen configuration
  from executed preprocessing and surface provenance only from persisted
  records. Training artifacts lead with downloads for the exact executed
  `training.py` and the manifest-verified model package.
- Self-hosted Geist variable fonts and a warm neutral/cobalt theme are used
  consistently across light and dark modes. Nested evidence remains inspectable
  without repeatedly nesting narrow key/value grids.
- Job result and artifact access: successful ingestion results resolve to the
  registered dataset by source SHA-256 and show bounded identity/schema
  metadata in the browser. Job pages expose only fixed, persisted artifacts;
  training downloads are manifest-verified and include the exact executed
  `training.py` plus a portable ZIP of the existing model package. Pickle is
  not automatically exported. Experiment details link matching training jobs
  only after package identity verification.
- Fixed completed ingestion result panels remaining in a skeleton state: the
  disabled typed-result query was pending but idle, while ingestion has no
  typed ML result endpoint. The UI now independently fetches the generic
  persisted job summary and provides explicit error and unavailable states.
- M6 result and artifact acceptance (2026-10-17): reproduced and fixed the
  stuck result panel for the original persisted ingestion job. Its result now
  includes registered dataset identity, dimensions, bounded schema and
  recorded ingestion telemetry, and opens the dataset directly. Job pages
  expose manifest-verified persisted artifacts, including the exact executed
  training script and a ZIP of the portable package. Browser-tested the
  original job after refresh, current Bike Sharing and Bank Marketing artifact
  access, real downloads, and the full PostgreSQL-backed M6 workflow with
  volume-preserving Compose recreation. M6 remains In Progress; hosted CI and
  durable trust invalidation for historical packages remain pending.
- Real-world dataset validation (2026-10-16): exercised all 12 discovered Adult,
  Bank, Bank Additional, Bike Sharing, CoverType, Iris, and Wine inputs through
  the real PostgreSQL-backed API/worker pipelines where supported. Added the
  measurements, data dispositions, limitations, and retest evidence to
  [the real-world dataset report](docs/benchmarks/real-world-datasets.md).
  The run exposed and fixed bounded CSV dialect handling, numeric-label EDA
  evidence serialization, multiclass coefficient diagnostics, generated
  semicolon prediction parsing, and stale API DNS resolution in the Compose
  web proxy. The original files remain unchanged; the White Wine supervised
  plan remains rejected because a target class has only five rows.
- Real-world browser retest (2026-10-16) found that a plan could be created
  after targetless EDA, missing leakage evidence and domain exclusions. The
  dataset screen now requires target-aware EDA, displays review signals, and
  passes explicit user-selected exclusions through the existing API and plan
  worker. Corrected Bike day and Bank full plans were reviewed, approved, and
  trained through the real browser/API/PostgreSQL/worker path; exact metrics
  and identities are recorded in the real-world dataset report.
- M6 Phase 4 UI refinement: added Tailwind CSS design tokens and local
  shadcn-style primitives, a responsive collapsible sidebar, breadcrumbs,
  persisted light/dark themes, accessible plan-approval and cancellation
  dialogs, compact workflow tabs, and expandable Decision Ledger rows. Existing
  routes and API operations are unchanged.
- M6 Phase 4 browser workspace and local deployment: added a React/TypeScript
  application over the existing API with dataset upload and EDA, frozen plan
  review and approval, worker-backed training, SSE job monitoring, verification,
  and prediction views. Added pinned Python/frontend container build inputs and
  PostgreSQL/API/worker plus optional web and development Compose profiles,
  sharing one persistent single-host Glassbox home volume. Phase 5 local
  acceptance is recorded below; hosted acceptance remains pending. On Windows
  11/Python 3.12, all 16 frontend tests, typecheck, lint,
  and production build passed. A real Playwright browser flow passed against
  Compose/PostgreSQL 16 through generated training; API restart and Compose
  recreation preserved jobs and datasets. Full pytest reported 583 passed,
  12 skipped, and 5 failures: four LightGBM resource-admission rejections and
  one HTTP-to-worker failure that passed in isolation. Details are in the M6
  milestone record.
- M6 Phase 5 local system acceptance: added a frozen deterministic 256-row
  fixture, an independent Chromium browser test, and a hosted Ubuntu/PostgreSQL
  16 Compose workflow. The real browser-to-worker flow passed through upload,
  EDA, exact-plan approval, generated training, package integrity verification,
  and eight-row raw prediction. SSE reconnected with `Last-Event-ID` after an
  API restart; queued cancellation stayed cancelled; API/worker/PostgreSQL/web
  containers were recreated without deleting volumes and retained records and
  artifacts. Real local PostgreSQL integration passed **9 tests**, the Phase 4
  smoke passed, and frontend checks/build/audit passed. Hosted CI has not run:
  the M6 commits remain unpushed. Full Python regression results are recorded
  in `docs/milestones/M6.md`: **584 passed, 14 skipped, 4 failed**. Two
  LightGBM cases failed closed under insufficient host memory; the HTTP worker
  flow and watchdog timing test passed focused reruns. No resource threshold
  was weakened. Local M6 acceptance passed; the milestone remains In progress
  until hosted PostgreSQL and browser workflows run.
- M6 Phase 3 HTTP service implementation: added an optional FastAPI/Uvicorn
  service factory over the existing SQLite/PostgreSQL queue, bounded request
  and upload bodies, path-safe CSV/Parquet uploads that enqueue ingestion,
  job, dataset, and experiment/run routes, worker-backed plan generation/validation/approval,
  approved training, package verification, prediction, safe result reads, and
  latest-snapshot SSE with reconnect IDs. Added `glassbox serve` while keeping
  workers separately managed, plus API docs and HTTP tests. This service has
  no authentication and is documented for localhost/protected-network use.
  Windows full pytest passed (590 passed, 10 skipped, 2 warnings); the seven
  PostgreSQL tests skip locally without the configured database URL.
  PostgreSQL hosted acceptance remains pending because the workflow changes
  are unpushed and no hosted run is available to inspect.
- M6 Phase 2 implementation: added a psycopg 3 optional service extra,
  versioned PostgreSQL queue migrations, JSONB job records, atomic
  `SKIP LOCKED` claims, bounded worker leases, ownership checks, idempotency,
  explicit safe-retry metadata, cancellation and expired-lease recovery.
  Added allowlisted worker execution for ingestion, EDA, approved generated
  training, package verification, and raw-input prediction; worker/job CLI;
  a real-PostgreSQL integration suite and PostgreSQL 16 hosted workflow.
  Windows SQLite end-to-end execution passes for all five workflows. The
  full Windows suite passed (580 passed, 11 skipped, 2 warnings); PostgreSQL
  tests were skipped locally and the hosted workflow has not yet run. M6
  Phase 2 remains in progress.
- M5 closure: hosted Ubuntu run
  [38878005806](https://github.com/sambaran01/Glassbox/actions/runs/38878005806)
  passed both clean-machine acceptance jobs on commit
  `27be2eeec066b70523397048cd9baf6c9efd0a1a`, including canonical T2,
  independent trainer T2, and the corrected target-free analyzer assertion.
  This supersedes the earlier pending acceptance entries below.
- M6 Phase 1: added a `JobQueue` protocol and persistent SQLite queue sharing
  the migrated metadata database. Jobs have finite JSON metadata, ordered
  atomic claims, worker-owned heartbeats and terminal updates, failure/timeout
  outcomes, and queued/running cancellation handling. Added migration and
  lifecycle/concurrency tests. The worker loop, PostgreSQL, API/SSE, UI, and
  Docker Compose are planned later M6 phases.
- M6 is now In progress under its existing roadmap contract: PostgreSQL
  metadata, `JobQueue`, FastAPI, SSE, minimal React UI, and Docker Compose;
  its existing exit criterion remains a full browser flow through the same
  core. M5's milestone status header now agrees with its recorded closure.
- Hosted Ubuntu run [38873459401](https://github.com/sambaran01/Glassbox/actions/runs/38873459401)
  on commit `e9d6b856f82f328234fe1946fea47bf8d71bf730` passed canonical clean-
  machine T2: all 1,200 validation prediction rows matched exactly (maximum
  absolute and relative difference 0.0) and all validation metric differences
  were 0.0 under the frozen tolerance. The separately installed
  `glassbox-example-plugins` 0.1.0 trainer completed its public generated
  training, raw prediction, integrity, and T2 lifecycle with zero prediction
  and metric differences. M5 is Done against its original exit criterion.
  The replay/plugin job concluded failure only in a supplementary analyzer
  assertion that expected an ingest column-name list instead of its documented
  numeric column count; the analyzer itself returned four namespaced feature
  results without target access. The verifier's JSON integrity-output fix
  passed. A one-line analyzer assertion correction is local and unpushed.

- Added the M5 v1 clean-machine acceptance contract, deterministic 6K-row
  binary fixture, bundle instructions, and a two-runner Ubuntu workflow that
  builds a canonical package and replays it with T2 on a separate hosted
  runner, then exercises the separately packaged trainer/analyzer plugins.
  Local Python 3.12.10 clean-environment T2 and plugin workflows passed with
  zero metric and validation-prediction differences. A portability issue found
  while preparing the bundle was fixed by omitting the host-local dataset
  storage URI from newly published `metadata/dataset.json`; dataset/schema
  identities remain intact. Full pytest passed (561 passed, 3 skipped, 2
  warnings), Ruff and strict mypy passed. The first hosted attempt
  ([run 38756308330](https://github.com/sambaran01/Glassbox/actions/runs/38756308330))
  failed at initial ingest because the jobs did not set the configured thread
  budget and Glassbox defaulted to four threads on a two-logical-CPU runner.
  The replay/plugin job was skipped. A local workflow correction sets the
  approved resource environment in both jobs; a successful rerun is still
  required before M5 can close. The rerun
  ([run 38869003793](https://github.com/sambaran01/Glassbox/actions/runs/38869003793),
  commit `dcc81cbc2d6ce352f50b6e263b242737cefdbdc6`) completed canonical
  generated training and package integrity, but failed when the workflow tried
  to parse the verifier's human summary as JSON. The replay/plugin job was
  skipped. The local correction writes the verifier's atomic JSON report with
  `--output`; the next hosted run (run
  [38870239528](https://github.com/sambaran01/Glassbox/actions/runs/38870239528),
  commit `93432e450992136c8b31145b9b648c335ffeaf57`) passed plugin T2 with zero
  metric and prediction differences but failed canonical prediction comparison
  on the validation score column. The verifier incorrectly reported the
  canonical T2 result as passed despite that failed check. The replay/plugin
  job also parsed a human integrity summary as JSON. Local corrections address
  status aggregation, mismatch diagnostics, and plugin JSON output; hosted
  canonical T2 acceptance remains pending.
- Added version-1 experiment presets and explicit portable `.pkl` export.
  Presets resolve through the existing planner (defaults, preset, CLI overrides,
  then capability/resource resolution), record content-hash provenance in the
  Decision Ledger and approval identity, and generate from the frozen plan.
  Existing EDA presets are unchanged. `glassbox presets list|show|validate`
  exposes built-ins and strict bounded YAML, including fast classification and
  regression plus bounded OOC SGD presets. Compatible in-memory sklearn
  pipelines and in-memory/OOC SGD packages can be exported after package
  integrity validation. The external JSON sidecar binds export metadata and
  SHA-256; `glassbox verify-pkl` never deserializes. Native LightGBM/XGBoost and
  unsupported transformations fail closed. Public classification, regression,
  and OOC SGD workflows exercise generated plan execution, package prediction,
  isolated trusted pickle prediction, and sidecar verification. Inference
  parity uses fixed `1e-6` numeric tolerances; a threshold-adjacent decision
  boundary may change a discrete label. M5 remains in progress pending clean-
  machine T2 reproduction and independent third-party trainer acceptance.
  Full pytest passed: 554 passed, 5 skipped, 2 warnings in 1011.06 seconds;
  Ruff check/format and strict mypy passed.
- Added M5 Part 2 entry-point plugin contracts for installed Glassbox trainers
  and analyzers. Metadata-only discovery powers `glassbox plugins list`; named
  inspection/validation loads only the selected trusted distribution. The
  existing trainer/analyzer registries and budgeted EDA scheduler are reused.
  Trainer plugin identity, installed distribution/version, capabilities, and
  structured config bind into plan/package identity; generated `training.py`
  uses a stable runtime adapter and existing resource admission/watchdog.
  Namespaced analyzers integrate with the existing result bundle. A separate
  installable CPU tree/numeric-summary example distribution is included. The
  current plugin trainer adapter supports in-memory non-search estimators only;
  OOC plugin modes fail closed. The independently installed example passed
  public discovery/validation, generated trainer execution, package prediction,
  T1/T2 verification, and namespaced EDA. Final local verification passed:
  536 tests passed, 5 skipped; Ruff check/format, strict mypy on affected
  modules, and changed-document link checks passed. M5 remained in progress at
the time of Part 2.
- Added the M5 Part 1 `glassbox verify` command. No tier defaults to offline
  SHA-256 integrity verification; explicit T1/T2/T3 requests never downgrade,
  require exact registered input identity and internally consistent approved
  plan evidence, and execute generated training through existing resource
  admission and process-tree watchdog handling. In-memory and colocated
  out-of-core single-model replay are supported; search rung replay remains
  missing evidence. Reports are versioned JSON with stable result categories
  and exit codes. The current replay scope reports missing evidence for T1 full
  prediction comparison when only a bounded preview is packaged. Public T1/T2/
  T3 and out-of-core SGD T2 fixtures pass. Full pytest passed (531 passed,
  5 skipped); Ruff, strict mypy and changed-document link checks passed. M5
  remains in progress.
- Added the M4 final acceptance harness and froze the v1 2M-row binary SGD
  specification. The clean-tree Windows 11/Python 3.12.10 generated OOC run
  completed 2,000,000 rows under the existing 2 GiB planner/watchdog settings;
  the full-scale actually in-memory ordered `partial_fit` reference matched
  within predeclared tolerances. Concurrent sampled process-tree RSS was
  536.30 MiB, package integrity/raw prediction/isolated replay passed, and the
  full suite passed 527 tests (2 skipped). The original 2M M4 criterion is
  measured as passed for SGD on this configuration. The user reports the
  Ubuntu/POSIX integration job passed (run `38716262384`, job `116359572214`);
  its commit and test-count metadata were unavailable for independent
  verification. M4 is closed within this documented scope. See [the final
  acceptance audit](docs/audits/m4-final-acceptance.md).
- Added a focused Ubuntu/Python 3.12 CI job for POSIX coordination, process
  watchdog, shard iteration, generated SGD/LightGBM/XGBoost training, replay,
  cache cleanup, and out-of-core search. The successful run is user-reported;
  see the acceptance audit for the run link and limits on independently
  verified metadata.
- Added M4 Part 7 bounded approval-bound successive-halving search for
  out-of-core SGD, LightGBM, and XGBoost binary classification/regression.
  Fixed versioned grids cap search at four candidates/eight rungs; generated
  sequential isolated trials bind verified shard/split identities, training
  budgets, resource limits and selection policy. Promotions retrain from
  scratch, test evaluation is deferred until winner selection, and XGBoost
  caches are isolated per trial. Full pytest passed (525 passed, 2 skipped);
  Ruff and strict mypy passed. The clean-tree Windows 11/Python 3.12.10 5K
  benchmark on `866fe8da152c68cc88761e745bb6675d80375729` measured three
  generated public lifecycles at 456.09–466.81 MiB process-tree RSS; details
  are in [the benchmark record](docs/benchmarks.md#m4-part-7--clean-tree-out-of-core-search-2026-10-15).
- Added M4 Part 6 approval-bound training mode planning. New plans can request
  `auto`, `in_memory`, or `out_of_core` for an explicitly selected registered
  trainer; the planner records capability, estimate, budget, planning-time host
  RAM/scratch snapshots, reason, and rejected alternatives in the Ledger and
  executable plan identity. Generated execution uses the frozen resolution
  and fails admission rather than switching. Legacy plans retain their prior
  behavior. Mode selection remains limited to the supported registered
  trainers; out-of-core search, Linux/POSIX verification, scale calibration,
  and the 2M-row M4 exit criterion remain outstanding.
- Added M4 Part 4 explicit approved XGBoost external-memory training for binary
  classification and regression using XGBoost 3.1.1's public `DataIter` and
  `ExtMemQuantileDMatrix` CPU histogram path. Generated execution reuses the
  incremental numeric preprocessor, admits native-memory and scratch-disk
  estimates, writes isolated disposable cache pages, evaluates validation in
  batches, and publishes a UBJ package for portable raw-input inference and
  isolated replay. Native memory remains an estimate rather than a hard bound;
  out-of-core search and the 2M-row exit benchmark remain outstanding.
- Added M4 Part 1 bounded Parquet shard writing and repeatable Arrow `BatchSource`
  reads, with dataset/split/partition identities, per-shard integrity checks,
  resource caps, full-dataset CLI sharding, and conservative owned-stage
  recovery.
- Added M4 Part 2 approved generated out-of-core binary SGD classification and
  regression with deterministic multi-pass `partial_fit`, streaming
  train-only mean/scale/missingness state, admitted batched validation,
  integrity-bound package inference, and a clean-tree 10K reference benchmark.
  LightGBM, XGBoost out-of-core training, out-of-core search, automatic mode
  selection, and the 2M exit criterion remain outstanding at that Part 2
  verification point.
- Added M4 Part 3 explicitly approved out-of-core LightGBM binary/regression
  training through verified shard-backed `Sequence`, bounded deterministic
  row-group caching, conservative native Dataset/histogram admission, frozen
  incremental preprocessing, batched validation metrics, portable inference,
  and isolated generated replay. LightGBM Dataset construction is not claimed
  to be fully streaming; XGBoost, search integration, and the 2M-row criterion
  remain outstanding.
- Added `glassbox features recommendations list/import` to validate discovery
  artifact integrity and exact EDA provenance, review mapping eligibility, and
  import only explicit recommendation IDs into a new pending plan draft.
  Imports retain source plans, record operation/evidence provenance in the
  Decision Ledger, and require the existing plan approval gate before generated
  training or search can execute the operations.
- Added M3 Part 5.2 adversarial lifecycle coverage across approved generated
  training/search, package inference, dense/sparse export, contamination audit,
  validation utility, offline reports and isolated replay.
- Fixed a transient Windows coordinator owner-metadata replacement race with a
  bounded retry; added a regression test and repeated simultaneous-start checks.
- Normalized explicitly offset datetime strings to UTC in fitted cleaning state;
  naive datetime inputs remain naive and do not acquire a machine timezone.
- Fixed packaged export model loading to resolve the package's bundled
  preprocessing module after manifest verification. Utility evaluation now
  consumes generated `run_info` instead of loading the estimator in the host.
- Added owned staging recovery under the existing per-home coordination lock
  for interrupted feature exports; ambiguous directories remain untouched.
- Added bounded `glassbox features audit-partitions` for exact predictor-row duplicate/overlap groups across caller-supplied existing partitions, with collision confirmation, resource preflight, stable partition provenance, integrity-hashed no-overwrite artifact, and aggregate Decision Ledger evidence. The audit is diagnostic only and never changes row membership or reads targets.
- Added M3 Part 5.1 adversarial coverage for train-only cleaning/search-rung statistics, datetime and categorical edge handling, exclusions, sparse export integrity/failure paths, utility-comparison fairness boundaries, approval invalidation, and bounded partition contamination.
- Added strict approval-bound M3 cleaning with train-only imputation, explicit invalid/infinity/bounds handling, frozen JSON fitted state, search-rung isolation, raw-input inference, and Decision Ledger evidence. Cleaning preserves rows; deduplication and target cleaning are unsupported.
- Added `glassbox features export` for manifest-verified portable packages, with chunked dense Parquet or capped assembled sparse CSR NPZ, preserved row order, schema/lineage sidecar, integrity verification, atomic publication, and Ledger records.
- Added validation-only `glassbox features evaluate`, running baseline and approved engineered arms through isolated generated training scripts on the same plan split/model settings. Added integrity-hashed comparison artifacts, per-arm failures/measurements, Ledger evidence, and offline report attachments for utility and export artifacts.
- Added clean-tree 5K Part 5 lifecycle evidence on `db9ae466bbe3c52df36326cb5839200792b8c5b0` and regression coverage for cleaning-only execution, package replay, exports, utility comparisons, approval hashes, and report attachment validation.
- Added approval-bound M3 Part 4 feature engineering for generated training and successive-halving scripts: explicit transformation/output schemas, per-rung train-only fitting, safe fitted-state and lineage packaging, raw-input package prediction, report evidence, and Ledger execution records. Advisory discovery/selection is not auto-applied; Mode B learned selection remains deferred.
- Added approved-plan integration coverage for two-rung feature fitting, exact output selection, package prediction, manifest validation, isolated training/search replay, and offline report rendering.
- Added strict version-1 advisory feature-selection configuration and JSON evidence artifacts with canonical integrity identity, lineage, resource estimates, and train partition provenance.
- Added training-only constant/near-constant checks, bounded Pearson redundancy groups, seeded classification/regression univariate scoring, and optional fitted-estimator permutation diagnostics. Validation importance remains diagnostic-only; excluded, target-derived and leakage-warned features cannot be automatically retained or removed based on association scores.
- Added `glassbox features select` for explicit training Parquet input and restored Part 2 fitted state, with Decision Ledger records and overwrite-protected artifact publication; no training, test access, plan mutation, or generated-script changes.
- Added focused sparse/dense, statistical reference, leakage-boundary, deterministic artifact, permutation metric and CLI tests plus a clean-tree 7,500-row transform/selection/replay benchmark.
- Added a versioned explicit feature transformation spec and train-only fit/immutable transform engine for numerical scaling/logging/clipping/binning, categorical one-hot/frequency/rare/ordinal/hashing, datetime parts, and missingness indicators. Added leakage/exclusion checks, deterministic lineage, bounded sparse/dense estimates, integrity-checked JSON state, and `glassbox features transform` for explicit Parquet partitions.
- Added focused train/validation isolation, transform replay, malformed spec, resource cap, CLI and fit-state tests, plus a clean-tree 7,500-row transformation benchmark.
- Added advisory `glassbox features discover` from saved EDA evidence, with strict versioned recommendation models, dataset/schema/configuration/evidence identities, deterministic ranking factors, bounded transform families and output width, leakage/exclusion propagation, and per-candidate Decision Ledger records. Discovery never scans source rows, fits transforms, trains models, or edits an approved plan.
- Added deterministic feature-discovery core, fingerprint/resource/security tests, synthetic 5K CLI EDA-to-recommendation coverage, and `benchmarks/feature_discovery.py`.
- Added per-`GLASSBOX_HOME` OS-backed coordination for resource-intensive/shared-state CLI operations, atomic diagnostic ownership metadata, bounded/immediate contention handling, resource admission events, and a nested-child policy. Added conservative startup recovery for owned ingest, dataset, and package staging; ambiguous paths are preserved, and package manifests are verified before atomic publication.
- Added Windows subprocess fault-injection coverage for simultaneous operations, exception/forced-termination lock release, corrupt/stale diagnostic metadata, independent homes, resource rejection, staging recovery, reparse-point refusal, completed publication, and generated-training child behavior. Extended the plan-gate benchmark with lock/admission/recovery and host-memory measurements.
- Added a strict, versioned YAML plan export from canonical experiment configs; safe duplicate-key/alias/tag rejection; typed override validation; Decision Ledger lineage; and deterministic hash-bound approval/invalidation.
- Added `glassbox plan-validate`, `plan-approve`, `plan-override`, and `run --plan`; approved execution checks dataset/schema identity and resource feasibility before generated training and records resolved config hashes in the package manifest and offline report.
- Added 5K-row approval-gate, manifest, and isolated generated-training replay coverage plus `benchmarks/plan_gate.py` for reproducible wall-time/process-tree RSS measurements.
- Added self-contained offline HTML reports for EDA and experiment evidence, with searchable Decision Ledger, quality/leakage, association, model/search, evaluation, resource, and reproducibility sections.
- Added `glassbox eda --save-evidence` and `glassbox report --evidence/--experiment`, schema-checked evidence loading, validated Ledger records, safe HTML/JSON escaping, canonical report identity, and explicit 20 MiB input / 40 MiB output bounds.
- Added deterministic renderer/security/partial-package tests, generated-package manifest smoke coverage, and measured 50/150/500-column evidence rendering.
- Added a portable generated `source/search.py` coordinator for successive-halving packages; Glassbox now executes that same script for the original search and packages its frozen search plan, all rung scripts, replay results, requirements, and candidate eligibility evidence.
- Added isolated full-search replay coverage comparing candidate decisions, nested training subset identities, bootstrap validation results, winner, lockbox metrics, original string labels, and held-out predictions.
- Added candidate-level failure classification and recovery coverage for invalid outputs, non-finite metrics, timeouts, resource rejection, exhausted overall budgets, later-round failures, and child-process cleanup.
- Added deterministic resource-aware successive-halving experiments, bounded Random Forest and HistGradientBoosting trainers, percentile bootstrap confidence intervals for supported validation and final test metrics, CLI controls, and a 10K/50K/100K benchmark scenario.
- Added M2 Part 3 review-only leakage screening with configured name patterns, train-partition statistical checks, validation-only single-feature probes, and explicit user exclusions.
- Added deterministic temporal and group-aware split strategies to the shared split core and generated training/evaluation artifacts, including partition identities and package prediction coverage.
- Added clean-tree lightweight leakage, temporal split, and group split benchmarks at 10K/50K/100K rows and 2 GB/3 GB budgets.
- Added deterministic split-identity digests to leakage probes and bumped the analyzer version to invalidate prior cached results.
- Added deterministic datetime, target, data-quality, and bounded cross-type association analyzers on the existing EDA scheduler and DataEngine, with Decision Ledger planning evidence and CLI analyzer selection.
- Added CLI sentinel-value configuration (`--sentinels-json`) and projected deterministic `DataEngine.sample_columns` for bounded analyzer samples.
- Added independent and combined advanced EDA benchmark scenarios with cold/cache-hit measurements at 100K, 1M, and 2M rows and 2 GB / 3 GB budgets.

### Fixed
- Fixed the project workspace's competing 6/12-column breakpoints, which
  reduced the Decision Ledger to 116px at 1024px, and separated the primary
  workflow stack from the evidence stack so expanded findings no longer create
  empty gaps beneath model cards. Evidence now uses responsive label/value
  grids; the project view remains single-column through 1280px and uses the
  12-column bento layout on wider screens.
- Tied project metrics, model ranking, and pipeline stage status to the
  persisted target used by each approved plan and training result. Historical
  weekday classification scores and package artifacts are now labelled as
  historical when the project target is `casual`; they are not shown as
  `casual` model results. Cleaning and evaluation are not marked complete
  without their own persisted evidence.
- Fixed EDA histogram axes that displayed quantile probabilities as values.
  The charts now use the recorded histogram edges and label the displayed
  percentile range.
- Added bounded pairwise numeric sum/difference screening for near-exact
  target identities. It emits CRITICAL review evidence and Decision Ledger
  records but never changes feature eligibility; explicit exclusions and
  acknowledgement remain required.
- Fixed the tablet dataset identity strip overflowing the viewport by moving
  its hash into a bounded, truncated row while preserving the full value in
  the title. Restored the mobile drawer's vertical navigation order so links
  no longer appear below the footer. Added real-browser coverage for responsive
  page width, ledger readability, drawer open/close, theme, and bento balance.
- Avoided two unnecessary project-page artifact requests: historical
  diagnostics are not downloaded when their target does not match the project,
  and the packaged training Ledger is not loaded when the persisted EDA Ledger
  already supplies the decisions being shown. Browser measurements fell from
  16 to 14 unique API paths; no latency improvement is claimed because local
  response times varied between runs.
- Updated the existing Playwright workflow smoke to select the target through
  the real column dropdown. Its live Compose/PostgreSQL/worker run completed
  ingestion, target-aware EDA, plan validation and approval, and generated
  training on a separate deterministic small dataset.
- Corrected M3 Part 5 benchmark labeling: the 50.3975157-second / 488,996,864-byte process-tree measurement covers one lifecycle pytest command, not the full suite. The original full suite summary was 437 passed, 2 skipped in 543.42 seconds; it had no captured whole-suite RSS.
- Corrected model-search memory calibration reporting to identify runner-shared source-hash phase mismatches instead of treating those Dummy worker rows as equivalent per-process comparisons; the 70% estimate gate and 85% watchdog remain unchanged.
- Calibrated datetime planning time against the recorded M2 Part 2 measurements; leakage screening now prioritizes explicitly configured and target-derived feature names within its cap.
- Corrected benchmark output mapping for split operation timing, processed rows, and leakage sample fractions.
- Corrected bounded correlation evaluated-pair accounting and bumped advanced analyzer versions so stale cached results are invalidated.

### Audit
- Measured M3 Part 1 saved-evidence discovery on clean commit `db7a1679db23d00b4094e7ca15e084ad88deeda7`: 10K rows with 50/150/500 evidence columns took 0.03170759999920847 / 0.11448830000153976 / 0.35946830000466434 seconds in discovery; process-tree peak RSS was 62.265625 / 77.18359375 / 88.7265625 MiB. No analyzers reran and no models trained. Full data are ignored under `benchmarks/results/audit/m3-feature-discovery.json`.
- M3 Part 1 final suite: 402 passed, 2 skipped in 479.58 s; Ruff check/format and strict mypy on the feature package and changed CLI module passed. One existing scikit-learn single-label confusion-matrix warning remains.
- M2 Part 7.1 clean-tree reliability verification on `8e35d02b3b150408412927ab57dd5b59adcd80d2`: 5K EDA/approved training/replay plus successive halving completed in 37.7149666999976 s at 445.0859375 MiB process-tree peak RSS; lock acquisition 0.0 s as recorded, resource admission 0.014999999999417923 s, staging recovery 0.02430669999739621 s; manifest and replay comparisons passed. Full pytest: 392 passed, 2 skipped; Ruff and strict mypy passed.
- M2 Part 6 plan-gate measurement on code commit `7abcbaeed1cbea66aa50d2bbd411a122db667ec5` (documentation-only working-tree changes): plan generation 0.484793 s, validation 0.103037 s, approval 0.124890 s, approved 5K-row execution 9.178773 s, isolated generated replay 2.695668 s, total 16.660677 s, peak process-tree RSS 413.695 MiB. Plan identity, replay validation metrics/predictions/partition identity, and manifest verification matched.
- M2 Part 6 final verification: 368 passed, 2 skipped in 477.32 s; Ruff check and format plus strict mypy for affected source passed. The single-label confusion-matrix warning is existing sklearn behavior.
- Recorded M2 Part 3 synthetic measurements on clean commit `cef661c71fc24435e503a2b51af74fd49483284`: all 36 lightweight operations succeeded; peak process-tree RSS was 245.5 MiB. Bounded Lending Club leakage screening completed at 2 GB without training, and `%b-%Y`/identifier metadata evidence is recorded. H3 training remains partially verified and resource-blocked.
- Final M2 Part 3 verification: 314 passed, 2 skipped in 391.92 s; Ruff check/format and strict mypy passed. Generated temporal/group training replays preserved validation metrics and partition identities; package predictions matched exactly on 20 test-only rows per strategy.
- Recorded the clean-tree M2 Part 2 synthetic benchmark grid and bounded Lending Club EDA findings; H3 remains partially verified and resource-blocked.
- Final verification passed: 301 tests passed and 2 were skipped; Ruff check/format and strict mypy passed.

### Audit
- Added a measured H3 host-memory gate and completed all 16 Lending Club binary plans. Eight original multi-model runs were resource-skipped with exact preflight requirements. Two independently safe dummy runs, their held-out predictions, manifests, and exact generated-source replays were measured.

### Fixed
- Invalidated legacy classifier sampling caches that lack current date-ambiguity evidence; a real-data H3 plan now completes instead of raising `KeyError`.
- Generated dummy package prediction now applies the saved validation threshold, matching validation and lockbox label decisions.
- Folded sparse CSV reject discovery into the typed conversion pass, preserving the sparse-row ledger and final row count while removing redundant full-file reads; ingest now honors configured memory settings.

### Added
- Added the `ingest_csv_real` harness scenario, a 2M-row synthetic CSV ingest measurement, and `scripts/schema_oracle.py` for measured full-file DuckDB schema comparisons.

### Audit
- Recorded clean-tree Lending Club ingest regression measurements and the schema oracle; the optimized ingest measured 79.073 s / 1,440.2 MiB, and the only type difference was `id` (`VARCHAR` in DuckDB, `BIGINT` in Glassbox) explained by removed sparse summary rows.

### Added
- Added exact DuckDB histogram, multi-fence outlier, MAD and exact/sampled category statistics for EDA.
- Added the M2 analyzer protocol/registry, budget-aware planner, failure-isolated scheduler, hash-keyed result cache, numerical and categorical analyzers, and `glassbox eda`.
- Added a deterministic 20,000-row AnalysisBundle golden fixture and EDA benchmark scenarios.
- Calibrated numerical and categorical EDA time estimates with measured per-analysis overhead and row-column scan rates.
- Recorded clean-tree EDA measurements for 100K–2M rows at 2 GB and 3 GB, with exact-vs-sampled error and cost-estimate validation.

### Fixed
- Problem detection now excludes null and whitespace-only labels from observed classes, counts dropped rows, and names every rare class in actionable errors
- Added SQL-free filter parsing and streamed `glassbox derive` with safe projections, glob expansion, immutable dataset lineage, dry-run and same-spec idempotence
- Plan/run now expand exclusion globs and UTF-8 exclusion files against the actual schema; explicit inclusion takes precedence and targets remain protected
- Memory fit failures and `plan --explain-memory` now include feature-group widths, byte estimates, raw-frame estimates, largest column costs, the 70% limit and suggestions
- Cached classifier evidence and final classifications now avoid repeat sampling/date parsing/cardinality scans on profile cache hits
- Generated feature loading now normalizes common string booleans (`Y/N`, `yes/no`, `true/false`, `1/0`) without losing nulls

### Audit
- Added a clean-tree H3 Lending Club matrix runner and report. All 24 per-operation RAM preflights reached 20 checks and skipped before Glassbox launch; no model metrics or artifacts were produced. Recorded RAM/swap, exact full-data class counts, and the expanded 35-column exclusion list. Results are in `docs/audits/lending-club-model-runs.md`; JSON stays git-ignored.
- Measured a fresh Lending Club ingestion (2,260,668 rows; 184.35 s; 1,911.2 MB peak RSS), profile (71.35 s; 910.7 MB), and full/binary EDA runs; the source contains 33 sparse summary records meeting the configured rule, not the four assumed in the task
- Batched sparse rejected-row discovery into one streaming scan and added the full-data categorical analyzer timing as a cost-model validation point
- Real-data training/package matrix remains unrun because available physical memory was below the requested budgets plus safe Windows headroom; ingestion and profile targets remain unmet

### Fixed
- Lending Club ingestion now detects only contiguous low-fill trailing summary rows, preserves strict middle-row handling, records footer/null-token evidence, and retries named columns as VARCHAR instead of widening the file
- Added source-hash/options fast re-ingest, lenient malformed-row reporting, UTF-8-safe/control-escaped CLI output, bounded profile/dataset/ledger tables, and stderr progress with cancellation cleanup
- String date classification records deterministic strptime formats, parse coverage and ambiguity, and generated preprocessing uses the same recorded format

### Benchmarks
- Re-measured Lending Club ingestion and profiling on the real 2.26M-row file; default profile budget still fails at 2 GB, while a configured 3 GB profile completes. Full-file type comparison found twelve sparse columns that require a larger inference sample to infer as numeric.

### Fixed
- Linear preprocessing now quantile-transforms only profiled heavy tails using a deterministic 100,000-row fit cap, fits transformer groups without a full throwaway matrix, and transforms in bounded float32 batches; wide one-hot output remains sparse
- Recalibrated peak-RSS components against generated subprocess measurements, retained the 70% planning guard, and reduced process-tree watchdog sampling to 100 ms with per-stage RSS and overshoot reporting
- End-to-end benchmark tables now keep AP cells aligned when a trainer fails and include per-trainer memory estimates and measured peaks
- Included full-source hash verification cost in the dummy trainer memory estimate; generated training removes estimator-only dataset metadata before estimator construction

### Benchmarks
- Re-recorded the clean-tree end-to-end matrix at 100K, 500K, 1M and 2M rows with 2 GB and 3 GB budgets (three 2M repeats per budget). All 12 runs succeeded, all memory estimates fell within 1.0-1.6x of measured trainer peaks, and no run exceeded the 85% watchdog threshold. A 2M package-source replay reproduced validation metrics exactly.

### Added
- Added a reproducible, subprocess-measured Lending Club real-data audit and evidence report covering ingestion, profiling/classification, planning, leakage signals, usability, and failed end-to-end attempts; source and derived data remain uncommitted.

### Fixed
- Linear preprocessing now bounds heavy numeric tails and scales datetime and frequency-encoded features; generated LogisticRegression uses deterministic LBFGS with a higher iteration limit and records convergence diagnostics
- Generated dummy training reads only labels and row indices, skips feature preprocessing, and packages explicit no-feature metadata; dummy package prediction ignores feature values
- Generated LightGBM training uses the supported `eval_X` / `eval_y` validation arguments
- Updated the linear preprocessing golden fixture for the intentional robust-scaling output change

### Added
- M1 generated-then-execute artifact templates and AST/import checks; generated training, preprocessing, evaluation and chunked prediction programs use JSON-only experiment data
- Process-tree RSS watchdog and timeout runner, validation-only experiment orchestration, one-time final test evaluation, package manifest, and `glassbox run` / `glassbox predict`
- End-to-end benchmark worker scenario and reporting for generated experiment runs

### Fixed
- Validation F1 threshold tuning now uses sorted cumulative counts instead of rescanning predictions at every score, avoiding quadratic work on large validation splits
- Generated training output now writes the Arrow preview through `pyarrow.parquet.write_table`; portable RSS collection handles Windows process handles and Unix `resource`
- Subprocess output draining now captures progress from short-lived children and process-tree liveness checks tolerate exited descendants

### Added
- M1 experiment specifications with canonical config hashes; Dummy, Logistic/Ridge, and deterministic LightGBM trainer implementations and rendered-constructor parity
- Self-contained classification/regression metrics, validation-only threshold tuning and run comparison, one-use test lockbox evaluation, and experiment/run metadata tables
- `glassbox models list`, `glassbox experiments list`, and `glassbox experiments show`; training benchmark scenarios and reporting

### Benchmarks
- Recorded the corrected 100K, 1M and 2M generated end-to-end matrix on clean code commit `62b46fe`, including per-model validation AP, Logistic iteration/convergence status, RSS, stage times and exact package-source round-trip; Logistic watchdog failures and over-budget RSS are retained in the results
- Recorded the clean-tree M1 end-to-end matrix: 100K, 1M and 2M rows at 2/3 GB, three repeats at 2M, process-tree RSS and per-run stages; added exact 2M package-source round-trip results to `docs/benchmarks.md`
- Recorded clean-tree Dummy, Logistic, and LightGBM training runs at 100K-2M rows and 2/3 GB, including three 2M repeats, training stages, validation metrics, memory estimates, and mode/row counts in `docs/benchmarks.md`

### Added
- Calibrated peak-RSS preprocessing estimate, deterministic sampled training mode, selected-row DuckDB reads, and plan budget/include/exclude flags
- Stage timings and object-size diagnostics for preprocessing benchmarks; plan, load and fit stages now report separate operation times
- M1 problem detection, immutable problem/split specs, deterministic train/validation splitting with one-use test lockbox, linear/GBDT preprocessing planners and builders, train-fitted portable transformers, projected feature loading, and `glassbox plan`
- Preprocessing benchmark scenarios for planning, projected loading, and train-only fit/transform across linear and GBDT profiles

### Fixed
- Replaced the output-matrix-only memory estimate with a baseline/raw-frame/transformed-matrix/transient/safety component model; fitting is capped at 70% of the budget
- Preprocessing benchmark fit scenarios now split before feature conversion, load only the selected train rows, and release each split after its transform
- Linear boolean features now convert to float32 before imputation, avoiding scikit-learn's unsupported boolean input while preserving nullable booleans for GBDT
- Converted nullable booleans through a train-independent float32 transformer before linear imputation; full pipeline tests cover `pd.NA` values

### Benchmarks
- Recorded clean-tree stage-accurate preprocessing plan, feature-load and train-only fit/transform runs for linear and GBDT at 100K-2M rows and 3 GB/2 GB budgets; the run exposed transient fit RSS above the in-process stage snapshots and memory-estimator underestimates, recorded as unresolved risks

### Fixed
- Clamped approximate distinct estimates to each column's non-null row count, corrected high-cardinality validation to compare exact counts with the uniform-occupancy expectation, and added 20K profile/classification golden fixtures
- Reduced classifier sample materialization with Arrow frequency counts over one deterministic sample; cached derived classifier evidence and identifier-excluded duplicate counts so an unchanged profile cache hit performs no engine query
- Skipped the full-row duplicate scan when an exact complete column proves every row unique
- Added per-stage profiler wall/RSS measurements and pinned those timing fields outside the golden profile comparison
- Corrected the validator's high-cardinality expectation using uniform occupancy (the generator remains uniform); identifier classification still requires the configured exact unique-ratio threshold, and approximate distinct values are capped at non-null rows

### Added
- M1 profiling benchmarks for 100K-2M rows at 3 GB and 2 GB, including 2M repeats, cache-hit timing, and metadata-role validation; recorded in `docs/benchmarks.md`
- M1 profiler and column classifier: batched typed aggregates, profile-only cache, deterministic classification, role overrides, and profile CLI output
- Exact DuckDB top-value APIs and extended skew, kurtosis, zero/negative, and string-length aggregates; batched ledger appends
- M1 metadata and Decision Ledger: append-only validated decisions, override history, safe Markdown/HTML rendering, SQLite persistence with packaged Alembic migrations, ingestion registration, and `glassbox datasets list` / `glassbox ledger show`

### Fixed
- Bounded dataset-hash memory by disabling PyArrow Parquet pre-buffering; added hash identity and bounded-memory regression tests

### Changed
- Added validated `duckdb_memory_fraction` configuration (default 0.7, range 0.3-0.9) and applied it consistently when configuring DuckDB
- Raised the supported ResourceBudget minimum to 2 GB after the 1 GB sweep did not meet the success and 85% RSS criteria; recorded clean-tree memory calibration results

### Added
- M1 ingestion: magic-byte input validation, streaming CSV-to-Parquet conversion, typed type-fallback decisions, content hashes, and atomic local dataset registration
- `DatasetStorage` protocol and hash-named `LocalDatasetStorage`, plus `glassbox ingest PATH`
- Ingestion and dataset-hash benchmark scenarios with clean-tree measurements for 100K-2M rows at 3 GB, 1 GB, and 0.5 GB

### Changed
- Enforced the 0.5 GB minimum resource budget and added configurable input-size and disk-space limits
- Documented the optional lower DuckDB buffer limit used by subprocess runners; `DuckDBEngine` keeps its original default of using the full budget
- Closed M0 with clean-tree 1M/2M scan results, low-memory stress measurements, exact distinct-count accuracy results, baseline RSS measurements, and documented memory-limit policy

### Fixed
- Added scalar SQL duplicate-row counting with NULL-equal semantics and mapped DuckDB out-of-memory exceptions to `MEMORY_LIMIT`
- Corrected correlation validation to allow undefined values only for constant or near-constant columns and fixed reverse-direction symmetry lookup
- Recorded and detected real DuckDB spill files during exact duplicate scans at 1 GB, 0.5 GB, and 0.25 GB

### Added
- M0 benchmark verification: 50 ms DuckDB temp-directory spill sampling with a 1 MiB threshold, dataset result validator, and 1M/2M low-memory stress measurements
- Benchmark audit fix: capture up to 1 MiB of worker stdout so full `corr_matrix` JSON is parsed; invalid or truncated worker output is now a failed run instead of a default-success result
- M0 benchmark harness with process-tree resource measurement, eight DuckDB scan scenarios, environment capture, memory-budget sweeps, generated report, benchmark CI workflows, and recorded results
- M0 synthetic dataset generator: chunked deterministic Parquet output with mixed columns and ground-truth metadata sidecars
- M0 DataEngine: safe identifier quoting, validated Parquet and aggregate types, protocol, configured DuckDB scans, aggregation, deterministic sampling, and Arrow projection
- M0 foundations: dependency files, package metadata, version CLI, core budget/settings/errors/JSON logging, and unit tests
- Project design documentation (vision, requirements, architecture, ADRs)
- Repository skeleton, AGENTS.md, STATE.md, ROADMAP.md, DEMO.md
# Unreleased

- Include hash-pinned Ruff in the service runtime image because plan-aware
  training formats generated source with Ruff; preserve formatter stderr in
  failures so worker diagnostics identify setup errors.
- Make the quiet-run failure regression use an explicit one-thread budget,
  avoiding assumptions about the CI runner's CPU count.
- Complete F1-D varied-model acceptance through durable SQLite API/worker jobs
  and system-Chrome reports for binary, multiclass, and regression tasks;
  verify exact row transitions, row pagination, provenance hashes, binary F1-B
  segment navigation, and refresh without resubmission. Correct paired segment
  membership ordering and percentage rounding found during live acceptance.
- Render regression absolute-error quantiles as labeled percentile/value summaries in the Failure Lab.
- Add strict, safe version-1 `quick`, `thorough`, and custom YAML EDA presets;
  preserve explicit CLI overrides and record resolved preset identity in
  AnalysisBundle metadata and the Decision Ledger.
- Recover corrupt analyzer cache entries by recording the invalidation and
  recomputing, and publish completed experiment packages atomically from a
  sibling staging directory.
- Extend the approved-plan lifecycle tests through EDA evidence/report and
  record a clean-tree M2 reliability workflow benchmark. M2 remains in progress
  while hard-kill recovery, concurrent-run policy, and cloud-scale checks remain.

- Encode classification labels as stable integer indices in generated training
  and map predictions/probabilities back to original class labels.
- Remove sparse typed-rejection summary records and promote fully numeric
  VARCHAR columns with strict, leading-zero-safe evidence.
- Use dual salted row hashes for duplicate detection on wide tables, avoid
  repeated dataset hashing across model runs, and exclude Python bytecode from
  package manifests.
- Apply Miller-Madow correction to sampled entropy and recalibrate analyzer
  time estimates.
- Improve profile summaries for tiny nonzero null rates and target null counts.
