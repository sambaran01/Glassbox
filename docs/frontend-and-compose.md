# Browser workspace and local deployment

M6 Phase 4 adds a browser client over the existing FastAPI service. The
frontend does not contain Glassbox analysis or training implementations.
Uploads, EDA, plan generation, validation, approval, training, verification,
and prediction continue through the API, durable queue, separate worker, and
existing core workflows.

## Local Compose startup

Install Docker Desktop with the Linux container engine and Compose v2. Copy
`.env.example` to `.env` to customize ports and local resource settings. The
defaults are for a throwaway local deployment and are not production secrets.
All published ports bind to `127.0.0.1`.

Relevant settings include `GLASSBOX_DATABASE_URL`, `GLASSBOX_HOME`,
`GLASSBOX_API_UPLOAD_LIMIT_BYTES`, `GLASSBOX_API_MAX_REQUEST_BYTES`,
`GLASSBOX_API_SSE_POLL_SECONDS`, and the explicit comma-separated
`GLASSBOX_API_CORS_ORIGINS` allowlist. The default CORS list is empty for the
same-origin static UI. The Vite dev server proxies `/api` through the Docker
network to the API.

If the local PostgreSQL host port is unavailable, set `POSTGRES_PORT` in the
shell or `.env` (for example `55432`). The API and worker still connect to the
Compose PostgreSQL service on its internal port 5432.

Start PostgreSQL, API, and worker without the browser:

```powershell
docker compose up --build
```

Start the browser UI with the same services:

```powershell
docker compose --profile web up --build
```

Open `http://127.0.0.1:4173`. The static web image proxies `/api` to the API
service and serves browser routes through the single page application entry.

For frontend development with Vite hot reload:

```powershell
docker compose --profile dev up --build
```

Open `http://127.0.0.1:5173`. The dev profile mounts frontend source files;
changes to dependencies or build configuration require rebuilding the image.

`docker compose ps` shows PostgreSQL and API health. Compose deliberately does
not report the worker as healthy: no health signal currently verifies that it
can claim work. The worker starts only after PostgreSQL is healthy, the shared
artifact home is initialized, and the API readiness check confirms queue
connectivity and migration completion. A database outage makes the API
unready; configuration never falls back silently to SQLite.

The API has no authentication or user authorization. The local profile is
appropriate only for a trusted developer machine or a separately protected
network. Do not expose the API or web interface to the public internet. CORS
does not provide authentication.

## Persistence and storage boundary

Compose uses named volumes `postgres-data` and `glassbox-home`. The PostgreSQL
volume holds durable queue jobs. The `glassbox-home` volume holds registered
dataset metadata, upload contents, EDA and training artifacts, and package
results. API and worker mount this exact home at `/var/lib/glassbox`; an
initialization service prepares ownership for the non-root UID 10001 used by
both processes.

This topology assumes API and worker are processes on one Docker host using a
shared local Docker volume. The existing home coordination lock serializes core
operations that mutate shared metadata and artifacts. The PostgreSQL queue
does not provide a distributed filesystem lock or make Glassbox's SQLite
metadata store safe for independent multi-host writers. Do not run the API or
worker against separate copies of the artifact home and do not interpret this
Compose file as a multi-host deployment.

Database startup uses a PostgreSQL health check, then safe versioned Glassbox
migrations through API startup/readiness. No tables are dropped or
reinitialized. `docker compose restart` preserves both volumes. Removing
volumes removes local datasets, artifacts, and jobs.

The Python API and worker share one image built from the pinned Python 3.12
base, the pinned Debian OpenMP runtime package, and a hash-locked runtime
dependency file. The React image uses a pinned
Node 22 build stage and pinned Nginx runtime stage. Image base references and
Python dependencies are pinned; npm package versions are exact in the lock
file. These inputs make builds controlled, but do not by themselves assert
byte-for-byte reproducible container images.

## Browser workflow

1. Upload CSV or Parquet. The browser checks the extension and configured
   default size; the API streams the file to an opaque server-generated path,
   calculates its SHA-256, and queues ingestion. The file is not a registered
   dataset until ingestion succeeds.
2. Open the registered dataset and request EDA. Dataset counts and EDA
   summaries are rendered only from API responses.
3. Choose a target and generate a plan. The planner runs as a worker job.
   Review the frozen plan and Decision Ledger evidence; the browser does not
   provide pretend edits to immutable plan settings.
4. Queue server-side plan validation. Approval is enabled only after
   successful validation and an explicit confirmation. The request carries
   the visible plan identity; the worker rechecks it.
5. Submit training from the approved plan. Training runs through generated
   Glassbox code and the existing resource admission and monitored subprocess
   path. The browser displays worker snapshots and bounded result responses.
6. Request package integrity or an explicit T1/T2/T3 verification. Reproduction
   tiers execute generated package code and require the UI's explicit trust
   confirmation. Their guarantees differ.
7. Submit prediction from a successful training job and an uploaded raw input.
   The API and core verify the package and frozen input schema. The UI does not
   load pickle/joblib artifacts.

## Live job status

Job detail pages subscribe to `/api/v1/jobs/{job_id}/events`. The API persists
only each job's latest progress snapshot, not an event history. EventSource
reconnects with `Last-Event-ID`; the API may send the newest changed snapshot,
but progress updates missed while disconnected are not replayed or fabricated.
The UI labels this as latest status. If SSE cannot reconnect, it uses bounded
status polling and stops on terminal states. It does not invent a percentage
for stage-only progress.

## Interface styling and interaction

The React client uses Tailwind CSS 4 with local shadcn-style components in
`frontend/src/components/ui.tsx`. Shared color, spacing, and state tokens are
defined in `frontend/src/design.css`, `frontend/src/refinement.css`, and
`frontend/src/workstation.css`, using Tailwind's Vite plugin and CSS-first
theme configuration. Geist and Geist Mono are self-hosted in the frontend
bundle; browser use does not require a font service. The current Precision ML
Workstation direction uses near-black, cool-neutral surfaces in dark mode,
light neutral surfaces in light mode, compact technical typography, and a
restrained violet action accent; status colors retain their semantic meaning.
The theme toggle persists the selected palette in this browser. Sidebar
collapse is a desktop preference for the current app session; mobile
navigation opens as a keyboard-operable drawer.

Plan review separates recommendation summary, Decision Ledger evidence, and
the frozen plan in tabs. Ledger evidence and alternatives expand per decision.
Approval opens an explicit review of the frozen plan identity and resource
budget, then sends that unchanged identity through the existing approval API.
Job cancellation uses an alert dialog that describes the worker's cancellation
request and possible already-published outputs. Training results and package
verification controls are available in separate tabs. These controls do not
edit plans or implement Glassbox operations in the browser.

The **Projects** route creates and lists workspaces anchored to registered
dataset versions. The project overview composes actual dataset metadata,
target-aware EDA, Decision Ledger evidence, experiment runs, frozen plan state,
latest worker snapshots, verified training artifacts, verification and
prediction results, and related job history. Its timeline is a projection of
records that already exist; the durable queue retains the latest progress
snapshot, not a complete event log. A missing EDA report, metric, or artifact
is shown as unavailable, not replaced with sample data. **Model Registry** and
**Reports** are read-only views of existing training package and job-result
APIs. Global search covers recent datasets, experiments, and jobs returned by
the service.

## EDA and experiment evidence

Dataset EDA is rendered from the persisted analyzer response. The report groups
dataset counts and quality totals, analyzer status and analysis mode, column
profiles, numerical summaries, categorical frequencies, target analysis,
recorded associations, findings, and Decision Ledger entries. Select a column
to inspect its recorded evidence. Ledger entries expand to show the recorded
rationale, evidence, alternatives, overrides, confidence, and timestamp where
those values exist. Unknown report shapes remain available in a collapsed
structured view; the interface does not synthesize missing metrics or
transformations.

Experiment pages organize the actual experiment/run/job records and the
manifest-verified package into overview, data, decisions, features, training,
evaluation, artifacts, and history sections. The approved configuration is
shown separately from persisted preprocessing metadata produced during
execution. The provenance rail labels only records the API returns; because
job progress stores latest snapshots rather than event history, the browser
does not reconstruct intermediate stages that were not persisted.

Completed training jobs show **Download training.py** and **Download model
package** as the primary artifacts. `training.py` is the exact stored source
that produced the package. The ZIP is a transport of the existing package and
its integrity manifest; it is checked by the API before download. The service
does not create or expose pickle exports, and the UI does not deserialize
pickle/joblib artifacts. See [artifact retrieval](api.md#result-summaries-and-artifact-access).

## Frontend development and tests

```powershell
cd frontend
npm ci
npm run dev
npm run typecheck
npm run lint
npm test
npm run build
```

Vite proxies `/api` to `http://127.0.0.1:8000` by default. Set
`GLASSBOX_API_URL` to override that target. Frontend unit tests use deterministic
mock API responses. The Playwright smoke test is different: it expects a real
API and worker at the default local addresses and exercises upload, ingestion,
EDA, plan review/approval, and generated training:

```powershell
npx playwright install chromium
npm run test:e2e
```

The smoke test is implementation verification, not the independent M6 Phase 5
acceptance. Phase 5 must exercise persistence/restart behavior and the complete
browser flow against the deployed service and inspect hosted PostgreSQL
evidence.

Phase 4 verification on Windows 11/Python 3.12: frontend typecheck, lint,
**16 unit tests**, and production build passed; `npm audit` reported no known
vulnerabilities. The Playwright browser flow passed against Compose with a real
PostgreSQL 16 service, the API, and the separate worker. API restart and
Compose container recreation preserved the completed job and dataset in the
named volumes. The complete Python suite reported **583 passed, 12 skipped,
5 failed**: four LightGBM out-of-core tests were rejected by the existing host
memory admission check, and an HTTP-to-worker test passed when rerun alone.
See the [M6 milestone verification record](milestones/M6.md).

The 2026-10-16 UI refinement retained the Phase 4 API behavior and added
accessible shared components, responsive navigation, and persisted color
themes. The 18 frontend unit tests, typecheck, lint, and production build passed.
The existing Playwright smoke passed against the local Compose deployment with
PostgreSQL 16 and a separate worker: CSV upload, ingestion, EDA, plan
validation/approval, generated training, and training-result inspection. This
was the Phase 4 smoke, not the independent acceptance. `npm audit` reported
zero known dependency vulnerabilities after moving to Tailwind CSS 4.3.3 and
its Vite plugin.

## Job results and artifacts

Open a completed job from **Jobs**, the dataset workflow, or an experiment's
**Training jobs and artifacts** table. The job page loads its persisted result
summary independently of SSE. A disabled typed-result query is not considered
loading; result requests that fail show a retry action, and a completed job
without a stage-specific report shows an explicit empty state. Ingestion jobs
show the registered dataset identity, actual dimensions, source and stored
sizes, bounded schema, recorded ingestion decisions, and an **Open dataset**
action. EDA-only statistics such as missing-value counts appear after EDA.

Training job pages list only persisted files validated against that package's
manifest. Download **Generated training.py** to retrieve the exact stored
script that was executed, or choose **Portable model package (ZIP)** for the
verified package plus manifest. File hashes come from the package manifest;
the package download header identifies the manifest. Approved plans,
configuration, metrics, preprocessing metadata, Decision Ledger export, and
manifest are listed when present. EDA reports, verification reports, and
prediction CSV outputs are available from their corresponding successful job.
Glassbox does not automatically create a `.pkl` file. The UI explains that
explicit pickle exports are a trusted-user operation because loading one can
execute code. The service does not discover or serve separately exported
pickle files; the explicit `glassbox export-pkl` and `glassbox verify-pkl` CLI
workflow remains documented in [training](training-engine.md#optional-fitted-model-pickle-export).

The **Decision Ledger** shown in a plan is recommendation evidence; recorded
ingestion decisions are labeled separately. An approved plan is the frozen
configuration accepted by the user, while package metadata and the stored
generated script describe what was executed. A recommendation alone is not
evidence that a transformation was applied. The current UI links verified
training jobs from experiments when they are found among the newest
`GLASSBOX_API_MAX_JOBS_PER_REQUEST` records (100 by default, up to 1,000);
older records remain available in global job history.

Successful status and manifest integrity are not trust revocation or model
quality signals. The real-world campaign retains an earlier Bike Sharing run
(`b7998fa04f16473ea480e3e10d83ce1e`) whose plan included `casual` and
`registered`, direct components of target `cnt`; it remains in durable history
for audit and is not deleted. Corrected runs excluded those fields through an
approved target-aware plan. Glassbox does not yet persist an artifact
invalidation/trust status, so a historical successful package can still be
selected for prediction. Training results and prediction selection now warn
that integrity verifies bytes only and direct users to inspect the approved
plan and Decision Ledger. The smallest durable follow-up is an explicit
review-required/revoked trust record keyed by package-manifest identity,
including reason and actor, surfaced consistently by job detail, experiment
links, and package selection; changing the historical job status would
misrepresent execution history.

## M6 Phase 5 acceptance

Run the independent full-flow acceptance after starting the real Compose web
profile and installing Playwright Chromium:

```powershell
$env:GLASSBOX_E2E_EXTERNAL = "1"
$env:GLASSBOX_M6_RESTART_COMPOSE = "1"
$env:POSTGRES_PORT = "55432" # choose an available host port
cd frontend
npm run test:e2e -- --grep "M6 v1 browser acceptance"
```

The test owns a fresh deterministic dataset, plan, jobs, package, and raw
prediction input. It exercises upload, ingestion, EDA, Decision Ledger review,
validation, identity-bound approval, generated training, integrity
verification, and raw-input prediction through the browser. It also observes
SSE reconnect after an API restart, checks an invalid prediction remains
failed, cancels queued work through the UI, and force-recreates the Compose
containers without deleting the named volumes before checking persisted
results. The seed derivation, target rule, split, model, resource budget,
verification mode, and assertions are frozen in
[`docs/acceptance/m6-final-v1.md`](acceptance/m6-final-v1.md).

Local Windows 11 acceptance passed against real Chromium, PostgreSQL 16, API,
web, and worker containers. The complete Playwright flow passed in 2.3 minutes;
the Phase 4 smoke passed in 52.0 seconds on the latest rerun. The separate PostgreSQL
integration suite passed 9 tests in 22.10 seconds. The remote branch does not
yet contain the M6 commits, so hosted PostgreSQL and browser workflows have not
run and remain pending. These results establish only the documented single-
host Compose topology; the API has no authentication and shared artifacts are
not multi-host safe.

UI evidence refinement on Windows 11 used the running Compose API, PostgreSQL,
worker, and React image. Chromium screenshots were inspected at 375, 768,
1280, and 1536 CSS pixels in light mode, and at mobile/desktop sizes in dark
mode. The 120-row persisted dataset report, the completed training job and its
real artifact downloads, and experiment tabs were reviewed. The document and
body widths matched the viewport at each tested width, and no browser console
or page errors were observed. The final production build emitted 99.00 kB of
CSS (20.10 kB gzip) and 483.33 kB of JavaScript (146.38 kB gzip). The page
heading was usable after 1.44 seconds in the inspected Compose experiment
route. The associated API reads ranged from 8 ms (result summary) to 370 ms
(preprocessing metadata); artifact listing took 138 ms and the 13-record
Decision Ledger read took 235 ms. These are single-run observations, not a
performance benchmark or a before/after optimization claim.

Frontend typecheck, ESLint, **29 Vitest tests**, production build, and
`npm audit` (zero known vulnerabilities) passed. The real-Compose Phase 4 browser
smoke passed in 41.6 seconds. The full M6 Playwright acceptance passed in 2.3
minutes against Chromium, React, FastAPI, PostgreSQL 16, and the worker,
including package integrity verification, raw-input prediction, invalid-input
failure, queued cancellation, SSE recovery after API restart, and final
container recreation with named volumes preserved. Set `POSTGRES_PORT` in the
Playwright process environment as well as when starting Compose so its
volume-preserving service recreation uses the same host port. Hosted CI remains
pending and is not inferred from local acceptance.

## Troubleshooting

- API readiness stays unhealthy: check `docker compose logs postgres api` and
  verify `.env` connection values. Do not print or share database URLs with
  credentials.
- PostgreSQL fails to bind on Windows: set `POSTGRES_PORT=55432` (or another
  available host port) in `.env`; internal Compose connections stay on 5432.
- Worker is not consuming jobs: inspect `docker compose logs worker`; confirm
  the API reached ready and the worker uses the same PostgreSQL URL and
  `/var/lib/glassbox` volume.
- The browser reports API unavailable: verify API readiness and the selected
  frontend profile, then inspect `docker compose logs web` or `web-dev`.
- Upload rejected: check CSV/Parquet extension, file size and server-side
  content validation. The API limit is configurable with
  `GLASSBOX_API_UPLOAD_LIMIT_BYTES`.
- Training fails admission: inspect the job's structured failure details and
  worker logs. Do not lower Glassbox resource admission merely to get a job to
  run; the Compose worker container memory limit is a separate OS-level cap.

## Model Failure Lab

The experiment's **Failure Lab** tab reads server-derived feature eligibility
from `GET /api/v1/experiments/{experiment_id}/failure-analysis/options`, lists
prior analyses from the matching `/failure-analysis/jobs` endpoint, and queues
a bounded read-only analysis with
`POST /api/v1/experiments/{experiment_id}/failure-analysis`. The browser sends
only a selected successful training-job ID, a subset of eligible features,
and bounded controls. It cannot supply package or dataset paths, or re-enable
server-excluded fields. The analysis runs as a durable worker job; its report
is available through the existing job result API for
`failure-analysis/{job_id}` after integrity and current policy checks.

The policy is `glassbox.failure-feature-eligibility/1`. It starts with
approved-plan inference features and excludes the target, approved-plan
exclusions, built-in sensitive/identifier name patterns, and operator-configured
names. To add server exclusions, set `GLASSBOX_FAILURE_ANALYSIS_BLOCKED_FEATURES`
to a JSON array, for example `["protected_score","post_decision_flag"]`.
Name checks cannot infer a field's meaning from its values; configure
domain-specific sensitive or post-outcome columns on the server. Browser
controls only narrow the set. Cohort associations are observed held-out
patterns and do not establish feature causation. The report-derived
`actual_class` grouping supports class-wise error summaries; it is not a
source feature or a browser-selectable field.

The locally authored browser acceptance test uses stubbed API responses and
can load a real verified F1-B report. It is not live service acceptance. The
2026-10-20 Windows environment could not launch the available Edge through
Playwright, and the pinned Chromium download was blocked by DNS/network access;
the live API/worker chain also needs an API-linked F1-A job package. See
[`testing.md`](testing.md#f1-c-local-implementation-check-2026-10-20).
