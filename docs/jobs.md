# Job Execution

```text
jobs submit -> JobQueue -> worker -> allowlisted Glassbox CLI -> Runner
                                  |-> heartbeat + durable progress
                                  |-> RSS watchdog + wall timeout
                                  -> durable result or failure
```

The worker accepts only versioned payloads for `ingest`, `eda`, `training`,
`verification`, `prediction`, `plan`, `plan_validation`, and `plan_approval`.
Payloads are finite JSON objects capped at 64 KiB. They contain paths and
workflow options, never shell commands or arbitrary Python. Training
references an already approved plan and uses the existing generated training
route. Verification is integrity-only unless a reproduction tier is explicitly
authorized. Prediction uses the existing package verification, raw-input
schema checks, and monitored prediction path. Plan generation, validation,
and approval invoke the existing CLI workflows through the same monitored
subprocess boundary.
Plan jobs may include `exclude_columns`, a bounded list of explicit user
overrides. The planner validates each name against the registered schema and
freezes those exclusions into the resulting plan. The API and worker reject
duplicate names and the selected target. Target-aware EDA is a browser workflow
precondition for plan generation; flagged risks require review acknowledgement,
but Glassbox does not automatically exclude a feature.

## Queue configuration

SQLite is the default local queue and needs no service. PostgreSQL is an
optional multi-process queue backend; install it with:

```powershell
python -m pip install -e ".[service]"
```

Select it explicitly:

```powershell
$env:GLASSBOX_JOB_BACKEND = "postgresql"
$env:GLASSBOX_DATABASE_URL = "postgresql://user:password@host:5432/glassbox"
glassbox worker run
```

`postgres` and `postgresql` URLs are normalized to SQLAlchemy's psycopg 3
driver. A missing driver, invalid URL, connection failure, or migration failure
is an error; PostgreSQL never falls back to SQLite. Credentials are held as
secret settings and are not included in queue startup errors. The PostgreSQL
adapter migrates the service queue table only. Core dataset metadata and local
artifacts still use `GLASSBOX_HOME`; workers executing the same local workflow
must have access to consistent data and artifacts. The existing home lock is
not a distributed filesystem lock, so shared network storage and multi-host
coordination are not claimed by this phase.

## Commands

```text
glassbox jobs submit KIND --payload payload.json [--idempotency-key KEY] [--max-attempts 1..5]
glassbox jobs list [--limit 100]
glassbox jobs show JOB_ID
glassbox jobs cancel JOB_ID
glassbox worker once [--worker-id ID]
glassbox worker run [--worker-id ID]
```

Payload JSON uses `schema_version: 1`. For example:

```json
{"schema_version": 1, "input_path": "data.csv", "footer": "auto"}
```

EDA also requires `dataset_prefix` and a nonempty `analyzers` list. Training
requires `plan_path`. Verification requires `package_path`; optional tiers
`T1`, `T2`, and `T3` also require `execute_generated_code: true`, and a tier
that needs dataset evidence requires `dataset`. Prediction requires
`package_path`, `input_path`, and a new `output_path`. Payload fields are
strict; unknown fields fail validation.

`worker once` claims no more than one job and returns status in JSON. It exits
0 for idle or successfully handled work, 1 when a job fails or ownership is
lost, and 2 for invalid worker configuration or backend startup. `worker run`
polls with a configurable delay and stops on SIGINT/SIGTERM (and SIGBREAK on
Windows). Defaults are in `Settings`: 1 second polling, 90 second lease, and
20 second heartbeat. Lease duration is bounded to 5–3600 seconds and the
heartbeat interval must be less than half the lease.

## Ownership, progress, cancellation, recovery

PostgreSQL claims are short transactions using
`SELECT ... FOR UPDATE SKIP LOCKED`, ordered by creation time then job ID. The
worker ID and lease expiry are persisted with the claim. PostgreSQL operations
use the server clock for lease checks; SQLite uses its existing
`BEGIN IMMEDIATE` claim policy. Neither backend holds a database transaction
during workflow execution. Updates require the current owner and an unexpired
lease. The queue uses versioned PostgreSQL/Alembic migrations and a
transaction-scoped advisory lock to serialize concurrent startup migrations;
it does not drop or rewrite existing metadata tables.

Progress is a bounded `schema_version: 1` object containing a stage, status,
optional completed/total units, an optional message, UTC timestamp, and attempt
number. Unknown duration is left unknown; no percentage is invented. Progress
is persisted for API/SSE readers.

The M6 HTTP API reads this latest snapshot and emits SSE event IDs composed of
the job ID, persisted update timestamp and a digest of the emitted snapshot.
The queue does not retain an
event log. Reconnecting with `Last-Event-ID` sends the newest snapshot if it
has changed; intermediate updates during a disconnect can be coalesced and
cannot be replayed. Terminal events close the stream. API subscribers poll the
queue from a threadpool at a bounded interval; the worker is not hosted inside
the API process.

Cancelling queued work makes it terminal immediately. Cancelling running work
sets a durable request. The worker polls that request independently of
algorithm progress, asks the owned subprocess tree to terminate, waits a
bounded grace period, then force-kills remaining processes and acknowledges
cancellation. Process termination cannot undo already written files. Package
training uses an attempt-specific destination, so an interrupted attempt does
not overwrite a different attempt. A prediction output may be partial if the
process is stopped during publication; inspect and remove such output before
retrying it.

Workers recover running jobs only after their leases expire. Explicitly
retry-safe jobs may return to `QUEUED` up to their configured attempt limit;
other work becomes `FAILED` with `LEASE_EXPIRED` and is not automatically
re-executed. The CLI currently marks offline integrity-only verification as
retry-safe. Training, ingestion, EDA and prediction are not automatically
retried. This is not exactly-once execution: claims have one owner at a time,
but a process can perform an external side effect and crash before recording
completion. Optional idempotency keys are unique per job kind; resubmitting the
same key and same payload returns the existing job, while a different payload
is rejected. Identical completion requests are idempotent and different
results cannot replace a terminal success.

The worker starts only allowlisted Glassbox CLI commands through
`run_subprocess`; shell execution is disabled. The watchdog samples process
tree RSS and enforces a wall timeout, but it is not an OS-enforced resource
limit or a security sandbox. Trusted verification tiers execute generated
package code. Prediction loads joblib/pickle model artifacts; use only trusted
packages.

## Result summaries and artifact access

`GET /api/v1/jobs/{id}/result` exposes bounded result metadata for successful
jobs. Ingestion results include a registered dataset summary only when the
persisted input hash matches the registered source identity. The summary
contains the available schema and ingestion decisions; it does not imply that
EDA or training has run. Missing-value statistics are produced by EDA.

`GET /api/v1/jobs/{id}/artifacts` and its fixed-identifier download route expose
only artifacts associated with that successful job. Training files are
manifest-verified before they are listed or downloaded. The `training-script`
is the stored executed `source/training.py`; the `model-package` is a ZIP
transport of the verified package and its manifest, not a newly trained model.
The manifest SHA-256 is returned in `X-Glassbox-Artifact-Identity` for the
package download; individual package file identities come from the manifest.
The service does not create pickle exports. Pickle/joblib loading can execute
code and remains an explicit trusted-user CLI operation.

EDA reports, verification reports, and raw prediction CSVs can be downloaded
using the identifiers returned by the artifact listing. Unknown IDs, missing
files, symlink escapes, and invalid training manifests fail closed. The API
does not accept a filesystem path from the caller and does not include internal
paths in responses. Generated training, configuration, preprocessing
metadata, Decision Ledger export, approved plan (when still valid), and
manifest are exposed where they exist in the package. Missing optional files
are not fabricated.

The experiment convenience endpoint checks at most the newest
`GLASSBOX_API_MAX_JOBS_PER_REQUEST` jobs (100 by default, configurable up to
1,000) and links successful training packages only when their verified manifest names
the requested experiment. Older jobs remain accessible through job history.

## PostgreSQL integration tests

The real-database suite is isolated from SQLite unit tests. It skips unless
`GLASSBOX_TEST_POSTGRES_URL` is set, and CI runs it against PostgreSQL 16 with
separate schemas and concurrent worker processes:

```powershell
$env:GLASSBOX_TEST_POSTGRES_URL = "postgresql+psycopg://user:password@localhost/glassbox_test"
python -m pytest -q tests/integration/test_postgres_jobs.py
```

Local skipped tests are unverified PostgreSQL behavior; mocks do not count as
PostgreSQL acceptance. Operational failures should be diagnosed by checking
the backend selection, the optional psycopg extra, URL scheme/host/database,
database connectivity and privileges to create/alter the Glassbox schema,
then inspecting the migration error in the process logs without printing the
database URL.

For local Compose startup, persistent volume behavior, frontend job monitoring,
and the single-host storage assumption, see
[Frontend and Compose setup](frontend-and-compose.md).

## Phase 5 acceptance evidence

The real PostgreSQL suite now includes deterministic running-cancellation and
forced worker-termination cases in addition to concurrent migrations/claims,
ownership, leases, recovery, idempotency, transaction rollback, and API-to-
worker execution. On the local PostgreSQL 16 Compose service, all 9 tests
passed. The crash case terminates the worker after claim, advances the queue's
recovery clock past the persisted lease, verifies that an unsafe ingestion job
fails with `LEASE_EXPIRED`, and confirms the stale owner cannot complete it.
The running-cancellation case records the request in PostgreSQL, observes it
through the worker's independent heartbeat, and confirms a cancelled terminal
state with no result. It does not imply exactly-once external effects.

The independent browser test also cancelled a queued EDA job while the worker
was stopped; the queue persisted `CANCELLED`, and starting the worker did not
execute it. The UI showed the real SSE snapshot and reconnected after an API
restart with the stable `Last-Event-ID`. Progress remains snapshot-based, so
the UI does not claim to replay coalesced intermediate events. Full details and
the pinned acceptance fixture are in the
[M6 final acceptance specification](acceptance/m6-final-v1.md) and
[milestone record](milestones/M6.md).
