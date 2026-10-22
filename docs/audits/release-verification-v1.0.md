# v1.0 release verification

**Implementation commit:** `91acd43c` (local `main`, 2026-10-22). This record
separates local acceptance from hosted CI and live AWS deployment. No AWS
resources were created, changed, or destroyed.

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

## Pending release gates

- Hosted GitHub Actions checks for the pushed `main` implementation commit,
  including full Python/PostgreSQL, Linux out-of-core, Windows publication,
  M5 clean-machine T2 replay, and M6 browser acceptance.
- Provider-backed Terraform plan and live AWS deployment checks are not part of
  this task and remain unverified. No apply or destroy was run.
- The 581,012-row Covertype benchmark does not establish 1M/2M real-data
  performance, repeated-run variability, or production capacity.
- The older STATE/M6 log contains prior-commit browser `TRAINER_ERROR`
  diagnoses. Those are historical failures, not current-commit evidence; the
  local current-code M6 browser flow above passes. The hosted current-code run
  is needed to reconcile the remaining hosted gate.

Do not call v1.0 fully verified until hosted checks complete. Do not describe
Terraform validation as a successful AWS deployment.
