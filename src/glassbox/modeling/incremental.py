"""Bounded, deterministic preprocessing and SGD updates over ``BatchSource``."""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Literal

import numpy as np
import pandas as pd
import pyarrow as pa
from pydantic import BaseModel, ConfigDict, Field
from sklearn.linear_model import (  # type: ignore[import-untyped]
    SGDClassifier,
    SGDRegressor,
)

from glassbox.core.budget import ResourceBudget
from glassbox.engine.batches import BatchSource
from glassbox.modeling.evaluation import compute_metrics, tune_threshold
from glassbox.modeling.preprocessing.spec import PreprocessingSpec

if TYPE_CHECKING:
    from glassbox.modeling.experiment import ExperimentConfig


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


class IncrementalFeatureState(BaseModel):
    """Safe JSON state for the bounded numeric preprocessing subset."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    schema_version: Literal[1] = 1
    dataset_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    preprocessing_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    training_partition_identity: str = Field(min_length=1, max_length=256)
    plan_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    source_schema: list[dict[str, object]]
    training_rows: int = Field(ge=1)
    feature_names: list[str]
    means: dict[str, float]
    scales: dict[str, float]
    missing_indicators: list[str]
    state_identity: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def create(cls, values: dict[str, Any]) -> IncrementalFeatureState:
        unsigned = {
            key: value for key, value in values.items() if key != "state_identity"
        }
        values = {
            **unsigned,
            "state_identity": hashlib.sha256(_canonical(unsigned)).hexdigest(),
        }
        return cls.model_validate(values)

    def verify(self) -> bool:
        unsigned = self.model_dump(mode="json")
        identity = str(unsigned.pop("state_identity"))
        return hashlib.sha256(_canonical(unsigned)).hexdigest() == identity


class IncrementalPreprocessor:
    """Fit numeric moments on a source pass; transform each batch to float32."""

    def __init__(self, preprocessing: PreprocessingSpec) -> None:
        self.preprocessing = preprocessing
        self.state: IncrementalFeatureState | None = None

    @staticmethod
    def validate_supported(preprocessing: PreprocessingSpec) -> None:
        supported = set(preprocessing.numeric_columns) | set(
            preprocessing.boolean_columns
        )
        if len(preprocessing.included_columns) != len(
            set(preprocessing.included_columns)
        ):
            raise ValueError("out-of-core feature schema contains duplicate columns")
        unsupported = sorted(set(preprocessing.included_columns) - supported)
        if unsupported:
            raise ValueError(
                "incremental out-of-core preprocessing supports numerical and "
                "boolean predictors; "
                f"unsupported included columns: {unsupported}"
            )
        grouped_columns = preprocessing.numeric_columns + preprocessing.boolean_columns
        if len(grouped_columns) != len(set(grouped_columns)) or set(
            grouped_columns
        ) != set(preprocessing.included_columns):
            raise ValueError(
                "numeric and boolean groups must uniquely match included predictors"
            )
        if preprocessing.numeric_impute_strategy != "mean":
            raise ValueError(
                "incremental out-of-core preprocessing requires "
                "numeric_impute_strategy='mean'; "
                "exact median fitting is not in the supported incremental subset"
            )
        if preprocessing.nan_policy != "impute_and_indicate":
            raise ValueError(
                "incremental out-of-core preprocessing requires "
                "nan_policy='impute_and_indicate'"
            )
        if preprocessing.numeric_quantile_columns:
            raise ValueError(
                "quantile preprocessing is unsupported in incremental out-of-core mode"
            )
        if preprocessing.log_transform_numeric:
            raise ValueError(
                "numeric log transforms are unsupported in incremental out-of-core mode"
            )
        if not preprocessing.included_columns:
            raise ValueError("incremental out-of-core mode requires a predictor")
        excluded = {item.name for item in preprocessing.excluded_columns}
        if excluded & set(preprocessing.included_columns):
            raise ValueError("excluded predictors cannot re-enter the feature schema")
        if preprocessing.target in preprocessing.included_columns:
            raise ValueError("target cannot be part of the predictor schema")
        if len(preprocessing.missing_indicator_columns) != len(
            set(preprocessing.missing_indicator_columns)
        ) or set(preprocessing.missing_indicator_columns) - set(
            preprocessing.included_columns
        ):
            raise ValueError(
                "missingness indicators must uniquely name included columns"
            )
        if set(preprocessing.numeric_standard_columns) - set(
            preprocessing.numeric_columns
        ):
            raise ValueError("standard-scaled columns must be numerical predictors")

    @property
    def feature_names(self) -> list[str]:
        self._require_state()
        assert self.state is not None
        return list(self.state.feature_names)

    @property
    def state_identity(self) -> str:
        self._require_state()
        assert self.state is not None
        return self.state.state_identity

    def fit(
        self,
        source: BatchSource,
        *,
        target: str,
        dataset_fingerprint: str,
        batch_rows: int,
        scale: bool,
        plan_identity: str | None = None,
    ) -> IncrementalFeatureState:
        self.validate_supported(self.preprocessing)
        if target in self.preprocessing.included_columns:
            raise ValueError("target cannot be part of the out-of-core feature schema")
        names = list(self.preprocessing.included_columns)
        if set(names) != set(self.preprocessing.included_columns):
            raise ValueError(
                "preprocessing feature groups do not match included columns"
            )
        missing = sorted(set(names) - set(source.schema.names))
        if missing:
            raise ValueError(f"training source is missing predictor columns: {missing}")
        if target not in source.schema.names:
            raise ValueError(f"training source is missing target column {target!r}")
        count = {name: 0 for name in names}
        mean = {name: 0.0 for name in names}
        m2 = {name: 0.0 for name in names}
        total_rows = 0
        for batch in source.iter_batches(batch_rows, columns=names):
            frame = batch.to_pandas()
            total_rows += len(frame)
            for name in names:
                values = _numeric_values(frame[name], name)
                values = values[np.isfinite(values)]
                if not len(values):
                    continue
                batch_count = len(values)
                batch_mean = float(np.mean(values, dtype=np.float64))
                batch_m2 = float(np.sum((values - batch_mean) ** 2, dtype=np.float64))
                old_count = count[name]
                new_count = old_count + batch_count
                delta = batch_mean - mean[name]
                mean[name] += delta * batch_count / new_count
                m2[name] += (
                    batch_m2 + delta * delta * old_count * batch_count / new_count
                )
                count[name] = new_count
        if total_rows == 0:
            raise ValueError("cannot fit out-of-core preprocessing on an empty source")
        empty = [name for name, observed in count.items() if observed == 0]
        if empty:
            raise ValueError(f"all-null training predictors are unsupported: {empty}")
        scales = {
            name: (math.sqrt(max(m2[name] / count[name], 0.0)) if scale else 1.0)
            for name in names
        }
        scales = {name: value if value > 0 else 1.0 for name, value in scales.items()}
        indicators = [
            name
            for name in self.preprocessing.missing_indicator_columns
            if name in names
        ]
        feature_names = [*names, *(f"{name}__missing" for name in indicators)]
        source_schema = [
            {
                "name": field.name,
                "logical_type": str(field.type),
                "nullable": field.nullable,
            }
            for field in source.schema
        ]
        state = IncrementalFeatureState.create(
            {
                "schema_version": 1,
                "dataset_fingerprint": dataset_fingerprint,
                "preprocessing_identity": hashlib.sha256(
                    _canonical(self.preprocessing.model_dump(mode="json"))
                ).hexdigest(),
                "training_partition_identity": source.partition_identity,
                "plan_identity": plan_identity,
                "source_schema": source_schema,
                "training_rows": total_rows,
                "feature_names": feature_names,
                "means": mean,
                "scales": scales,
                "missing_indicators": indicators,
            }
        )
        self.state = state
        return state

    def transform(self, frame: pd.DataFrame) -> np.ndarray[Any, Any]:
        state = self._require_state()
        names = list(self.preprocessing.included_columns)
        missing = sorted(set(names) - set(frame.columns))
        if missing:
            raise ValueError(f"transform input is missing columns: {missing}")
        columns: list[np.ndarray[Any, Any]] = []
        for name in names:
            values = _numeric_values(frame[name], name)
            nulls = np.isnan(values)
            values[nulls] = state.means[name]
            if (
                self.preprocessing.scale_numeric
                and name in self.preprocessing.numeric_standard_columns
            ):
                values = (values - state.means[name]) / state.scales[name]
            if not np.all(np.isfinite(values)):
                raise ValueError(
                    f"non-finite values remain after preprocessing: {name}"
                )
            columns.append(values.astype(np.float32, copy=False))
        for name in state.missing_indicators:
            columns.append(frame[name].isna().to_numpy(dtype=np.float32))
        result = np.column_stack(columns).astype(np.float32, copy=False)
        if result.shape[1] != len(state.feature_names):
            raise ValueError("transformed feature width differs from fitted schema")
        return result

    def _require_state(self) -> IncrementalFeatureState:
        if self.state is None:
            raise RuntimeError("incremental preprocessor has not been fitted")
        return self.state

    @classmethod
    def from_state_document(
        cls, preprocessing: PreprocessingSpec, payload: object
    ) -> IncrementalPreprocessor:
        state = IncrementalFeatureState.model_validate(payload)
        if not state.verify():
            raise ValueError("incremental preprocessing state integrity check failed")
        identity = hashlib.sha256(
            _canonical(preprocessing.model_dump(mode="json"))
        ).hexdigest()
        if identity != state.preprocessing_identity:
            raise ValueError("incremental preprocessing state does not match config")
        instance = cls(preprocessing)
        instance.state = state
        return instance


def _numeric_values(series: pd.Series[Any], name: str) -> np.ndarray[Any, Any]:
    try:
        converted = pd.to_numeric(series, errors="raise")
        values = np.array(
            converted.to_numpy(dtype=np.float64, na_value=np.nan),
            dtype=np.float64,
            copy=True,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"predictor {name!r} is not numeric") from exc
    if np.any(np.isinf(values)):
        raise ValueError(f"predictor {name!r} contains infinite values")
    return values


def incremental_memory_estimate(
    preprocessing: PreprocessingSpec,
    *,
    batch_rows: int,
    source_row_bytes: int,
    budget: ResourceBudget,
    validation_rows: int,
    feature_count: int,
    classification: bool,
    score_fraction: float,
) -> dict[str, int]:
    """Conservative admission estimates; not a reservation or RSS guarantee."""
    batch = batch_rows * max(source_row_bytes, 1)
    transformed = batch_rows * max(feature_count, 1) * 4
    conversion = batch * 2 + transformed * 2
    model = max(feature_count, 1) * 8 * (2 if classification else 1)
    # Includes retained target/prediction/score arrays and concatenation/metric
    # workspace; exact rank metrics require bounded global score storage.
    metric_per_row = 96 if classification else 64
    metric = validation_rows * metric_per_row
    allowed = int(budget.memory_gb * 1024**3 * 0.7)
    metric_allowed = int(budget.memory_gb * 1024**3 * score_fraction)
    if metric > metric_allowed:
        raise ValueError(
            f"exact validation metric buffers estimate {metric:,} bytes, above "
            f"the configured {score_fraction:.0%} memory slice ({metric_allowed:,}); "
            "reduce validation rows or request a mergeable metric"
        )
    parts = {
        "arrow_batch_bytes": batch,
        "conversion_working_bytes": conversion,
        "transformed_batch_bytes": transformed,
        "model_state_bytes": model,
        "validation_score_bytes": metric,
    }
    if sum(parts.values()) > allowed:
        raise ValueError(
            f"out-of-core SGD estimate {sum(parts.values()):,} bytes exceeds "
            f"70% of ResourceBudget ({allowed:,})"
        )
    return parts


def _target_values(
    batch: pa.RecordBatch, target: str, classes: list[str], task: str
) -> np.ndarray[Any, Any]:
    series = batch.column(batch.schema.get_field_index(target)).to_pandas()
    if task == "regression":
        try:
            values = np.asarray(
                pd.to_numeric(series, errors="raise").to_numpy(dtype=np.float64),
                dtype=np.float64,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("regression target contains non-numeric values") from exc
        if not np.all(np.isfinite(values)):
            raise ValueError("regression target contains missing or non-finite values")
        return values
    mapping = {label: index for index, label in enumerate(classes)}
    labels = series.astype("string").to_numpy(dtype=str)
    unknown = sorted(set(labels) - set(mapping))
    if unknown:
        raise ValueError(f"training target contains unapproved classes: {unknown}")
    return np.asarray([mapping[value] for value in labels], dtype=np.int64)


def _class_probability_matrix(
    positive_scores: np.ndarray[Any, Any], positive_index: int
) -> np.ndarray[Any, Any]:
    """Return probabilities in the estimator's stable encoded class order."""
    if positive_index == 1:
        return np.column_stack((1.0 - positive_scores, positive_scores))
    return np.column_stack((positive_scores, 1.0 - positive_scores))


class _RegressionMetricAccumulator:
    """Mergeable regression metric state for batched validation."""

    def __init__(self) -> None:
        self.count = 0
        self.absolute_error = 0.0
        self.squared_error = 0.0
        self.absolute_percentage_error = 0.0
        self.has_zero_target = False
        self.target_mean = 0.0
        self.target_m2 = 0.0

    def update(
        self, actual: np.ndarray[Any, Any], predicted: np.ndarray[Any, Any]
    ) -> None:
        actual_values = np.asarray(actual, dtype=np.float64)
        predicted_values = np.asarray(predicted, dtype=np.float64)
        errors = predicted_values - actual_values
        size = len(actual_values)
        if size == 0:
            return
        batch_mean = float(np.mean(actual_values))
        batch_m2 = float(np.sum(np.square(actual_values - batch_mean)))
        combined_count = self.count + size
        delta = batch_mean - self.target_mean
        self.target_m2 += batch_m2 + delta * delta * self.count * size / combined_count
        self.target_mean += delta * size / combined_count
        self.count = combined_count
        self.absolute_error += float(np.sum(np.abs(errors)))
        self.squared_error += float(np.sum(np.square(errors)))
        if np.any(actual_values == 0):
            self.has_zero_target = True
        elif not self.has_zero_target:
            self.absolute_percentage_error += float(
                np.sum(np.abs(errors / actual_values))
            )

    def metrics(self) -> dict[str, Any]:
        if self.count == 0:
            raise ValueError("validation partition is empty")
        mse = self.squared_error / self.count
        if self.count <= 1:
            r2: float | None = None
            r2_reason = "R2 requires at least two observations"
        elif self.target_m2 == 0:
            r2 = 1.0 if self.squared_error == 0 else 0.0
            r2_reason = None
        else:
            r2 = 1.0 - self.squared_error / self.target_m2
            r2_reason = None
        result: dict[str, Any] = {
            "mae": self.absolute_error / self.count,
            "mse": mse,
            "rmse": float(np.sqrt(mse)),
            "r2": r2,
            "mape": (
                None
                if self.has_zero_target
                else self.absolute_percentage_error / self.count
            ),
        }
        if r2_reason:
            result["r2_reason"] = r2_reason
        if self.has_zero_target:
            result["mape_reason"] = "MAPE is undefined when y_true contains zero"
        return result


def train_incremental(
    train_source: BatchSource,
    validation_source: BatchSource,
    *,
    experiment: ExperimentConfig,
    plan_identity: str | None = None,
    event_callback: Callable[..., None] | None = None,
) -> dict[str, Any]:
    """Fit and validate an approved binary/regression SGD config in bounded passes."""
    model_name = experiment.model.name
    task = experiment.problem.task
    if model_name not in {"sgd_classifier", "sgd_regressor"}:
        raise ValueError(f"unsupported out-of-core model {model_name!r}")
    if model_name == "sgd_classifier" and task != "binary_classification":
        raise ValueError(
            "SGDClassifier out-of-core mode supports binary classification"
        )
    if model_name == "sgd_regressor" and task != "regression":
        raise ValueError("SGDRegressor out-of-core mode requires a regression target")
    if experiment.training_mode != "OUT_OF_CORE":
        raise ValueError("incremental trainer requires approved OUT_OF_CORE mode")
    if experiment.incremental_training is None:
        raise ValueError("approved incremental training settings are required")
    if experiment.cleaning is not None or experiment.feature_engineering is not None:
        raise ValueError(
            "approved cleaning and M3 feature transformations are not in the "
            "incremental preprocessing subset"
        )
    if experiment.problem.target != experiment.preprocessing.target:
        raise ValueError("problem target differs from approved preprocessing target")
    if task == "binary_classification" and len(experiment.problem.classes) != 2:
        raise ValueError("SGDClassifier requires exactly two approved classes")
    settings = experiment.incremental_training
    preprocessor = IncrementalPreprocessor(experiment.preprocessing)
    feature_count = len(experiment.preprocessing.included_columns) + len(
        experiment.preprocessing.missing_indicator_columns
    )
    source_row_bytes = sum(
        max(8, field.type.bit_width // 8)
        if pa.types.is_integer(field.type)
        or pa.types.is_floating(field.type)
        or pa.types.is_boolean(field.type)
        else 1024
        for field in train_source.schema
        if field.name
        in set(experiment.preprocessing.included_columns) | {experiment.problem.target}
    )
    estimate = incremental_memory_estimate(
        experiment.preprocessing,
        batch_rows=settings.batch_rows,
        source_row_bytes=source_row_bytes,
        budget=experiment.budget,
        validation_rows=validation_source.row_count,
        feature_count=feature_count,
        classification=task == "binary_classification",
        score_fraction=settings.validation_score_memory_fraction,
    )
    train_columns = [
        *experiment.preprocessing.included_columns,
        experiment.problem.target,
    ]
    if len(train_columns) != len(set(train_columns)):
        raise ValueError("target cannot be included as an out-of-core predictor")
    schema_names = train_source.schema.names
    if any(name not in schema_names for name in train_columns):
        raise ValueError("training shards do not match the approved feature schema")
    for name in experiment.preprocessing.numeric_columns:
        field_type = train_source.schema.field(name).type
        if not (
            pa.types.is_integer(field_type)
            or pa.types.is_floating(field_type)
            or pa.types.is_decimal(field_type)
        ):
            raise ValueError(
                f"approved numerical predictor {name!r} has type {field_type}"
            )
    for name in experiment.preprocessing.boolean_columns:
        if not pa.types.is_boolean(train_source.schema.field(name).type):
            raise ValueError(f"approved boolean predictor {name!r} is not boolean")
    validation_names = validation_source.schema.names
    if any(name not in validation_names for name in train_columns):
        raise ValueError("validation shards do not match the approved feature schema")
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
    fit_preprocessing_seconds = time.perf_counter() - fit_started
    class_labels: set[int] = set()
    target_validation_started = time.perf_counter()
    for batch in train_source.iter_batches(
        settings.batch_rows, columns=[experiment.problem.target]
    ):
        checked = _target_values(
            batch, experiment.problem.target, experiment.problem.classes, task
        )
        if task == "binary_classification":
            class_labels.update(int(item) for item in np.unique(checked))
    if task == "binary_classification" and class_labels != {0, 1}:
        raise ValueError("binary training partition must contain both approved classes")
    target_validation_seconds = time.perf_counter() - target_validation_started
    if task == "binary_classification":
        if len(experiment.problem.classes) != 2:
            raise ValueError("SGDClassifier requires exactly two approved classes")
        estimator: Any = SGDClassifier(
            loss="log_loss",
            alpha=settings.alpha,
            penalty=settings.penalty,
            learning_rate=settings.learning_rate,
            eta0=settings.eta0,
            power_t=settings.power_t,
            random_state=experiment.seed,
            shuffle=False,
            n_jobs=1,
        )
    else:
        estimator = SGDRegressor(
            loss="squared_error",
            alpha=settings.alpha,
            penalty=settings.penalty,
            learning_rate=settings.learning_rate,
            eta0=settings.eta0,
            power_t=settings.power_t,
            random_state=experiment.seed,
            shuffle=False,
        )
    fit_model_started = time.perf_counter()
    if event_callback is not None:
        event_callback(
            "model_fit_started",
            f"model:{model_name}",
            input_partition="train",
            fit_partition="train",
            rows=train_source.row_count,
        )
    update_count = 0
    for epoch in range(settings.epochs):
        seen_rows = 0
        for batch in train_source.iter_batches(
            settings.batch_rows, columns=train_columns
        ):
            frame = batch.to_pandas()
            y = _target_values(
                batch, experiment.problem.target, experiment.problem.classes, task
            )
            X = preprocessor.transform(frame)
            if task == "binary_classification":
                if update_count == 0:
                    estimator.partial_fit(
                        X, y, classes=np.asarray([0, 1], dtype=np.int64)
                    )
                else:
                    estimator.partial_fit(X, y)
            else:
                estimator.partial_fit(X, y)
            if not np.all(np.isfinite(np.asarray(estimator.coef_, dtype=float))):
                raise ValueError("SGD update produced non-finite model coefficients")
            if not np.all(np.isfinite(np.asarray(estimator.intercept_, dtype=float))):
                raise ValueError("SGD update produced a non-finite model intercept")
            seen_rows += len(y)
            update_count += 1
        if seen_rows != train_source.row_count:
            raise ValueError(
                f"training epoch {epoch + 1} read {seen_rows} rows; expected "
                f"{train_source.row_count}"
            )
    fit_model_seconds = time.perf_counter() - fit_model_started
    if event_callback is not None:
        event_callback(
            "feature_transform_applied",
            "glassbox.incremental_preprocessor",
            operation_version="glassbox.incremental/1",
            input_partition="train",
            output_partition="train",
            rows=train_source.row_count,
        )
    if event_callback is not None:
        event_callback(
            "model_fit_completed",
            f"model:{model_name}",
            input_partition="train",
            fit_partition="train",
            rows=train_source.row_count,
        )
    y_parts: list[np.ndarray[Any, Any]] = []
    score_parts: list[np.ndarray[Any, Any]] = []
    sample_targets: list[np.ndarray[Any, Any]] = []
    sample_predictions: list[np.ndarray[Any, Any]] = []
    sample_scores: list[np.ndarray[Any, Any]] = []
    sample_count = 0
    validation_rows = 0
    regression_metrics = _RegressionMetricAccumulator()
    classification_log_loss_sum = 0.0
    validation_started = time.perf_counter()
    for batch in validation_source.iter_batches(
        settings.batch_rows, columns=train_columns
    ):
        frame = batch.to_pandas()
        y = _target_values(
            batch, experiment.problem.target, experiment.problem.classes, task
        )
        X = preprocessor.transform(frame)
        prediction = estimator.predict(X)
        if not np.all(np.isfinite(np.asarray(prediction, dtype=float))):
            raise ValueError("model generated non-finite validation predictions")
        prediction_values = np.asarray(prediction)
        take = min(1000 - sample_count, len(y))
        if take > 0:
            sample_targets.append(y[:take])
            sample_predictions.append(prediction_values[:take])
            sample_count += take
        validation_rows += len(y)
        if task == "binary_classification":
            positive_index = experiment.problem.classes.index(
                experiment.problem.positive_class or experiment.problem.classes[-1]
            )
            scores = estimator.predict_proba(X)[:, positive_index]
            if not np.all(np.isfinite(scores)):
                raise ValueError("model generated non-finite validation scores")
            positive_targets = (y == positive_index).astype(np.float64)
            clipped_scores = np.clip(
                scores, np.finfo(np.float64).eps, 1.0 - np.finfo(np.float64).eps
            )
            classification_log_loss_sum += float(
                np.sum(
                    -positive_targets * np.log(clipped_scores)
                    - (1.0 - positive_targets) * np.log1p(-clipped_scores)
                )
            )
            if take > 0:
                sample_scores.append(scores[:take])
            y_parts.append(y)
            score_parts.append(scores)
        else:
            regression_metrics.update(y, prediction_values)
    if validation_rows == 0:
        raise ValueError("validation partition is empty")
    if validation_rows != validation_source.row_count:
        raise ValueError("validation row count changed during batched evaluation")
    if event_callback is not None:
        event_callback(
            "feature_transform_applied",
            "glassbox.incremental_preprocessor",
            operation_version="glassbox.incremental/1",
            input_partition="validation",
            output_partition="validation",
            rows=validation_rows,
        )
    threshold = None
    if task == "binary_classification":
        y_valid = np.concatenate(y_parts)
        scores = np.concatenate(score_parts)
        if len(np.unique(y_valid)) != 2:
            raise ValueError("binary validation metrics require both approved classes")
        positive_index = experiment.problem.classes.index(
            experiment.problem.positive_class or experiment.problem.classes[-1]
        )
        if scores is None:
            raise ValueError("binary validation scores are unavailable")
        threshold = tune_threshold((y_valid == positive_index).astype(np.int64), scores)
        predicted = np.where(scores >= threshold, positive_index, 1 - positive_index)
        metrics = compute_metrics(
            task,
            y_valid,
            predicted,
            _class_probability_matrix(scores, positive_index),
            positive_class=positive_index,
            threshold=threshold,
        )
        metrics["log_loss"] = classification_log_loss_sum / validation_rows
        sampled_targets = np.concatenate(sample_targets)
        sampled_predictions = np.concatenate(sample_predictions)
        sampled_scores = np.concatenate(sample_scores) if sample_scores else None
    else:
        metrics = regression_metrics.metrics()
        sampled_targets = np.concatenate(sample_targets)
        sampled_predictions = np.concatenate(sample_predictions)
        sampled_scores = None
    validation_seconds = time.perf_counter() - validation_started
    return {
        "estimator": estimator,
        "preprocessor": preprocessor,
        "state": state,
        "metrics": metrics,
        "y_validation": sampled_targets,
        "predictions_validation": sampled_predictions,
        "scores_validation": sampled_scores,
        "timings": {
            "fit_preprocessing": fit_preprocessing_seconds,
            "validate_training_target": target_validation_seconds,
            "fit_model": fit_model_seconds,
            "validation": validation_seconds,
        },
        "updates": update_count,
        "epochs": settings.epochs,
        "rows_per_epoch": train_source.row_count,
        "resource_estimate_bytes": estimate,
        "plan_identity": plan_identity,
        "partition_identity": train_source.partition_identity,
    }
