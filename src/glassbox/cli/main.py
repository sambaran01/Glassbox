"""Glassbox command line interface."""

import json
import re
from pathlib import Path

import typer

from glassbox import __version__
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DatasetPrefixError
from glassbox.core.settings import Settings
from glassbox.ingest.registry import ingest_dataset
from glassbox.ledger.ledger import Ledger
from glassbox.ledger.render import render_markdown
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.register import register_ingested_dataset
from glassbox.storage.local import LocalDatasetStorage

app = typer.Typer(no_args_is_help=True)
datasets_app = typer.Typer(no_args_is_help=True)
ledger_app = typer.Typer(no_args_is_help=True)
app.add_typer(datasets_app, name="datasets")
app.add_typer(ledger_app, name="ledger")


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
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        registration = register_ingested_dataset(
            metadata,
            report,
            storage_uri=str(
                LocalDatasetStorage(settings.home).dataset_path(report.dataset_hash)
            ),
        )
    typer.echo(
        json.dumps(
            {
                "dataset_id": report.dataset_id[:12],
                "run_id": registration.run_id,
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


@datasets_app.command("list")
def list_datasets() -> None:
    """List registered dataset versions."""
    settings = Settings()
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        typer.echo(
            json.dumps(metadata.list_datasets(), ensure_ascii=False, default=str)
        )


@ledger_app.command("show")
def ledger_show(
    dataset_prefix: str,
    stage: str | None = typer.Option(None, "--stage"),
    output_format: str = typer.Option("text", "--format"),
) -> None:
    """Show ingestion decisions for a uniquely prefixed dataset hash."""
    if len(dataset_prefix) < 8 or re.fullmatch(r"[0-9a-fA-F]+", dataset_prefix) is None:
        raise typer.BadParameter(
            "dataset prefix must contain at least 8 hexadecimal characters"
        )
    if output_format not in {"text", "json", "markdown"}:
        raise typer.BadParameter("format must be text, json, or markdown")
    settings = Settings()
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        matches = metadata.find_versions_by_prefix(dataset_prefix.lower())
        if not matches:
            message = f"No dataset matches prefix {dataset_prefix!r}"
            typer.echo(
                str(DatasetPrefixError(message)),
                err=True,
            )
            raise typer.Exit(code=2)
        if len(matches) > 1:
            message = f"Dataset prefix {dataset_prefix!r} is ambiguous"
            typer.echo(
                str(DatasetPrefixError(message)),
                err=True,
            )
            raise typer.Exit(code=2)
        version_id = str(matches[0]["id"])
        # The ledger is linked through runs; list ingestion runs and find this version.
        run_ids: list[str] = []
        for candidate in _runs_for_version(metadata, version_id):
            run_ids.append(candidate)
        entries = []
        for run_id in run_ids:
            entries.extend(
                Ledger(metadata.ledger_store_for(run_id), run_id).query(stage=stage)
            )
        if output_format == "json":
            typer.echo(
                json.dumps(
                    [entry.model_dump(mode="json") for entry in entries],
                    ensure_ascii=False,
                )
            )
        elif output_format == "markdown":
            typer.echo(render_markdown(entries))
        else:
            for entry in entries:
                typer.echo(
                    f"{entry.display_id} [{entry.stage}] "
                    f"{entry.subject}: {entry.decision}"
                )


def _runs_for_version(metadata: SQLiteMetadataStore, version_id: str) -> list[str]:
    """Return run ids that refer to a dataset version."""
    return metadata.run_ids_for_version(version_id)
