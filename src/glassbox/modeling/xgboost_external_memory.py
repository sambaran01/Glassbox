"""XGBoost external-memory training over verified Glassbox shard sources."""

from __future__ import annotations

import math
import shutil
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import xgboost as xgb

from glassbox.engine.batches import BatchSource, ParquetShardBatchSource
from glassbox.modeling.incremental import IncrementalPreprocessor, _target_values
from glassbox.modeling.incremental_config import XGBoostExternalMemoryConfig


def xgboost_external_memory_estimate(
    *,
    train_rows: int,
    validation_rows: int,
    feature_count: int,
    batch_rows: int,
    threads: int,
    source_row_bytes: int,
    settings: XGBoostExternalMemoryConfig,
    classification: bool,
    memory_gb: float,
) -> dict[str, int]:
    """Conservative admission model; native XGBoost allocation is not a hard cap."""
    if min(train_rows, validation_rows, feature_count, batch_rows) < 0:
        raise ValueError("XGBoost admission dimensions cannot be negative")
    if feature_count < 1 or batch_rows < 1:
        raise ValueError("XGBoost requires positive feature and batch counts")
    if type(threads) is not int or threads < 1:
        raise ValueError("XGBoost admission thread count must be positive")
    if feature_count > settings.max_features:
        raise MemoryError(
            f"XGBoost feature width exceeds the approved cap "
            f"({feature_count} > {settings.max_features})"
        )
    batch_input = batch_rows * max(source_row_bytes, 1)
    transformed = batch_rows * feature_count * 4
    validation_per_row = 96 if classification else 64
    validation = validation_rows * validation_per_row
    validation_cap = int(settings.validation_score_memory_fraction * memory_gb * 2**30)
    if validation > validation_cap:
        raise MemoryError(
            "exact XGBoost validation metric buffers exceed the approved "
            f"fraction ({validation:,} > {validation_cap:,} bytes)"
        )
    native_rows = train_rows * feature_count * settings.dataset_memory_multiplier
    histogram = max(128 * 2**20, feature_count * 256 * 8 * 8) * threads
    model_state = feature_count * 8 * 64
    python_overhead = 384 * 2**20
    total = int(
        batch_input * 3
        + transformed * 3
        + native_rows
        + histogram
        + validation
        + model_state
        + python_overhead
    )
    # One float32 input+label page copy plus 50% indexing/metadata headroom.
    cache = int(train_rows * feature_count * 4 * 1.5 + train_rows * 16)
    if cache > settings.max_cache_mb * 2**20:
        raise OSError(
            "estimated XGBoost external-memory cache exceeds the approved "
            f"scratch cap ({cache:,} > {settings.max_cache_mb * 2**20:,} bytes)"
        )
    allowed_memory = int(memory_gb * 2**30 * 0.70)
    if total > allowed_memory:
        raise MemoryError(
            f"XGBoost native/working memory estimate exceeds the 70% admission "
            f"limit ({total:,} > {allowed_memory:,} bytes)"
        )
    return {
        "batch_source_input_bytes": int(batch_input),
        "transformed_batch_bytes": int(transformed),
        "xgboost_iterator_batch_bytes": int(transformed + batch_rows * 4),
        "native_quantile_dataset_estimate_bytes": int(native_rows),
        "histogram_workspace_estimate_bytes": int(histogram),
        "validation_metric_arrays_bytes": int(validation),
        "model_state_estimate_bytes": int(model_state),
        "python_native_margin_bytes": int(python_overhead),
        "estimated_peak_bytes": total,
        "estimated_cache_bytes": cache,
    }


def xgboost_parameters(
    model: Any, *, task: str, threads: int, seed: int
) -> tuple[dict[str, Any], int]:
    """Validate and freeze the supported CPU histogram parameter subset."""
    if task not in {"binary_classification", "regression"}:
        raise ValueError("XGBoost external memory supports binary or regression only")
    if type(threads) is not int or threads < 1:
        raise ValueError("XGBoost thread count must be a positive integer")
    if type(seed) is not int or seed < 0:
        raise ValueError("XGBoost seed must be a non-negative integer")
    allowed = {
        "max_depth",
        "eta",
        "n_estimators",
        "min_child_weight",
        "subsample",
        "colsample_bytree",
        "lambda",
        "alpha",
        "max_bin",
        "seed",
        "nthread",
        "tree_method",
        "task",
        "input_features",
        "dataset_rows",
    }
    unknown = sorted(set(model.params) - allowed)
    if unknown:
        raise ValueError(f"unsupported XGBoost external-memory parameters: {unknown}")
    depth = model.params.get("max_depth", 6)
    rounds = model.params.get("n_estimators", 100)
    bins = model.params.get("max_bin", 256)
    if type(depth) is not int or not 1 <= depth <= 16:
        raise ValueError("XGBoost max_depth must be an integer in [1, 16]")
    if type(rounds) is not int or not 1 <= rounds <= 2000:
        raise ValueError("XGBoost n_estimators must be an integer in [1, 2000]")
    if type(bins) is not int or not 2 <= bins <= 1024:
        raise ValueError("XGBoost max_bin must be an integer in [2, 1024]")
    if model.params.get("task", task) != task:
        raise ValueError("XGBoost task metadata differs from the approved task")
    for name, expected in (("nthread", threads), ("seed", seed)):
        value = model.params.get(name, expected)
        if type(value) is not int:
            raise ValueError(f"XGBoost {name} must be an integer")
    if "tree_method" in model.params and not isinstance(
        model.params["tree_method"], str
    ):
        raise ValueError("XGBoost tree_method must be a string")
    params: dict[str, Any] = {
        key: value
        for key, value in model.params.items()
        if key not in {"n_estimators", "task", "input_features", "dataset_rows"}
    }
    for name, default, lower, upper in (
        ("eta", 0.1, 1e-5, 1.0),
        ("subsample", 1.0, 1e-5, 1.0),
        ("colsample_bytree", 1.0, 1e-5, 1.0),
    ):
        value = params.get(name, default)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or not lower <= float(value) <= upper
        ):
            raise ValueError(f"XGBoost {name} must be finite in [{lower}, {upper}]")
        params[name] = float(value)
    for name in ("lambda", "alpha", "min_child_weight"):
        value = params.get(name, 1.0 if name != "alpha" else 0.0)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
            or float(value) < 0
        ):
            raise ValueError(f"XGBoost {name} must be finite and non-negative")
        params[name] = float(value)
    expected_values: tuple[tuple[str, str | int], ...] = (
        ("tree_method", "hist"),
        ("nthread", threads),
        ("seed", seed),
    )
    for name, expected_setting in expected_values:
        if name in params and params[name] != expected_setting:
            raise ValueError(
                f"XGBoost {name} must equal approved value {expected_setting!r}"
            )
    params.update(
        {
            "objective": (
                "binary:logistic"
                if task == "binary_classification"
                else "reg:squarederror"
            ),
            "eval_metric": "logloss" if task == "binary_classification" else "rmse",
            "tree_method": "hist",
            "device": "cpu",
            "nthread": threads,
            "seed": seed,
            "max_depth": depth,
            "max_bin": bins,
            "verbosity": 0,
        }
    )
    return params, rounds


class ShardDataIter(xgb.DataIter):
    """Replayable ordered iterator; each call converts one bounded source batch."""

    def __init__(
        self,
        source: BatchSource,
        preprocessor: IncrementalPreprocessor,
        *,
        features: list[str],
        target: str,
        classes: list[str],
        task: str,
        batch_rows: int,
        cache_prefix: Path,
    ) -> None:
        self.source = source
        self.preprocessor = preprocessor
        self.features = list(features)
        self.target = target
        self.classes = list(classes)
        self.task = task
        self.batch_rows = batch_rows
        self._iterator: Any = None
        self._rows = 0
        super().__init__(cache_prefix=str(cache_prefix), release_data=True)
        self.reset()

    def reset(self) -> None:
        self._iterator = iter(
            self.source.iter_batches(
                self.batch_rows, columns=[*self.features, self.target]
            )
        )
        self._rows = 0

    def next(self, input_data: Callable[..., None]) -> bool:
        try:
            batch = next(self._iterator)
        except StopIteration as exc:
            if self._rows != self.source.row_count:
                raise ValueError(
                    "XGBoost iterator row count differs from verified BatchSource"
                ) from exc
            return False
        frame = batch.select(self.features).to_pandas()
        matrix = self.preprocessor.transform(frame)
        labels = _target_values(batch, self.target, self.classes, self.task)
        if len(matrix) != len(labels):
            raise ValueError("XGBoost iterator feature/target rows are misaligned")
        self._rows += len(labels)
        if self._rows > self.source.row_count:
            raise ValueError("XGBoost iterator yielded more rows than its source")
        input_data(data=matrix, label=np.asarray(labels, dtype=np.float32))
        return True


def _labels(
    source: BatchSource, *, target: str, classes: list[str], task: str, batch_rows: int
) -> np.ndarray[Any, Any]:
    chunks: list[np.ndarray[Any, Any]] = []
    count = 0
    for batch in source.iter_batches(batch_rows, columns=[target]):
        values = _target_values(batch, target, classes, task)
        chunks.append(values)
        count += len(values)
    if count != source.row_count or count == 0:
        raise ValueError("XGBoost label scan did not match non-empty source")
    values = np.concatenate(chunks)
    if not np.all(np.isfinite(values.astype(np.float64))):
        raise ValueError("XGBoost target contains non-finite values")
    return values


def _label_summary(
    source: BatchSource,
    *,
    target: str,
    classes: list[str],
    task: str,
    batch_rows: int,
) -> tuple[int, set[int]]:
    """Validate training targets without retaining a partition-sized array."""
    count = 0
    observed: set[int] = set()
    for batch in source.iter_batches(batch_rows, columns=[target]):
        values = _target_values(batch, target, classes, task)
        if not np.all(np.isfinite(values.astype(np.float64))):
            raise ValueError("XGBoost target contains non-finite values")
        count += len(values)
        observed.update(int(value) for value in np.unique(values))
    if count != source.row_count or count == 0:
        raise ValueError("XGBoost label scan did not match non-empty source")
    return count, observed


def _cache_size(root: Path) -> int:
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file())


def train_xgboost_external_memory(
    train_source: ParquetShardBatchSource,
    validation_source: ParquetShardBatchSource,
    *,
    experiment: Any,
    plan_identity: str | None,
    cache_parent: Path,
    event_callback: Callable[..., None] | None = None,
) -> dict[str, Any]:
    """Fit XGBoost's external-memory quantile matrix from verified train shards."""
    settings = experiment.xgboost_external_memory
    if settings is None or experiment.training_mode != "OUT_OF_CORE":
        raise ValueError("an approved XGBoost OUT_OF_CORE configuration is required")
    if experiment.model.name != "xgboost":
        raise ValueError(
            "XGBoost external-memory trainer requires the approved XGBoost model"
        )
    if experiment.cleaning is not None or experiment.feature_engineering is not None:
        raise ValueError("XGBoost external memory does not support M3 operations")
    if (
        experiment.incremental_training is not None
        or experiment.lightgbm_sequence is not None
    ):
        raise ValueError("XGBoost requires xgboost_external_memory settings only")
    task = experiment.problem.task
    if task not in {"binary_classification", "regression"}:
        raise ValueError(
            "XGBoost external memory supports binary classification and regression"
        )
    if task == "binary_classification" and len(experiment.problem.classes) != 2:
        raise ValueError("XGBoost binary classification requires two approved classes")
    if experiment.problem.target in experiment.preprocessing.included_columns:
        raise ValueError("target cannot be included as an XGBoost predictor")
    if experiment.problem.target != experiment.preprocessing.target:
        raise ValueError("problem target differs from approved preprocessing target")
    IncrementalPreprocessor.validate_supported(experiment.preprocessing)
    if (
        train_source.row_count != experiment.sample_rows
        or train_source.manifest.partition_role != "train"
        or validation_source.manifest.partition_role != "validation"
        or train_source.manifest.dataset_fingerprint != experiment.dataset_hash
        or validation_source.manifest.dataset_fingerprint != experiment.dataset_hash
        or train_source.manifest.schema_fingerprint != experiment.schema_hash
        or validation_source.manifest.schema_fingerprint != experiment.schema_hash
        or train_source.manifest.split_identity
        != validation_source.manifest.split_identity
    ):
        raise ValueError("XGBoost shard identity differs from the approved plan")
    source_batch_cap = settings.max_source_batch_mb * 2**20
    for source, role in ((train_source, "training"), (validation_source, "validation")):
        if source.manifest.max_batch_rows < settings.batch_rows:
            raise ValueError(
                f"{role} shard batch-row cap is smaller than the approved "
                "XGBoost batch size"
            )
        if source.manifest.max_batch_bytes > source_batch_cap:
            raise MemoryError(
                f"{role} shard decoded-batch cap exceeds the approved "
                f"XGBoost source-batch limit ({source.manifest.max_batch_bytes:,} "
                f"> {source_batch_cap:,} bytes)"
            )
    features = list(experiment.preprocessing.included_columns)
    if not features:
        raise ValueError("XGBoost requires at least one predictor")
    required = set(features) | {experiment.problem.target}
    for source, role in ((train_source, "training"), (validation_source, "validation")):
        missing = sorted(required - set(source.schema.names))
        if missing:
            raise ValueError(f"{role} shards are missing approved columns: {missing}")
        for name in features:
            dtype = source.schema.field(name).type
            if not (
                pa.types.is_integer(dtype)
                or pa.types.is_floating(dtype)
                or pa.types.is_boolean(dtype)
            ):
                raise ValueError(
                    f"unsupported XGBoost feature dtype for {name!r}: {dtype}"
                )
    feature_count = len(features) + len(
        experiment.preprocessing.missing_indicator_columns
    )
    if feature_count > settings.max_features:
        raise MemoryError("XGBoost transformed feature width exceeds the approved cap")
    source_row_bytes = sum(
        max(1, field.type.bit_width // 8)
        for field in train_source.schema
        if field.name in required
        and (
            pa.types.is_integer(field.type)
            or pa.types.is_floating(field.type)
            or pa.types.is_boolean(field.type)
        )
    )
    estimate_parts = xgboost_external_memory_estimate(
        train_rows=train_source.row_count,
        validation_rows=validation_source.row_count,
        feature_count=feature_count,
        batch_rows=settings.batch_rows,
        threads=experiment.budget.threads,
        source_row_bytes=source_row_bytes,
        settings=settings,
        classification=task == "binary_classification",
        memory_gb=experiment.budget.memory_gb,
    )
    allowed = int(experiment.budget.memory_gb * 2**30 * 0.70)
    if estimate_parts["estimated_peak_bytes"] > allowed:
        raise MemoryError(
            "XGBoost estimated native/working memory exceeds the 70% admission "
            f"limit ({estimate_parts['estimated_peak_bytes']:,} > {allowed:,} bytes)"
        )
    cache_parent.mkdir(parents=True, exist_ok=True)
    disk = shutil.disk_usage(cache_parent)
    cache_bytes = estimate_parts["estimated_cache_bytes"]
    if disk.free < cache_bytes:
        raise OSError(
            f"insufficient scratch space for estimated XGBoost cache "
            f"({disk.free:,} free < {cache_bytes:,} estimated bytes)"
        )
    preprocessor = IncrementalPreprocessor(experiment.preprocessing)
    fit_started = time.perf_counter()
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
        target=experiment.problem.target,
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
    fit_preprocessing = time.perf_counter() - fit_started
    train_target_count, train_classes = _label_summary(
        train_source,
        target=experiment.problem.target,
        classes=experiment.problem.classes,
        task=task,
        batch_rows=settings.batch_rows,
    )
    y_valid = _labels(
        validation_source,
        target=experiment.problem.target,
        classes=experiment.problem.classes,
        task=task,
        batch_rows=settings.batch_rows,
    )
    if train_target_count != train_source.row_count:
        raise ValueError("XGBoost training target row count mismatch")
    if task == "binary_classification" and train_classes != {0, 1}:
        raise ValueError("XGBoost binary training partition must contain both classes")
    if task == "binary_classification" and set(np.unique(y_valid)) != {0, 1}:
        raise ValueError(
            "XGBoost binary validation partition must contain both classes"
        )
    params, rounds = xgboost_parameters(
        experiment.model,
        task=task,
        threads=experiment.budget.threads,
        seed=experiment.seed,
    )
    cache_parent.mkdir(parents=True, exist_ok=True)
    cache_started = time.perf_counter()
    with tempfile.TemporaryDirectory(
        prefix="glassbox-xgb-", dir=cache_parent
    ) as temp_name:
        cache_root = Path(temp_name)
        iterator = ShardDataIter(
            train_source,
            preprocessor,
            features=features,
            target=experiment.problem.target,
            classes=experiment.problem.classes,
            task=task,
            batch_rows=settings.batch_rows,
            cache_prefix=cache_root / "train",
        )
        matrix_started = time.perf_counter()
        dtrain = xgb.ExtMemQuantileDMatrix(
            iterator, max_bin=int(params["max_bin"]), nthread=experiment.budget.threads
        )
        if event_callback is not None:
            event_callback(
                "feature_transform_applied",
                "glassbox.xgboost_external_memory_preprocessor",
                operation_version="glassbox.xgboost_external_memory/1",
                input_partition="train",
                output_partition="train",
                rows=train_source.row_count,
            )
        matrix_seconds = time.perf_counter() - matrix_started
        cache_peak_bytes = _cache_size(cache_root)
        cache_limit_bytes = settings.max_cache_mb * 2**20
        if cache_peak_bytes > cache_limit_bytes:
            raise OSError(
                "observed XGBoost external-memory cache exceeds the approved "
                f"scratch cap ({cache_peak_bytes:,} > {cache_limit_bytes:,} bytes)"
            )
        if (
            dtrain.num_row() != train_source.row_count
            or dtrain.num_col() != feature_count
        ):
            raise ValueError("XGBoost external-memory matrix schema/count mismatch")
        fit_started = time.perf_counter()
        if event_callback is not None:
            event_callback(
                "model_fit_started",
                "model:xgboost",
                input_partition="train",
                fit_partition="train",
                rows=train_source.row_count,
            )
        booster = xgb.train(params, dtrain, num_boost_round=rounds, verbose_eval=False)
        fit_model = time.perf_counter() - fit_started
        if event_callback is not None:
            event_callback(
                "model_fit_completed",
                "model:xgboost",
                input_partition="train",
                fit_partition="train",
                rows=train_source.row_count,
            )
        cache_peak_bytes = max(cache_peak_bytes, _cache_size(cache_root))
        if cache_peak_bytes > cache_limit_bytes:
            raise OSError(
                "observed XGBoost external-memory cache exceeds the approved "
                f"scratch cap ({cache_peak_bytes:,} > {cache_limit_bytes:,} bytes)"
            )
        predict_started = time.perf_counter()
        prediction_parts: list[np.ndarray[Any, Any]] = []
        for batch in validation_source.iter_batches(
            settings.batch_rows, columns=[*features, experiment.problem.target]
        ):
            X = preprocessor.transform(batch.select(features).to_pandas())
            values = np.asarray(
                booster.predict(xgb.DMatrix(X, nthread=experiment.budget.threads)),
                dtype=np.float64,
            )
            if not np.all(np.isfinite(values)):
                raise ValueError("XGBoost produced non-finite validation predictions")
            prediction_parts.append(values)
        predictions = np.concatenate(prediction_parts)
        if len(predictions) != validation_source.row_count:
            raise ValueError("XGBoost validation prediction count mismatch")
        if event_callback is not None:
            event_callback(
                "feature_transform_applied",
                "glassbox.xgboost_external_memory_preprocessor",
                operation_version="glassbox.xgboost_external_memory/1",
                input_partition="validation",
                output_partition="validation",
                rows=validation_source.row_count,
            )
        prediction_seconds = time.perf_counter() - predict_started
        positive_index = (
            experiment.problem.classes.index(
                experiment.problem.positive_class or experiment.problem.classes[-1]
            )
            if task == "binary_classification"
            else 1
        )
        metrics = _validation_metrics(
            task, y_valid, predictions, positive_index=positive_index
        )
        if task == "binary_classification":
            positive_scores = predictions if positive_index == 1 else 1.0 - predictions
            # The binary:logistic objective always scores encoded class index 1;
            # class labels and score semantics are separated below.
            class_predictions = (predictions >= 0.5).astype(np.int64)
        else:
            positive_scores = None
            class_predictions = predictions
        cache_bytes_actual = cache_peak_bytes
        booster_bytes = bytes(booster.save_raw(raw_format="ubj"))
        del dtrain, iterator
    cache_cleanup = not cache_root.exists()
    if not cache_cleanup:
        raise OSError("XGBoost external-memory cache cleanup did not complete")
    return {
        "booster": booster,
        "state": state,
        "metrics": metrics,
        "y_validation": y_valid,
        "predictions_validation": class_predictions,
        "scores_validation": positive_scores,
        "feature_names": state.feature_names,
        "model_params": params,
        "num_boost_round": rounds,
        "xgboost_version": xgb.__version__,
        "model_bytes": len(booster_bytes),
        "timings": {
            "fit_preprocessing": fit_preprocessing,
            "dataset_construction": matrix_seconds,
            "fit_model": fit_model,
            "validation": prediction_seconds,
            "cache_lifetime": time.perf_counter() - cache_started,
        },
        "resource_estimate_bytes": estimate_parts["estimated_peak_bytes"],
        "resource_estimate_components": estimate_parts,
        "cache_bytes_estimated": estimate_parts["estimated_cache_bytes"],
        "cache_bytes_actual": cache_bytes_actual,
        "cache_cleanup": cache_cleanup,
        "preprocessing_identity": state.preprocessing_identity,
    }


def _validation_metrics(
    task: str,
    target: np.ndarray[Any, Any],
    prediction: np.ndarray[Any, Any],
    *,
    positive_index: int,
) -> dict[str, Any]:
    if len(target) != len(prediction) or not len(target):
        raise ValueError(
            "XGBoost validation labels/predictions are empty or misaligned"
        )
    if task == "binary_classification":
        from sklearn.metrics import (  # type: ignore[import-untyped]
            accuracy_score,
            average_precision_score,
            log_loss,
            roc_auc_score,
        )

        class_one_probability = np.clip(
            prediction, np.finfo(float).eps, 1 - np.finfo(float).eps
        )
        probability = (
            class_one_probability
            if positive_index == 1
            else 1.0 - class_one_probability
        )
        binary_target = (target == positive_index).astype(np.int8)
        probabilities = (
            np.column_stack((1.0 - class_one_probability, class_one_probability))
            if positive_index == 1
            else np.column_stack((class_one_probability, 1.0 - class_one_probability))
        )
        return {
            "roc_auc": float(roc_auc_score(binary_target, probability)),
            "average_precision": float(
                average_precision_score(binary_target, probability)
            ),
            "log_loss": float(log_loss(target, probabilities, labels=[0, 1])),
            "accuracy": float(accuracy_score(target, prediction >= 0.5)),
        }
    from sklearn.metrics import (
        mean_absolute_error,
        mean_squared_error,
        r2_score,
    )

    return {
        "rmse": float(math.sqrt(mean_squared_error(target, prediction))),
        "mae": float(mean_absolute_error(target, prediction)),
        "r2": float(r2_score(target, prediction)) if len(target) > 1 else None,
    }
