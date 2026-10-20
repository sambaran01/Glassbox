# M6 Final Acceptance Specification v1

This specification freezes the small end-to-end fixture used by the independent
browser acceptance test in `frontend/e2e/m6-final-acceptance.spec.ts`. The test
uses the real React application, FastAPI service, PostgreSQL queue, worker, and
Glassbox-generated training path. It does not reuse an artifact from another
test run.

## Dataset

- Base seed: `20261016`.
- Per-run seed: base seed XOR the low 32 bits of a fresh UUID. The exact seed is
  recorded in the Playwright test annotation and can be supplied again through
  `GLASSBOX_M6_ACCEPTANCE_SEED`.
- Generator: unsigned 32-bit LCG, `state = (1664525 * state + 1013904223) mod
  2^32`; each draw is `state / 2^32`.
- Rows: 256 data rows plus one CSV header.
- Ordered schema: `signal` (float), `context` (float), `target` (string).
- For each row, draw `signal` and `context` independently from `[-1, 1)` and
  round each to six decimal places. `target` is `positive` when
  `signal + 0.45 * context > 0`, otherwise `negative`.
- Task: binary classification.
- Prediction input (target intentionally omitted), ordered as `signal,context`:
  `(-0.9, 0.1)`, `(0.8, -0.2)`, `(-0.4, -0.7)`, `(0.7, 0.6)`,
  `(-0.1, 0.9)`, `(0.3, -0.8)`, `(-0.8, -0.3)`, `(0.95, 0.05)`.

The varying recorded seed gives each run a new content identity while keeping
the fixture reproducible from its seed. The test checks the uploaded byte
SHA-256 and then checks the registered dataset row count, column count, schema
identity, EDA fingerprint, and job/result identifiers.

## Plan and execution

- Plan generation uses the existing API/core defaults: linear model family,
  seed 42, stratified split with 0.60/0.20/0.20 train/validation/test fractions,
  search disabled, and no user overrides.
- The test asserts the frozen plan's classification target, split contract,
  selected model configuration, and 2 GiB / 1 thread / 30 minute resource
  budget supplied by the acceptance Compose environment. The exact candidate
  configuration and canonical plan identity are read back from the API and
  bound to approval; no test-side configuration is substituted.
- Approval requires successful server validation and explicit browser
  confirmation of the displayed canonical identity.
- Training uses the existing generated `training.py` workflow and the worker's
  resource admission, subprocess watchdog, timeout, and ownership path.
- Package verification requests **integrity only**. This checks the package
  manifest and does not execute generated code; it is not reported as T1, T2,
  or T3 reproduction.

## Assertions and limits

- Training and verification results must be associated with their originating
  successful job IDs. Every reported metric number must be finite.
- Prediction must return eight rows with the package prediction field and
  finite numeric values when numeric outputs are present. Classification
  labels must be one of `negative` or `positive`.
- EDA must identify the registered dataset and report its 256 rows and three
  columns; histogram bins plus underflow and overflow account for all rows.
  The quality summary and rendered EDA evidence include the same dimensions.
- Rendered training accuracy and every rendered prediction label are checked
  against the corresponding API result values.
- The UI-rendered values are checked against the corresponding API result.
- No numeric metric threshold or new reproduction tolerance is introduced.
  Existing M5 T1/T2/T3 tolerances remain unchanged and are not used by this
  integrity-only acceptance.
- Per-job timeout is 180 seconds for ingestion, EDA, planning, validation,
  approval, verification, and prediction; 300 seconds for training. The full
  browser test timeout is 600 seconds.
- Restart acceptance recreates only this Compose project's containers and
  preserves its named volumes. It does not remove volumes.
- For the API-recreation SSE regression, the test pauses only this acceptance
  project's worker before submitting training. It waits for the queued snapshot
  and its event ID, recreates the API, verifies the browser's reconnect request
  carries that same `Last-Event-ID`, and resumes the worker before requiring
  training success. This isolates durable SSE replay from model runtime while
  retaining the full generated-training acceptance.

## Recorded local execution

The Windows 11/Python 3.12/Docker Desktop run on 2026-10-16 completed with
**1 Playwright test passed in 2.3 minutes** against real Chromium and the
PostgreSQL 16 Compose deployment. The test ran from application base commit
`38bbf5d2dcc230a443d65b6771cd7687d663943f` with the acceptance test changes in
the local working tree. The exact run record was:

- Seed: `396298949`.
- Uploaded CSV SHA-256: `60ba5a2d7e433b4af95d7a9fc3b5a5369316a53924d17c0aafb31bdf2ae92ff1`.
- Registered dataset identity: `e3518ab14b1044c8d1f71587ce26efe9810bcbdc3d7916031d0902d9ca8f84bd`.
- Experiment identity: `EXP-2026-00020`, newly created for this dataset; the
  experiment record was checked against its registered dataset version, task,
  and seed.
- Plan identity: `32c6ea50f8978ae7cd081c6367a47120e401f8fe2818cfe7e025ba5adf69b128`.
- Approval identity: `68ad582829341b14820d9a10ac3f812eb3b03226b9a4b886afb43cedf8d5fdd1`.
- EDA / plan-generation / training / verification / prediction jobs:
  `58ff47a033614953a321447aaeb47e77`,
  `6967d76715544c8ca948d3192d87e404`,
  `8f66029941de49abb9aa535e720f3715`,
  `a259cd24e3de4ef5beacbb65dee7e5b0`, and
  `40e3f29a6ea8436e810dfe0390a79a84`.
- Verification requested and reported `integrity`; the report status was
  `passed`. The package manifest SHA-256 was
  `cb1a6535d12f290ec7de4cd7f932d2d79787d3414c7655f181b6442f5491c35a`, and
  the verification job referenced the same package identity as training.
- Prediction returned eight rows. Invalid prediction input ended `FAILED`;
  queued cancellation ended `CANCELLED` for job
  `389d0fa63008468289858a0ff78f1fd0`.
- `compose_restart_verified` was true after API, worker, PostgreSQL and web
  container restart/recreation without volume deletion.

The deterministic identifiers above identify this one local run and are not
reused by later runs. Hosted CI has not run; no hosted result is implied.

## Failure and recovery evidence

The browser acceptance observes an unsupported upload rejected by the UI, a
training request without approval rejected by the API with HTTP 409, an invalid
raw prediction job ending `FAILED`, and a queued EDA cancellation ending
`CANCELLED`. It asserts that the invalid prediction failure response does not
expose a traceback, password, or database URL. Package tampering is covered by
`tests/unit/test_verification.py::test_integrity_detects_corrupt_file`, which
requires the integrity report to fail and identify the changed model file.

The PostgreSQL integration test
`tests/integration/test_postgres_jobs.py::test_forced_worker_crash_during_execution_fails_unsafe_job_without_retry`
terminates a worker after it claims an ingestion job, then advances lease
recovery deterministically. The unsafe job becomes `FAILED` with
`LEASE_EXPIRED`; the stale worker cannot complete it, and no result is
published. `test_running_cancellation_is_acknowledged_by_worker_process`
verifies the cancellation request is observed through an independent worker
heartbeat and leaves a cancelled terminal record without a result. These tests
do not claim exactly-once side effects.

Fail-closed resource admission is covered by
`tests/unit/test_coordinator.py::test_resource_admission_rejects_low_headroom_and_releases_lock`;
the full Windows regression run also contained two LightGBM cases rejected
against the unchanged estimate when host memory was short. No admission
threshold was reduced. The UI does not convert these worker failures into a
successful training result.
