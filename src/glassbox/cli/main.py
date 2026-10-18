"""Glassbox command line interface."""

import fnmatch
import functools
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal, ParamSpec, TypeVar, cast

import psutil
import typer

from glassbox import __version__
from glassbox.cli.output import configure_streams, safe_echo
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import (
    DatasetPrefixError,
    InvalidConfigError,
    ResourceEstimateError,
)
from glassbox.core.settings import Settings
from glassbox.core.staging import publish_file_no_replace, rename_staged_directory
from glassbox.engine.batches import verify_shard_collection
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.identifiers import quote_identifier
from glassbox.engine.shards import write_parquet_shards
from glassbox.engine.types import AggSpec, DatasetRef
from glassbox.ingest.registry import ingest_dataset
from glassbox.ledger.ledger import Ledger, LedgerDraft
from glassbox.ledger.render import render_markdown
from glassbox.modeling.preprocessing.memory import choose_training_mode
from glassbox.modeling.preprocessing.planner import (
    estimate_memory_breakdown,
    plan_preprocessing,
)
from glassbox.modeling.preprocessing.spec import ModelFamily, PreprocessingConfig
from glassbox.modeling.problem import ProblemConfig, detect_problem
from glassbox.modeling.split import SplitSpec, make_split, resolve_split_strategy
from glassbox.modeling.training_mode import TrainingModeDecision
from glassbox.orchestration.columns import expand_exclusions
from glassbox.orchestration.coordinator import (
    CoordinationError,
    coordinated_operation,
    recover_staging,
    require_estimated_headroom,
)
from glassbox.orchestration.derive import FilterSpec, compile_filters, parse_filter
from glassbox.orchestration.metadata.factory import open_metadata_store_for_home
from glassbox.orchestration.metadata.sqlalchemy_store import SQLAlchemyMetadataStore
from glassbox.orchestration.register import register_ingested_dataset
from glassbox.plans import (
    apply_plan_override,
    approve_plan,
    load_plan,
    plan_identity,
    save_plan,
    validate_approved_plan,
    validate_executable_compatibility,
)
from glassbox.plans.schema import PlanDecision
from glassbox.plans.training_mode import plan_training_mode
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.ledgering import write_classification_ledger
from glassbox.profiling.timing import StageTiming, measure_stage
from glassbox.reporting import evidence_from_payload, load_evidence, render_report
from glassbox.storage.local import LocalDatasetStorage

app = typer.Typer(no_args_is_help=True)
datasets_app = typer.Typer(no_args_is_help=True)
data_app = typer.Typer(no_args_is_help=True)
ledger_app = typer.Typer(no_args_is_help=True)
models_app = typer.Typer(no_args_is_help=True)
experiments_app = typer.Typer(no_args_is_help=True)
features_app = typer.Typer(no_args_is_help=True)
recommendations_app = typer.Typer(no_args_is_help=True)
plugins_app = typer.Typer(no_args_is_help=True)
presets_app = typer.Typer(no_args_is_help=True)
worker_app = typer.Typer(no_args_is_help=True)
jobs_app = typer.Typer(no_args_is_help=True)
app.add_typer(datasets_app, name="datasets")
app.add_typer(data_app, name="data")
app.add_typer(ledger_app, name="ledger")
app.add_typer(models_app, name="models")
app.add_typer(experiments_app, name="experiments")
app.add_typer(features_app, name="features")
app.add_typer(plugins_app, name="plugins")
app.add_typer(presets_app, name="presets")
app.add_typer(worker_app, name="worker")
app.add_typer(jobs_app, name="jobs")
features_app.add_typer(recommendations_app, name="recommendations")


@app.command("serve")
def serve_api(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8000, "--port", min=1, max=65535),
) -> None:
    """Start the optional HTTP service; workers remain separate processes."""
    try:
        import uvicorn
    except ImportError as exc:
        safe_echo(
            "The HTTP service requires the optional dependencies: "
            "python -m pip install -e '.[service]'",
            err=True,
        )
        raise typer.Exit(code=2) from exc
    from glassbox.api.app import app_from_environment

    uvicorn.run(app_from_environment, factory=True, host=host, port=port)


def _job_payload_json(job: Any) -> dict[str, object]:
    return {
        "id": job.id,
        "kind": job.kind,
        "status": job.status.value,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
        "attempts": job.attempts,
        "worker_id": job.worker_id,
        "lease_expires_at": (
            job.lease_expires_at.isoformat() if job.lease_expires_at else None
        ),
        "progress": job.progress,
        "result": job.result,
        "failure_reason": job.failure_reason,
        "error_message": job.error_message,
        "cancel_requested": job.cancel_requested,
        "idempotency_key": job.idempotency_key,
        "retry_safe": job.retry_safe,
        "max_attempts": job.max_attempts,
    }


@worker_app.command("once")
def worker_once_command(
    worker_id: str | None = typer.Option(None, "--worker-id"),
) -> None:
    """Claim and execute at most one queued job."""
    from glassbox.orchestration.queue_factory import open_job_queue
    from glassbox.orchestration.worker import WorkerRuntime

    settings = Settings()
    try:
        with open_job_queue(settings) as handle:
            result = WorkerRuntime(handle.queue, settings, worker_id=worker_id).once()
    except (RuntimeError, ValueError) as exc:
        safe_echo(f"Worker could not start: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    safe_echo(json.dumps(result, sort_keys=True, ensure_ascii=True))
    if result.get("status") in {"FAILED", "TIMED_OUT", "ownership_lost"}:
        raise typer.Exit(code=1)


@worker_app.command("run")
def worker_run_command(
    worker_id: str | None = typer.Option(None, "--worker-id"),
) -> None:
    """Poll and execute jobs until interrupted by SIGINT or SIGTERM."""
    import threading

    from glassbox.orchestration.queue_factory import open_job_queue
    from glassbox.orchestration.worker import (
        WorkerRuntime,
        install_shutdown_handlers,
        restore_shutdown_handlers,
    )

    stop_event = threading.Event()
    previous = install_shutdown_handlers(stop_event)
    try:
        settings = Settings()
        with open_job_queue(settings) as handle:
            WorkerRuntime(handle.queue, settings, worker_id=worker_id).run(stop_event)
    except (RuntimeError, ValueError) as exc:
        safe_echo(f"Worker could not start: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    finally:
        restore_shutdown_handlers(previous)


@jobs_app.command("submit")
def jobs_submit_command(
    kind: str,
    payload_file: Annotated[
        Path, typer.Option(..., "--payload", exists=True, dir_okay=False)
    ],
    idempotency_key: str | None = typer.Option(None, "--idempotency-key"),
    max_attempts: int = typer.Option(1, "--max-attempts", min=1, max=5),
) -> None:
    """Submit one validated, versioned built-in workflow payload."""
    from glassbox.orchestration.queue_factory import open_job_queue
    from glassbox.orchestration.worker import _PAYLOAD_TYPES, VerificationPayload

    payload_type = _PAYLOAD_TYPES.get(kind)
    if payload_type is None:
        raise typer.BadParameter(f"unsupported job type {kind!r}")
    try:
        raw = payload_file.read_text(encoding="utf-8")
        payload = payload_type.model_validate_json(raw)
        retry_safe = isinstance(payload, VerificationPayload) and payload.tier is None
        if max_attempts > 1 and not retry_safe:
            raise ValueError(
                "automatic retries are limited to offline integrity verification"
            )
        settings = Settings()
        with open_job_queue(settings) as handle:
            job = handle.queue.submit(
                kind,
                payload.model_dump(mode="json"),
                idempotency_key=idempotency_key,
                retry_safe=retry_safe,
                max_attempts=max_attempts,
            )
    except (OSError, ValueError, RuntimeError) as exc:
        raise typer.BadParameter(f"job submission failed: {exc}") from exc
    safe_echo(json.dumps(_job_payload_json(job), sort_keys=True, ensure_ascii=True))


@jobs_app.command("list")
def jobs_list_command(
    limit: int = typer.Option(100, min=1, max=1000),
) -> None:
    """List the most recently updated jobs."""
    from glassbox.orchestration.queue_factory import open_job_queue

    with open_job_queue(Settings()) as handle:
        rows = [_job_payload_json(job) for job in handle.queue.list(limit=limit)]
    safe_echo(json.dumps(rows, sort_keys=True, ensure_ascii=True))


@jobs_app.command("show")
def jobs_show_command(job_id: str) -> None:
    """Show a job's durable state, progress, and result."""
    from glassbox.orchestration.queue_factory import open_job_queue

    with open_job_queue(Settings()) as handle:
        job = handle.queue.get(job_id)
    if job is None:
        safe_echo("Job not found.", err=True)
        raise typer.Exit(code=1)
    safe_echo(json.dumps(_job_payload_json(job), sort_keys=True, ensure_ascii=True))


@jobs_app.command("cancel")
def jobs_cancel_command(job_id: str) -> None:
    """Cancel queued work or request cancellation from its running worker."""
    from glassbox.orchestration.queue_factory import open_job_queue

    try:
        with open_job_queue(Settings()) as handle:
            job = handle.queue.cancel(job_id)
    except KeyError as exc:
        safe_echo("Job not found.", err=True)
        raise typer.Exit(code=1) from exc
    safe_echo(json.dumps(_job_payload_json(job), sort_keys=True, ensure_ascii=True))


@plugins_app.command("list")
def plugins_list_command(output_format: str = typer.Option("text", "--format")) -> None:
    """List installed plugin metadata without importing plugin code."""
    from glassbox.plugins.registry import discover_plugins

    if output_format not in {"text", "json"}:
        raise typer.BadParameter("format must be text or json")
    entries = [item.__dict__ for item in discover_plugins()]
    if output_format == "json":
        safe_echo(json.dumps(entries, ensure_ascii=True, sort_keys=True))
    elif not entries:
        safe_echo("No Glassbox plugins are installed.")
    else:
        for item in entries:
            safe_echo(
                f"{item['plugin_id']}\t{item['kind']}\t"
                f"{item['distribution'] or 'unknown'}\t"
                f"{item['distribution_version'] or 'unknown'}\t{item['status']}"
            )


@plugins_app.command("inspect")
def plugins_inspect_command(plugin_id: str) -> None:
    """Load one trusted plugin and display its declared capabilities."""
    from glassbox.plugins.registry import discover_plugins, load_plugin, plugin_identity

    try:
        entries = [item for item in discover_plugins() if item.plugin_id == plugin_id]
        if len(entries) != 1:
            raise ValueError("plugin is missing or ambiguous")
        plugin, entry, metadata = load_plugin(plugin_id, kind=entries[0].kind)
        payload = {
            **plugin_identity(entry, metadata),
            "display_name": metadata.display_name,
            "contract_members": sorted(
                name
                for name in (
                    "validate_config",
                    "eligible",
                    "default_params",
                    "estimate_memory_bytes",
                    "build_estimator",
                    "estimate",
                    "run",
                )
                if hasattr(plugin, name)
            ),
        }
        safe_echo(json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=2))
    except Exception as exc:
        raise typer.BadParameter(f"plugin inspection failed: {exc}") from exc


@plugins_app.command("validate")
def plugins_validate_command(plugin_id: str) -> None:
    """Validate one plugin contract and its installed dependencies."""
    from glassbox.plugins.registry import (
        discover_plugins,
        load_plugin,
        validate_plugin_dependencies,
    )

    try:
        entries = [item for item in discover_plugins() if item.plugin_id == plugin_id]
        if len(entries) != 1:
            raise ValueError("plugin is missing or ambiguous")
        plugin, entry, metadata = load_plugin(plugin_id, kind=entries[0].kind)
        methods = (
            (
                "validate_config",
                "eligible",
                "default_params",
                "estimate_memory_bytes",
                "build_estimator",
            )
            if metadata.kind == "trainer"
            else ("estimate", "run")
        )
        missing = [
            name for name in methods if not callable(getattr(plugin, name, None))
        ]
        dependencies = validate_plugin_dependencies(metadata)
        if missing or dependencies:
            raise ValueError(f"missing methods={missing}; dependencies={dependencies}")
        safe_echo(
            f"Plugin {plugin_id} is valid ({entry.distribution} "
            f"{entry.distribution_version}, API {metadata.api_version})."
        )
    except Exception as exc:
        raise typer.BadParameter(f"plugin validation failed: {exc}") from exc


@presets_app.command("list")
def presets_list_command(output_format: str = typer.Option("text", "--format")) -> None:
    """List built-in EDA and experiment presets without loading plugins."""
    from glassbox.eda.presets import resolve_preset
    from glassbox.presets import builtin_experiment_presets

    if output_format not in {"text", "json"}:
        raise typer.BadParameter("format must be text or json")
    entries = [
        {
            "preset_id": "quick",
            "kind": "eda",
            "schema_version": 1,
            "content_sha256": resolve_preset("quick")[0].identity,
        },
        {
            "preset_id": "thorough",
            "kind": "eda",
            "schema_version": 1,
            "content_sha256": resolve_preset("thorough")[0].identity,
        },
        *[
            {
                "preset_id": preset.preset_id,
                "kind": "experiment",
                "schema_version": preset.schema_version,
                "content_sha256": preset.content_sha256,
            }
            for preset in builtin_experiment_presets().values()
        ],
    ]
    if output_format == "json":
        safe_echo(json.dumps(entries, sort_keys=True))
    else:
        for entry in entries:
            safe_echo(
                f"{entry['preset_id']}\t{entry['kind']}\tv{entry['schema_version']}"
            )


@presets_app.command("show")
def presets_show_command(preset_id: str) -> None:
    """Show a built-in experiment or established EDA preset."""
    from glassbox.eda.presets import resolve_preset
    from glassbox.presets import builtin_experiment_presets

    experiment_presets = builtin_experiment_presets()
    if preset_id in experiment_presets:
        payload = experiment_presets[preset_id].model_dump(mode="json")
        payload["content_sha256"] = experiment_presets[preset_id].content_sha256
    elif preset_id in {"quick", "thorough"}:
        eda_preset = resolve_preset(preset_id)[0]
        payload = {
            "preset_id": preset_id,
            "kind": "eda",
            **eda_preset.model_dump(mode="json"),
            "content_sha256": eda_preset.identity,
        }
    else:
        raise typer.BadParameter(f"unknown built-in preset {preset_id!r}")
    safe_echo(json.dumps(payload, sort_keys=True, indent=2))


@presets_app.command("validate")
def presets_validate_command(
    preset_file: Path,
    kind: Literal["experiment", "eda"] = typer.Option(
        "experiment", "--kind", help="Schema family to validate."
    ),
) -> None:
    """Validate a custom declarative YAML preset without applying it."""
    try:
        if kind == "experiment":
            from glassbox.presets import load_experiment_preset

            preset = load_experiment_preset(preset_file)
            payload = preset.model_dump(mode="json")
            identity = preset.content_sha256
        else:
            from glassbox.eda.presets import AnalysisPreset

            eda_preset = AnalysisPreset.from_yaml(preset_file)
            payload = eda_preset.model_dump(mode="json")
            identity = eda_preset.identity
        safe_echo(
            json.dumps(
                {
                    "status": "valid",
                    "kind": kind,
                    "preset_id": payload.get("preset_id", preset_file.stem),
                    "schema_version": payload["schema_version"],
                    "content_sha256": identity,
                },
                sort_keys=True,
            )
        )
    except Exception as exc:
        raise typer.BadParameter(f"preset validation failed: {exc}") from exc


@app.command("verify")
def verify_command(
    package_path: Path,
    tier: str | None = typer.Option(
        None,
        "--tier",
        help=(
            "Explicit reproduction tier T1 (exact), T2 (tolerance), or T3 "
            "(approximate). Omit for offline integrity-only verification."
        ),
    ),
    dataset: str | None = typer.Option(
        None, "--dataset", help="Registered dataset hash prefix required for T1/T2/T3."
    ),
    output: Path | None = typer.Option(  # noqa: B008
        None, "--output", help="Atomically write the machine-readable JSON report."
    ),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Verify package integrity offline, or explicitly reproduce at T1/T2/T3.

    Reproduction executes generated package code. Only use trusted packages.
    """
    import tempfile

    from glassbox.orchestration.verification import (
        EXIT_CODES,
        integrity_report,
        reproduce_package,
    )

    normalized_tier = tier.upper() if tier is not None else None
    if normalized_tier is not None and normalized_tier not in {"T1", "T2", "T3"}:
        raise typer.BadParameter("tier must be T1, T2, or T3")
    if normalized_tier is None:
        report = integrity_report(package_path)
    else:
        report = reproduce_package(
            package_path,
            tier=cast(Literal["T1", "T2", "T3"], normalized_tier),
            dataset_prefix=dataset,
        )
    if output is not None:
        destination = output.expanduser().absolute()
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=destination.parent,
                prefix=f".{destination.name}.",
                suffix=".tmp",
                delete=False,
            ) as stream:
                temporary_name = stream.name
                json.dump(report, stream, ensure_ascii=True, sort_keys=True, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_name, destination)
        finally:
            if temporary_name is not None and os.path.exists(temporary_name):
                os.unlink(temporary_name)
    if not quiet:
        safe_echo(
            f"Verification {report['status']} "
            f"(requested={report['requested_tier']}, "
            f"achieved={report['achieved_tier'] or 'none'})"
        )
        for check in report["checks"]:
            safe_echo(f"  {check['result']}: {check['id']}")
        if output is not None:
            safe_echo(f"Report: {output}")
    raise typer.Exit(code=EXIT_CODES[report["status"]])


def _format_null_share(value: float | None) -> str:
    """Display tiny but nonzero missingness without rounding it to zero."""
    share = value or 0.0
    if 0 < share < 0.0005:
        return "<0.1%"
    return f"{share:.1%}"


def _ingest_budget(settings: Settings) -> ResourceBudget:
    """Use the configured operation limits for ingestion."""
    return ResourceBudget(
        memory_gb=settings.memory_gb,
        threads=settings.threads,
        time_minutes=settings.time_minutes,
    )


_CommandParams = ParamSpec("_CommandParams")
_CommandResult = TypeVar("_CommandResult")


def _coordinate_cli(
    operation_type: str,
) -> Callable[
    [Callable[_CommandParams, _CommandResult]],
    Callable[_CommandParams, _CommandResult],
]:
    """Serialize one top-level resource and shared-state CLI operation."""

    def decorate(
        command: Callable[_CommandParams, _CommandResult],
    ) -> Callable[_CommandParams, _CommandResult]:
        @functools.wraps(command)
        def wrapped(
            *args: _CommandParams.args, **kwargs: _CommandParams.kwargs
        ) -> _CommandResult:
            command_kwargs = cast(dict[str, Any], kwargs)
            settings = Settings()
            try:
                budget = ResourceBudget(
                    memory_gb=(
                        settings.memory_gb
                        if command_kwargs.get("memory_gb") is None
                        else command_kwargs["memory_gb"]
                    ),
                    threads=(
                        settings.threads
                        if command_kwargs.get("threads") is None
                        else command_kwargs["threads"]
                    ),
                    time_minutes=(
                        settings.time_minutes
                        if command_kwargs.get("time_minutes") is None
                        else command_kwargs["time_minutes"]
                    ),
                )
            except Exception as exc:
                safe_echo(f"Invalid resource budget: {exc}", err=True)
                raise typer.Exit(code=2) from exc
            if operation_type == "plan":
                _validate_plan_mode_conflict(
                    out_of_core=bool(command_kwargs.get("out_of_core", False)),
                    training_mode=cast(str | None, command_kwargs.get("training_mode")),
                )
            if operation_type == "run" and command_kwargs.get("plan_file") is not None:
                try:
                    approved = load_plan(command_kwargs["plan_file"])
                    frozen = next(iter(approved.configurations.values())).budget
                    budget = ResourceBudget.model_validate(frozen.model_dump())
                except Exception:
                    # The command reports plan parse/validation errors before
                    # it can launch any generated training subprocess.
                    pass
            try:
                with coordinated_operation(
                    settings.home, operation_type, budget
                ) as owner:
                    recovery_roots: list[Path] = []
                    if operation_type == "feature_export":
                        output_dir = command_kwargs.get("output_dir")
                        if isinstance(output_dir, Path):
                            recovery_roots.append(
                                output_dir.expanduser().absolute().parent
                            )
                    if operation_type == "shard":
                        output_dir = command_kwargs.get("output_dir")
                        if isinstance(output_dir, Path):
                            recovery_roots.append(
                                output_dir.expanduser().absolute().parent
                            )
                    for action in recover_staging(
                        settings.home,
                        str(owner["operation_id"]),
                        additional_roots=recovery_roots,
                    ):
                        if action["action"] in {"removed", "ambiguous", "error"}:
                            safe_echo(
                                "staging recovery "
                                f"{action['action']}: {action['path']}: "
                                f"{action['detail']}",
                                err=True,
                                quiet=bool(command_kwargs.get("quiet", False)),
                            )
                    return command(*args, **kwargs)
            except CoordinationError as exc:
                safe_echo(f"Glassbox admission failed: {exc}", err=True)
                raise typer.Exit(code=1) from exc

        return wrapped

    return decorate


@app.callback()
def main() -> None:
    """Glassbox command line tools."""
    configure_streams()


def _plan_memory_explanation(
    spec: object, profile: object, memory_gb: float, rows: int
) -> dict[str, object]:
    from glassbox.modeling.preprocessing.spec import PreprocessingSpec
    from glassbox.profiling.models import DatasetProfile

    if not isinstance(spec, PreprocessingSpec) or not isinstance(
        profile, DatasetProfile
    ):
        return {}
    result = estimate_memory_breakdown(spec, rows, profile)
    result["allowed_bytes_at_70_percent"] = int(memory_gb * 1024**3 * 0.7)
    result["raw_profile_memory_bytes"] = profile.estimated_memory_bytes
    return result


def _validate_plan_mode_conflict(
    *, out_of_core: bool, training_mode: str | None
) -> None:
    """Reject contradictory CLI options before sampling/admitting resources."""
    if out_of_core and training_mode in {"auto", "in_memory"}:
        raise typer.BadParameter(
            "--out-of-core conflicts with --training-mode auto or in_memory"
        )


def _validate_registered_plan(
    plan: Any, metadata: SQLAlchemyMetadataStore
) -> dict[str, Any]:
    """Check plan reference and registered fingerprint without training."""
    reference = plan.dataset.reference.lower()
    matches = metadata.find_versions_by_prefix(reference)
    if len(matches) != 1:
        raise InvalidConfigError("plan dataset reference is unknown or ambiguous")
    version = matches[0]
    if str(version["dataset_hash"]) != plan.dataset.fingerprint:
        raise InvalidConfigError("plan fingerprint does not match registered dataset")
    if str(version["schema_hash"]) != plan.dataset.schema_fingerprint:
        raise InvalidConfigError(
            "plan schema fingerprint does not match registered dataset"
        )
    storage = LocalDatasetStorage(Settings().home)
    parquet_path = storage.dataset_path(plan.dataset.fingerprint) / "data.parquet"
    if not parquet_path.is_file():
        raise InvalidConfigError("plan dataset Parquet file is missing")
    from glassbox.ingest.hashing import parquet_schema

    if [
        str(column["name"]) for column in parquet_schema(parquet_path)
    ] != plan.dataset.columns:
        raise InvalidConfigError(
            "plan column list differs from registered dataset schema"
        )
    return version


def _replace_plan_file(plan: Any, path: Path) -> None:
    """Atomically replace an explicitly reviewed YAML plan."""
    destination = path.expanduser().resolve()
    if not destination.is_file():
        raise InvalidConfigError(f"plan file does not exist: {destination}")
    with tempfile.TemporaryDirectory(
        prefix="glassbox-plan-", dir=destination.parent
    ) as temp:
        staged = Path(temp) / destination.name
        save_plan(plan, staged)
        staged.replace(destination)


def _record_plan_decision(
    metadata: SQLAlchemyMetadataStore,
    plan: Any,
    *,
    stage: str,
    subject: str,
    decision: str,
    reason: str,
    evidence: dict[str, Any],
    actor: Literal["system", "user"] = "user",
) -> Any:
    if not plan.decisions:
        raise InvalidConfigError("plan has no Decision Ledger lineage reference")
    run_id = plan.decisions[0].ledger_run_id
    entry = Ledger(metadata.ledger_store_for(run_id), run_id).record(
        stage=stage,
        subject=subject,
        decision=decision,
        reasons=[reason],
        evidence=evidence,
        actor=actor,
        overridable=False,
    )
    return entry


@app.command()
def version(quiet: bool = typer.Option(False, "--quiet")) -> None:
    """Print the installed Glassbox version."""
    if not quiet:
        safe_echo(__version__)


@app.command("metadata-migrate-postgresql")
def metadata_migrate_postgresql_command(
    sqlite_path: Path | None = typer.Option(  # noqa: B008
        None, "--sqlite-path", exists=True, dir_okay=False
    ),  # noqa: B008
    apply: bool = typer.Option(  # noqa: B008
        False,
        "--apply",
        help=(
            "Commit the verified copy. Without this flag, run a rollback-only dry run."
        ),
    ),
) -> None:
    """Explicitly copy existing SQLite metadata into configured PostgreSQL."""
    from glassbox.orchestration.metadata.migration import (
        migrate_sqlite_metadata_to_postgresql,
    )

    settings = Settings()
    if settings.job_backend != "postgresql" or settings.database_url is None:
        raise typer.BadParameter(
            "set GLASSBOX_JOB_BACKEND=postgresql and GLASSBOX_DATABASE_URL first"
        )
    source = sqlite_path or settings.home / "glassbox.db"
    try:
        result = migrate_sqlite_metadata_to_postgresql(
            sqlite_path=source,
            database_url=settings.database_url.get_secret_value(),
            apply=apply,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        safe_echo(f"Metadata migration stopped safely: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    safe_echo(json.dumps(result.as_json(), ensure_ascii=True, sort_keys=True, indent=2))


@app.command("plan-validate")
@_coordinate_cli("plan-validate")
def plan_validate_command(
    plan_file: Path,
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Validate plan schema and its registered dataset reference."""
    try:
        plan = load_plan(plan_file)
        settings = Settings()
        with open_metadata_store_for_home(settings.home) as metadata:
            _validate_registered_plan(plan, metadata)
        validate_executable_compatibility(plan)
        approved_identity = (
            validate_approved_plan(plan) if plan.approval.status == "approved" else None
        )
        if not quiet:
            safe_echo(
                json.dumps(
                    {
                        "valid": True,
                        "plan_identity": plan_identity(plan),
                        "approval_status": plan.approval.status,
                        "approval_identity": approved_identity,
                        "dataset_fingerprint": plan.dataset.fingerprint,
                        "candidates": sorted(plan.configurations),
                        "overrides": len(plan.overrides),
                        "resource_validation": (
                            "trainer estimates rechecked before execution"
                        ),
                    },
                    ensure_ascii=True,
                )
            )
    except Exception as exc:
        safe_echo(f"plan validation failed: {exc}", err=True, quiet=quiet)
        raise typer.Exit(code=1) from exc


@app.command("export-pkl")
def export_pickle_command(
    package_path: Path,
    output: Path = typer.Option(..., "--output"),  # noqa: B008
    overwrite: bool = typer.Option(False, "--overwrite"),
) -> None:
    """Explicitly export a trusted compatible canonical package as a .pkl."""
    from glassbox.artifacts.pickle_export import export_package_pickle

    try:
        artifact, sidecar = export_package_pickle(
            package_path, output, overwrite=overwrite
        )
    except Exception as exc:
        safe_echo(f"glassbox export-pkl failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    safe_echo(
        json.dumps(
            {"artifact": str(artifact), "sidecar": str(sidecar), "status": "exported"},
            sort_keys=True,
        )
    )


@app.command("verify-pkl")
def verify_pickle_command(pickle_path: Path) -> None:
    """Verify pickle bytes and export metadata without deserializing them."""
    from glassbox.artifacts.pickle_export import verify_pickle_export

    failures = verify_pickle_export(pickle_path)
    safe_echo(
        json.dumps(
            {
                "artifact": pickle_path.name,
                "status": "failed" if failures else "integrity_verified",
                "failures": failures,
                "deserialized": False,
                "trusted": False,
            },
            sort_keys=True,
        )
    )
    if failures:
        raise typer.Exit(code=2)


@app.command("plan-approve")
@_coordinate_cli("plan-approve")
def plan_approve_command(
    plan_file: Path,
    actor: Literal["user"] = typer.Option("user", "--actor"),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Approve a validated executable plan by its canonical hash."""
    try:
        plan = load_plan(plan_file)
        if plan.approval.status != "pending":
            raise InvalidConfigError("only a pending plan can be approved")
        settings = Settings()
        with open_metadata_store_for_home(settings.home) as metadata:
            _validate_registered_plan(plan, metadata)
            approved = approve_plan(plan, actor=actor)
            entry = _record_plan_decision(
                metadata,
                plan,
                stage="plan_approval",
                subject=plan.dataset.fingerprint,
                decision="approved=canonical_plan_hash",
                reason="User approved the displayed executable plan identity",
                evidence={
                    "plan_identity": plan_identity(approved),
                    "approval_identity": approved.approval.approval_identity,
                    "dataset_fingerprint": plan.dataset.fingerprint,
                },
                actor=actor,
            )
        approved = approved.model_copy(
            update={
                "approval": approved.approval.model_copy(
                    update={"ledger_run_id": entry.run_id, "ledger_sequence": entry.seq}
                )
            }
        )
        _replace_plan_file(approved, plan_file)
        if not quiet:
            safe_echo(
                json.dumps(
                    {
                        "approval_status": approved.approval.status,
                        "plan_identity": plan_identity(approved),
                        "approval_identity": approved.approval.approval_identity,
                        "approval_is_integrity_binding_not_authentication": True,
                    },
                    ensure_ascii=True,
                )
            )
    except Exception as exc:
        safe_echo(f"plan approval failed: {exc}", err=True, quiet=quiet)
        raise typer.Exit(code=1) from exc


@app.command("plan-override")
@_coordinate_cli("plan-override")
def plan_override_command(
    plan_file: Path,
    field: str = typer.Option(..., "--field"),
    value: str = typer.Option(..., "--value"),
    reason: str = typer.Option(..., "--reason"),
    actor: Literal["user"] = typer.Option("user", "--actor"),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Apply one typed JSON-valued override and invalidate prior approval."""
    try:
        plan = load_plan(plan_file)
        try:
            new_value = json.loads(
                value,
                parse_constant=lambda token: (_ for _ in ()).throw(ValueError(token)),
            )
        except (ValueError, json.JSONDecodeError) as exc:
            raise InvalidConfigError("--value must be finite JSON") from exc
        updated = apply_plan_override(
            plan, field=field, new_value=new_value, reason=reason, actor=actor
        )
        previous_records = {item.field: item for item in plan.overrides}
        updated_records = {item.field: item for item in updated.overrides}
        override_events: list[tuple[str, Any, Any]] = []
        for override_field, item in updated_records.items():
            previous_item = previous_records.get(override_field)
            if previous_item is None:
                override_events.append(
                    (override_field, item.previous_value, item.new_value)
                )
            elif previous_item.new_value != item.new_value:
                override_events.append(
                    (override_field, previous_item.new_value, item.new_value)
                )
        for override_field, item in previous_records.items():
            if override_field not in updated_records:
                override_events.append(
                    (override_field, item.new_value, item.previous_value)
                )
        if not override_events:
            raise InvalidConfigError("override does not change the plan")
        settings = Settings()
        ledger_entries: dict[str, Any] = {}
        with open_metadata_store_for_home(settings.home) as metadata:
            _validate_registered_plan(updated, metadata)
            for override_field, previous_value, replacement_value in override_events:
                ledger_entries[override_field] = _record_plan_decision(
                    metadata,
                    updated,
                    stage="plan_override",
                    subject=override_field,
                    decision="user_override_applied",
                    reason=reason,
                    evidence={
                        "previous_value": previous_value,
                        "new_value": replacement_value,
                        "approval_invalidated": plan.approval.status == "approved",
                    },
                    actor=actor,
                )
        updated = updated.model_copy(
            update={
                "overrides": [
                    item.model_copy(
                        update={
                            "ledger_run_id": ledger_entries[item.field].run_id,
                            "ledger_sequence": ledger_entries[item.field].seq,
                        }
                    )
                    if item.field in ledger_entries
                    else item
                    for item in updated.overrides
                ]
            }
        )
        _replace_plan_file(updated, plan_file)
        if not quiet:
            safe_echo(
                json.dumps(
                    {
                        "field": field,
                        "plan_identity": plan_identity(updated),
                        "approval_status": updated.approval.status,
                        "ledger_run_id": next(iter(ledger_entries.values())).run_id,
                        "ledger_sequence": next(iter(ledger_entries.values())).seq,
                    },
                    ensure_ascii=True,
                )
            )
    except Exception as exc:
        safe_echo(f"plan override failed: {exc}", err=True, quiet=quiet)
        raise typer.Exit(code=1) from exc


@app.command("report")
def report_command(
    evidence_path: Path | None = typer.Option(None, "--evidence"),  # noqa: B008
    experiment_id: str | None = typer.Option(None, "--experiment"),  # noqa: B008
    output: Path = typer.Option(..., "--output"),  # noqa: B008
    utility_comparison: Path | None = typer.Option(None, "--utility-comparison"),  # noqa: B008
    feature_export: Path | None = typer.Option(None, "--feature-export"),  # noqa: B008
    force: bool = typer.Option(False, "--force"),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Render a standalone report from saved EDA evidence or experiment records."""
    if (evidence_path is None) == (experiment_id is None):
        raise typer.BadParameter("provide exactly one of --evidence or --experiment")
    destination = output.expanduser().resolve()
    if destination.exists() and not force:
        raise typer.BadParameter("output exists; pass --force to overwrite")
    if evidence_path is not None:
        evidence = load_evidence(evidence_path)
    else:
        assert experiment_id is not None
        settings = Settings()
        with open_metadata_store_for_home(settings.home) as metadata:
            experiment = metadata.get_experiment(experiment_id)
            if experiment is None:
                raise typer.BadParameter(f"unknown experiment {experiment_id!r}")
            run_id = str(experiment["run_id"])
            experiment_json = json.loads(json.dumps(experiment, default=str))
            ledger_entries = [
                entry.model_dump(mode="json")
                for entry in Ledger(metadata.ledger_store_for(run_id), run_id).query(
                    include_superseded=True
                )
            ]
            records = metadata.list_runs(experiment_id)
            runs: list[dict[str, Any]] = []
            for record in records:
                parsed = dict(record)
                parsed["validation_metrics"] = json.loads(
                    str(record.get("metrics_json", "{}"))
                )
                runs.append(json.loads(json.dumps(parsed, default=str)))
            package_dir = (
                settings.home / "experiments" / experiment_id / "package"
            ).resolve()
            experiment_root = (settings.home / "experiments").resolve()
            if not package_dir.is_relative_to(experiment_root):
                raise typer.BadParameter("experiment package path is invalid")
            if package_dir.is_dir():
                loaded = load_evidence(package_dir)
                package_manifest_status = "package present; not verified"
                try:
                    from glassbox.artifacts.package import verify_manifest

                    manifest_errors = verify_manifest(package_dir)
                    package_manifest_status = (
                        "verified"
                        if not manifest_errors
                        else "failed: " + ", ".join(manifest_errors)
                    )
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    package_manifest_status = (
                        f"verification failed: {type(exc).__name__}: {exc}"
                    )
                payload = {
                    **loaded.payload,
                    "experiment": {
                        **loaded.payload.get("experiment", {}),
                        **experiment_json,
                    },
                    "runs": runs,
                    "ledger": ledger_entries,
                }
                evidence = evidence_from_payload(
                    payload,
                    kind="experiment",
                    manifest_status=package_manifest_status,
                )
            else:
                dataset_version = next(
                    (
                        row
                        for row in metadata.list_datasets()
                        if row.get("id") == experiment.get("dataset_version_id")
                    ),
                    None,
                )
                config_json = json.loads(str(experiment.get("config_json", "{}")))
                evidence = evidence_from_payload(
                    {
                        "experiment": experiment_json,
                        "dataset": {
                            "dataset_hash": (dataset_version or {}).get("dataset_hash"),
                            "rows": (dataset_version or {}).get("rows"),
                            "columns": (dataset_version or {}).get("columns"),
                        },
                        "config": config_json,
                        "runs": runs,
                        "ledger": ledger_entries,
                    },
                    kind="experiment",
                    manifest_status="package unavailable; using persisted metadata",
                )
    if utility_comparison is not None or feature_export is not None:
        attached = dict(evidence.payload)
        from glassbox.artifacts.feature_export import verify_export
        from glassbox.experiments.feature_utility import verify_utility_comparison

        expected_fingerprint = (
            (
                attached.get("dataset", {}).get("dataset_hash")
                if isinstance(attached.get("dataset"), dict)
                else None
            )
            or attached.get("dataset_hash")
            or attached.get("config", {}).get("dataset_hash")
        )
        if utility_comparison is not None:
            utility_path = utility_comparison.expanduser().resolve()
            errors = verify_utility_comparison(utility_path)
            if errors:
                raise typer.BadParameter(
                    "utility comparison integrity failed: " + ", ".join(errors)
                )
            utility_payload = json.loads(utility_path.read_text(encoding="utf-8"))
            if utility_payload.get("dataset_fingerprint") != expected_fingerprint:
                raise typer.BadParameter(
                    "utility comparison dataset fingerprint does not match report"
                )
            attached["feature_utility_comparison"] = utility_payload
        if feature_export is not None:
            export_path = feature_export.expanduser().resolve()
            errors = verify_export(export_path)
            if errors:
                raise typer.BadParameter(
                    "feature export integrity failed: " + ", ".join(errors)
                )
            export_manifest = export_path / "export-manifest.json"
            export_payload = json.loads(export_manifest.read_text(encoding="utf-8"))
            if export_payload.get("dataset_fingerprint") != expected_fingerprint:
                raise typer.BadParameter(
                    "feature export dataset fingerprint does not match report"
                )
            attached["feature_export"] = export_payload
        evidence = evidence_from_payload(
            attached,
            kind=evidence.kind,
            manifest_status=evidence.manifest_status,
        )
    rendered = render_report(evidence)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(rendered, encoding="utf-8", newline="\n")
    if not quiet:
        digest = hashlib.sha256(rendered.encode("utf-8")).hexdigest()
        safe_echo(
            json.dumps(
                {
                    "output": str(destination),
                    "kind": evidence.kind,
                    "evidence_sha256": evidence.source_identity,
                    "report_sha256": digest,
                    "bytes": len(rendered.encode("utf-8")),
                    "manifest_status": evidence.manifest_status,
                },
                ensure_ascii=True,
            )
        )


@app.command()
@_coordinate_cli("derive")
def derive(
    dataset_prefix: str,
    where: list[str] | None = typer.Option(None, "--where"),  # noqa: B008
    keep_columns: str | None = typer.Option(None, "--keep-columns"),
    drop_columns: str | None = typer.Option(None, "--drop-columns"),
    drop_pattern: list[str] | None = typer.Option(None, "--drop-pattern"),  # noqa: B008
    protect_column: list[str] | None = typer.Option(None, "--protect-column"),  # noqa: B008
    name: str | None = typer.Option(None, "--name"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    output_format: str = typer.Option("text", "--format"),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Create and register a filtered, projected Parquet dataset."""
    if output_format not in {"text", "json"}:
        raise typer.BadParameter("format must be text or json")
    settings = Settings()
    storage = LocalDatasetStorage(settings.home)
    budget = _ingest_budget(settings)
    filters: list[FilterSpec] = [parse_filter(item) for item in (where or [])]
    canonical = json.dumps(
        {
            "where": sorted(
                (item.model_dump(mode="json") for item in filters),
                key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False),
            ),
            "keep": keep_columns,
            "drop": drop_columns,
            "patterns": drop_pattern or [],
            "protect": protect_column or [],
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    metadata = open_metadata_store_for_home(settings.home)
    tmp_path: Path | None = None
    try:
        parents = metadata.find_versions_by_prefix(dataset_prefix.lower())
        if len(parents) != 1:
            raise typer.BadParameter("dataset prefix is unknown or ambiguous")
        parent = parents[0]
        parent_version_id = str(parent["id"])
        prior = metadata.find_derived_version(parent_version_id, canonical)
        if prior is not None:
            result = {
                "dataset_hash": prior["dataset_hash"],
                "rows": prior["rows"],
                "columns": prior["columns"],
                "already_registered": True,
            }
            if not quiet:
                safe_echo(json.dumps(result, ensure_ascii=True))
            return
        parent_hash = str(parent["dataset_hash"])
        source = storage.dataset_path(parent_hash) / "data.parquet"
        with DuckDBEngine(budget, settings.home / "tmp", settings=settings) as engine:
            schema = engine.schema(DatasetRef(path=source))
            names = [column for column, _ in schema]
            missing = {flt.column for flt in filters} - set(names)
            if missing:
                raise typer.BadParameter(f"Unknown filter column: {sorted(missing)[0]}")
            selected_unknown = {
                item.strip() for item in (keep_columns or "").split(",") if item.strip()
            } - set(names)
            if selected_unknown:
                raise typer.BadParameter(
                    f"Unknown kept column: {sorted(selected_unknown)[0]}"
                )
            protected = set(protect_column or [])
            selected = (
                [item.strip() for item in keep_columns.split(",") if item.strip()]
                if keep_columns
                else list(names)
            )
            dropped = {
                item.strip() for item in (drop_columns or "").split(",") if item.strip()
            }
            expanded_patterns: dict[str, list[str]] = {}
            pattern_warnings: list[str] = []
            for pattern in drop_pattern or []:
                matched = [
                    column for column in names if fnmatch.fnmatchcase(column, pattern)
                ]
                expanded_patterns[pattern] = matched
                if not matched:
                    pattern_warnings.append(
                        f"Drop pattern {pattern!r} matched no columns"
                    )
                dropped.update(matched)
            protected_dropped = protected & (dropped | (set(names) - set(selected)))
            if protected_dropped:
                raise typer.BadParameter(
                    f"Protected column cannot be dropped: "
                    f"{sorted(protected_dropped)[0]}"
                )
            selected = [column for column in selected if column not in dropped]
            if not selected:
                raise typer.BadParameter("Derivation cannot drop every column")
            where_sql, filter_values = compile_filters(filters)
            schema_types = dict(schema)
            for item in filters:
                dtype = schema_types[item.column].upper()
                is_text = dtype.startswith(("VARCHAR", "CHAR", "TEXT", "STRING"))
                is_numeric = any(
                    token in dtype
                    for token in ("INT", "FLOAT", "DOUBLE", "REAL", "DECIMAL")
                )
                incompatible = (
                    is_text and any(not isinstance(v, str) for v in item.values)
                ) or (is_numeric and any(isinstance(v, str) for v in item.values))
                if incompatible:
                    raise InvalidConfigError(
                        f"Filter values are incompatible with {item.column!r} ({dtype})"
                    )
            projection = ", ".join(quote_identifier(column) for column in selected)
            connection = engine.connection
            count_sql = f"SELECT COUNT(*) FROM read_parquet(?) WHERE {where_sql}"
            before_row = connection.execute(
                "SELECT COUNT(*) FROM read_parquet(?)", [str(source)]
            ).fetchone()
            after_row = connection.execute(
                count_sql, [str(source), *filter_values]
            ).fetchone()
            assert before_row is not None and after_row is not None
            before = int(before_row[0])
            after = int(after_row[0])
            result = {
                "rows_before": before,
                "rows_after": after,
                "columns": len(selected),
                "columns_dropped": sorted(set(names) - set(selected)),
                "filters": [item.model_dump(mode="json") for item in filters],
                "dry_run": dry_run,
            }
            if dry_run:
                if not quiet:
                    safe_echo(
                        json.dumps(result, ensure_ascii=True)
                        if output_format == "json"
                        else str(result)
                    )
                return
            settings.home.joinpath("tmp").mkdir(parents=True, exist_ok=True)
            handle, tmp_name = tempfile.mkstemp(
                suffix=".parquet", dir=settings.home / "tmp"
            )
            import os

            os.close(handle)
            Path(tmp_name).unlink(missing_ok=True)
            tmp_path = Path(tmp_name)
            copy_sql = (
                f"COPY (SELECT {projection} FROM read_parquet(?) WHERE {where_sql}) "
                "TO "
                + "'"
                + tmp_name.replace("'", "''")
                + "' (FORMAT PARQUET, COMPRESSION ZSTD)"
            )
            connection.execute(copy_sql, [str(source), *filter_values])
        report = ingest_dataset(tmp_path, storage, settings, budget)
        registration = register_ingested_dataset(
            metadata,
            report,
            storage_uri=str(storage.dataset_path(report.dataset_hash)),
            parent_version_id=parent_version_id,
            derivation_json=canonical,
        )
        result.update(
            {
                "dataset_hash": report.dataset_hash,
                "dataset_id": report.dataset_id,
                "run_id": registration.run_id,
                "already_registered": registration.already_registered,
                "name": name,
            }
        )
        derive_run_id = metadata.create_run(
            kind="derive",
            dataset_version_id=registration.dataset_version_id,
            code_version=__version__,
        )
        derivation_drafts: list[LedgerDraft] = [
            {
                "stage": "derivation",
                "subject": "filter_spec",
                "decision": "filters_applied",
                "reasons": ["Applied the normalized typed filter specification"],
                "evidence": {
                    "filters": [item.model_dump(mode="json") for item in filters],
                    "rows_before": before,
                    "rows_after": after,
                },
                "confidence": 1.0,
                "overridable": False,
            },
            {
                "stage": "derivation",
                "subject": "columns_dropped",
                "decision": f"dropped={len(set(names) - set(selected))}",
                "reasons": ["Applied explicit names and drop patterns"],
                "evidence": {
                    "first_20": sorted(set(names) - set(selected))[:20],
                    "total": len(set(names) - set(selected)),
                    "patterns_expanded": expanded_patterns,
                },
                "confidence": 1.0,
            },
        ]
        for warning in pattern_warnings:
            derivation_drafts.append(
                {
                    "stage": "derivation",
                    "subject": "drop_pattern",
                    "decision": "warning=no_match",
                    "reasons": [warning],
                    "evidence": {"patterns": drop_pattern or []},
                    "confidence": 1.0,
                }
            )
        Ledger(metadata.ledger_store_for(derive_run_id), derive_run_id).record_many(
            derivation_drafts
        )
        metadata.finish_run(derive_run_id, "succeeded")
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        metadata.close()
    if not quiet:
        safe_echo(
            json.dumps(result, ensure_ascii=True)
            if output_format == "json"
            else str(result)
        )


@app.command("run")
@_coordinate_cli("run")
def run_command(
    path_or_prefix: str | None = typer.Argument(None),
    target: str | None = typer.Option(None, "--target"),
    plan_file: Path | None = typer.Option(None, "--plan"),  # noqa: B008
    exclude: list[str] | None = typer.Option(None, "--exclude"),  # noqa: B008
    exclude_pattern: list[str] | None = typer.Option(None, "--exclude-pattern"),  # noqa: B008
    exclude_file: Path | None = typer.Option(None, "--exclude-file"),  # noqa: B008
    include: list[str] | None = typer.Option(None, "--include"),  # noqa: B008
    models: str | None = typer.Option(None, "--models"),
    search_strategy: str | None = typer.Option(None, "--search-strategy"),
    initial_fraction: float | None = typer.Option(None, "--initial-fraction"),
    reduction_factor: int | None = typer.Option(None, "--reduction-factor"),
    max_search_rounds: int | None = typer.Option(None, "--max-search-rounds"),
    max_candidates: int | None = typer.Option(None, "--max-candidates"),
    bootstrap_repetitions: int | None = typer.Option(None, "--bootstrap-repetitions"),
    confidence_level: float | None = typer.Option(None, "--confidence-level"),
    memory_gb: float | None = typer.Option(None, "--memory-gb"),
    threads: int | None = typer.Option(None, "--threads"),
    time_minutes: float | None = typer.Option(None, "--time-minutes"),
    seed: int | None = typer.Option(None, "--seed"),
    split_strategy: str | None = typer.Option(None, "--split-strategy"),
    timestamp_column: str | None = typer.Option(None, "--timestamp-column"),
    temporal_gap_seconds: float | None = typer.Option(None, "--temporal-gap-seconds"),
    group_column: str | None = typer.Option(None, "--group-column"),
    out: Path | None = typer.Option(None, "--out"),  # noqa: B008
    yes: bool = typer.Option(False, "--yes"),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Train through the legacy path or a validated approved plan."""
    from glassbox.experiments.run_experiment import run_experiment
    from glassbox.modeling.search import SearchSpec
    from glassbox.orchestration.runner import run_subprocess

    settings = Settings()
    approved_plan = None
    approved_parameter_space: Literal["sgd_v1", "lightgbm_v1", "xgboost_v1"] | None = (
        None
    )
    approved_tie_break: Literal["candidate_id_lexicographic"] | None = None
    if plan_file is not None:
        if path_or_prefix is not None:
            raise typer.BadParameter("omit the dataset argument when using --plan")
        if (
            any(
                value is not None
                for value in (
                    target,
                    exclude,
                    exclude_pattern,
                    exclude_file,
                    include,
                    models,
                    search_strategy,
                    initial_fraction,
                    reduction_factor,
                    max_search_rounds,
                    max_candidates,
                    bootstrap_repetitions,
                    confidence_level,
                    memory_gb,
                    threads,
                    time_minutes,
                    seed,
                    split_strategy,
                    timestamp_column,
                    group_column,
                )
            )
            or temporal_gap_seconds is not None
        ):
            raise typer.BadParameter(
                "--plan supplies all execution settings; remove conflicting run options"
            )
        try:
            approved_plan = load_plan(plan_file)
            validate_approved_plan(approved_plan)
            with open_metadata_store_for_home(settings.home) as metadata:
                _validate_registered_plan(approved_plan, metadata)
            first_config = next(iter(approved_plan.configurations.values()))
            approved_parameter_space = first_config.search.out_of_core_parameter_space
            approved_tie_break = first_config.search.tie_break_policy
            target = first_config.problem.target
            path_or_prefix = approved_plan.dataset.reference
            models = ",".join(approved_plan.configurations)
            memory_gb = first_config.budget.memory_gb
            threads = first_config.budget.threads
            time_minutes = first_config.budget.time_minutes
            seed = first_config.seed
            search_strategy = first_config.search.strategy
            initial_fraction = first_config.search.initial_fraction
            reduction_factor = first_config.search.reduction_factor
            max_search_rounds = first_config.search.max_rounds
            max_candidates = first_config.search.max_candidates
            bootstrap_repetitions = first_config.search.bootstrap_repetitions
            confidence_level = first_config.search.confidence_level
            split_strategy = first_config.split.strategy
            timestamp_column = first_config.split.timestamp_column
            temporal_gap_seconds = first_config.split.temporal_gap_seconds
            group_column = first_config.split.group_column
        except Exception as exc:
            safe_echo(f"approved plan rejected before training: {exc}", err=True)
            raise typer.Exit(code=1) from exc
    elif path_or_prefix is None or target is None:
        raise typer.BadParameter("legacy run requires DATASET and --target")
    if not yes and not typer.confirm("Start Glassbox experiment?"):
        raise typer.Exit(code=1)
    if not quiet:
        safe_echo("stage start: run", err=True)
    try:
        assert target is not None and path_or_prefix is not None
        budget = ResourceBudget(
            memory_gb=memory_gb if memory_gb is not None else settings.memory_gb,
            threads=threads if threads is not None else settings.threads,
            time_minutes=time_minutes
            if time_minutes is not None
            else settings.time_minutes,
        )
        with open_metadata_store_for_home(settings.home) as metadata:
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
                models=[
                    name.strip()
                    for name in (models or "dummy,logistic,lightgbm").split(",")
                    if name.strip()
                ],
                split_spec=SplitSpec(
                    strategy=split_strategy or "stratified",
                    seed=seed if seed is not None else 42,
                    timestamp_column=timestamp_column,
                    temporal_gap_seconds=(
                        temporal_gap_seconds
                        if temporal_gap_seconds is not None
                        else 0.0
                    ),
                    group_column=group_column,
                ),
                excludes=exclude,
                exclude_patterns=exclude_pattern,
                exclude_file=exclude_file,
                includes=include,
                seed=seed if seed is not None else 42,
                search_spec=SearchSpec(
                    strategy=cast(
                        Literal["existing", "successive_halving"],
                        search_strategy or "existing",
                    ),
                    initial_fraction=initial_fraction
                    if initial_fraction is not None
                    else 0.05,
                    reduction_factor=reduction_factor
                    if reduction_factor is not None
                    else 4,
                    max_rounds=max_search_rounds
                    if max_search_rounds is not None
                    else 3,
                    max_candidates=max_candidates if max_candidates is not None else 4,
                    bootstrap_repetitions=bootstrap_repetitions
                    if bootstrap_repetitions is not None
                    else 0,
                    confidence_level=confidence_level
                    if confidence_level is not None
                    else 0.95,
                    seed=seed if seed is not None else 42,
                    out_of_core_parameter_space=approved_parameter_space,
                    tie_break_policy=approved_tie_break,
                ),
                out=out,
                approved_plan=approved_plan,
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
        safe_echo(
            "Leakage screening is available separately via glassbox eda "
            "--analyzers leakage; findings never auto-exclude features."
        )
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
    from glassbox.artifacts.package import verify_manifest

    manifest_failures = verify_manifest(package_dir)
    if manifest_failures:
        safe_echo(
            "Package manifest verification failed: "
            + ", ".join(manifest_failures[:20]),
            err=True,
            quiet=quiet,
        )
        raise typer.Exit(code=2)
    model_file = package_dir / "model" / "model.joblib"
    package_config_path = package_dir / "config" / "config.json"
    if package_config_path.is_file():
        package_model = json.loads(package_config_path.read_text(encoding="utf-8")).get(
            "model", {}
        )
        package_model_name = package_model.get("name")
        params = package_model.get("params", {})
        plugin_binding = (
            params.get("__glassbox_plugin__") if isinstance(params, dict) else None
        )
        if plugin_binding is not None:
            try:
                from glassbox.plugins.runtime import validate_binding

                validate_binding(plugin_binding)
            except Exception as exc:
                safe_echo(
                    f"Required trainer plugin is unavailable or changed: {exc}",
                    err=True,
                    quiet=quiet,
                )
                raise typer.Exit(code=2) from exc
        if package_model_name == "xgboost":
            model_file = package_dir / "model" / "model.ubj"
    try:
        run_subprocess(
            [
                sys.executable,
                "-B",
                str(script),
                "--input",
                str(input_file),
                "--model",
                str(model_file),
                "--output",
                str(output_file),
            ],
            cwd=package_dir,
            env={"PYTHONDONTWRITEBYTECODE": "1"},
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
@_coordinate_cli("ingest")
def ingest(
    path: Path,
    footer: str = typer.Option("auto", "--footer"),
    null_token: list[str] | None = typer.Option(None, "--null-token"),  # noqa: B008
    no_default_null_tokens: bool = typer.Option(False, "--no-default-null-tokens"),
    lenient: bool = typer.Option(False, "--lenient"),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Validate and register a CSV or Parquet dataset."""
    if footer not in {"auto", "trailing", "off"}:
        raise typer.BadParameter("footer must be auto, trailing, or off")
    settings = Settings()
    budget = ResourceBudget(
        memory_gb=settings.memory_gb,
        threads=settings.threads,
        time_minutes=settings.time_minutes,
    )
    if not quiet:
        safe_echo("stage start: ingest", err=True)
    try:
        with open_metadata_store_for_home(settings.home) as metadata:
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


@data_app.command("shard")
@_coordinate_cli("shard")
def shard_dataset(
    dataset_prefix: str,
    output_dir: Path = typer.Option(..., "--output"),  # noqa: B008
    rows_per_shard: int = typer.Option(100_000, "--rows-per-shard", min=1),
    batch_rows: int = typer.Option(8_192, "--batch-rows", min=1),
    max_batch_mb: int = typer.Option(64, "--max-batch-mb", min=1),
    memory_gb: float | None = typer.Option(None, "--memory-gb", min=2),
    threads: int | None = typer.Option(None, "--threads", min=1),
    time_minutes: float | None = typer.Option(None, "--time-minutes", min=0.1),
) -> None:
    """Shard the complete registered dataset without inventing a split."""
    if len(dataset_prefix) < 8 or not re.fullmatch(r"[0-9a-fA-F]+", dataset_prefix):
        raise typer.BadParameter(
            "dataset prefix must contain at least 8 hex characters"
        )
    settings = Settings()
    budget = ResourceBudget(
        memory_gb=settings.memory_gb if memory_gb is None else memory_gb,
        threads=settings.threads if threads is None else threads,
        time_minutes=settings.time_minutes if time_minutes is None else time_minutes,
    )
    with open_metadata_store_for_home(settings.home) as metadata:
        versions = metadata.find_versions_by_prefix(dataset_prefix.lower())
        if len(versions) != 1:
            raise typer.BadParameter("dataset prefix is unknown or ambiguous")
        version = versions[0]
    fingerprint = str(version["dataset_hash"])
    schema_fingerprint = str(version["schema_hash"])
    registered_path = (
        LocalDatasetStorage(settings.home).dataset_path(fingerprint) / "data.parquet"
    )
    from glassbox.ingest.hashing import parquet_schema, schema_hash

    if schema_hash(parquet_schema(registered_path)) != schema_fingerprint:
        raise typer.BadParameter(
            "registered dataset schema fingerprint is inconsistent"
        )
    split_identity = f"all:{fingerprint}"
    partition_identity = hashlib.sha256(
        json.dumps(
            [fingerprint, schema_fingerprint, split_identity, "all"],
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    try:
        manifest = write_parquet_shards(
            DatasetRef(path=registered_path),
            output_dir,
            dataset_fingerprint=fingerprint,
            split_identity=split_identity,
            partition_role="all",
            partition_identity=partition_identity,
            budget=budget,
            rows_per_shard=rows_per_shard,
            batch_rows=batch_rows,
            max_batch_bytes=max_batch_mb * 1024**2,
        )
    except Exception as exc:
        safe_echo(f"glassbox data shard failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    safe_echo(
        json.dumps(
            {
                "dataset_fingerprint": manifest.dataset_fingerprint,
                "split_identity": manifest.split_identity,
                "partition_role": manifest.partition_role,
                "partition_identity": manifest.partition_identity,
                "row_count": manifest.row_count,
                "shard_count": len(manifest.shards),
                "total_bytes": sum(shard.size_bytes for shard in manifest.shards),
                "manifest_identity": manifest.integrity_sha256,
                "verified": True,
            },
            sort_keys=True,
        )
    )


@data_app.command("verify-shards")
def verify_shards(
    shard_dir: Path,
    dataset_fingerprint: str | None = typer.Option(None, "--dataset-fingerprint"),
    split_identity: str | None = typer.Option(None, "--split-identity"),
) -> None:
    """Verify a shard manifest and every referenced Parquet file."""
    try:
        manifest = verify_shard_collection(
            shard_dir,
            expected_dataset_fingerprint=dataset_fingerprint,
            expected_split_identity=split_identity,
        )
    except Exception as exc:
        safe_echo(f"glassbox data verify-shards failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    safe_echo(
        json.dumps(
            {
                "dataset_fingerprint": manifest.dataset_fingerprint,
                "split_identity": manifest.split_identity,
                "partition_role": manifest.partition_role,
                "partition_identity": manifest.partition_identity,
                "row_count": manifest.row_count,
                "shard_count": len(manifest.shards),
                "total_bytes": sum(shard.size_bytes for shard in manifest.shards),
                "manifest_identity": manifest.integrity_sha256,
                "verified": True,
            },
            sort_keys=True,
        )
    )


@app.command()
@_coordinate_cli("profile")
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
    with open_metadata_store_for_home(settings.home) as metadata:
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
        profile_stage_timings: dict[str, StageTiming] = {}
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
                with measure_stage(profile_stage_timings, "classification"):
                    classifications = classify_columns(
                        result,
                        ClassifierConfig(),
                        target=target,
                        engine=engine,
                        dataset_ref=dataset,
                        storage=storage,
                        timings=profile_stage_timings,
                    )
                with measure_stage(
                    profile_stage_timings, "classification_ledger_writing"
                ):
                    result = write_classification_ledger(
                        ledger,
                        result,
                        classifications,
                        engine,
                        dataset,
                        storage=storage,
                        timings=profile_stage_timings,
                    )
                result = result.model_copy(
                    update={"timings": {**result.timings, **profile_stage_timings}}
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
            document = {
                "dataset_hash": identity,
                "run_id": run_id,
                "profile": result.model_dump(mode="json"),
                "classifications": [
                    item.model_dump(mode="json") for item in classifications
                ],
            }
            with measure_stage(profile_stage_timings, "rendering"):
                json.dumps(document, ensure_ascii=True)
            document["stage_timings"] = {
                name: timing.model_dump(mode="json")
                for name, timing in {**result.timings, **profile_stage_timings}.items()
            }
            safe_echo(json.dumps(document, ensure_ascii=True))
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
    profiles = {item.name: item for item in result.column_profiles}
    if not quiet:
        safe_echo(
            f"Dataset {identity[:12]}: {result.rows} rows, {result.columns} columns"
        )
        target_profile = profiles.get(target) if target is not None else None
        if target_profile is not None:
            safe_echo(
                f"Target {target}: null_count={target_profile.null_count or 0}, "
                f"null_pct={_format_null_share(target_profile.null_pct)}"
            )
        safe_echo(
            "Roles: "
            + ", ".join(f"{role}={count}" for role, count in sorted(roles.items()))
        )
        safe_echo("Name | Dtype | Role | Confidence | Null % | Distinct | Flags")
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
                f"{item.confidence:.2f} | {_format_null_share(column.null_pct)} | "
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
@_coordinate_cli("plan")
def plan(
    dataset_prefix: str,
    target: str = typer.Option(..., "--target"),
    family: ModelFamily | None = typer.Option(None, "--family"),  # noqa: B008
    preset: str | None = typer.Option(None, "--preset"),
    model_name: str | None = typer.Option(None, "--model"),
    out_of_core: bool = typer.Option(False, "--out-of-core"),
    training_mode: Literal["auto", "in_memory", "out_of_core"] | None = typer.Option(
        None, "--training-mode"
    ),
    output_format: str = typer.Option("text", "--format"),
    memory_gb: float | None = typer.Option(None, "--memory-gb"),
    threads: int | None = typer.Option(None, "--threads"),
    time_minutes: float | None = typer.Option(None, "--time-minutes"),
    split_strategy: str = typer.Option("stratified", "--split-strategy"),
    timestamp_column: str | None = typer.Option(None, "--timestamp-column"),
    temporal_gap_seconds: float = typer.Option(0.0, "--temporal-gap-seconds"),
    group_column: str | None = typer.Option(None, "--group-column"),
    exclude: list[str] | None = typer.Option(None, "--exclude"),  # noqa: B008
    exclude_pattern: list[str] | None = typer.Option(None, "--exclude-pattern"),  # noqa: B008
    exclude_file: Path | None = typer.Option(None, "--exclude-file"),  # noqa: B008
    explain_memory: bool = typer.Option(False, "--explain-memory"),
    include: list[str] | None = typer.Option(None, "--include"),  # noqa: B008
    seed: int | None = typer.Option(None, "--seed"),
    output_yaml: Path | None = typer.Option(None, "--output-yaml"),  # noqa: B008
    search: bool | None = typer.Option(None, "--search/--no-search"),
    search_max_candidates: int | None = typer.Option(None, "--search-max-candidates"),
    search_max_rounds: int | None = typer.Option(None, "--search-max-rounds"),
    search_initial_fraction: float | None = typer.Option(
        None, "--search-initial-fraction"
    ),
    search_reduction_factor: int | None = typer.Option(
        None, "--search-reduction-factor"
    ),
    limit: int = typer.Option(40, "--limit", min=0),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Detect a problem and plan a portable preprocessing specification."""
    from glassbox.presets import resolve_experiment_preset

    preset_config = None
    preset_source = None
    if preset is not None:
        try:
            preset_config, preset_source = resolve_experiment_preset(preset)
        except ValueError as exc:
            raise typer.BadParameter(f"invalid experiment preset: {exc}") from exc
    explicit_overrides: dict[str, Any] = {}
    if preset_config is not None:
        if model_name is not None:
            explicit_overrides["model"] = model_name
        if family is not None:
            explicit_overrides["family"] = family
        if training_mode is not None:
            explicit_overrides["training_mode"] = training_mode
        if out_of_core:
            explicit_overrides["out_of_core"] = True
        if memory_gb is not None:
            explicit_overrides["resources.memory_gb"] = memory_gb
        if threads is not None:
            explicit_overrides["resources.threads"] = threads
        if time_minutes is not None:
            explicit_overrides["resources.time_minutes"] = time_minutes
        if seed is not None:
            explicit_overrides["seed"] = seed
        if search is not None:
            explicit_overrides["search.enabled"] = search
        if search_max_candidates is not None:
            explicit_overrides["search.max_candidates"] = search_max_candidates
        if search_max_rounds is not None:
            explicit_overrides["search.max_rounds"] = search_max_rounds
        if search_initial_fraction is not None:
            explicit_overrides["search.initial_fraction"] = search_initial_fraction
        if search_reduction_factor is not None:
            explicit_overrides["search.reduction_factor"] = search_reduction_factor
    model_name = model_name or (preset_config.model if preset_config else None)
    family = family or (preset_config.family if preset_config else "linear")
    seed = seed if seed is not None else (preset_config.seed if preset_config else 42)
    if training_mode is None and preset_config is not None:
        training_mode = preset_config.training_mode if model_name is not None else None
    search_config = preset_config.search if preset_config is not None else None
    search = (
        search
        if search is not None
        else search_config is not None and search_config.enabled
    )
    search_max_candidates = (
        search_max_candidates
        if search_max_candidates is not None
        else search_config.max_candidates
        if search_config is not None
        else 4
    )
    search_max_rounds = (
        search_max_rounds
        if search_max_rounds is not None
        else search_config.max_rounds
        if search_config is not None
        else 3
    )
    search_initial_fraction = (
        search_initial_fraction
        if search_initial_fraction is not None
        else search_config.initial_fraction
        if search_config is not None
        else 0.05
    )
    search_reduction_factor = (
        search_reduction_factor
        if search_reduction_factor is not None
        else search_config.reduction_factor
        if search_config is not None
        else 4
    )
    if not 1 <= search_max_candidates <= 4:
        raise typer.BadParameter("search max candidates must be in [1, 4]")
    if not 1 <= search_max_rounds <= 8:
        raise typer.BadParameter("search max rounds must be in [1, 8]")
    if not 0.001 <= search_initial_fraction <= 1:
        raise typer.BadParameter("search initial fraction must be in [0.001, 1]")
    if search_reduction_factor < 2:
        raise typer.BadParameter("search reduction factor must be at least 2")
    if preset_config is not None and preset_config.plugin_config and model_name is None:
        raise typer.BadParameter("preset plugin_config requires --model PLUGIN_ID")
    if (
        preset_config is not None
        and preset_config.plugin_config
        and model_name
        in {
            "dummy",
            "logistic",
            "lightgbm",
            "random_forest",
            "hist_gradient_boosting",
            "sgd_classifier",
            "sgd_regressor",
            "xgboost",
        }
    ):
        raise typer.BadParameter("preset plugin_config requires a trainer plugin")
    if (
        preset_config is not None
        and preset_config.model is not None
        and model_name is None
    ):
        raise typer.BadParameter("preset model selection could not be resolved")
    _validate_plan_mode_conflict(
        out_of_core=out_of_core,
        training_mode=training_mode,
    )
    if out_of_core and model_name not in {"lightgbm", "xgboost"}:
        raise typer.BadParameter(
            "--out-of-core requires --model lightgbm or --model xgboost"
        )
    if training_mode is not None and model_name is None:
        raise typer.BadParameter("--training-mode requires an explicit --model")
    if search and output_yaml is None:
        raise typer.BadParameter("--search requires --output-yaml for approval")
    if search and model_name not in {
        "sgd_classifier",
        "sgd_regressor",
        "lightgbm",
        "xgboost",
    }:
        raise typer.BadParameter(
            "--search supports only explicit SGD, LightGBM, or XGBoost models"
        )
    mode_request = training_mode or (
        "out_of_core"
        if out_of_core or model_name in {"sgd_classifier", "sgd_regressor"}
        else None
    )
    if output_format not in {"text", "json"}:
        raise typer.BadParameter("format must be text or json")
    if len(dataset_prefix) < 8 or re.fullmatch(r"[0-9a-fA-F]+", dataset_prefix) is None:
        raise typer.BadParameter(
            "dataset prefix must be at least 8 hexadecimal characters"
        )
    yaml_destination = (
        output_yaml.expanduser().resolve() if output_yaml is not None else None
    )
    if yaml_destination is not None and yaml_destination.exists():
        raise typer.BadParameter(
            "plan output exists; choose another path before planning"
        )
    started = time.perf_counter()
    if not quiet:
        safe_echo("stage start: plan", err=True)
    settings = Settings()
    storage = LocalDatasetStorage(settings.home)
    budget = ResourceBudget(
        memory_gb=memory_gb
        if memory_gb is not None
        else preset_config.resources.memory_gb
        if preset_config is not None
        else settings.memory_gb,
        threads=threads
        if threads is not None
        else preset_config.resources.threads
        if preset_config is not None
        else settings.threads,
        time_minutes=time_minutes
        if time_minutes is not None
        else preset_config.resources.time_minutes
        if preset_config is not None
        else settings.time_minutes,
    )
    with open_metadata_store_for_home(settings.home) as metadata:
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
                preset_provenance = (
                    preset_config.provenance(overrides=explicit_overrides)
                    if preset_config is not None
                    else None
                )
                if preset_config is not None:
                    assert preset_provenance is not None
                    ledger.record(
                        stage="experiment_preset",
                        subject=preset_config.preset_id,
                        decision="resolved experiment preset",
                        reasons=[
                            "Resolved the validated preset before planner defaults "
                            "and explicit CLI overrides"
                        ],
                        evidence={
                            "preset_id": preset_config.preset_id,
                            "schema_version": preset_config.schema_version,
                            "content_sha256": preset_config.content_sha256,
                            "preset_source": "built-in"
                            if preset_source is None
                            else "custom-file",
                            "explicit_overrides": explicit_overrides,
                            "resolved_values": preset_provenance["resolved_values"],
                        },
                        alternatives=["Use the default planner configuration"],
                        confidence=1.0,
                        overridable=False,
                    )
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
                    ledger,
                    profile_result,
                    classifications,
                    engine,
                    dataset_ref,
                    storage=storage,
                )
                expanded_excludes, exclusion_warnings = expand_exclusions(
                    [column.name for column in profile_result.column_profiles],
                    explicit=exclude,
                    patterns=exclude_pattern,
                    exclude_file=exclude_file,
                    target=target,
                )
                for warning in exclusion_warnings:
                    ledger.record(
                        stage="preprocessing",
                        subject="exclusion_pattern",
                        decision="warning=no_match",
                        reasons=[warning],
                        evidence={"patterns": exclude_pattern or []},
                    )
                target_counts_table = engine.aggregate(
                    dataset_ref,
                    [AggSpec(func="count", column=target, alias="count")],
                    group_by=[target],
                )
                target_counts = {
                    (None if row[target] is None else str(row[target])): int(
                        row["count"]
                    )
                    for row in target_counts_table.to_pylist()
                    if row[target] is None or str(row[target]).strip() != ""
                }
                problem = detect_problem(
                    profile_result,
                    classifications,
                    target,
                    ledger=ledger,
                    config=ProblemConfig(),
                    target_counts=target_counts,
                )
                if preset_config is not None and preset_config.primary_metric:
                    compatible_metrics = {
                        "binary_classification": {
                            "roc_auc",
                            "average_precision",
                            "log_loss",
                        },
                        "regression": {"rmse", "mae", "r2"},
                    }
                    if preset_config.primary_metric not in compatible_metrics.get(
                        problem.task, set()
                    ):
                        raise InvalidConfigError(
                            f"preset metric {preset_config.primary_metric!r} is "
                            f"incompatible with task {problem.task!r}"
                        )
                    problem = problem.model_copy(
                        update={
                            "primary_metric": preset_config.primary_metric,
                            "metric_direction": "minimize"
                            if preset_config.primary_metric
                            in {"log_loss", "rmse", "mae"}
                            else "maximize",
                        }
                    )
                    ledger.record(
                        stage="selection_metric",
                        subject=preset_config.primary_metric,
                        decision=f"primary_metric={preset_config.primary_metric}",
                        reasons=[
                            "Selected the task-compatible metric declared by the "
                            "validated experiment preset"
                        ],
                        evidence={
                            "task": problem.task,
                            "direction": problem.metric_direction,
                            "preset_id": preset_config.preset_id,
                        },
                        alternatives=["Use the detected default metric"],
                        confidence=1.0,
                        overridable=False,
                    )
                split_spec = SplitSpec(
                    strategy=split_strategy,
                    seed=seed,
                    timestamp_column=timestamp_column,
                    temporal_gap_seconds=temporal_gap_seconds,
                    group_column=group_column,
                )
                split_columns = [target]
                if timestamp_column:
                    split_columns.append(timestamp_column)
                if group_column:
                    split_columns.append(group_column)
                labels_table = engine.to_arrow(
                    dataset_ref, columns=list(dict.fromkeys(split_columns))
                ).to_pandas()
                label_series = labels_table[target]
                label_mask = label_series.notna()
                if label_series.dtype == object or str(label_series.dtype).startswith(
                    "string"
                ):
                    label_mask &= label_series.astype("string").str.strip().ne("")
                labels = label_series.loc[label_mask].to_numpy()
                timestamps = (
                    labels_table.loc[label_mask, timestamp_column].to_numpy()
                    if timestamp_column
                    else None
                )
                groups = (
                    labels_table.loc[label_mask, group_column].to_numpy()
                    if group_column
                    else None
                )
                split_resolution = resolve_split_strategy(
                    labels,
                    split_spec,
                    task=problem.task,
                    ledger=ledger,
                )
                split_result = make_split(
                    labels,
                    split_resolution.spec,
                    run_id=run_id,
                    timestamps=timestamps,
                    groups=groups,
                )
                preprocessing = plan_preprocessing(
                    profile_result,
                    classifications,
                    problem,
                    family,
                    preset_config.preprocessing.to_config()
                    if preset_config is not None
                    else PreprocessingConfig(
                        numeric_impute_strategy=(
                            "mean"
                            if model_name in {"sgd_classifier", "sgd_regressor"}
                            or out_of_core
                            or mode_request == "out_of_core"
                            else "median"
                        )
                    ),
                    overrides={
                        **{name: "exclude" for name in expanded_excludes},
                        **{name: "include" for name in (include or [])},
                    },
                    ledger=ledger,
                )
                mode_decision: TrainingModeDecision | None = None
                resolved_out_of_core = out_of_core or model_name in {
                    "sgd_classifier",
                    "sgd_regressor",
                }
                if mode_request is not None:
                    split_digest = hashlib.sha256(
                        json.dumps(
                            split_resolution.spec.model_dump(mode="json"),
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode("utf-8")
                    )
                    split_digest.update(split_result.train_indices.tobytes())
                    split_digest.update(split_result.valid_indices.tobytes())
                    host_snapshot = psutil.virtual_memory()
                    scratch_snapshot = shutil.disk_usage(settings.home)
                    mode_decision = plan_training_mode(
                        requested_mode=mode_request,
                        model_name=model_name or "",
                        dataset_identity=dataset_hash,
                        schema_identity=schema_hash,
                        split_identity=split_digest.hexdigest(),
                        profile=profile_result,
                        problem=problem,
                        preprocessing=preprocessing,
                        train_rows=len(split_result.train_indices),
                        validation_rows=len(split_result.valid_indices),
                        budget=budget,
                        planning_host_available_bytes=int(host_snapshot.available),
                        planning_scratch_available_bytes=int(scratch_snapshot.free),
                        plugin_id=(
                            model_name
                            if model_name is not None
                            and model_name
                            not in {
                                "dummy",
                                "logistic",
                                "lightgbm",
                                "random_forest",
                                "hist_gradient_boosting",
                                "sgd_classifier",
                                "sgd_regressor",
                                "xgboost",
                            }
                            else None
                        ),
                    )
                    resolved_out_of_core = mode_decision.resolved_mode == "OUT_OF_CORE"
                    if resolved_out_of_core:
                        preprocessing = preprocessing.model_copy(
                            update={
                                "numeric_impute_strategy": "mean",
                                "training_mode": "OUT_OF_CORE",
                                "nan_policy": "impute_and_indicate",
                            }
                        )
                    ledger.record(
                        stage="training_mode",
                        subject=model_name or "selected_model",
                        decision=(
                            f"requested={mode_decision.requested_mode}; "
                            f"resolved={mode_decision.resolved_mode}"
                        ),
                        reasons=[
                            mode_decision.reason,
                            *(
                                [
                                    "The resolved out-of-core configuration uses "
                                    "training-fitted mean imputation, as required "
                                    "by the approved streaming preprocessor"
                                ]
                                if resolved_out_of_core
                                else []
                            ),
                        ],
                        evidence=mode_decision.model_dump(mode="json"),
                        alternatives=mode_decision.rejected_alternatives,
                        confidence=0.8,
                        overridable=False,
                    )
                if model_name in {"sgd_classifier", "sgd_regressor"}:
                    if (
                        model_name == "sgd_classifier"
                        and problem.task != "binary_classification"
                    ):
                        raise InvalidConfigError(
                            "sgd_classifier requires a binary classification target"
                        )
                    if model_name == "sgd_regressor" and problem.task != "regression":
                        raise InvalidConfigError(
                            "sgd_regressor requires a regression target"
                        )
                    from glassbox.modeling.incremental_config import (
                        IncrementalTrainingConfig,
                    )

                    train_rows_used = len(split_result.train_indices)
                    features = max(1, len(preprocessing.included_columns))
                    batch_rows = IncrementalTrainingConfig().batch_rows
                    estimate = (
                        320 * 1024**2
                        + batch_rows * features * 16
                        + len(split_result.valid_indices) * 40
                    )
                    allowed = int(budget.memory_gb * 1024**3 * 0.7)
                    if estimate > allowed:
                        raise ResourceEstimateError(
                            f"out-of-core SGD estimate {estimate:,} bytes exceeds "
                            f"70% of the configured budget ({allowed:,})"
                        )
                    preprocessing = preprocessing.model_copy(
                        update={"training_mode": "OUT_OF_CORE"}
                    )
                    ledger.record(
                        stage="training_mode",
                        subject="shared_train_rows",
                        decision=f"rows={train_rows_used}; mode=OUT_OF_CORE",
                        reasons=[
                            "An SGD out-of-core model was explicitly selected; "
                            "training will stream the complete train partition"
                        ],
                        evidence={"estimated_incremental_peak_bytes": estimate},
                    )
                elif resolved_out_of_core and model_name == "lightgbm":
                    if problem.task not in {"binary_classification", "regression"}:
                        raise InvalidConfigError(
                            "out-of-core LightGBM supports binary classification "
                            "or regression"
                        )
                    from glassbox.modeling.incremental import IncrementalPreprocessor
                    from glassbox.modeling.incremental_config import (
                        LightGBMSequenceConfig,
                    )
                    from glassbox.modeling.lightgbm_sequence import (
                        lightgbm_sequence_memory_estimate,
                    )

                    IncrementalPreprocessor.validate_supported(preprocessing)
                    lightgbm_settings = LightGBMSequenceConfig()
                    feature_count = len(preprocessing.included_columns) + len(
                        preprocessing.missing_indicator_columns
                    )
                    if feature_count > lightgbm_settings.max_features:
                        raise ResourceEstimateError(
                            "LightGBM feature width exceeds the approved maximum "
                            f"({feature_count} > {lightgbm_settings.max_features})"
                        )
                    estimate_parts = lightgbm_sequence_memory_estimate(
                        train_rows=len(split_result.train_indices),
                        validation_rows=len(split_result.valid_indices),
                        feature_count=feature_count,
                        target_row_bytes=16,
                        settings=lightgbm_settings,
                    )
                    estimate = sum(estimate_parts.values())
                    allowed = int(budget.memory_gb * 1024**3 * 0.7)
                    if estimate > allowed:
                        raise ResourceEstimateError(
                            f"LightGBM native Dataset/histogram estimate {estimate:,} "
                            f"bytes exceeds 70% of budget ({allowed:,})"
                        )
                    train_rows_used = len(split_result.train_indices)
                    preprocessing = preprocessing.model_copy(
                        update={
                            "training_mode": "OUT_OF_CORE",
                            "nan_policy": "impute_and_indicate",
                        }
                    )
                    ledger.record(
                        stage="training_mode",
                        subject="shared_train_rows",
                        decision="mode=OUT_OF_CORE; trainer=lightgbm_sequence",
                        reasons=[
                            "LightGBM Sequence was explicitly selected; native Dataset "
                            "construction is conservatively estimated before execution"
                        ],
                        evidence={
                            "estimated_memory_components": estimate_parts,
                            "configured_budget_bytes": int(budget.memory_gb * 1024**3),
                            "admission_limit_bytes": allowed,
                        },
                    )
                elif resolved_out_of_core and model_name == "xgboost":
                    if problem.task not in {"binary_classification", "regression"}:
                        raise InvalidConfigError(
                            "out-of-core XGBoost supports binary classification "
                            "or regression"
                        )
                    from glassbox.modeling.incremental import IncrementalPreprocessor
                    from glassbox.modeling.incremental_config import (
                        XGBoostExternalMemoryConfig,
                    )

                    try:
                        from glassbox.modeling.xgboost_external_memory import (
                            xgboost_external_memory_estimate,
                        )
                    except ImportError as exc:
                        raise InvalidConfigError(
                            "out-of-core XGBoost requires the optional "
                            "xgboost==3.1.1 dependency; install the XGBoost "
                            "extra from requirements-extras.txt"
                        ) from exc

                    IncrementalPreprocessor.validate_supported(preprocessing)
                    xgb_settings = XGBoostExternalMemoryConfig()
                    feature_count = len(preprocessing.included_columns) + len(
                        preprocessing.missing_indicator_columns
                    )
                    profile_columns = {
                        column.name: column for column in profile_result.column_profiles
                    }
                    source_row_bytes = sum(
                        2
                        if profile_columns[name].dtype.upper() in {"BOOLEAN", "BOOL"}
                        else 9
                        for name in [
                            *preprocessing.included_columns,
                            problem.target,
                        ]
                    )
                    estimate_parts = xgboost_external_memory_estimate(
                        train_rows=len(split_result.train_indices),
                        validation_rows=len(split_result.valid_indices),
                        feature_count=feature_count,
                        batch_rows=xgb_settings.batch_rows,
                        threads=budget.threads,
                        source_row_bytes=source_row_bytes,
                        settings=xgb_settings,
                        classification=problem.task == "binary_classification",
                        memory_gb=budget.memory_gb,
                    )
                    train_rows_used = len(split_result.train_indices)
                    preprocessing = preprocessing.model_copy(
                        update={
                            "training_mode": "OUT_OF_CORE",
                            "nan_policy": "impute_and_indicate",
                        }
                    )
                    ledger.record(
                        stage="training_mode",
                        subject="shared_train_rows",
                        decision="mode=OUT_OF_CORE; trainer=xgboost_external_memory",
                        reasons=[
                            "XGBoost external memory was explicitly selected; native "
                            "dataset and histogram allocations are conservatively "
                            "estimated"
                        ],
                        evidence={
                            "estimated_memory_components": estimate_parts,
                            "configured_budget_bytes": int(budget.memory_gb * 2**30),
                            "admission_limit_bytes": int(
                                budget.memory_gb * 2**30 * 0.70
                            ),
                            "cache_disk_cap_bytes": xgb_settings.max_cache_mb * 2**20,
                        },
                    )
                    estimate = estimate_parts["estimated_peak_bytes"]
                else:
                    preprocessing, train_rows_used, estimate = choose_training_mode(
                        preprocessing,
                        profile_result,
                        len(split_result.train_indices),
                        budget,
                        ledger=ledger,
                    )
                    if (
                        mode_decision is not None
                        and mode_decision.resolved_mode == "IN_MEMORY"
                        and preprocessing.training_mode != "IN_MEMORY"
                    ):
                        raise ResourceEstimateError(
                            "the frozen in-memory mode no longer admits the full "
                            "training partition; create a new plan with a smaller "
                            "budget or an explicitly compatible out-of-core mode"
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
                "training_mode_decision": (
                    mode_decision.model_dump(mode="json")
                    if mode_decision is not None
                    else None
                ),
                "training_rows_used": train_rows_used,
                "fits_in_memory": fits,
                "memory_warning": fit_reason,
                "memory_explanation": (
                    _plan_memory_explanation(
                        preprocessing,
                        profile_result,
                        budget.memory_gb,
                        train_rows_used,
                    )
                    if explain_memory
                    else None
                ),
                "warnings": warnings,
            }
            review_plan = None
            if yaml_destination is not None:
                from glassbox.modeling.search import SearchSpec
                from glassbox.plans import plan_from_configurations
                from glassbox.plans.generate import build_candidate_configurations

                if search and not resolved_out_of_core:
                    raise typer.BadParameter(
                        "--search requires an explicitly resolved out-of-core mode"
                    )
                parameter_space: (
                    Literal["sgd_v1", "lightgbm_v1", "xgboost_v1"] | None
                ) = (
                    "sgd_v1"
                    if model_name in {"sgd_classifier", "sgd_regressor"}
                    else "lightgbm_v1"
                    if model_name == "lightgbm"
                    else "xgboost_v1"
                    if model_name == "xgboost"
                    else None
                )
                selected_search = SearchSpec(
                    strategy=("successive_halving" if search else "existing"),
                    initial_fraction=search_initial_fraction,
                    reduction_factor=search_reduction_factor,
                    max_rounds=search_max_rounds,
                    max_candidates=search_max_candidates,
                    seed=seed,
                    out_of_core_parameter_space=(parameter_space if search else None),
                    tie_break_policy=("candidate_id_lexicographic" if search else None),
                )
                configurations = build_candidate_configurations(
                    dataset_hash=dataset_hash,
                    schema_hash=schema_hash,
                    profile=profile_result,
                    classifications=classifications,
                    problem=problem,
                    split=split_resolution.spec,
                    train_rows=len(train_indices),
                    family=family,
                    budget=budget,
                    seed=seed,
                    search=selected_search,
                    excludes=expanded_excludes,
                    includes=include or [],
                    ledger=ledger,
                    model_name=model_name,
                    out_of_core_lightgbm=resolved_out_of_core
                    and model_name == "lightgbm",
                    out_of_core_xgboost=resolved_out_of_core
                    and model_name == "xgboost",
                    training_mode_decision=mode_decision,
                    preprocessing_config=(
                        preset_config.preprocessing.to_config()
                        if preset_config is not None
                        else None
                    ),
                    plugin_config=(
                        preset_config.plugin_config
                        if preset_config is not None
                        else None
                    ),
                    preset_provenance=preset_provenance,
                )
                review_plan = plan_from_configurations(
                    reference=dataset_hash,
                    fingerprint=dataset_hash,
                    schema_fingerprint=schema_hash,
                    columns=[column.name for column in profile_result.column_profiles],
                    configurations=configurations,
                    ledger_entries=ledger.query(include_superseded=True),
                )
                document["review_plan"] = {
                    "path": str(yaml_destination),
                    "plan_identity": plan_identity(review_plan),
                    "approval_status": review_plan.approval.status,
                    "candidate_models": sorted(review_plan.configurations),
                }
            (output_dir / "spec.json").write_text(
                json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            if review_plan is not None:
                assert yaml_destination is not None
                save_plan(review_plan, yaml_destination)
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
        if mode_decision is not None:
            safe_echo(
                f"Requested mode: {mode_decision.requested_mode}; resolved: "
                f"{mode_decision.resolved_mode}; {mode_decision.reason}"
            )
            in_memory_estimate = (
                f"{mode_decision.estimated_in_memory_peak_bytes:,} bytes"
                if mode_decision.estimated_in_memory_peak_bytes is not None
                else "unavailable or unsupported"
            )
            out_of_core_estimate = (
                f"{mode_decision.estimated_out_of_core_peak_bytes:,} bytes"
                if mode_decision.estimated_out_of_core_peak_bytes is not None
                else "unavailable or unsupported"
            )
            safe_echo(
                f"Mode estimates: IN_MEMORY {in_memory_estimate}; "
                f"OUT_OF_CORE {out_of_core_estimate}; configured budget "
                f"{mode_decision.configured_budget_bytes:,} bytes"
            )
            scratch_available = (
                f"{mode_decision.planning_scratch_available_bytes:,} bytes"
                if mode_decision.planning_scratch_available_bytes is not None
                else "unavailable"
            )
            safe_echo(
                "Planning snapshots: host available RAM "
                f"{mode_decision.planning_host_available_bytes:,} bytes; "
                f"scratch available {scratch_available}; out-of-core scratch "
                f"estimate {mode_decision.out_of_core_scratch_required_bytes:,} bytes"
            )
            safe_echo(
                "Rejected alternatives: "
                + ("; ".join(mode_decision.rejected_alternatives) or "none")
            )
        if fit_reason:
            safe_echo(f"Warning: {fit_reason}")
        if explain_memory and document["memory_explanation"] is not None:
            safe_echo("Memory estimate breakdown:")
            safe_echo(json.dumps(document["memory_explanation"], ensure_ascii=True))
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
    with open_metadata_store_for_home(settings.home) as metadata:
        rows = metadata.list_datasets()
        if output_format == "json":
            if not quiet:
                safe_echo(json.dumps(rows, ensure_ascii=True, default=str))
        elif output_format == "text":
            shown = rows if limit == 0 else rows[:limit]
            if not quiet:
                for row in shown:
                    lineage = (
                        f" | derived from {row['parent_version_id']}"
                        if row.get("parent_version_id")
                        else ""
                    )
                    if row.get("derivation_json"):
                        try:
                            derivation = json.loads(str(row["derivation_json"]))
                            filters = len(derivation.get("where", []))
                            lineage += f" ({filters} filter(s))"
                        except (ValueError, TypeError):
                            lineage += " (derived)"
                    safe_echo(
                        f"{row['dataset_hash']} | {row['rows']} rows | "
                        f"{row['columns']} columns{lineage}"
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
    with open_metadata_store_for_home(settings.home) as metadata:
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
    with open_metadata_store_for_home(settings.home) as metadata:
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
    with open_metadata_store_for_home(settings.home) as metadata:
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


def _runs_for_version(metadata: SQLAlchemyMetadataStore, version_id: str) -> list[str]:
    """Return run ids that refer to a dataset version."""
    return metadata.run_ids_for_version(version_id)


@app.command()
@_coordinate_cli("eda")
def eda(
    dataset_prefix: str,
    target: str | None = typer.Option(None, "--target"),
    analyzers: str | None = typer.Option(None, "--analyzers"),
    preset: str | None = typer.Option(None, "--preset"),
    sentinels_json: str | None = typer.Option(None, "--sentinels-json"),
    leakage_pattern: list[str] | None = typer.Option(  # noqa: B008
        None,
        "--leakage-pattern",
    ),  # noqa: B008
    approve_leakage_exclusion: list[str] | None = typer.Option(  # noqa: B008
        None,
        "--approve-leakage-exclusion",
    ),  # noqa: B008
    leakage_mi_threshold: float | None = typer.Option(
        None, "--leakage-mi-threshold", min=0.0, max=1.0
    ),
    leakage_probe_lift: float | None = typer.Option(None, "--leakage-probe-lift"),
    memory_gb: float | None = typer.Option(None, "--memory-gb"),
    threads: int | None = typer.Option(None, "--threads"),
    time_minutes: float | None = typer.Option(None, "--time-minutes"),
    force: bool = typer.Option(False, "--force"),
    output_format: str = typer.Option("text", "--format"),
    save_evidence: Path | None = typer.Option(None, "--save-evidence"),  # noqa: B008
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Run the selected budgeted EDA analyzers."""
    import hashlib
    import time as clock

    from glassbox.eda.analyzer import AnalysisContext, Analyzer
    from glassbox.eda.analyzers import (
        CategoricalAnalyzer,
        CorrelationAnalyzer,
        DatetimeAnalyzer,
        LeakageAnalyzer,
        NumericalAnalyzer,
        QualityAnalyzer,
        TargetAnalyzer,
    )
    from glassbox.eda.planner import plan_analyses
    from glassbox.eda.presets import resolve_preset
    from glassbox.eda.scheduler import run_analyses

    if output_format not in {"text", "json"}:
        raise typer.BadParameter("format must be text or json")
    evidence_output_path = (
        save_evidence.expanduser().resolve() if save_evidence is not None else None
    )
    if evidence_output_path is not None and evidence_output_path.exists():
        raise typer.BadParameter(
            "evidence output exists; choose another path before running EDA"
        )
    try:
        preset_config, _ = resolve_preset(preset)
    except Exception as exc:
        raise typer.BadParameter(f"invalid EDA preset: {exc}") from exc
    preset_name = (
        preset
        if preset in {"quick", "thorough"}
        else "custom"
        if preset is not None
        else None
    )
    selected = [
        item.strip()
        for item in (analyzers or ",".join(preset_config.analyzers)).split(",")
        if item.strip()
    ]
    available: dict[str, Any] = {
        "numerical": NumericalAnalyzer,
        "categorical": CategoricalAnalyzer,
        "datetime": DatetimeAnalyzer,
        "target": TargetAnalyzer,
        "quality": QualityAnalyzer,
        "correlation": CorrelationAnalyzer,
        "leakage": LeakageAnalyzer,
    }
    from glassbox.plugins.registry import discover_plugins

    plugin_analyzer_ids = {
        item.plugin_id
        for item in discover_plugins()
        if item.kind == "analyzer" and item.status == "discoverable"
    }
    available.update({f"plugin.{plugin_id}": None for plugin_id in plugin_analyzer_ids})
    if "all" in selected and selected != ["all"]:
        raise typer.BadParameter("analyzers 'all' cannot be combined with names")
    if selected == ["all"]:
        selected = [
            name for name, analyzer in available.items() if analyzer is not None
        ]
    if not selected or set(selected) - set(available):
        raise typer.BadParameter(
            "analyzers must be all or a comma-separated subset of: "
            + ", ".join(available)
        )
    sentinel_values: dict[str, list[object]] = cast(
        dict[str, list[object]], preset_config.sentinel_values.copy()
    )
    if sentinels_json is not None:
        try:
            parsed_sentinels = json.loads(sentinels_json)
        except json.JSONDecodeError as exc:
            raise typer.BadParameter("sentinels must be a JSON object") from exc
        if not isinstance(parsed_sentinels, dict) or any(
            not isinstance(name, str)
            or not isinstance(values, list)
            or any(
                value is not None and not isinstance(value, (str, int, float, bool))
                for value in values
            )
            for name, values in parsed_sentinels.items()
        ):
            raise typer.BadParameter(
                "sentinels must map column names to lists of scalar values"
            )
        sentinel_values = parsed_sentinels
    settings = Settings()
    if preset_name is None:
        budget = ResourceBudget(
            memory_gb=memory_gb if memory_gb is not None else settings.memory_gb,
            threads=threads if threads is not None else settings.threads,
            time_minutes=time_minutes
            if time_minutes is not None
            else settings.time_minutes,
        )
    else:
        budget = preset_config.budget(memory_gb, threads, time_minutes)
    mi_threshold = (
        leakage_mi_threshold
        if leakage_mi_threshold is not None
        else preset_config.leakage_mi_threshold
    )
    probe_lift = (
        leakage_probe_lift
        if leakage_probe_lift is not None
        else preset_config.leakage_probe_lift
    )
    resolved_patterns = (
        leakage_pattern
        if leakage_pattern is not None
        else preset_config.leakage_patterns
    )
    analysis_metadata: dict[str, Any] = {
        "preset": preset_name,
        "preset_identity": preset_config.identity if preset_name is not None else None,
        "preset_schema_version": preset_config.schema_version,
        "preset_source": "built-in"
        if preset in {"quick", "thorough"}
        else "custom-file"
        if preset is not None
        else "default",
        "explicit_overrides": {
            "analyzers": analyzers,
            "memory_gb": memory_gb,
            "threads": threads,
            "time_minutes": time_minutes,
            "sentinels_json": sentinels_json is not None,
            "leakage_patterns": leakage_pattern is not None,
            "leakage_mi_threshold": leakage_mi_threshold,
            "leakage_probe_lift": leakage_probe_lift,
        },
        "resolved_configuration": {
            "analyzers": selected,
            "memory_gb": budget.memory_gb,
            "threads": budget.threads,
            "time_minutes": budget.time_minutes,
            "seed": preset_config.seed,
            "sample_rows": preset_config.sample_rows,
            "sentinel_values": sentinel_values,
            "leakage_patterns": resolved_patterns,
            "leakage_mi_threshold": mi_threshold,
            "leakage_probe_lift": probe_lift,
            "correlation_max_columns": preset_config.correlation_max_columns,
            "correlation_max_pairs": preset_config.correlation_max_pairs,
            "correlation_max_categories": preset_config.correlation_max_categories,
            "correlation_min_group_size": preset_config.correlation_min_group_size,
            "quality_max_columns": preset_config.quality_max_columns,
            "quality_max_missingness_pairs": (
                preset_config.quality_max_missingness_pairs
            ),
            "quality_high_missingness_pct": (
                preset_config.quality_high_missingness_pct
            ),
            "quality_missingness_overlap_min": (
                preset_config.quality_missingness_overlap_min
            ),
            "min_class_rows": preset_config.min_class_rows,
            "leakage_max_features": preset_config.leakage_max_features,
            "leakage_max_probes": preset_config.leakage_max_probes,
        },
    }
    storage = LocalDatasetStorage(settings.home)
    with open_metadata_store_for_home(settings.home) as metadata:
        matches = metadata.find_versions_by_prefix(dataset_prefix.lower())
        if len(matches) != 1:
            raise typer.BadParameter("dataset prefix is unknown or ambiguous")
        version_row = matches[0]
        dataset_hash = str(version_row["dataset_hash"])
        version_id = str(version_row["id"])
        dataset_ref = DatasetRef(
            path=storage.dataset_path(dataset_hash) / "data.parquet"
        )
        run_id = metadata.create_run(
            kind="eda", dataset_version_id=version_id, code_version=__version__
        )
        try:
            with DuckDBEngine(
                budget, settings.home / "tmp", settings=settings
            ) as engine:
                ledger = Ledger(metadata.ledger_store_for(run_id), run_id)
                started = clock.perf_counter()
                profile_result = profile_dataset(
                    engine,
                    dataset_ref,
                    ledger,
                    ProfilerConfig(),
                    budget,
                    storage=storage,
                    dataset_hash=dataset_hash,
                    schema_hash=str(version_row["schema_hash"]),
                    force=force,
                )
                classification = classify_columns(
                    profile_result,
                    ClassifierConfig(),
                    target=target,
                    engine=engine,
                    dataset_ref=dataset_ref,
                    storage=storage,
                )
                profile_result = write_classification_ledger(
                    ledger,
                    profile_result,
                    classification,
                    engine,
                    dataset_ref,
                    storage=storage,
                )
                from glassbox.eda.analyzer import AnalyzerRegistry

                analyzer_registry = AnalyzerRegistry()
                for analyzer_type in available.values():
                    if analyzer_type is not None:
                        analyzer_registry.register(analyzer_type())
                for name in selected:
                    if name.startswith("plugin."):
                        from glassbox.plugins.eda import load_analyzer_adapter

                        adapter = load_analyzer_adapter(name.removeprefix("plugin."))
                        analyzer_registry.register(adapter)
                objects: list[Analyzer] = [
                    analyzer_registry.get(name) for name in selected
                ]
                analysis_metadata["plugin_bindings"] = [
                    binding
                    for item in objects
                    if (binding := getattr(item, "plugin_binding", None)) is not None
                ]
                target_problem: dict[str, Any] | None = None
                target_problem_error: str | None = None
                if target and "target" in selected:
                    try:
                        target_profile = next(
                            item
                            for item in profile_result.column_profiles
                            if item.name == target
                        )
                        target_counts = None
                        if (
                            target_profile.dtype.upper().startswith(
                                ("VARCHAR", "CHAR", "TEXT", "STRING", "BOOLEAN")
                            )
                            and target_profile.distinct_count is not None
                            and target_profile.distinct_count <= 100
                        ):
                            grouped = engine.aggregate(
                                dataset_ref,
                                [AggSpec(func="count", column=target, alias="count")],
                                [target],
                            )
                            target_counts = {
                                row[target]: int(row["count"])
                                for row in grouped.to_pylist()
                            }
                        detected = detect_problem(
                            profile_result,
                            classification,
                            target,
                            ledger=ledger,
                            target_counts=target_counts,
                        )
                        target_problem = detected.model_dump(mode="json")
                    except Exception as exc:
                        target_problem_error = f"{type(exc).__name__}: {exc}"
                config_hash = hashlib.sha256(
                    json.dumps(
                        {
                            "analyzers": selected,
                            "plugin_bindings": analysis_metadata.get(
                                "plugin_bindings", []
                            ),
                            "target": target,
                            "sentinel_values": sentinel_values,
                            "leakage_patterns": resolved_patterns,
                            "approved_exclusions": approve_leakage_exclusion or [],
                            "leakage_mi_threshold": mi_threshold,
                            "leakage_probe_lift": probe_lift,
                            "preset_identity": preset_config.identity
                            if preset_name is not None
                            else None,
                        },
                        sort_keys=True,
                    ).encode()
                ).hexdigest()
                context = AnalysisContext(
                    engine=engine,
                    dataset_ref=dataset_ref,
                    dataset_hash=dataset_hash,
                    profile=profile_result,
                    classification=classification,
                    budget=budget,
                    config={
                        "analyzers_by_name": {item.name: item for item in objects},
                        "config_hash": config_hash,
                        "force": force,
                        "target_problem": target_problem,
                        "target_problem_error": target_problem_error,
                        "sentinel_values": sentinel_values,
                        "leakage_patterns": resolved_patterns,
                        "approved_exclusions": approve_leakage_exclusion or [],
                        "leakage_mi_threshold": mi_threshold,
                        "leakage_probe_lift": probe_lift,
                        "analysis_seed": preset_config.seed,
                        "datetime_sample_rows": preset_config.sample_rows,
                        "quality_sample_rows": preset_config.sample_rows,
                        "quality_max_columns": preset_config.quality_max_columns,
                        "quality_max_missingness_pairs": (
                            preset_config.quality_max_missingness_pairs
                        ),
                        "quality_high_missingness_pct": (
                            preset_config.quality_high_missingness_pct
                        ),
                        "quality_missingness_overlap_min": (
                            preset_config.quality_missingness_overlap_min
                        ),
                        "min_class_rows": preset_config.min_class_rows,
                        "correlation_sample_rows": preset_config.sample_rows,
                        "correlation_max_columns": (
                            preset_config.correlation_max_columns
                        ),
                        "correlation_max_pairs": preset_config.correlation_max_pairs,
                        "correlation_max_categories": (
                            preset_config.correlation_max_categories
                        ),
                        "correlation_min_group_size": (
                            preset_config.correlation_min_group_size
                        ),
                        "leakage_sample_rows": preset_config.sample_rows,
                        "leakage_max_features": preset_config.leakage_max_features,
                        "leakage_max_probes": preset_config.leakage_max_probes,
                        "analysis_metadata": {
                            "plugin_bindings": analysis_metadata.get(
                                "plugin_bindings", []
                            ),
                            "preset": preset_name,
                            "preset_identity": preset_config.identity
                            if preset_name is not None
                            else None,
                            "preset_schema_version": preset_config.schema_version,
                            "preset_source": analysis_metadata["preset_source"],
                            "explicit_overrides": analysis_metadata[
                                "explicit_overrides"
                            ],
                            "resolved_configuration": analysis_metadata[
                                "resolved_configuration"
                            ],
                        },
                    },
                    deadline=clock.monotonic() + min(600.0, budget.time_minutes * 60.0),
                    ledger=ledger,
                    storage=storage,
                    target=target,
                )
                plan = plan_analyses(
                    objects,
                    context,
                    time_budget_seconds=min(600.0, budget.time_minutes * 60.0),
                )
                for item in objects:
                    binding = getattr(item, "plugin_binding", None)
                    if binding is not None:
                        ledger.record(
                            stage="analysis_configuration",
                            subject=item.name,
                            decision="selected_entry_point_plugin",
                            reasons=[
                                "The user explicitly selected this installed "
                                "analyzer plugin"
                            ],
                            evidence={"plugin_identity": binding},
                            actor="system",
                            overridable=False,
                        )
                active_estimates = [
                    item.estimate.est_peak_bytes
                    for item in plan.items
                    if item.mode.value != "SKIP"
                ]
                if active_estimates:
                    require_estimated_headroom(
                        max(active_estimates),
                        "EDA analyzer plan",
                        home=settings.home,
                        same_process=True,
                    )
                bundle = run_analyses(plan, context)
                if preset_name is not None:
                    ledger.record(
                        stage="analysis_configuration",
                        subject="eda_preset",
                        decision=f"preset={preset_name}",
                        reasons=[
                            "Resolved validated EDA preset and explicit CLI overrides"
                        ],
                        evidence=analysis_metadata,
                    )
                if save_evidence is not None:
                    evidence_payload = bundle.model_dump(mode="json")
                    evidence_payload["ledger"] = [
                        entry.model_dump(mode="json")
                        for entry in ledger.query(include_superseded=True)
                    ]
                    evidence_payload["dataset_profile"] = {
                        "rows": profile_result.rows,
                        "columns": profile_result.columns,
                    }
                    evidence_payload["schema_fingerprint"] = str(
                        version_row["schema_hash"]
                    )
                    evidence_payload["target"] = target
                    evidence_payload["classifications"] = {
                        item.name: item.model_dump(mode="json")
                        for item in classification
                    }
                metadata.finish_run(run_id, "succeeded")
            elapsed = clock.perf_counter() - started
        except KeyboardInterrupt as exc:
            metadata.finish_run(run_id, "cancelled")
            raise typer.Exit(code=130) from exc
        except Exception:
            metadata.finish_run(run_id, "failed")
            raise
    if save_evidence is not None:
        assert evidence_output_path is not None
        evidence_path = evidence_output_path
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.write_text(
            json.dumps(
                evidence_payload,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
                allow_nan=False,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
    if quiet:
        return
    if output_format == "json":
        safe_echo(bundle.model_dump_json())
        return
    safe_echo("Analyzer | Mode | Status | Columns analyzed / skipped | Seconds")
    for result in bundle.results:
        safe_echo(
            f"{result.analyzer} | {result.mode.value} | {result.status.value} | "
            f"{result.columns_analyzed} / {len(result.columns_skipped)} | "
            f"{result.timings.get('wall_seconds', 0.0):.3f}"
        )
    findings = sorted(
        (finding for result in bundle.results for finding in result.findings),
        key=lambda finding: {"CRITICAL": 0, "WARNING": 1, "INFO": 2}[
            finding.severity.value
        ],
    )
    safe_echo("Top findings:")
    for finding in findings[:10]:
        safe_echo(f"{finding.severity.value} {finding.code}: {finding.message}")
    safe_echo(f"Elapsed: {elapsed:.3f}s")


def _recommendation_review_context(
    *, recommendation_file: Path, evidence_file: Path, plan_file: Path
) -> tuple[Any, Any, Any, dict[str, str], Any]:
    from glassbox.plans.recommendations import load_recommendation_inputs

    plan = load_plan(plan_file)
    artifact, evidence_bundle, evidence_payload = load_recommendation_inputs(
        recommendation_file, evidence_file
    )
    settings = Settings()
    metadata = open_metadata_store_for_home(settings.home)
    try:
        version = _validate_registered_plan(plan, metadata)
        if str(version["dataset_hash"]) != artifact.dataset_fingerprint:
            raise InvalidConfigError(
                "recommendation fingerprint differs from registered dataset"
            )
        if str(version["schema_hash"]) != artifact.schema_fingerprint:
            raise InvalidConfigError(
                "recommendation schema differs from registered dataset"
            )
        schema_path = (
            LocalDatasetStorage(settings.home).dataset_path(
                artifact.dataset_fingerprint
            )
            / "schema.json"
        )
        schema_document = json.loads(schema_path.read_text(encoding="utf-8"))
        schema_columns = (
            schema_document.get("columns")
            if isinstance(schema_document, dict)
            else None
        )
        if not isinstance(schema_columns, list):
            raise InvalidConfigError("registered dataset schema is invalid")
        schema_types = {
            str(item["name"]): str(item["logical_type"])
            for item in schema_columns
            if isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and isinstance(item.get("logical_type"), str)
        }
        if set(schema_types) != set(plan.dataset.columns):
            raise InvalidConfigError("registered schema columns differ from plan")
        return artifact, evidence_bundle, evidence_payload, schema_types, metadata
    except Exception:
        metadata.close()
        raise


@recommendations_app.command("list")
def list_feature_recommendations(
    recommendation_file: Path = typer.Option(  # noqa: B008
        ..., "--recommendations", exists=True, dir_okay=False
    ),  # noqa: B008
    evidence_file: Path = typer.Option(  # noqa: B008
        ..., "--evidence", exists=True, dir_okay=False
    ),
    plan_file: Path = typer.Option(..., "--plan", exists=True, dir_okay=False),  # noqa: B008
    parameters_file: Path | None = typer.Option(  # noqa: B008
        None, "--parameters-json", exists=True, dir_okay=False
    ),  # noqa: B008
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Inspect recommendation importability without changing a plan."""
    from glassbox.plans.recommendations import (
        read_json_object,
        review_recommendations,
    )

    metadata: SQLAlchemyMetadataStore | None = None
    try:
        artifact, _bundle, evidence, schema_types, metadata = (
            _recommendation_review_context(
                recommendation_file=recommendation_file,
                evidence_file=evidence_file,
                plan_file=plan_file,
            )
        )
        plan = load_plan(plan_file)
        parameters = (
            read_json_object(parameters_file, max_bytes=1024 * 1024)
            if parameters_file is not None
            else {}
        )
        if any(not isinstance(value, dict) for value in parameters.values()):
            raise ValueError("parameters JSON must map recommendation IDs to objects")
        reviews = review_recommendations(
            artifact,
            evidence,
            plan=plan,
            schema_types=schema_types,
            parameters_by_id=parameters,
        )
        recommendations_by_id = {
            item.recommendation_id: item
            for item in [*artifact.recommendations, *artifact.rejected_candidates]
        }
        reviewed_candidates: list[dict[str, Any]] = []
        for review in reviews:
            candidate = review.model_dump(mode="json")
            recommendation = recommendations_by_id[review.recommendation_id]
            candidate.update(
                {
                    "explanation": recommendation.explanation,
                    "expected_benefit_hypothesis": (
                        recommendation.expected_benefit_hypothesis
                    ),
                    "confidence": recommendation.confidence,
                    "evidence_quality": recommendation.evidence_quality,
                    "evidence_sample_size": recommendation.evidence_sample_size,
                    "evidence_references": recommendation.evidence_references,
                    "leakage_risk": recommendation.leakage_risk.value,
                    "leakage_evidence": recommendation.leakage_evidence,
                    "alternatives": recommendation.alternatives,
                    "status": recommendation.status.value,
                }
            )
            reviewed_candidates.append(candidate)
        result = {
            "recommendation_artifact_identity": artifact.artifact_identity,
            "dataset_fingerprint": artifact.dataset_fingerprint,
            "source_analysis_identity": artifact.source_analysis_identity,
            "recommendations": reviewed_candidates,
            "selection_required": True,
            "approval_status": "not changed",
        }
        if not quiet:
            safe_echo(json.dumps(result, ensure_ascii=True, sort_keys=True))
    except Exception as exc:
        safe_echo(f"recommendation review failed: {exc}", err=True, quiet=quiet)
        raise typer.Exit(code=1) from exc
    finally:
        if metadata is not None:
            metadata.close()


@recommendations_app.command("import")
@_coordinate_cli("recommendation_import")
def import_feature_recommendations(
    recommendation_file: Path = typer.Option(  # noqa: B008
        ..., "--recommendations", exists=True, dir_okay=False
    ),  # noqa: B008
    evidence_file: Path = typer.Option(  # noqa: B008
        ..., "--evidence", exists=True, dir_okay=False
    ),
    plan_file: Path = typer.Option(..., "--plan", exists=True, dir_okay=False),  # noqa: B008
    selection: str = typer.Option("", "--select"),
    output: Path = typer.Option(..., "--output"),  # noqa: B008
    parameters_file: Path | None = typer.Option(  # noqa: B008
        None, "--parameters-json", exists=True, dir_okay=False
    ),  # noqa: B008
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Import only selected recommendations into a new pending plan draft."""
    from glassbox.plans.recommendations import (
        import_recommendations,
        publish_pending_plan,
        read_json_object,
        review_recommendations,
    )

    metadata: SQLAlchemyMetadataStore | None = None
    ledger_run_id: str | None = None
    owns_run = False
    run_finished = False
    try:
        source_plan = load_plan(plan_file)
        resolved_output = output.expanduser().resolve()
        if resolved_output == plan_file.expanduser().resolve():
            raise ValueError("draft output must not overwrite the source plan")
        if resolved_output.exists():
            raise ValueError(f"draft output already exists: {resolved_output}")
        artifact, _bundle, evidence, schema_types, metadata = (
            _recommendation_review_context(
                recommendation_file=recommendation_file,
                evidence_file=evidence_file,
                plan_file=plan_file,
            )
        )
        selected_ids = [item.strip() for item in selection.split(",") if item.strip()]
        parameters = (
            read_json_object(parameters_file, max_bytes=1024 * 1024)
            if parameters_file is not None
            else {}
        )
        if any(not isinstance(value, dict) for value in parameters.values()):
            raise ValueError("parameters JSON must map recommendation IDs to objects")
        reviews = review_recommendations(
            artifact,
            evidence,
            plan=source_plan,
            schema_types=schema_types,
            parameters_by_id=parameters,
        )
        draft, summary = import_recommendations(
            source_plan,
            artifact,
            selection=selected_ids,
            reviews=reviews,
            parameters_by_id=parameters,
        )
        if draft.approval.status != "pending":
            raise InvalidConfigError("imported draft must remain pending approval")

        version = metadata.get_dataset_version(artifact.dataset_fingerprint)
        if version is None:
            raise InvalidConfigError("registered dataset version disappeared")
        if source_plan.decisions:
            ledger_run_id = source_plan.decisions[0].ledger_run_id
        else:
            ledger_run_id = metadata.create_run(
                kind="recommendation_import",
                dataset_version_id=str(version["id"]),
                code_version=__version__,
            )
            owns_run = True
        ledger_entry = Ledger(
            metadata.ledger_store_for(ledger_run_id), ledger_run_id
        ).record(
            stage="feature_recommendation_import",
            subject=artifact.artifact_identity,
            decision="imported_selected_recommendations_to_pending_plan",
            reasons=[
                "User explicitly selected recommendation IDs; this operation does "
                "not approve or execute them."
            ],
            evidence={
                "recommendation_artifact_identity": artifact.artifact_identity,
                "source_analysis_identity": artifact.source_analysis_identity,
                "source_plan_identity": summary["source_plan_identity"],
                "draft_plan_identity": summary["draft_plan_identity"],
                "selected_recommendation_ids": selected_ids,
                "imported_operations": summary["imported_operations"],
                "evidence_references": {
                    item.recommendation_id: next(
                        recommendation.evidence_references
                        for recommendation in [
                            *artifact.recommendations,
                            *artifact.rejected_candidates,
                        ]
                        if recommendation.recommendation_id == item.recommendation_id
                    )
                    for item in reviews
                    if item.recommendation_id in selected_ids
                },
            },
            confidence=1.0,
            alternatives=[
                "leave source plan unchanged",
                "reject selected recommendations",
            ],
            overridable=False,
            actor="user",
        )
        decision = PlanDecision(
            decision_id=ledger_entry.display_id,
            ledger_run_id=ledger_entry.run_id,
            ledger_sequence=ledger_entry.seq,
            evidence_reference=f"ledger:{ledger_entry.run_id}:{ledger_entry.seq}",
            action=ledger_entry.decision,
            explanation=(
                "Explicitly selected advisory recommendations were copied into "
                "an unapproved draft."
            ),
            evidence_summary={
                "recommendation_artifact_identity": artifact.artifact_identity,
                "selected_count": len(selected_ids),
                "approval_status": "pending",
            },
            confidence=ledger_entry.confidence,
            alternatives=ledger_entry.alternatives,
            override_eligible=False,
        )
        draft = draft.model_copy(update={"decisions": [*draft.decisions, decision]})
        published = publish_pending_plan(draft, output)
        summary["draft_plan_identity"] = plan_identity(draft)
        summary["draft_path"] = str(published)
        summary["decision_ledger"] = {
            "run_id": ledger_entry.run_id,
            "sequence": ledger_entry.seq,
            "decision_id": decision.decision_id,
        }
        summary["approval_status"] = "pending"
        if not quiet:
            safe_echo(json.dumps(summary, ensure_ascii=True, sort_keys=True))
        if owns_run:
            metadata.finish_run(ledger_run_id, "succeeded")
            run_finished = True
    except Exception as exc:
        if metadata is not None and owns_run and ledger_run_id and not run_finished:
            try:
                metadata.finish_run(ledger_run_id, "failed")
            except Exception:
                pass
        safe_echo(f"recommendation import failed: {exc}", err=True, quiet=quiet)
        raise typer.Exit(code=1) from exc
    finally:
        if metadata is not None:
            metadata.close()


@features_app.command("discover")
@_coordinate_cli("feature_discovery")
def discover_feature_recommendations(
    dataset_prefix: str,
    evidence_file: Path = typer.Option(..., "--evidence"),  # noqa: B008
    output: Path = typer.Option(..., "--output"),  # noqa: B008
    memory_gb: float | None = typer.Option(None, "--memory-gb"),
    threads: int | None = typer.Option(None, "--threads"),
    time_minutes: float | None = typer.Option(None, "--time-minutes"),
    max_recommendations: int = typer.Option(
        100, "--max-recommendations", min=1, max=1000
    ),
    max_interactions: int = typer.Option(10, "--max-interactions", min=0, max=100),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    """Recommend bounded feature transformations from saved EDA evidence."""
    import time as clock

    from glassbox.features import DiscoveryConfig, discover_features

    settings = Settings()
    budget = ResourceBudget(
        memory_gb=memory_gb if memory_gb is not None else settings.memory_gb,
        threads=threads if threads is not None else settings.threads,
        time_minutes=time_minutes
        if time_minutes is not None
        else settings.time_minutes,
    )
    source = evidence_file.expanduser().resolve()
    if not source.is_file() or source.stat().st_size > 20 * 1024**2:
        raise typer.BadParameter(
            "evidence must be a readable JSON file no larger than 20 MiB"
        )
    destination = output.expanduser().resolve()
    if destination.exists():
        raise typer.BadParameter("output already exists; choose another path")
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise typer.BadParameter(f"cannot read EDA evidence: {exc}") from exc
    if not isinstance(payload, dict):
        raise typer.BadParameter("EDA evidence must be a JSON object")

    started = clock.perf_counter()
    storage = LocalDatasetStorage(settings.home)
    with open_metadata_store_for_home(settings.home) as metadata:
        matches = metadata.find_versions_by_prefix(dataset_prefix.lower())
        if len(matches) != 1:
            raise typer.BadParameter("dataset prefix is unknown or ambiguous")
        version = matches[0]
        dataset_hash = str(version["dataset_hash"])
        schema_hash_value = str(version["schema_hash"])
        schema_path = storage.dataset_path(dataset_hash) / "schema.json"
        schema_document = json.loads(schema_path.read_text(encoding="utf-8"))
        schema = (
            schema_document.get("columns")
            if isinstance(schema_document, dict)
            else None
        )
        if not isinstance(schema, list):
            raise typer.BadParameter("registered dataset schema is invalid")
        schema_names = {
            str(item["name"])
            for item in schema
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        }
        raw_classifications = payload.get("classifications")
        if not isinstance(raw_classifications, dict):
            raise typer.BadParameter(
                "EDA evidence does not include column classifications"
            )
        if set(raw_classifications) != schema_names:
            raise typer.BadParameter(
                "EDA evidence columns do not match the registered dataset schema"
            )
        run_id = metadata.create_run(
            kind="feature_discovery",
            dataset_version_id=str(version["id"]),
            code_version=__version__,
        )
        try:
            ledger = Ledger(metadata.ledger_store_for(run_id), run_id)
            artifact = discover_features(
                payload,
                dataset_fingerprint=dataset_hash,
                schema_fingerprint=schema_hash_value,
                budget=budget,
                config=DiscoveryConfig(
                    max_recommendations=max_recommendations,
                    max_interactions=max_interactions,
                ),
                ledger=ledger,
            )
            rendered = (
                json.dumps(
                    artifact.model_dump(mode="json"),
                    ensure_ascii=False,
                    sort_keys=True,
                    indent=2,
                    allow_nan=False,
                )
                + "\n"
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary_name = tempfile.mkstemp(
                prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                    stream.write(rendered)
                    stream.flush()
                    os.fsync(stream.fileno())
                publish_file_no_replace(temporary_name, destination)
            finally:
                try:
                    os.unlink(temporary_name)
                except FileNotFoundError:
                    pass
            metadata.finish_run(run_id, "succeeded")
        except Exception:
            metadata.finish_run(run_id, "failed")
            raise
    elapsed = clock.perf_counter() - started
    if not quiet:
        safe_echo(
            f"Recommendations: {len(artifact.recommendations)}; rejected: "
            f"{len(artifact.rejected_candidates)}; artifact: {destination}; "
            f"identity: {artifact.artifact_identity}; elapsed: {elapsed:.3f}s"
        )


@features_app.command("transform")
@_coordinate_cli("feature_transform")
def transform_feature_partitions(
    spec_file: Path = typer.Option(..., "--spec", exists=True, dir_okay=False),  # noqa: B008
    train_partition: Path = typer.Option(..., "--train", exists=True, dir_okay=False),  # noqa: B008
    validation_partition: Path = typer.Option(  # noqa: B008
        ..., "--validation", exists=True, dir_okay=False
    ),  # noqa: B008
    output_dir: Path = typer.Option(..., "--output", file_okay=False),  # noqa: B008
    test_partition: Path | None = typer.Option(  # noqa: B008
        None, "--test", exists=True, dir_okay=False
    ),  # noqa: B008
    memory_gb: float | None = typer.Option(None, "--memory-gb"),
    threads: int | None = typer.Option(None, "--threads"),
    time_minutes: float | None = typer.Option(None, "--time-minutes"),
) -> None:
    """Fit a transform spec on explicit Parquet train rows and apply to heldouts."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    from scipy import sparse  # type: ignore[import-untyped]

    from glassbox.core.staging import (
        create_staging_directory,
        remove_staging_metadata,
    )
    from glassbox.features import FeaturePipeline, TransformSpec

    settings = Settings()
    budget = ResourceBudget(
        memory_gb=memory_gb if memory_gb is not None else settings.memory_gb,
        threads=threads if threads is not None else settings.threads,
        time_minutes=time_minutes
        if time_minutes is not None
        else settings.time_minutes,
    )
    spec_path = spec_file.expanduser().resolve()
    if spec_path.stat().st_size > 1024 * 1024:
        raise typer.BadParameter("transformation spec exceeds 1 MiB")
    try:
        raw_spec = json.loads(spec_path.read_text(encoding="utf-8"))
        spec = TransformSpec.model_validate(raw_spec)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise typer.BadParameter(f"invalid transformation spec: {exc}") from exc
    sources = sorted({name for op in spec.operations for name in op.sources})
    if not sources:
        raise typer.BadParameter("transformation spec must include an operation")
    destination = output_dir.expanduser().resolve()
    if destination.exists():
        raise typer.BadParameter("output directory already exists")
    partition_paths = {"train": train_partition, "validation": validation_partition}
    if test_partition is not None:
        partition_paths["test"] = test_partition
    for name, path in partition_paths.items():
        resolved = path.expanduser().resolve()
        try:
            parquet = pq.ParquetFile(resolved, pre_buffer=False)
            missing = sorted(set(sources) - set(parquet.schema_arrow.names))
        except (OSError, ValueError, pa.ArrowException) as exc:
            raise typer.BadParameter(
                f"cannot inspect {name} Parquet partition: {exc}"
            ) from exc
        if missing:
            raise typer.BadParameter(f"{name} partition is missing sources: {missing}")
        estimate = max(
            resolved.stat().st_size * 4, parquet.metadata.num_rows * len(sources) * 32
        )
        if estimate > budget.memory_gb * 1024**3 * 0.70:
            raise typer.BadParameter(
                f"{name} partition projected memory estimate {estimate} bytes "
                "exceeds 70% of the configured budget"
            )

    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = create_staging_directory(
        destination.parent,
        kind="feature-transform",
        destination=destination,
    )
    try:
        train = pq.read_table(
            train_partition.expanduser().resolve(), columns=sources
        ).to_pandas()
        pipeline = FeaturePipeline(spec, resource_budget=budget).fit(train)
        transformed = pipeline.transform(train)
        if sparse.issparse(transformed):
            sparse.save_npz(stage / "train.npz", cast(Any, transformed))
        else:
            transformed.to_parquet(stage / "train.parquet", index=False)
        del transformed, train
        for name, path in list(partition_paths.items())[1:]:
            frame = pq.read_table(
                path.expanduser().resolve(), columns=sources
            ).to_pandas()
            transformed = pipeline.transform(frame)
            if sparse.issparse(transformed):
                sparse.save_npz(stage / f"{name}.npz", cast(Any, transformed))
            else:
                transformed.to_parquet(stage / f"{name}.parquet", index=False)
            del transformed, frame
        state = pipeline.state_document()
        (stage / "fitted_state.json").write_text(
            json.dumps(
                state, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False
            )
            + "\n",
            encoding="utf-8",
        )
        rename_staged_directory(stage, destination)
        remove_staging_metadata(stage)
    except Exception:
        import shutil

        shutil.rmtree(stage, ignore_errors=True)
        remove_staging_metadata(stage)
        raise
    safe_echo(
        f"Transformed explicit partitions: train, validation"
        f"{', test' if test_partition is not None else ''}; "
        f"features={len(pipeline.output_names)}; "
        f"estimated_peak_bytes={pipeline.estimated_peak_bytes}; output={destination}"
    )


@features_app.command("export")
@_coordinate_cli("feature_export")
def export_package_features_command(
    package_dir: Path = typer.Option(..., "--package", exists=True, file_okay=False),  # noqa: B008
    input_path: Path = typer.Option(..., "--input", exists=True, dir_okay=False),  # noqa: B008
    output_dir: Path = typer.Option(..., "--output", file_okay=False),  # noqa: B008
    chunk_rows: int = typer.Option(10_000, "--chunk-rows", min=1),
    max_output_mb: int = typer.Option(512, "--max-output-mb", min=1),
) -> None:
    """Export frozen package features; no fitting or labels are involved."""
    from glassbox.artifacts.feature_export import export_package_features

    settings = Settings()
    package = package_dir.expanduser().resolve()
    try:
        package_config = json.loads(
            (package / "config" / "config.json").read_text(encoding="utf-8")
        )
        fingerprint = str(package_config["dataset_hash"])
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise typer.BadParameter(
            f"cannot read package dataset identity: {exc}"
        ) from exc
    with open_metadata_store_for_home(settings.home) as metadata:
        versions = metadata.find_versions_by_prefix(fingerprint)
        version_id = str(versions[0]["id"]) if len(versions) == 1 else None
        run_id = metadata.create_run(
            kind="feature_export",
            dataset_version_id=version_id,
            code_version=__version__,
        )
        ledger = Ledger(metadata.ledger_store_for(run_id), run_id)
        try:
            result = export_package_features(
                package_dir,
                input_path,
                output_dir,
                chunk_rows=chunk_rows,
                max_output_bytes=max_output_mb * 1024**2,
            )
            ledger.record(
                stage="feature_export",
                subject="transformed_data",
                decision=f"exported={result['representation']}",
                reasons=["Applied verified package-frozen cleaning and transforms"],
                evidence={
                    "source_package_manifest_sha256": result[
                        "source_package_manifest_sha256"
                    ],
                    "source_input_sha256": result["source_input_sha256"],
                    "integrity_sha256": result["integrity_sha256"],
                    "row_count": result["row_count"],
                    "column_count": result["column_count"],
                    "output_size_bytes": result["output_size_bytes"],
                    "representation": result["representation"],
                },
                confidence=1.0,
                overridable=False,
            )
            metadata.finish_run(run_id, "succeeded")
        except (OSError, ValueError, MemoryError) as exc:
            ledger.record(
                stage="feature_export",
                subject="transformed_data",
                decision="failed=export",
                reasons=[str(exc)],
                evidence={"package_dataset_fingerprint": fingerprint},
                confidence=1.0,
                overridable=False,
            )
            metadata.finish_run(run_id, "failed")
            raise typer.BadParameter(f"feature export failed: {exc}") from exc
    safe_echo(
        f"Exported {result['row_count']} rows × {result['column_count']} features "
        f"as {result['representation']} ({result['output_size_bytes']} bytes); "
        f"manifest: {output_dir.expanduser().resolve() / 'export-manifest.json'}"
    )


@features_app.command("audit-partitions")
@_coordinate_cli("partition_contamination_audit")
def audit_partition_contamination_command(
    train: Path = typer.Option(..., "--train", exists=True, dir_okay=False),  # noqa: B008
    validation: Path = typer.Option(..., "--validation", exists=True, dir_okay=False),  # noqa: B008
    test: Path = typer.Option(..., "--test", exists=True, dir_okay=False),  # noqa: B008
    columns_json: Path = typer.Option(  # noqa: B008
        ..., "--columns-json", exists=True, dir_okay=False
    ),  # noqa: B008
    partition_identities_json: Path = typer.Option(  # noqa: B008
        ..., "--partition-identities-json", exists=True, dir_okay=False
    ),  # noqa: B008
    target: str = typer.Option(..., "--target"),
    dataset_fingerprint: str = typer.Option(..., "--dataset-fingerprint"),
    split_identity: str = typer.Option(..., "--split-identity"),
    output: Path = typer.Option(..., "--output", dir_okay=False),  # noqa: B008
    config_json: Path | None = typer.Option(  # noqa: B008
        None, "--config", exists=True, dir_okay=False
    ),  # noqa: B008
) -> None:
    """Audit exact predictor-row repetition across existing fixed partitions.

    This reads only explicitly named predictor columns, never the target, and
    never recomputes or changes partition membership.
    """
    import re

    import pyarrow as pa
    import pyarrow.parquet as pq

    from glassbox.features.contamination import (
        ContaminationAuditConfig,
        audit_partition_contamination,
        write_contamination_audit,
    )

    if not re.fullmatch(r"[0-9a-f]{64}", dataset_fingerprint):
        raise typer.BadParameter("dataset fingerprint must be a lowercase SHA-256")
    if not re.fullmatch(r"[0-9a-f]{64}", split_identity):
        raise typer.BadParameter("split identity must be a lowercase SHA-256")
    if columns_json.stat().st_size > 1024 * 1024:
        raise typer.BadParameter("predictor columns file exceeds 1 MiB")
    if partition_identities_json.stat().st_size > 1024 * 1024:
        raise typer.BadParameter("partition identity file exceeds 1 MiB")
    if config_json is not None and config_json.stat().st_size > 1024 * 1024:
        raise typer.BadParameter("contamination config exceeds 1 MiB")
    try:
        columns = json.loads(columns_json.read_text(encoding="utf-8"))
        partition_identities = json.loads(
            partition_identities_json.read_text(encoding="utf-8")
        )
        config = ContaminationAuditConfig.model_validate(
            json.loads(config_json.read_text(encoding="utf-8"))
            if config_json is not None
            else {}
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise typer.BadParameter(f"invalid audit configuration JSON: {exc}") from exc
    if (
        not isinstance(columns, list)
        or not columns
        or not all(isinstance(item, str) for item in columns)
        or target in columns
        or len(columns) != len(set(columns))
        or len(columns) > config.max_columns
    ):
        raise typer.BadParameter(
            "columns JSON must list unique predictor names within the cap "
            "and omit target"
        )
    if (
        not isinstance(partition_identities, dict)
        or set(partition_identities) != {"train", "validation", "test"}
        or not all(
            isinstance(value, str) and value for value in partition_identities.values()
        )
    ):
        raise typer.BadParameter(
            "partition identities JSON must contain non-empty train, "
            "validation, and test identities"
        )
    partition_paths = {
        "train": train.expanduser().resolve(),
        "validation": validation.expanduser().resolve(),
        "test": test.expanduser().resolve(),
    }
    settings = Settings()
    try:
        tables = {
            name: pq.ParquetFile(path, pre_buffer=False)
            for name, path in partition_paths.items()
        }
        for name, table in tables.items():
            missing_columns = set(columns) - set(table.schema_arrow.names)
            if missing_columns:
                raise ValueError(
                    f"{name} partition is missing predictor columns: "
                    f"{sorted(missing_columns)}"
                )
        predictor_schemas = {
            tuple(
                (column, str(table.schema_arrow.field(column).type))
                for column in columns
            )
            for table in tables.values()
        }
        if len(predictor_schemas) != 1:
            raise ValueError("predictor schema differs across fixed partitions")
        total_rows = sum(int(table.metadata.num_rows) for table in tables.values())
        result: dict[str, Any]
        if total_rows > config.max_rows:
            estimated_bytes = 0
            for table in tables.values():
                fields = [table.schema_arrow.field(column) for column in columns]
                width = sum(
                    512
                    if (
                        pa.types.is_string(field.type)
                        or pa.types.is_large_string(field.type)
                        or pa.types.is_binary(field.type)
                        or pa.types.is_large_binary(field.type)
                    )
                    else 16
                    for field in fields
                )
                estimated_bytes += int(table.metadata.num_rows) * width
            estimated_peak = estimated_bytes * 2 + config.max_fingerprint_bytes
            resource_evidence: dict[str, Any] = {
                "skipped": "row cap exceeded before materialization",
                "total_rows": total_rows,
                "estimated_peak_bytes": estimated_peak,
            }
            result = {
                "schema_version": 1,
                "dataset_fingerprint": dataset_fingerprint,
                "split_identity": split_identity,
                "partition_identities": partition_identities,
                "audit_config": config.model_dump(mode="json"),
                "comparison": "predictor_only_exact_values",
                "feature_columns": columns,
                "rows_per_partition": {
                    name: int(table.metadata.num_rows) for name, table in tables.items()
                },
                "total_rows": total_rows,
                "within_partition": {
                    name: {
                        "duplicate_groups": None,
                        "duplicate_rows": None,
                        "affected_rows": None,
                    }
                    for name in tables
                },
                "cross_partition": {
                    "duplicate_groups": None,
                    "affected_rows": {name: None for name in tables},
                    "example_group_ids": [],
                },
                "skipped_checks": [
                    {
                        "check": "predictor_exact_duplicate_fingerprints",
                        "reason": (
                            f"{total_rows} rows exceed max_rows={config.max_rows}"
                        ),
                    },
                    {
                        "check": "full_record_overlap",
                        "reason": "not evaluated: target and test labels are excluded",
                    },
                ],
                "resource": resource_evidence,
                "interpretation": (
                    "No rows were changed; no duplicate finding was computed."
                ),
            }
            result["hash_algorithm"] = "sha256"
            result["collision_policy"] = (
                "digest buckets are verified by canonical row-byte equality"
            )
            result["feature_schema_identity"] = hashlib.sha256(
                json.dumps(
                    [
                        [column, str(tables["train"].schema_arrow.field(column).type)]
                        for column in columns
                    ],
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            result["integrity_sha256"] = hashlib.sha256(
                json.dumps(
                    result,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
            ).hexdigest()
        else:
            projected_uncompressed_bytes = 0
            for table in tables.values():
                selected = set(columns)
                for group_index in range(table.metadata.num_row_groups):
                    row_group = table.metadata.row_group(group_index)
                    for column_index in range(row_group.num_columns):
                        chunk = row_group.column(column_index)
                        if chunk.path_in_schema in selected:
                            projected_uncompressed_bytes += int(
                                chunk.total_uncompressed_size
                            )
            minimum_frame_estimate = total_rows * len(columns) * 16
            projected_uncompressed_bytes = max(
                projected_uncompressed_bytes, minimum_frame_estimate
            )
            estimated_peak = (
                projected_uncompressed_bytes * 3
                + config.max_fingerprint_bytes
                + 32 * 1024**2
            )
            configured_limit = int(settings.memory_gb * 1024**3 * 0.70)
            if estimated_peak > configured_limit:
                raise MemoryError(
                    f"estimated partition audit peak {estimated_peak} bytes "
                    f"exceeds 70% of configured memory limit {configured_limit} bytes"
                )
            require_estimated_headroom(
                estimated_peak,
                "partition_contamination_audit",
                home=settings.home,
                same_process=True,
            )
            frames = {
                name: table.read(columns=columns).to_pandas()
                for name, table in tables.items()
            }
            result = audit_partition_contamination(
                frames,
                feature_columns=columns,
                dataset_fingerprint=dataset_fingerprint,
                split_identity=split_identity,
                partition_identities=partition_identities,
                config=config,
            )
        output_path = output.expanduser().resolve()
        if output_path.exists():
            raise FileExistsError(f"audit output already exists: {output_path}")
        run_id: str | None = None
        with open_metadata_store_for_home(settings.home) as metadata:
            versions = metadata.find_versions_by_prefix(dataset_fingerprint)
            version_id = str(versions[0]["id"]) if len(versions) == 1 else None
            run_id = metadata.create_run(
                kind="partition_contamination_audit",
                dataset_version_id=version_id,
                code_version=__version__,
            )
            ledger = Ledger(metadata.ledger_store_for(run_id), run_id)
            artifact_sha256 = write_contamination_audit(result, output_path)
            ledger.record(
                stage="data_quality",
                subject="partition_contamination",
                decision=(
                    "skipped=resource_or_row_cap"
                    if result.get("cross_partition", {}).get("duplicate_groups") is None
                    else "measured=predictor_value_overlap"
                ),
                reasons=[str(result.get("interpretation", ""))],
                evidence={
                    "artifact_sha256": artifact_sha256,
                    "dataset_fingerprint": dataset_fingerprint,
                    "split_identity": split_identity,
                    "cross_partition": result.get("cross_partition"),
                    "within_partition": result.get("within_partition"),
                    "skipped_checks": result.get("skipped_checks"),
                },
                confidence=1.0,
                alternatives=["No row changes are performed by this audit"],
                overridable=False,
            )
            metadata.finish_run(run_id, "succeeded")
    except Exception as exc:
        raise typer.BadParameter(
            f"partition contamination audit failed: {exc}"
        ) from exc
    safe_echo(
        f"Partition audit: {result['total_rows']} predictor rows; "
        f"cross_partition_groups={result['cross_partition']['duplicate_groups']}; "
        f"artifact={output.expanduser().resolve()}"
    )


@features_app.command("evaluate")
@_coordinate_cli("feature_utility_evaluation")
def evaluate_feature_utility_command(
    plan_path: Path = typer.Option(..., "--plan", exists=True, dir_okay=False),  # noqa: B008
    dataset_path: Path = typer.Option(..., "--dataset", exists=True, dir_okay=False),  # noqa: B008
    model: str = typer.Option(..., "--model"),
    output_path: Path = typer.Option(..., "--output", file_okay=True, dir_okay=False),  # noqa: B008
) -> None:
    """Compare approved feature engineering with the same model baseline.

    Both arms execute generated training scripts and use validation metrics;
    the test lockbox is not evaluated by this command.
    """
    from glassbox.experiments.feature_utility import compare_approved_feature_utility
    from glassbox.plans import load_plan

    plan = load_plan(plan_path)
    settings = Settings()
    with open_metadata_store_for_home(settings.home) as metadata:
        versions = metadata.find_versions_by_prefix(plan.dataset.fingerprint)
        version_id = str(versions[0]["id"]) if len(versions) == 1 else None
        run_id = metadata.create_run(
            kind="feature_utility",
            dataset_version_id=version_id,
            code_version=__version__,
        )
        ledger = Ledger(metadata.ledger_store_for(run_id), run_id)
        try:
            result = compare_approved_feature_utility(
                plan, model, dataset_path, output_path
            )
            for arm, values in result["arms"].items():
                ledger.record(
                    stage="feature_utility",
                    subject=str(arm),
                    decision=f"{values.get('status', 'failed')}=validation_only",
                    reasons=(
                        [str(values["failure_reason"])]
                        if values.get("failure_reason")
                        else [
                            "Generated training evaluated the approved fixed "
                            "validation partition; test lockbox was not evaluated"
                        ]
                    ),
                    evidence={
                        "plan_identity": result["plan_identity"],
                        "config_identity": values.get("config_identity"),
                        "validation_metrics": values.get("validation_metrics"),
                        "partition_identity": values.get("partition_identity"),
                        "peak_process_tree_rss_mb": values.get(
                            "peak_process_tree_rss_mb"
                        ),
                    },
                    confidence=1.0 if values.get("status") == "succeeded" else 0.0,
                    overridable=False,
                )
            metadata.finish_run(run_id, "succeeded")
        except Exception as exc:
            ledger.record(
                stage="feature_utility",
                subject="comparison",
                decision="failed=execution",
                reasons=[str(exc)],
                evidence={"model": model, "plan_fingerprint": plan.dataset.fingerprint},
                confidence=1.0,
                overridable=False,
            )
            metadata.finish_run(run_id, "failed")
            raise typer.BadParameter(
                f"feature utility evaluation failed: {exc}"
            ) from exc
    safe_echo(
        f"Feature utility evaluation: {result['metric']}; "
        f"comparable={result['comparable']}; "
        f"delta={result['metric_difference_engineered_minus_baseline']}; "
        f"test_partition_accessed={result['test_partition_accessed']}; "
        f"artifact={output_path.expanduser().resolve()}"
    )


@features_app.command("select")
@_coordinate_cli("feature_selection")
def select_transformed_features(
    train_partition: Path = typer.Option(..., "--train", exists=True, dir_okay=False),  # noqa: B008
    state_file: Path = typer.Option(..., "--state", exists=True, dir_okay=False),  # noqa: B008
    config_file: Path = typer.Option(..., "--config", exists=True, dir_okay=False),  # noqa: B008
    target: str = typer.Option(..., "--target"),
    dataset_fingerprint: str = typer.Option(..., "--dataset-fingerprint"),
    partition_identity: str = typer.Option(..., "--partition-identity"),
    problem_type: Literal[
        "binary_classification", "multiclass_classification", "regression"
    ] = typer.Option(..., "--problem-type"),
    output: Path = typer.Option(..., "--output", dir_okay=False),  # noqa: B008
    memory_gb: float | None = typer.Option(None, "--memory-gb"),
    threads: int | None = typer.Option(None, "--threads"),
    time_minutes: float | None = typer.Option(None, "--time-minutes"),
) -> None:
    """Select features from an explicit training Parquet partition only."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    from glassbox.features import (
        FeaturePipeline,
        SelectionConfig,
        select_features,
    )

    settings = Settings()
    budget = ResourceBudget(
        memory_gb=memory_gb if memory_gb is not None else settings.memory_gb,
        threads=threads if threads is not None else settings.threads,
        time_minutes=(
            time_minutes if time_minutes is not None else settings.time_minutes
        ),
    )
    resolved_state = state_file.expanduser().resolve()
    resolved_config = config_file.expanduser().resolve()
    resolved_train = train_partition.expanduser().resolve()
    if resolved_state.stat().st_size > 32 * 1024**2:
        raise typer.BadParameter("fitted state exceeds 32 MiB")
    if resolved_config.stat().st_size > 1024 * 1024:
        raise typer.BadParameter("selection config exceeds 1 MiB")
    try:
        state_document = json.loads(resolved_state.read_text(encoding="utf-8"))
        raw_config = json.loads(resolved_config.read_text(encoding="utf-8"))
        selection_config = SelectionConfig.model_validate(raw_config)
        pipeline = FeaturePipeline.from_state_document(
            state_document, resource_budget=budget
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise typer.BadParameter(
            f"invalid fitted state or selection config: {exc}"
        ) from exc
    if not re.fullmatch(r"[0-9a-f]{64}", dataset_fingerprint):
        raise typer.BadParameter("dataset fingerprint must be a lowercase SHA-256")
    if (
        pipeline.spec.dataset_fingerprint is not None
        and pipeline.spec.dataset_fingerprint != dataset_fingerprint
    ):
        raise typer.BadParameter(
            "dataset fingerprint differs from fitted transform provenance"
        )
    if (
        pipeline.spec.split_identity is not None
        and pipeline.spec.split_identity != partition_identity
    ):
        raise typer.BadParameter(
            "partition identity differs from fitted transform provenance"
        )
    source_columns = sorted(
        {
            source
            for operation in pipeline.spec.operations
            for source in operation.sources
        }
    )
    if not source_columns or target in source_columns:
        raise typer.BadParameter(
            "fitted feature sources must exist and exclude the target"
        )
    projected = [*source_columns, target]
    try:
        parquet = pq.ParquetFile(resolved_train, pre_buffer=False)
        missing = sorted(set(projected) - set(parquet.schema_arrow.names))
    except (OSError, ValueError, pa.ArrowException) as exc:
        raise typer.BadParameter(
            f"cannot inspect training Parquet partition: {exc}"
        ) from exc
    if missing:
        raise typer.BadParameter(f"training partition is missing columns: {missing}")
    estimated_read_bytes = parquet.metadata.num_rows * len(projected) * 32
    allowed = int(budget.memory_gb * 1024**3 * 0.70)
    if estimated_read_bytes > allowed:
        raise typer.BadParameter(
            f"training partition estimate {estimated_read_bytes} bytes exceeds "
            f"70% budget limit {allowed} bytes"
        )
    destination = output.expanduser().resolve()
    if destination.exists():
        raise typer.BadParameter("output already exists; choose another path")
    try:
        frame = pq.read_table(resolved_train, columns=projected).to_pandas()
    except (OSError, ValueError, pa.ArrowException) as exc:
        raise typer.BadParameter(f"cannot read training partition: {exc}") from exc
    labels = frame.pop(target).to_numpy()
    transformed = pipeline.transform(frame[source_columns])
    del frame
    if hasattr(transformed, "to_numpy"):
        transformed = transformed.to_numpy()
    with open_metadata_store_for_home(settings.home) as metadata:
        versions = metadata.find_versions_by_prefix(dataset_fingerprint)
        version_id = str(versions[0]["id"]) if len(versions) == 1 else None
        run_id = metadata.create_run(
            kind="feature_selection",
            dataset_version_id=version_id,
            code_version=__version__,
        )
        try:
            ledger = Ledger(metadata.ledger_store_for(run_id), run_id)
            artifact = select_features(
                transformed,
                labels,
                feature_names=pipeline.output_names,
                lineage=pipeline.lineage,
                dataset_fingerprint=dataset_fingerprint,
                transformation_state_identity=pipeline.state_identity,
                partition_identity=partition_identity,
                target_column=target,
                problem_type=problem_type,
                config=selection_config,
                resource_budget=budget,
                ledger=ledger,
            )
            rendered = (
                json.dumps(
                    artifact.model_dump(mode="json"),
                    sort_keys=True,
                    ensure_ascii=False,
                    indent=2,
                    allow_nan=False,
                )
                + "\n"
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(
                prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
            )
            try:
                with os.fdopen(
                    descriptor, "w", encoding="utf-8", newline="\n"
                ) as stream:
                    stream.write(rendered)
                    stream.flush()
                    os.fsync(stream.fileno())
                publish_file_no_replace(temporary, destination)
            finally:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
            metadata.finish_run(run_id, "succeeded")
        except Exception:
            metadata.finish_run(run_id, "failed")
            raise
    safe_echo(
        f"Feature selection: {len(artifact.evaluated_features)} features; "
        f"rows={artifact.rows_evaluated}; artifact={destination}; "
        f"identity={artifact.artifact_identity}"
    )
