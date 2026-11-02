# Glassbox

**Transparent EDA and reproducible machine learning for large tabular data.**

Glassbox ingests CSV and Parquet data, profiles it, runs explainable EDA,
records planning decisions, and trains models through generated Python source.
The exact generated `training.py` that ran is included in the resulting model
package together with configuration, preprocessing state, evaluation evidence,
reports, provenance, and a SHA-256 manifest.

The project is local-first. Its CLI and browser workflow use the same Python
core. The optional API, durable job queue, separate worker, local Docker
deployment, and AWS Terraform deployment sit around that core; the browser
does not reimplement analysis or model training.

> **Release evidence:** real-world benchmark results and artifact-trust
> changes are documented below and in `docs/audits/`. Local tests and hosted
> CI, PostgreSQL, replay, and browser acceptance passed on the recorded
> application source commit. The later README/status commits changed
> documentation only. No live AWS deployment or provider-backed plan is
> claimed. This repository's package metadata currently says version `0.0.1`;
> the v1.0 labels identify the release-readiness evidence set, not a published
> PyPI 1.0 package.

## Contents

- [Project goals and features](#project-goals-and-features)
- [Real-world benchmark results](#real-world-benchmark-results)
- [Architecture](#architecture)
- [Installation](#installation)
- [CLI workflow](#cli-workflow)
- [Browser application with Docker Compose](#browser-application-with-docker-compose)
- [Configuration](#configuration)
- [API and worker operation](#api-and-worker-operation)
- [AWS demonstration deployment](#aws-demonstration-deployment)
- [Testing and quality checks](#testing-and-quality-checks)
- [Security and data handling](#security-and-data-handling)
- [Limitations](#limitations)
- [Repository layout and further documentation](#repository-layout-and-further-documentation)
- [Contributing](#contributing)
- [License](#license)

## Project goals and features

Glassbox is built around three ideas:

1. **Decision Ledger.** Automated choices are recorded with their reasons,
   evidence, confidence, alternatives, and any user override. Suspicious
   columns are reported for review; they are not silently removed.
2. **Generate, then execute.** Approved experiments generate a training
   script, and Glassbox executes that same script. The package preserves the
   source and inputs needed to inspect and verify the run.
3. **Measured scale.** Data analysis and model execution use explicit resource
   budgets and measured paths. Benchmarks state their dataset, machine, metric,
   and limits instead of treating a row-count target as proof of capacity.

The current application includes:

- CSV and Parquet ingestion, CSV-to-Parquet conversion, content hashes,
  dataset versions, schema metadata, and derived datasets.
- DuckDB, PyArrow, and Polars-based data access with projected reads and
  bounded or streaming operations where supported.
- Dataset and column profiles, data-quality summaries, numerical and
  categorical analyses, datetime and target analysis, associations,
  outlier review, and tiered leakage screening.
- Target-aware analysis and train/validation/test split planning, including
  stratified, temporal, group, and random strategies where eligible.
- Non-destructive cleaning and feature discovery. Recommendations remain
  advisory until explicitly selected, reviewed, validated, and approved.
- Experiment planning with model eligibility explanations, resource
  estimates, training mode, model configuration, exclusions, and a human
  approval workflow.
- Classification and regression using Dummy, logistic/linear models,
  LightGBM, HistGradientBoosting, Random Forest, and optional XGBoost. Some
  models and task types have narrower out-of-core support; see
  [training-engine.md](docs/training-engine.md).
- In-memory, sampled, and supported out-of-core training. Selected model
  searches use bounded successive-halving schedules and validation-only
  selection.
- Evaluation with task-appropriate metrics, experiment comparison, recorded
  diagnostics, model Failure Lab analysis, and an evidence-grounded
  Improvement Advisor.
- Portable model packages with generated scripts, preprocessing state,
  evaluation and provenance metadata, diagnostics where supported, and an
  integrity manifest.
- CLI, FastAPI, a React browser workspace, durable asynchronous jobs, a
  PostgreSQL queue option, and trainer/analyzer plugins.

Glassbox is for tabular supervised learning. It is not a general-purpose
notebook, an unrestricted code execution service, or a multi-tenant SaaS
platform.

## Real-world benchmark results

The following paired comparison uses real UCI datasets and the same recorded
train/validation/test rows for Dummy, scikit-learn, and Glassbox. Binary F1
thresholds are selected on validation data; the test partition is evaluated
once. Bike Sharing excludes the target-derived `casual` and `registered`
columns, along with `instant` and source date fields. Bank Marketing's
pre-call task excludes `duration`, which is only known after the call.

| Dataset | Rows | Test metric: Dummy / scikit-learn / Glassbox | Runtime seconds: Dummy / scikit-learn / Glassbox | Peak sampled RSS MiB: Dummy / scikit-learn / Glassbox |
|---|---:|---|---:|---:|
| Adult Income | 32,561 | F1: 0.388 / 0.684 / 0.671 | 3.341 / 3.785 / 52.543 | 192.44 / 211.86 / 479.48 |
| Bike Sharing, hourly | 17,379 | RMSE: 243.764 / 187.281 / 187.281 | 3.389 / 3.529 / 59.123 | 176.67 / 180.92 / 451.99 |
| Bank Marketing, pre-call | 45,211 | F1: 0.209 / 0.459 / 0.460 | 3.453 / 3.825 / 52.778 | 207.30 / 230.71 / 483.07 |
| Covertype | 581,012 | Macro F1: 0.094 / 0.533 / 0.532 | 5.185 / 107.533 / 111.164 | 1,237.53 / 1,875.56 / 1,185.87 |

The runtimes are **not equivalent end-to-end scopes**: Glassbox time includes
ingestion, sampled leakage EDA, planning, approval, and training; the baseline
time includes data loading, fitting, validation threshold selection, and test
scoring. The scikit-learn pipeline fits median/mode imputers, standard scaling
for numeric columns, and one-hot encoding for categorical columns, then uses
LogisticRegression for classification or Ridge for regression. Glassbox uses
one approved LogisticRegression candidate (Ridge for Bike Sharing); this is a
workflow comparison, not a broad model-search leaderboard. Dummy uses prior
scores for classification and a training-mean prediction for regression, with
F1 threshold selection on validation data. Peak process-tree RSS was sampled
during the measured process and is not a hard memory bound. These are single
runs on one recorded Windows host with one seed; they do not establish
confidence intervals or production capacity. Glassbox's sampled leakage
warnings are screening evidence, not proof of leakage. Adult's 14 supplied
non-target census features and Covertype's 54 cartographic predictors were used
as supplied; no post-outcome/target-derived source column was identified for
those schemas.

All four runs passed. The full metrics, row assignments, source hashes,
resource samples, leakage policy, and failure fields are in the raw
[benchmark JSON](docs/audits/real-world-ml-benchmarks-v1.0.json). The concise
[benchmark report](docs/audits/real-world-ml-benchmarks-v1.0.md) contains the
reproduction command and interpretation limits. Dataset files are not
committed to the repository.

The separate synthetic scale suite includes a 2M-row Windows SGD acceptance
against a full-scale in-memory equivalent. This is not a 2M-row real-world
benchmark. The Covertype real-data benchmark reaches 581,012 rows; real-data
performance at 1M or 2M rows is not established. The 2M synthetic result does
not establish equivalent LightGBM/XGBoost behavior or a hard memory cap.

## Architecture

### Runtime flow

![Glassbox runtime flow](docs/architecture-runtime.svg)

The [editable Mermaid source](docs/architecture-runtime.mmd) is kept alongside
the static image.

The job queue stores job state and progress. It does not replace Glassbox's
metadata and artifact home: dataset metadata, uploads, and model artifacts
remain under `GLASSBOX_HOME`. In the Compose deployment, API and worker mount
the same local volume and PostgreSQL is used for the queue. This is a
single-host design; PostgreSQL does not make the shared filesystem or core
metadata a multi-host storage system.

### Code layering

```text
core
  <- engine / storage
  <- ledger / ingest / profiling / EDA / leakage / cleaning / features
  <- modeling / experiments / artifacts / reporting
  <- orchestration
  <- CLI / API
```

Core algorithms do not import FastAPI, SQLAlchemy sessions, boto3, or Redis.
Components communicate through protocols such as `DataEngine`, `DatasetStorage`,
`ArtifactStorage`, `MetadataStore`, `Analyzer`, `Trainer`, and `JobQueue`. More
detail is in [architecture.md](docs/architecture.md) and the
[architecture decision records](docs/adr/).

## Installation

### Prerequisites

| Use | Requirement |
|---|---|
| Python CLI and tests | Python 3.11 or newer; Python 3.12 is the current CI/runtime target; Git |
| Browser UI development | Node.js 22 or newer and npm |
| Local full-stack browser app | Docker Desktop with Linux containers and Docker Compose v2 |
| PostgreSQL queue outside Compose | PostgreSQL and the optional `service` extra |
| AWS demonstration | AWS account access, AWS credentials, Terraform, PowerShell 7, and the separate requirements in `infra/terraform/aws/README.md` |

Do not use Conda, Poetry, or uv for the documented development environment.
Glassbox uses `venv` and the `requirements*.txt` files.

### Clone the repository

```bash
git clone https://github.com/sambaran01/Glassbox.git
cd Glassbox
```

This repository may require GitHub authentication depending on your account's
access.

### Install Python in Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -c requirements-ci-constraints.txt -r requirements-dev.txt
python -m pip install -c requirements-ci-constraints.txt -e .
glassbox version
glassbox --help
```

If PowerShell blocks activation, use the Python executable directly for
commands instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -c requirements-ci-constraints.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install -c requirements-ci-constraints.txt -e .
.\.venv\Scripts\glassbox.exe --help
```

### Install Python in Linux or macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -c requirements-ci-constraints.txt -r requirements-dev.txt
python -m pip install -c requirements-ci-constraints.txt -e .
glassbox version
glassbox --help
```

### Optional packages

Install the PostgreSQL queue and HTTP service dependencies when running the
API outside the Compose image:

```powershell
python -m pip install -c requirements-ci-constraints.txt -e ".[service]"
```

Install the separately pinned optional XGBoost package for its supported
in-memory and external-memory workflows:

```powershell
python -m pip install -c requirements-ci-constraints.txt -r requirements-extras.txt
```

The optional packages are not needed for a basic SQLite-backed CLI workflow.
XGBoost and third-party plugins execute native or installed Python code; use
only dependencies you trust.

## CLI workflow

Glassbox's command-line interface is installed as `glassbox`. The examples
below use placeholders such as `<dataset-prefix>`; obtain the prefix from
`glassbox datasets list`.

### Ingest, inspect, and analyze a dataset

```powershell
python -m benchmarks.generate --rows 5000 --cols 12 --out .\data\glassbox-demo.parquet --task binary
glassbox ingest .\data\glassbox-demo.parquet
```

The generator creates a deterministic synthetic dataset; no private or
downloaded data is required. The `data/` directory is ignored by Git.
Alternatively, ingest your own CSV or Parquet file.

```powershell
glassbox datasets list
glassbox profile <dataset-prefix>
glassbox eda <dataset-prefix> --target churn --analyzers all
glassbox ledger show <dataset-prefix>
```

`ingest` validates and registers the source data. CSV is scanned and converted
to the registered columnar storage format; it is not loaded wholesale through
`pandas.read_csv`. EDA reports whether work was exact, streaming, sampled, or
skipped. Findings are evidence for review and do not silently change the
dataset or model plan.

### Review and approve training

The approved-plan path is the recommended workflow:

```powershell
glassbox plan <dataset-prefix> --target churn --model lightgbm `
  --training-mode auto --memory-gb 2 --threads 1 --time-minutes 30 `
  --output-yaml .\plan.yaml
glassbox plan-validate .\plan.yaml
glassbox plan-approve .\plan.yaml --actor user
glassbox run --plan .\plan.yaml
```

Review `plan.yaml` and the Ledger before approval. Overrides invalidate a prior
approval; changes to the approved data identity or executable settings make
the approval stale. The approval hash is an integrity binding, not a digital
signature or identity provider. The legacy `glassbox run PATH --target ...`
workflow still exists and is not protected by the plan approval gate.

### Inspect experiments, verify, and predict

```powershell
glassbox experiments list
glassbox experiments show EXP-2026-00001
glassbox verify <package-path> --output .\integrity-report.json
glassbox verify <package-path> --tier T2 `
  --dataset <dataset-prefix> --output .\replay-report.json
glassbox predict <package-path> --input .\scoring.csv `
  --output .\predictions.csv
glassbox report --experiment EXP-2026-00001 `
  --output .\experiment-report.html
```

Model comparison, Failure Lab, and Improvement Advisor are available from the
experiment workspace in the browser app. They are not standalone CLI commands.

Integrity-only verification checks the package manifest without executing
generated code or deserializing model files. T1/T2/T3 requests have stronger,
different evidence requirements; reproduction tiers execute trusted package
code and may require the registered dataset. See
[reproducibility.md](docs/reproducibility.md).

### Other CLI groups

| Command group | Purpose |
|---|---|
| `glassbox derive` | Filter or reshape a registered dataset while retaining lineage |
| `glassbox clean` | Run explicitly selected non-destructive cleaning operations |
| `glassbox features discover` | Create advisory recommendations from saved EDA evidence |
| `glassbox features recommendations` | Review and import selected recommendations into a new pending plan |
| `glassbox features transform`, `select`, `export`, `evaluate`, `audit-partitions` | Explicit transformation, selection, export, comparison, and split diagnostics workflows |
| `glassbox data shard`, `glassbox data verify-shards` | Create and verify out-of-core Parquet shards |
| `glassbox models list` | List installed model trainers |
| `glassbox presets list/show/validate` | Inspect versioned EDA or experiment presets |
| `glassbox plugins list/inspect/validate` | Inspect installed trainer and analyzer entry points |
| `glassbox jobs submit/list/show/cancel` | Submit and inspect asynchronous jobs |
| `glassbox worker once/run` | Execute queued work in the separate worker process |
| `glassbox serve` | Start the FastAPI service; it does not start a worker |
| `glassbox export-pkl`, `glassbox verify-pkl` | Explicit interoperability export and non-deserializing sidecar verification |

Some options vary by trainer, task type, plan schema, and installed optional
dependencies. The complete syntax, parameter descriptions, examples, and
trust boundaries are in the [CLI reference](docs/cli.md).

## Browser application with Docker Compose

Docker Compose provides the simplest way to run the API, PostgreSQL job queue,
worker, persistent data home, and browser UI together. The local profile binds
published ports to loopback and is for a trusted development machine only.

### Start the browser app

In Windows PowerShell:

```powershell
Copy-Item .env.example .env
docker compose --profile web config --quiet
docker compose --profile web up --build --detach
docker compose ps
docker compose logs --follow --tail 200
```

Open [http://127.0.0.1:4173](http://127.0.0.1:4173). The example `.env` uses
`glassbox-local-only` as a throwaway local PostgreSQL password. Change it if
you retain the local database or use a non-disposable machine. Never reuse it
for AWS or another network deployment.

On Bash-compatible shells, the equivalent commands are:

```bash
cp .env.example .env
docker compose --profile web config --quiet
docker compose --profile web up --build --detach
docker compose ps
docker compose logs --follow --tail 200
```

### Start frontend development mode

The Compose `dev` profile runs Vite with hot reload and also starts PostgreSQL,
API, and worker dependencies:

```powershell
docker compose --profile dev up --build
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). For host-based frontend
development instead, use Node.js 22 or newer:

```powershell
Set-Location frontend
npm ci
npm run dev
```

The Vite proxy targets the local API. Set `GLASSBOX_API_URL` when the API is
running at another development address.

### Check, restart, and stop the Compose stack

```powershell
docker compose ps
docker compose logs --follow --tail 200 api worker postgres web
docker compose restart worker
docker compose restart api
```

Health endpoints are available locally at `http://127.0.0.1:4173/healthz`,
`http://127.0.0.1:8000/api/v1/health`, and
`http://127.0.0.1:8000/api/v1/ready`. The API readiness check also verifies
the configured queue and migrations. Compose does not claim that the worker
is healthy merely because its container is running; inspect its logs and job
state.

Stop containers while keeping data:

```powershell
docker compose down
```

Start them again with `docker compose --profile web up --build --detach`.
The named `postgres-data` and `glassbox-home` volumes survive container
recreation and `docker compose down`. **This command deletes local databases,
datasets, jobs, and artifacts permanently:**

```powershell
docker compose down --volumes --remove-orphans
```

Compose startup, volumes, resource settings, browser workflows, and
troubleshooting are documented in
[frontend-and-compose.md](docs/frontend-and-compose.md).

### Run a local browser workflow

The trusted local Compose deployment retains the full application workflow:

1. Open the workspace at `http://127.0.0.1:4173` and upload a supported CSV or
   Parquet dataset.
2. Inspect the dataset profile, schema, quality findings, and Decision Ledger.
3. Run EDA and review the analysis modes, leakage screening, and evidence.
4. Create a plan, review model eligibility, resource estimates, feature
   decisions, split strategy, and exclusions, then validate and approve it.
5. Submit the approved plan. The separate worker executes the generated
   experiment code and persists progress and results.
6. Inspect evaluation and diagnostics; use prediction, Failure Lab, Model
   Comparison, or Improvement Advisor where the selected artifact and workflow
   support them.
7. Export reports or model artifacts and verify package integrity. Treat
   pickle/joblib exports as executable input when loading them.

This local workflow is intended for the machine owner or a trusted private
network. The AWS invitation page does not enable the training and generated
execution steps while the public execution boundary remains insufficient.

## Configuration

### Local Compose settings

Copy `.env.example` to `.env`. Compose reads these variables; the Python CLI
also accepts `GLASSBOX_*` settings documented in the CLI and API guides.

| Variable | Local example default | Purpose |
|---|---:|---|
| `POSTGRES_USER` | `glassbox` | PostgreSQL role for the local job queue |
| `POSTGRES_PASSWORD` | `glassbox-local-only` | Disposable local-only database password |
| `POSTGRES_DB` | `glassbox` | Local queue database name |
| `POSTGRES_PORT` | `5432` | Host loopback port forwarded to PostgreSQL |
| `GLASSBOX_DATABASE_URL` | PostgreSQL Compose URL | API and worker connection string |
| `GLASSBOX_API_PORT` | `8000` | API host loopback port |
| `GLASSBOX_WEB_PORT` | `4173` | Static browser application host port |
| `GLASSBOX_DEV_WEB_PORT` | `5173` | Vite development host port |
| `GLASSBOX_API_UPLOAD_LIMIT_BYTES` | `104857600` | Local API upload cap: 100 MiB |
| `GLASSBOX_API_MAX_REQUEST_BYTES` | `1048576` | API request-body cap: 1 MiB |
| `GLASSBOX_API_SSE_POLL_SECONDS` | `1.0` | Poll interval for persisted job-status snapshots |
| `GLASSBOX_API_CORS_ORIGINS` | Empty | Explicit origins for cross-origin clients; same-origin local web needs none |
| `GLASSBOX_MEMORY_GB` | `2` | Glassbox workload budget passed to the worker |
| `GLASSBOX_THREADS` | `1` | Workload thread budget |
| `GLASSBOX_TIME_MINUTES` | `30` | Workload time budget |
| `GLASSBOX_API_CONTAINER_MEMORY` | `1g` | Docker memory limit for API container |
| `GLASSBOX_WORKER_CONTAINER_MEMORY` | `4g` | Docker memory limit for worker container |

`GLASSBOX_HOME` selects the local metadata and artifact home for CLI or
standalone API/worker operation. Compose uses a shared named volume mounted at
`/var/lib/glassbox`. PostgreSQL holds the durable job queue; it does not hold
the dataset and model files. Resource limits are workload controls, not a
security sandbox or a promise that every model will fit its configured budget.

### Storage and persistence

- `postgres-data` stores PostgreSQL queue state.
- `glassbox-home` stores registered dataset metadata, source uploads, Parquet
  data, EDA evidence, plans, Ledger records, jobs' application artifacts, and
  model packages under `GLASSBOX_HOME`.
- The API and worker must use the same application home. Compose shares one
  host volume between them.
- Container restart/recreation preserves named volumes. Removing the volumes
  deletes their contents.
- PostgreSQL queue state can be backed up with PostgreSQL tools. Preserve the
  `glassbox-home` volume separately; a database dump alone does not back up
  datasets and model packages.

## API and worker operation

The default local job queue is SQLite and does not require a database service.
To run the optional API and worker processes directly, install the service
extra and configure a writable `GLASSBOX_HOME`:

```powershell
python -m pip install -e ".[service]"
$env:GLASSBOX_HOME = (Join-Path $PWD ".glassbox")
glassbox serve --host 127.0.0.1 --port 8000
```

Start the worker in a second terminal using the same environment and
`GLASSBOX_HOME`:

```powershell
$env:GLASSBOX_HOME = (Join-Path $PWD ".glassbox")
glassbox worker run
```

`serve` starts only FastAPI; a running worker is required for queued EDA,
training, and other asynchronous jobs. To select PostgreSQL instead of
SQLite, set `GLASSBOX_JOB_BACKEND=postgresql` and `GLASSBOX_DATABASE_URL`,
ensure the optional psycopg 3 driver is installed, and make PostgreSQL
reachable. The URL contains a secret; do not commit it, print it, or paste it
into issue logs. A PostgreSQL queue does not make separate API/worker machines
safe to use with independent `GLASSBOX_HOME` directories.

The API reference at [docs/api.md](docs/api.md) documents routes, upload
limits, responses, failures, result summaries, and Server-Sent Events.
[docs/jobs.md](docs/jobs.md) documents leases, cancellation, recovery,
idempotency, and queue behavior.

## AWS demonstration deployment

The optional Terraform deployment is a restricted, single-host AWS demo in
`ap-south-2`; it does not change the local installation path. It uses a
`t3.large` EC2 instance, Docker Compose, CloudFront's generated HTTPS domain,
NGINX for internal routing, encrypted EBS for the application home, private S3
for release packages, IAM instance permissions, SSM administration, and
CloudWatch container logs. PostgreSQL, API, worker, and Docker ports are not
directly exposed to the Internet. CloudFront-to-origin traffic is HTTP with
origin authentication, so this is **not end-to-end TLS**.

The public demo uses a CloudFront Basic Authentication invitation gate. It is
not user-account authentication or data tenancy: invited testers share one
workspace. Because generated training code is not isolated by a hardened
sandbox, the public policy currently disables model training, generated-code
execution, prediction, Failure Lab, Model Comparison, and Improvement Advisor
submissions. Local/private Compose retains the full workflow. Do not remove
these restrictions or describe the public demo as unrestricted or
multi-user-secure.

To prepare an AWS deployment from PowerShell at the repository root:

```powershell
Copy-Item .\infra\terraform\aws\terraform.tfvars.example `
  .\infra\terraform\aws\terraform.tfvars
# Edit terraform.tfvars and verify the account, region, AMI, AZ, and release values.
.\scripts\deploy-aws.ps1
```

The helper packages the exact committed `main` SHA, updates the ignored local
tfvars release reference, formats/validates Terraform, shows a plan, and
requires typed confirmation before apply. Terraform is account-restricted to
`876982715945` and region `ap-south-2`. The separately created
`/glassbox-demo/postgres-password` SSM SecureString must already exist; the
deployment stack does not create, output, or delete it.

After deployment, from the repository root:

```powershell
Push-Location .\infra\terraform\aws
terraform output -raw public_url
Pop-Location
```

The invite username is `glassbox`; obtain its password privately from the
sensitive Terraform output and never paste it into the README, shell logs,
screenshots, or source control. Terraform state also contains sensitive
generated values. Keep `terraform.tfstate`, backups, plans, tfvars, and release
archives encrypted and out of Git. The current scripts use local state; back
it up securely and preserve it until a teardown has been verified.

To remove the Terraform-managed deployment:

```powershell
.\scripts\destroy-aws.ps1
```

Destroy permanently deletes the EBS data volume containing PostgreSQL,
datasets, jobs, and model artifacts, as well as the rest of the managed stack.
Back up the EBS data and PostgreSQL first if it must be retained. The separate
PostgreSQL password SecureString survives stack teardown. Do not delete
Terraform state before verifying destroy. For manual plan/apply steps,
preflight, exact outputs, backup, cost assumptions, and recovery commands, see
[the AWS Terraform guide](infra/terraform/aws/README.md).

The AWS guide's baseline cost estimate is about $81 per 730-hour month, or
about $5.33 for 48 hours, based on its listed Hyderabad rates for `t3.large`,
130 GiB of gp3 EBS, and one public IPv4 address. It excludes variable S3,
CloudFront, CloudWatch, transfer, snapshot, and tax charges. This is an
estimate, not a quote; AWS prices, free-tier eligibility, and usage vary.
Recheck the [AWS Pricing Calculator](https://calculator.aws/) and regional
assumptions before provisioning. AWS lists T3 as a burstable instance family
([instance details](https://aws.amazon.com/ec2/instance-types/t3/)) and charges
for public IPv4 addresses ([VPC pricing](https://aws.amazon.com/vpc/pricing/));
sustained CPU work and traffic can add costs. This README update does not
claim that a current AWS plan or live deployment was run.

## Testing and quality checks

For the full Python suite, install the same constrained dependencies as CI.
The service extra and XGBoost package are needed because the test suite imports
their modules during collection:

```powershell
python -m pip install -c requirements-ci-constraints.txt -r requirements-dev.txt
python -m pip install -c requirements-ci-constraints.txt -e ".[service]"
python -m pip install -c requirements-ci-constraints.txt -r requirements-extras.txt
```

The constraints file pins the core libraries that affect deterministic
benchmark fixtures; it is not a complete dependency lockfile. Install the
frontend dependencies separately for frontend checks.

### Python

```powershell
python -m pytest tests/unit -q
python -m pytest -m "not slow"
python -m pytest
ruff check .
ruff format --check .
mypy src/glassbox/core src/glassbox/engine
```

The full suite includes integration and slow/resource-dependent tests. Tests
must not disable production resource guards to force a pass. If a host lacks
required available memory, the prerequisite is reported as a skip; CI sets
`GLASSBOX_REQUIRE_RESOURCE_TESTS=1` for required resource-sensitive matrices
so missing prerequisites fail there. A test skip is not evidence that the
skipped behavior passed.

For PostgreSQL integration, set `GLASSBOX_TEST_POSTGRES_URL` to an isolated
test database and run:

```powershell
python -m pytest tests/integration/test_postgres_jobs.py `
  tests/integration/test_postgres_metadata.py `
  tests/integration/test_postgres_leakage_workspace.py -q
```

See [docs/testing.md](docs/testing.md) for the suite matrix, resource
preconditions, PostgreSQL setup, fault-injection tests, and CI workflows.

### Frontend and browser tests

```powershell
Push-Location frontend
npm ci
npm run typecheck
npm run lint
npm test
npm run build
npx playwright install chromium
npm run test:e2e
Pop-Location
```

Vitest is a frontend unit/component suite. Playwright tests require the
configured live local API, worker, and web endpoint; they do not pass simply
because `npm run build` succeeds. The independent M6 acceptance additionally
checks PostgreSQL workers, training, package integrity, browser prediction,
restart, and persistence in an isolated Compose system.

### Docker and Terraform configuration

```powershell
docker compose --profile web config --quiet
docker compose --profile dev config --quiet
terraform -chdir=infra/terraform/aws fmt -check -recursive
terraform -chdir=infra/terraform/aws init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/terraform/aws validate
```

Terraform static validation does not verify AWS credentials, quotas, live
resource availability, costs, or successful deployment. No AWS apply or
destroy should be run as part of routine tests. CI validates configuration;
it does not deploy AWS infrastructure on each push.

## Security and data handling

- Validate file types and content, use generated storage names, apply upload
  limits, and keep user-controlled paths inside the configured storage home.
- Quote SQL identifiers and bind values. Escape data-derived report content.
- Fit learned preprocessing only on training rows. Use validation data for
  selection and evaluate the held-out test partition once.
- Treat generated execution, plugin code, and model loading as code execution.
  The worker uses an allowlisted CLI and a monitored subprocess runner, but
  this is **not a hardened sandbox**. Process monitoring and Docker memory
  limits alone are not a security boundary for hostile code.
- Do not load untrusted pickle/joblib packages. `glassbox verify` checks
  package integrity; a matching manifest proves file identity, not that the
  model or code is safe.
- The local API and Compose app have no authentication or per-user ownership
  isolation. Local CORS settings are not authentication. Bind local ports to
  loopback and do not expose the Compose deployment to the public Internet.
- AWS uses an invitation gate and origin authentication, but testers share a
  workspace. Training remains disabled in the public policy until there is a
  defensible execution isolation boundary.
- Do not commit datasets, model packages, `.env`, passwords, Terraform state,
  saved plans, or generated release archives.

See [security.md](docs/security.md),
[artifact-trust.md](docs/artifact-trust.md),
[reproducibility.md](docs/reproducibility.md), and
[package-format.md](docs/package-format.md).

## Limitations

- The UCI benchmark uses one recorded Windows host and one seed; the measured
  runtime comparison is not apples-to-apples because Glassbox includes
  planning and EDA work that the sklearn baseline does not.
- The largest real-world dataset in the published benchmark is 581,012 rows.
  No 1M/2M real-world benchmark, repeated-run variability analysis, or
  production capacity claim is established.
- The 2M-row acceptance applies to the documented synthetic Windows SGD
  scenario. It does not establish 2M-row LightGBM/XGBoost performance. Native
  LightGBM/XGBoost allocations are estimated and may exceed the planner's
  available-memory estimates.
- The process-tree watchdog samples RSS and enforces execution time, but
  sampling is not reservation and does not impose a universal hard OS memory
  ceiling. Windows and Unix use different process controls.
- The local service is single-user/trusted-network software. The AWS invite
  gate is shared access, not tenant isolation or user accounts.
- Public AWS model training and generated-code execution are disabled. The
  AWS Terraform files have static checks, but no provider-backed plan or live
  deployment verification is claimed in the release record.
- Glassbox focuses on tabular supervised classification and regression. NLP,
  image, deep-learning, and general time-series workflows are outside the
  current scope.
- Optional trainers, transforms, search modes, and export formats have
  different task/resource support. Consult the relevant guide rather than
  assuming every model can use every data or training mode.

These limits are part of the current contract, not claims that the related
work is complete. Current project status and unresolved milestone questions
are recorded in [STATE.md](STATE.md) and [ROADMAP.md](ROADMAP.md).

## Repository layout and further documentation

```text
Glassbox/
  .github/workflows/       CI and system acceptance workflows
  benchmarks/              Synthetic and real-world benchmark runners
  configs/                 Default configuration and presets
  docker/                  Python service and frontend container builds
  docs/                    Architecture, API, security, CLI, tests, ADRs
  examples/                Example plans and independent plugin package
  frontend/                React/TypeScript browser workspace and tests
  infra/terraform/aws/     Terraform-managed EC2/CloudFront demo
  scripts/                 Release, AWS, validation, and analysis helpers
  src/glassbox/            Python library, CLI, API, and worker
  tests/                   Unit, integration, round-trip, and fault-injection tests
```

| Read this | For |
|---|---|
| [Vision](docs/vision.md) | Problem statement and scope |
| [Architecture](docs/architecture.md) | Layers, protocols, process model, and design constraints |
| [CLI reference](docs/cli.md) | All CLI commands and options |
| [API](docs/api.md) | HTTP routes, requests, responses, and limits |
| [Frontend and Compose](docs/frontend-and-compose.md) | Browser workflows, local volumes, and Docker operation |
| [Requirements](docs/requirements.md) | Functional and non-functional requirements |
| [Data engine](docs/data-engine.md) | Scans, projections, and data handling |
| [EDA](docs/eda.md) | Analysis modes, target handling, and report evidence |
| [Leakage engine](docs/leakage-engine.md) | Leakage screening tiers and limits |
| [Feature engineering](docs/feature-engineering.md) | Advisory discovery and approved transforms |
| [Training engine](docs/training-engine.md) | Models, budgets, splits, and training modes |
| [Jobs](docs/jobs.md) | Queue, progress, cancellation, and recovery |
| [Artifacts](docs/artifacts.md) | Package outputs and integrity |
| [Artifact trust](docs/artifact-trust.md) | Persistent Verified/Superseded/Invalidated evidence |
| [Reproducibility](docs/reproducibility.md) | T1/T2/T3 evidence tiers |
| [Plugins](docs/plugins.md) | Trainer/analyzer extension contract and trust |
| [Testing](docs/testing.md) | Test matrix, skips, and CI policy |
| [Benchmarks](docs/benchmarks.md) | Synthetic scale and benchmark methodology |
| [AWS deployment](infra/terraform/aws/README.md) | Terraform preflight, deploy, backup, and destroy |
| [Release verification](docs/audits/release-verification-v1.0.md) | Current benchmark, artifact-trust, and acceptance evidence |
| [Roadmap](ROADMAP.md) and [State](STATE.md) | Milestones, status, and open questions |

## Contributing

Read [AGENTS.md](AGENTS.md), [STATE.md](STATE.md), [ROADMAP.md](ROADMAP.md),
the active milestone, and any relevant ADR before making structural changes.
Keep changes small, preserve resource guards, add regression tests for behavior
changes, and record decisions in the Ledger where automatic decisions are
involved.

Typical local checks are:

```powershell
python -m pytest
ruff check .
ruff format --check .
mypy src/glassbox/core src/glassbox/engine
Push-Location frontend
npm run typecheck
npm run lint
npm test
npm run build
Pop-Location
```

For engine, profiler, or trainer changes, run the relevant benchmark and state
the environment and resource impact. Never claim a dataset scale that was not
measured. Do not commit datasets, models, secrets, or `.env` files.

## License

Glassbox is licensed under the **Apache License 2.0** (`Apache-2.0`). GitHub
repository metadata on `main` identifies the project as Apache-2.0, and the
repository's
[`LICENSE`](https://github.com/sambaran01/Glassbox/blob/main/LICENSE) contains
the Apache License 2.0 text. The license permits use, modification, and
distribution subject to its terms. Third-party datasets, models, dependencies,
and plugin packages may have separate licenses and usage terms.
