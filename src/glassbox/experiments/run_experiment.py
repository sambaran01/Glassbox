"""Generate and execute each model run, select on validation, evaluate test once."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, Protocol, cast

import numpy as np

from glassbox import __version__
from glassbox.artifacts.generator import generate_search_source, generate_sources
from glassbox.artifacts.package import build_package
from glassbox.artifacts.plan_aware_codegen import generate_approved_sources
from glassbox.artifacts.training_ir import compile_training_ir
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import DataError, InvalidConfigError, ResourceEstimateError
from glassbox.core.settings import Settings
from glassbox.engine.batches import verify_shard_collection
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.shards import write_parquet_shards
from glassbox.engine.types import AggSpec, DatasetRef
from glassbox.experiments.compare import compare_runs
from glassbox.ingest.hashing import dataset_hash as hash_dataset
from glassbox.ingest.hashing import parquet_schema
from glassbox.ingest.hashing import schema_hash as hash_schema
from glassbox.ingest.registry import ingest_dataset
from glassbox.ledger import Ledger
from glassbox.ledger.store import LedgerStore
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.incremental import (
    IncrementalPreprocessor,
    incremental_memory_estimate,
)
from glassbox.modeling.labels import encode_class_labels
from glassbox.modeling.preprocessing.memory import MIN_SAMPLED_ROWS
from glassbox.modeling.preprocessing.planner import (
    estimate_memory_bytes,
    plan_preprocessing,
)
from glassbox.modeling.preprocessing.spec import (
    ExcludedColumn,
    ModelFamily,
    PreprocessingConfig,
    TrainingMode,
)
from glassbox.modeling.problem import ProblemConfig, detect_problem
from glassbox.modeling.search import SearchSpec, training_fractions
from glassbox.modeling.split import (
    SplitResolution,
    SplitSpec,
    make_split,
    nested_training_sample,
    resolve_split_strategy,
)
from glassbox.modeling.trainers import default_registry
from glassbox.orchestration.columns import expand_exclusions
from glassbox.orchestration.coordinator import require_estimated_headroom
from glassbox.orchestration.runner import RunnerFailure
from glassbox.plans import PlanDocument, validate_approved_plan
from glassbox.plans.schema import executable_payload
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.ledgering import write_classification_ledger
from glassbox.provenance.artifacts import verify_execution_event_file
from glassbox.provenance.evaluation import (
    EvaluationEvidenceError,
    create_evaluation_evidence_manifest,
    package_metadata_sha256,
    verify_evaluation_evidence,
)
from glassbox.provenance.models import ExecutionProvenanceManifest
from glassbox.provenance.runtime import (
    assignment_codes,
    compute_partition_identity,
    filtering_identity,
    verify_split_assignment_file,
    write_runtime_manifest,
    write_split_assignments,
)
from glassbox.provenance.runtime import (
    sha256_file as provenance_sha256_file,
)
from glassbox.storage.local import LocalDatasetStorage


class ExperimentMetadata(Protocol):
    def create_experiment(
        self,
        *,
        run_id: str,
        dataset_version_id: str,
        task: str,
        config_json: str,
        config_hash: str,
        seed: int,
        code_version: str,
    ) -> str: ...
    def update_experiment(self, experiment_id: str, *, status: str) -> None: ...
    def add_experiment_run(
        self,
        *,
        experiment_id: str,
        model: str,
        rung: int | None,
        params_json: str,
        metrics_json: str,
        train_seconds: float | None,
        peak_rss_mb: float | None,
        status: str,
        failure_reason: str | None = None,
    ) -> int: ...
    def update_experiment_run(
        self,
        experiment_run_id: int,
        *,
        metrics_json: str,
        status: str | None = None,
        failure_reason: str | None = None,
    ) -> None: ...
    def find_versions_by_prefix(self, prefix: str) -> list[dict[str, object]]: ...
    def get_dataset_version(self, dataset_hash: str) -> dict[str, object] | None: ...
    def create_run(
        self,
        *,
        kind: str,
        dataset_version_id: str | None,
        code_version: str,
    ) -> str: ...
    def finish_run(self, run_id: str, status: str) -> None: ...
    def ledger_store_for(self, run_id: str) -> LedgerStore: ...
    def list_runs(self, experiment_id: str) -> list[dict[str, object]]: ...


Runner = Callable[..., Any]
Progress = Callable[[dict[str, object]], None]
Registration = Callable[[Any, Any, str], object]


def _code_version() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _model_spec(
    name: str,
    trainer: Any,
    profile: Any,
    problem: Any,
    budget: ResourceBudget,
    seed: int,
) -> ModelSpec:
    params = trainer.default_params(profile, budget)
    params["task"] = problem.task
    if name == "dummy" and problem.task == "regression":
        params["strategy"] = "mean"
    if name == "lightgbm":
        for key in (
            "seed",
            "feature_fraction_seed",
            "bagging_seed",
            "data_random_seed",
            "drop_seed",
            "extra_seed",
            "objective_seed",
        ):
            params[key] = seed
        params["num_threads"] = budget.threads
    return ModelSpec(
        name=name,
        params=params,
        seed=seed,
        threads=budget.threads,
        early_stopping={"enabled": name == "lightgbm", "patience": 50},
    )


def _combined_memory(
    spec: Any,
    trainer: Any,
    model: ModelSpec,
    rows: int,
    profile: Any,
    feature_engineering: Any | None = None,
) -> int:
    if feature_engineering is None:
        return int(
            max(
                estimate_memory_bytes(spec, rows, profile),
                trainer.estimate_memory_bytes(model, rows),
            )
        )
    if isinstance(feature_engineering, dict):
        from glassbox.features.execution import FeatureEngineeringConfig

        feature_engineering = FeatureEngineeringConfig.model_validate(
            feature_engineering
        )
    transform_spec = feature_engineering.transformations
    output_width = 0
    sparse_ops = 0
    source_columns: set[str] = set()
    for operation in transform_spec.operations:
        source_columns.update(operation.sources)
        if operation.type == "one_hot":
            output_width += int(operation.params.get("max_categories", 100))
            if operation.params.get("sparse", True):
                sparse_ops += 1
        elif operation.type == "hashing":
            output_width += int(operation.params.get("n_features", 8))
            sparse_ops += 1
        elif operation.type == "datetime_parts":
            output_width += len(operation.params.get("parts", []))
        else:
            output_width += 1
    output_width = min(output_width, transform_spec.max_output_features)
    model_params = dict(model.params)
    model_params["input_features"] = int(model_params.get("input_features", 0)) + (
        output_width
    )
    projected_model = model.model_copy(update={"params": model_params})
    estimate = int(
        max(
            estimate_memory_bytes(spec, rows, profile),
            trainer.estimate_memory_bytes(projected_model, rows),
        )
    )
    raw_frame_bytes = rows * max(1, len(source_columns)) * 16
    if sparse_ops:
        estimated_nonzero_per_row = min(output_width, len(transform_spec.operations))
        matrix_bytes = rows * estimated_nonzero_per_row * 12 + (rows + 1) * 4
    else:
        matrix_bytes = rows * output_width * 4
    # Include temporary conversion and state overhead; this is conservative,
    # while the existing process watchdog remains the enforcement boundary.
    feature_peak = raw_frame_bytes + matrix_bytes + matrix_bytes // 2
    return estimate + feature_peak


def _planned_feature_count(spec: Any, profile: Any) -> int:
    by_name = {column.name: column for column in profile.column_profiles}
    one_hot_width = sum(
        min(spec.low_cardinality_max, max(1, by_name[name].distinct_count or 1))
        for name in spec.categorical_low_columns
    )
    return int(
        len(spec.numeric_columns)
        + len(spec.boolean_columns)
        + 6 * len(spec.datetime_columns)
        + len(spec.categorical_high_columns)
        + len(spec.gbdt_categorical_columns)
        + len(spec.missing_indicator_columns)
        + one_hot_width
    )


def _incremental_candidate_memory(
    config: ExperimentConfig,
    profile: Any,
    validation_rows: int,
    *,
    test_rows: int = 0,
) -> int:
    """Admit the supported incremental preprocessing and validation workspace."""
    if config.model.name == "lightgbm":
        if config.lightgbm_sequence is None:
            raise InvalidConfigError("approved LightGBM plan lacks Sequence settings")
        from glassbox.modeling.lightgbm_sequence import (
            lightgbm_sequence_memory_estimate,
        )

        IncrementalPreprocessor.validate_supported(config.preprocessing)
        feature_count = len(config.preprocessing.included_columns) + len(
            config.preprocessing.missing_indicator_columns
        )
        if feature_count > config.lightgbm_sequence.max_features:
            raise InvalidConfigError(
                "LightGBM feature width exceeds the approved maximum "
                f"({feature_count} > {config.lightgbm_sequence.max_features})"
            )
        parts = lightgbm_sequence_memory_estimate(
            train_rows=int(config.sample_rows or 0),
            validation_rows=max(validation_rows, test_rows),
            feature_count=feature_count,
            target_row_bytes=16,
            settings=config.lightgbm_sequence,
        )
        estimate = sum(parts.values())
        allowed = int(config.budget.memory_gb * 1024**3 * 0.7)
        if estimate > allowed:
            raise InvalidConfigError(
                "LightGBM native Dataset/histogram estimate exceeds the 70% "
                f"admission limit ({estimate:,} > {allowed:,} bytes)"
            )
        return estimate
    if config.model.name == "xgboost":
        if config.xgboost_external_memory is None:
            raise InvalidConfigError(
                "approved XGBoost plan lacks external-memory settings"
            )
        from glassbox.modeling.xgboost_external_memory import (
            xgboost_external_memory_estimate,
        )

        IncrementalPreprocessor.validate_supported(config.preprocessing)
        feature_count = len(config.preprocessing.included_columns) + len(
            config.preprocessing.missing_indicator_columns
        )
        source_columns = {
            *config.preprocessing.included_columns,
            config.problem.target,
        }
        by_name = {column.name: column for column in profile.column_profiles}
        source_row_bytes = 0
        for name in source_columns:
            column = by_name[name]
            dtype = column.dtype.upper()
            if dtype.startswith(("VARCHAR", "CHAR", "TEXT", "STRING")):
                source_row_bytes += int((column.avg_length or 0) + 16)
            elif dtype in {"BOOLEAN", "BOOL"}:
                source_row_bytes += 2
            else:
                source_row_bytes += 9
        parts = xgboost_external_memory_estimate(
            train_rows=int(config.sample_rows or 0),
            validation_rows=max(validation_rows, test_rows),
            feature_count=feature_count,
            batch_rows=config.xgboost_external_memory.batch_rows,
            threads=config.budget.threads,
            source_row_bytes=source_row_bytes,
            settings=config.xgboost_external_memory,
            classification=config.problem.task == "binary_classification",
            memory_gb=config.budget.memory_gb,
        )
        allowed = int(config.budget.memory_gb * 2**30 * 0.70)
        if parts["estimated_peak_bytes"] > allowed:
            raise InvalidConfigError(
                "XGBoost native Dataset/histogram estimate exceeds the 70% "
                f"admission limit ({parts['estimated_peak_bytes']:,} > "
                f"{allowed:,} bytes)"
            )
        return parts["estimated_peak_bytes"]
    if config.incremental_training is None:
        raise InvalidConfigError("approved out-of-core plan lacks incremental settings")
    IncrementalPreprocessor.validate_supported(config.preprocessing)
    by_name = {column.name: column for column in profile.column_profiles}
    source_names = {
        *config.preprocessing.included_columns,
        config.problem.target,
    }
    source_row_bytes = 0
    for name in source_names:
        column = by_name[name]
        dtype = column.dtype.upper()
        if dtype.startswith(("VARCHAR", "CHAR", "TEXT", "STRING")):
            source_row_bytes += int((column.avg_length or 0) + 16)
        elif dtype in {"BOOLEAN", "BOOL"}:
            source_row_bytes += 2
        else:
            source_row_bytes += 9
    parts = incremental_memory_estimate(
        config.preprocessing,
        batch_rows=config.incremental_training.batch_rows,
        source_row_bytes=source_row_bytes,
        budget=config.budget,
        validation_rows=max(validation_rows, test_rows),
        feature_count=(
            len(config.preprocessing.included_columns)
            + len(config.preprocessing.missing_indicator_columns)
        ),
        classification=config.problem.task == "binary_classification",
        score_fraction=config.incremental_training.validation_score_memory_fraction,
    )
    return 320 * 1024**2 + sum(parts.values())


def _out_of_core_batch_rows(config: ExperimentConfig) -> int:
    """Return approved shard granularity for the selected OOC trainer."""
    if config.incremental_training is not None:
        return config.incremental_training.batch_rows
    if config.lightgbm_sequence is not None:
        return config.lightgbm_sequence.batch_rows
    if config.xgboost_external_memory is not None:
        return config.xgboost_external_memory.batch_rows
    raise InvalidConfigError("approved out-of-core trainer settings are missing")


def _select_shared_rows(
    candidates: list[dict[str, Any]],
    requested_rows: int,
    budget: ResourceBudget,
    profile: Any,
    ledger: Ledger,
) -> tuple[int, str]:
    allowed = int(budget.memory_gb * 1024**3 * 0.7)
    minimum = min(MIN_SAMPLED_ROWS, requested_rows)
    estimates: dict[str, int] = {}

    def fits(rows: int) -> bool:
        return all(
            _combined_memory(
                item["preprocessing"],
                item["trainer"],
                item["model"],
                rows,
                profile,
                item.get("feature_engineering"),
            )
            <= allowed
            for item in candidates
        )

    for item in candidates:
        estimates[item["model"].name] = _combined_memory(
            item["preprocessing"],
            item["trainer"],
            item["model"],
            minimum,
            profile,
            item.get("feature_engineering"),
        )
    if not fits(minimum):
        rejected = [
            item
            for item in candidates
            if _combined_memory(
                item["preprocessing"],
                item["trainer"],
                item["model"],
                minimum,
                profile,
                item.get("feature_engineering"),
            )
            > allowed
        ]
        for item in rejected:
            ledger.record(
                stage="model_selection",
                subject=item["model"].name,
                decision="rejected=shared_sample_minimum_exceeds_budget",
                reasons=[
                    "Trainer cannot fit the minimum shared sample; "
                    "remaining models retain their size"
                ],
                evidence={
                    "minimum_rows": minimum,
                    "estimated_peak_bytes": estimates[item["model"].name],
                    "allowed_bytes": allowed,
                },
            )
        candidates[:] = [item for item in candidates if item not in rejected]
        if not candidates:
            raise ResourceEstimateError(
                f"No trainer fits {minimum:,} rows within {allowed:,} bytes; "
                "out-of-core training arrives in M4"
            )
        estimates = {
            item["model"].name: _combined_memory(
                item["preprocessing"],
                item["trainer"],
                item["model"],
                minimum,
                profile,
                item.get("feature_engineering"),
            )
            for item in candidates
        }
        if not fits(minimum):
            raise ResourceEstimateError(
                "The remaining trainer set cannot fit the minimum shared sample"
            )
    low, high = minimum, requested_rows
    while low < high:
        mid = (low + high + 1) // 2
        if fits(mid):
            low = mid
        else:
            high = mid - 1
    mode = "IN_MEMORY" if low == requested_rows else "SAMPLED"
    chosen_estimates = {
        item["model"].name: _combined_memory(
            item["preprocessing"],
            item["trainer"],
            item["model"],
            low,
            profile,
            item.get("feature_engineering"),
        )
        for item in candidates
    }
    ledger.record(
        stage="training_mode",
        subject="shared_train_rows",
        decision=f"rows={low}; mode={mode}",
        reasons=[
            "All selected models use the same deterministic nested train sample "
            "sized to fit the highest per-model estimate"
        ],
        evidence={
            "estimates_by_trainer_bytes": chosen_estimates,
            "estimates_at_minimum_bytes": estimates,
            "rows_requested": requested_rows,
            "rows_used": low,
            "allowed_peak_bytes": allowed,
            "sampling_method": "nested_stratified" if mode == "SAMPLED" else "none",
        },
        confidence=1.0,
        overridable=False,
    )
    return low, mode


def run_experiment(
    path_or_prefix: str | Path,
    *,
    target: str,
    metadata: ExperimentMetadata,
    settings: Settings,
    budget: ResourceBudget,
    runner: Runner,
    register: Registration,
    models: list[str] | None = None,
    excludes: list[str] | None = None,
    split_spec: SplitSpec | None = None,
    exclude_patterns: list[str] | None = None,
    exclude_file: Path | None = None,
    includes: list[str] | None = None,
    seed: int = 42,
    search_spec: SearchSpec | None = None,
    out: str | Path | None = None,
    on_progress: Progress | None = None,
    approved_plan: PlanDocument | None = None,
) -> dict[str, Any]:
    """Execute generated model programs, compare validation scores and package."""
    started = time.perf_counter()
    plan_identity: str | None = None
    approved_configurations: dict[str, ExperimentConfig] = {}
    if approved_plan is not None:
        plan_identity = validate_approved_plan(approved_plan)
        approved_configurations = approved_plan.configurations
        first_config = next(iter(approved_configurations.values()))
        if target != first_config.problem.target:
            raise InvalidConfigError("run target differs from the approved plan")
        if budget != first_config.budget:
            raise InvalidConfigError("runtime budget differs from the approved plan")
        if seed != first_config.seed:
            raise InvalidConfigError("runtime seed differs from the approved plan")
        if models is not None and set(models) != set(approved_configurations):
            raise InvalidConfigError(
                "runtime candidate selection differs from the approved plan"
            )
        if Path(path_or_prefix).is_file():
            raise InvalidConfigError(
                "approved plans require their registered dataset reference, "
                "not a source file"
            )
        planned_budgets = {
            config.budget.model_dump_json()
            for config in approved_configurations.values()
        }
        planned_search = {
            config.search.model_dump_json()
            for config in approved_configurations.values()
        }
        planned_seeds = {config.seed for config in approved_configurations.values()}
        if (
            len(planned_budgets) != 1
            or len(planned_search) != 1
            or len(planned_seeds) != 1
        ):
            raise InvalidConfigError(
                "approved candidate configurations disagree on shared settings"
            )
        budget = first_config.budget
        approved_search = first_config.search
        if search_spec is not None and approved_search != search_spec:
            raise InvalidConfigError(
                "runtime search settings differ from the approved plan"
            )
        selected_search = approved_search
        seed = next(iter(planned_seeds))
        planned_split = first_config.split
        if any(
            config.split != planned_split for config in approved_configurations.values()
        ):
            raise InvalidConfigError(
                "approved candidates disagree on split configuration"
            )
        if split_spec is not None and split_spec != planned_split:
            raise InvalidConfigError(
                "runtime split settings differ from the approved plan"
            )
        split_spec = planned_split
        models = list(approved_configurations)
    else:
        selected_search = search_spec or SearchSpec(seed=seed)
    timings: dict[str, float] = {}
    storage = LocalDatasetStorage(settings.home)
    candidate_path = Path(path_or_prefix)
    if candidate_path.is_file():
        setup_started = time.perf_counter()
        report = ingest_dataset(candidate_path, storage, settings, budget)
        register(
            metadata,
            report,
            str(storage.dataset_path(report.dataset_hash)),
        )
        version = metadata.get_dataset_version(report.dataset_hash)
        if version is None:
            raise DataError("Registered dataset version could not be read back")
        dataset_hash = report.dataset_hash
        timings["ingest_and_register"] = time.perf_counter() - setup_started
    else:
        prefix = str(path_or_prefix)
        if len(prefix) < 8 or any(ch not in "0123456789abcdefABCDEF" for ch in prefix):
            raise DataError(
                "Dataset prefix must contain at least 8 hexadecimal characters"
            )
        matches = metadata.find_versions_by_prefix(prefix.lower())
        if len(matches) != 1:
            raise DataError("Dataset prefix is unknown or ambiguous")
        version = matches[0]
        dataset_hash = str(version["dataset_hash"])
    version_id = str(version.get("id", version.get("dataset_version_id", "")))
    schema_identity = str(version["schema_hash"])
    if approved_plan is not None:
        if dataset_hash != approved_plan.dataset.fingerprint:
            raise InvalidConfigError(
                "registered dataset fingerprint differs from the approved plan"
            )
        if schema_identity != approved_plan.dataset.schema_fingerprint:
            raise InvalidConfigError(
                "registered dataset schema differs from the approved plan"
            )
        for name, config in approved_configurations.items():
            if (
                config.dataset_hash != dataset_hash
                or config.schema_hash != schema_identity
            ):
                raise InvalidConfigError(
                    f"approved {name} configuration belongs to another dataset"
                )
    dataset = DatasetRef(path=storage.dataset_path(dataset_hash) / "data.parquet")
    code_version = _code_version()
    if approved_plan is not None and any(
        config.code_version != code_version
        for config in approved_configurations.values()
    ):
        raise InvalidConfigError(
            "approved plan was generated by a different code revision; "
            "regenerate and reapprove"
        )
    run_id = metadata.create_run(
        kind="experiment", dataset_version_id=version_id, code_version=code_version
    )
    ledger = Ledger(metadata.ledger_store_for(run_id), run_id)
    base_dir = (settings.home / "experiments").resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    experiment_dir: Path | None = None
    experiment_id: str | None = None
    try:
        profile_started = time.perf_counter()
        with DuckDBEngine(budget, settings.home / "tmp", settings=settings) as engine:
            profile = profile_dataset(
                engine,
                dataset,
                ledger,
                ProfilerConfig(),
                budget,
                storage=storage,
                dataset_hash=dataset_hash,
                schema_hash=schema_identity,
            )
            if approved_plan is None:
                classifications = classify_columns(
                    profile,
                    ClassifierConfig(),
                    target=target,
                    engine=engine,
                    dataset_ref=dataset,
                    storage=storage,
                )
                profile = write_classification_ledger(
                    ledger, profile, classifications, engine, dataset, storage=storage
                )
            else:
                classifications = []
            excludes, exclusion_warnings = expand_exclusions(
                [column.name for column in profile.column_profiles],
                explicit=excludes,
                patterns=exclude_patterns,
                exclude_file=exclude_file,
                target=target,
            )
            for warning in exclusion_warnings:
                ledger.record(
                    stage="preprocessing",
                    subject="exclusion_pattern",
                    decision="warning=no_match",
                    reasons=[warning],
                    evidence={"patterns": exclude_patterns or []},
                )
            if approved_plan is None:
                counts = engine.aggregate(
                    dataset,
                    [AggSpec(func="count", column=target, alias="count")],
                    group_by=[target],
                )
                target_counts = {
                    (None if row[target] is None else str(row[target])): int(
                        row["count"]
                    )
                    for row in counts.to_pylist()
                    if row[target] is None or str(row[target]).strip() != ""
                }
                problem = detect_problem(
                    profile,
                    classifications,
                    target,
                    ledger=ledger,
                    config=ProblemConfig(),
                    target_counts=target_counts,
                )
                selected_split = split_spec or SplitSpec(seed=seed)
            else:
                problem = next(iter(approved_configurations.values())).problem
                selected_split = next(iter(approved_configurations.values())).split
            split_columns = [target]
            if selected_split.timestamp_column:
                split_columns.append(selected_split.timestamp_column)
            if selected_split.group_column:
                split_columns.append(selected_split.group_column)
            label_table = engine.to_arrow(
                dataset, columns=list(dict.fromkeys(split_columns))
            ).to_pandas()
            series = label_table[target]
            label_mask = series.notna()
            if series.dtype == object or str(series.dtype).startswith("string"):
                label_mask &= series.astype("string").str.strip().ne("")
            non_null_rows = np.flatnonzero(label_mask.to_numpy()).astype(np.int64)
            labels = series.loc[label_mask].to_numpy()
            timestamps = (
                label_table.loc[label_mask, selected_split.timestamp_column].to_numpy()
                if selected_split.timestamp_column
                else None
            )
            groups = (
                label_table.loc[label_mask, selected_split.group_column].to_numpy()
                if selected_split.group_column
                else None
            )
            if approved_plan is None:
                split_resolution = resolve_split_strategy(
                    labels, selected_split, task=problem.task, ledger=ledger
                )
            else:
                split_resolution = SplitResolution(
                    spec=selected_split,
                    reasons=("Using the validated approved split configuration",),
                )
                ledger.record(
                    stage="approved_plan",
                    subject="split",
                    decision=f"executed={selected_split.strategy}",
                    reasons=[
                        "Split strategy and parameters were read from the approved plan"
                    ],
                    evidence={
                        "plan_identity": plan_identity,
                        **selected_split.model_dump(mode="json"),
                    },
                    actor="system",
                    overridable=False,
                )
            split = make_split(
                labels,
                split_resolution.spec,
                run_id=run_id,
                timestamps=timestamps,
                groups=groups,
            )
        timings["profile_and_problem_detection"] = time.perf_counter() - profile_started
        builtin_names = {
            "dummy",
            "logistic",
            "lightgbm",
            "random_forest",
            "hist_gradient_boosting",
            "sgd_classifier",
            "sgd_regressor",
            "xgboost",
        }
        selected_model_names = (
            set(approved_configurations)
            if approved_plan is not None
            else set(models or ["dummy", "logistic", "lightgbm"])
        )
        plugin_names = sorted(selected_model_names - builtin_names)
        if plugin_names and approved_plan is None:
            raise InvalidConfigError(
                "trainer plugins require an explicitly approved plan"
            )
        if len(plugin_names) > 1:
            raise InvalidConfigError(
                "a run may select at most one trainer plugin per approved plan"
            )
        registry = default_registry(plugin_id=plugin_names[0] if plugin_names else None)
        planning_started = time.perf_counter()
        requested_names = (
            []
            if approved_plan is not None
            else (models or ["dummy", "logistic", "lightgbm"])
        )
        if approved_plan is None and set(requested_names) & {
            "sgd_classifier",
            "sgd_regressor",
        }:
            raise InvalidConfigError(
                "SGD models require an approved OUT_OF_CORE plan; create one with "
                "'glassbox plan --model sgd_classifier|sgd_regressor', validate it, "
                "and approve it before execution"
            )
        candidates: list[dict[str, Any]] = []
        candidate_eligibility: dict[str, dict[str, Any]] = {}
        family_plan: dict[str, Any] = {}
        for name in requested_names:
            try:
                trainer = registry.get(name)
            except KeyError:
                candidate_eligibility[name] = {
                    "status": "rejected",
                    "reason": "trainer_not_registered",
                }
                ledger.record(
                    stage="model_selection",
                    subject=name,
                    decision="rejected=not_implemented",
                    reasons=["Trainer is not registered"],
                    evidence={"name": name},
                )
                continue
            eligibility = trainer.eligible(profile, problem, budget)
            if not eligibility.ok:
                candidate_eligibility[name] = {
                    "status": "rejected",
                    "reason": "trainer_ineligible",
                    "evidence": eligibility.reasons,
                }
                ledger.record(
                    stage="model_selection",
                    subject=name,
                    decision="rejected=ineligible",
                    reasons=eligibility.reasons,
                    evidence={"task": problem.task, "rows": profile.rows},
                )
                continue
            family: ModelFamily = "gbdt" if trainer.family == "gbdt" else "linear"
            preprocessing = family_plan.get(family)
            if preprocessing is None:
                overrides: dict[str, str | bool] = {
                    column: "exclude" for column in (excludes or [])
                }
                overrides.update({column: "include" for column in (includes or [])})
                preprocessing = plan_preprocessing(
                    profile,
                    classifications,
                    problem,
                    family,
                    PreprocessingConfig(),
                    overrides=overrides,
                    ledger=ledger,
                )
                family_plan[family] = preprocessing
            model = _model_spec(name, trainer, profile, problem, budget, seed)
            if name == "dummy":
                preprocessing = preprocessing.model_copy(
                    update={
                        "included_columns": [],
                        "excluded_columns": [
                            *preprocessing.excluded_columns,
                            *[
                                ExcludedColumn(
                                    name=column,
                                    reason="Dummy baseline ignores predictor features",
                                )
                                for column in preprocessing.included_columns
                            ],
                        ],
                        "numeric_columns": [],
                        "boolean_columns": [],
                        "categorical_low_columns": [],
                        "categorical_high_columns": [],
                        "datetime_columns": [],
                        "gbdt_categorical_columns": [],
                        "missing_indicator_columns": [],
                        "feature_use_reason": (
                            "Dummy estimator ignores predictor feature values"
                        ),
                    }
                )
            model = model.model_copy(
                update={
                    "params": {
                        **model.params,
                        "input_features": _planned_feature_count(
                            preprocessing, profile
                        ),
                        "dataset_rows": profile.rows,
                    }
                }
            )
            candidates.append(
                {
                    "trainer": trainer,
                    "model": model,
                    "preprocessing": preprocessing,
                    "family": family,
                    "feature_engineering": None,
                }
            )
            candidate_eligibility[name] = {
                "status": "eligible",
                "reasons": eligibility.reasons,
                "task": problem.task,
            }
            ledger.record(
                stage="model_search",
                subject=name,
                decision="eligible=task_and_resources",
                reasons=eligibility.reasons,
                evidence={"task": problem.task, "rows": profile.rows},
            )
        if approved_plan is not None:
            for name, config in approved_configurations.items():
                trainer = registry.get(name)
                eligibility = trainer.eligible(profile, problem, budget)
                if not eligibility.ok:
                    raise ResourceEstimateError(
                        f"approved candidate {name!r} is no longer eligible: "
                        + "; ".join(eligibility.reasons)
                    )
                if config.model.name != name:
                    raise InvalidConfigError(
                        f"approved candidate name does not match model config: {name}"
                    )
                candidates.append(
                    {
                        "trainer": trainer,
                        "model": config.model,
                        "preprocessing": config.preprocessing,
                        "family": config.preprocessing.model_family,
                        "feature_engineering": config.feature_engineering,
                        "config": config,
                    }
                )
                candidate_eligibility[name] = {
                    "status": "eligible",
                    "reasons": ["Validated against the approved candidate config"],
                    "task": problem.task,
                }
                if config.training_mode == "OUT_OF_CORE" and name != "dummy":
                    if not trainer.supports_out_of_core:
                        raise InvalidConfigError(
                            f"approved trainer {name!r} does not support "
                            "out-of-core mode"
                        )
                    _incremental_candidate_memory(
                        config,
                        profile,
                        len(split.valid_indices),
                        test_rows=split.test_set.count,
                    )
                ledger.record(
                    stage="approved_plan",
                    subject=name,
                    decision="executed=approved_candidate",
                    reasons=["Candidate settings came from the approved plan"],
                    evidence={
                        "plan_identity": plan_identity,
                        "config_hash": config.config_hash,
                    },
                    overridable=False,
                )
        # One approved OOC trainer config can expand only through a named,
        # bounded built-in parameter space. Each trial receives a stable ID;
        # its generated training script still embeds the same trainer family,
        # dataset, split, preprocessing and resource limits.
        if (
            approved_plan is not None
            and selected_search.strategy == "successive_halving"
            and candidates
            and candidates[0]["config"].training_mode == "OUT_OF_CORE"
        ):
            from glassbox.modeling.search import out_of_core_parameter_candidates

            base = candidates[0]
            model_name = base["model"].name
            param_sets = out_of_core_parameter_candidates(
                model_name,
                maximum=selected_search.max_candidates,
                seed=selected_search.seed,
            )
            expanded: list[dict[str, Any]] = []
            for index, params in enumerate(param_sets, start=1):
                config = base["config"]
                trial_config = config
                if config.incremental_training is not None:
                    optimizer = {
                        key: value
                        for key, value in params.items()
                        if key in {"alpha", "penalty", "learning_rate", "eta0"}
                    }
                    trial_config = config.model_copy(
                        update={
                            "incremental_training": (
                                config.incremental_training.model_copy(update=optimizer)
                            )
                        }
                    )
                trial_model = (
                    config.model.model_copy(
                        update={"params": {**config.model.params, **params}}
                    )
                    if config.incremental_training is None
                    else config.model
                )
                trial_config = trial_config.model_copy(update={"model": trial_model})
                trial_id = f"t{index:02d}"
                expanded.append(
                    {
                        **base,
                        "candidate_id": trial_id,
                        "model": trial_model,
                        "config": trial_config,
                    }
                )
                candidate_eligibility[trial_id] = {
                    "status": "eligible",
                    "reasons": ["selected from the approved bounded parameter grid"],
                    "task": problem.task,
                    "base_model": model_name,
                    "parameters": params,
                }
                ledger.record(
                    stage="model_search",
                    subject=trial_id,
                    decision="generated=approved_parameter_grid",
                    reasons=[
                        "Trial parameters came from the named finite OOC search space"
                    ],
                    evidence={
                        "parameter_space": selected_search.out_of_core_parameter_space,
                        "seed": selected_search.seed,
                        "parameters": params,
                        "trial_config_hash": trial_config.config_hash,
                    },
                )
            candidates = expanded
        has_dummy = any(item["model"].name == "dummy" for item in candidates)
        incremental_only = (
            approved_plan is not None
            and bool(candidates)
            and all(
                approved_plan.configurations[item["model"].name].training_mode
                == "OUT_OF_CORE"
                for item in candidates
            )
        )
        if not has_dummy and not incremental_only:
            raise InvalidConfigError("The dummy baseline must be selected and eligible")
        if len(candidates) > selected_search.max_candidates:
            if approved_plan is not None:
                raise InvalidConfigError(
                    "approved candidate count exceeds its approved search cap"
                )
            ordered = sorted(candidates, key=lambda item: item["model"].name)
            dummy = next(item for item in ordered if item["model"].name == "dummy")
            limited = [dummy] + [item for item in ordered if item is not dummy][
                : selected_search.max_candidates - 1
            ]
            omitted = {item["model"].name for item in candidates} - {
                item["model"].name for item in limited
            }
            for name in sorted(omitted):
                candidate_eligibility[name] = {
                    "status": "rejected",
                    "reason": "candidate_limit",
                    "max_candidates": selected_search.max_candidates,
                }
                ledger.record(
                    stage="model_search",
                    subject=name,
                    decision="rejected=candidate_limit",
                    reasons=["Candidate was outside the configured search cap"],
                    evidence={"max_candidates": selected_search.max_candidates},
                )
            candidates = limited
        if approved_plan is None:
            rows_used, selected_mode = _select_shared_rows(
                candidates, len(split.train_indices), budget, profile, ledger
            )
        else:
            planned_rows = {
                config.sample_rows for config in approved_configurations.values()
            }
            planned_modes = {
                config.training_mode for config in approved_configurations.values()
            }
            if len(planned_rows) != 1 or len(planned_modes) != 1:
                raise InvalidConfigError(
                    "approved candidates disagree on sample rows or training mode"
                )
            planned_row_count = next(iter(planned_rows))
            selected_mode = next(iter(planned_modes))
            if (
                planned_row_count is None
                or planned_row_count < 1
                or planned_row_count > len(split.train_indices)
            ):
                raise InvalidConfigError(
                    "approved training row count is invalid for the resolved split"
                )
            rows_used = planned_row_count
            allowed = int(budget.memory_gb * 1024**3 * 0.7)
            for item in candidates:
                config = item["config"]
                if selected_mode == "OUT_OF_CORE" and item["model"].name != "dummy":
                    estimate = _incremental_candidate_memory(
                        config,
                        profile,
                        len(split.valid_indices),
                        test_rows=split.test_set.count,
                    )
                else:
                    estimate = _combined_memory(
                        item["preprocessing"],
                        item["trainer"],
                        item["model"],
                        rows_used,
                        profile,
                        item.get("feature_engineering"),
                    )
                if estimate > allowed:
                    raise ResourceEstimateError(
                        f"approved candidate {item['model'].name!r} estimates "
                        f"{estimate:,} bytes; allowed 70% is {allowed:,}; revise "
                        "and reapprove the plan"
                    )
            ledger.record(
                stage="approved_plan",
                subject="training_rows",
                decision=f"executed={rows_used}; mode={selected_mode}",
                reasons=[
                    "Approved sample size and mode passed current memory estimates"
                ],
                evidence={
                    "plan_identity": plan_identity,
                    "rows_used": rows_used,
                    "estimated_allowed_bytes": allowed,
                },
                overridable=False,
            )
        selected_candidate_names = {
            str(item.get("candidate_id", item["model"].name)) for item in candidates
        }
        for name in candidate_eligibility:
            if (
                candidate_eligibility[name]["status"] == "eligible"
                and name not in selected_candidate_names
            ):
                candidate_eligibility[name] = {
                    "status": "rejected",
                    "reason": "shared_sample_minimum_exceeds_budget",
                }
        estimated_peaks = [
            (
                _incremental_candidate_memory(
                    item["config"],
                    profile,
                    len(split.valid_indices),
                    test_rows=split.test_set.count,
                )
                if selected_mode == "OUT_OF_CORE" and item["model"].name != "dummy"
                else _combined_memory(
                    item["preprocessing"],
                    item["trainer"],
                    item["model"],
                    rows_used,
                    profile,
                    item.get("feature_engineering"),
                )
            )
            for item in candidates
        ]
        require_estimated_headroom(
            max(estimated_peaks), "experiment training", home=settings.home
        )
        training_mode = cast(TrainingMode, selected_mode)
        timings["planning"] = time.perf_counter() - planning_started
        configurations: dict[str, ExperimentConfig] = {}
        if approved_plan is not None:
            configurations = dict(approved_configurations)
        else:
            for item in candidates:
                configurations[item["model"].name] = ExperimentConfig(
                    dataset_hash=dataset_hash,
                    schema_hash=schema_identity,
                    problem=problem,
                    split=split_resolution.spec,
                    preprocessing=item["preprocessing"].model_copy(
                        update={"training_mode": training_mode}
                    ),
                    training_mode=training_mode,
                    sample_rows=rows_used,
                    sample_seed=seed,
                    model=item["model"],
                    search=selected_search,
                    budget=budget,
                    seed=seed,
                    primary_metric=problem.primary_metric,
                    glassbox_version=__version__,
                    code_version=code_version,
                )
        parent_config = {
            name: config.model_dump(mode="json")
            for name, config in configurations.items()
        }
        parent_json = json.dumps(
            parent_config, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        parent_hash = hashlib.sha256(parent_json.encode("utf-8")).hexdigest()
        experiment_id = metadata.create_experiment(
            run_id=run_id,
            dataset_version_id=version_id,
            task=problem.task,
            config_json=parent_json,
            config_hash=parent_hash,
            seed=seed,
            code_version=code_version,
        )
        experiment_dir = (base_dir / experiment_id).resolve()
        if not experiment_dir.is_relative_to(base_dir):
            raise DataError("Experiment path escaped GLASSBOX_HOME/experiments")
        experiment_dir.mkdir(parents=True, exist_ok=False)
        ledger.record(
            stage="experiment",
            subject=experiment_id,
            decision="started",
            reasons=["Generated sources will be trained in monitored subprocesses"],
            evidence={
                "models": list(configurations),
                "shared_train_rows": rows_used,
                "training_mode": training_mode,
            },
        )
        if approved_plan is not None:
            ledger.record(
                stage="approved_plan",
                subject=experiment_id,
                decision="approval_accepted",
                reasons=[
                    "The canonical plan hash and registered dataset identity were "
                    "validated before generated training subprocesses"
                ],
                evidence={
                    "plan_identity": plan_identity,
                    "approval_identity": approved_plan.approval.approval_identity,
                    "dataset_fingerprint": dataset_hash,
                    "schema_fingerprint": schema_identity,
                },
                overridable=False,
            )
            for override in approved_plan.overrides:
                ledger.record(
                    stage="plan_override",
                    subject=override.field,
                    decision="user_override_applied",
                    reasons=[override.reason],
                    evidence={
                        "previous_value": override.previous_value,
                        "new_value": override.new_value,
                        "plan_identity": plan_identity,
                    },
                    actor="user",
                    reason_for_override=override.reason,
                    overridable=False,
                )
        run_records: list[dict[str, Any]] = []
        work: dict[str, tuple[Path, Path, ExperimentConfig, int]] = {}
        generator_records: dict[str, dict[str, Any]] = {}
        search_execution: dict[str, Any] | None = None
        search_bundle_source_files: dict[str, str] = {}
        search_bundle_additional_files: dict[str, str] = {}
        search_plan_json: str | None = None
        search_output_dir: Path | None = None
        verification_started = time.perf_counter()
        actual_schema = parquet_schema(dataset.path)
        actual_schema_hash = hash_schema(actual_schema)
        actual_dataset_hash = hash_dataset(dataset.path)
        if actual_schema_hash != schema_identity or actual_dataset_hash != dataset_hash:
            raise DataError(
                "Dataset hash or schema hash changed before model execution"
            )
        if (
            approved_plan is not None
            and [str(column["name"]) for column in actual_schema]
            != approved_plan.dataset.columns
        ):
            raise DataError(
                "Dataset columns differ from the approved plan; regenerate "
                "and reapprove"
            )
        timings["dataset_hash_verification"] = (
            time.perf_counter() - verification_started
        )
        ledger.record(
            stage="experiment",
            subject="dataset_hash_verification",
            decision="verified_once_by_runner",
            reasons=[
                "The runner verified dataset and schema hashes before launching models"
            ],
            evidence={
                "dataset_hash": actual_dataset_hash,
                "schema_hash": actual_schema_hash,
                "seconds": timings["dataset_hash_verification"],
            },
        )
        search_fractions = (
            training_fractions(selected_search)
            if selected_search.strategy == "successive_halving"
            else [1.0]
        )
        validation_partition_digest = hashlib.sha256()
        validation_partition_digest.update(dataset_hash.encode("utf-8"))
        validation_partition_digest.update(
            json.dumps(
                split_resolution.spec.model_dump(mode="json"),
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        validation_partition_digest.update(split.train_indices.tobytes())
        validation_partition_digest.update(split.valid_indices.tobytes())
        out_of_core_sources: dict[str, Path] = {}
        out_of_core_source_identities: dict[str, str] = {}
        out_of_core_split_identity: str | None = None
        test_compact_indices_for_provenance: np.ndarray[Any, Any] | None = None
        if training_mode == "OUT_OF_CORE":
            if rows_used != len(split.train_indices):
                raise InvalidConfigError(
                    "OUT_OF_CORE mode requires the complete approved training partition"
                )
            if any(
                config.training_mode != "OUT_OF_CORE"
                for config in configurations.values()
            ):
                raise InvalidConfigError(
                    "approved candidates disagree on out-of-core execution mode"
                )
            split_digest = hashlib.sha256()
            split_digest.update(dataset_hash.encode("ascii"))
            split_digest.update(
                json.dumps(
                    split_resolution.spec.model_dump(mode="json"),
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            )
            for role, indices in (
                ("train", split.train_indices),
                ("validation", split.valid_indices),
            ):
                split_digest.update(role.encode("ascii"))
                split_digest.update(np.asarray(indices, dtype=np.int64).tobytes())
            split_digest.update(b"test")
            split_digest.update(split.test_set.identity_digest.encode("ascii"))
            out_of_core_split_identity = split_digest.hexdigest()
            ooc_root = experiment_dir / "out_of_core_partitions"
            shard_rows = 100_000
            shard_batch_rows = min(
                _out_of_core_batch_rows(config)
                for config in configurations.values()
                if config.incremental_training is not None
                or config.lightgbm_sequence is not None
                or config.xgboost_external_memory is not None
            )
            for role, split_indices_for_role in (
                ("train", split.train_indices),
                ("validation", split.valid_indices),
            ):
                source_indices = non_null_rows[split_indices_for_role]
                role_digest = hashlib.sha256()
                role_digest.update(out_of_core_split_identity.encode("ascii"))
                role_digest.update(role.encode("ascii"))
                role_digest.update(source_indices.tobytes())
                role_identity = role_digest.hexdigest()
                destination = ooc_root / role
                write_parquet_shards(
                    dataset,
                    destination,
                    dataset_fingerprint=dataset_hash,
                    split_identity=out_of_core_split_identity,
                    partition_role=role,
                    partition_identity=role_identity,
                    budget=budget,
                    rows_per_shard=shard_rows,
                    batch_rows=shard_batch_rows,
                    max_batch_bytes=16 * 1024**2,
                    row_indices=source_indices,
                )
                out_of_core_sources[role] = destination
                out_of_core_source_identities[role] = verify_shard_collection(
                    destination,
                    budget=budget,
                    expected_dataset_fingerprint=dataset_hash,
                    expected_split_identity=out_of_core_split_identity,
                ).partition_identity
            ledger.record(
                stage="out_of_core",
                subject=experiment_id,
                decision="admitted=verified_train_validation_shards",
                reasons=[
                    "Existing split membership was written to ordered shards; no "
                    "split was recomputed and the test lockbox was not opened"
                ],
                evidence={
                    "split_identity": out_of_core_split_identity,
                    "train_rows": len(split.train_indices),
                    "validation_rows": len(split.valid_indices),
                    "train_source_identity": out_of_core_source_identities["train"],
                    "validation_source_identity": out_of_core_source_identities[
                        "validation"
                    ],
                },
                confidence=1.0,
                overridable=False,
            )
        ledger.record(
            stage="model_search",
            subject=experiment_id,
            decision=f"strategy={selected_search.strategy}",
            reasons=["Search choices are frozen into each generated candidate config"],
            evidence={
                **selected_search.model_dump(mode="json"),
                "training_fractions": search_fractions,
                "primary_metric": problem.primary_metric,
                "metric_direction": problem.metric_direction,
                "validation_partition_identity": (
                    validation_partition_digest.hexdigest()
                ),
            },
        )
        if selected_search.strategy == "successive_halving":
            search_bundle_dir = experiment_dir / "search_bundle"
            search_bundle_dir.mkdir(parents=True, exist_ok=True)
            plan_candidates: dict[str, Any] = {}
            stage_configs: dict[str, list[ExperimentConfig]] = {}
            for item in candidates:
                name = str(item.get("candidate_id", item["model"].name))
                plan_stages: list[dict[str, Any]] = []
                stage_configs[name] = []
                for rung, fraction in enumerate(search_fractions):
                    base_config = item.get("config", configurations[item["model"].name])
                    ooc_search = base_config.training_mode == "OUT_OF_CORE"
                    round_rows = (
                        rows_used
                        if ooc_search
                        else max(1, min(rows_used, int(rows_used * fraction)))
                    )
                    updates: dict[str, Any] = {"sample_rows": round_rows}
                    if ooc_search and base_config.incremental_training is not None:
                        max_epochs = base_config.incremental_training.epochs
                        updates["incremental_training"] = (
                            base_config.incremental_training.model_copy(
                                update={
                                    "epochs": max(
                                        1,
                                        min(
                                            max_epochs, math.ceil(max_epochs * fraction)
                                        ),
                                    )
                                }
                            )
                        )
                    config = base_config.model_copy(update=updates)
                    if ooc_search and (
                        config.lightgbm_sequence is not None
                        or config.xgboost_external_memory is not None
                    ):
                        maximum_rounds = int(
                            config.model.params.get("n_estimators", 100)
                        )
                        round_count = max(
                            1, min(maximum_rounds, math.ceil(maximum_rounds * fraction))
                        )
                        config = config.model_copy(
                            update={
                                "model": config.model.model_copy(
                                    update={
                                        "params": {
                                            **config.model.params,
                                            "n_estimators": round_count,
                                        }
                                    }
                                )
                            }
                        )
                    stage_budget = (
                        {"epochs": config.incremental_training.epochs}
                        if config.incremental_training is not None
                        else {
                            "boosting_rounds": int(
                                config.model.params.get("n_estimators", 100)
                            )
                        }
                        if ooc_search
                        else {"training_fraction": fraction}
                    )
                    scratch_admission: dict[str, int] | None = None
                    if ooc_search and config.xgboost_external_memory is not None:
                        feature_count = len(
                            config.preprocessing.included_columns
                        ) + len(config.preprocessing.missing_indicator_columns)
                        estimated_cache = int(
                            round_rows * feature_count * 4 * 1.5 + round_rows * 16
                        )
                        scratch_admission = {
                            "estimated_bytes": estimated_cache,
                            "approved_limit_bytes": (
                                config.xgboost_external_memory.max_cache_mb * 2**20
                            ),
                        }
                    stage_configs[name].append(config)
                    relative_dir = Path("candidates") / name / f"round_{rung + 1}"
                    source_dir = search_bundle_dir / relative_dir
                    source_dir.mkdir(parents=True, exist_ok=True)
                    generated_sources, config_json = generate_sources(
                        config, config.model, item["trainer"]
                    )
                    for filename, source in generated_sources.items():
                        if filename.startswith("glassbox/"):
                            search_bundle_source_files.setdefault(filename, source)
                            (search_bundle_dir / filename).parent.mkdir(
                                parents=True, exist_ok=True
                            )
                            (search_bundle_dir / filename).write_text(
                                source, encoding="utf-8", newline="\n"
                            )
                            continue
                        package_name = (relative_dir / filename).as_posix()
                        search_bundle_source_files[package_name] = source
                        generated_path = source_dir / filename
                        generated_path.parent.mkdir(parents=True, exist_ok=True)
                        generated_path.write_text(
                            source, encoding="utf-8", newline="\n"
                        )
                    package_config_name = (relative_dir / "config.json").as_posix()
                    search_bundle_additional_files[f"source/{package_config_name}"] = (
                        config_json
                    )
                    (source_dir / "config.json").write_text(
                        config_json, encoding="utf-8", newline="\n"
                    )
                    plan_stages.append(
                        {
                            "directory": relative_dir.as_posix(),
                            "train_rows": round_rows,
                            "fraction": fraction,
                            "training_budget": stage_budget,
                            "scratch_admission": scratch_admission,
                            "estimated_peak_bytes": (
                                _incremental_candidate_memory(
                                    config,
                                    profile,
                                    len(split.valid_indices),
                                    test_rows=split.test_set.count,
                                )
                                if ooc_search
                                else _combined_memory(
                                    item["preprocessing"],
                                    item["trainer"],
                                    item["model"],
                                    round_rows,
                                    profile,
                                    item.get("feature_engineering"),
                                )
                            ),
                            "config_hash": config.config_hash,
                        }
                    )
                plan_candidates[name] = {
                    "params": item["model"].model_dump(mode="json"),
                    "trial_parameters": (
                        item["config"].incremental_training.model_dump(mode="json")
                        if item.get("config") is not None
                        and item["config"].incremental_training is not None
                        else item["model"].params
                    ),
                    "approved_config_hash": (
                        item["config"].config_hash
                        if item.get("config") is not None
                        else configurations[item["model"].name].config_hash
                    ),
                    "candidate_identity": name,
                    "base_model": item["model"].name,
                    "eligibility": "eligible",
                    "stages": plan_stages,
                }
            search_plan = {
                "experiment_id": experiment_id,
                "training_job_id": os.environ.get("GLASSBOX_JOB_ID"),
                "dataset_fingerprint": {
                    "dataset_hash": dataset_hash,
                    "schema_hash": schema_identity,
                },
                "plan_identity": plan_identity,
                "target": target,
                "candidate_order": [
                    str(item.get("candidate_id", item["model"].name))
                    for item in candidates
                ],
                "candidates": plan_candidates,
                "candidate_eligibility": candidate_eligibility,
                "fractions": search_fractions,
                "reduction_factor": selected_search.reduction_factor,
                "metric": problem.primary_metric,
                "direction": problem.metric_direction,
                "search_spec": selected_search.model_dump(mode="json"),
                "split_spec": split_resolution.spec.model_dump(mode="json"),
                "feature_exclusions": [
                    entry.model_dump(mode="json")
                    for entry in configurations[
                        candidates[0]["model"].name
                    ].preprocessing.excluded_columns
                ],
                "candidate_timeout_seconds": budget.time_minutes * 60,
                "training_mode": training_mode,
                "resource_budget": budget.model_dump(mode="json"),
                "out_of_core_sources": (
                    {
                        role: str(path.resolve())
                        for role, path in out_of_core_sources.items()
                    }
                    if training_mode == "OUT_OF_CORE"
                    else None
                ),
                "shard_identities": (
                    out_of_core_source_identities
                    if training_mode == "OUT_OF_CORE"
                    else None
                ),
                "split_identity": out_of_core_split_identity,
                "validation_partition_identity": (
                    validation_partition_digest.hexdigest()
                ),
                "final_refit_policy": (
                    "no extra refit; the selected candidate is fitted on the "
                    "full planned training subset in the terminal rung"
                ),
            }
            search_plan_json = (
                json.dumps(search_plan, sort_keys=True, indent=2, allow_nan=False)
                + "\n"
            )
            search_script = generate_search_source()
            search_bundle_source_files["search.py"] = search_script
            search_bundle_additional_files["source/search-plan.json"] = search_plan_json
            (search_bundle_dir / "search.py").write_text(
                search_script, encoding="utf-8", newline="\n"
            )
            (search_bundle_dir / "search-plan.json").write_text(
                search_plan_json, encoding="utf-8", newline="\n"
            )
            (search_bundle_dir / ".runner-hash-verified").write_text(
                "verified\n", encoding="ascii"
            )
            search_output_dir = experiment_dir / "search_output"
            remaining = budget.time_minutes * 60 - (time.perf_counter() - started)
            if remaining < 1:
                raise DataError("Time budget expired before generated search started")
            try:
                search_process = runner(
                    [
                        sys.executable,
                        "-B",
                        str(search_bundle_dir / "search.py"),
                        "--data",
                        str(dataset.path),
                        "--out",
                        str(search_output_dir),
                        "--memory-gb",
                        str(budget.memory_gb),
                        "--time-minutes",
                        str(remaining / 60),
                        "--threads",
                        str(budget.threads),
                    ],
                    cwd=search_bundle_dir,
                    env={"PYTHONDONTWRITEBYTECODE": "1"},
                    timeout=remaining,
                    budget=budget,
                    on_progress=on_progress,
                )
            except RunnerFailure as exc:
                result_path = search_output_dir / "search-results.json"
                if not result_path.is_file():
                    raise
                search_execution = json.loads(result_path.read_text(encoding="utf-8"))
                if search_execution.get("status") == "succeeded":
                    raise
                search_process = exc.result
            timings["search"] = search_process.wall_seconds
            if search_execution is None:
                search_execution = json.loads(
                    (search_output_dir / "search-results.json").read_text(
                        encoding="utf-8"
                    )
                )
            if (
                training_mode == "OUT_OF_CORE"
                and search_execution.get("status") == "succeeded"
            ):
                selected_id = str(search_execution["selected_candidate"])
                terminal_rung = len(search_fractions) - 1
                selected_outcome = search_execution["rounds"][terminal_rung][
                    "candidates"
                ][selected_id]
                selected_config = stage_configs[selected_id][terminal_rung]
                selected_source = search_bundle_dir / Path(
                    plan_candidates[selected_id]["stages"][terminal_rung]["directory"]
                )
                selected_output = search_output_dir / str(
                    selected_outcome["output_directory"]
                )
                if out_of_core_split_identity is None:
                    raise DataError("out-of-core split identity was not recorded")
                test_compact_indices = split.test_set.access(run_id)
                test_compact_indices_for_provenance = test_compact_indices
                test_source_indices = non_null_rows[test_compact_indices]
                test_role_digest = hashlib.sha256()
                test_role_digest.update(out_of_core_split_identity.encode("ascii"))
                test_role_digest.update(b"test")
                test_role_digest.update(test_source_indices.tobytes())
                search_test_shard_path = (
                    experiment_dir / "out_of_core_partitions" / "test"
                )
                write_parquet_shards(
                    dataset,
                    search_test_shard_path,
                    dataset_fingerprint=dataset_hash,
                    split_identity=out_of_core_split_identity,
                    partition_role="test",
                    partition_identity=test_role_digest.hexdigest(),
                    budget=budget,
                    rows_per_shard=100_000,
                    batch_rows=_out_of_core_batch_rows(selected_config),
                    max_batch_bytes=16 * 1024**2,
                    row_indices=test_source_indices,
                )
                verified_test = verify_shard_collection(
                    search_test_shard_path,
                    budget=budget,
                    expected_dataset_fingerprint=dataset_hash,
                    expected_split_identity=out_of_core_split_identity,
                )
                ledger.record(
                    stage="evaluation",
                    subject=selected_id,
                    decision="test_lockbox_opened_after_search_selection",
                    reasons=[
                        "Search winner and validation ranking were fixed before "
                        "the test partition was materialized for one final evaluation"
                    ],
                    evidence={
                        "split_identity": out_of_core_split_identity,
                        "test_source_identity": verified_test.partition_identity,
                        "winner": selected_id,
                    },
                    confidence=1.0,
                    overridable=False,
                )
                remaining = budget.time_minutes * 60 - (time.perf_counter() - started)
                if remaining < 1:
                    raise DataError("Time budget expired before final test evaluation")
                final_command = [
                    sys.executable,
                    "-B",
                    str(selected_source / "evaluation.py"),
                    "--final",
                    "--data",
                    str(dataset.path),
                    "--model",
                    str(selected_output / "model"),
                    "--out",
                    str(selected_output),
                    "--test-shards",
                    str(search_test_shard_path),
                    "--split-identity",
                    out_of_core_split_identity,
                    "--plan-identity",
                    str(plan_identity),
                ]
                evaluation_process = runner(
                    final_command,
                    cwd=selected_source,
                    env={"PYTHONDONTWRITEBYTECODE": "1"},
                    timeout=remaining,
                    budget=budget,
                    on_progress=on_progress,
                )
                final_metrics = json.loads(
                    (selected_output / "metrics.json").read_text(encoding="utf-8")
                )
                search_execution["test_metrics"] = final_metrics.get("test")
                search_execution["final_evaluation"] = {
                    "status": "succeeded",
                    "wall_seconds": evaluation_process.wall_seconds,
                    "peak_rss_mb": evaluation_process.peak_rss_mb,
                    "watchdog_overshoot_mb": (evaluation_process.watchdog_overshoot_mb),
                }
                search_execution["winner_candidate_identity"] = selected_id
                search_execution["winner_budget_config_hash"] = (
                    selected_config.config_hash
                )
            search_execution["controller_peak_rss_mb"] = search_process.peak_rss_mb
            search_execution["controller_watchdog_overshoot_mb"] = (
                search_process.watchdog_overshoot_mb
            )
            search_bundle_additional_files["metadata/search-results.json"] = (
                json.dumps(search_execution, sort_keys=True, indent=2, allow_nan=False)
                + "\n"
            )
            for round_result in search_execution.get("rounds", []):
                rung = int(round_result["round"])
                for name, outcome in round_result["candidates"].items():
                    item = next(
                        candidate
                        for candidate in candidates
                        if candidate.get("candidate_id", candidate["model"].name)
                        == name
                    )
                    config = stage_configs[name][rung]
                    metrics = outcome.get("validation_metrics", {})
                    status = str(outcome.get("status", "FAILED"))
                    succeeded = status.lower() == "succeeded"
                    actual_rss = (
                        float(outcome["peak_rss_bytes"]) / 1024**2
                        if outcome.get("peak_rss_bytes") is not None
                        else None
                    )
                    detail = {
                        **outcome,
                        "rung": rung,
                        "training_fraction": round_result["training_fraction"],
                        "config_hash": config.config_hash,
                        "controller_peak_rss_mb": search_process.peak_rss_mb,
                    }
                    if succeeded and config.feature_engineering is not None:
                        run_info = outcome.get("run_info")
                        feature_execution = (
                            run_info.get("feature_engineering")
                            if isinstance(run_info, dict)
                            else None
                        )
                        from glassbox.features.execution import (
                            FeatureEngineeringConfig,
                        )

                        approved_feature = FeatureEngineeringConfig.model_validate(
                            config.feature_engineering
                        )
                        if (
                            not isinstance(feature_execution, dict)
                            or feature_execution.get("approved_config_identity")
                            != approved_feature.identity
                        ):
                            raise DataError(
                                "generated search candidate did not execute the "
                                "approved feature configuration"
                            )
                        ledger.record(
                            stage="feature_engineering",
                            subject=f"{name}:round_{rung + 1}",
                            decision="executed=approved_feature_configuration",
                            reasons=[
                                "Generated candidate fitted transforms on its exact "
                                "successive-halving training subset"
                            ],
                            evidence={
                                "approved_config_identity": approved_feature.identity,
                                "transformation_state_identity": feature_execution.get(
                                    "transformation_state_identity"
                                ),
                                "operation_order": feature_execution.get(
                                    "operation_order", []
                                ),
                                "selected_feature_names": feature_execution.get(
                                    "selected_feature_names", []
                                ),
                                "partition_identity": run_info.get(
                                    "partition_identity"
                                ),
                                "training_subset_identity": run_info.get(
                                    "training_subset_identity"
                                ),
                            },
                            confidence=1.0,
                            overridable=False,
                        )
                    if succeeded and config.cleaning is not None:
                        run_info = outcome.get("run_info")
                        cleaning_execution = (
                            run_info.get("cleaning")
                            if isinstance(run_info, dict)
                            else None
                        )
                        from glassbox.features.cleaning import CleaningConfig

                        approved_cleaning = CleaningConfig.model_validate(
                            config.cleaning
                        )
                        if (
                            not isinstance(cleaning_execution, dict)
                            or cleaning_execution.get("approved_config_identity")
                            != approved_cleaning.identity
                        ):
                            raise DataError(
                                "generated search candidate did not execute the "
                                "approved cleaning configuration"
                            )
                        ledger.record(
                            stage="cleaning",
                            subject=f"{name}:round_{rung + 1}",
                            decision="executed=approved_training_fitted_cleaning",
                            reasons=[
                                "Candidate/rung cleaning was fitted on its exact "
                                "training subset and preserved row membership"
                            ],
                            evidence=cleaning_execution,
                            confidence=1.0,
                            overridable=False,
                        )
                    failure_reason = (
                        str(outcome.get("error")) if not succeeded else None
                    )
                    decision = str(round_result.get("decisions", {}).get(name, ""))
                    if not decision:
                        if name == search_execution.get("selected_candidate"):
                            decision = "selected=validation_rank"
                        else:
                            decision = "retained=terminal_rung"
                    experiment_run_id = metadata.add_experiment_run(
                        experiment_id=experiment_id,
                        model=name,
                        rung=rung,
                        params_json=json.dumps(
                            item["model"].model_dump(mode="json"), ensure_ascii=False
                        ),
                        metrics_json=json.dumps(
                            detail, ensure_ascii=False, allow_nan=False
                        ),
                        train_seconds=outcome.get("wall_seconds"),
                        peak_rss_mb=actual_rss,
                        status="succeeded" if succeeded else status.lower(),
                        failure_reason=failure_reason,
                    )
                    if succeeded:
                        timings[f"search_{name}_round_{rung + 1}"] = float(
                            outcome.get("wall_seconds", 0.0)
                        )
                    ledger.record(
                        stage="model_search",
                        subject=f"{name}:round_{rung + 1}",
                        decision=decision,
                        reasons=(
                            [failure_reason]
                            if failure_reason is not None
                            else ["Recorded generated candidate result and decision"]
                        ),
                        evidence=detail,
                    )
                    if rung == len(search_fractions) - 1 and succeeded:
                        output_relative = str(outcome["output_directory"])
                        model_output = search_output_dir / output_relative
                        model_source = search_bundle_dir / Path(
                            plan_candidates[name]["stages"][rung]["directory"]
                        )
                        work[name] = (
                            model_source,
                            model_output,
                            config,
                            experiment_run_id,
                        )
                        run_records.append(
                            {
                                "model": name,
                                "validation_metrics": metrics,
                                "status": "succeeded",
                                "config_hash": config.config_hash,
                                "train_seconds": outcome.get("wall_seconds"),
                                "peak_rss_mb": actual_rss,
                                "estimated_peak_bytes": outcome.get(
                                    "estimated_peak_bytes"
                                ),
                            }
                        )
            if search_execution.get("status") != "succeeded":
                raise DataError(
                    "Generated search failed: "
                    + str(search_execution.get("error", "all candidates failed"))
                )
        if selected_search.strategy == "successive_halving":
            candidates = []
        for item in candidates:
            name = item["model"].name
            final_rung = (
                len(search_fractions) - 1
                if selected_search.strategy == "successive_halving"
                else None
            )
            remaining = budget.time_minutes * 60 - (time.perf_counter() - started)
            if remaining < 1:
                reason = "Time budget is exhausted before this model could start"
                ledger.record(
                    stage="experiment",
                    subject=name,
                    decision="skipped=time_budget",
                    reasons=[reason],
                    evidence={"seconds_remaining": remaining},
                )
                metadata.add_experiment_run(
                    experiment_id=experiment_id,
                    model=name,
                    rung=final_rung,
                    params_json=json.dumps(item["model"].model_dump(mode="json")),
                    metrics_json="{}",
                    train_seconds=None,
                    peak_rss_mb=None,
                    status="skipped",
                    failure_reason=reason,
                )
                continue
            config = configurations[name]
            source_dir = experiment_dir / "runs" / name
            source_dir.mkdir(parents=True, exist_ok=True)
            if approved_plan is not None:
                training_ir = compile_training_ir(approved_plan, name)
                source_files, config_json, generator_record = generate_approved_sources(
                    training_ir, item["trainer"]
                )
                generator_records[name] = generator_record
                (source_dir / "generator.json").write_text(
                    json.dumps(
                        generator_record,
                        ensure_ascii=False,
                        sort_keys=True,
                        indent=2,
                        allow_nan=False,
                    )
                    + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
            else:
                source_files, config_json = generate_sources(
                    config, item["model"], item["trainer"]
                )
            for filename, source in source_files.items():
                generated_path = source_dir / filename
                generated_path.parent.mkdir(parents=True, exist_ok=True)
                generated_path.write_text(source, encoding="utf-8", newline="\n")
            (source_dir / "config.json").write_text(
                config_json, encoding="utf-8", newline="\n"
            )
            diagnostic_context_path = source_dir / "diagnostic-context.json"
            if config.training_mode == "OUT_OF_CORE" and name != "dummy":
                class_distribution: dict[str, dict[str, int]] = {}
                if problem.task != "regression":
                    encoded_labels = encode_class_labels(labels, list(problem.classes))
                    for partition_name, partition_indices in (
                        ("train", split.train_indices),
                        ("validation", split.valid_indices),
                    ):
                        counts = np.bincount(
                            encoded_labels[partition_indices],
                            minlength=len(problem.classes),
                        )
                        class_distribution[partition_name] = {
                            str(label): int(counts[index])
                            for index, label in enumerate(problem.classes)
                        }
                eligible_rows = len(non_null_rows)
                diagnostic_context = {
                    "strategy": split_resolution.spec.strategy,
                    "seed": split_resolution.spec.seed,
                    "identity": out_of_core_split_identity,
                    "counts": {
                        "original": int(profile.rows),
                        "eligible": int(eligible_rows),
                        "excluded": int(profile.rows - eligible_rows),
                        "train": int(len(split.train_indices)),
                        "validation": int(len(split.valid_indices)),
                        "test": int(split.test_set.count),
                        "omitted": int(
                            eligible_rows
                            - len(split.train_indices)
                            - len(split.valid_indices)
                            - split.test_set.count
                        ),
                        "training_rows_used": int(rows_used),
                    },
                    "percentages": {
                        key: round(value / max(eligible_rows, 1) * 100.0, 6)
                        for key, value in (
                            ("train", len(split.train_indices)),
                            ("validation", len(split.valid_indices)),
                            ("test", split.test_set.count),
                        )
                    },
                    "stratification": {
                        "requested": split_resolution.spec.strategy == "stratified",
                        "applied": split_resolution.spec.strategy == "stratified"
                        and split.fallback_reason is None,
                        "fallback_reason": split.fallback_reason,
                    },
                    "class_distribution": class_distribution,
                    "cross_validation": {
                        "status": "not_executed",
                        "reason": (
                            "This approved run used a single holdout split, not "
                            "k-fold cross-validation."
                        ),
                    },
                    "leakage_checks": {
                        "status": "not_performed",
                        "reason": (
                            "The generated run does not perform row-overlap, "
                            "group-leakage, or temporal-leakage audits."
                        ),
                    },
                }
                diagnostic_context_path.write_text(
                    json.dumps(
                        diagnostic_context,
                        ensure_ascii=False,
                        sort_keys=True,
                        indent=2,
                        allow_nan=False,
                    )
                    + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
            output_dir = source_dir / "output"
            command = [
                sys.executable,
                "-B",
                str(source_dir / "training.py"),
                "--data",
                str(dataset.path),
                "--out",
                str(output_dir),
                "--threads",
                str(budget.threads),
                "--skip-hash-check",
                "--runner-hash-verified",
                "--experiment-id",
                experiment_id,
            ]
            if plan_identity is not None:
                command.extend(["--plan-identity", plan_identity])
            training_job_id = os.environ.get("GLASSBOX_JOB_ID")
            if training_job_id:
                command.extend(["--training-job-id", training_job_id])
            training_run_id = training_job_id or f"{experiment_id}:{name}"
            script_path = source_dir / "training.py"
            script_bytes = script_path.read_bytes()
            expected_script_sha256 = hashlib.sha256(script_bytes).hexdigest()
            command.extend(
                [
                    "--training-run-id",
                    training_run_id,
                    "--expected-script-sha256",
                    expected_script_sha256,
                ]
            )
            run_generator_record = generator_records.get(name)
            if run_generator_record is not None:
                if expected_script_sha256 != run_generator_record["training_sha256"]:
                    raise DataError(
                        "persisted generated training source changed before execution"
                    )
                command.extend(
                    [
                        "--canonical-ir-identity",
                        str(run_generator_record["ir_identity"]),
                    ]
                )
            if config.training_mode == "OUT_OF_CORE" and name != "dummy":
                assert out_of_core_split_identity is not None
                command.extend(
                    [
                        "--train-shards",
                        str(out_of_core_sources["train"]),
                        "--validation-shards",
                        str(out_of_core_sources["validation"]),
                        "--split-identity",
                        out_of_core_split_identity,
                        "--partition-identity",
                        validation_partition_digest.hexdigest(),
                        "--diagnostic-context",
                        str(diagnostic_context_path),
                    ]
                )
            try:
                result = runner(
                    command,
                    cwd=source_dir,
                    env={"PYTHONDONTWRITEBYTECODE": "1"},
                    timeout=remaining,
                    budget=budget,
                    on_progress=on_progress,
                )
                timings[f"training_{name}"] = result.wall_seconds
                executed_script = (source_dir / "training.py").read_bytes()
                executed_identity = hashlib.sha256(executed_script).hexdigest()
                if executed_identity != expected_script_sha256:
                    raise DataError(
                        "generated training source changed before or during execution"
                    )
                run_metrics = json.loads(
                    (output_dir / "metrics.json").read_text(encoding="utf-8")
                )
                run_info = json.loads(
                    (output_dir / "run_info.json").read_text(encoding="utf-8")
                )
                validation_metrics = run_metrics["validation"]
                detail = {
                    "rung": final_rung,
                    "training_fraction": 1.0,
                    "validation_metrics": validation_metrics,
                    "config_hash": config.config_hash,
                    "n_iter": validation_metrics.get("n_iter"),
                    "converged": validation_metrics.get("converged"),
                    "warnings": validation_metrics.get("warnings", []),
                    "run_info": run_info,
                    "stdout_tail": result.stdout_tail,
                    "peak_rss_mb": result.peak_rss_mb,
                    "estimated_peak_bytes": (
                        _incremental_candidate_memory(
                            config,
                            profile,
                            len(split.valid_indices),
                            test_rows=split.test_set.count,
                        )
                        if config.training_mode == "OUT_OF_CORE" and name != "dummy"
                        else _combined_memory(
                            item["preprocessing"],
                            item["trainer"],
                            item["model"],
                            rows_used,
                            profile,
                            item.get("feature_engineering"),
                        )
                    ),
                    "watchdog_overshoot_mb": result.watchdog_overshoot_mb,
                    "peak_rss_by_stage_mb": result.peak_rss_by_stage_mb,
                    "train_seconds": result.wall_seconds,
                }
                experiment_run_id = metadata.add_experiment_run(
                    experiment_id=experiment_id,
                    model=name,
                    rung=final_rung,
                    params_json=json.dumps(
                        item["model"].model_dump(mode="json"), ensure_ascii=False
                    ),
                    metrics_json=json.dumps(
                        detail, ensure_ascii=False, allow_nan=False
                    ),
                    train_seconds=result.wall_seconds,
                    peak_rss_mb=result.peak_rss_mb,
                    status="succeeded",
                )
                work[name] = (source_dir, output_dir, config, experiment_run_id)
                run_records.append(
                    {
                        "model": name,
                        "validation_metrics": validation_metrics,
                        **detail,
                        "status": "succeeded",
                    }
                )
                for message in validation_metrics.get("warnings", []):
                    ledger.record(
                        stage="training",
                        subject=name,
                        decision="warning=trainer",
                        reasons=[str(message)],
                        evidence={
                            "n_iter": validation_metrics.get("n_iter"),
                            "converged": validation_metrics.get("converged"),
                            "warnings": validation_metrics.get("warnings", []),
                        },
                    )
                for column_name, parse_result in run_info.get(
                    "date_parse_failures", {}
                ).items():
                    if float(parse_result.get("share", 0.0)) > 0.01:
                        ledger.record(
                            stage="preprocessing",
                            subject=str(column_name),
                            decision="warning=date_parse_failures",
                            reasons=[
                                "More than one percent of sampled feature values "
                                "failed the selected date format"
                            ],
                            evidence=parse_result,
                            confidence=1.0,
                            overridable=False,
                        )
                feature_execution = run_info.get("feature_engineering")
                if config.feature_engineering is not None:
                    from glassbox.features.execution import FeatureEngineeringConfig

                    approved_feature = FeatureEngineeringConfig.model_validate(
                        config.feature_engineering
                    )
                    if not isinstance(feature_execution, dict):
                        raise DataError(
                            "generated training did not record approved "
                            "feature execution"
                        )
                    if (
                        feature_execution.get("approved_config_identity")
                        != approved_feature.identity
                    ):
                        raise DataError(
                            "generated feature configuration differs from approved plan"
                        )
                    ledger.record(
                        stage="feature_engineering",
                        subject=name,
                        decision="executed=approved_feature_configuration",
                        reasons=[
                            "Generated training fitted the approved transform "
                            "on its exact training subset and froze the "
                            "selected output schema"
                        ],
                        evidence={
                            "approved_config_identity": approved_feature.identity,
                            "operation_order": feature_execution.get(
                                "operation_order", []
                            ),
                            "transformation_state_identity": feature_execution.get(
                                "transformation_state_identity"
                            ),
                            "generated_feature_names": feature_execution.get(
                                "generated_feature_names", []
                            ),
                            "selected_feature_names": feature_execution.get(
                                "selected_feature_names", []
                            ),
                            "feature_lineage": feature_execution.get(
                                "feature_lineage", []
                            ),
                            "partition_identity": run_info.get("partition_identity"),
                            "training_subset_identity": run_info.get(
                                "training_subset_identity"
                            ),
                            "provenance": approved_feature.provenance.model_dump(
                                mode="json"
                            ),
                        },
                        confidence=1.0,
                        overridable=False,
                    )
                    cleaning_execution = run_info.get("cleaning")
                    if isinstance(cleaning_execution, dict):
                        if config.cleaning is None:
                            raise DataError(
                                "generated training executed unapproved cleaning"
                            )
                        ledger.record(
                            stage="cleaning",
                            subject=name,
                            decision="executed=approved_training_fitted_cleaning",
                            reasons=[
                                "Generated training fitted only on the exact train "
                                "subset and preserved row membership"
                            ],
                            evidence=cleaning_execution,
                            confidence=1.0,
                            overridable=False,
                        )
                    elif config.cleaning is not None:
                        raise DataError(
                            "generated training did not record approved cleaning"
                        )
                elif config.cleaning is not None:
                    from glassbox.features.cleaning import CleaningConfig

                    cleaning_execution = run_info.get("cleaning")
                    approved_cleaning = CleaningConfig.model_validate(config.cleaning)
                    if (
                        not isinstance(cleaning_execution, dict)
                        or cleaning_execution.get("approved_config_identity")
                        != approved_cleaning.identity
                    ):
                        raise DataError(
                            "generated training did not execute approved cleaning"
                        )
                    ledger.record(
                        stage="cleaning",
                        subject=name,
                        decision="executed=approved_training_fitted_cleaning",
                        reasons=[
                            "Generated training fitted cleaning on its exact train "
                            "subset and preserved row membership"
                        ],
                        evidence=cleaning_execution,
                        confidence=1.0,
                        overridable=False,
                    )
                if validation_metrics.get("converged") is False:
                    ledger.record(
                        stage="training",
                        subject=name,
                        decision="warning=not_converged",
                        reasons=["Estimator reached its iteration limit"],
                        evidence={
                            "n_iter": validation_metrics.get("n_iter"),
                            "config_hash": config.config_hash,
                        },
                    )
            except Exception as exc:
                process_result = getattr(exc, "result", None)
                reason_value = getattr(
                    getattr(exc, "reason", None), "value", "TRAINER_ERROR"
                )
                reason = f"{reason_value}: {exc}"
                tail = getattr(process_result, "stderr_tail", "")
                seconds = getattr(process_result, "wall_seconds", None)
                peak = getattr(process_result, "peak_rss_mb", None)
                overshoot = getattr(process_result, "watchdog_overshoot_mb", 0.0)
                estimated_peak = _combined_memory(
                    item["preprocessing"],
                    item["trainer"],
                    item["model"],
                    rows_used,
                    profile,
                    item.get("feature_engineering"),
                )
                metadata.add_experiment_run(
                    experiment_id=experiment_id,
                    model=name,
                    rung=final_rung,
                    params_json=json.dumps(
                        item["model"].model_dump(mode="json"), ensure_ascii=False
                    ),
                    metrics_json=json.dumps(
                        {
                            "config_hash": config.config_hash,
                            "stdout_tail": getattr(process_result, "stdout_tail", ""),
                            "stderr_tail": tail,
                            "watchdog_overshoot_mb": overshoot,
                            "estimated_peak_bytes": estimated_peak,
                            "peak_rss_by_stage_mb": getattr(
                                process_result, "peak_rss_by_stage_mb", {}
                            ),
                        }
                    ),
                    train_seconds=seconds,
                    peak_rss_mb=peak,
                    status="failed",
                    failure_reason=reason,
                )
                ledger.record(
                    stage="training",
                    subject=name,
                    decision="warning=run_failed",
                    reasons=[reason],
                    evidence={
                        "stdout_tail": getattr(process_result, "stdout_tail", ""),
                        "stderr_tail": tail,
                    },
                )
                run_records.append(
                    {
                        "model": name,
                        "validation_metrics": {},
                        "status": "failed",
                        "failure_reason": reason,
                        "config_hash": config.config_hash,
                        "estimated_peak_bytes": estimated_peak,
                        "peak_rss_mb": peak,
                        "watchdog_overshoot_mb": overshoot,
                    }
                )
        if not run_records:
            raise DataError("Every candidate failed or was ineligible")
        comparison = compare_runs(
            run_records,
            problem.primary_metric,
            problem.metric_direction,
            ledger=ledger,
            require_dummy_baseline=not incremental_only,
        )
        winner = comparison.selected_model
        if winner is None or winner not in work:
            raise DataError(
                "No trained model, including dummy, is available to package"
            )
        if search_execution is not None and winner != search_execution.get(
            "selected_candidate"
        ):
            raise DataError(
                "Generated search and experiment selection chose different candidates"
            )
        winner_source, winner_output, winner_config, winner_run_id = work[winner]
        if search_execution is None:
            remaining = budget.time_minutes * 60 - (time.perf_counter() - started)
            if remaining < 1:
                raise DataError("Time budget expired before final test evaluation")
            test_shard_path: Path | None = None
            if (
                winner_config.training_mode == "OUT_OF_CORE"
                and winner_config.model.name != "dummy"
            ):
                if out_of_core_split_identity is None:
                    raise DataError("out-of-core split identity was not recorded")
                test_compact_indices = split.test_set.access(run_id)
                test_compact_indices_for_provenance = test_compact_indices
                test_source_indices = non_null_rows[test_compact_indices]
                test_role_digest = hashlib.sha256()
                test_role_digest.update(out_of_core_split_identity.encode("ascii"))
                test_role_digest.update(b"test")
                test_role_digest.update(test_source_indices.tobytes())
                test_shard_path = experiment_dir / "out_of_core_partitions" / "test"
                batch_rows = _out_of_core_batch_rows(winner_config)
                write_parquet_shards(
                    dataset,
                    test_shard_path,
                    dataset_fingerprint=dataset_hash,
                    split_identity=out_of_core_split_identity,
                    partition_role="test",
                    partition_identity=test_role_digest.hexdigest(),
                    budget=budget,
                    rows_per_shard=100_000,
                    batch_rows=batch_rows,
                    max_batch_bytes=16 * 1024**2,
                    row_indices=test_source_indices,
                )
                ledger.record(
                    stage="evaluation",
                    subject=winner,
                    decision="test_lockbox_opened_once_for_batched_evaluation",
                    reasons=[
                        "The selected model completed validation selection before "
                        "the test partition was opened for final evaluation"
                    ],
                    evidence={
                        "split_identity": out_of_core_split_identity,
                        "test_source_identity": verify_shard_collection(
                            test_shard_path,
                            budget=budget,
                            expected_dataset_fingerprint=dataset_hash,
                            expected_split_identity=out_of_core_split_identity,
                        ).partition_identity,
                    },
                    confidence=1.0,
                    overridable=False,
                )
            final_command = [
                sys.executable,
                "-B",
                str(winner_source / "evaluation.py"),
                "--final",
                "--data",
                str(dataset.path),
                "--model",
                str(winner_output / "model"),
                "--out",
                str(winner_output),
            ]
            if test_shard_path is not None:
                assert out_of_core_split_identity is not None
                final_command.extend(
                    [
                        "--test-shards",
                        str(test_shard_path),
                        "--split-identity",
                        out_of_core_split_identity,
                    ]
                )
                if plan_identity is not None:
                    final_command.extend(["--plan-identity", plan_identity])
            final_result = runner(
                final_command,
                cwd=winner_source,
                env={"PYTHONDONTWRITEBYTECODE": "1"},
                timeout=remaining,
                budget=budget,
                on_progress=on_progress,
            )
            final_evaluation_seconds = final_result.wall_seconds
        else:
            final_evaluation_seconds = float(
                search_execution["final_evaluation"]["wall_seconds"]
            )
        timings["final_test_evaluation"] = final_evaluation_seconds
        combined_metrics = json.loads(
            (winner_output / "metrics.json").read_text(encoding="utf-8")
        )
        test_metrics = combined_metrics["test"]
        if test_compact_indices_for_provenance is None:
            test_compact_indices_for_provenance = split.test_set.access(run_id)
        training_job_identity = os.environ.get("GLASSBOX_JOB_ID")
        if training_job_identity is not None:
            training_run_identity = training_job_identity
        elif search_execution is not None:
            training_run_identity = (
                f"{experiment_id}:{winner}:round_{len(search_fractions)}"
            )
        else:
            training_run_identity = f"{experiment_id}:{winner}"
        generator_provenance = generator_records.get(winner)
        canonical_ir_identity = (
            str(generator_provenance["ir_identity"])
            if generator_provenance is not None
            else None
        )
        if (
            winner_config.training_mode == "OUT_OF_CORE"
            and winner_config.model.name != "dummy"
        ):
            if out_of_core_split_identity is None:
                raise DataError("out-of-core split identity was not recorded")
            assignment_file = winner_output / "split-assignments.bin"
            assigned = assignment_codes(
                int(profile.rows),
                non_null_rows,
                split.train_indices,
                split.valid_indices,
                test_compact_indices_for_provenance,
                split.train_indices,
            )
            partition_counts = write_split_assignments(
                assignment_file, memoryview(assigned)
            )
            split_identity_for_artifact = out_of_core_split_identity
            split_strategy = split_resolution.spec.strategy
            fit_row_count = len(split.train_indices)
        else:
            assignment_file = winner_output / "split-assignments.bin"
            if not assignment_file.is_file():
                raise DataError("generated training omitted split assignments")
            generated_split = json.loads(
                (winner_output / "split-provenance.json").read_text(encoding="utf-8")
            )
            split_identity_for_artifact = str(generated_split["split_identity"])
            expected_split_identity = compute_partition_identity(
                dataset_hash,
                json.loads((winner_source / "config.json").read_text("utf-8"))["split"],
                split.train_indices,
                split.valid_indices,
                test_compact_indices_for_provenance,
            )
            if split_identity_for_artifact != expected_split_identity:
                raise DataError(
                    "generated partition identity differs from the coordinator split"
                )
            selected_train_indices = nested_training_sample(
                split.train_indices,
                labels
                if problem.task == "regression"
                else encode_class_labels(labels, list(problem.classes)),
                int(winner_config.sample_rows or len(split.train_indices)),
                int(winner_config.sample_seed or winner_config.seed),
                stratified=problem.task != "regression"
                and winner_config.split.strategy == "stratified",
            )
            expected_assignments = assignment_codes(
                int(profile.rows),
                non_null_rows,
                split.train_indices,
                split.valid_indices,
                test_compact_indices_for_provenance,
                selected_train_indices,
            )
            expected_assignment_digest = hashlib.sha256()
            expected_assignment_digest.update(b"GBXSPLT1")
            expected_assignment_digest.update(int(profile.rows).to_bytes(8, "big"))
            expected_assignment_digest.update(memoryview(expected_assignments))
            if (
                provenance_sha256_file(assignment_file)
                != expected_assignment_digest.hexdigest()
            ):
                raise DataError(
                    "generated row assignments differ from the coordinator split"
                )
            partition_counts = verify_split_assignment_file(
                assignment_file, expected_rows=int(profile.rows)
            )
            split_strategy = str(generated_split["split_strategy"])
            fit_row_count = len(selected_train_indices)
            if generated_split.get("filtering_identity") != filtering_identity(
                dataset_hash, problem.target, non_null_rows
            ):
                raise DataError("generated target-filter identity differs from source")
        split_reference = {
            "schema_version": 1,
            "format": "glassbox-row-partitions-v1",
            "path": "metadata/split-assignments.bin",
            "sha256": provenance_sha256_file(assignment_file),
            "size_bytes": assignment_file.stat().st_size,
            "dataset_fingerprint": dataset_hash,
            "schema_fingerprint": schema_identity,
            "training_run_id": training_run_identity,
            "training_job_id": training_job_identity,
            "plan_identity": plan_identity,
            "canonical_ir_identity": canonical_ir_identity,
            "split_identity": split_identity_for_artifact,
            "split_strategy": split_strategy,
            "split_implementation": "glassbox.split_indices/1",
            "filtering_identity": filtering_identity(
                dataset_hash, problem.target, non_null_rows
            ),
            "row_identity": "registered_parquet_physical_ordinal",
            "row_count": int(profile.rows),
            "partition_counts": partition_counts,
            "fit_row_count": fit_row_count,
        }
        from glassbox.provenance.models import SplitArtifactReference

        validated_split_reference = SplitArtifactReference.model_validate(
            split_reference
        )
        write_runtime_manifest(
            winner_output / "split-provenance.json",
            validated_split_reference.model_dump(mode="json"),
        )
        event_path = winner_output / "pipeline-events.jsonl"
        if not event_path.is_file():
            raise DataError("generated winner omitted pipeline execution events")
        event_count = 0
        with event_path.open("rb") as event_stream:
            for _ in event_stream:
                event_count += 1
                if event_count > 100_000:
                    raise DataError("pipeline execution event count exceeds safety cap")
        if event_count == 0:
            raise DataError("generated winner emitted no pipeline execution events")
        training_script_identity = provenance_sha256_file(winner_source / "training.py")
        event_document = {
            "schema_version": 1,
            "training_run_id": training_run_identity,
            "training_job_id": training_job_identity,
            "dataset_fingerprint": dataset_hash,
            "schema_fingerprint": schema_identity,
            "plan_identity": plan_identity,
            "canonical_ir_identity": canonical_ir_identity,
            "generated_script_sha256": training_script_identity,
            "executed_script_sha256": training_script_identity,
            "generator_backend": str(
                (generator_provenance or {}).get("backend", "legacy-v1")
            ),
            "split": validated_split_reference.model_dump(mode="json"),
            "events_path": "metadata/pipeline-events.jsonl",
            "events_sha256": provenance_sha256_file(event_path),
            "events_size_bytes": event_path.stat().st_size,
            "event_count": event_count,
            "trust_level": "runtime_claim",
        }
        execution_manifest = ExecutionProvenanceManifest.model_validate(event_document)
        verify_execution_event_file(event_path, execution_manifest)
        execution_manifest_path = winner_output / "execution-provenance.json"
        write_runtime_manifest(
            execution_manifest_path,
            execution_manifest.model_dump(mode="json"),
        )
        if test_metrics.get("bootstrap_ci"):
            ledger.record(
                stage="evaluation",
                subject=winner,
                decision="bootstrap_test_intervals_calculated_once",
                reasons=[
                    "Intervals were computed after the one-use test lockbox claim"
                ],
                evidence={
                    "bootstrap_ci": test_metrics["bootstrap_ci"],
                    "repetitions": selected_search.bootstrap_repetitions,
                    "confidence_level": selected_search.confidence_level,
                    "seed": selected_search.seed,
                },
                overridable=False,
            )
        all_db_runs = metadata.list_runs(experiment_id)
        winner_db_run = next(
            row
            for row in reversed(all_db_runs)
            if row["model"] == winner and row["status"] == "succeeded"
        )
        metadata.update_experiment_run(
            int(cast(int, winner_db_run["id"])),
            metrics_json=json.dumps(
                {
                    "validation_metrics": combined_metrics["validation"],
                    "test_metrics": test_metrics,
                    "config_hash": winner_config.config_hash,
                    "final_evaluation_seconds": final_evaluation_seconds,
                },
                ensure_ascii=False,
                allow_nan=False,
            ),
        )
        comparison_doc = {
            "ranking": [entry.model_dump(mode="json") for entry in comparison.ranking],
            "selected_model": comparison.selected_model,
            "warning": comparison.warning,
            "runs": [
                {
                    "model": row["model"],
                    "validation_metrics": row.get("validation_metrics"),
                    "config_hash": row.get("config_hash"),
                    "status": row.get("status"),
                }
                for row in run_records
            ],
        }
        warning_completion = comparison.warning is not None or any(
            row.get("status") != "succeeded" for row in run_records
        )
        ledger.record(
            stage="artifact",
            subject=experiment_id,
            decision="package_created",
            reasons=[
                "Generated source, validation comparison and one-time test metrics "
                "were packaged"
            ],
            evidence={
                "winner": winner,
                "test_evaluation_seconds": final_evaluation_seconds,
            },
        )
        version_details = metadata.get_dataset_version(dataset_hash) or version
        package_dir = experiment_dir / "package"
        # Package the exact runtime config that accompanied the selected
        # generated script. Re-serializing winner_config can reintroduce
        # optional null fields omitted by generate_sources; plan-aware scripts
        # bind their executable hash to that normalized runtime configuration.
        winner_config_json = (winner_source / "config.json").read_text(encoding="utf-8")
        winner_run_info = json.loads(
            (winner_output / "run_info.json").read_text(encoding="utf-8")
        )
        estimator_class = winner_run_info.get("estimator_class")
        if estimator_class is not None and not isinstance(estimator_class, str):
            raise DataError("generated run_info has an invalid estimator identity")
        display_name = (
            estimator_class.rsplit(".", maxsplit=1)[-1]
            if estimator_class is not None
            else winner_config.model.name
        )
        metadata_files = {
            "dataset.json": {
                "dataset_hash": dataset_hash,
                "schema_hash": schema_identity,
                "rows": profile.rows,
                "columns": profile.columns,
                "source": version_details,
            },
            "experiment.json": {
                "experiment_id": experiment_id,
                "config_hash": winner_config.config_hash,
                "run_id": run_id,
                "winner": winner,
                "status": "completed_with_warnings"
                if warning_completion
                else "succeeded",
            },
            "model.json": {
                "name": winner_config.model.name,
                "candidate_identity": winner,
                "display_name": display_name,
                "estimator_class": estimator_class,
                "params": winner_config.model.params,
                "task": problem.task,
                "training_mode": winner_config.training_mode,
                "lightgbm_sequence": (
                    winner_config.lightgbm_sequence.model_dump(mode="json")
                    if winner_config.lightgbm_sequence is not None
                    else None
                ),
                "xgboost_external_memory": (
                    winner_config.xgboost_external_memory.model_dump(mode="json")
                    if winner_config.xgboost_external_memory is not None
                    else None
                ),
            },
            "run-info.json": winner_run_info,
            "execution-provenance.json": execution_manifest.model_dump(mode="json"),
            "features.json": json.loads(
                (winner_output / "features.json").read_text(encoding="utf-8")
            ),
            "ledger.json": [
                entry.model_dump(mode="json")
                for entry in ledger.query(include_superseded=True)
            ],
        }
        diagnostics_path = winner_output / "diagnostics.json"
        if diagnostics_path.is_file():
            diagnostics_document = json.loads(
                diagnostics_path.read_text(encoding="utf-8")
            )
            from glassbox.modeling.diagnostics import validate_diagnostics_report

            validate_diagnostics_report(diagnostics_document)
            metadata_files["diagnostics.json"] = diagnostics_document
        else:
            raise DataError("generated winner omitted its diagnostics report")
        importance_path = winner_output / "feature_importance.json"
        if importance_path.is_file():
            metadata_files["feature-importance.json"] = json.loads(
                importance_path.read_text(encoding="utf-8")
            )
        feature_state_path = winner_output / "feature_engineering_state.json"
        if (
            winner_config.feature_engineering is not None
            or winner_config.cleaning is not None
        ):
            if not feature_state_path.is_file():
                raise DataError(
                    "generated winner omitted approved feature-engineering state"
                )
            metadata_files["feature-engineering.json"] = json.loads(
                feature_state_path.read_text(encoding="utf-8")
            )
        incremental_state_path = winner_output / "incremental_preprocessing_state.json"
        if winner_config.training_mode == "OUT_OF_CORE" and winner != "dummy":
            if not incremental_state_path.is_file():
                raise DataError(
                    "generated incremental winner omitted its fitted "
                    "preprocessing state"
                )
            metadata_files["incremental-preprocessing.json"] = json.loads(
                incremental_state_path.read_text(encoding="utf-8")
            )
        if approved_plan is not None:
            metadata_files["plan.json"] = {
                "schema_version": approved_plan.schema_version,
                "plan_identity": plan_identity,
                "executable_payload": executable_payload(approved_plan),
                "approval_identity": approved_plan.approval.approval_identity,
                "approval_status": approved_plan.approval.status,
                "dataset_fingerprint": approved_plan.dataset.fingerprint,
                "schema_fingerprint": approved_plan.dataset.schema_fingerprint,
                "resolved_configurations": {
                    name: config.model_dump(mode="json")
                    for name, config in sorted(configurations.items())
                },
                "resolved_configuration_hashes": {
                    name: config.config_hash
                    for name, config in sorted(configurations.items())
                },
                "executed_winner_configuration_hash": winner_config.config_hash,
                "winner": winner,
                "overrides": [
                    override.model_dump(mode="json")
                    for override in approved_plan.overrides
                ],
                "decisions": [
                    decision.model_dump(mode="json")
                    for decision in approved_plan.decisions
                ],
            }
            winner_generator_record = generator_records.get(winner)
            if winner_generator_record is not None:
                metadata_files["generator.json"] = winner_generator_record
        evaluation_predictions_path = winner_output / "evaluation-predictions.parquet"
        model_artifact_path: Literal["model/model.joblib", "model/model.ubj"] = (
            "model/model.ubj"
            if winner_config.model.name == "xgboost"
            else "model/model.joblib"
        )
        model_filename = model_artifact_path.removeprefix("model/")
        unsupported_evaluation_reason: str | None = None
        if plan_identity is None:
            unsupported_evaluation_reason = (
                "This generated run has no approved plan identity; prediction "
                "evidence is not published without an approval binding."
            )
        elif winner_config.training_mode == "OUT_OF_CORE":
            unsupported_evaluation_reason = (
                "This out-of-core prediction path does not publish stable physical "
                "row identities for its validation predictions."
            )
        try:
            evaluation_evidence = create_evaluation_evidence_manifest(
                experiment_id=experiment_id,
                model_name=winner_config.model.name,
                estimator_class=estimator_class,
                metric=problem.primary_metric,
                training_run_id=training_run_identity,
                training_job_id=training_job_identity,
                task=problem.task,
                training_mode=winner_config.training_mode,
                dataset_fingerprint=dataset_hash,
                schema_fingerprint=schema_identity,
                class_labels=(
                    list(problem.classes) if problem.task != "regression" else []
                ),
                approved_plan_identity=plan_identity,
                approved_plan_sha256=(
                    package_metadata_sha256(metadata_files["plan.json"])
                    if "plan.json" in metadata_files
                    else None
                ),
                model_artifact_path=model_artifact_path,
                model_path=winner_output / "model" / model_filename,
                generated_source_path=winner_source / "training.py",
                split_identity=split_identity_for_artifact,
                split_assignments_path=assignment_file,
                predictions_path=(
                    evaluation_predictions_path
                    if unsupported_evaluation_reason is None
                    else None
                ),
                unsupported_reason=unsupported_evaluation_reason,
            )
        except EvaluationEvidenceError as exc:
            raise DataError(f"Generated evaluation evidence is invalid: {exc}") from exc
        metadata_files["evaluation-evidence.json"] = evaluation_evidence.model_dump(
            mode="json"
        )
        package_environment = {
            "threads": budget.threads,
            "seed": seed,
            "git_commit": code_version,
            "glassbox_version": __version__,
        }
        package_started = time.perf_counter()
        if training_mode == "OUT_OF_CORE" and search_plan_json is not None:
            portable_search_plan = json.loads(search_plan_json)
            # Shard locations belong to the producing workspace, not the
            # portable artifact. Replay supplies verified partition paths.
            portable_search_plan["out_of_core_sources"] = None
            search_bundle_additional_files["source/search-plan.json"] = (
                json.dumps(
                    portable_search_plan,
                    sort_keys=True,
                    indent=2,
                    allow_nan=False,
                )
                + "\n"
            )
        package_sources = {
            **search_bundle_source_files,
            **{
                name: (winner_source / name).read_text(encoding="utf-8")
                for name in (
                    "training.py",
                    "preprocessing.py",
                    "evaluation.py",
                    "predict.py",
                    "diagnostics.py",
                    "provenance_runtime.py",
                )
            },
        }
        if winner_config.training_mode == "OUT_OF_CORE" and winner != "dummy":
            package_sources["out_of_core.py"] = (
                winner_source / "out_of_core.py"
            ).read_text(encoding="utf-8")
        for source_path in winner_source.rglob("*.py"):
            relative = source_path.relative_to(winner_source).as_posix()
            if relative.startswith("glassbox/"):
                package_sources[relative] = source_path.read_text(encoding="utf-8")
        build_package(
            package_dir,
            source_files=package_sources,
            config_json=winner_config_json,
            model_dir=winner_output / "model",
            metadata_files=metadata_files,
            comparison=comparison_doc,
            metrics=combined_metrics,
            environment=package_environment,
            model_name=winner_config.model.name,
            additional_files=search_bundle_additional_files,
            additional_paths=(
                {
                    package_name: winner_output / output_name
                    for package_name, output_name in (
                        (
                            "metadata/validation-predictions-sample.parquet",
                            "predictions_validation_sample.parquet",
                        ),
                        (
                            "metadata/validation-predictions.parquet",
                            "predictions_validation.parquet",
                        ),
                        (
                            "metadata/split-assignments.bin",
                            "split-assignments.bin",
                        ),
                        (
                            "metadata/split-provenance.json",
                            "split-provenance.json",
                        ),
                        (
                            "metadata/pipeline-events.jsonl",
                            "pipeline-events.jsonl",
                        ),
                        (
                            "metadata/evaluation-predictions.parquet",
                            "evaluation-predictions.parquet",
                        ),
                    )
                    if (winner_output / output_name).is_file()
                    and (
                        output_name != "evaluation-predictions.parquet"
                        or evaluation_evidence.status == "available"
                    )
                }
            ),
        )
        evidence_result = verify_evaluation_evidence(package_dir)
        if evidence_result.status != evaluation_evidence.status:
            raise DataError(
                "Packaged evaluation evidence status changed on verification"
            )
        winner_generator = generator_records.get(winner)
        if winner_generator is not None:
            persisted_script = (winner_source / "training.py").read_bytes()
            packaged_script = (package_dir / "source" / "training.py").read_bytes()
            expected_script_identity = winner_generator["training_sha256"]
            if (
                hashlib.sha256(persisted_script).hexdigest() != expected_script_identity
                or persisted_script != packaged_script
            ):
                raise DataError(
                    "executed and packaged training source bytes do not match"
                )
        timings["package"] = time.perf_counter() - package_started
        if out is not None:
            destination = Path(out).resolve()
            if destination.exists():
                raise DataError(
                    f"Output package destination already exists: {destination}"
                )
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(package_dir, destination)
            package_dir = destination
        status = "completed_with_warnings" if warning_completion else "succeeded"
        metadata.update_experiment(experiment_id, status=status)
        metadata.finish_run(run_id, "succeeded")
        ledger.record(
            stage="experiment",
            subject=experiment_id,
            decision=f"finished={status}",
            reasons=[comparison.warning or "Experiment completed successfully"],
            evidence={
                "winner": winner,
                "package": str(package_dir),
                "elapsed_seconds": time.perf_counter() - started,
            },
        )
        size_bytes = sum(
            path.stat().st_size for path in package_dir.rglob("*") if path.is_file()
        )
        return {
            "experiment_id": experiment_id,
            "run_id": run_id,
            "dataset_hash": dataset_hash,
            "problem": problem.model_dump(mode="json"),
            "primary_metric": problem.primary_metric,
            "preprocessing": winner_config.preprocessing.model_dump(mode="json"),
            "split": {
                "train_rows": len(split.train_indices),
                "valid_rows": len(split.valid_indices),
                "test_rows": split.test_set.count,
            },
            "training_mode": training_mode,
            "search": selected_search.model_dump(mode="json"),
            "training_rows_used": rows_used,
            "runs": run_records,
            "comparison": comparison_doc,
            "winner": winner,
            "test_metrics": test_metrics,
            "package_path": str(package_dir),
            "package_size_bytes": size_bytes,
            "manifest": json.loads(
                (package_dir / "manifest.json").read_text(encoding="utf-8")
            ),
            "elapsed_seconds": time.perf_counter() - started,
            "timings": timings,
        }
    except KeyboardInterrupt:
        metadata.finish_run(run_id, "cancelled")
        if experiment_id is not None:
            metadata.update_experiment(experiment_id, status="cancelled")
        if experiment_dir is not None:
            shutil.rmtree(experiment_dir, ignore_errors=True)
        raise
    except Exception:
        metadata.finish_run(run_id, "failed")
        raise
