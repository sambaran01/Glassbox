# Testing Strategy

| Level | Location | What |
|---|---|---|
| Unit | `tests/unit` | classifier rules, analyzers on tiny fixtures, planner decisions, preprocessing profiles, metrics, code rendering |
| Property-based | `tests/unit` (hypothesis) | hash stability, classifier robustness on arbitrary schemas, SQL quoting |
| Integration | `tests/integration` | ingest -> profile -> EDA -> train -> package workflows; worker CLI and metadata paths |
| PostgreSQL integration | `tests/integration/test_postgres_jobs.py` | Real PostgreSQL migrations, claims, leases, idempotency and recovery; skipped without `GLASSBOX_TEST_POSTGRES_URL` |
| Round-trip | `tests/roundtrip` | rerun generated `training.py` and compare metrics within tier |
| Fault injection | `tests/fault_injection` | corrupt Parquet, malformed CSV, one-class target, forced OOM, timeout, missing dependency |
| Scale benchmarks | `benchmarks/` | 100K, 500K, 1M, 2M synthetic rows x ~50 columns |

## Rules

- Tests are fast by default; slow tests are marked `@pytest.mark.slow`.
- Fixtures stay tiny; large data comes from the synthetic generator.
- Every automatic decision has a test asserting the ledger entry.
- CI: lint -> type check -> unit -> integration; nightly: benchmarks and round-trip.
- A benchmark gate fails if peak RSS or runtime regresses by more than 20% against the stored baseline.

## Commands

```bash
pytest -q
pytest -m "not slow"
pytest --cov=glassbox --cov-report=term-missing
```

## Resource-dependent test policy

Resource checks are test preconditions, not production-admission overrides.
Before a generated CLI, worker, or native model lifecycle begins, the test
samples `psutil.virtual_memory().available` and compares it with the
operation-specific requirement plus its test-process reserve. An unmet
precondition is a **prerequisite skip** by default and reports measured and
required bytes. Set `GLASSBOX_REQUIRE_RESOURCE_TESTS=1` to turn the same
precondition into a failure; CI uses this setting for the full suite and
out-of-core matrix so an underprovisioned runner cannot silently skip its
resource coverage.

A production admission rejection, timeout, worker failure, or memory error
after a test starts its workload is a **functional/runtime failure**. The
preflight helper does not catch or convert errors raised after execution
begins. Deterministic tests continue to cover expected admission rejection.

The current test reserves are:

| Test group | Preflight requirement |
|---|---|
| Small registered-data CLI workflows | 512 MiB Glassbox floor + 256 MiB test reserve |
| Generated model/OOC workflows | At least 512 MiB Glassbox floor + 256 MiB planner headroom + 512 MiB test reserve; use the model estimate where the approved test plan exposes it |
| LightGBM native lifecycle | Per-fixture native estimate + 256 MiB planner headroom + 512 MiB test reserve; current fixtures need about 1.69 GiB |
| Worker EDA lifecycle | 512 MiB Glassbox floor + 256 MiB test reserve |
| Process-tree memory sampler tests | 768 MiB available before allocating test child processes |

These are preflight samples, not reservations. The generated workflows are
serial in pytest (the project does not use pytest-xdist); reserve bytes cover
the parent test process and expected child overhead. Runtime guards remain the
final authority. Tests that only exercise validation or deterministic
rejection should not require a resource precondition.

### H3-E Python/CI matrix

`.github/workflows/ci.yml` defines the reproducible hosted matrix:

| Job | Coverage | Runner / required behavior |
|---|---|---|
| `checks` | Ruff, format, strict core/engine mypy, fast tests | Ubuntu 24.04 |
| `linux-ooc` | POSIX staging, runner, SGD, LightGBM, XGBoost OOC | Ubuntu 24.04; resource preconditions are failures, not skips |
| `full-python-postgres` | Entire Python suite with real PostgreSQL integration enabled | Ubuntu 24.04 + PostgreSQL 16; resource preconditions are failures, not skips; uploads JUnit results |
| `windows-publication` | Atomic file/directory publication, no-replace races, retry and subprocess cleanup | Windows Server 2022 |
| M6 browser workflow | Existing Compose, PostgreSQL and Playwright acceptance | `.github/workflows/m6-browser-acceptance.yml`; local screenshots do not substitute for hosted execution |

### H3-E11 initial hosted verification on `cef20a9`

All runs below used commit
`cef20a9d32328ee0cfcb15736a8b5bf1157e9d59` on
`verification/h3-e-final`.

| Workflow/job | Result |
|---|---|
| [CI #33](https://github.com/sambaran01/Glassbox/actions/runs/39393266095), `linux-ooc` | Passed: 63 tests, no skips, strict resource prerequisites enabled. All four LightGBM lifecycle cases ran: direct generated training and prediction for binary classification and regression, plus generated search and replay for both tasks. |
| CI #33, `full-python-postgres` | Passed on PostgreSQL 16: 753 passed, 1 skipped, 0 failed, 8 warnings in 805.73 s. |
| CI #33, `windows-publication` | Passed: 38 tests in 17.53 s; artifact upload succeeded. |
| CI #33, `checks` | Passed: Ruff, formatting, strict mypy, and collection succeeded; fast Python suite reported 717 passed, 15 skipped, 22 deselected (754 collected), 0 failures. |
| [M5 clean-machine acceptance #14](https://github.com/sambaran01/Glassbox/actions/runs/39393266087) | Passed canonical bundle build, T2 replay, and independent plugin lifecycle. The T2 report passed `comparison.validation_predictions`; exact `actual` and `predicted` labels were preserved. Policy `glassbox.t2.binary-score.v1` recorded maximum score differences of `1.1920928955078125e-7` absolute and `2.856955114378198e-6` relative (`rtol=4e-6`, `atol=1e-12`). Package manifest, required files, metadata consistency, and validation metrics also passed. |
| [M6 PostgreSQL workers #8](https://github.com/sambaran01/Glassbox/actions/runs/39393266091) | Passed: 9 tests, 6 warnings. |
| [M6 browser acceptance #9](https://github.com/sambaran01/Glassbox/actions/runs/39393266136) | Failed: PostgreSQL integration passed (9 tests, 6 warnings) and service/worker/API regressions passed (11 tests). SSE reconnect after API recreation completed; the single browser flow then failed because training job `36c8f501b3f24d7a92b25eb47472fdad` entered `FAILED` with `TRAINER_ERROR`. PostgreSQL `error_message` was only `Subprocess exited with code 1:` and had no stderr, so the candidate-level cause remains unknown. |

The full and fast suites cover the two skewness/profile golden tests; both
passed without fixture changes. The score policy remains limited to supported
binary-classification `score` values. Classification labels remain exact;
nonfinite values, unsupported verification metadata, artifact/provenance
changes, schema changes, and out-of-bound scores continue to fail verification.
Frontend Vitest (53), lint, typecheck, and build passed in the prior local
H3-E10 verification; no separate hosted frontend workflow is defined.

The first browser run did not retain the per-candidate `experiment_runs`
failure records, including their `failure_reason` and bounded stdout/stderr
tails. The diagnostic query and contract test were then published at
`5c608e5828d73d345c3c1cf115ab70a48d0d7c19` and exercised in the fresh run below.

### H3-E11 diagnostic follow-up on `5c608e5`

All hosted runs below used
`5c608e5828d73d345c3c1cf115ab70a48d0d7c19` on
`verification/h3-e-final`.

| Workflow/job | Result |
|---|---|
| [CI #34](https://github.com/sambaran01/Glassbox/actions/runs/39395809808), `linux-ooc` ([job](https://github.com/sambaran01/Glassbox/actions/runs/39395809808/job/118538138061)) | Passed: 63 tests, no skips, strict resource prerequisites. All four LightGBM lifecycle variants ran: direct generated training/prediction for binary classification and regression, and generated search/replay for both tasks. |
| CI #34, `full-python-postgres` ([job](https://github.com/sambaran01/Glassbox/actions/runs/39395809808/job/118538137952)) | Passed on PostgreSQL 16: 753 passed, 1 skipped, 0 failed, 8 warnings in 926.66 s. |
| CI #34, `windows-publication` ([job](https://github.com/sambaran01/Glassbox/actions/runs/39395809808/job/118538137633)) | Passed: 38 tests in 26.67 s; artifact upload succeeded. |
| CI #34, `checks` ([job](https://github.com/sambaran01/Glassbox/actions/runs/39395809808/job/118538137777)) | Passed Ruff, formatting, strict mypy, and test collection; fast suite 717 passed, 15 skipped, 22 deselected (754 collected), 0 failures. The EDA and profiler golden tests passed without fixture changes. |
| [M5 clean-machine acceptance #15](https://github.com/sambaran01/Glassbox/actions/runs/39396083714) | Passed canonical build, T2 replay, and plugin lifecycle. `glassbox.t2.binary-score.v1` recorded maximum score differences of `1.1920928955078125e-7` absolute and `2.8569632765940425e-6` relative (`rtol=4e-6`, `atol=1e-12`). `actual` and `predicted` labels were exact; package manifest, required files, metadata, metrics, schema, preprocessing, artifact, and provenance checks passed. |
| [M6 PostgreSQL workers #9](https://github.com/sambaran01/Glassbox/actions/runs/39396176899) | Passed: 9 tests, 6 warnings. |
| [M6 browser acceptance #10](https://github.com/sambaran01/Glassbox/actions/runs/39395809800) | Failed: PostgreSQL acceptance 9 passed/6 warnings; service, worker, API, and failure-path regressions 11 passed. SSE reconnect completed, but the single browser workflow then failed because training job `c22c75cb93a644cbbb4ab05d7c873d98` entered `TRAINER_ERROR`. |

The new bounded diagnostic found the failed service job and linked metadata run
`a756fa691e15419b8c6339688ccc9c75` to experiment `EXP-2026-00001`. The metadata
run was `failed`, the experiment remained `created`, and no model, rung, or
candidate rows existed; therefore the candidate failure reason and output tails
were empty. The service error remains `Subprocess exited with code 1:` with
empty stderr. This narrows the failure boundary to before candidate creation,
but does not reveal the inner failing operation or traceback. The failure-log
artifact is attached to the GitHub run; its downloaded content was not
inspectable through the available authenticated browser session, and no
workaround was attempted. No worker fix is justified yet, so M6 browser
acceptance and H3-E remain incomplete.

On this revision, local frontend checks passed: 53 Vitest tests, lint,
typecheck, and production build. No separate hosted frontend workflow is
defined.

For a local full run, point the PostgreSQL variable at an isolated test database
whose test user can create and drop UUID-named schemas, then use strict resource
mode:

```powershell
$env:GLASSBOX_TEST_POSTGRES_URL = "postgresql+psycopg://..."
$env:GLASSBOX_REQUIRE_RESOURCE_TESTS = "1"
python -m pytest -q --junitxml=full-python-results.xml
```

Run the native LightGBM variants on a host with at least the per-case measured
prerequisite (currently 1,811,952,000–1,811,964,096 bytes available), plus
normal host stability for the duration of the test. Prefer a runner with at
least 2 GiB free at test start. The strict flag makes an insufficient CI runner
fail the job with the measured requirement. Do not lower admission estimates or
test preconditions to manufacture a pass. During the 2026-10-18 H3-E4
follow-up, available memory initially measured 0.50 GiB, briefly stabilized
above 2 GiB, then fell to 1.63 GiB after focused tests—below the LightGBM
threshold. The full suite was not started after the reliability changes. No
PostgreSQL URL was configured and Docker Desktop's named pipe was inaccessible,
so PostgreSQL-backed full-suite execution was unavailable. Focused reliability
tests and 53 frontend unit tests passed. Frontend typecheck/lint passed; build
and Playwright were not rerun. One LightGBM case was preflight-skipped at
1.55 GiB available; the other three were not attempted. A broad unit-suite
attempt stalled before the API
health test's first request in Python 3.12 Windows Proactor socket-pair setup
(`socket.accept`); a faulthandler trace localized the wait to the stdlib, and
the test invocation was stopped. This is an incomplete, environment-limited
run, not a pass or an assertion failure. These are environment blockers, not a
green full-suite result.

The test subprocess runner terminates only processes it launched if sampling is
interrupted. `benchmarks.harness.measure_subprocess` now has the same
owned-process cleanup guarantee. Pytest-managed `tmp_path` data is isolated per
test; existing repository scratch directories are not automatically removed.

### Hosted verification attempt for H3-E8

The first Actions runs for `verification/h3-e-final` at commit
`239f460cf12becdd3e8172748c23b4c50800a51b` were inspected directly:

| Workflow/job | Result at that commit |
|---|---|
| [CI #29](https://github.com/sambaran01/Glassbox/actions/runs/39290569408), `checks` | Failed at `ruff check .`: E501 in `scripts/prepare_brand.py:122`; format, mypy, and the fast test command did not run in this job. |
| CI #29, `linux-ooc` | 61 passed, 1 failed in 125.04 s. The failure was POSIX `os.rename` returning `ENOTEMPTY` where the publication API/test expects `FileExistsError`. The two LightGBM task parameter cases executed without skips in this job. |
| CI #29, `full-python-postgres` | PostgreSQL 16 initialized and the full suite ran: 723 passed, 1 skipped, 19 failed, 8 warnings in 795.35 s. Sixteen failures used the default four-thread test budget on a runner reporting two logical CPUs; one was the POSIX publication error; two golden tests differed from checked-in fixtures. |
| CI #29, `windows-publication` | 36 passed, 1 failed. The feature-discovery CLI test used the default four-thread budget on a two-core runner; no Windows atomic-publication assertion failed. |
| [M6 PostgreSQL workers #6](https://github.com/sambaran01/Glassbox/actions/runs/39290569349) | Passed. PostgreSQL queue acceptance reported 9 passed in 12.77 s. |
| [M6 browser acceptance #6](https://github.com/sambaran01/Glassbox/actions/runs/39290569216) | Failed at the native `Target column` `<select>` because the Playwright test called `fill("target")`; the corrected test uses `selectOption("target")`. |
| [M5 clean-machine acceptance #11](https://github.com/sambaran01/Glassbox/actions/runs/39290569240) | Canonical bundle build passed; the T2 replay/plugin job failed with exit 2 during `glassbox verify`. The workflow redirected the verifier summary to a file and did not print the diagnostic. This failure is unresolved and was not changed speculatively. |

The 16 thread-budget failures are test setup defects, not grounds to lower
production admission. Affected tests now explicitly request one thread. The
POSIX publication path converts `EEXIST`/`ENOTEMPTY` into the API's documented
`FileExistsError` without replacing the existing destination. The M6 test now
selects the native `<select>` option. The Ruff line was wrapped without
changing its output. The 20 named affected Python tests pass locally; Ruff
check, Ruff format, core/engine mypy, frontend tests (53), typecheck, lint, and
production build pass locally.

The two full-suite golden mismatches remain open. The hosted logs show profile
and EDA fixture differences, while both tests pass on local Windows Python
3.12.10 with NumPy 2.5.3, PyArrow 25.0.1, and DuckDB 1.5.6. CI used Ubuntu and
Python 3.12.15. The exact dependency/platform source of the difference has not
been established, so snapshots and comparison strictness were not changed.

The remediation commit was published as `1b56e1d55f5004fa33e7e9b3de0781e713caa0dd`.
Fresh Actions results for that exact commit are:

| Workflow/job | Result |
|---|---|
| [CI #30](https://github.com/sambaran01/Glassbox/actions/runs/39299055504), `linux-ooc` | Passed: 63 tests in 156.82 s, with no skips. This includes all four LightGBM OOC lifecycle parameter cases (classification/regression for direct generated training and search/replay). Strict resource gating remained enabled. |
| CI #30, `windows-publication` | Passed: 38 tests in 24.68 s. |
| CI #30, `full-python-postgres` | Failed: PostgreSQL 16 initialized; 741 passed, 1 skipped, 2 failed, 8 warnings in 735.57 s. The failures are the two known 20K EDA/profile golden comparisons; snapshots were not changed. |
| CI #30, `checks` | Failed during test collection: seven API-related modules raised `ModuleNotFoundError: fastapi`; Ruff, format, and strict mypy steps had passed. The job installed the base package although these tests require the `service` extra. Local commit `93d7c94` changes this job to install `.[service]`; that commit has not been published or hosted-verified. |
| [M6 browser #7](https://github.com/sambaran01/Glassbox/actions/runs/39299055394) | Failed after Compose/PostgreSQL setup and prior acceptance steps succeeded. The Playwright test timed out after 20 s waiting for a `Last-Event-ID` request header after recreating the API container. The reconnect behavior still needs diagnosis; no speculative fix was made. |
| [M5 acceptance #12](https://github.com/sambaran01/Glassbox/actions/runs/39299055644) | Canonical bundle build passed. T2 replay/plugin acceptance failed with exit 2 shortly after its `ingest` stage; the workflow did not expose the verifier diagnostic. This is unresolved. |

The hosted full suite confirms the two golden failures are still present;
their platform/dependency root cause remains unknown. The one skipped test is
reported by pytest; it is not counted as a pass. The Bike Sharing result of
`cnt = casual + registered` (17,379 eligible, 17,379 matches, zero mismatches)
is prior acceptance evidence and was not rerun by CI #30. H3-E remains
incomplete: CI #30 was not green, the checks-job dependency fix is local only,
and the M6 reconnect failure remains unresolved. No production resource guard
or artifact verification was weakened.

## F1-A local evidence verification (2026-10-20)

F1 development runs on `feature/f1-model-failure-lab`, based on
`5c608e5828d73d345c3c1cf115ab70a48d0d7c19`. No commit, push, or branch change
was made.

### Generated-training acceptance

The final no-plan guard and explicit estimator-class metadata were followed by
fresh approved-plan generated training using
`GLASSBOX_REQUIRE_RESOURCE_TESTS=1`; the 1,342,177,280-byte integration
precondition and production admission logic were unchanged. A short pytest
basetemp avoids the Windows 260-character path limit. All three tasks passed:

| Task | Dataset rows | Held-out / exported rows | Actual serialized estimator | Probabilities |
|---|---:|---:|---|---|
| Binary classification | 480 | 96 / 96 | `sklearn.linear_model._logistic.LogisticRegression` | Two model-produced columns, class order `no`, `yes` |
| Multiclass classification | 480 | 96 / 96 | `sklearn.linear_model._logistic.LogisticRegression` | Three model-produced columns, class order `class_a`, `class_b`, `class_c` |
| Regression | 480 | 96 / 96 | `sklearn.linear_model._ridge.Ridge` | None |

All three compared actuals and predictions exactly with the generated full
validation output and registered physical source rows; the 96-row fixtures
covered evaluation positions 0 through 95. Tests checked the
approved dataset/schema/plan/model/source/split bindings, row positions and
identities, probability shapes/order/ranges/normalization, and repeatable
verification. A preliminary long-basetemp run hit Windows path-length error
206; the final short-basetemp run passed all four cases. This was an
environment path issue, not a prediction failure.

For traceability, the verified package hashes from those runs are:

- Binary: dataset `00cb1230277d5b3aaa07cacf0d293aabd229e7bad8d042cd7195e6492b620e99`, schema `dba7b1095ecc242c6e73e206b8f32e1f2e371e8fe347ea78d0559ac711f0249d`, approved plan `bee708a56338c049486c59e10d9a0c62361146ae8577b3ef9dc9c30d91c42e93` / plan bytes `3086cbf35bd4fe5b4e177a75b31a6dee2f72daffe6fcd82bc7cbe520356b6ac4`, model `ca6bc6f4a731d4daf04fe080b65c559ddcacbaa2ccc893ed2f51efbabd208a60`, source `7e56b2ad7e2ca8ebf0ea7d9d4c9eca6e999ff09bd5ecce5f5be68212d21dc8d7`, split `46e0eb9a52051ddbc73fe8bfe6b7ea7188351c4c52438864c44572e1bbcc280b` / assignments `be6f93d8c4a6b5568210efaaf3cbecf8fb42fd720ce0ddb13eda3e5f4a447732`, predictions `d58f7818c990677c124677b8441615c57d67835e56cdeac534ce02b94a24881f`.
- Multiclass: dataset `4933f74997009e8599915b8cf4365d2ca202a91d898d994c5e89db22eb728326`, schema `dba7b1095ecc242c6e73e206b8f32e1f2e371e8fe347ea78d0559ac711f0249d`, approved plan `9ac379311a731f1cda501e557e9198bf692c9df91d58691148d7411d125ecdbd` / plan bytes `976e221521e3f4d10bdd30b32606a3db256f0ab6c2117508bff2449dec0c6216`, model `490e756b197837a0a8ff67515df8d7cdba37cf9745cb5c447432849c27abeaf2`, source `7a6c6ffbf3fd352d1be18dd13c6d29b9246863518d6d5147d3269a35b2964d39`, split `0ed8f13963ff6f4699b8aa81fa2fd573a95b3e5963d3c7aa6667c73fc382d73` / assignments `43d72c9e268962d973c8fba28a78939dc9419165d5fc50de169785a5521151ae`, predictions `f882e83ab253ebae0a81fca562c8f97f45a68a76c5a253f7f6bd234f0d621367`.
- Regression: dataset `0d0b7f93ba4de71667fb615761badaf2a91d13f7c3c049364689f5a2e558176e`, schema `d52ed0f352d451031c1fc015f7e84dbdb0496b553ab99c19ab3199b47806e3`, approved plan `fbdff22bdd641cc6cdf63f1d0c1707756b753300ce2257f4a31446017a9fc8a1` / plan bytes `0ce62bd1270d5717bb1cb630da9e376d62c166007c22c7684e0e677c70ddb252`, model `c20029a9033c51bc1682020989ec5d3e79099c78ea4f4969fd359696850b2ddb`, source `5e23712c6a01efb6f83e4e516fe88fe325da6a33923d8ca1a4d77e0fe6dbf5ac`, split `586eed0902a6d98f0024be7bce8dd328da98b3e5963d3c7aa6667c73fc382d73` / assignments `ab154419bfc16e129121e2d872ac8da8e03744a8bed24998342e861b10d4eccd`, predictions `72d9b28206d4924c1615566c267fc3ba69c13d1f81da5d28f7abf31863bd0b99`.

The regression identity check found no incompatible estimator: the `logistic`
value is the approved candidate key, while generated code and the serialized
model use Ridge for regression. Run-info, `model.json`, and the evidence
manifest carry the observed fully qualified estimator class; `display_name`
is `Ridge`. This was checked against the serialized model in the fresh current-
source integration.

### Bounded export and failure coverage

The current-source 1.2M-row/240K-held-out actual generated-training test exported exactly
20,000 distinct validation positions, verified them against a 1,200,016-byte
split assignment, and repeated the same export hash three times. Six paired
enabled/disabled model artifact hashes were identical. Detailed measurements
are in [`benchmarks.md`](benchmarks.md): export 1,823,529 bytes; enabled and
disabled process-wall medians 7.468484 s and 7.776149 s; training-process peak
RSS 459,657,216 bytes; median verification 0.318580 s and peak verifier RSS
210,202,624 bytes.

Focused evidence tests cover atomic write interruption and replace failure,
corrupt Parquet, altered manifest, swapped model/source, altered model identity,
invalid/duplicate row positions and identities, schema/label/class-order
mismatch, invalid/nonfinite probabilities, stale plan approval, artifact
corruption, and unsupported metadata. Historical and out-of-core evidence
remain explicitly unsupported. No predictions are emitted without an
approved plan.

### Commands and limitations

| Command/check | Result |
|---|---|
| `.\.venv\Scripts\python.exe -m pytest tests/unit/test_evaluation_evidence.py tests/unit/test_training_ir.py::test_plan_aware_generator_consumes_ir_and_removes_unselected_models tests/unit/test_training_ir.py::test_plan_aware_serialization_keeps_dummy_finally_suite_valid tests/unit/test_experiment_core.py::test_generated_training_script_executes_on_tiny_parquet -q --basetemp .f3unit --tb=short` | 36 passed in 142.28 s |
| `.\.venv\Scripts\python.exe -m pytest tests/unit/test_reporting.py -q --basetemp .f3report --tb=short` | 8 passed in 64.03 s; includes regression estimator display |
| `.\.venv\Scripts\python.exe -m pytest tests/unit/test_reporting.py::test_regression_report_shows_ridge_and_preserves_candidate_identity -q --basetemp .f3report2 --tb=short` | 1 passed; HTML report shows `Ridge (candidate: logistic)` |
| `.\.venv\Scripts\python.exe -m pytest tests/unit/test_training_ir.py tests/unit/test_evaluation_evidence.py tests/unit/test_experiment_core.py tests/unit/test_execution_provenance_artifacts.py tests/unit/test_execution_provenance_contracts.py -q --basetemp .f2unit --tb=short` | 103 passed, 1 warning in 144.50 s before estimator-class metadata was added |
| `GLASSBOX_REQUIRE_RESOURCE_TESTS=1 python -m pytest tests/integration/test_evaluation_evidence.py -q --basetemp .f3i --tb=short` | 4 passed in 163.97 s on current source |
| `GLASSBOX_REQUIRE_RESOURCE_TESTS=1 python -m pytest tests/integration/test_evaluation_evidence.py -q --basetemp .f3b -s --tb=short -k 20k` | 1 passed in 116.50 s |
| `$env:GLASSBOX_REQUIRE_RESOURCE_TESTS='1'; .\.venv\Scripts\python.exe -m pytest tests/unit/test_training_ir.py tests/unit/test_evaluation_evidence.py tests/unit/test_experiment_core.py tests/unit/test_execution_provenance_artifacts.py tests/unit/test_execution_provenance_contracts.py -q --basetemp .f3provenance-current --tb=short` | 104 passed, 1 warning in 335.33 s on current source |
| `ruff check src/glassbox/provenance/evaluation.py src/glassbox/provenance/runtime.py src/glassbox/experiments/run_experiment.py tests/unit/test_evaluation_evidence.py tests/unit/test_training_ir.py tests/integration/test_evaluation_evidence.py` and corresponding `ruff format --check` | Passed |
| `python -m mypy src/glassbox/provenance/evaluation.py src/glassbox/provenance/runtime.py src/glassbox/experiments/run_experiment.py` | Passed |
| Rendered `training.py`: `ruff format --check` and `python -m py_compile` | Passed. Standalone Ruff reports the same 24 findings on the current package script and a retained pre-F1 package: 8 E402 conditional/late imports, 2 E501, 4 F811 duplicate imports, 9 F841 unused locals in disabled feature branches, 1 I001 import order; zero F821 undefined optional feature symbols. These findings are pre-existing and do not block generated execution. |
| Broad `tests/unit` attempt | Incomplete: Python 3.12 Windows Proactor socket-pair setup stalled before the API health test's first request; no pass claim |

The real-training commands and results were:

```powershell
$env:GLASSBOX_REQUIRE_RESOURCE_TESTS='1'
.\.venv\Scripts\python.exe -m pytest tests/integration/test_evaluation_evidence.py -q --basetemp .f3i --tb=short
# 4 passed in 163.97 s on current source; short basetemp avoids Windows path error 206.
.\.venv\Scripts\python.exe -m pytest tests/integration/test_evaluation_evidence.py -q --basetemp .f3b -s --tb=short -k 20k
# 1 passed, 3 deselected; emitted the current measurement report.
```

Docker is unavailable and no hosted F1/PostgreSQL/browser workflow was run.
H3-E M6 browser training acceptance remains a release blocker, separate from
F1-A development. The broad unit suite remains incomplete because the Windows
Python 3.12 Proactor socket-pair setup stalled before the API health test's
first request. No production guard was relaxed.

## F1-B verified failure analysis (2026-10-20)

The public Python entry point is `glassbox.reporting.analyze_model_failures`.
It accepts an F1-A package directory, the registered immutable Parquet dataset,
and an optional strict `FailureAnalysisConfig`. It reruns the existing F1-A
verifier, checks dataset and schema fingerprints, joins held-out physical row
ordinals, verifies source targets against exported actuals, and returns a
canonical version-1 report. The report has a separate SHA-256 identity and
does not modify the package. Historical, out-of-core, missing-plan, corrupt,
and mismatched evidence are unsupported or rejected; no replay or training-row
fallback is performed.

### Commands and results

| Command | Result |
|---|---|
| `.\.venv\Scripts\python.exe -m pytest tests/unit/test_failure_analysis.py tests/unit/test_evaluation_evidence.py -q --basetemp .f9aa --tb=short` | 45 passed in 11.67 s. Covers independent metric calculations, Wilson/Newcombe-Wilson intervals, Holm correction, confidence/Brier/ECE, cohort grouping and exclusions, bounded search, unsupported historical/out-of-core cases, artifact/model/plan corruption, dataset/schema/package digest mismatches, and hash tampering. |
| `$env:GLASSBOX_REQUIRE_RESOURCE_TESTS='1'; .\.venv\Scripts\python.exe -m pytest tests/integration/test_evaluation_evidence.py::test_f1a_prediction_evidence -q --basetemp .f9bb --tb=short` | 3 passed in 54.30 s. Actual generated binary, multiclass, and regression training; repeated report hashes matched; package and prediction artifact bytes stayed unchanged. |
| `$env:GLASSBOX_REQUIRE_RESOURCE_TESTS='1'; .\.venv\Scripts\python.exe -m pytest tests/integration/test_failure_analysis.py -q --basetemp .f9mb --tb=short` | 1 passed in 21.06 s. A real generated LogisticRegression fixture had an independently known failure band before analysis. |
| `$env:GLASSBOX_REQUIRE_RESOURCE_TESTS='1'; .\.venv\Scripts\python.exe -m pytest tests/integration/test_evaluation_evidence.py::test_f1a_20k_export_is_bounded_deterministic_and_measured -q -s --basetemp .f9kk --tb=short` | 1 passed in 119.53 s. Actual 20,000-row export, repeated analysis, report-hash equality, and post-analysis package verification. Measurements are in [`benchmarks.md`](benchmarks.md). |
| `.\.venv\Scripts\ruff.exe check src/glassbox/reporting/failure_analysis.py src/glassbox/reporting/__init__.py tests/unit/test_failure_analysis.py tests/unit/test_evaluation_evidence.py tests/integration/test_evaluation_evidence.py tests/integration/test_failure_analysis.py` | Passed. |
| `.\.venv\Scripts\python.exe -m mypy src/glassbox/reporting/failure_analysis.py` | Passed: no issues. |
| `.\.venv\Scripts\python.exe -m py_compile src/glassbox/reporting/failure_analysis.py src/glassbox/reporting/__init__.py tests/unit/test_failure_analysis.py tests/unit/test_evaluation_evidence.py tests/integration/test_evaluation_evidence.py tests/integration/test_failure_analysis.py` | Passed. |

The unchanged generated-training prerequisite is 1,342,177,280 bytes of
available memory. One early attempt was rejected before execution when only
194–276 MB was available; later final runs passed with 2.08–2.44 GB available.
No memory threshold or admission guard was changed. The complete `tests/unit`
suite was not rerun because the known Windows Proactor socket-pair stall makes
that suite incomplete; this is not reported as a pass. Hosted CI, Docker,
PostgreSQL, and browser acceptance were not run for F1-B. The H3-E M6 browser
training failure remains a release blocker.

### Generated report identities

Each entry below is the complete F1-A identity consumed by its F1-B report.
All are approved generated `IN_MEMORY` runs with 96 held-out validation rows.

```json
[
  {
    "task": "binary_classification",
    "estimator_class": "sklearn.linear_model._logistic.LogisticRegression",
    "report_hash": "9531a42c5c83b97cb0b77baa3a50c815eee1a0612635032c6563d7b13e25141d",
    "evidence_identity": {
      "package_manifest_sha256": "fd74153dfcceb976b9412c1202a0997eaff8506e18df3da4880fabb0a2a63864",
      "evaluation_manifest_sha256": "6f58cf4086f9d00a4e1e51791e9158e06bbf5b5b248673dfdaea266397063178",
      "prediction_sha256": "d58f7818c990677c124677b8441615c57d67835e56cdeac534ce02b94a24881f",
      "dataset_fingerprint": "00cb1230277d5b3aaa07cacf0d293aabd229e7bad8d042cd7195e6492b620e99",
      "schema_fingerprint": "dba7b1095ecc242c6e73e206b8f32e1f2e371e8fe347ea78d0559ac711f0249d",
      "approved_plan_identity": "abcb28743571dae4bfee372cb7a43738588ce563018ae078eec9e4f4d2453278",
      "approved_plan_sha256": "37cfd4691737c476ca99d51ec6f21baddfdae31c7bd72b96bde0155f7e39f3c7",
      "model_sha256": "ca6bc6f4a731d4daf04fe080b65c559ddcacbaa2ccc893ed2f51efbabd208a60",
      "generated_source_sha256": "9821082419fd975dd25ab8034be297cc2fcb42f0971ec003b70d2b4a9e675a6e",
      "split_identity": "46e0eb9a52051ddbc73fe8bfe6b7ea7188351c4c52438864c44572e1bbcc280b",
      "split_assignments_sha256": "be6f93d8c4a6b5568210efaaf3cbecf8fb42fd720ce0ddb13eda3e5f4a447732",
      "experiment_id": "EXP-2026-00001",
      "model_name": "logistic",
      "training_mode": "IN_MEMORY",
      "evaluation_partition": "validation"
    }
  },
  {
    "task": "multiclass_classification",
    "estimator_class": "sklearn.linear_model._logistic.LogisticRegression",
    "report_hash": "c4efec2763f658640911cd2a830705479463064abdbc0a3aa753e8fd0f56f38b",
    "evidence_identity": {
      "package_manifest_sha256": "a96e24af2f2c1d16f958891d50ca30db7b7eaee3bece1be464797cb46613eeb5",
      "evaluation_manifest_sha256": "fb13a98e4ec9276924dbdc773c6ac04ecf1d163d40d29a855f11d23af24c7121",
      "prediction_sha256": "f882e83ab253ebae0a81fca562c8f97f45a68a76c5a253f7f6bd234f0d621367",
      "dataset_fingerprint": "4933f74997009e8599915b8cf4365d2ca202a91d898d994c5e89db22eb728326",
      "schema_fingerprint": "dba7b1095ecc242c6e73e206b8f32e1f2e371e8fe347ea78d0559ac711f0249d",
      "approved_plan_identity": "9d5497e6cfe0d1c993c7d81b0e78ea29fca9053dba39359bcdba70030faf56be",
      "approved_plan_sha256": "779d04027d90d5e702d50398779a2ed7ac58fdd5aa05b4d6a2b17a83f1e54aff",
      "model_sha256": "490e756b197837a0a8ff67515df8d7cdba37cf9745cb5c447432849c27abeaf2",
      "generated_source_sha256": "3a7431e8b81b46818d6c7e6c8c2c3598ccfdfa7ce6d53e4547a0a7551c99aaa0",
      "split_identity": "0ed8f13963ff6f4699b8aa81fa2fd573a95b3e5963d3c7aa6667c73fc382d73",
      "split_assignments_sha256": "43d72c9e268962d973c8fba28a78939dc9419165d5fc50de169785a5521151ae",
      "experiment_id": "EXP-2026-00001",
      "model_name": "logistic",
      "training_mode": "IN_MEMORY",
      "evaluation_partition": "validation"
    }
  },
  {
    "task": "regression",
    "estimator_class": "sklearn.linear_model._ridge.Ridge",
    "report_hash": "799ebf26b80f3fd9f6bc51a0e77fd6d3f033e2816172b8552760b83a54d2c317",
    "evidence_identity": {
      "package_manifest_sha256": "40daadd059e88daba117c65aba6edb0e61694ebf87becdd5beefeb9b135a92a3",
      "evaluation_manifest_sha256": "8387c338f14aff138d5fc20fbeba6efb36557f9111b22e0490e20cb020eb4266",
      "prediction_sha256": "72d9b28206d4924c1615566c267fc3ba69c13d1f81da5d28f7abf31863bd0b99",
      "dataset_fingerprint": "0d0b7f93ba4de71667fb615761badaf2a91d13f7c3c049364689f5a2e558176e",
      "schema_fingerprint": "d52ed0f352d451031c1fc015f7e84dbdb0496b553ab99c19ab3199b47806e3",
      "approved_plan_identity": "6d76b59dd602beb220d85c881e083d83f0222ed8098952396f028fe87b3aaa22",
      "approved_plan_sha256": "44c593d5ae644cac6f862a86ea753a837602c71a7fddb3aed7d8091b8bc40eb8",
      "model_sha256": "c20029a9033c51bc1682020989ec5d3e79099c78ea4f4969fd359696850b2ddb",
      "generated_source_sha256": "b176c5477b44fdcaa27d9a8c41297642be305d9da9e91f98c0977521d9a6f3b6",
      "split_identity": "586eed0902a6d98f0024be7bce8dd328da98b3e5963d3c7aa6667c73fc382d73",
      "split_assignments_sha256": "ab154419bfc16e129121e2d872ac8da8e03744a8bed24998342e861b10d4eccd",
      "experiment_id": "EXP-2026-00001",
      "model_name": "logistic",
      "training_mode": "IN_MEMORY",
      "evaluation_partition": "validation"
    }
  }
]
```

The regression run's approved candidate key is `logistic`; the bound fitted
estimator is Ridge. Binary probabilities had two columns in verified label
order `no`, `yes`; multiclass had three columns in order `class_a`, `class_b`,
`class_c`; regression had no probability evidence. The measured aggregate
results are documented in [`evaluation-evidence.md`](evaluation-evidence.md).

The deliberately underperforming real training fixture used 4,000 source rows
and 800 held-out rows. Before invoking F1-B, the independent fixed band
`40 <= signal < 50` contained 76 held-out rows with 100% error; its complement
had zero errors. The engine's quantile band `[41.0783, 50.9973)` contained 80
rows with 85% errors versus 1.11% in the complement; its Newcombe-Wilson
difference interval was `[0.7442, 0.9012]`. Report hash:
`61a1cf7ee3b95250db9bbd2787ea6cbd46e0822051123cfa3a1daed97b65cf5f`.
This confirms an observed cohort association, not a causal claim.

The underperforming report's bound evidence identity was: package manifest
`b7e220033d55a5c1923d911d9c01951478aa0dffc0c76cd052e1907c9677144c`,
evaluation manifest
`0860c81a164f95a32f6dfc439e85b06e84fd64959a3fa8ea83d7d94473165928`,
predictions `873f51a912c486cfd463c637a9ba56ad3d5752f83dadc04233ace54ba84cffce`,
dataset `4615e9cd2836de220982de6c920f7a704363ceeb0e7b723f477636002ae715f9`,
schema `67b101185167d79cec22174b3b07d2a08bfa6f92cea29367474481a58d293315`,
approved plan `630dd9c37f267e6a50ebbc1eba17861d9cfebbf608eb7f84b24a07a755d4e96b`
with bytes `9ad3759667c77b13630305781e65cb6f4f57317dcab6bfd9b2c10965327998c6`,
model `afb628b87cfe6aef6fa92a2e67f0d7bd0cddf46e5ccd10e28631d5cef26bad72`,
generated source `92b95216e9cb58b61bf3b313c818d3f398cb86503ea9a967352956c0df5702b9`,
split `62e2429ce89d75d7f6465b30eb45d763cf7858caf357c922b9911432c80df2ad`
with assignments `c1a7cb23a6b57caaec6f291396ab976073b1d0d1512d0d992d0cce4281783873`.

## F1-C initial implementation check (2026-10-20; superseded below)

F1-C connects the existing F1-B report and verified F1-A package to the
experiment UI and durable worker. The API selects package/dataset paths from a
successful training job, derives cohort features from the approved plan, and
applies built-in sensitive/identifier name rules plus the operator
`GLASSBOX_FAILURE_ANALYSIS_BLOCKED_FEATURES` list. Stored report reads repeat
the job/evidence binding and current feature-policy checks. The browser cannot
re-enable blocked fields. The report-derived `actual_class` grouping is
reserved for class-wise error summaries and is not a source feature. These
name rules are not semantic data classification; operators must add
domain-specific sensitive or post-outcome fields. The UI shows verified
held-out metrics and row references without copying raw feature values and
labels cohorts as observed associations, not causes.

| Command | Result |
|---|---|
| `.venv\Scripts\python.exe -m pytest --basetemp .f1c-pytest-policy-final3-20261020 tests/unit/test_failure_analysis_api.py tests/unit/test_failure_analysis_job.py tests/unit/test_failure_analysis.py -q` | 31 passed in 5.65 s. |
| `.venv\Scripts\ruff.exe check src/glassbox/api/failure_analysis.py src/glassbox/api/app.py src/glassbox/core/settings.py src/glassbox/orchestration/failure_analysis_job.py src/glassbox/orchestration/worker.py tests/unit/test_failure_analysis_api.py tests/unit/test_failure_analysis_job.py tests/integration/test_api_workflow.py` | Passed. |
| `.venv\Scripts\python.exe -m mypy src/glassbox/api/failure_analysis.py src/glassbox/api/app.py src/glassbox/core/settings.py src/glassbox/orchestration/failure_analysis_job.py src/glassbox/orchestration/worker.py` | Passed: no issues in 5 source files. |
| `.venv\Scripts\python.exe -m py_compile src/glassbox/api/failure_analysis.py src/glassbox/api/app.py src/glassbox/core/settings.py src/glassbox/orchestration/failure_analysis_job.py src/glassbox/orchestration/worker.py tests/unit/test_failure_analysis_api.py tests/unit/test_failure_analysis_job.py tests/integration/test_api_workflow.py` | Passed. |
| `npm run typecheck; npm run lint; npm run test -- --run; npm run build` (from `frontend`) | Passed; 8 files / 56 Vitest tests, production build completed. |
| `npm exec playwright test -- --list e2e/failure-lab.spec.ts` | Passed test discovery: 1 browser test. This lists the test; it does not launch a browser. |

The real F1-B report prepared for the browser flow was revalidated and
recomputed from the verified F1-A binary package. Both report hashes matched:
`0cce7b5856d1ef084fd25b7c2903eb19ea4d924457cd816307b41ff64ecc0c72`. Its
package manifest SHA-256 is
`68a69f2b1794b3573fc4fe10c10d65a9a6438ae1e5440e6fbc2e4e6bb9575161`; it covers
96 held-out rows, 5 cohort findings, and 7 representative failures. The
reported source features `first` and `second` passed server eligibility; the
fixed `actual_class` dimension is label-derived. This package came from the
CLI and has no durable API training-job binding.

The browser test loads that real report but stubs HTTP. Playwright's pinned
Chromium was missing; installed Edge exited before page creation. A project-
local Chromium install failed because DNS could not resolve
`cdn.playwright.dev`. A real SQLite API/worker integration attempt was added
to `test_api_workflow.py` but stalled before reporting a result and was
interrupted. A separate isolated localhost service run uploaded and ingested
the synthetic dataset, then its plan job failed with `MEMORY_LIMIT` when host
availability fell to 339,804,160 bytes against the configured 2 GiB budget.
That run did not reach approved training, F1-B analysis, or report retrieval;
the API process was stopped afterward. The unchanged generated-training
precondition was not lowered. No complete live API/worker workflow or browser
session is claimed. The full Windows suite's known Proactor socket-pair stall
remains incomplete, and no hosted F1-C, PostgreSQL, or browser acceptance ran.
H3-E M6 browser training `TRAINER_ERROR` remains a separate release blocker.

## F1-C acceptance recovery (2026-10-20)

This section supersedes the earlier pending-browser and stalled-SQLite notes
above. It records a local Windows run only; no hosted or PostgreSQL result is
implied.

### Host and service boundary

The run used Windows build 26300, CPython 3.12.10, Node 26.10.0, npm 12.1.0,
Playwright 1.64.1, and cached Chromium 156.0.8078.4 from
`%LOCALAPPDATA%/ms-playwright/chromium-1248`. Visible memory was about 7.74 GiB;
free physical memory varied during the session (1.47–2.15 GiB in samples).
The app ran with its existing 2 GiB memory budget and one worker thread. Docker,
WSL, and PostgreSQL 16 were unavailable, so the real worker acceptance used the
supported SQLite backend. The Chromium download host could not be resolved;
the locally cached browser required no download. No secret environment values
were read or recorded.

Unprivileged loopback/socket access was denied by the workspace sandbox. The
same real SQLite integration passed with local networking permission, and an
actual Uvicorn server plus Vite were then used by Chromium over loopback. The
SQLite test uses HTTPX `ASGITransport`; the browser run separately exercised
the actual HTTP server. Python stack snapshots during the broad suite showed
long generated jobs and Arrow work, not an event-loop or SQLite deadlock. No
Windows event-loop workaround or resource-budget change was made. This
isolates the earlier stall to the restricted execution environment for the
observed run; it does not establish Windows socket behavior in every sandbox.

A controlled event-loop comparison confirmed the boundary. The default Windows
policy binary case passed in 64.68 s (the earlier three-case parametrization
had 2 deselections). Under the sandbox, forcing `WindowsSelectorEventLoopPolicy`
produced a 30 s faulthandler stack in `socket.py:accept` while
`asyncio.selector_events._make_self_pipe` created its wakeup pair, before the
first request handler; no asyncio task had been dispatched. The same Selector
case passed with local socket permission in **66.50 s**. This is a sandbox
socket-pair restriction, not a SQLite or application event-loop deadlock.

### Real API, worker, evidence, and report results

`tests/integration/test_api_workflow.py::test_http_upload_to_approved_training_and_prediction`
ran the upload → ingestion → plan → approval → generated training → F1-A
verification → durable F1-B analysis → API report retrieval flow for three
80-row CSV datasets, each with 16 held-out validation rows, plus a separate
4,000-row underperforming binary dataset with 800 held-out validation rows.
Every ingestion, training, and analysis job succeeded on its first attempt.
Real estimators, verified report identities, and outcome summaries were:

| Task | Training / analysis job IDs | Fitted estimator | F1-A package manifest | F1-B report hash | Held-out result |
|---|---|---|---|---|---|
| Binary | `23b498391e3d41d6af152747cc797e0f` / `f2997396cf034dc3b42a7e281a8d696d` | `sklearn.linear_model._logistic.LogisticRegression` | `2c75afd7d9589f5efef68a81bf6d9461afd6edfe5a914c57af5c301f52fc24bc` | `373df2efbe8c3a7be115fe0cf90e9854543e9760a84839b3cfc6fac0ebcf7592` | 5 errors, 2 cohorts |
| Multiclass | `4c671d3e9e85441991a25d75d2857937` / `c25a81d174994343aaf7d2dd93d30ac2` | `sklearn.linear_model._logistic.LogisticRegression` | `d04a95de6c52e298e0c2602b1e444f1b30a7c5d1fe51e49e817aa81a205c3f9b` | `91eb0d1a406e64bfdc4b28c9dacd9efb2528f0b8d9287fddc765c3dd4d0d801e` | 0 errors; fixed label order `class_a`, `class_b`, `class_c`; no failure examples fabricated |
| Regression | `d46e36354ff44f0a946a595138a39a57` / `c894c65860384eaeaed5a220ad76a866` | `sklearn.linear_model._ridge.Ridge` | `db1b3ae0802aa57f3c8dd4a3306685f6f3f287f51ef4bcfbeddc340de950b051` | `5ed7f1aea9a34014c27bfccccdac45d379d70369ad9427f6ed1ce118ee5d01f2` | MAE 0.066608, RMSE 0.077198, residual bias +0.025548; 3 cohorts |
| Deliberately underperforming binary | `ab9d9283f3de439284d7fade3799c81b` / `9c6ad6b9fc3b4cd2afd316abcfa865d6` | `sklearn.linear_model._logistic.LogisticRegression` | `85199b8cba461896261c29ba9c66cde51849ad8ca965589b5cb31a52fcd6a6ab` | `b58a3a8f1067a7d50643e79cde2c8b14f94c1b0420791f32618da6d8b002a426` | 4,000 source / 800 held out; 47 errors; known band 47/86 errors (54.7%) vs. 0/714 outside; 3 cohorts |

All four persisted reports passed their report-hash checks and remained bound
to the corresponding approved experiment, plan, training job, and F1-A package.
The full dataset, schema, plan, model, generated-source, split, prediction, and
evaluation-manifest hashes are in the untracked acceptance record
`.f1c-recovery-acceptance-20261020/api-acceptance-summary.json` and
`underperforming-api-summary-concurrent.json`; the report
manifests and source artifacts remain in the `.d3` and `.e9` test homes. API
reads did not change the training/analysis job lists and did not retrain or
modify the F1-A package. Four observed report GETs took 106–115 ms. Worker
training wall time was 17.0–17.2 s with sampled peak RSS 414–415 MiB; F1-B
analysis took 4.02–4.37 s with sampled peak RSS 185–186 MiB. These are 80-row
acceptance measurements, not scale benchmarks; plan time and report-file
publication time were not isolated from their enclosing jobs.

The SQLite integration command completed **3 passed in 186.62 s**. After adding
a cross-experiment isolation assertion, the binary case was rerun and completed
**1 passed, 2 deselected in 64.68 s**. The wrong-experiment options request
returned 404 `experiment_not_found` even when supplied a valid training job ID.
The underperforming case completed **1 passed, 3 deselected in 70.80 s**. Its
independently computed `40 ≤ signal < 50` held-out band contained 47 errors in
86 rows (54.65%); the complement contained zero errors in 714 rows. F1-B found
the nearby quantile band `[39.3464, 48.6687)` with 43/80 errors (53.75%) versus
4/720 (0.56%), a 95% interval `[0.4290, 0.6425]`, and status
`exploratory_low_expected_count`. This remains a measured association, not a
causal claim. Two simultaneous F1-B submissions with the same idempotency key
returned the same job ID and left one durable analysis job. Two simultaneous
report GETs returned the same report hash without changing persisted bytes.
Its training worker took 18.28 s at 418.2 MiB sampled peak RSS; F1-B took
4.21 s at 186.8 MiB.
The live browser also submitted `selected_features=["target"]` and received 422
`invalid_failure_analysis_controls` for all four tasks. This application has no
user/tenant authentication layer, so these checks establish experiment/job
binding and feature admission, not authenticated multi-user authorization.

### Browser acceptance

Cached Chromium exercised the persisted reports through the real SQLite-backed
API and Vite UI. The UI matched each report hash and estimator. Binary and
multiclass confusion-matrix rows and columns retained the verified label
ordering; confidence/calibration was displayed only for reports with verified
probabilities. Regression displayed the recorded MAE, RMSE, and residual bias.
Selecting a binary, regression, or underperforming cohort opened the associated
held-out source-row references and matching actual/predicted values. Regression
absolute-error quantiles render as labeled percentile/value tiles. The perfect
multiclass fixture showed no cohort buttons or invented failures. Refresh restored each
saved report without a training or analysis POST. The API denied the target as
a cohort field. All four runs had no browser console/page errors and passed
horizontal-overflow checks at 375, 768, 1280, and 1536 px.

Each run saved four screenshots plus `acceptance-result.json` under
`frontend/.f1c-recovery-acceptance-20261020/live-api-screenshots/`,
`live-api-screenshots-multiclass/`, and
`live-api-screenshots-regression/`, and
`live-api-screenshots-underperforming/`. The separate Playwright report-rendering
test passed once for each binary, multiclass, and regression report. After the
quantile display adjustment, the real persisted regression report was rerendered
in Playwright: **1 passed in 7.3 s**; screenshots are under
`frontend/.f1c-recovery-acceptance-20261020/playwright-regression-quantiles-ui/`.
`npm run test` passed all **56 tests
in 8 files**. Frontend lint, typecheck, and production build passed.

### Commands and broader checks

| Command | Result |
|---|---|
| `.venv\\Scripts\\python.exe -m pytest tests/unit/test_failure_analysis.py tests/unit/test_failure_analysis_job.py tests/unit/test_failure_analysis_api.py tests/unit/test_api.py -q --basetemp .e1` | 43 passed in 7.69 s. |
| `.venv\\Scripts\\python.exe -m pytest tests/unit -q --basetemp .e4 -o faulthandler_timeout=45` | 786 passed, 9 skipped, 2 warnings in 915.89 s. No failure. Periodic stack snapshots showed active 2M profiling and generated subprocess tests, which later completed. |
| `.venv\\Scripts\\python.exe -m pytest tests/integration/test_api_workflow.py::test_http_upload_to_approved_training_and_prediction -q --basetemp .d3 -o faulthandler_timeout=45` | 3 passed in 186.62 s for binary, multiclass, and regression before the concurrency assertion was added. |
| `.venv\\Scripts\\python.exe -m pytest tests/integration/test_api_workflow.py::test_http_upload_to_approved_training_and_prediction -q -k binary_classification --basetemp .e5` | 1 passed, 2 deselected in 64.68 s; verified wrong-experiment rejection. |
| Selector-policy binary integration under permitted local socket access (`asyncio.WindowsSelectorEventLoopPolicy`, same pytest case) | 1 passed, 3 deselected in 66.50 s; sandboxed attempt captured `socket.accept` blocked during selector self-pipe creation before dispatch. |
| `.venv\\Scripts\\python.exe -m pytest tests/integration/test_api_workflow.py::test_http_upload_to_approved_training_and_prediction -q -k underperforming_classification --basetemp .e9 -o faulthandler_timeout=60` | 1 passed, 3 deselected in 70.80 s; included concurrent idempotent submit and simultaneous report reads. |
| `.venv\\Scripts\\ruff.exe check ...` and `ruff format --check ...` on touched backend/test files | Passed; eight files formatted. |
| `mypy` on the four changed API/report/worker modules | Passed: no issues. |
| `npm run lint`, `npm run typecheck`, `npm run build`, `npm run test` (`frontend`) | Passed; 56 Vitest tests and production build. |
| `npm run test:e2e -- e2e/failure-lab.spec.ts --output .e3` with the generated regression report | 1 passed in 7.2 s. Binary and multiclass report-rendering cases also passed separately. |
| `$env:GLASSBOX_FAILURE_REPORT_PATH='<saved regression report>'; npm run test:e2e -- e2e/failure-lab.spec.ts --output .f1c-recovery-acceptance-20261020/playwright-regression-quantiles-ui` | 1 passed in 7.3 s against the persisted regression report; viewport screenshots refreshed after percentile/value rendering change. |

The actual API/worker workflow was not run on PostgreSQL 16, and no hosted CI
or hosted browser workflow ran. The existing H3-E M6 browser
`TRAINER_ERROR` and missing hosted acceptance remain release blockers. F1-C's
local SQLite end-to-end acceptance is complete within the tested scope; this
does not close H3-E or establish multi-user authorization, production-scale
service performance, or PostgreSQL behavior.

## F1-D verified model comparison (2026-10-21)

F1-D implements the strict `glassbox.model-comparison/1` report, F1-A
verification and stable evaluation-row alignment, paired metrics and bounded
uncertainty, optional F1-B segment comparison, immutable report/row-index
artifacts, durable SQLite jobs and typed API routes, and the React Compare
Models view. The worker does not retrain. The UI persists baseline/candidate
run IDs and the selected comparison job in the experiment URL so refresh
restores the same report. Wide tables remain in their own scroll panes; long
provenance hashes wrap.

### Focused checks

| Command | Result |
|---|---|
| `.venv\Scripts\python.exe -m pytest tests\unit\test_model_comparison.py tests\unit\test_model_comparison_api.py tests\unit\test_failure_analysis_api.py -q --basetemp .f1d-validation-20261020\pytest-final-20261021` | 35 passed in 6.56 s. This includes compatibility, stable-row alignment, exact metrics, uncertainty, segment eligibility, hash/corruption, API idempotency, and current F1-C feature-eligibility regressions. |
| `.venv\Scripts\ruff.exe check` and `ruff format --check` on the eight touched Python/test files | Passed; all checks passed and files were already formatted. |
| `.venv\Scripts\mypy.exe` on reporting/model-comparison, API/model-comparison, API/app, API/failure-analysis, orchestration/worker, and orchestration/model-comparison-job | Passed; no issues in six source files. |
| `npm run typecheck`; `npm run lint`; `npm run test`; `npm run build` in `frontend` | Passed; 9 Vitest files, 61 tests; lint, typecheck, and production build passed. |

### Real SQLite paired workflow

The real accepted pair is binary only:

| Side | Training job | Fitted estimator | Dataset fingerprint | Schema fingerprint | F1-A package manifest SHA-256 |
|---|---|---|---|---|---|
| Baseline | `768432a2403f4c289f55fbfdb5f28841` | `sklearn.linear_model._logistic.LogisticRegression` | `5aaf287f18e43c82df3d432e7aafb11cf53c9a1b69405d2b7168c417dc7640bd` | `67b101185167d79cec22174b3b07d2a08bfa6f92cea29367474481a58d293315` | `7fb1397ef50a7e5ae15b6ad4af6dbc11bd3ae8f3de4922465456129af7ded8a5` |
| Candidate | `ab9d9283f3de439284d7fade3799c81b` | `sklearn.linear_model._logistic.LogisticRegression` | same | same | `85199b8cba461896261c29ba9c66cde51849ad8ca965589b5cb31a52fcd6a6ab` |

Both are distinct successful generated-training jobs under approved plans.
They have identical fitted-model bytes (`b241eab34d8dd5bcd09b4550d97854811e7ec9357dd214e86b8b622eafe96940`), prediction Parquet bytes (`9c0bb9589ce95146d0da029ca38cce94b12b5a76cfc4570d30b05c087c3ac624`), and 800 exact validation rows. Their plan and source identities differ and are disclosed; identical plan/source hashes are not required.

Concurrent SQLite API submissions returned the same comparison job
`12f0d556fb4543839cc115897198e3ae`; the worker reached `SUCCEEDED`, and report,
row, and segment routes returned 200 after verification. The paired result is
`compatible_paired`; accuracy was 0.94125 for both models (delta 0), with 753
both-correct, 47 both-incorrect, and no discordant rows. McNemar is therefore
undefined rather than assigned a p-value. Row membership aligned exactly;
alignment SHA-256 is
`e84ef6ec7661a4c1e4d21ae66e1004b5814419c0e1fc41d2da4ad01f1f0f1231`.
Repeated analysis produced the same canonical report hash
`72a672b3fb2f153ee458498d554a5c60eaaf7bda49bd3cd5c1ff080581d3e090`; the
report JSON file SHA-256 is `e331dce03a9506650edcf1b4b0bd86b57b5e9e7f98f0144c945914bd8421cee`,
and the row-index SHA-256 is
`c9f7eaa039deac33d1eb507b0e73011d1478f0427b5f6b769dfd56ee0c14eab5`. Report
and row-index sizes were 113,205 and 662,143 bytes. The worker recorded 3.836 s
and 192.836 MiB sampled peak RSS for verification, alignment, analysis, and
publication together.

The shared exploratory F1-B segment has 80 rows (10% of evaluation), error
rate 0.5375 for both models versus 0.00556 in the 720-row complement. Its paired
loss interval is `[0, 0]`, with no improved/regressed rows. This is a repeated
failure pattern, not evidence that either model is better.

Five local API reads per endpoint had medians 588.48 ms for the 113,892-byte
report response, 601.46 ms for a 25-row response, and 577.32 ms for the
1,419-byte segment response. These timings include API verification work and
local HTTP overhead; they are not cold/cached separation or a scale claim.

### Real browser evidence

System Chrome 155.0.8059.85 loaded the actual SQLite-backed React page from
local Vite/Uvicorn, selected the two real jobs, submitted the idempotent
comparison request, rendered the verified report, navigated from the segment
to 25 verified rows (first source row `61`), and restored the report after
refresh. The training-job count remained 2 before and after. At 375, 768, 1280,
and 1536 px, document/body widths equaled the viewport. There were no browser
console errors, uncaught page errors, or unexpected request failures. Seventeen
`net::ERR_ABORTED` requests were normal React query cancellations during run
selection and page refresh. Screenshots and the machine-readable result are
preserved in
`.f1d-validation-20261020/browser-f1d-acceptance-final3-20261021/`.

### Global run selector and current-source browser follow-up (2026-10-21)

The API lists successful training-run identities across experiments at
`GET /api/v1/model-comparison-runs`; selected baseline and candidate evidence
is resolved separately through each run's experiment-scoped options route.
Comparison submission remains baseline-experiment scoped, while the worker
request binds both experiment IDs and dataset paths. Focused API/UI tests cover
a cross-experiment payload, but this SQLite workspace contains only the two
binary jobs listed above, both in `EXP-2026-00001`; a real cross-experiment
pair has not been executed.

Current-source Uvicorn, Vite, and system Chrome acceptance used the existing
SQLite scratch home and completed worker job
`7dc0f44d071644ad820a91f76a527ca9`. Its SQLite job row records
`SUCCEEDED`, one attempt, worker `f1d-cross-exp-worker-smoke`, and no error.
The global run list returned two jobs
(HTTP 200); both per-run evidence option calls, pair history, and report
retrieval returned HTTP 200. The browser selected both real runs and displayed
the persisted report and first 25 paired rows without submitting a training or
comparison job. The report is `compatible_paired` with 800 aligned rows and
alignment digest
`e84ef6ec7661a4c1e4d21ae66e1004b5814419c0e1fc41d2da4ad01f1f0f1231`.
Its canonical report hash is
`2be18f70a73a2fded89ee8e53820adf6a5d4519b63df6e8dc73dd43f28cf26e6`; report
file SHA-256 is
`22727304bbe31406d0008e9107338db683f4e2d42b46e543c2c9e1de95e1b07c`, and
the 656,863-byte row-index SHA-256 is
`9f2b86d429a16db50f12b46518c0fa34e3bb95e3e7a3099c4d6f2b46336f8add`.

Chrome 155.0.8059.85 captured 375, 768, 1280, and 1536 px screenshots after
responsive CSS transitions settled. Document and body widths equaled each
viewport. There were no console errors, uncaught page errors, or unexpected
failed requests. Results and screenshots are under
`.f1d-validation-20261020/cross-browser-20261021/`; the exact API/browser
harness is `cross-run-browser-smoke.cjs`. The five direct API reads took 950 ms
combined; page selection, report rendering, and four viewport screenshots took
7.225 s after the API reads. This verifies the current global selector and
persisted-report read path, not a real cross-experiment pair or a changed-model
acceptance.

A second current-source Chrome flow used the **Compare verified models** button
with the same two real generated runs and an idempotency key. The POST returned
202 and resolved to worker job `88e6597d244a4aa78826cf3bf4f90e16`; the worker
reached `SUCCEEDED` in 4.752 s at a sampled peak RSS of 192.637 MiB. The page
polled while the durable job was running, then displayed the verified report,
selected an exploratory segment, and loaded its 25-row held-out page. The report
hash is `72a672b3fb2f153ee458498d554a5c60eaaf7bda49bd3cd5c1ff080581d3e090`,
alignment hash is
`e84ef6ec7661a4c1e4d21ae66e1004b5814419c0e1fc41d2da4ad01f1f0f1231`, and row
index SHA-256 is
`c9f7eaa039deac33d1eb507b0e73011d1478f0427b5f6b769dfd56ee0c14eab5`. The
report file is 113,205 bytes (SHA-256
`e331dce03a9506650edcf1b4b0bd86b57b5e9e7f98f0144c945914bd8421dcee`); the row
index is 662,143 bytes. After refresh, the same report remained visible. The
training-job count stayed at two, confirming comparison navigation did not
retrain either model. The flow captured all four viewport widths with equal
document/body and viewport widths, no console or page errors, and no failed
requests. Results and screenshots are under
`.f1d-validation-20261020/cross-browser-20261021/retry-current-source-20261021/`.

This report omits optional F1-B segment reports, unlike job
`12f0d556fb4543839cc115897198e3ae`, which binds two F1-B report digests. They
are distinct evidence inputs and report contents, so their canonical hashes
(`2be18…` and `72a672…`) are not expected to match.

### Remaining acceptance gaps

No comparison of two real multiclass packages or two real regression packages
has run. The only real pair is byte-identical and demonstrates deterministic
zero-delta handling, not a genuine improvement/regression pattern. No real
cross-experiment pair, paired 20,000-row comparison, or 1M-row comparison
benchmark ran. The latest available-memory sample was 1.685 GiB of 7.731 GiB,
below the unchanged 2 GiB generated-training admission requirement; no budget
or guard was lowered. PostgreSQL 16
and hosted CI were not run. The broader Python unit suite was attempted with
`.venv\Scripts\python.exe -m pytest tests\unit -q --basetemp .f1d-validation-20261020\pytest-broad-20261021`;
it stalled for over two minutes at API fixture `test_health_readiness_and_job_0`
without a test result and was interrupted. No assertion failure was observed,
but the suite is not counted as passing. The known Windows Proactor socket-pair
restriction remains environmental; this F1-D browser/API run used approved
local-only loopback access. H3-E M6 browser `TRAINER_ERROR` remains an

F1-E work has since started; the acceptance and completion status are recorded
below.

## F1-E evidence-grounded improvement advisor (2026-10-21)

F1-E adds the deterministic `glassbox.improvement-advice/1` report and
`glassbox.improvement-advice-rules/1` registry, with API operations under
`/api/v1/experiments/{experiment_id}/improvement-advice` and persisted report
retrieval under `/api/v1/results/improvement-advice/{job_id}`. All current
proposals are investigative and require a separately reviewed approved plan.
The advisor does not write a plan, start training, or mutate model/evidence
artifacts. It can return zero recommendations. See [ADR-0020](adr/0020-evidence-grounded-improvement-advisor.md).

Current-source generated-model acceptance ran binary, multiclass, and
regression advice through the real SQLite API and durable workers. Reports
matched verified F1-A/B/D identities and were retrieved after worker success.
The binary case reused the 20K-row varied-model pair from F1-D8. Its displayed
accuracy change is independently supported by the underlying transitions:
baseline-only correct 767, candidate-only correct 6,177, both correct 12,058,
both wrong 998; `(6,177 - 767) / 20,000 = +0.2705`. This is a measured F1-D
evaluation difference, not an F1-E prediction of future gain.

| Task | Advice job | Result | Rule IDs | Canonical advice SHA-256 | Published file SHA-256 |
|---|---|---|---|---|---|
| Binary, 20,000 aligned rows | `6a29cdefdd5040daad27008e2d919ff9` | 9 recommendations; worker 14.795 s, 250.59 MiB sampled peak RSS | `F1E-COMPARISON-003`, seven `F1E-COHORT-001`, `F1E-CLASS-001` | `29d9c7e2ce4fb00438e6ac010b84c6e0fc333c7619aba058dba2df428ba3e397` | `3456ba87231c733a2ffd3650b2997f6ee7581f80f61da3061b8439a171c28419` |
| Multiclass, 96 aligned rows | `a5b324a5aa394b7a996f6a3cc1eeec57` | 2 recommendations; worker 4.494 s, 223.117 MiB sampled peak RSS | `F1E-COMPARISON-004`, `F1E-CALIBRATION-001` | `0f792decdc26bc500bd4d412a322491853f29449ce4dd3b72ce6a178cd0b969e` | `63feaae3785ccf8588aafc87092819312f65e302f77d8dbc42378e9182ba14dd` |
| Regression, 96 aligned rows | `0a6d241f6d23423ca5dd936c20e00bea` | `INSUFFICIENT_EVIDENCE`, zero recommendations; worker 3.667 s, 223.449 MiB sampled peak RSS | none | `1d7a9cb27f30efb122ea55635520ecc3093d0bfa14cf03eae8510c590e594e48` | `02765289c03a4094bfa85e60154b9c3caf209e11d1c53ef3c885f90884f9fc4d` |

The current binary advice identity binds training job
`bdbfd167f6614d9dbc145f31a5d1ecbf`, approved plan
`f26125ff26309c295d7987b2d8b419878940b87a3aa2d3835efc3a4e041b06cf`, model
SHA-256 `00f8f667517306e8c495804cc1c89b0af929a1f5bd4292cd2817b6c090ef9772`,
F1-A package `7630345db30197a36a93e65282f073928f2f139255fbaeab19058ef280e61f35`,
evaluation manifest `6699cb420f1c15293bd65e6785ac3e7e7854e3138e7682e775c419996f44d552`,
prediction artifact `16178a3677fd9ada7ef9cd0a5656009dd0c0705c6cd1bc6732acbf28bf554ee2`,
F1-B report `9abaf9701609dff5abe1b0d3827c43a9289400927d89d75bded853c1aea77510`,
F1-D report `a32034b218d815b1c28d60215b397f31769b7a0c22025e6dd8313a939479c485`,
and row alignment `f689532999bb32ef5d265840e4c03bf98cbadfdbbca5849bad32b452980b78ff`.
Its comparison follow-up is grounded in 13 bounded high-confidence candidate
errors found among 200 stored paired examples at threshold 0.9; it does not
claim that 13 is the population count. It also emits six supported F1-B cohort
investigations. Outcome-selected cohorts remain exploratory and are not
causal. The report explains that neither model should be selected from one
aggregate metric alone.

For the multiclass row, the F1-D report SHA-256 is
`31a90a7635c9cf8b45bdfc63cb96d66bc94c3757b4150bb0987ce86545150256`; the
baseline F1-A package is `a6662715b1ffe4b9544e77418d726ec06c0832a696ff787dfb50ca96aca68d76`.
For regression, the F1-D report SHA-256 is
`fa5adc41b86b363d3bc7f1f999507d53dbc4fbec8231f90f2b9a33ed1c79f5ad`; the
baseline F1-A package is `74e0d5c0225debba29811fb31e1806e7f717b60280e4bd4cccf3885ef7b6a503`.
The regression pair's MAE was 1.734009 versus 1.922660, with candidate-minus-
baseline MAE +0.188651 and 46 improved/50 regressed rows. No regression advice
rule met its configured evidence criteria, so the correct output was zero
recommendations rather than a fabricated residual diagnosis. This acceptance
does not satisfy a positive concentrated-residual regression case.

The real regression F1-B report contained 13 residual cohorts, but every
finding was labeled `insufficient_support` with 19–20 rows. An advisor request
with `min_cohort_rows=10` still returned zero recommendations because lowering
the advisor threshold cannot override F1-B's statistical-support decision.
The durable job `9e39ba8b3d194e0794120b9023fff197` returned
`INSUFFICIENT_EVIDENCE`, reason `NO_RULE_THRESHOLD_MET`, and report SHA-256
`0ac6e8b71ce12bbf1b20d9713a6f22e14c9350bd6412be15848b6c2eeaf22b70` (published
file SHA-256 `d08c7f607a193c4c08b55f17eb62b32a8f53a0b9cf4c05f59a5aba5b12d582b4`).
Report readback verified, including regression target-range dimensions as
monitoring strata rather than eligible input features.

A separate clean generated binary run used a threshold-separable target and
actual LogisticRegression training. Durable training job
`abb9dd276059474f8bd3c15d0f22d276` produced 118/120 correct validation rows
(98.33% accuracy) and two errors. API F1-B job
`38517378397d41a192201e08e6cfea43` reported the verified evidence; API/worker
F1-E job `b8910e4ae3d44aa183aff83487db88e7` returned zero recommendations with
`INSUFFICIENT_EVIDENCE`. This report binds plan identity
`9ae96c4045874b715933d77e5763077f81361b582df68850c975871f60d7d9c8`, F1-A
package `4071f5e8cfaf9215baadbc4621494487be5ff0f4ed5324813ea1afdfadd41aa74`,
F1-B report `968196a09995054409a78333b6957499427523830f1ea107a7b10d0fa03c5259`,
and advice SHA-256
`2144827a74ee0e7859d87cafad1f2f5639cba0de262809e7f6d86c59becd9014` (published
file SHA-256 `32235e48ba3c093fb24dd273bb85b23d743bfcb412b0116fccc965082e07748f`).
The clean-model report also records that no F1-D report was supplied.

Two concurrent same-key submissions in the binary home returned the same
logical job ID `9a3b457fb0a44610b6612c57c16c797d` and completed once. Report
reads reverified the published artifact and source report bindings. The
browser loaded nine binary recommendations from the persisted report,
expanded provenance to verify the approved-plan and F1-D identities, refreshed
without another submission, and captured screenshots at 375/768/1280/1536 px.
Every viewport had document scroll width equal to viewport width; there were
no browser console, page, or HTTP errors. Training-job counts remained 2 before
and after the browser review. Machine-readable browser results are at
`/tmp/f1e-final-browser-results-current.json`; final-code screenshots are at
`/tmp/f1e-final-live-{375,768,1280,1536}.png`. The current report rendered nine
recommendations before and after refresh, with SHA-256
`29d9c7e2ce4fb00438e6ac010b84c6e0fc333c7619aba058dba2df428ba3e397`.

System Chromium also loaded the persisted multiclass report with two
recommendations and the regression report with `INSUFFICIENT_EVIDENCE`; both
views survived refresh without errors. The clean generated binary report was
also opened in the browser and showed the empty-result state after refresh.
Results are recorded in `/tmp/f1e-multiclass-browser-results.json`,
`/tmp/f1e-regression-browser-results.json`, and
`/tmp/f1e-clean-browser-results.json`. These task-specific browser passes did
not repeat the four-width sweep; that sweep was performed on the binary view.

The final focused Python run passed 39 unit/API/job tests; the generated
comparison integration passed three task cases in an earlier combined 40-test
run before the final F1-E evidence-policy safeguards were added.
Ruff passed, and mypy passed on six changed Python modules. An initial mypy
run identified three untyped path/eligibility values; explicit runtime
validation was added, after which mypy passed. Frontend typecheck and the
serial suite passed (63 tests, 10 files); the initial parallel run timed out in
four unrelated workspace tests and is not counted as passing. API/worker
measurements on the current binary 20K case: report file 38,427 bytes; five
cached report reads had 699 ms median latency (632–794 ms); the API response
was 38,900 bytes including the result envelope.
bytes. Multiclass and regression cached-report medians were 310 ms and 306 ms.
The browser's advisor render after selecting the tab measured 3.280 s in one
local run. These are single-host observations, not scale claims.

F1-E remains **not locally complete**. A real binary API/worker/browser path,
multiclass and regression API/worker paths, paired comparison trade-off, zero
recommendation case, report integrity, concurrent idempotency, no-training
side effect, and responsive browser checks have passed. An adequately
supported positive regression-cohort recommendation, corruption/staleness and
adversarial blocked-feature live API cases remain incomplete. The real
clean-model training, API/worker/browser, and zero-recommendation case passes.
PostgreSQL 16, hosted CI, broad Python suite, and H3-E M6 remain separate
release gates. No F1-E result claims future model improvement.
At this F1-D recovery checkpoint, F1-D was not locally complete and F1-E had
not started.

### F1-D recovery attempt (2026-10-21)

A follow-up resource check on Windows 11 / Python 3.12.10 found only
424,923,136 bytes available (0.396 GiB), below the unchanged 1.25 GiB
generated-training test prerequisite and 2 GiB training budget. A focused
comparison/API pytest rerun was started, produced no test result for 30 seconds,
and reduced available memory to 32,329,728 bytes. I interrupted that run; it is
not a pass. Available memory recovered to 547,155,968 bytes after stopping it.
No resource guard was changed and no training job was started.

The alternate local environments were unavailable: Docker 29.8.2 client could
not connect to `dockerDesktopLinuxEngine` because the named pipe was absent;
WSL returned `Wsl/E_ACCESSDENIED`; no PostgreSQL connection variables were
configured, and the service manager denied access. The compatible generated
binary packages found in preserved scratch data remain repeatability controls
with identical prediction-artifact hashes. Metadata inventory found no
reverified compatible pair with different predictions, and no valid real
multiclass or regression pair. PostgreSQL, hosted CI, varied-model training,
and a real aligned 20,000-row comparison remain blocked. The existing F1-D
local identical-model browser result is unchanged; no new browser claim is
made. H3-E M6 `TRAINER_ERROR` remains a separate release blocker.

F1-D7 rechecked local resources before attempting distinct-model acceptance.
`psutil` reported 674,070,528 bytes available of 8,301,043,712 total (91.9%
used), below the unchanged 1,342,177,280-byte generated-training test
precondition and the configured 2 GiB budget. No plan or training job was
started, and no resource guard was changed. Docker, WSL, `psql`, and GitHub CLI
were unavailable, so PostgreSQL 16, hosted CI, and an alternative Linux runner
could not be used. The previously accepted 800-row SQLite/Chrome run remains
the only F1-D live comparison; it is not a varied-model acceptance.

As a read-only check, the saved job `88e6597d244a4aa78826cf3bf4f90e16` report
passed `ModelComparisonReport.verify_hash()`. An independent pass over its
800-row worker output found 800 unique stable evaluation IDs and source-row IDs,
identical baseline/candidate row identities, 0.94125 accuracy on both sides,
and transitions of 753 both-correct, 47 both-incorrect, and zero discordant.
The normalized confusion matrix `[[603, 0], [47, 150]]` and per-class metrics
match the report. With zero discordant pairs, McNemar is correctly reported as
undefined; the accuracy-difference interval is `[0, 0]`. This independently
reconciles the identical-model control, but does not satisfy F1-D7's distinct
binary, multiclass, regression, cohort-difference, or 20K paired requirements.

### F1-D retry (2026-10-21)

On Windows / Python 3.12.10, the available-memory sample was 994,603,008 bytes
of 8,301,043,712, below the unchanged 1,342,177,280-byte generated-training
prerequisite. The local PostgreSQL port accepted TCP connections, but
`psql -w` failed with `fe_sendauth: no password supplied`; the server version
and database were not verified. Docker Desktop's Linux engine was unavailable
and its `docker-desktop` WSL distribution was stopped.

The first focused test command used the global Python installation and failed
collection because `glassbox` was not installed in that interpreter. Re-running
with the repository environment passed:

```powershell
.venv\Scripts\python.exe -m pytest -vv -x tests/unit/test_model_comparison.py
# 15 passed in 19.17s
.venv\Scripts\python.exe -m pytest -vv -x tests/unit/test_model_comparison_api.py
# 2 passed in 9.55s
.venv\Scripts\ruff.exe check src/glassbox/reporting/model_comparison.py tests/unit/test_model_comparison.py
.venv\Scripts\ruff.exe format --check src/glassbox/reporting/model_comparison.py tests/unit/test_model_comparison.py
# All checks passed; 2 files already formatted
```

The two focused files therefore have 17 passing unit tests in this retry. These
tests cover contracts and synthetic alignment cases, not the required real
varied-model pairs. Test execution reduced available memory below the generated
training prerequisite. No generated training, 20K paired benchmark, PostgreSQL
comparison, or browser acceptance was run, and no source behavior or resource
guard was changed. Two later idle samples fluctuated from 1,351,639,040 bytes
free (only 9,461,760 bytes above the prerequisite) to 706,318,336 bytes 15
seconds later. No generated-training command was started during this transient
window. F1-D remains incomplete.

### F1-D generated varied-model follow-up (2026-10-21)

On the Linux cloud environment, generated genuine LogisticRegression and
RandomForest model packages from separate approved plans and experiments for
binary classification, multiclass classification, and regression. Each pair
used the same registered dataset and seed; the engine verified both F1-A
evidence packages, then aligned their held-out predictions by stable row ID
and checked ground truth before analysis. All three were
`compatible_paired`; each used experiments `EXP-2026-00001` and
`EXP-2026-00002`, distinct model hashes, and distinct prediction hashes. This
was a direct engine acceptance of generated artifacts, not a durable API or
browser run with these varied models.

| Task | Paired rows | Observed comparison | Analysis time | Sampled process peak RSS |
|---|---:|---|---:|---:|
| Binary | 20,000 | Accuracy 0.64125 → 0.91175; candidate-minus-baseline +0.27050; 12,058 both correct, 998 both wrong, 767 baseline-only correct, 6,177 candidate-only correct | 2.951 s | 398.266 MiB |
| Multiclass | 96 | Accuracy 0.90625 → 0.85417; delta -0.05208; exact McNemar p=0.22656; 95% paired interval [-0.12500, 0.01042] | 0.066 s | 294.250 MiB |
| Regression | 96 | MAE 1.73401 → 1.92266 (delta +0.18865); RMSE delta +0.10050; R² delta -0.02067; 46 improved, 50 regressed, 0 unchanged | 0.176 s | 296.531 MiB |

The binary accuracy-difference interval was [0.26345, 0.27730], with 6,944
discordant pairs. The exact two-sided McNemar result underflowed to 0.0 at
reported floating precision for this large discordance; this is an observed
evaluation difference, not a causal claim. The multiclass interval includes
zero and its exact test does not establish a difference. Regression used the
report's paired percentile bootstrap (500 resamples, seed 1741); the small
96-row sample limits inference. Repeated evaluation-based model selection can
also bias these intervals.

The 20K binary run took 2.951 seconds for verification, row alignment,
analysis, and row-index publication, and sampled 398.266 MiB process peak RSS.
Its row index was 15,888,225 bytes. The canonical report SHA-256 is
`424eb0ec891854e233e14f4692cc8fb201a8ab78faf2dfc92b2013bef57efd27`; the
serialized report file SHA-256 is
`55198a918d5229fd1a50770e514e55eafe87a772fc21e3963a94c80087ffc482`; and
the alignment SHA-256 is
`f4c11997ba3abccbd0482e8b3ab59a5bb6b29041127382814f17c3e97f0381ff`. The
multiclass and regression canonical report hashes are respectively
`b4d4ba3f0203225d127bc331df850ced51bc7bea6912e45ab59a5d355799149a` and
`762146db5fd86ffa5eb58eb968298ec6d7286bf4eb22d21cebdab18649e612d7`.
Machine-readable records and generated artifacts are outside the checkout at
`/workspace/.glassbox-onboarding/f1d-varied-pairs/`.

The repeatable test `tests/integration/test_model_comparison_generated.py`
retrained binary, multiclass, and regression model pairs and passed all three
cases in 109.28 seconds. These test runs reverified both generated F1-A
packages, asserted distinct experiment/model/prediction identities, compared
96 held-out rows per task, and verified the report hash. Focused
unit tests for the report/job cleanup and comparison API passed (18 tests in
7.41 seconds). Ruff check and format validation passed for all five changed
Python files. Mypy did not complete cleanly: the local environment lacks the
optional `xgboost` package, which is imported through the comparison module's
dependencies. The `--follow-imports=skip` diagnostic likewise lacked typed
dependency information and is not counted as a passing mypy check.

The follow-up also found that POSIX no-replace publication uses a hard link
and leaves its temporary source unless explicitly unlinked. Report and row
index publishers now remove their temporary source after publication; focused
unit tests assert this cleanup. PostgreSQL and hosted CI remain unverified.
The varied model pairs have not passed through durable API submission and the
browser UI, so F1-D remains locally incomplete. No 1M-row capability is
claimed. H3-E M6 `TRAINER_ERROR` remains a separate release blocker.

### F1-D8 live varied-model API and browser acceptance (2026-10-21, Linux)

The previously generated varied-model seed and approved plan setup was reused,
but the saved evidence packages lacked durable `training_job_id` bindings. To
exercise real API provenance, the same model/dataset configurations were
trained through the SQLite durable worker; each model was a genuine generated
LogisticRegression or RandomForest model. Comparison jobs were submitted over
the API, transitioned from `QUEUED` to `SUCCEEDED`, and report output matched
an independent `compare_verified_models(...)` execution on the exact API-owned
evidence packages. The API's report and row-index files passed digest checks;
row-page totals and transition/segment filters reconciled to report counts.

| Task | Durable training pair | Compare job | Paired results | Canonical report SHA-256 | Alignment SHA-256 |
|---|---|---|---|---|---|
| Binary, 20,000 rows | `bdbfd167f6614d9dbc145f31a5d1ecbf` / `410c191795fa4de191b1e3d5b533e9f5` | `3170007ca56c43d9a0a15497286542cd` | Accuracy 0.64125 → 0.91175 (+0.27050); both correct 12,058, both wrong 998, baseline-only correct 767, candidate-only correct 6,177 | `3dca4d54ec569d09726457e32a13b6a5ea04180e5074c55243887f0298b7905e` | `f689532999bb32ef5d265840e4c03bf98cbadfdbbca5849bad32b452980b78ff` |
| Multiclass, 96 rows | `9241fbd83fb2411a896e2d88b940a266` / `57708c6a5b2344b8a70789886cf46137` | `c92a01a58ba84b9ca54a6a44426e1e81` | Accuracy 0.90625 → 0.85417 (-0.05208); both correct 79, both wrong 6, baseline-only correct 8, candidate-only correct 3 | `31a90a7635c9cf8b45bdfc63cb96d66bc94c3757b4150bb0987ce86545150256` | `a15048434d39e4ed7910dcf23a012ecad1edb58c97ed3d8681c321363bf6f7cb` |
| Regression, 96 rows | `dc6a39af515245149a9b4d1db65d764d` / `9c9f767e31a64a13b182d9c757cbae47` | `5cad1585f7344fe291b25be15d8f7654` | MAE 1.734009 → 1.922660 (candidate-minus-baseline +0.188651); RMSE delta +0.100495; R² delta -0.020671; improved 46, regressed 50, unchanged 0 | `fa5adc41b86b363d3bc7f1f999507d53dbc4fbec8231f90f2b9a33ed1c79f5ad` | `cddf342a44b1a0f28c12a66691d20b0d6fb5b0f91972e43e71996a30be06ff0c` |

The 20K binary candidate-only and baseline-only correctness counts independently
reconcile to the reported paired accuracy delta: `(6,177 - 767) / 20,000 =
0.2705`. This acceptance therefore verifies the actual transitions rather than
relying on the displayed aggregate. Binary row-index SHA-256 is
`0bd50e8811b2dd959d601ad58ca51d5b2076c52e5242f46412ceb1d157c4e633` (15,888,225
bytes); its serialized report file SHA-256 is
`35a0f6c98cb1e02032284710a0abfaa637e90009a46267f7d30160b7b951829a`. The
segment-enabled binary comparison used the same alignment hash and produced
canonical report hash
`a32034b218d815b1c28d60215b397f31769b7a0c22025e6dd8313a939479c485`, persisted
report SHA-256 `d1057a8d2e07fc3668f859fd25bc9ed8250b2319acfb5706c6351c22a5019fec`,
and row-index SHA-256
`dac0dbdadb90bdd4c07ba2e9f24e390a1fc51a966728e480d55769368427ff16`. Its
selected F1-C segment had support 4,000; the segment-filtered API page reported
4,000 total matching rows while returning a bounded 25-row page.

System Chromium 154.0.8037.57 on the live Vite + Uvicorn app loaded the persisted
comparison by run/job IDs without submitting another comparison. Binary view
checks included 64.13%, 91.18%, +27.05 percentage points, all four transition
counts, a 6,177-row candidate-improved filter, the 4,000-row selected segment,
report/alignment provenance, and refresh without resubmission. Multiclass
rendered 90.63%, 85.42%, -5.21 points and filtered the two discordant groups to
8 and 3 rows. Regression rendered MAE, RMSE, and R² deltas and filtered improved
and regressed rows to 46 and 50. All three refreshes submitted zero new
comparisons and had no browser console or page errors. Multiclass/regression
segment status was correctly `unsupported` because no F1-B segment-discovery
report was attached to those model pairs; binary exercised the supported
segment navigation flow. Binary had no horizontal overflow at 375, 768, 1280,
and 1536 px. Screenshots and raw browser records are external to the checkout
under `/workspace/.glassbox-onboarding/f1d-live-api/browser/`.

Live acceptance found two defects and added regressions for each: overlapping
segment memberships were not sorted/unique in row evidence (now sorted before
publication), and percentage display used floating-point rounding that rendered
91.175% as 91.17% (now rounds basis points to 91.18%). The segment ordering
unit test and frontend percentage test cover these cases.

Verification for this follow-up: focused Python comparison/API/job tests passed
(18 tests); generated-training comparison integration passed all three tasks
in the prior checkpoint; frontend suite passed serially (62 tests in 37.02 s);
frontend focused comparison tests passed (6 tests); typecheck, lint, and
production build passed. Mypy passed for the comparison engine and worker with
`xgboost==3.1.1` installed into an isolated temporary target. Ruff check,
format validation, and `git diff --check` passed. The broad Python suite was
not rerun. PostgreSQL 16 and hosted CI were not run; SQLite local acceptance
is complete, while those remain release gates. No 1M-row capacity is claimed.
F1-D is locally complete and F1-E has not started. H3-E M6 `TRAINER_ERROR`
remains a separate release blocker.

## F1-E2 regression evidence and security acceptance (2026-10-21)

This acceptance supersedes the earlier F1-E checkpoint's local-incompletion
status; the recorded earlier failures and their evidence remain unchanged.

The earlier regression advisor returned zero recommendations for the correct
reason: F1-B's thirteen residual cohorts had only 19–20 rows, below its
unchanged 30-row minimum. No threshold was lowered. The new deterministic
fixture has 8,000 rows, `signal ~ Uniform(0, 100)` from NumPy seed 41729, and
`target = 0.5 * signal + 25 * I(signal >= 80) + N(0, 0.5)` with per-row seeds
9000+row. A real approved in-memory Ridge run used the fixed random split
recorded by the plan. Predictions were generated by the actual training job;
the test independently joined them to the registered source rows using
`source_row_id` before measuring the known nonlinear region.

The validation partition contains 1,600 rows. The F1-B upper signal interval
`[79.474732168, 99.96332844]` contains 320 rows; independently recomputed MAE
is 10.344463712 versus 5.360070624 over its 1,280-row complement, a difference
of 4.984393089 (F1-B 95% interval [4.731623307, 5.237162870]). The cohort's
mean `predicted - actual` residual is -9.504383, consistent with
underprediction in the nonlinear region; the complement mean residual is
2.738619. The independently specified `signal >= 80` region has 309 held-out
rows and MAE 10.277720. F1-B returned four supported findings overall; two
use the eligible `signal` feature and two are target-value monitoring strata.
The report's Holm-adjusted status is `statistically_supported` for the
eligible signal interval. These remain evaluation-selected descriptive
associations, not causes or a guarantee about another model.

Real identities and report hashes:

| Artifact | Identity |
|---|---|
| Experiment / training job / estimator | `EXP-2026-00001` / `73682d20b5494c889ab3e87a49aa6a2e` / `sklearn.linear_model._ridge.Ridge` |
| Dataset / schema fingerprints | `258df0d05f77a05ce6220a17e14d7f75286bde06ebce60422a8b52cffe7645a1` / `c983cc00c27ac556a4e57c14ab6a4e745ba1eaa9f835ae576c6ec0c6ada986a3` |
| Approved plan identity / file SHA-256 | `f7c37993b0830fb242078b0ef53428dd9c9889842f0245323ce55ad0274fb1bb` / `e7c881b99f80a0662d732a38597d77f8ceb03df344c2ee87fd814eb560845b99` |
| Generated training source / fitted model SHA-256 | `4d81a23bbf0ef08ea9d88bff8ef77023e36cacc4f5e99d7ac97e38983f5ebcd7` / `f7e3c12965f1104b6a8a291f2ed61a548a43f468579bf805115c7c9ceb03e295` |
| Split identity / split assignment SHA-256 | `7079b7b7e59e703534cf1c1a0a0ce258643a588bbf3a1ab1c861ff59b5ea7e17` / `0007eb847b354fe59b87e52c5c84e19f9cec95eae48d5078b79bc9a753337081` |
| F1-A package / evaluation manifest / predictions SHA-256 | `df3ec431ea3c0fdaf64fa6f490c2e1bc167565123cfcf060a4cd80a5947c9e1b` / `3249fa5e5725ece1835cb8de666c1cc71baac1bda5fbf07b22271d52cb4e275f` / `7ec5afe35543676171d89142bbe98a2c87db0d81938fed199c89f8f75f5f7a2e` |
| F1-B job / canonical report hash / published file SHA-256 | `6749adba59624a999f9521d3f1292c71` / `2ffdebc17e1648896ba5154ad881669ce0587282f78fe9509619aac913daa16d` / `e07e521c8955eca6b2f9ab3c05b67284a41bd1c4f5e99d7ac97e38983f5ebcd7` |
| F1-E job / canonical report hash / published file SHA-256 | `72ae2c9791be41209983085d9a4fda02` / `3572eddaabd5abb574b7f9d33902cf3b0efc897f643a3c9afa1c99f2a6482ad6` / `1b197f2b3953b16a8fb60db11f7cd42dba24fe8b8a0db0a8d89632814c8422cd` |

The API and durable worker completed each stage with `SUCCEEDED`. F1-E returned
four recommendations, including the eligible-feature `F1E-REGRESSION-001`
proposal to compare registered estimators on a fixed population. It specifies
MAE/RMSE/R², cohort MAE/support, paired per-row absolute-error changes,
trade-off guardrails, and exploratory limitations; all proposals remain
investigative and the original plan stayed approved. Two direct generations
from the same verified evidence and configuration returned identical report
hash `3572eddaabd5abb574b7f9d33902cf3b0efc897f643a3c9afa1c99f2a6482ad6`.

Live Uvicorn + Vite + system Chromium rendered the persisted report without
submitting a second job. Four recommendation rows remained after refresh; the
durable advice-job count stayed one. Screenshots and machine-readable results
are in `/tmp/f1e2-regression-{375,768,1280,1536}.png` and
`/tmp/f1e2-regression-browser-results.json`. All four viewport widths had
equal document/client widths and there were no console, page, or HTTP errors.
The report retrieval median was 203.2 ms over five reads (392.2 ms first read,
18088-byte response body).

The real API/worker security matrix rejected corrupted F1-A prediction
Parquet, altered F1-A manifest, substituted model bytes, changed generated
source, stale F1-B bytes, unsupported F1-B version, and an unapproved plan.
Each queued worker job reached `FAILED`; result retrieval returned 409 and no
successful advice report. The API rejected an F1-B report bound to another
training run with 409, wrong report kind with 404, missing training identity
with 404, and malformed analysis configuration with 422. A stale F1-D report
failed in the worker. Self-consistent, rehashed F1-D reports with a changed
dataset fingerprint or split identity also failed in the worker and returned
409. That last probe exposed and fixed a provenance gap: F1-E now compares the
selected F1-D side's dataset/schema/target/task, run, estimator, approved
plan, generated source, split and assignment digests, prediction digest/row
identity, and class labels against the exact F1-A manifest and approved plan.

Target, excluded, identifier, leakage-named, post-outcome-named, sensitive-
named, and unknown feature selections were rejected by the API. Those names
except the real target were absent from this fixture; the F1-C unit fixtures
also exercise present excluded, identifier, sensitive, and operator-blocked
dimensions. A second live API process added `signal` to the operator blocklist:
eligibility then returned no features and retrieval of the existing advice
returned 409 `improvement_advice_policy_mismatch`. Name-based rules do not
provide comprehensive semantic sensitive-data classification. No user
authentication/authorization boundary exists, so user-level authorization
coverage is not claimed; experiment-scoped resource lookups were checked.
The machine-readable matrix at `/tmp/f1e2-security-results.json` records 22
passing probes, zero failed probes, and one not-applicable authorization
limitation.

Regression resource measurements: training took 16.454 s with 519.36 MiB
sampled peak RSS; F1-B took 4.668 s with 232.83 MiB; F1-E worker took 4.728 s
with 235.22 MiB; direct rule evaluation took 4–5 ms. F1-B and F1-E reports
were 18,878 and 17,615 bytes. These are 8K-row fixture results, not a 20K or
production-scale extrapolation. The separate 20K binary benchmark remains
recorded above.

After the F1-D binding fix, the focused F1-A/B/C/D/E unit/API/job set passed
90 tests. The positive generated regression API/worker integration passed
1 test. Frontend Vitest passed 63 tests; typecheck, lint, and production build
passed. Focused Ruff check/format, mypy for the changed advisor module, Python
compilation, and `git diff --check` passed. A repository-wide `ruff check .`
was also attempted but scanned existing generated artifacts under ignored
scratch directories and reported 42,466 findings there; `ruff check src tests`
and `ruff format --check src tests` passed (294 files format-clean). PostgreSQL
16, hosted CI, and the broad Python suite
were not run and remain release gates. H3-E M6 `TRAINER_ERROR` remains a
separate blocker.

## F1-R release hardening (2026-10-21)

This release check was run from the uncommitted feature branch at
`72b079b96171a74838f16eedb0d95ad33e0a1395`. Existing F1-A–F1-E source,
documentation, and scratch evidence were preserved. The project virtual
environment lacked `pip` and optional XGBoost, so the declared
`xgboost==3.1.1` requirement was installed into `.venv` using `uv pip` and a
cache under `/tmp`; no dependency manifest or lockfile was changed by setup.
`uv pip check` then passed for 84 packages.

| Check | Result |
|---|---|
| PostgreSQL adapter / metadata / leakage integration | 13 passed, 6 multiprocessing-fork deprecation warnings, 0 failed in 52.71 s on an isolated PostgreSQL 16 instance. Each test uses its own schema. |
| Full unit suite, with the documented `docker-init -s` supervisor | 816 passed, 2 skipped, 1 failed in 1,268.51 s. The four process-tree cleanup tests and the 2M-row generated-training test passed. |
| Full integration directory, with PostgreSQL URL configured and `docker-init -s` | 40 passed, 6 multiprocessing-fork deprecation warnings, 0 failed in 1,647.10 s. This includes real generated F1-A export, F1-B regression analysis, F1-D binary/multiclass/regression comparison-engine paths, F1-E positive regression advice through SQLite API/worker, and PostgreSQL queue, metadata, leakage, and worker tests. |
| Additional F1-E positive regression API/worker on PostgreSQL | 1 passed in 168.96 s using a temporary copy of the integration test adapted to PostgreSQL metadata and queue. It exercised approved generated training, verified F1-A evidence, F1-B analysis, server feature eligibility, and positive F1-E advice. The temporary test file was kept under `/tmp`. |
| Frontend | Vitest 63 passed (10 files); lint, typecheck, and production build passed. Build output was directed to `/tmp/glassbox-f1r-frontend-build`. |
| Python static checks | Ruff `src tests` passed; format check passed for 294 files; mypy passed for 19 core/engine/advisor/API source files with XGBoost installed; `compileall` passed; `uv pip check` passed. |
| Workspace diff | `git diff --check` passed; staged diff is empty. |

The sole failure in the broad run was
`tests/unit/test_eda_golden.py::test_eda_bundle_matches_20k_seed42_golden`.
With PyArrow 26.0.0, the generated profile/analysis JSON matched, but the
serialized-Parquet dataset fingerprint was
`c78c78ad24c908afa4a38104d695f71715e5d665db1695feff25914a4ee86ffb` instead
of the fixture's
`7171a25eda47c956a336f4bab8b246297cde675275254cb0eb948ee149dd7d46`. The
checked-in CI constraints pin PyArrow 25.0.1. Re-running this exact test with
PyArrow 25.0.1 passed (1 passed in 21.07 s); changing back to 26.0.0 restored
the original environment. This establishes a dependency-version mismatch as
the cause for this test in the current environment. The full unit suite under
the pinned version was started but interrupted before completion, so the
overall broad-suite result under the intended constraints is not established.
The fixture was not rewritten.

The disposable PostgreSQL 16 service used a loopback-only port and tmpfs data
directory without mounting or changing any existing database or Docker volume.
The 13 adapter tests and separate F1-E path passed. The complete PostgreSQL
release gate remains **BLOCKED** because F1-D comparison jobs were not run on
PostgreSQL. F1-D varied-model API/browser acceptance remains on its previously
recorded SQLite evidence. No hosted CI run was started for this uncommitted
revision.

### H3-E M6 failure investigation

The historical hosted browser job in run
[39395809800](https://github.com/sambaran01/Glassbox/actions/runs/39395809800)
reached `TRAINER_ERROR` (exit 1); its saved error was only
`Subprocess exited with code 1:` with an empty stderr tail. The follow-up
diagnostic found a failed metadata run and a still-created experiment, with no
model/candidate rows. The exact generated script path/hash, stdout tail,
stderr, resource admission record, and inner failure are absent from the
available artifacts, so the root cause cannot be assigned to generated code,
the worker, subprocess handling, resource limits, or environment setup. This
failure did not reproduce in the current local generated-training API/worker
integration suite (40 passed); that does not resolve the distinct hosted M6
browser failure. No speculative fix or memory-admission bypass was made.

### Security and provenance review

The previous F1-E2 live security matrix remains the evidence for 22 API/worker
probes: corrupted/altered/stale F1-A/B/D evidence, changed comparison
identities, unapproved plans, malformed/missing identity, and blocked-feature
policy changes were rejected with structured errors and no successful advice
report. Report reads do not retrain; advice viewing left approved plans and
model artifacts unchanged. Experiment-scoped lookup checks are implemented.
There is no user-level authentication/authorization model, so authorization
coverage is not claimed and this service is not suitable for untrusted
multi-user deployment. Name-based sensitive-column rules are not semantic
classification. No raw sensitive values were copied into advice during the
verified cases.

### Git and publication status

Branch `feature/f1-model-failure-lab` is at
`72b079b96171a74838f16eedb0d95ad33e0a1395`; the remote feature ref points to
the same commit and the remote default branch is `main`. No files are staged.
The worktree contains the existing F1-A–F1-E implementation, tests, docs, and
untracked advisor files listed by `git status --short`; ignored benchmark
outputs, model artifacts, SQLite files, screenshots, and scratch directories
were left untouched. `uv.lock` is untracked and was excluded from any proposed
checkpoint because it is not part of the reviewed F1 changes.

The cloud sandbox mounts `.git` read-only. No commit or push was attempted.
Read-only `git ls-remote` succeeded, but GitHub API calls and PR inspection
failed because the terminal `GH_TOKEN` is invalid. The available Codex app
tools can list/attach an existing PR but expose no PR-creation operation; the
artifact list is empty. No PR exists in this task's attachments, and an
existing remote PR could not be inspected without API authentication. After
working in an authorized writable environment, use the following sequence:

1. Inspect `git status --short`, `git diff`, and the untracked source/test/doc
   files. Keep ignored scratch data and `uv.lock` out of the checkpoint.
2. Set and verify `git config user.name "Sambaran"` and
   `git config user.email "sambarandas0@gmail.com"`; use no AI co-author
   trailers. The user confirmed this is their author identity. Verify the
   email association through the authorized GitHub account before committing.
3. Stage the F1-A/B/C/D/E source, tests, ADR, and docs in reviewed logical
   groups. Inspect `git diff --cached --stat` and `git diff --cached --check`
   before each commit; do not stage the entire worktree.
4. Inspect existing PRs for head `feature/f1-model-failure-lab`, then push the
   branch through the user's authorized GitHub connection and open one PR
   against `main`. Do not force-push or merge automatically.

## F1-R release cleanup and CI repair update (2026-10-21)

The release branch `release/glassbox-consolidation` starts from published
F1 commit `f483eed297b43cf21f1c253257fc0433895a0e1f`. Its cleanup removes
27,496 generated artifacts totaling 473,062,380 blob bytes from the tracked
tree; it retains project source, tests, fixtures, docs, and maintained
frontend files. Per-directory counts, byte sizes, and inferred purpose are
recorded in
[`audits/release-cleanup-artifact-inventory-2026-10-21.md`](audits/release-cleanup-artifact-inventory-2026-10-21.md).
`.gitignore` excludes root and frontend hidden run-output directories. This is
a tree cleanup only; historical objects remain reachable and history was not
rewritten.

### Hosted failures and confirmed fixes

| Check | Evidence and outcome |
|---|---|
| [CI run 39614399762](https://github.com/sambaran01/Glassbox/actions/runs/39614399762), `ruff check .` | Failed because repository-wide Ruff scanned generated `.py` files committed under hidden run-output roots. After removing those roots, local `ruff check .` passes; source import-order issues exposed by the clean scan were fixed. |
| Same run, complete Python/PostgreSQL suite | Failed during collection because unit and integration directories contained identical test module basenames, causing import-file mismatch. Added package markers to `tests/unit` and `tests/integration` and corrected a helper import. Local collection now finds 860 tests; hosted PostgreSQL rerun is still needed. |
| Same run, Windows atomic artifact publication | `test_runner_maps_exit_codes[1-TRAINER_ERROR]` failed because the child exited before `psutil.Process(pid)` attached, raising `NoSuchProcess`. The runner now treats this race as an already-exited child, with a deterministic regression test. The Windows-focused CI test set passes locally (39 passed). |
| [Browser run 39614400123](https://github.com/sambaran01/Glassbox/actions/runs/39614400123), PostgreSQL and service/API regressions | Passed 9 PostgreSQL tests and 15 service/worker/API regression tests. |
| Same browser run, acceptance | Failed: job `debedea15e4d4c819df287fda0ff8538` returned `TRAINER_ERROR` / exit 1 with empty stderr. Diagnostic metadata shows failed run `7709d0c3dfdf4b7f9aa3677a30bcf7e2`, experiment `EXP-2026-00001` still `created`, and no candidate rows. The exact worker/training cause is not present in the available artifact; no speculative fix was made. |

### Local verification and limits

| Check | Result |
|---|---|
| `ruff check .` | Passed after cleanup and import-order fixes. |
| `ruff format --check .` | Passed (421 files). |
| `mypy src/glassbox/core src/glassbox/engine` | Passed (15 files). |
| Windows atomic-publication focused set | 39 passed, including the short-lived-child regression. |
| `tests/unit/test_improvement_advice.py` | 6 passed. |
| Full Python suite, strict resource tests enabled | 820 passed, 19 skipped, 21 failed. Twenty failures stopped at existing strict physical-memory preconditions (available memory below 1.25–1.69 GiB). The remaining failure was a Windows temp-path length issue; the generated test home prefix was shortened, but its post-fix rerun could not get past the strict memory gate. No resource thresholds or assertions were weakened. |
| Python collection | 860 tests collected with package markers and helper import corrected. |
| EDA golden with CI constraints | Both tests passed locally under DuckDB 1.5.6, NumPy 2.5.3, and PyArrow 25.0.1. The CI runner originally resolved unpinned DuckDB 2.0.0 and failed the 20K profile golden even with NumPy/PyArrow at their intended pins. Reproducing locally with DuckDB 2.0.0 failed the same test; restoring DuckDB 1.5.6 passed. `requirements-ci-constraints.txt` now pins 1.5.6, matching `docker/requirements-runtime.lock`. The container runtime still separately pins NumPy 2.5.4 / PyArrow 26.0.0; its serialized dataset fingerprint differs from the CI golden and is not claimed identical. |
| Frontend | 63 passed (10 files); lint, typecheck, and production build passed. |
| PostgreSQL/browser locally | Not run: Docker is unavailable, `GLASSBOX_TEST_POSTGRES_URL` is unset, and no unknown pre-existing database was used. |

The release branch is **not ready to merge** until the hosted H3-E browser
training failure is diagnosed and corrected, hosted CI reruns pass with the
repaired collection and Windows race, and the required PostgreSQL-backed suite
completes. The full local suite is not green under the machine's strict memory
limits. Do not claim the browser failure, full local suite, or an unexecuted
hosted rerun passed.

### First hosted validation of the release commit

Commit `ec92811e7b386e5eb2a5f271eb02fba12d1bfb32` was pushed to the release
branch and opened as draft [PR #1](https://github.com/sambaran01/Glassbox/pull/1).
The initial push and pull-request CI runs
([39624961535](https://github.com/sambaran01/Glassbox/actions/runs/39624961535),
[39625008880](https://github.com/sambaran01/Glassbox/actions/runs/39625008880))
passed Ruff, formatting, mypy, Linux POSIX/OOC (64 passed), and Windows
publication (39 passed). The non-slow Python check finished with 818 passed,
15 skipped, 1 failed, and 26 deselected: the 20K EDA golden differed under
DuckDB 2.0.0. The hosted install log confirms DuckDB 2.0.0 while PyArrow
25.0.1 and NumPy 2.5.3 matched the constraints; local reproduction failed on
DuckDB 2.0.0 and passed on 1.5.6. CI constraints and their workflow regression
test now pin DuckDB to 1.5.6. The hosted reruns recorded below verify that the
golden failure is resolved under the pinned environment.

The M6 PostgreSQL worker run
[39625009063](https://github.com/sambaran01/Glassbox/actions/runs/39625009063)
passed, while browser acceptance
[39625009064](https://github.com/sambaran01/Glassbox/actions/runs/39625009064)
reproduced the original empty-stderr `TRAINER_ERROR` before candidate rows
were recorded. The metadata run failed and experiment `EXP-2026-00001` remained
created; uploaded browser diagnostics still do not expose the inner cause.
The complete hosted PostgreSQL suite was still running at this update.

The preceding no-publication notes describe the earlier `72b079b` audit
checkpoint. They are superseded for this release-cleanup work by the published
`release/glassbox-consolidation` branch and draft PR documented above.

### Diagnostic follow-up on `ca9cead46ff97a71225bffe932b307b18c8908b2`

The hosted CI PR run [39627771478](https://github.com/sambaran01/Glassbox/actions/runs/39627771478)
passed standard checks (819 passed, 15 skipped, 26 deselected), Linux POSIX/OOC
(64 passed), Windows publication (39 passed), and the PostgreSQL-backed full
suite (859 passed, 1 skipped, 8 warnings). The matching push run
[39627760473](https://github.com/sambaran01/Glassbox/actions/runs/39627760473)
also passed these same checks and test counts. M6 PostgreSQL workers
[39627771458](https://github.com/sambaran01/Glassbox/actions/runs/39627771458)
passed 9 tests with 6 warnings; M5 clean-machine acceptance
[39627771479](https://github.com/sambaran01/Glassbox/actions/runs/39627771479)
passed its bundle build, generated CLI training, T2 replay, and independent
plugin acceptance.

M6 browser acceptance
[39627771923](https://github.com/sambaran01/Glassbox/actions/runs/39627771923)
passed PostgreSQL integration (9 passed, 6 warnings) and service/worker/API
regressions (15 passed), but its one browser test failed with
`TRAINER_ERROR`. Job `e4151513c61245ffb3be71f5bd3e902f` exited 1; the associated
metadata run failed and experiment `EXP-2026-00001` remained `created`, before
candidate records existed. The uploaded Compose/browser artifact and workflow
log show the API accepting the training request and the worker claiming it.
The worker launched `glassbox run --plan ... --yes --quiet`; `run_command`
suppressed its exception message in quiet mode, leaving stderr empty, so the
worker's stored message was only `Subprocess exited with code 1:`. This
diagnostic-loss bug is fixed locally: quiet runs now retain error text on
stderr, covered by `tests/unit/test_cli_experiments.py` (2 passed total).
Ruff check and format check for the changed files also pass. A new hosted
browser run is needed to reveal the underlying exception; no ML behavior or
assertions were changed, and release readiness remains blocked meanwhile.

### H3-E runtime formatter diagnosis (2026-10-21)

The fresh browser run [39631419071](https://github.com/sambaran01/Glassbox/actions/runs/39631419071)
identified the failure after the quiet-mode fix: `python -m ruff format`
exited with `No module named ruff`. Plan-aware generation uses Ruff at runtime,
but the service Docker image installs the hash-pinned runtime lock, which had
omitted Ruff. The CLI failed before creating candidate records. The release
fix adds Ruff 0.16.10 and its hashes to the runtime lock and preserves bounded
formatter stderr in its exception. A regression test guards the lock/source
dependency contract and another guards surfaced stderr.

The same commit's hosted run [39631419367](https://github.com/sambaran01/Glassbox/actions/runs/39631419367)
passed Ruff, formatting, mypy, Windows atomic publication, and Linux POSIX/OOC.
Its non-slow suite reported 819 passed, 15 skipped, 26 deselected, and one
failed test: `test_quiet_run_reports_failures` was rejected at resource
admission because the runner exposed two logical CPUs while the test inherited
the four-thread default. The test now explicitly uses one thread; its focused
rerun passes. The PostgreSQL-backed full suite also failed only that test (859
passed, 1 skipped, 8 warnings). Browser acceptance on an image containing the
Ruff lock fix is required before the release is merge-ready.

### H3-E final hosted verification (2026-10-21)

The results above are superseded by the runs on release commit
`ffe759471809efdf00e871b6f2044f776b851a26`. Push CI
[39633947763](https://github.com/sambaran01/Glassbox/actions/runs/39633947763)
and PR CI
[39633952503](https://github.com/sambaran01/Glassbox/actions/runs/39633952503)
both passed. The full PostgreSQL-backed suite reported 862 passed, 1 skipped,
and 8 warnings; the non-slow suite reported 822 passed, 15 skipped, 26
deselected, and 1 warning. Linux POSIX/OOC passed 64 tests, Windows atomic
publication passed 39, and Ruff, format, and mypy passed.

M6 browser push run
[39633947972](https://github.com/sambaran01/Glassbox/actions/runs/39633947972)
and PR run
[39633952398](https://github.com/sambaran01/Glassbox/actions/runs/39633952398)
both passed PostgreSQL acceptance (9 passed, 6 warnings), service/API
regressions (15 passed), and browser acceptance (1 passed). The service runtime
lock now installs Ruff 0.16.10, resolving the generated-training
`TRAINER_ERROR`. M6 PostgreSQL workers (9 passed, 6 warnings) and M5 clean-
machine acceptance also passed. PR #1 remains draft; no merge was performed.

## Local test and benchmark artifact retention

Pytest's default temporary paths are managed outside the checkout. When using
`--basetemp`, pytest removes that directory at the start of the run, then leaves
the new run's files in place afterward. Use a path under the system temporary
directory for routine runs; keep a repository-local base only while diagnosing
a failure, and preserve the needed failure report before removing the execution
home. Do not use `.audit_tmp` as a generic scratch directory because it also
contains indexed evidence.

The benchmark harness intentionally retains its small JSON summaries and
reuses generated datasets under `data/`. Worker scratch uses temporary
directories, but separate benchmark homes can each store another full dataset
copy. Keep one canonical dataset where a run can share it; before deleting a
home copy, verify its SHA-256 against the retained dataset and keep the run's
summary, metrics, and manifest. Git ignore rules prevent these outputs from
being committed; they do not remove them from disk.
