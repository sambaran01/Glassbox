# Development Setup

Glassbox uses `venv` and `requirements.txt` ([ADR-0006](adr/0006-venv-and-requirements-txt.md)).

## Create the environment

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
pip install -e .                   # needs pyproject.toml
```

## Suggested requirements files

Create these yourself; pin exact versions (`pip freeze`) once M0 passes.

`requirements.txt` (runtime, Layer 1):

```text
duckdb
pyarrow
polars
numpy
pandas
scipy
scikit-learn
lightgbm
pydantic
pydantic-settings
typer
rich
jinja2
psutil
structlog
sqlalchemy
alembic
joblib
pyyaml
```

`requirements-dev.txt`:

```text
-r requirements.txt
pytest
pytest-cov
hypothesis
pytest-benchmark
ruff
mypy
pandas-stubs
pre-commit
```

Optional extras, add when needed:

```text
# requirements-extras.txt (XGBoost 3.1.1 is the verified external-memory API)
xgboost==3.1.1
skops              # safer model export
```

Install the optional PostgreSQL queue driver with:

```bash
python -m pip install -e ".[service]"
```
The optional `service` extra installs only the maintained psycopg 3 binary
driver used by the PostgreSQL `JobQueue`. It is not required for the core CLI
or SQLite queue. FastAPI and other M6 Phase 3+ dependencies are not part of
this extra yet.

## `pyproject.toml`

Holds package metadata (`name = "glassbox"`, `src/` layout, console script `glassbox = "glassbox.cli.main:app"`) and tool configuration for ruff, pytest and mypy. Dependencies are installed from `requirements*.txt`, not duplicated there.

## Daily commands

```bash
pytest -q
ruff check . && ruff format .
mypy src/glassbox/core src/glassbox/engine
```

## Notes

- Python 3.11+ recommended.
- `resource`-based limits are Unix-only; on Windows the psutil watchdog is the fallback.
- Never commit `.venv/`, datasets, models or `.env`.
