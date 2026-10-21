"""LightGBM Dataset training over verified shard-backed Sequence readers."""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections.abc import Callable
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
import pyarrow as pa

from glassbox.engine.batches import BatchSource, ParquetShardBatchSource
from glassbox.engine.lightgbm_sequence import ShardSequence
from glassbox.modeling.incremental import IncrementalPreprocessor, _target_values
from glassbox.modeling.incremental_config import LightGBMSequenceConfig


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def lightgbm_sequence_memory_estimate(
    *,
    train_rows: int,
    validation_rows: int,
    feature_count: int,
    target_row_bytes: int,
    settings: LightGBMSequenceConfig,
) -> dict[str, int]:
    """Conservative admission estimate; native Dataset size is library-dependent."""
    if min(train_rows, validation_rows, feature_count, target_row_bytes) < 0:
        raise ValueError("LightGBM admission dimensions cannot be negative")
    cache = settings.sequence_cache_mb * 1024**2
    row_group = settings.max_row_group_mb * 1024**2
    # LightGBM constructs binned native storage from Sequence. Five bytes per
    # cell plus label, histogram workspace, and native overhead are reserved.
    training_native = int(
        train_rows * feature_count * settings.dataset_memory_multiplier
        + train_rows * target_row_bytes
    )
    validation_native = int(
        validation_rows * feature_count * settings.dataset_memory_multiplier
        + validation_rows * target_row_bytes
    )
    validation_scores = validation_rows * 48
    histogram = max(64 * 1024**2, feature_count * 256 * 8 * 4)
    return {
        # Training and validation Sequence objects coexist during Dataset build.
        "sequence_cache_bytes": cache * 2,
        "max_decoded_row_group_temporary_bytes": row_group * 3,
        "training_native_dataset_bytes": training_native,
        "validation_native_dataset_bytes": validation_native,
        "validation_metric_arrays_bytes": validation_scores,
        "histogram_workspace_bytes": histogram,
        "python_baseline_and_native_margin_bytes": 384 * 1024**2,
    }


def _labels(
    source: BatchSource,
    *,
    target: str,
    classes: list[Any],
    task: str,
    batch_rows: int,
) -> np.ndarray[Any, Any]:
    parts: list[np.ndarray[Any, Any]] = []
    rows = 0
    for batch in source.iter_batches(batch_rows, columns=[target]):
        values = _target_values(batch, target, classes, task)
        parts.append(values)
        rows += len(values)
    if rows != source.row_count or rows == 0:
        raise ValueError("LightGBM label scan did not match the non-empty source")
    result = np.concatenate(parts)
    if not np.all(np.isfinite(result.astype(np.float64))):
        raise ValueError("LightGBM target contains non-finite values")
    return result


def _lightgbm_params(
    model: Any, task: str, threads: int, seed: int
) -> tuple[dict[str, Any], int]:
    allowed = {
        "num_leaves",
        "max_depth",
        "learning_rate",
        "n_estimators",
        "min_child_samples",
        "min_data_in_leaf",
        "max_bin",
        "feature_fraction",
        "bagging_fraction",
        "bagging_freq",
        "reg_alpha",
        "reg_lambda",
        "lambda_l1",
        "lambda_l2",
        "verbosity",
        "deterministic",
        "force_row_wise",
        "num_threads",
        "seed",
        "feature_fraction_seed",
        "bagging_seed",
        "data_random_seed",
        "drop_seed",
        "extra_seed",
        "objective_seed",
    }
    params = {key: value for key, value in model.params.items() if key in allowed}
    unknown = sorted(
        set(model.params) - allowed - {"task", "input_features", "dataset_rows"}
    )
    if unknown:
        raise ValueError(f"unsupported out-of-core LightGBM parameters: {unknown}")
    for left, right in (
        ("min_child_samples", "min_data_in_leaf"),
        ("reg_alpha", "lambda_l1"),
        ("reg_lambda", "lambda_l2"),
    ):
        if left in params and right in params and params[left] != params[right]:
            raise ValueError(f"conflicting LightGBM aliases: {left} and {right}")
    leaves = params.get("num_leaves", 31)
    depth = params.get("max_depth", -1)
    rounds = params.get("n_estimators", 100)
    max_bin = params.get("max_bin", 255)
    if type(leaves) is not int or not 2 <= leaves <= 256:
        raise ValueError("LightGBM num_leaves must be an integer in [2, 256]")
    if type(depth) is not int or (depth != -1 and not 1 <= depth <= 16):
        raise ValueError("LightGBM max_depth must be -1 or an integer in [1, 16]")
    if type(rounds) is not int or not 1 <= rounds <= 2000:
        raise ValueError("LightGBM n_estimators must be an integer in [1, 2000]")
    if type(max_bin) is not int or not 2 <= max_bin <= 1024:
        raise ValueError("LightGBM max_bin must be an integer in [2, 1024]")
    learning_rate = params.get("learning_rate", 0.05)
    if (
        isinstance(learning_rate, bool)
        or not isinstance(learning_rate, (int, float))
        or not math.isfinite(float(learning_rate))
        or not 1e-5 <= learning_rate <= 1
    ):
        raise ValueError("LightGBM learning_rate must be finite and in [1e-5, 1]")
    for name in ("min_child_samples", "min_data_in_leaf"):
        if name in params and (type(params[name]) is not int or params[name] < 1):
            raise ValueError(f"LightGBM {name} must be a positive integer")
    if "bagging_freq" in params and (
        type(params["bagging_freq"]) is not int or params["bagging_freq"] < 0
    ):
        raise ValueError("LightGBM bagging_freq must be a non-negative integer")
    for name in ("feature_fraction", "bagging_fraction"):
        if name in params and (
            not isinstance(params[name], (int, float))
            or isinstance(params[name], bool)
            or not 0 < params[name] <= 1
        ):
            raise ValueError(f"LightGBM {name} must be in (0, 1]")
    for name in ("reg_alpha", "reg_lambda", "lambda_l1", "lambda_l2"):
        if name in params and (
            isinstance(params[name], bool)
            or not isinstance(params[name], (int, float))
            or not math.isfinite(float(params[name]))
            or params[name] < 0
        ):
            raise ValueError(f"LightGBM {name} must be finite and non-negative")
    params.pop("n_estimators", None)
    for key in ("deterministic", "force_row_wise"):
        if key in params and params[key] is not True:
            raise ValueError(f"out-of-core LightGBM requires {key}=true")
    for key in (
        "num_threads",
        "seed",
        "feature_fraction_seed",
        "bagging_seed",
        "data_random_seed",
        "drop_seed",
        "extra_seed",
        "objective_seed",
    ):
        if key in params and type(params[key]) is not int:
            raise ValueError(f"LightGBM {key} must be an integer")
        if key in params and key != "num_threads" and params[key] != seed:
            raise ValueError(f"LightGBM {key} must match the approved experiment seed")
    params["objective"] = "binary" if task == "binary_classification" else "regression"
    params.update(
        metric="binary_logloss" if task == "binary_classification" else "rmse",
        verbosity=-1,
        deterministic=True,
        force_row_wise=True,
        num_threads=threads,
        seed=seed,
        feature_fraction_seed=seed,
        bagging_seed=seed,
        data_random_seed=seed,
        num_leaves=leaves,
        max_depth=depth,
        max_bin=max_bin,
    )
    return params, rounds


class LightGBMPackageModel:
    """Small prediction API wrapper for the portable LightGBM Booster."""

    def __init__(self, booster: lgb.Booster, task: str) -> None:
        self.booster = booster
        self.task = task

    def predict_proba(self, values: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
        if self.task != "binary_classification":
            raise ValueError(
                "probabilities are available only for binary classification"
            )
        positive = np.asarray(self.booster.predict(values), dtype=np.float64)
        return np.column_stack((1.0 - positive, positive))

    def predict(self, values: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
        prediction = np.asarray(self.booster.predict(values), dtype=np.float64)
        if self.task == "binary_classification":
            return (prediction >= 0.5).astype(np.int64)
        return prediction


def train_lightgbm_sequence(
    train_source: ParquetShardBatchSource,
    validation_source: ParquetShardBatchSource,
    *,
    experiment: Any,
    plan_identity: str | None,
    event_callback: Callable[..., None] | None = None,
) -> dict[str, Any]:
    """Construct native LightGBM datasets from bounded Sequence-backed reads."""
    settings = experiment.lightgbm_sequence
    if settings is None:
        raise ValueError("approved LightGBM Sequence settings are required")
    if experiment.training_mode != "OUT_OF_CORE" or experiment.model.name != "lightgbm":
        raise ValueError(
            "LightGBM Sequence requires an explicitly approved OUT_OF_CORE plan"
        )
    if experiment.problem.task not in {"binary_classification", "regression"}:
        raise ValueError(
            "LightGBM Sequence supports binary classification and regression"
        )
    if experiment.cleaning is not None or experiment.feature_engineering is not None:
        raise ValueError(
            "LightGBM Sequence does not support M3 cleaning or feature operations"
        )
    if experiment.incremental_training is not None:
        raise ValueError("LightGBM Sequence cannot use SGD incremental settings")
    if (
        experiment.problem.task == "binary_classification"
        and len(experiment.problem.classes) != 2
    ):
        raise ValueError("LightGBM Sequence supports exactly two approved classes")
    if experiment.problem.target in experiment.preprocessing.included_columns:
        raise ValueError("target cannot be included as an out-of-core predictor")
    if experiment.problem.target != experiment.preprocessing.target:
        raise ValueError("problem target differs from approved preprocessing target")
    IncrementalPreprocessor.validate_supported(experiment.preprocessing)
    if (
        not experiment.preprocessing.numeric_columns
        and not experiment.preprocessing.boolean_columns
    ):
        raise ValueError("LightGBM Sequence requires numeric or boolean predictors")
    if (
        train_source.row_count != experiment.sample_rows
        or train_source.manifest.dataset_fingerprint != experiment.dataset_hash
        or validation_source.manifest.dataset_fingerprint != experiment.dataset_hash
        or train_source.manifest.schema_fingerprint != experiment.schema_hash
        or validation_source.manifest.schema_fingerprint != experiment.schema_hash
        or train_source.manifest.partition_role != "train"
        or validation_source.manifest.partition_role != "validation"
    ):
        raise ValueError(
            "LightGBM shard identities or schemas differ from the approved plan"
        )
    if (
        train_source.manifest.split_identity
        != validation_source.manifest.split_identity
    ):
        raise ValueError("LightGBM train and validation shards use different splits")
    features = list(experiment.preprocessing.included_columns)
    target = experiment.problem.target
    expected = {*features, target}
    if expected - set(train_source.schema.names) or expected - set(
        validation_source.schema.names
    ):
        raise ValueError(
            "LightGBM shards are missing approved feature or target columns"
        )
    for name in features:
        dtype = train_source.schema.field(name).type
        if not (
            pa.types.is_integer(dtype)
            or pa.types.is_floating(dtype)
            or pa.types.is_boolean(dtype)
        ):
            raise ValueError(
                f"LightGBM Sequence does not support feature {name!r} with type {dtype}"
            )
    task = experiment.problem.task
    feature_names = [
        *features,
        *(
            f"{name}__missing"
            for name in experiment.preprocessing.missing_indicator_columns
        ),
    ]
    if len(feature_names) > settings.max_features:
        raise MemoryError(
            "LightGBM feature width exceeds the approved maximum "
            f"({len(feature_names)} > {settings.max_features})"
        )
    estimate_parts = lightgbm_sequence_memory_estimate(
        train_rows=train_source.row_count,
        validation_rows=validation_source.row_count,
        feature_count=len(feature_names),
        target_row_bytes=16,
        settings=settings,
    )
    estimate = sum(estimate_parts.values())
    allowed = int(experiment.budget.memory_gb * 1024**3 * 0.70)
    if estimate > allowed:
        raise MemoryError(
            "LightGBM native Dataset/histogram estimate exceeds the 70% resource "
            f"admission limit ({estimate:,} > {allowed:,} bytes)"
        )
    score_cap = int(
        experiment.budget.memory_gb
        * 1024**3
        * settings.validation_score_memory_fraction
    )
    if estimate_parts["validation_metric_arrays_bytes"] > score_cap:
        raise MemoryError(
            "exact LightGBM validation metric arrays exceed their configured "
            f"budget ({estimate_parts['validation_metric_arrays_bytes']:,} > "
            f"{score_cap:,} bytes)"
        )
    labels_train = _labels(
        train_source,
        target=target,
        classes=experiment.problem.classes,
        task=task,
        batch_rows=settings.batch_rows,
    )
    labels_valid = _labels(
        validation_source,
        target=target,
        classes=experiment.problem.classes,
        task=task,
        batch_rows=settings.batch_rows,
    )
    if task == "binary_classification" and set(np.unique(labels_train).tolist()) != {
        0,
        1,
    }:
        raise ValueError(
            "LightGBM binary training partition must contain both approved classes"
        )
    if task == "binary_classification" and set(np.unique(labels_valid).tolist()) != {
        0,
        1,
    }:
        raise ValueError(
            "LightGBM validation partition must contain both approved classes"
        )
    preprocessor = IncrementalPreprocessor(experiment.preprocessing)
    started = time.perf_counter()
    if event_callback is not None:
        event_callback(
            "preprocessing_fit_started",
            "glassbox.incremental_preprocessor",
            operation_version="glassbox.incremental/1",
            input_partition="train",
            fit_partition="train",
            rows=train_source.row_count,
        )
    state = preprocessor.fit(
        train_source,
        target=target,
        dataset_fingerprint=experiment.dataset_hash,
        batch_rows=settings.batch_rows,
        scale=experiment.preprocessing.scale_numeric,
        plan_identity=plan_identity,
    )
    if event_callback is not None:
        event_callback(
            "preprocessing_fit_completed",
            "glassbox.incremental_preprocessor",
            operation_version="glassbox.incremental/1",
            input_partition="train",
            fit_partition="train",
            rows=train_source.row_count,
        )
    fit_preprocessing = time.perf_counter() - started
    raw_features = list(experiment.preprocessing.included_columns)

    def transform(frame: pd.DataFrame) -> np.ndarray[Any, Any]:
        return preprocessor.transform(frame)

    common_sequence = dict(
        columns=raw_features,
        batch_size=settings.batch_rows,
        cache_bytes=settings.sequence_cache_mb * 1024**2,
        max_row_group_bytes=settings.max_row_group_mb * 1024**2,
        output_width=len(feature_names),
        transform=transform,
    )
    sequence_started = time.perf_counter()
    train_seq = ShardSequence(train_source, **common_sequence)
    valid_seq = ShardSequence(validation_source, **common_sequence)
    sequence_initialization = time.perf_counter() - sequence_started
    params, rounds = _lightgbm_params(
        experiment.model, task, experiment.budget.threads, experiment.seed
    )
    construction_started = time.perf_counter()
    train_set = lgb.Dataset(
        train_seq,
        label=labels_train,
        feature_name=feature_names,
        params=params,
        free_raw_data=True,
    )
    train_set.construct()
    valid_set = lgb.Dataset(
        valid_seq,
        label=labels_valid,
        reference=train_set,
        feature_name=feature_names,
        free_raw_data=True,
    )
    valid_set.construct()
    dataset_construction = time.perf_counter() - construction_started
    if event_callback is not None:
        event_callback(
            "feature_transform_applied",
            "glassbox.lightgbm_sequence_preprocessor",
            operation_version="glassbox.lightgbm_sequence/1",
            input_partition="train",
            output_partition="train",
            rows=train_source.row_count,
        )
    fit_started = time.perf_counter()
    if event_callback is not None:
        event_callback(
            "model_fit_started",
            "model:lightgbm",
            input_partition="train",
            fit_partition="train",
            rows=train_source.row_count,
        )
    evaluation_history: dict[str, dict[str, list[float]]] = {}
    booster = lgb.train(
        params,
        train_set,
        num_boost_round=rounds,
        valid_sets=[valid_set],
        valid_names=["validation"],
        callbacks=[lgb.record_evaluation(evaluation_history)],
    )
    fit_model = time.perf_counter() - fit_started
    if event_callback is not None:
        event_callback(
            "model_fit_completed",
            "model:lightgbm",
            input_partition="train",
            fit_partition="train",
            rows=train_source.row_count,
        )
    predict_started = time.perf_counter()
    prediction_parts = [
        np.asarray(
            booster.predict(
                valid_seq[start : min(start + settings.batch_rows, len(valid_seq))]
            ),
            dtype=np.float64,
        )
        for start in range(0, len(valid_seq), settings.batch_rows)
    ]
    predictions = np.concatenate(prediction_parts)
    if not np.all(np.isfinite(predictions)):
        raise ValueError("LightGBM produced non-finite validation predictions")
    predict_seconds = time.perf_counter() - predict_started
    if event_callback is not None:
        event_callback(
            "feature_transform_applied",
            "glassbox.lightgbm_sequence_preprocessor",
            operation_version="glassbox.lightgbm_sequence/1",
            input_partition="validation",
            output_partition="validation",
            rows=validation_source.row_count,
        )
    if task == "binary_classification":
        from sklearn.metrics import (  # type: ignore[import-untyped]
            accuracy_score,
            average_precision_score,
            log_loss,
            roc_auc_score,
        )

        class_one_probability = np.clip(
            predictions, np.finfo(float).eps, 1 - np.finfo(float).eps
        )
        positive_index = experiment.problem.classes.index(
            experiment.problem.positive_class or experiment.problem.classes[-1]
        )
        positive_probability = (
            class_one_probability
            if positive_index == 1
            else 1.0 - class_one_probability
        )
        probability_matrix = np.column_stack(
            (1.0 - class_one_probability, class_one_probability)
        )
        binary_target = (labels_valid == positive_index).astype(np.int8)
        metrics: dict[str, Any] = {
            "roc_auc": float(roc_auc_score(binary_target, positive_probability)),
            "average_precision": float(
                average_precision_score(binary_target, positive_probability)
            ),
            "log_loss": float(
                log_loss(labels_valid, probability_matrix, labels=[0, 1])
            ),
            "accuracy": float(
                accuracy_score(labels_valid, (class_one_probability >= 0.5).astype(int))
            ),
        }
        predicted_labels = (class_one_probability >= 0.5).astype(np.int64)
        scores = positive_probability
    else:
        from sklearn.metrics import (
            mean_absolute_error,
            mean_squared_error,
            r2_score,
        )

        regression_metrics: dict[str, Any] = {
            "rmse": float(math.sqrt(mean_squared_error(labels_valid, predictions))),
            "mae": float(mean_absolute_error(labels_valid, predictions)),
            "r2": float(r2_score(labels_valid, predictions))
            if len(labels_valid) > 1
            else None,
        }
        predicted_labels = np.asarray(predictions)
        scores = None
        metrics = regression_metrics
    cache_peak = train_seq.cache_peak_bytes + valid_seq.cache_peak_bytes
    train_seq.clear_cache()
    valid_seq.clear_cache()
    # The Booster is retained for packaging; native Dataset handles are not.
    del valid_set, train_set
    return {
        "estimator": LightGBMPackageModel(booster, task),
        "booster": booster,
        "state": state,
        "preprocessor": preprocessor,
        "metrics": metrics,
        "y_validation": labels_valid,
        "predictions_validation": predicted_labels,
        "scores_validation": scores,
        "timings": {
            "fit_preprocessing": fit_preprocessing,
            "sequence_initialization": sequence_initialization,
            "dataset_construction": dataset_construction,
            "fit_model": fit_model,
            "validation": predict_seconds,
        },
        "resource_estimate_bytes": estimate,
        "resource_estimate_components": estimate_parts,
        "sequence_cache_peak_bytes": cache_peak,
        "feature_names": feature_names,
        "model_params": params,
        "num_boost_round": rounds,
        "evaluation_history": evaluation_history,
        "lightgbm_version": lgb.__version__,
        "preprocessing_identity": hashlib.sha256(
            _canonical(experiment.preprocessing.model_dump(mode="json"))
        ).hexdigest(),
    }
