# Glassbox

**Transparent EDA and reproducible ML training for large tabular data.**

Give Glassbox a CSV or Parquet file (1M-2M+ rows) and a target column. It profiles the data, runs explained EDA, cleans it, engineers features, trains and compares models (in memory or out-of-core), and ships a portable package whose `training.py` is the exact script that produced the model.

> **Status:** design complete, implementation starting at milestone M0. See [STATE.md](STATE.md) for the live status and [ROADMAP.md](ROADMAP.md) for the plan. Commands below describe the planned interface and become valid as milestones land.

## Why Glassbox

1. **Decision Ledger.** Every automatic decision (column role, exclusion, encoding, split, model eligibility, training mode) is recorded with reasons, evidence, confidence and alternatives. You can override it, and overrides are recorded too.
2. **Generate-then-execute.** Glassbox writes `training.py`, then runs that same file in a sandboxed subprocess. The artifact cannot differ from the experiment.
3. **Measured scale.** 1M and 2M row support is claimed only after the benchmark suite measures it. See [docs/benchmarks.md](docs/benchmarks.md).

## What it does

- Streams CSV to Parquet and registers datasets by content hash
- Profiles datasets with DuckDB (exact, streaming and sampled operations)
- Classifies columns beyond dtype (identifier, near-constant, high-cardinality, datetime ...)
- Runs numerical, categorical, datetime, correlation, target, outlier, quality and leakage analysis
- Cleans data non-destructively and exports a cleaned dataset
- Applies opt-in, ledgered feature engineering and exports a model-ready dataset
- Trains Logistic/Linear, LightGBM, HistGradientBoosting, Random Forest and optional XGBoost
- Chooses between in-memory, sampled and out-of-core training based on a resource budget
- Compares experiments by a metric you choose, with bootstrap confidence intervals
- Packages model, code, config, metadata, reports and a verifiable manifest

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

## Documentation

Start at [docs/index.md](docs/index.md). Key documents:

| Document | Purpose |
|---|---|
| [docs/vision.md](docs/vision.md) | Core idea and scope |
| [docs/architecture.md](docs/architecture.md) | Layers, modules, dependency rules |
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
  docker/         container files (later)
  terraform/      infrastructure as code (later)
  frontend/       React UI (later)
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

## License

To be decided. See [STATE.md](STATE.md), open questions.
