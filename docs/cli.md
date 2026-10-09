# CLI

Built with Typer + Rich. Commands appear as milestones land (see [ROADMAP.md](../ROADMAP.md)).
The currently implemented M1 commands are:

```text
glassbox version
glassbox ingest PATH [--footer auto|off] [--null-token X]... [--no-default-null-tokens] [--lenient] [--quiet]
glassbox derive DATASET_PREFIX [--where EXPR]... [--keep-columns a,b] [--drop-columns a,b] [--drop-pattern GLOB]... [--protect-column NAME]... [--name TEXT] [--dry-run] [--format text|json]
glassbox datasets list [--limit N] [--format text|json] [--quiet]
glassbox profile PATH_OR_PREFIX [--target TARGET] [--force] [--limit N] [--only-flagged] [--format text|json] [--quiet]
glassbox plan DATASET_PREFIX --target TARGET [--family linear|gbdt] [--memory-gb GB] [--threads N] [--time-minutes N] [--exclude COLUMN] [--exclude-pattern GLOB]... [--exclude-file PATH] [--include COLUMN] [--explain-memory] [--limit N] [--format text|json] [--quiet]
glassbox ledger show DATASET_PREFIX [--stage STAGE] [--run RUN_ID] [--all] [--limit N] [--format text|json|markdown] [--quiet]
glassbox models list [--quiet]
glassbox experiments list [DATASET_PREFIX] [--quiet]
glassbox experiments show EXP_ID [--quiet]
glassbox run PATH_OR_PREFIX --target T [--exclude C]... [--exclude-pattern GLOB]... [--exclude-file PATH] [--include C]... [--models dummy,logistic,lightgbm] [--memory-gb N] [--threads N] [--time-minutes N] [--seed N] [--out DIR] [--yes] [--quiet]
glassbox predict PACKAGE_DIR --input FILE --output FILE [--quiet]
```

`--limit` bounds text tables (default 40 rows); `--limit 0` shows all text
rows. Profile text supports `--only-flagged` for review/exclusion/unknown
columns. JSON output is always complete and ASCII-escaped. `--quiet` suppresses
human-readable progress/output. Ingest accepts repeatable `--null-token`,
`--no-default-null-tokens`, `--footer auto|off` (default `auto`) and
`--lenient`. Long ingest/profile/plan/run stages report start and elapsed time
to stderr. Ctrl-C cleans staging/processes, marks active work cancelled, and
returns exit code 130.

`ingest` stores the normalized dataset, registers its metadata version, creates
an ingestion run, and persists ingestion decisions to that run's ledger. Ledger
prefixes are hexadecimal, at least eight characters, and must resolve to
exactly one dataset version. `profile` ingests and registers a path before
profiling, or profiles an existing registered dataset prefix; `--force` skips
the profile cache. Ledger display defaults to the latest run for the dataset;
`--all` selects every run, while `--run` selects one run explicitly.

`plan` resolves a registered dataset prefix, runs profile/classification (using
the profile cache where available), detects the problem and split, and writes a
frozen preprocessing spec below
`GLASSBOX_HOME/plans/<dataset_hash>/<plan_id>/spec.json`. It prints problem,
metric, split sizes, included/excluded columns, estimated memory and warnings;
`--format json` emits the spec summary as JSON. This M1 command is a planning
preview only. It is **not** the M2 `plan.yaml` human review gate and does not
train a model or generate `training.py`.

`models list` reports the M1 baseline, linear and GBDT trainers. `experiments
list` displays tracked experiment records, optionally restricted to a dataset
prefix. `experiments show EXP_ID` prints its frozen config, model-run metrics,
and ledgered model selection. Training and experiment creation are library APIs
in this milestone; generated-script execution remains part 6.

```text
glassbox run data.csv --target churn --preset balanced --budget 20min --memory 4GB
glassbox profile data.csv
glassbox plan <dataset-prefix> --target churn --family linear --memory-gb 3 --threads 4 --time-minutes 60
glassbox clean data.csv --out cleaned.parquet
glassbox features plan.yaml --out model_ready.parquet
glassbox train plan.yaml --mode auto               # auto | in_memory | sampled | out_of_core
glassbox compare EXP-2026-00042 EXP-2026-00043 --metric f1
glassbox verify exp_2026_00042/
glassbox profile-diff <dataset_v1> <dataset_v2>
```

The M1 `glassbox plan` command accepts repeatable `--exclude COLUMN` and
`--include COLUMN` overrides. Each explicit inclusion or exclusion is recorded
as a user ledger override. Budget defaults come from `GLASSBOX_MEMORY_GB`,
`GLASSBOX_THREADS` and `GLASSBOX_TIME_MINUTES`; memory below the supported
2 GB minimum is rejected. The command writes a planning preview `spec.json`,
not the separate M2 `plan.yaml` review gate.

## Presets

`quick` (small samples, 2-3 models), `balanced` (halving, all eligible models), `thorough` (full-data finalists, tuning).

## plan.yaml (human review gate)

```yaml
target: churn
problem_type: binary_classification   # detected; reason in ledger
primary_metric: f1
columns:
  customer_id: {role: identifier, include: false}
  refund_status: {include: false, acknowledge_leakage: true}
split: {strategy: stratified, test_size: 0.2, seed: 42}
models: [logistic, lightgbm, random_forest]
limits: {memory_gb: 4, threads: 4, time_minutes: 20}
```

## Configuration

Environment variables use the `GLASSBOX_` prefix (for example `GLASSBOX_HOME`, `GLASSBOX_MEMORY_GB`, `GLASSBOX_THREADS`). Defaults live in `configs/`.
## Run and prediction commands

`glassbox run PATH_OR_PREFIX --target T` ingests a file when given a path,
profiles and plans it, executes selected generated trainers in monitored
subprocesses, compares validation results, evaluates the winner on the test set
once, then writes a package. Useful options include repeatable `--exclude` and
`--exclude-pattern`, UTF-8 `--exclude-file`, `--include`, comma-separated `--models`, `--memory-gb`, `--threads`,
`--time-minutes`, `--seed`, `--out`, and `--yes`. Leakage detection has not run
yet (deferred to M2), so the command prints that reminder.

Plan and run exclusion files contain one name or glob per line; blank lines and
`#` comments are ignored. Patterns expand against the schema, and an explicit
`--include COLUMN` wins over an exclusion. The target cannot be excluded. Each
expanded user choice is recorded as a ledger override. `plan --explain-memory`
prints estimated widths for numeric, boolean, one-hot, frequency, datetime and
indicator groups, raw frame size, largest column contributions, and the 70%
budget limit.

`glassbox derive DATASET_PREFIX` accepts repeatable `--where EXPR` filters using
`=`, `!=`, `in`, `not in`, `is null`, `is not null`, `<`, `<=`, `>` and `>=`.
String values must be quoted; `in` accepts comma-separated values. Multiple
filters are ANDed. `--keep-columns`, `--drop-columns`, `--drop-pattern` and
`--protect-column` shape the result. `--dry-run` reports row and column counts
without writing a dataset. Derivation streams through DuckDB COPY and stores
the normalized spec and parent version as lineage.

`glassbox predict PACKAGE_DIR --input FILE --output FILE` runs the generated
chunked prediction script through the process runner. `glassbox experiments show
EXP_ID` includes the experiment configuration, run results, selected model and
final test result.

## Exploratory analysis

`glassbox eda DATASET_PREFIX [--target T] [--analyzers numerical,categorical]`
runs the cache-aware profile and classifier, emits a budget-aware analysis plan,
and executes the numerical and categorical analyzers. `--memory-gb`, `--threads`
and `--time-minutes` override settings; `--force` bypasses the analyzer-result
cache. `--format json` emits the complete AnalysisBundle on stdout. Text output
shows analyzer mode/status/column counts and the ten highest-severity findings.
Findings recommend investigation and never alter source data.
