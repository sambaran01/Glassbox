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

### H3-E11 hosted verification on `cef20a9`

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

The browser run did not retain the per-candidate `experiment_runs` failure
records, including their `failure_reason` and bounded stdout/stderr tails. A
local-only workflow change and contract regression now query those records by
matching experiment start time to the failed training job interval. The query
has not been run hosted yet, so it is diagnostic preparation, not a worker
fix or acceptance pass. H3-E remains incomplete until the browser training
flow succeeds on a verified revision.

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
