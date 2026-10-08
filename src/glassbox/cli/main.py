"""Glassbox command line interface."""

import json
from pathlib import Path

import typer

from glassbox import __version__
from glassbox.core.budget import ResourceBudget
from glassbox.core.settings import Settings
from glassbox.ingest.registry import ingest_dataset
from glassbox.storage.local import LocalDatasetStorage

app = typer.Typer(no_args_is_help=True)


@app.callback()
def main() -> None:
    """Glassbox command line tools."""


@app.command()
def version() -> None:
    """Print the installed Glassbox version."""
    typer.echo(__version__)


@app.command()
def ingest(path: Path) -> None:
    """Validate and register a CSV or Parquet dataset."""
    settings = Settings()
    budget = ResourceBudget(memory_gb=3.0, threads=4, time_minutes=60.0)
    report = ingest_dataset(path, LocalDatasetStorage(settings.home), settings, budget)
    typer.echo(
        json.dumps(
            {
                "dataset_id": report.dataset_id[:12],
                "rows": report.rows,
                "columns": report.columns,
                "source_size_bytes": report.source_size_bytes,
                "size_bytes": report.size_bytes,
                "source_sha256": report.source_sha256,
                "schema_hash": report.schema_hash,
                "dataset_hash": report.dataset_hash,
                "decisions": [decision.model_dump() for decision in report.decisions],
                "seconds": report.seconds,
            },
            ensure_ascii=False,
        )
    )
