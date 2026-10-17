"""Focused tests for bounded incremental preprocessing and SGD updates."""

from __future__ import annotations

from collections.abc import Iterator, Sequence

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sklearn.linear_model import SGDClassifier, SGDRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from glassbox.core.budget import ResourceBudget
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.incremental import (
    IncrementalPreprocessor,
    _RegressionMetricAccumulator,
    incremental_memory_estimate,
    train_incremental,
)
from glassbox.modeling.incremental_config import IncrementalTrainingConfig
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.search import SearchSpec
from glassbox.modeling.split import SplitSpec


class MemoryBatchSource:
    """Tiny repeatable Arrow source that exercises the public BatchSource seam."""

    def __init__(self, frame: pd.DataFrame, identity: str) -> None:
        self.table = pa.Table.from_pandas(frame, preserve_index=False)
        self._identity = identity

    @property
    def schema(self) -> pa.Schema:
        return self.table.schema

    @property
    def row_count(self) -> int:
        return self.table.num_rows

    @property
    def partition_identity(self) -> str:
        return self._identity

    def iter_batches(
        self, batch_size: int, columns: Sequence[str] | None = None
    ) -> Iterator[pa.RecordBatch]:
        yield from self.table.select(columns or self.table.column_names).to_batches(
            max_chunksize=batch_size
        )


def test_regression_metric_accumulator_merges_batches() -> None:
    actual = np.asarray([1.2, -2.0, 3.1, 0.4, 8.0])
    predicted = np.asarray([1.0, -1.7, 2.7, 0.2, 7.0])
    accumulator = _RegressionMetricAccumulator()
    accumulator.update(actual[:2], predicted[:2])
    accumulator.update(actual[2:], predicted[2:])
    metrics = accumulator.metrics()
    assert metrics["mae"] == pytest.approx(mean_absolute_error(actual, predicted))
    assert metrics["mse"] == pytest.approx(mean_squared_error(actual, predicted))
    assert metrics["rmse"] == pytest.approx(
        np.sqrt(mean_squared_error(actual, predicted))
    )
    assert metrics["r2"] == pytest.approx(r2_score(actual, predicted))
    assert metrics["mape"] == pytest.approx(
        float(np.mean(np.abs((predicted - actual) / actual)))
    )


def test_regression_metric_accumulator_preserves_undefined_metric_reasons() -> None:
    accumulator = _RegressionMetricAccumulator()
    accumulator.update(np.asarray([0.0]), np.asarray([1.0]))
    metrics = accumulator.metrics()
    assert metrics["r2"] is None
    assert metrics["r2_reason"] == "R2 requires at least two observations"
    assert metrics["mape"] is None
    assert metrics["mape_reason"] == "MAPE is undefined when y_true contains zero"


def _preprocessing(*, imputation: str = "mean") -> PreprocessingSpec:
    return PreprocessingSpec(
        model_family="linear",
        included_columns=["signal"],
        excluded_columns=[],
        numeric_columns=["signal"],
        numeric_standard_columns=["signal"],
        boolean_columns=[],
        categorical_low_columns=[],
        categorical_high_columns=[],
        datetime_columns=[],
        gbdt_categorical_columns=[],
        target="target",
        numeric_impute_strategy=imputation,  # type: ignore[arg-type]
        scale_numeric=True,
        log_transform_numeric=False,
        min_frequency=1,
        frequency_smoothing=1.0,
        missing_indicator_columns=["signal"],
        nan_policy="impute_and_indicate",
        low_cardinality_max=30,
        gbdt_category_max_levels=5000,
        training_mode="OUT_OF_CORE",
    )


def _experiment(
    task: str = "binary_classification", *, batch_rows: int = 16
) -> ExperimentConfig:
    classes = ["0", "1"] if task == "binary_classification" else []
    problem = ProblemSpec(
        target="target",
        task=task,  # type: ignore[arg-type]
        classes=classes,
        positive_class="1" if classes else None,
        primary_metric="roc_auc" if classes else "rmse",
        metric_direction="maximize" if classes else "minimize",
        n_target_rows_dropped=0,
    )
    model_name = "sgd_classifier" if classes else "sgd_regressor"
    return ExperimentConfig(
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        problem=problem,
        split=SplitSpec(strategy="random"),
        preprocessing=_preprocessing(),
        training_mode="OUT_OF_CORE",
        sample_rows=256,
        model=ModelSpec(
            name=model_name,
            params={
                "task": task,
                "loss": "log_loss" if classes else "squared_error",
                "input_features": 1,
                "dataset_rows": 256,
            },
            seed=19,
        ),
        search=SearchSpec(),
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=3),
        incremental_training=IncrementalTrainingConfig(
            batch_rows=batch_rows,
            epochs=3,
            learning_rate="constant",
            eta0=0.01,
            alpha=0.0001,
        ),
        seed=19,
        primary_metric=problem.primary_metric,
    )


def _frames(task: str = "binary_classification") -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(512)
    x = rng.normal(size=256)
    x[2::17] = np.nan
    # The first batch observes one class only; later batches supply class one.
    y = np.asarray([0] * 32 + [1] * 32 + [0, 1] * 96, dtype=np.int64)
    train = pd.DataFrame({"signal": x, "target": y.astype(str)})
    valid_x = rng.normal(size=64)
    valid_x[-1] = 1000.0
    valid_y = np.asarray([0, 1] * 32, dtype=np.int64)
    validation = pd.DataFrame({"signal": valid_x, "target": valid_y.astype(str)})
    if task == "regression":
        train["target"] = rng.normal(size=len(train))
        validation["target"] = rng.normal(size=len(validation))
    return train, validation


def test_training_fit_is_train_only_with_independent_streaming_moments() -> None:
    train_frame, valid_frame = _frames()
    source = MemoryBatchSource(train_frame, "train-partition")
    preprocessor = IncrementalPreprocessor(_preprocessing())
    state = preprocessor.fit(
        source,
        target="target",
        dataset_fingerprint="a" * 64,
        batch_rows=13,
        scale=True,
    )
    expected_mean = float(train_frame["signal"].mean())
    expected_scale = float(train_frame["signal"].std(ddof=0))
    assert state.means["signal"] == pytest.approx(expected_mean, abs=1e-12)
    assert state.scales["signal"] == pytest.approx(expected_scale, abs=1e-12)
    before = state.model_dump(mode="json")
    first = preprocessor.transform(valid_frame)
    second = preprocessor.transform(valid_frame)
    assert first.shape == (len(valid_frame), 2)
    assert np.array_equal(first, second)
    assert state.model_dump(mode="json") == before


@pytest.mark.parametrize("task", ["binary_classification", "regression"])
def test_partial_fit_runs_deterministically_over_repeated_batches(task: str) -> None:
    train_frame, valid_frame = _frames(task)
    train = MemoryBatchSource(train_frame, "train-identity")
    valid = MemoryBatchSource(valid_frame, "valid-identity")
    config = _experiment(task)
    events: list[tuple[str, str, dict[str, object]]] = []

    def record_event(event_type: str, operation_id: str, **fields: object) -> None:
        events.append((event_type, operation_id, fields))

    first = train_incremental(
        train,
        valid,
        experiment=config,
        plan_identity="c" * 64,
        event_callback=record_event,
    )
    second = train_incremental(train, valid, experiment=config, plan_identity="c" * 64)
    assert first["updates"] == 48
    assert first["epochs"] == 3
    assert first["metrics"] == second["metrics"]
    assert np.array_equal(
        first["predictions_validation"], second["predictions_validation"]
    )
    assert np.array_equal(first["estimator"].coef_, second["estimator"].coef_)
    assert first["state"].state_identity == second["state"].state_identity
    assert first["state"].training_partition_identity == "train-identity"
    assert first["state"].plan_identity == "c" * 64
    assert [event[0] for event in events].count("preprocessing_fit_started") == 1
    assert [event[0] for event in events].count("preprocessing_fit_completed") == 1
    assert [event[0] for event in events].count("model_fit_started") == 1
    assert [event[0] for event in events].count("model_fit_completed") == 1
    assert all(
        event[2].get("fit_partition") == "train"
        for event in events
        if event[0]
        in {
            "preprocessing_fit_started",
            "preprocessing_fit_completed",
            "model_fit_started",
            "model_fit_completed",
        }
    )
    assert {event[2].get("output_partition") for event in events} >= {
        "train",
        "validation",
    }

    reference = (
        SGDClassifier(
            loss="log_loss",
            alpha=config.incremental_training.alpha,
            penalty=config.incremental_training.penalty,
            learning_rate=config.incremental_training.learning_rate,
            eta0=config.incremental_training.eta0,
            power_t=config.incremental_training.power_t,
            random_state=config.seed,
            shuffle=False,
            n_jobs=1,
        )
        if task == "binary_classification"
        else SGDRegressor(
            loss="squared_error",
            alpha=config.incremental_training.alpha,
            penalty=config.incremental_training.penalty,
            learning_rate=config.incremental_training.learning_rate,
            eta0=config.incremental_training.eta0,
            power_t=config.incremental_training.power_t,
            random_state=config.seed,
            shuffle=False,
        )
    )
    reference_preprocessor = IncrementalPreprocessor(_preprocessing())
    reference_preprocessor.fit(
        train,
        target="target",
        dataset_fingerprint=config.dataset_hash,
        batch_rows=config.incremental_training.batch_rows,
        scale=True,
    )
    update = 0
    for _ in range(config.incremental_training.epochs):
        offset = 0
        for batch in train.iter_batches(config.incremental_training.batch_rows):
            frame = batch.to_pandas()
            target = (
                frame["target"].astype(int).to_numpy()
                if task == "binary_classification"
                else pd.to_numeric(frame["target"]).to_numpy(dtype=float)
            )
            features = reference_preprocessor.transform(frame)
            if task == "binary_classification" and update == 0:
                reference.partial_fit(features, target, classes=np.array([0, 1]))
            else:
                reference.partial_fit(features, target)
            offset += len(target)
            update += 1
        assert offset == train.row_count
    assert np.array_equal(first["estimator"].coef_, reference.coef_)
    assert np.array_equal(first["estimator"].intercept_, reference.intercept_)


def test_out_of_core_approval_identity_binds_incremental_settings() -> None:
    config = _experiment()
    changed = config.model_copy(
        update={
            "incremental_training": config.incremental_training.model_copy(
                update={"epochs": 4}
            )
        }
    )
    assert config.config_hash != changed.config_hash


def test_out_of_core_rejects_bootstrap_over_sampled_validation_payload() -> None:
    config = _experiment()
    with pytest.raises(ValueError, match="bootstrap intervals"):
        ExperimentConfig.model_validate(
            {
                **config.model_dump(),
                "search": {
                    **config.search.model_dump(),
                    "bootstrap_repetitions": 10,
                },
            }
        )


def test_out_of_core_rejects_non_incremental_dummy_candidate() -> None:
    config = _experiment()
    invalid = config.model_dump()
    invalid["model"]["name"] = "dummy"
    with pytest.raises(ValueError, match="only SGD classifier and regressor"):
        ExperimentConfig.model_validate(invalid)


def test_unsupported_median_or_categorical_preprocessing_is_rejected() -> None:
    with pytest.raises(ValueError, match="numeric_impute_strategy='mean'"):
        IncrementalPreprocessor.validate_supported(_preprocessing(imputation="median"))
    categorical = _preprocessing().model_copy(
        update={
            "included_columns": ["signal", "city"],
            "categorical_low_columns": ["city"],
        }
    )
    with pytest.raises(ValueError, match="unsupported included columns"):
        IncrementalPreprocessor.validate_supported(categorical)


def test_corrupt_incremental_state_is_rejected() -> None:
    train_frame, _ = _frames()
    preprocessor = IncrementalPreprocessor(_preprocessing())
    state = preprocessor.fit(
        MemoryBatchSource(train_frame, "train"),
        target="target",
        dataset_fingerprint="a" * 64,
        batch_rows=32,
        scale=True,
    )
    corrupt = state.model_dump(mode="json")
    corrupt["means"]["signal"] += 1
    with pytest.raises(ValueError, match="integrity check failed"):
        IncrementalPreprocessor.from_state_document(_preprocessing(), corrupt)


def test_resource_admission_rejects_unbounded_batch_and_validation_storage() -> None:
    with pytest.raises(ValueError, match="70% of ResourceBudget"):
        incremental_memory_estimate(
            _preprocessing(),
            batch_rows=10_000_000,
            source_row_bytes=32,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=3),
            validation_rows=10,
            feature_count=8,
            classification=True,
            score_fraction=0.2,
        )
    with pytest.raises(ValueError, match="exact validation metric buffers"):
        incremental_memory_estimate(
            _preprocessing(),
            batch_rows=8,
            source_row_bytes=16,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=3),
            validation_rows=5_000_000,
            feature_count=2,
            classification=True,
            score_fraction=0.2,
        )


def test_generated_training_and_portable_raw_prediction(tmp_path) -> None:
    import json
    import os
    import subprocess
    import sys

    from glassbox.artifacts.generator import generate_sources
    from glassbox.artifacts.package import build_package, verify_manifest
    from glassbox.engine.fingerprints import dataset_hash, parquet_schema, schema_hash
    from glassbox.engine.shards import write_parquet_shards
    from glassbox.engine.types import DatasetRef
    from glassbox.modeling.trainers import default_registry

    train_frame, validation_frame = _frames()
    raw = pd.concat([train_frame, validation_frame], ignore_index=True)
    dataset_path = tmp_path / "raw.parquet"
    pq.write_table(pa.Table.from_pandas(raw, preserve_index=False), dataset_path)
    fingerprint = dataset_hash(dataset_path)
    source_schema_hash = schema_hash(parquet_schema(dataset_path))
    plan_id = "c" * 64
    config = _experiment().model_copy(
        update={"dataset_hash": fingerprint, "schema_hash": source_schema_hash}
    )
    trainer = default_registry().get("sgd_classifier")
    generated, config_json = generate_sources(config, config.model, trainer)
    source_dir = tmp_path / "generated"
    source_dir.mkdir()
    for name, content in generated.items():
        output_path = source_dir / name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(content, encoding="utf-8")
    (source_dir / "config.json").write_text(config_json, encoding="utf-8")

    dataset = DatasetRef(path=dataset_path)
    split_id = "d" * 64
    train_path = tmp_path / "train-shards"
    validation_path = tmp_path / "validation-shards"
    budget = config.budget
    write_parquet_shards(
        dataset,
        train_path,
        dataset_fingerprint=fingerprint,
        split_identity=split_id,
        partition_role="train",
        partition_identity="e" * 64,
        budget=budget,
        rows_per_shard=64,
        batch_rows=32,
        max_batch_bytes=1024 * 1024,
        row_indices=np.arange(len(train_frame), dtype=np.int64),
    )
    write_parquet_shards(
        dataset,
        validation_path,
        dataset_fingerprint=fingerprint,
        split_identity=split_id,
        partition_role="validation",
        partition_identity="f" * 64,
        budget=budget,
        rows_per_shard=64,
        batch_rows=32,
        max_batch_bytes=1024 * 1024,
        row_indices=np.arange(len(train_frame), len(raw), dtype=np.int64),
    )
    output = tmp_path / "model-output"
    environment = {**os.environ, "OMP_NUM_THREADS": "1", "PYTHONHASHSEED": "0"}
    training = subprocess.run(
        [
            sys.executable,
            str(source_dir / "training.py"),
            "--data",
            str(dataset_path),
            "--out",
            str(output),
            "--threads",
            "1",
            "--skip-hash-check",
            "--runner-hash-verified",
            "--train-shards",
            str(train_path),
            "--validation-shards",
            str(validation_path),
            "--split-identity",
            split_id,
            "--partition-identity",
            "a" * 64,
            "--plan-identity",
            plan_id,
        ],
        cwd=source_dir,
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    assert training.returncode == 0, training.stderr
    state = json.loads(
        (output / "incremental_preprocessing_state.json").read_text(encoding="utf-8")
    )
    assert state["plan_identity"] == plan_id
    assert state["training_partition_identity"] == "e" * 64
    assert (
        json.loads((output / "run_info.json").read_text())["incremental_training"][
            "updates"
        ]
        == 48
    )

    metadata_files = {
        "incremental-preprocessing.json": state,
        "plan.json": {"plan_identity": plan_id},
        "experiment.json": {"experiment_id": "EXP-2026-00001"},
    }
    package = tmp_path / "package"
    build_package(
        package,
        source_files=generated,
        config_json=config_json,
        model_dir=output / "model",
        metadata_files=metadata_files,
        comparison={},
        metrics=json.loads((output / "metrics.json").read_text()),
        environment={"seed": config.seed, "threads": 1},
        model_name="sgd_classifier",
    )
    assert verify_manifest(package) == []
    predictions_path = tmp_path / "predictions.parquet"
    prediction = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(dataset_path),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(predictions_path),
            "--chunk-rows",
            "17",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    assert prediction.returncode == 0, prediction.stderr
    predicted = pq.read_table(predictions_path).column("prediction").to_pylist()
    assert len(predicted) == len(raw)
