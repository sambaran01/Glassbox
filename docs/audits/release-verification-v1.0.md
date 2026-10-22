# v1.0 release verification

**Verified application source commit:** `794c17d6976db8a22c1c560d1522e7841c15eed3`
(2026-10-22). Benchmark and artifact-trust implementation was added in
`c244c60b` and `91acd43c`; source at `794c17d6` includes both. A later
documentation-only commit records these hosted results. This record separates
local acceptance from hosted CI and live AWS deployment. No AWS resources were
created, changed, or destroyed.

## Local checks

| Area | Evidence | Result |
|---|---|---|
| Real-world ML | Adult Income, Bike Sharing, Bank Marketing, and Covertype; raw hashes, exact shared row assignments, metrics, timings, sampled RSS, leakage review, and failures are in the [benchmark record](real-world-ml-benchmarks-v1.0.json) and [report](real-world-ml-benchmarks-v1.0.md). | 4/4 runs passed; one host and one seed only. |
| Python regression | `pytest tests/unit/test_artifact_trust.py tests/unit/test_api_artifacts.py tests/unit/test_metadata.py tests/unit/test_worker_provenance.py tests/unit/test_real_world_benchmark.py tests/unit/test_benchmarks.py -q` | 91 passed, 1 sklearn `n_jobs` warning. |
| FastAPI workflow | `pytest tests/integration/test_api_workflow.py -k binary_classification -q` | 1 passed, 4 deselected. |
| PostgreSQL 16 | `pytest tests/integration/test_postgres_jobs.py tests/integration/test_postgres_metadata.py tests/integration/test_postgres_leakage_workspace.py -q` against isolated local Compose PostgreSQL. | 13 passed. |
| Frontend | `npm run typecheck`, `npm run lint`, `npm test`, and `npm run build` in `frontend/`. | Typecheck/lint/build passed; 65 tests passed. |
| Browser acceptance | Local React, FastAPI, PostgreSQL 16, and worker through Compose; full M6 workflow included upload, EDA, plan approval, generated training, integrity verification, prediction, rejection/cancellation paths, service restart, and persistence verification. | 1 Playwright test passed in 2.2 minutes; `compose_restart_verified: true`. |
| Python quality | `ruff check .`, `ruff format --check .`, `mypy src/glassbox/core src/glassbox/engine`. | Passed; 442 files formatted, mypy 15 files clean. |
| Terraform/deployment config | Terraform fmt, backend-free init, validate; both Compose configurations; 11 AWS deployment/CloudFront configuration tests; Git-for-Windows Bash syntax check of user-data and recovery shell scripts. | Passed. Terraform provider-backed plan was not run. |
| T2 replay | The local generated-training T2 integration test was attempted with admission unchanged. | Skipped before execution: host had 0.72 GiB available; the guard requires 1.25 GiB. This was not treated as a pass. |

The Compose stack used project name `glassbox-v1-release`, loopback ports 15432,
18000, and 14173, and was removed with its two isolated local test volumes
after acceptance. No AWS call or mutation was made. The browser run is local
acceptance, not CloudFront or EC2 validation.

## Hosted verification on current main

All runs below target application source commit
`794c17d6976db8a22c1c560d1522e7841c15eed3`.

- [M5 clean-machine acceptance #34](https://github.com/sambaran01/Glassbox/actions/runs/39817775526) passed canonical installation, generated training, T2 replay, and independent plugin trainer/analyzer acceptance.
- [M6 PostgreSQL workers #19](https://github.com/sambaran01/Glassbox/actions/runs/39817775705) passed real PostgreSQL queue acceptance: 9 passed, 6 warnings.
- [M6 browser acceptance #34](https://github.com/sambaran01/Glassbox/actions/runs/39817775965) passed PostgreSQL and service/worker/API regressions (24 tests), then the independent Playwright workflow (1 passed in about 2 minutes). It confirmed restart persistence.
- [CI #78](https://github.com/sambaran01/Glassbox/actions/runs/39817776000) passed every job: Windows atomic publication; Linux POSIX/out-of-core (64 passed); Ruff, format and mypy; standard Python (868 passed, 15 skipped, 26 deselected, 49 warnings in 508.45s); and full Python with PostgreSQL (908 passed, 1 skipped, 147 warnings in 1110.25s). No CI job failed. The JUnit result artifact is attached to the run; the compact job log does not state the reason for the single full-suite skip.

## Remaining release gates

- Provider-backed Terraform plan and live AWS deployment checks are not part of
  this task and remain unverified. No apply or destroy was run.
- The 581,012-row Covertype benchmark does not establish 1M/2M real-data
  performance, repeated-run variability, or production capacity.
- The older STATE/M6 log contains prior-commit browser `TRAINER_ERROR`
  diagnoses. Those are historical failures, not current-commit evidence; both
  local and hosted current-code M6 browser acceptance now pass.

The application test and acceptance gates passed on the verified source commit.
The one full-suite skip and marked deselections remain reported above. The
Covertype benchmark stops at 581,012 rows, so no 1M/2M real-world performance
claim is established. Do not describe Terraform validation as a successful
AWS deployment.
