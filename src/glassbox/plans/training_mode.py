"""Mode estimates for the existing plan/trainer implementations."""

from __future__ import annotations

import hashlib
import json

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.incremental_config import (
    IncrementalTrainingConfig,
    LightGBMSequenceConfig,
    XGBoostExternalMemoryConfig,
)
from glassbox.modeling.preprocessing.planner import estimate_memory_bytes
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.trainers import default_registry
from glassbox.modeling.training_mode import (
    RequestedTrainingMode,
    TrainingModeDecision,
    TrainingModePlanningError,
    capability_identity,
    resolve_training_mode,
)
from glassbox.profiling.models import DatasetProfile


def plan_training_mode(
    *,
    requested_mode: RequestedTrainingMode,
    model_name: str,
    dataset_identity: str,
    schema_identity: str,
    split_identity: str,
    profile: DatasetProfile,
    problem: ProblemSpec,
    preprocessing: PreprocessingSpec,
    train_rows: int,
    validation_rows: int,
    budget: ResourceBudget,
    planning_host_available_bytes: int,
    planning_scratch_available_bytes: int,
    plugin_id: str | None = None,
) -> TrainingModeDecision:
    """Estimate the named trainer's supported modes and freeze one decision."""
    registry = default_registry(plugin_id=plugin_id)
    trainer = registry.get(model_name)
    eligibility = trainer.eligible(profile, problem, budget)
    if not eligibility.ok:
        raise TrainingModePlanningError(
            f"model {model_name!r} is not eligible: " + "; ".join(eligibility.reasons)
        )
    feature_count = _feature_count(preprocessing, profile)
    params = trainer.default_params(profile, budget)
    params.update(
        {
            "task": problem.task,
            "input_features": feature_count,
            "dataset_rows": profile.rows,
        }
    )
    model = ModelSpec(
        name=model_name,
        params=params,
        seed=preprocessing.seed,
        threads=budget.threads,
        early_stopping={"enabled": False},
    )
    in_memory_estimate = (
        max(
            estimate_memory_bytes(preprocessing, train_rows, profile),
            trainer.estimate_memory_bytes(model, train_rows),
        )
        if trainer.supports_in_memory
        else None
    )

    out_of_core_estimate: int | None = None
    scratch_required = 0
    compatible = trainer.supports_out_of_core
    incompatibility: str | None = None
    if compatible:
        try:
            from glassbox.modeling.incremental import IncrementalPreprocessor

            incremental_preprocessing = preprocessing.model_copy(
                update={
                    "numeric_impute_strategy": "mean",
                    "training_mode": "OUT_OF_CORE",
                    "nan_policy": "impute_and_indicate",
                }
            )
            IncrementalPreprocessor.validate_supported(incremental_preprocessing)
            if problem.task not in {"binary_classification", "regression"}:
                raise ValueError("out-of-core trainers support binary/regression only")
            if model_name in {"sgd_classifier", "sgd_regressor"}:
                sgd_settings = IncrementalTrainingConfig()
                out_of_core_estimate = (
                    320 * 1024**2
                    + sgd_settings.batch_rows * feature_count * 16
                    + validation_rows * 40
                )
            elif model_name == "lightgbm":
                lightgbm_settings = LightGBMSequenceConfig()
                if feature_count > lightgbm_settings.max_features:
                    raise ValueError(
                        f"feature width {feature_count} exceeds LightGBM cap "
                        f"{lightgbm_settings.max_features}"
                    )
                from glassbox.modeling.lightgbm_sequence import (
                    lightgbm_sequence_memory_estimate,
                )

                lightgbm_parts = lightgbm_sequence_memory_estimate(
                    train_rows=train_rows,
                    validation_rows=validation_rows,
                    feature_count=feature_count,
                    target_row_bytes=16,
                    settings=lightgbm_settings,
                )
                out_of_core_estimate = sum(
                    int(value) for value in lightgbm_parts.values()
                )
            elif model_name == "xgboost":
                xgboost_settings = XGBoostExternalMemoryConfig()
                if feature_count > xgboost_settings.max_features:
                    raise ValueError(
                        f"feature width {feature_count} exceeds XGBoost cap "
                        f"{xgboost_settings.max_features}"
                    )
                from glassbox.modeling.xgboost_external_memory import (
                    xgboost_external_memory_estimate,
                )

                source_row_bytes = _source_row_bytes(
                    profile, preprocessing.included_columns, problem.target
                )
                estimates = xgboost_external_memory_estimate(
                    train_rows=train_rows,
                    validation_rows=validation_rows,
                    feature_count=feature_count,
                    batch_rows=xgboost_settings.batch_rows,
                    threads=budget.threads,
                    source_row_bytes=source_row_bytes,
                    settings=xgboost_settings,
                    classification=problem.task == "binary_classification",
                    memory_gb=budget.memory_gb,
                )
                out_of_core_estimate = estimates["estimated_peak_bytes"]
                scratch_required = estimates["estimated_cache_bytes"]
            else:
                raise ValueError(
                    "the registered trainer does not expose a compatible "
                    "out-of-core plan builder"
                )
        except (ImportError, MemoryError, OSError, ValueError) as exc:
            compatible = False
            incompatibility = str(exc)

    capabilities = capability_identity(
        model=trainer.name,
        tasks=trainer.tasks,
        supports_in_memory=trainer.supports_in_memory,
        supports_out_of_core=trainer.supports_out_of_core,
    )
    preprocessing_identity = hashlib.sha256(
        json.dumps(
            preprocessing.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    model_estimate_identity = hashlib.sha256(
        json.dumps(
            model.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    return resolve_training_mode(
        requested_mode=requested_mode,
        selected_model=model_name,
        task=problem.task,
        dataset_identity=dataset_identity,
        schema_identity=schema_identity,
        preprocessing_identity=preprocessing_identity,
        model_estimate_identity=model_estimate_identity,
        split_identity=split_identity,
        training_rows=train_rows,
        validation_rows=validation_rows,
        tasks=trainer.tasks,
        supports_in_memory=trainer.supports_in_memory,
        supports_out_of_core=trainer.supports_out_of_core,
        capability_id=capabilities,
        estimated_in_memory_peak_bytes=in_memory_estimate,
        estimated_out_of_core_peak_bytes=out_of_core_estimate,
        configured_budget_bytes=int(budget.memory_gb * 2**30),
        configured_threads=budget.threads,
        configured_time_minutes=budget.time_minutes,
        planning_host_available_bytes=planning_host_available_bytes,
        out_of_core_compatible=compatible,
        out_of_core_incompatibility_reason=incompatibility,
        out_of_core_scratch_required_bytes=scratch_required,
        planning_scratch_available_bytes=planning_scratch_available_bytes,
        assumptions=[
            "in-memory estimate uses the existing preprocessing and trainer estimators",
            "out-of-core estimate uses the backend's existing admission estimator",
            "host and scratch availability are planning-time snapshots, not "
            "reservations",
            "native LightGBM/XGBoost allocations may exceed their estimates",
            "resolved out-of-core plans use their approved mean-imputation "
            "streaming spec",
        ],
    )


def _feature_count(spec: PreprocessingSpec, profile: DatasetProfile) -> int:
    by_name = {column.name: column for column in profile.column_profiles}
    width = (
        len(spec.numeric_columns)
        + len(spec.boolean_columns)
        + 6 * len(spec.datetime_columns)
        + len(spec.categorical_high_columns)
        + len(spec.gbdt_categorical_columns)
        + len(spec.missing_indicator_columns)
    )
    width += sum(
        min(spec.low_cardinality_max, max(1, by_name[name].distinct_count or 1))
        for name in spec.categorical_low_columns
    )
    return max(1, width)


def _source_row_bytes(
    profile: DatasetProfile, predictors: list[str], target: str
) -> int:
    columns = {column.name: column for column in profile.column_profiles}
    result = 0
    for name in [*predictors, target]:
        dtype = columns[name].dtype.upper()
        if dtype.startswith(("VARCHAR", "CHAR", "TEXT", "STRING")):
            result += int((columns[name].avg_length or 0) + 16)
        elif dtype in {"BOOLEAN", "BOOL"}:
            result += 2
        else:
            result += 9
    return result
