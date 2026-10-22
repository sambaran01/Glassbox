# Glassbox

**Transparent EDA and reproducible ML training for large tabular data.**

**v1.0 release verification:** local real-world ML benchmarks, artifact-trust
regressions, PostgreSQL integration, frontend checks, and the full Compose
browser acceptance have passed. Hosted clean-machine T2 replay, PostgreSQL
workers, M6 browser acceptance, and all CI #78 jobs passed on source commit
`794c17d6`. This release record was updated in a docs-only follow-up. No AWS
deployment was run. See the [release verification record](docs/audits/release-verification-v1.0.md)
and [M6 phase plan](docs/milestones/M6.md). Older M6 failure entries below are
historical runs on prior commits.

Give Glassbox a CSV or Parquet file and a target column. It profiles the data, runs explained EDA, cleans it, engineers features, trains and compares models in memory or out of core, and ships a portable package whose `training.py` is the exact script that produced the model. M4 is Done within its documented scope: the 2M-row Windows SGD run passed against a full-scale in-memory equivalent, and the Ubuntu/POSIX integration success is user-reported. The configured watchdog is not an OS-enforced hard memory cap, and 2M-row behavior is not established for LightGBM/XGBoost. See the [M4 acceptance audit](docs/audits/m4-final-acceptance.md).

> **Status:** M3 is complete within the locally verified Windows fixture scope. Explicitly selected discovery recommendations can be imported into a separate pending plan, reviewed, approved, and then executed by generated training/search scripts. Mode B training-time selection, automatic deduplication, full-record test overlap auditing, and sparse streaming export remain deferred or unsupported. M2 cloud/host validation, the Lending Club H3 model matrix, and the 33-row lineage discrepancy remain unresolved. The POSIX coordinator integration pass is user-reported; see [STATE.md](STATE.md) and the [final M3 acceptance audit](docs/audits/m3-final-acceptance.md) for evidence and limits.

M5 Part 1 adds `glassbox verify PACKAGE` for offline SHA-256 package integrity.
Explicit `--tier T1|T2|T3` requests generated-script reproduction and requires
the exact registered dataset. Reproduction tiers execute package code and
should only be used with trusted packages; see
[the tier and evidence contract](docs/reproducibility.md). M5 is complete
against its clean-machine T2 and third-party trainer exit criterion; see the
[final acceptance audit](docs/audits/m5-final-acceptance.md).

M5 also provides installed trainer/analyzer plugins, versioned experiment
presets, and explicit `.pkl` export with a non-deserializing SHA-256 sidecar
check. The M5 final acceptance fixture and separate-runner Ubuntu workflow are
documented in [the acceptance audit](docs/audits/m5-final-acceptance.md).
Hosted Ubuntu run
[38878005806](https://github.com/sambaran01/Glassbox/actions/runs/38878005806)
passed both jobs, including clean-machine T2, the separately installed
third-party trainer, and the analyzer smoke assertion. See the acceptance
audit for complete evidence.

M4 Parts 1–6 provide deterministic Parquet shards, a manifest-verified Arrow
`BatchSource`, and approved generated training with `SGDClassifier`,
`SGDRegressor`, LightGBM `Sequence`, or optional XGBoost external memory. The
XGBoost mode requires XGBoost 3.1.1 from `requirements-extras.txt` and uses the
public `DataIter`/`ExtMemQuantileDMatrix` CPU path. LightGBM and XGBoost still
allocate native Dataset and histogram memory; estimates are not hard memory
bounds. The 2M-row acceptance evidence applies to SGD on the documented
Windows configuration; it does not establish 2M-row behavior for LightGBM or
XGBoost. See [M4 status](docs/milestones/M4.md).

M4 Part 7 adds approval-bound successive-halving search for binary
classification and regression with out-of-core SGD, LightGBM, and XGBoost.
Search uses fixed versioned parameter grids, at most four candidates and eight
rungs, sequential isolated generated trials, and validation-only ranking.
Native LightGBM/XGBoost allocations remain estimates rather than hard bounds.

## Why Glassbox

1. **Decision Ledger.** Every automatic decision (column role, exclusion, encoding, split, model eligibility, training mode) is recorded with reasons, evidence, confidence and alternatives. You can override it, and overrides are recorded too.
2. **Generate-then-execute.** Glassbox writes `training.py`, then runs that same file in a monitored subprocess. The artifact cannot differ from the experiment; subprocess monitoring is not a security sandbox.
3. **Measured scale.** 1M and 2M row support is claimed only after the benchmark suite measures it. See [docs/benchmarks.md](docs/benchmarks.md).

## What it does

- Streams CSV to Parquet and registers datasets by content hash
- Profiles datasets with DuckDB (exact, streaming and sampled operations)
- Classifies columns beyond dtype (identifier, near-constant, high-cardinality, datetime ...)
- Runs numerical, categorical, datetime, correlation, target, outlier, quality and leakage analysis
- Cleans data non-destructively and exports a cleaned dataset
- Recommends explainable feature transformations from saved EDA evidence; discovery is advisory and does not apply transformations
- Trains Logistic/Linear, LightGBM, HistGradientBoosting, Random Forest and optional XGBoost
  - Plans legacy in-memory/sampled runs and supports approval-bound `--training-mode auto|in_memory|out_of_core` for an explicitly selected trainer; generated plans freeze and execute the resolved mode
- Compares experiments by a metric you choose, with bootstrap confidence intervals
- Packages model, code, config, metadata, reports and a verifiable manifest

In the browser, completed job pages show stage-specific results and safe
downloads for persisted artifacts. Ingestion opens the registered dataset;
training exposes the exact generated script and manifest-verified model
package. Glassbox does not automatically export pickle files. See
[Frontend and Compose setup](docs/frontend-and-compose.md) and the
[HTTP API artifact contract](docs/api.md#result-summaries-and-artifact-access).

The browser EDA view organizes persisted analyzer evidence into dataset
quality, column profiles, numeric and categorical summaries, findings, and the
Decision Ledger. Experiment pages separate the approved configuration from
the preprocessing metadata produced by execution; they do not reconstruct
missing job history. See [the browser workspace guide](docs/frontend-and-compose.md#eda-and-experiment-evidence).

The **Projects** workspace groups records for one immutable dataset version
and exposes its persisted EDA, Decision Ledger, plan, experiment runs, worker
snapshots, verified package downloads, verification, prediction, and job
history. Create a project from a registered dataset after ingestion. Set a
target after reviewing the schema; missing reports or metrics remain explicitly
unavailable. See [Projects and browser evidence](docs/frontend-and-compose.md#eda-and-experiment-evidence).

Not included: text/NLP, time-series modeling, geospatial, images, neural networks.

## Quickstart (planned interface)

```bash
git clone https://github.com/<your-username>/Glassbox.git
cd Glassbox
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pip install -e .

glassbox run data.csv --target churn --preset balanced --budget 20min
```

Full setup and commands: [docs/development.md](docs/development.md) and [docs/cli.md](docs/cli.md).

For the optional HTTP API and PostgreSQL queue, install
`python -m pip install -e ".[service]"`. Start `glassbox serve` and run
`glassbox worker run` separately. The server binds to localhost by default.
PostgreSQL is selected explicitly with `GLASSBOX_JOB_BACKEND=postgresql` and
`GLASSBOX_DATABASE_URL`; SQLite remains available without configuring a
database service. See [HTTP API](docs/api.md) and [job execution](docs/jobs.md)
for routes, payloads, worker lifecycle, recovery, and multi-host limits.

For the browser workspace, run `docker compose --profile web up --build` and
open `http://127.0.0.1:4173`. For frontend development with Vite hot reload,
run `docker compose --profile dev up --build` and open
`http://127.0.0.1:5173`. Both profiles start PostgreSQL, the API, and a separate
worker and persist artifacts in the shared `glassbox-home` volume. This is a
single-host local deployment with no API authentication; do not expose it to
the public internet. See [frontend and Compose setup](docs/frontend-and-compose.md).

The independent M6 browser acceptance now passes locally against Chromium,
PostgreSQL 16, the API, and a separate worker, including package integrity,
raw-input prediction, SSE reconnect, queued cancellation, and persistent
container recreation. **M6 locally accepted — hosted CI pending.** M6 remains
In progress until the hosted PostgreSQL and browser workflows run. The M6
commits are not yet on the remote branch, so hosted acceptance is not claimed.
See the
[M6 final acceptance fixture and evidence](docs/acceptance/m6-final-v1.md).

Real-world dataset campaign: 12 discovered files were inventoried and exercised
through ingestion/EDA, with supervised workflows trained, integrity-verified,
and predicted where the current plan contract allowed. See the [measured dataset
report](docs/benchmarks/real-world-datasets.md) for per-file disposition,
metrics, resource readings, defects fixed, and the host-memory caveat.

## Documentation

Start at [docs/index.md](docs/index.md). Key documents:

| Document | Purpose |
|---|---|
| [docs/vision.md](docs/vision.md) | Core idea and scope |
| [docs/architecture.md](docs/architecture.md) | Layers, modules, dependency rules |
| [docs/code-generation.md](docs/code-generation.md) | Current generated-script audit and plan-aware IR migration status |
| [docs/package-format.md](docs/package-format.md) | Package manifest and compatibility format |
| [docs/frontend-and-compose.md](docs/frontend-and-compose.md) | Browser UI and single-host local deployment |
| [docs/requirements.md](docs/requirements.md) | Functional and non-functional requirements |
| [ROADMAP.md](ROADMAP.md) | Milestones and exit criteria |
| [STATE.md](STATE.md) | Current status, next tasks, open questions |
| [AGENTS.md](AGENTS.md) | Rules for AI coding agents and contributors |
| [DEMO.md](DEMO.md) | Demo script |

## Repository layout

```text
Glassbox/
  src/glassbox/   core library and CLI
  tests/          unit, integration, round-trip, fault-injection
  benchmarks/     scale benchmarks (100K - 2M rows)
  docs/           design documents and ADRs
  configs/        default configuration and presets
  scripts/        helper scripts
  docker/         API/worker and web container build files
  terraform/      infrastructure as code (later)
  frontend/       React workspace and browser smoke test
  examples/       sample plans and configs
```

## Offline reports

Save recorded analyzer output and render a self-contained report without
re-running EDA or training:

```text
glassbox eda <dataset-hash-prefix> --target churn --analyzers all \
  --save-evidence eda-evidence.json
glassbox report --evidence eda-evidence.json --output report.html
glassbox report --experiment EXP-2026-00001 --output experiment-report.html
```

An existing output file is protected; use `--force` to replace it. See
[docs/eda.md](docs/eda.md#offline-html-reports) for report contents, evidence
limits and the no-dataset/no-training boundary.

## Reusable EDA presets

Glassbox provides bounded `quick` and `thorough` analyzer presets and accepts
strict versioned YAML configurations:

```text
glassbox eda DATASET_PREFIX --preset quick
glassbox eda DATASET_PREFIX --preset thorough --target churn
glassbox eda DATASET_PREFIX --preset custom-eda.yaml --memory-gb 2
```

Explicit CLI options override preset defaults and are retained in the resolved
AnalysisBundle metadata and Decision Ledger. Presets use the existing resource
planner and never approve or launch training. See [docs/eda.md](docs/eda.md).

M5 also provides versioned experiment presets as inputs to the normal approved
plan workflow. For example, `glassbox presets list`, `glassbox presets show
fast-classification`, and `glassbox plan DATASET --target churn --preset
fast-classification --output-yaml plan.yaml`. Explicit CLI options override
preset values; validation, resource planning, and approval remain required. The
canonical package stays the reproducibility artifact. Compatible packages can
be explicitly exported with `glassbox export-pkl PACKAGE --output model.pkl`
and checked without deserialization using `glassbox verify-pkl model.pkl`.
Pickle files are executable on load and must only be loaded from trusted
sources. See [experiment presets and pickle exports](docs/presets-and-pickle.md).

## Explainable feature discovery

Run EDA once, save its evidence, then generate a versioned recommendation
artifact without rescanning data or training a model:

```text
glassbox eda DATASET_PREFIX --target churn --analyzers all \
  --save-evidence eda-evidence.json
glassbox features discover DATASET_PREFIX \
  --evidence eda-evidence.json --output feature_recommendations.json
```

Candidates remain advisory, include their evidence/cost/leakage rationale, and
are recorded in the Decision Ledger. No approved plan is edited. See
[docs/feature-engineering.md](docs/feature-engineering.md).

Review selected recommendations and import only chosen IDs into a new pending
plan. Glassbox does not approve or execute the draft during import:

```text
glassbox features recommendations list --recommendations feature_recommendations.json \
  --evidence eda-evidence.json --plan plan.yaml
glassbox features recommendations import --recommendations feature_recommendations.json \
  --evidence eda-evidence.json --plan plan.yaml --select FR-... \
  --output plan.draft.yaml
glassbox plan-approve plan.draft.yaml
glassbox run --plan plan.draft.yaml
```

See [recommendation import](docs/feature-engineering.md#importing-discovery-recommendations-into-a-plan) for mapping, integrity checks, and unsupported candidates.

M3 Part 2 also provides an explicit, train-only transform utility for
versioned specs. It applies transformations to separately supplied Parquet
partitions but does not yet alter generated model-training preprocessing:

```text
glassbox features transform --spec transforms.json --train train.parquet \
  --validation validation.parquet --output transformed/
```

Fitted parameters and feature lineage are stored in a safe JSON state file;
see [docs/feature-engineering.md](docs/feature-engineering.md).

## Review and approve a training plan

Export the planner's frozen candidate configurations to a pending YAML file,
validate and review it, then explicitly approve and execute that file:

```text
glassbox plan DATASET_PREFIX --target churn --family linear --output-yaml plan.yaml
glassbox plan-validate plan.yaml
glassbox plan-approve plan.yaml
glassbox run --plan plan.yaml
```

`plan-override` accepts explicit JSON-valued edits and invalidates any previous
approval. The approval hash binds the executable configuration and dataset
fingerprints; it is an integrity check, not a digital signature. Existing
`glassbox run DATASET --target ...` remains a legacy ungated workflow. See
[docs/cli.md](docs/cli.md#planyaml-human-approval-gate) for the supported fields
and trust boundary.

## Advisory feature selection

M3 Part 3 adds training-only feature variance, bounded redundancy, and
univariate association evidence. Optional permutation importance requires an
already-fitted estimator and remains diagnostic. Recommendations are
Ledgered, lineage-aware, and advisory; they never alter approved plans or
generated training code. See
[feature engineering](docs/feature-engineering.md#advisory-feature-selection-m3-part-3)
and the `glassbox features select` example in [CLI docs](docs/cli.md).

M3 Part 4 connects **explicitly approved** feature transformations to generated
training and search scripts. Transform state is fit by those scripts on each
training subset, packaged as integrity-checked JSON with lineage, and applied
to raw inputs during prediction. Only explicit output selection is currently
executable; discovery and selection artifacts remain advisory. The legacy
ungated `glassbox run DATASET --target ...` path remains available and does
not claim approval protection. See the [approved workflow](docs/cli.md#approved-feature-engineering-m3-part-4).

M3 Part 5 adds optional, approval-bound row-preserving cleaning, frozen
transformed-data export, and a validation-only comparison between baseline and
approved feature engineering:

```text
glassbox features export --package package/ --input scoring.parquet \
  --output transformed/
glassbox features evaluate --plan approved-plan.yaml \
  --dataset registered.parquet --model logistic \
  --output feature_utility_comparison.json
glassbox report --experiment EXP-2026-00001 \
  --utility-comparison feature_utility_comparison.json \
  --feature-export transformed/ --output report.html
```

Cleaning fits only on generated training rows. Export uses frozen package state
and excludes labels by default. The comparison shares the approved partition
and model settings, uses validation metrics, and does not evaluate the test
lockbox. Sparse export is bounded but assembled in memory. M3 is complete
within the locally verified Windows fixture scope; see
[its milestone audit](docs/milestones/M3.md).

M3 Part 5.1 adds a predictor-only partition contamination audit over existing
train/validation/test Parquet partitions. It requires explicit split and
partition identities, excludes the target, reports exact repeated feature
rows without exposing values, and never removes rows. See the
[audit command](docs/cli.md#partition-contamination-audit-m3-part-51) and
[feature engineering guide](docs/feature-engineering.md#partition-contamination-audit-m3-part-51).

## License

To be decided. See [STATE.md](STATE.md), open questions.

## Plugins (M5)

Glassbox supports installed trainer and analyzer extensions through the
`glassbox.trainers` and `glassbox.analyzers` Python entry-point groups. Plugin
metadata listing does not import code; inspecting, validating, selecting, or
running a plugin does. Plugins are trusted installed Python code, not sandboxed
extensions. The current generated trainer adapter supports CPU in-memory
sklearn-style estimators; unsupported plugin modes and search fail closed.
See the [plugin development guide](docs/plugins.md) and the independent
[example distribution](examples/third_party_plugins/README.md).

## Model diagnostics

Approved generated training packages can contain a versioned diagnostics
report with partition evidence, bounded classification/regression plots,
native estimator history where the fit recorded it, and supported native
feature importance. Open an experiment and select **Diagnostics** to inspect
the manifest-verified report and download its JSON artifacts. Samples and
unsupported measurements are labelled explicitly; these reports do not run a
second fit or claim SHAP/causal explanations. See the
[model diagnostics guide](docs/model-diagnostics.md).
