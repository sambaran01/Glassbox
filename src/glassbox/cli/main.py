"""Glassbox command line interface."""

import hashlib
import json
import re
import time
from pathlib import Path

import typer

from glassbox import __version__
from glassbox.cli.output import configure_streams, safe_echo
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DatasetPrefixError
from glassbox.core.settings import Settings
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import AggSpec, DatasetRef
from glassbox.ingest.registry import ingest_dataset
from glassbox.ledger.ledger import Ledger
from glassbox.ledger.render import render_markdown
from glassbox.modeling.preprocessing.memory import choose_training_mode
from glassbox.modeling.preprocessing.planner import plan_preprocessing
from glassbox.modeling.preprocessing.spec import ModelFamily, PreprocessingConfig
from glassbox.modeling.problem import ProblemConfig, detect_problem
from glassbox.modeling.split import SplitSpec, make_split, resolve_split_strategy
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
models_app = typer.Typer(no_args_is_help=True)
experiments_app = typer.Typer(no_args_is_help=True)
app.add_typer(datasets_app, name="datasets")
app.add_typer(ledger_app, name="ledger")
app.add_typer(models_app, name="models")
app.add_typer(experiments_app, name="experiments")


@app.callback()
def main() -> None:
    """Glassbox command line tools."""
    configure_streams()


@app.command()
def version(quiet: bool = typer.Option(False, "--quiet")) -> None:
    """Print the installed Glassbox version."""
    if not quiet:
        safe_echo(__version__)


@app.command("run")
def run_command(
    path_or_prefix: str,
    target: str = typer.Option(..., "--target"),
    exclude: list[str] | None = typer.Option(None, "--exclude"),  # noqa: B008
    include: list[str] | None = typer.Option(None, "--include"),  # noqa: B008
    models: str = typer.Option("dummy,logistic,lightgbm", "--models"),
    memory_gb: float | None = typer.Option(None, "--memory-gb"),
    threads: int | None = typer.Option(None, "--threads"),
    time_minutes: float | None = typer.Option(None, "--time-minutes"),
    seed: int = typer.Option(42, "--seed"),
    out: Path | None = typer.Option(None, "--out"),  # noqa: B008
    yes: bool = typer.Option(False, "--yes"),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Train, compare, evaluate once, and package a reproducible experiment."""
    if not yes and not typer.confirm("Start Glassbox experiment?"):
        raise typer.Exit(code=1)
    from glassbox.experiments.run_experiment import run_experiment
    from glassbox.orchestration.runner import run_subprocess

    settings = Settings()
    if not quiet:
        safe_echo("stage start: run", err=True)
    try:
        budget = ResourceBudget(
            memory_gb=memory_gb if memory_gb is not None else settings.memory_gb,
            threads=threads if threads is not None else settings.threads,
            time_minutes=time_minutes
            if time_minutes is not None
            else settings.time_minutes,
        )
        with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
            result = run_experiment(
                path_or_prefix,
                target=target,
                metadata=metadata,
                settings=settings,
                budget=budget,
                runner=run_subprocess,
                register=lambda store, report, uri: register_ingested_dataset(
                    store, report, storage_uri=uri
                ),
                models=[name.strip() for name in models.split(",") if name.strip()],
                excludes=exclude,
                includes=include,
                seed=seed,
                out=out,
                on_progress=lambda item: safe_echo(
                    json.dumps(item, ensure_ascii=True), err=True, quiet=quiet
                ),
            )
    except KeyboardInterrupt as exc:
        safe_echo("run cancelled", err=True, quiet=quiet)
        raise typer.Exit(code=130) from exc
    except Exception as exc:
        safe_echo(f"glassbox run failed: {exc}", err=True, quiet=quiet)
        raise typer.Exit(code=1) from exc
    if not quiet:
        safe_echo("Leakage detection has not run; it is deferred to M2.")
        safe_echo(
            f"Problem: {result['problem']['task']} "
            f"target={result['problem']['target']} "
            f"metric={result['primary_metric']}"
        )
        safe_echo(
            f"Split rows: {result['split']}; mode={result['training_mode']} "
            f"train rows used={result['training_rows_used']}"
        )
        safe_echo("Model | Validation primary | Seconds | Peak RSS MB | Status")
        for run in result["runs"]:
            metrics = run.get("validation_metrics", {})
            safe_echo(
                f"{run['model']} | {metrics.get(result['primary_metric'])} | "
                f"{run.get('train_seconds', '—')} | {run.get('peak_rss_mb', '—')} | "
                f"{run['status']}"
            )
        safe_echo(f"Selected: {result['winner']}; test={result['test_metrics']}")
        safe_echo(
            f"Artifact: {result['package_path']} "
            f"({result['package_size_bytes']} bytes; manifest files="
            f"{len(result['manifest']['files'])})"
        )
        safe_echo(f"stage done in {result['elapsed_seconds']:.3f} s: run", err=True)


@app.command("predict")
def predict_command(
    package_dir: Path,
    input_file: Path = typer.Option(..., "--input"),  # noqa: B008
    output_file: Path = typer.Option(..., "--output"),  # noqa: B008
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Run the package's portable prediction program in a subprocess."""
    import sys

    from glassbox.orchestration.runner import run_subprocess

    script = package_dir / "source" / "predict.py"
    if not script.is_file():
        safe_echo("Package does not contain source/predict.py", err=True, quiet=quiet)
        raise typer.Exit(code=2)
    settings = Settings()
    try:
        run_subprocess(
            [
                sys.executable,
                str(script),
                "--input",
                str(input_file),
                "--model",
                str(package_dir / "model" / "model.joblib"),
                "--output",
                str(output_file),
            ],
            cwd=package_dir,
            env={},
            timeout=settings.time_minutes * 60,
            budget=ResourceBudget(
                memory_gb=settings.memory_gb,
                threads=settings.threads,
                time_minutes=settings.time_minutes,
            ),
        )
    except Exception as exc:
        safe_echo(f"glassbox predict failed: {exc}", err=True, quiet=quiet)
        raise typer.Exit(code=1) from exc


@app.command()
def ingest(
    path: Path,
    footer: str = typer.Option("auto", "--footer"),
    null_token: list[str] | None = typer.Option(None, "--null-token"),  # noqa: B008
    no_default_null_tokens: bool = typer.Option(False, "--no-default-null-tokens"),
    lenient: bool = typer.Option(False, "--lenient"),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Validate and register a CSV or Parquet dataset."""
    if footer not in {"auto", "off"}:
        raise typer.BadParameter("footer must be auto or off")
    settings = Settings()
    budget = ResourceBudget(memory_gb=3.0, threads=4, time_minutes=60.0)
    if not quiet:
        safe_echo("stage start: ingest", err=True)
    try:
        with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
            report = ingest_dataset(
                path,
                LocalDatasetStorage(settings.home),
                settings,
                budget,
                lenient=lenient,
                footer=footer,  # type: ignore[arg-type]
                null_tokens=null_token,
                no_default_null_tokens=no_default_null_tokens,
                source_index=metadata,
            )
            registration = register_ingested_dataset(
                metadata,
                report,
                storage_uri=str(
                    LocalDatasetStorage(settings.home).dataset_path(report.dataset_hash)
                ),
            )
    except KeyboardInterrupt as exc:
        safe_echo("ingest cancelled", err=True, quiet=quiet)
        raise typer.Exit(code=130) from exc
    if not quiet:
        safe_echo(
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
                    "decisions": [
                        decision.model_dump() for decision in report.decisions
                    ],
                    "seconds": report.seconds,
                    "footer_rows": report.footer_rows,
                    "footer_examples": report.footer_examples,
                    "malformed_rows": report.malformed_rows,
                    "null_tokens": report.null_tokens,
                },
                ensure_ascii=True,
            ),
        )
    if not quiet:
        safe_echo(f"stage done in {report.seconds:.3f} s: ingest", err=True)


@app.command()
def profile(
    target_or_prefix: str,
    target: str | None = typer.Option(None, "--target"),
    force: bool = typer.Option(False, "--force"),
    output_format: str = typer.Option("text", "--format"),
    limit: int = typer.Option(40, "--limit", min=0),
    only_flagged: bool = typer.Option(False, "--only-flagged"),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Profile a local dataset or a registered dataset hash prefix."""
    if output_format not in {"text", "json"}:
        raise typer.BadParameter("format must be text or json")
    started = time.perf_counter()
    if not quiet:
        safe_echo("stage start: profile", err=True)
    settings = Settings()
    storage = LocalDatasetStorage(settings.home)
    budget = ResourceBudget(
        memory_gb=settings.memory_gb,
        threads=settings.threads,
        time_minutes=settings.time_minutes,
    )
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        candidate = Path(target_or_prefix)
        if candidate.is_file():
            report = ingest_dataset(
                candidate, storage, settings, budget, source_index=metadata
            )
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
        except KeyboardInterrupt as exc:
            metadata.finish_run(run_id, "cancelled")
            raise typer.Exit(code=130) from exc
        except Exception:
            metadata.finish_run(run_id, "failed")
            raise
    if output_format == "json":
        if not quiet:
            safe_echo(
                json.dumps(
                    {
                        "dataset_hash": identity,
                        "run_id": run_id,
                        "profile": result.model_dump(mode="json"),
                        "classifications": [
                            item.model_dump(mode="json") for item in classifications
                        ],
                    },
                    ensure_ascii=True,
                )
            )
        if not quiet:
            safe_echo(
                f"stage done in {time.perf_counter() - started:.3f} s: profile",
                err=True,
            )
        return
    roles: dict[str, int] = {}
    for item in classifications:
        roles[item.role.value] = roles.get(item.role.value, 0) + 1
    warning_names = {item.name for item in classifications if item.warnings} | {
        item.name for item in result.column_profiles if item.failure_reason
    }
    display_items = classifications
    if only_flagged:
        display_items = [
            item
            for item in classifications
            if item.needs_review
            or item.recommend_exclude
            or item.role.value in {"IDENTIFIER", "TEXT", "UNKNOWN"}
            or item.name in warning_names
        ]
    omitted_by_filter = len(classifications) - len(display_items)
    shown_items = display_items if limit == 0 else display_items[:limit]
    omitted = len(display_items) - len(shown_items)
    if not quiet:
        safe_echo(
            f"Dataset {identity[:12]}: {result.rows} rows, {result.columns} columns"
        )
        safe_echo(
            "Roles: "
            + ", ".join(f"{role}={count}" for role, count in sorted(roles.items()))
        )
        safe_echo("Name | Dtype | Role | Confidence | Null % | Distinct | Flags")
    profiles = {item.name: item for item in result.column_profiles}
    for item in shown_items:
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
        if not quiet:
            safe_echo(
                f"{item.name} | {column.dtype} | {item.role.value} | "
                f"{item.confidence:.2f} | {column.null_pct or 0:.1%} | "
                f"{distinct} | {flags}"
            )
    if not quiet:
        safe_echo(
            f"Duplicates: full={result.duplicates.full_row_duplicates}, "
            "excluding identifiers="
            f"{result.duplicates.duplicates_excluding_identifiers}"
        )
        if omitted:
            safe_echo(
                f"... {omitted} more columns omitted (use --limit 0 or --format json)"
            )
        if only_flagged and omitted_by_filter:
            safe_echo(f"Only flagged: {omitted_by_filter} unflagged columns omitted")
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
    if warnings and not quiet:
        safe_echo("Warnings: " + "; ".join(warnings))
    if not quiet:
        safe_echo(f"Elapsed: {time.perf_counter() - started:.3f}s; run {run_id}")
        safe_echo(
            f"stage done in {time.perf_counter() - started:.3f} s: profile", err=True
        )


@app.command()
def plan(
    dataset_prefix: str,
    target: str = typer.Option(..., "--target"),
    family: ModelFamily = typer.Option("linear", "--family"),  # noqa: B008
    output_format: str = typer.Option("text", "--format"),
    memory_gb: float | None = typer.Option(None, "--memory-gb"),
    threads: int | None = typer.Option(None, "--threads"),
    time_minutes: float | None = typer.Option(None, "--time-minutes"),
    exclude: list[str] | None = typer.Option(None, "--exclude"),  # noqa: B008
    include: list[str] | None = typer.Option(None, "--include"),  # noqa: B008
    limit: int = typer.Option(40, "--limit", min=0),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Detect a problem and plan a portable preprocessing specification."""
    if output_format not in {"text", "json"}:
        raise typer.BadParameter("format must be text or json")
    if len(dataset_prefix) < 8 or re.fullmatch(r"[0-9a-fA-F]+", dataset_prefix) is None:
        raise typer.BadParameter(
            "dataset prefix must be at least 8 hexadecimal characters"
        )
    started = time.perf_counter()
    if not quiet:
        safe_echo("stage start: plan", err=True)
    settings = Settings()
    storage = LocalDatasetStorage(settings.home)
    budget = ResourceBudget(
        memory_gb=memory_gb if memory_gb is not None else settings.memory_gb,
        threads=threads if threads is not None else settings.threads,
        time_minutes=time_minutes
        if time_minutes is not None
        else settings.time_minutes,
    )
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        matches = metadata.find_versions_by_prefix(dataset_prefix.lower())
        if len(matches) != 1:
            raise typer.BadParameter("dataset prefix is unknown or ambiguous")
        version = matches[0]
        dataset_hash = str(version["dataset_hash"])
        schema_hash = str(version["schema_hash"])
        version_id = str(version["id"])
        dataset_ref = DatasetRef(
            path=storage.dataset_path(dataset_hash) / "data.parquet"
        )
        run_id = metadata.create_run(
            kind="plan", dataset_version_id=version_id, code_version=__version__
        )
        try:
            with DuckDBEngine(
                budget, settings.home / "tmp", settings=settings
            ) as engine:
                ledger = Ledger(metadata.ledger_store_for(run_id), run_id)
                profile_result = profile_dataset(
                    engine,
                    dataset_ref,
                    ledger,
                    ProfilerConfig(),
                    budget,
                    storage=storage,
                    dataset_hash=dataset_hash,
                    schema_hash=schema_hash,
                )
                classifications = classify_columns(
                    profile_result,
                    ClassifierConfig(),
                    target=target,
                    engine=engine,
                    dataset_ref=dataset_ref,
                    storage=storage,
                )
                profile_result = write_classification_ledger(
                    ledger, profile_result, classifications, engine, dataset_ref
                )
                target_counts_table = engine.aggregate(
                    dataset_ref,
                    [AggSpec(func="count", column=target, alias="count")],
                    group_by=[target],
                )
                target_counts = {
                    str(row[target]): int(row["count"])
                    for row in target_counts_table.to_pylist()
                }
                problem = detect_problem(
                    profile_result,
                    classifications,
                    target,
                    ledger=ledger,
                    config=ProblemConfig(),
                    target_counts=target_counts,
                )
                labels_table = engine.to_arrow(dataset_ref, columns=[target])
                labels = labels_table.to_pandas()[target].dropna().to_numpy()
                split_resolution = resolve_split_strategy(
                    labels,
                    SplitSpec(),
                    task=problem.task,
                    ledger=ledger,
                )
                split_result = make_split(labels, split_resolution.spec)
                preprocessing = plan_preprocessing(
                    profile_result,
                    classifications,
                    problem,
                    family,
                    PreprocessingConfig(),
                    overrides={
                        **{name: "exclude" for name in (exclude or [])},
                        **{name: "include" for name in (include or [])},
                    },
                    ledger=ledger,
                )
                preprocessing, train_rows_used, estimate = choose_training_mode(
                    preprocessing,
                    profile_result,
                    len(split_result.train_indices),
                    budget,
                    ledger=ledger,
                )
                run_entries = ledger.query()
                problem_reasons = next(
                    (
                        entry.reasons
                        for entry in run_entries
                        if entry.stage == "problem_detection"
                        and entry.subject == target
                    ),
                    [],
                )
                warnings = [
                    f"{entry.subject}: {entry.reasons[0]}"
                    for entry in run_entries
                    if entry.decision.startswith("warning=")
                ]
                fits = preprocessing.training_mode == "IN_MEMORY"
                fit_reason = None
                train_indices, valid_indices = (
                    split_result.train_indices,
                    split_result.valid_indices,
                )
            plan_id = hashlib.sha256(f"{dataset_hash}:{run_id}".encode()).hexdigest()
            plans_root = (settings.home / "plans").resolve()
            output_dir = (plans_root / dataset_hash / plan_id).resolve()
            if not output_dir.is_relative_to(plans_root):
                raise ValueError("Plan path escaped GLASSBOX_HOME/plans")
            output_dir.mkdir(parents=True, exist_ok=True)
            document = {
                "dataset_hash": dataset_hash,
                "run_id": run_id,
                "problem": problem.model_dump(mode="json"),
                "problem_reasons": problem_reasons,
                "split": split_resolution.spec.model_dump(mode="json"),
                "preprocessing": preprocessing.model_dump(mode="json"),
                "split_rows": {
                    "train": len(train_indices),
                    "valid": len(valid_indices),
                    "test": split_result.test_set.count,
                    "fallback_reason": split_result.fallback_reason,
                },
                "memory_estimate_bytes": estimate,
                "memory_budget_gb": budget.memory_gb,
                "training_mode": preprocessing.training_mode,
                "training_rows_used": train_rows_used,
                "fits_in_memory": fits,
                "memory_warning": fit_reason,
                "warnings": warnings,
            }
            (output_dir / "spec.json").write_text(
                json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            metadata.finish_run(run_id, "succeeded")
        except KeyboardInterrupt as exc:
            metadata.finish_run(run_id, "cancelled")
            raise typer.Exit(code=130) from exc
        except Exception:
            metadata.finish_run(run_id, "failed")
            raise
    if output_format == "json":
        if not quiet:
            safe_echo(json.dumps(document, ensure_ascii=True))
        return
    if not quiet:
        safe_echo(f"Problem: {problem.task} (target={problem.target})")
        safe_echo(f"Why: {'; '.join(problem_reasons)}")
        safe_echo(f"Metric: {problem.primary_metric} ({problem.metric_direction})")
        safe_echo(
            f"Split: {split_resolution.spec.strategy} "
            f"train={len(train_indices)} valid={len(valid_indices)} "
            f"test={split_result.test_set.count}"
        )
        safe_echo(f"Preprocessing family: {family}")
        included_shown = (
            preprocessing.included_columns[:limit]
            if limit
            else preprocessing.included_columns
        )
        excluded_shown = (
            preprocessing.excluded_columns[:limit]
            if limit
            else preprocessing.excluded_columns
        )
        safe_echo(f"Included: {', '.join(included_shown)}")
        safe_echo(
            "Excluded: "
            + "; ".join(f"{item.name} ({item.reason})" for item in excluded_shown)
        )
        if limit and len(preprocessing.included_columns) > limit:
            safe_echo(
                f"... {len(preprocessing.included_columns) - limit} more "
                "columns omitted (use --limit 0 or --format json)"
            )
        safe_echo(
            f"Training mode: {preprocessing.training_mode}; estimated peak RSS: "
            f"{estimate:,} bytes / 70% budget "
            f"{int(budget.memory_gb * 1024**3 * 0.7):,} bytes"
        )
        if fit_reason:
            safe_echo(f"Warning: {fit_reason}")
        if warnings:
            safe_echo("Warnings: " + "; ".join(warnings))
        safe_echo(f"Spec: {output_dir / 'spec.json'}")
        safe_echo(f"Elapsed: {time.perf_counter() - started:.3f}s; run {run_id}")
        safe_echo(
            f"stage done in {time.perf_counter() - started:.3f} s: plan", err=True
        )


@datasets_app.command("list")
def list_datasets(
    limit: int = typer.Option(40, "--limit", min=0),
    output_format: str = typer.Option("text", "--format"),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """List registered dataset versions."""
    settings = Settings()
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        rows = metadata.list_datasets()
        if output_format == "json":
            if not quiet:
                safe_echo(json.dumps(rows, ensure_ascii=True, default=str))
        elif output_format == "text":
            shown = rows if limit == 0 else rows[:limit]
            if not quiet:
                for row in shown:
                    safe_echo(
                        f"{row['dataset_hash']} | {row['rows']} rows | "
                        f"{row['columns']} columns"
                    )
                if len(shown) < len(rows):
                    safe_echo(
                        f"... {len(rows) - len(shown)} more datasets omitted "
                        "(use --limit 0 or --format json)"
                    )
        else:
            raise typer.BadParameter("format must be text or json")


@models_app.command("list")
def list_models(quiet: bool = typer.Option(False, "--quiet")) -> None:
    """List registered M1 trainers and their supported tasks."""
    from glassbox.modeling.trainers import default_registry

    if not quiet:
        safe_echo(
            json.dumps(
                [
                    {
                        "name": trainer.name,
                        "tasks": list(trainer.tasks),
                        "family": trainer.family,
                        "notes": trainer.notes,
                    }
                    for trainer in default_registry().list_trainers()
                ],
                ensure_ascii=False,
            )
        )


@experiments_app.command("list")
def list_experiments(
    dataset_prefix: str | None = typer.Argument(None),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """List recorded experiments, optionally filtered by dataset prefix."""
    settings = Settings()
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        version_id = None
        if dataset_prefix is not None:
            if (
                len(dataset_prefix) < 8
                or re.fullmatch(r"[0-9a-fA-F]+", dataset_prefix) is None
            ):
                raise typer.BadParameter(
                    "dataset prefix must contain at least 8 hexadecimal characters"
                )
            found = metadata.find_versions_by_prefix(dataset_prefix.lower())
            if len(found) != 1:
                state = "unknown" if not found else "ambiguous"
                safe_echo(f"Dataset prefix {dataset_prefix!r} is {state}", err=True)
                raise typer.Exit(code=2)
            version_id = str(found[0]["id"])
        if not quiet:
            safe_echo(
                json.dumps(
                    metadata.list_experiments(version_id),
                    ensure_ascii=False,
                    default=str,
                )
            )


@experiments_app.command("show")
def show_experiment(
    experiment_id: str, quiet: bool = typer.Option(False, "--quiet")
) -> None:
    """Show an experiment configuration, runs and its ledgered selection."""
    settings = Settings()
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        experiment = metadata.get_experiment(experiment_id)
        if experiment is None:
            safe_echo(f"Unknown experiment {experiment_id!r}", err=True)
            raise typer.Exit(code=2)
        runs = metadata.list_runs(experiment_id)
        ledger = Ledger(
            metadata.ledger_store_for(str(experiment["run_id"])),
            str(experiment["run_id"]),
        )
        selection = [
            entry.model_dump(mode="json")
            for entry in ledger.query(stage="model_selection")
        ]
        config = json.loads(str(experiment["config_json"]))
        if not quiet:
            safe_echo(
                json.dumps(
                    {
                        "experiment": {**experiment, "config_json": config},
                        "runs": runs,
                        "selection": selection,
                    },
                    ensure_ascii=False,
                    default=str,
                )
            )


@ledger_app.command("show")
def ledger_show(
    dataset_prefix: str,
    stage: str | None = typer.Option(None, "--stage"),
    output_format: str = typer.Option("text", "--format"),
    run_id: str | None = typer.Option(None, "--run"),
    all_runs: bool = typer.Option(False, "--all"),
    limit: int = typer.Option(40, "--limit", min=0),
    quiet: bool = typer.Option(False, "--quiet"),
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
            safe_echo(
                str(DatasetPrefixError(message)),
                err=True,
            )
            raise typer.Exit(code=2)
        if len(matches) > 1:
            message = f"Dataset prefix {dataset_prefix!r} is ambiguous"
            safe_echo(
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
            if quiet:
                return
            safe_echo(
                json.dumps(
                    [entry.model_dump(mode="json") for entry in entries],
                    ensure_ascii=False,
                )
            )
        elif output_format == "markdown":
            if not quiet:
                shown = entries if limit == 0 else entries[:limit]
                safe_echo(render_markdown(shown))
                if len(shown) < len(entries):
                    safe_echo(
                        f"... {len(entries) - len(shown)} more entries omitted "
                        "(use --limit 0 or --format json)"
                    )
        else:
            shown = entries if limit == 0 else entries[:limit]
            for entry in shown if not quiet else []:
                safe_echo(
                    f"{entry.display_id} [{entry.stage}] "
                    f"{entry.subject}: {entry.decision}"
                )
            if not quiet and len(shown) < len(entries):
                safe_echo(
                    f"... {len(entries) - len(shown)} more entries omitted "
                    "(use --limit 0 or --format json)"
                )


def _runs_for_version(metadata: SQLiteMetadataStore, version_id: str) -> list[str]:
    """Return run ids that refer to a dataset version."""
    return metadata.run_ids_for_version(version_id)
