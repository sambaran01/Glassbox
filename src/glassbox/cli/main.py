"""Glassbox command line interface."""

import json
import re
import time
from pathlib import Path

import typer

from glassbox import __version__
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DatasetPrefixError
from glassbox.core.settings import Settings
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.ingest.registry import ingest_dataset
from glassbox.ledger.ledger import Ledger
from glassbox.ledger.render import render_markdown
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.register import register_ingested_dataset
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.ledgering import write_classification_ledger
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


@app.command()
def profile(
    target_or_prefix: str,
    target: str | None = typer.Option(None, "--target"),
    force: bool = typer.Option(False, "--force"),
    output_format: str = typer.Option("text", "--format"),
) -> None:
    """Profile a local dataset or a registered dataset hash prefix."""
    if output_format not in {"text", "json"}:
        raise typer.BadParameter("format must be text or json")
    started = time.perf_counter()
    settings = Settings()
    storage = LocalDatasetStorage(settings.home)
    budget = ResourceBudget(memory_gb=2.0, threads=4, time_minutes=60.0)
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        candidate = Path(target_or_prefix)
        if candidate.is_file():
            report = ingest_dataset(candidate, storage, settings, budget)
            registration = register_ingested_dataset(
                metadata,
                report,
                storage_uri=str(storage.dataset_path(report.dataset_hash)),
            )
            version_id = registration.dataset_version_id
            identity = report.dataset_hash
        else:
            if (
                len(target_or_prefix) < 8
                or re.fullmatch(r"[0-9a-fA-F]+", target_or_prefix) is None
            ):
                raise typer.BadParameter(
                    "dataset prefix must contain at least 8 hexadecimal characters"
                )
            matches = metadata.find_versions_by_prefix(target_or_prefix.lower())
            if len(matches) != 1:
                raise typer.BadParameter("dataset prefix is unknown or ambiguous")
            version_id = str(matches[0]["id"])
            identity = str(matches[0]["dataset_hash"])
        run_id = metadata.create_run(
            kind="profile", dataset_version_id=version_id, code_version=__version__
        )
        dataset = DatasetRef(path=storage.dataset_path(identity) / "data.parquet")
        try:
            with DuckDBEngine(budget, settings.home / "tmp") as engine:
                ledger = Ledger(metadata.ledger_store_for(run_id), run_id)
                result = profile_dataset(
                    engine,
                    dataset,
                    ledger,
                    ProfilerConfig(),
                    budget,
                    storage=storage,
                    dataset_hash=identity,
                    schema_hash=str(matches[0]["schema_hash"])
                    if not candidate.is_file()
                    else report.schema_hash,
                    force=force,
                )
                classifications = classify_columns(
                    result,
                    ClassifierConfig(),
                    target=target,
                    engine=engine,
                    dataset_ref=dataset,
                )
                result = write_classification_ledger(
                    ledger, result, classifications, engine, dataset
                )
            metadata.finish_run(run_id, "succeeded")
        except Exception:
            metadata.finish_run(run_id, "failed")
            raise
    if output_format == "json":
        typer.echo(
            json.dumps(
                {
                    "dataset_hash": identity,
                    "run_id": run_id,
                    "profile": result.model_dump(mode="json"),
                    "classifications": [
                        item.model_dump(mode="json") for item in classifications
                    ],
                },
                ensure_ascii=False,
            )
        )
        return
    roles: dict[str, int] = {}
    for item in classifications:
        roles[item.role.value] = roles.get(item.role.value, 0) + 1
    typer.echo(f"Dataset {identity[:12]}: {result.rows} rows, {result.columns} columns")
    typer.echo(
        "Roles: "
        + ", ".join(f"{role}={count}" for role, count in sorted(roles.items()))
    )
    typer.echo("Name | Dtype | Role | Confidence | Null % | Distinct | Flags")
    profiles = {item.name: item for item in result.column_profiles}
    for item in classifications:
        column = profiles[item.name]
        distinct = str(column.distinct_count or 0) + (
            "~" if not column.distinct_is_exact else ""
        )
        flags = ",".join(
            flag
            for flag, active in (
                ("needs_review", item.needs_review),
                ("recommend_exclude", item.recommend_exclude),
            )
            if active
        )
        typer.echo(
            f"{item.name} | {column.dtype} | {item.role.value} | "
            f"{item.confidence:.2f} | {column.null_pct or 0:.1%} | "
            f"{distinct} | {flags}"
        )
    typer.echo(
        f"Duplicates: full={result.duplicates.full_row_duplicates}, "
        "excluding identifiers="
        f"{result.duplicates.duplicates_excluding_identifiers}"
    )
    warnings = [
        f"{item.name}: {warning}"
        for item in classifications
        for warning in item.warnings
    ]
    warnings.extend(
        f"{item.name}: {item.failure_reason}"
        for item in result.column_profiles
        if item.failure_reason
    )
    if warnings:
        typer.echo("Warnings: " + "; ".join(warnings))
    typer.echo(f"Elapsed: {time.perf_counter() - started:.3f}s; run {run_id}")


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
    run_id: str | None = typer.Option(None, "--run"),
    all_runs: bool = typer.Option(False, "--all"),
) -> None:
    """Show decisions for a uniquely prefixed dataset hash."""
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
        run_ids = _runs_for_version(metadata, version_id)
        if run_id is not None:
            if run_id not in run_ids:
                raise typer.BadParameter("run does not belong to the selected dataset")
            run_ids = [run_id]
        elif not all_runs:
            run_ids = run_ids[-1:]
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
