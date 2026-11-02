# AGENTS.md

Instructions for AI coding agents (Claude, Codex, Copilot, etc.) and human contributors working on **Glassbox**.

## 1. Project in one paragraph

Glassbox is a library and CLI that profiles large tabular datasets (1M-2M+ rows), runs explained EDA, cleans data, engineers features, trains and compares models (in memory, sampled or out-of-core), and packages a reproducible artifact whose `training.py` is the exact script that produced the model. Its three differentiators are the **Decision Ledger**, **generate-then-execute** artifacts, and **measured scale**. Read [docs/vision.md](docs/vision.md) and [docs/architecture.md](docs/architecture.md) before changing anything structural.

## 2. Before you start any task

1. Read [STATE.md](STATE.md) for the current milestone, next tasks and open questions.
2. Read [ROADMAP.md](ROADMAP.md) and the active file in `docs/milestones/`.
3. Check `docs/adr/` for decisions that affect your task.
4. If the task is not in STATE.md or the active milestone, ask before expanding scope.

## 3. Environment and commands

Python 3.11+, `venv`, dependencies in `requirements.txt` and `requirements-dev.txt`.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -c requirements-ci-constraints.txt -r requirements-dev.txt
pip install -c requirements-ci-constraints.txt -e ".[service]"
pip install -c requirements-ci-constraints.txt -r requirements-extras.txt

pytest                               # all tests
pytest tests/unit -q                 # fast loop
ruff check . && ruff format --check .
mypy src/glassbox/core src/glassbox/engine
python -m benchmarks.run --rows 100000   # when benchmarks exist (M0)
```

Do not use conda, poetry or uv unless an ADR changes this ([ADR-0006](docs/adr/0006-venv-and-requirements-txt.md)).

## 4. Naming

- Repository: `Glassbox`. Python package, CLI, config directory and env-var prefix are all `glassbox`: `import glassbox`, `glassbox run ...`, `~/.glassbox/`, `GLASSBOX_*`.
- Never introduce other project names (for example `automl-platform`).
- Modules `snake_case`, classes `PascalCase`, constants `UPPER_CASE`. Experiment IDs: `EXP-YYYY-NNNNN`.

## 5. Architecture rules (non-negotiable)

- **Layering.** `core` <- `engine`/`storage` <- `ledger` <- `ingest`/`profiling` <- `eda`/`leakage`/`cleaning`/`features`/`modeling` <- `experiments`/`artifacts` <- `orchestration` <- `cli`/`api`. A module may import only from layers to its left. The core must never import FastAPI, SQLAlchemy sessions, boto3 or Redis.
- **Interfaces at every seam**: `DataEngine`, `Analyzer`, `Trainer`, `DatasetStorage`, `ArtifactStorage`, `MetadataStore`, `JobQueue`. Depend on the protocol, not the implementation.
- **No global state.** Pass `ResourceBudget` and config explicitly.
- **No god classes or functions.** Prefer small, testable units.
- **No hard-coded paths, models or dataset assumptions.**

## 6. Memory and scale rules

- Never call `pandas.read_csv` on a user dataset. Use the `DataEngine` (DuckDB / PyArrow) for scans and aggregates.
- Classify every analysis as `EXACT`, `STREAMING` or `SAMPLED` and declare it in the analyzer.
- Avoid `df.copy()` and repeated full materialization. Use column projection, float32 and category dtypes.
- Respect `ResourceBudget` (memory, threads, time). Every heavy step must have an estimate.
- Never send more than a bounded preview (100 rows) or aggregated/binned data to a report or API response.
- Any change that touches the engine, profiler or trainers must be benchmarked (see [docs/benchmarks.md](docs/benchmarks.md)).

## 7. Transparency and safety rules

- **Never decide silently.** Every automatic decision writes a Decision Ledger entry with reasons, evidence, confidence and alternatives ([docs/decision-ledger.md](docs/decision-ledger.md)).
- **Never destructive by default.** Do not remove outliers or suspicious columns automatically; report and require acknowledgement.
- **SQL identifiers.** Always quote column names as identifiers. Never string-interpolate user data into SQL.
- **HTML.** Escape every value that comes from data (column names, categories, sample values) in reports.
- **Uploads.** Validate extension and magic bytes, enforce size limits, generate filenames, never join user input into paths.
- **Pickle/joblib** execute code on load. Document this wherever artifacts are loaded.
- **Fitting.** Learned transforms (imputers, encoders, scalers, target encoding) are fitted on train only. The test set is evaluated once.

## 8. Generated code rules

- `training.py` is generated from `ExperimentConfig` via templates and then **executed as the experiment**. Never write a separate "real" training path that bypasses the generated file.
- Generated code must pass `ast.parse` and `ruff format`, and a round-trip test must reproduce the metrics.
- Never emit placeholder or fake code.

## 9. Testing rules

- Every new module ships with unit tests. Bug fixes ship with a regression test.
- Add fault-injection tests for new failure modes (corrupt file, one-class target, timeout, OOM).
- Tests use small fixtures in `tests/fixtures/` or synthetic generators. Never commit large datasets.
- See [docs/testing.md](docs/testing.md).

## 10. Workflow per task

```text
Plan (short, list files to touch)
 -> Implement in small steps
 -> Add/adjust tests
 -> Run lint, type check, tests
 -> Benchmark if engine/profiler/trainer changed
 -> Update docs, CHANGELOG.md, STATE.md
 -> Open a small PR using the template
```

Architectural changes require a new ADR in `docs/adr/` using the template.

## 11. Definition of done

- [ ] Behavior implemented and matches the milestone's exit criterion
- [ ] Tests added and passing; lint and type checks clean
- [ ] Ledger entries emitted for every automatic decision
- [ ] Memory and time impact stated (and benchmarked when relevant)
- [ ] Docs updated; CHANGELOG entry added; STATE.md updated
- [ ] No new dependency without justification in the PR description

## 12. Do not

1. Build a notebook and call it a platform.
2. Load whole datasets into RAM without checking the budget.
3. Add Kafka, Kubernetes or Spark without an ADR proving the need.
4. Generate every possible plot or train every possible model.
5. Auto-delete outliers or suspicious features.
6. Hide preprocessing decisions or save a model without its preprocessing.
7. Claim scale (1M/2M rows) without a recorded benchmark.
8. Make long-running work a synchronous API request.
9. Start Layer 3 (API, UI, cloud) before the Layer 1 exit criteria in ROADMAP.md are met.
10. Commit datasets, models, secrets or `.env` files.

## 13. When in doubt

Prefer the smaller change, write down the assumption in the PR or in STATE.md open questions, and ask.
