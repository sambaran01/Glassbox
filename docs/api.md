# HTTP API (M6 Phase 3)

The optional FastAPI service submits jobs to the existing SQLite or PostgreSQL
`JobQueue`. Separately managed Glassbox workers execute the allowlisted CLI
workflows through the existing monitored subprocess boundary. API request
handlers do not run EDA, training, verification, or prediction algorithms.
The optional React client and Docker Compose deployment use this service as the
same queue-backed boundary; the API still does not execute ML work in request
handlers.

## Install and start

```powershell
python -m pip install -e ".[service]"
glassbox serve
```

The server binds to `127.0.0.1:8000` by default. In another process, start a
worker:

```powershell
glassbox worker run
```

PostgreSQL uses the existing explicit queue settings:

```powershell
$env:GLASSBOX_JOB_BACKEND = "postgresql"
$env:GLASSBOX_DATABASE_URL = "postgresql://user:password@localhost/glassbox"
glassbox serve
```

The API and worker must use the same `GLASSBOX_HOME` and accessible local
artifacts. PostgreSQL persists the queue only; it does not make dataset and
artifact storage distributed. `GLASSBOX_API_CORS_ORIGINS` is a comma-separated
allowlist. Wildcard origins with credentials are rejected. The Python
`ServiceConfig` also accepts upload/request limits and the SSE polling interval.

The service has no authentication or per-user ownership. Keep it on localhost
or behind a trusted network boundary. Do not expose it directly to the public
internet. CORS is not authentication.

## Endpoints

All endpoints use `/api/v1`.

| Method | Path | Behavior |
|---|---|---|
| GET | `/health` | Process health; does not promise database readiness |
| GET | `/ready` | Queries the selected queue; returns 503 if it is unavailable |
| POST | `/jobs` | Validates and submits one allowlisted job; returns 202 |
| GET | `/jobs?limit=100` | Lists bounded job summaries |
| GET | `/jobs/{id}` | Reads a job summary |
| POST | `/jobs/{id}/cancel` | Requests durable cancellation |
| GET | `/jobs/{id}/events` | Streams latest durable progress/status snapshots as SSE |
| GET | `/jobs/{id}/result` | Reads safe scalar result metadata |
| GET | `/jobs/{id}/artifacts` | Lists fixed, job-scoped persisted artifacts |
| GET | `/jobs/{id}/artifacts/{artifact_id}` | Downloads one allowlisted artifact by identity |
| POST | `/datasets/upload` | Streams CSV/Parquet to owned upload storage and queues ingestion |
| GET | `/datasets` | Lists bounded registered dataset metadata |
| GET | `/datasets/{dataset_id}` | Reads a dataset by unambiguous hash prefix |
| GET | `/projects` | Lists bounded dataset-anchored browser workspaces |
| POST | `/projects` | Creates a project for an existing registered dataset version |
| GET | `/projects/{project_id}` | Reads project identity and registered dataset metadata |
| PATCH | `/projects/{project_id}` | Updates the project name or schema-validated target |
| GET | `/projects/{project_id}/jobs` | Lists safe jobs associated with its dataset or verified experiment package |
| GET | `/projects/{project_id}/plans` | Lists compatible generated plans and project-owned leakage revisions |
| GET | `/projects/{project_id}/plans/current` | Reads the explicit current plan selection and approval state |
| GET | `/projects/{project_id}/plans/{plan_id}` | Reads a validated plan belonging to the project dataset |
| POST | `/projects/{project_id}/plans/select` | Selects a plan with expected-current-identity concurrency protection |
| GET | `/projects/{project_id}/leakage/training-runs` | Lists recent successful training jobs whose verified execution artifacts match the exact selected plan and dataset |
| POST | `/projects/{project_id}/leakage/scans` | Queues a scan against the exact selected plan and registered dataset |
| GET | `/projects/{project_id}/leakage/scans` | Lists bounded project-scoped scan jobs |
| GET | `/projects/{project_id}/leakage/scans/{scan_id}` | Reads job state and, on success, verified summary and provenance |
| GET | `/projects/{project_id}/leakage/scans/{scan_id}/findings` | Reads stable, paginated findings from a verified artifact |
| GET | `/projects/{project_id}/leakage/scans/{scan_id}/findings/{finding_id}` | Reads one verified finding |
| GET | `/projects/{project_id}/leakage/scans/{scan_id}/coverage` | Reads detector coverage and split/pipeline limitations |
| POST | `/projects/{project_id}/leakage/scans/{scan_id}/plan-preview` | Verifies evidence and returns a non-persisted, validated exclusion diff |
| POST | `/projects/{project_id}/leakage/scans/{scan_id}/decisions` | Appends a verified decision; requires an `Idempotency-Key` header |
| GET | `/projects/{project_id}/leakage/decisions` | Reads bounded project review history with Ledger references |
| GET | `/projects/{project_id}/leakage/decisions/{decision_id}/plan` | Reads the proposal, structured diff, and approval state |
| POST | `/projects/{project_id}/leakage/decisions/{decision_id}/approve` | Queues the existing plan approval job for the current revision |
| GET | `/experiments?dataset_id=HASH&limit=100` | Lists safe experiment summaries |
| GET | `/experiments/{experiment_id}` | Reads one experiment summary |
| GET | `/experiments/{experiment_id}/runs` | Reads bounded model/run metrics |
| GET | `/experiments/{experiment_id}/jobs` | Finds recent successful, manifest-verified training jobs for the experiment |
| POST | `/plans` | Queues plan generation for a registered dataset |
| GET | `/plans/{plan_job_id}` | Inspects the generated plan identity and approval state |
| POST | `/plans/{plan_job_id}/validate` | Queues existing CLI plan validation |
| POST | `/plans/{plan_job_id}/approve` | Queues approval bound to the reviewed plan identity |
| POST | `/plans/{plan_job_id}/training` | Queues training only for a valid approved plan |
| POST | `/jobs/{training_job_id}/verify` | Queues integrity verification; code tiers need explicit authorization |
| POST | `/jobs/{training_job_id}/predict` | Queues raw-input prediction for a prior upload |
| GET | `/results/{eda\|training\|verification\|prediction}/{job_id}` | Reads a known successful result |

Job submissions accept only version-1 worker payloads for ingestion, EDA,
training, verification, prediction, planning, plan validation, and plan
approval. Unknown fields and job types are rejected. File references submitted
to `/jobs` must resolve below `GLASSBOX_HOME`; API-owned plan and upload routes
generate their own identifiers. Training uses the frozen approved plan. A
verification tier that executes package code requires `execute_generated_code`
to be explicitly true. Pickle/joblib artifacts execute code when loaded; only
use packages from trusted sources.

Projects are workspace labels anchored to one immutable registered dataset
version. Creation accepts a dataset SHA-256 and an optional target; the service
resolves the exact version and validates the target against its persisted
schema. `PATCH` may change the name or validated target but cannot change the
dataset identity. Project job listings contain safe job summaries only; they
reuse the durable queue and verified experiment-package relationship rather
than creating a second execution or experiment store.

Leakage scanning is available at `/projects/{project_id}/leakage`. A project
must have a validated target and an explicitly selected plan. The selector
accepts a successful generated plan for the same registered dataset or a
correction revision recorded for that project. It validates dataset/schema
fingerprints, target, task, and plan identity and uses an expected-current
identity compare-and-swap. Scan submission derives predictors from the
selected plan and resolves the registered Parquet file server-side. No file
path, split assignment, or evidence content is accepted from the browser.

`GET /projects/{project_id}/leakage/training-runs` resolves at most the
configured recent-job limit. It returns only successful jobs whose package
manifest checksum matches the durable job result and whose split and pipeline
artifacts verify against the selected plan, registered dataset/schema, and
executed script. Successful historical jobs without these records are counted
as unsupported. A scan request may include the selected `training_job_id`; the
server resolves it from the existing queue and re-verifies all artifacts in
the worker. The client cannot provide a package path or partition labels. If
omitted, the scan runs in pre-training mode and split-bound and execution
checks remain unsupported.

Scan detail, findings, coverage, and provenance routes verify the completed
job's manifest digest and each artifact checksum. Failed/running jobs return
state without fabricated coverage. Findings are bounded to 100 rows per page.
An individually verified finding can be reviewed when unrelated detectors
remain incomplete or unsupported; those states remain visible. Exclusion
preview verifies evidence and the current plan and returns actual validated
executable changes without persisting them. Decision submission uses the
existing L3-B transaction, append-only Ledger event, idempotency key, and
project plan-head check. Exclusion creates a pending revision; approval queues
the existing `plan_approval` job and does not start training. No new
authentication layer is introduced; keep the service behind the existing
trusted-local boundary.

### L3-D real service acceptance

The verified Bike Sharing workflow used the upload, ingestion, plan-generation,
plan-approval, project-plan selection, leakage scan, finding, preview, decision,
and correction-approval routes above. The scan executed on PostgreSQL-backed
durable jobs and the separate worker; project and decision metadata continue to
use the existing SQLite metadata store. The browser test reloaded the project
after approval and read the same persisted finding, decision, and approved
revision. The verified arithmetic evidence was `cnt = casual + registered`
with 17,379/17,379 matches. No model training endpoint was called.

Dataset upload accepts `.csv` and `.parquet`, checks content against the
extension, caps file size (100 MiB by default), writes a generated filename to
`GLASSBOX_HOME/uploads`, computes SHA-256, and atomically publishes the file.
It returns an ingestion job ID; registration still runs through the ordinary
ingestion worker. Client filenames are never used as paths. The worker and API
must share the same home directory.

Plan generation, validation, and approval run as worker jobs. The approval
request includes the displayed canonical plan identity; the worker checks that
identity again immediately before calling the existing `plan-approve` CLI
workflow. The API does not accept a client-supplied approval flag. Training
submission checks the plan's approval identity and execution route again.
Plan generation accepts an optional bounded `exclude_columns` string array.
These are explicit user-selected exclusions passed to the existing planner;
unknown names, duplicates, and the target column are rejected. Leakage
findings remain review signals and are never dropped automatically. The browser
requires EDA for the selected target, displays review-worthy findings, and
requires acknowledgement before it enables plan generation when findings exist.

## Result summaries and artifact access

Known results are read from the job record and its known artifact location.
Ingestion summaries resolve a registered dataset only when the persisted input
SHA-256 matches its registration record; the response includes bounded schema,
source/stored sizes, and recorded ingestion decisions. It does not calculate
missing-value statistics; those belong to EDA. Training metrics are returned
only after package manifest verification. Prediction output is limited to 100
rows and 1 MiB. EDA and verification JSON are capped at 1 MiB. Result
retrieval does not deserialize pickle/joblib or run generated source. Absolute
filesystem paths are not returned in result responses.

Artifact downloads use fixed identifiers associated with a successful job;
clients never submit paths. Training artifacts are listed and verified against
the package manifest before access. The portable package download is a ZIP
transport of the existing verified package files plus `manifest.json`; its
`X-Glassbox-Artifact-Identity` header is the manifest SHA-256, while individual
files carry their manifest SHA-256. A missing or invalid package fails closed.
Artifact responses are streamed from persisted files and do not expose
absolute paths. Pickle export is not generated automatically or exposed by the
service; explicitly exported pickle files can execute code when loaded.

Successful training package artifact lists may include fixed IDs `diagnostics`
and `feature-importance`. Both resolve to persisted JSON files in package
metadata only after the manifest verifies; the latter is listed only when the
estimator produced supported native importance values. The report schema and
the scope of exact and sampled measurements are documented in
[model diagnostics](model-diagnostics.md). These endpoints do not load the
model or recompute diagnostics.

Experiment job lookup is bounded to the newest
`GLASSBOX_API_MAX_JOBS_PER_REQUEST` queue records (100 by default, configurable
up to 1,000) and returns only completed training jobs whose package manifest
and recorded experiment identity match the requested experiment. Older runs
may remain available from job history without appearing in this convenience
list.

## Example workflow

```powershell
curl.exe -F "file=@data.csv" http://127.0.0.1:8000/api/v1/datasets/upload
curl.exe http://127.0.0.1:8000/api/v1/jobs/JOB_ID
curl.exe -N http://127.0.0.1:8000/api/v1/jobs/JOB_ID/events
```

After ingestion succeeds, use its dataset hash from `GET /datasets`, submit EDA
with `POST /jobs`, and generate a plan with `POST /plans`. Inspect the returned
plan identity, validate it, approve using that exact identity, then submit
training. The training job ID can be used to queue package verification or a
prediction over a previously uploaded input. Poll status or follow its events
URL; the API never starts a worker implicitly.

The optional React client and local Compose topology are described in
[Frontend and Compose setup](frontend-and-compose.md).

## SSE snapshot contract

Events use `text/event-stream`, a stable ID composed of job ID, persisted
`updated_at`, and a digest of the emitted snapshot. The JSON version-1 payload
contains the current job status and latest progress. The queue stores only its
latest progress snapshot, not a history. On reconnect with `Last-Event-ID`, the
API sends the current snapshot only when its ID differs. Intermediate updates
while disconnected may be coalesced and are not replayed or fabricated. A terminal event (`succeeded`,
`failed`, `cancelled`, or `timed_out`) closes the stream. Comment heartbeats
are emitted while a snapshot is unchanged. Database reads run in a threadpool,
and each subscriber polls at the configured bounded interval.

## Errors and limits

Errors have a stable envelope:

```json
{"error":{"code":"invalid_job_payload","message":"The submitted job payload is invalid."}}
```

Request bodies are capped at 1 MiB by default; uploads have a separate byte
limit. Oversized requests return 413, schema errors 422, missing resources
404, conflicts 409, and backend unavailability 503. Internal tracebacks,
credentials, and filesystem paths are not included in error responses.

The browser's successful-job summary request has a 30-second deadline and
does not retry automatically. Queue status and result are committed in one
terminal transition, so a 409 for a missing successful result is surfaced as
an unavailable durable result rather than retried as eventual consistency.
Users can retry the read explicitly. SSE snapshot updates do not reset this
job-ID-scoped query.

## Phase 5 system acceptance

The independent browser acceptance in
[`acceptance/m6-final-v1.md`](acceptance/m6-final-v1.md) exercises these real
API contracts through React, PostgreSQL, and a separate worker. It confirms the
reviewed plan identity is the identity approved, an unapproved training request
is rejected, integrity verification returns its explicit `integrity` result,
and valid/invalid raw-input prediction jobs retain truthful terminal states.
The training result endpoint rechecks the package manifest before returning
metrics. Restarting the API while a browser SSE stream is active causes the
browser to reconnect with `Last-Event-ID`; the API returns only its latest
durable snapshot, not historical replay. Local Windows/Compose acceptance
passed against PostgreSQL 16. Hosted CI remains pending because the M6 commits
have not been pushed.
