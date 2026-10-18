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
