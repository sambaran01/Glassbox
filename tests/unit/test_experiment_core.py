"""Unit coverage for immutable experiments, trainer rendering and evaluation."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from glassbox.core.budget import ResourceBudget
from glassbox.experiments.compare import compare_runs
from glassbox.modeling.evaluation import (
    compute_bootstrap_intervals,
    compute_metrics,
    metric_direction,
    predict_in_batches,
    primary_metric,
    tune_threshold,
)
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.preprocessing.spec import PreprocessingSpec
from glassbox.modeling.problem import ProblemSpec
from glassbox.modeling.split import SplitSpec
from glassbox.modeling.trainers import default_registry


def _config() -> ExperimentConfig:
    preprocessing = PreprocessingSpec(
        model_family="linear",
        included_columns=["x"],
        excluded_columns=[],
        numeric_columns=["x"],
        boolean_columns=[],
        categorical_low_columns=[],
        categorical_high_columns=[],
        datetime_columns=[],
        gbdt_categorical_columns=[],
        target="y",
        numeric_impute_strategy="median",
        scale_numeric=True,
        log_transform_numeric=False,
        min_frequency=10,
        frequency_smoothing=1.0,
        missing_indicator_columns=[],
        nan_policy="impute_and_indicate",
        low_cardinality_max=30,
        gbdt_category_max_levels=5000,
    )
    problem = ProblemSpec(
        target="y",
        task="binary_classification",
        classes=["0", "1"],
        positive_class="1",
        primary_metric="roc_auc",
        metric_direction="maximize",
        n_target_rows_dropped=0,
    )
    return ExperimentConfig(
        dataset_hash="a" * 64,
        schema_hash="b" * 64,
        problem=problem,
        split=SplitSpec(),
        preprocessing=preprocessing,
        training_mode="IN_MEMORY",
        model=ModelSpec(name="logistic", params={"task": "binary_classification"}),
        budget=ResourceBudget(memory_gb=2, threads=2, time_minutes=10),
        primary_metric="roc_auc",
    )


def test_spec_json_round_trip_and_hash() -> None:
    config = _config()
    restored = ExperimentConfig.model_validate_json(config.model_dump_json())
    assert restored == config
    assert restored.config_hash == config.config_hash
    assert config.model_copy(update={"seed": 4}).config_hash != config.config_hash


@pytest.mark.parametrize("trainer_name", ["dummy", "logistic", "lightgbm"])
@pytest.mark.parametrize(
    "task", ["binary_classification", "multiclass_classification", "regression"]
)
def test_rendered_constructor_parity(trainer_name: str, task: str) -> None:
    trainer = default_registry().get(trainer_name)
    spec = ModelSpec(
        name=trainer_name,
        params={"task": task},
        seed=19,
        threads=2,
        early_stopping={"enabled": True, "patience": 4}
        if trainer_name == "lightgbm"
        else {},
    )
    expected = trainer.build_estimator(spec)
    fragment = trainer.render_code(spec)
    namespace: dict[str, object] = {}
    exec("\n".join(fragment.imports), namespace)
    rendered = eval(fragment.constructor, namespace)
    assert rendered.get_params() == expected.get_params()


def test_generated_sources_are_portable_and_keep_names_in_json() -> None:
    import ast

    from glassbox.artifacts.generator import generate_sources

    config = _config().model_copy(
        update={
            "problem": _config().problem.model_copy(
                update={"target": "__import__('os')"}
            ),
            "preprocessing": _config().preprocessing.model_copy(
                update={
                    "target": "__import__('os')",
                    "included_columns": ['x\\\\"\n"""雪'],
                    "numeric_columns": ['x\\\\"\n"""雪'],
                }
            ),
        }
    )
    trainer = default_registry().get("logistic")
    sources, config_json = generate_sources(config, config.model, trainer)
    assert "__import__('os')" not in "".join(sources.values())
    assert 'x\\\\"\n"""雪' not in "".join(sources.values())
    assert "__import__('os')" in config_json
    for filename, source in sources.items():
        tree = ast.parse(source, filename=filename)
        compile(tree, filename, "exec")
        assert all(
            not (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith("glassbox")
            )
            for node in ast.walk(tree)
        )


def test_generated_training_script_executes_on_tiny_parquet(tmp_path) -> None:
    import json
    import subprocess
    import sys

    import pyarrow as pa
    import pyarrow.parquet as pq

    from glassbox.artifacts.generator import generate_sources

    config = _config()
    hostile = 'a"; DROP TABLE x; --\n\\"""雪'
    config = config.model_copy(
        update={
            "preprocessing": config.preprocessing.model_copy(
                update={
                    "included_columns": [hostile],
                    "numeric_columns": [hostile],
                }
            )
        }
    )
    trainer = default_registry().get("dummy")
    model = ModelSpec(name="dummy", params={"task": "binary_classification"})
    config = config.model_copy(update={"model": model})
    sources, config_json = generate_sources(config, model, trainer)
    assert all(hostile not in source for source in sources.values())
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    for filename, source in sources.items():
        (source_dir / filename).write_text(source, encoding="utf-8")
    (source_dir / "config.json").write_text(config_json, encoding="utf-8")
    frame = pa.table({hostile: list(range(100)), "y": [0, 1] * 50})
    dataset = tmp_path / "data.parquet"
    pq.write_table(frame, dataset)
    # Config identities are the actual dataset hashes, as production writes them.
    from glassbox.ingest.hashing import dataset_hash, parquet_schema, schema_hash

    updated = json.loads(config_json)
    updated["dataset_hash"] = dataset_hash(dataset)
    updated["schema_hash"] = schema_hash(parquet_schema(dataset))
    updated["preprocessing"]["included_columns"] = [hostile]
    updated["preprocessing"]["numeric_columns"] = [hostile]
    updated["preprocessing"]["target"] = "y"
    updated["problem"]["target"] = "y"
    (source_dir / "config.json").write_text(json.dumps(updated), encoding="utf-8")
    # Identifiers remain JSON, and runtime consumes this precise spec.
    out = tmp_path / "out"
    result = subprocess.run(
        [
            sys.executable,
            str(source_dir / "training.py"),
            "--data",
            str(dataset),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    assert (out / "model" / "model.joblib").is_file()
    assert not (out / "evaluation-predictions.parquet").exists()
    assert json.loads((out / "metrics.json").read_text())["validation"]["accuracy"] >= 0
    rerun_out = tmp_path / "rerun"
    rerun = subprocess.run(
        [
            sys.executable,
            str(source_dir / "training.py"),
            "--data",
            str(dataset),
            "--out",
            str(rerun_out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert rerun.returncode == 0, rerun.stderr
    assert json.loads((rerun_out / "metrics.json").read_text()) == json.loads(
        (out / "metrics.json").read_text()
    )
    import pyarrow.parquet as pq

    assert pq.read_table(rerun_out / "predictions_validation_sample.parquet").equals(
        pq.read_table(out / "predictions_validation_sample.parquet")
    )
    assert json.loads((out / "run_info.json").read_text())["peak_rss_bytes"] > 0

    evaluation = subprocess.run(
        [
            sys.executable,
            str(source_dir / "evaluation.py"),
            "--final",
            "--data",
            str(dataset),
            "--model",
            str(out / "model"),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert evaluation.returncode == 0, evaluation.stderr
    repeated_evaluation = subprocess.run(
        [
            sys.executable,
            str(source_dir / "evaluation.py"),
            "--final",
            "--data",
            str(dataset),
            "--model",
            str(out / "model"),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert repeated_evaluation.returncode == 4

    from glassbox.artifacts.package import build_package, verify_manifest

    package_dir = tmp_path / "package"
    build_package(
        package_dir,
        source_files=sources,
        config_json=config_json,
        model_dir=out / "model",
        metadata_files={
            "dataset.json": {
                "hash": "test",
                "source": {
                    "source_sha256": "abc",
                    "storage_uri": str(tmp_path / "private-dataset-cache"),
                },
            }
        },
        comparison={"selected_model": "dummy"},
        metrics=json.loads((out / "metrics.json").read_text()),
        environment={"seed": 42, "threads": 1},
        model_name="dummy",
    )
    assert verify_manifest(package_dir) == []
    packaged_dataset_metadata = json.loads(
        (package_dir / "metadata" / "dataset.json").read_text(encoding="utf-8")
    )
    assert "storage_uri" not in packaged_dataset_metadata["source"]
    assert str(tmp_path) not in (package_dir / "metadata" / "dataset.json").read_text(
        encoding="utf-8"
    )
    assert "trusted source" in (package_dir / "README.md").read_text()
    predict = subprocess.run(
        [
            sys.executable,
            str(package_dir / "source" / "predict.py"),
            "--input",
            str(dataset),
            "--model",
            str(package_dir / "model" / "model.joblib"),
            "--output",
            str(tmp_path / "prediction.parquet"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert predict.returncode == 0, predict.stderr
    assert pq.read_table(tmp_path / "prediction.parquet").num_rows == 100
    (package_dir / "source" / "__pycache__").mkdir(exist_ok=True)
    (package_dir / "source" / "__pycache__" / "artifact.pyc").write_bytes(b"bytecode")
    assert verify_manifest(package_dir) == []
    extra_source = package_dir / "unexpected.py"
    extra_source.write_text("value = 1\n", encoding="utf-8")
    assert "unexpected.py" in verify_manifest(package_dir)
    extra_source.unlink()
    model_file = package_dir / "model" / "model.joblib"
    original_model = model_file.read_bytes()
    model_file.write_bytes(original_model + b"tampered")
    assert "model/model.joblib" in verify_manifest(package_dir)


def test_generated_feature_engineering_trains_and_predicts_from_raw_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    import subprocess
    import sys

    import pyarrow as pa
    import pyarrow.parquet as pq

    from glassbox.artifacts.feature_export import (
        _load_packaged_model,
        export_package_features,
        verify_export,
    )
    from glassbox.artifacts.generator import generate_sources
    from glassbox.artifacts.package import build_package, verify_manifest
    from glassbox.features.cleaning import CleaningConfig, ColumnCleaningPolicy
    from glassbox.features.execution import (
        ExplicitFeatureSelection,
        FeatureEngineeringConfig,
    )
    from glassbox.features.specs import TransformOperation, TransformSpec
    from glassbox.ingest.hashing import dataset_hash, parquet_schema, schema_hash

    config = _config()
    operation = TransformOperation(
        operation_id="scale_x", type="standard_scale", sources=["x"]
    )
    hashing = TransformOperation(
        operation_id="hash_x",
        type="hashing",
        sources=["x"],
        params={"n_features": 8, "seed": 29},
    )
    feature_config = FeatureEngineeringConfig(
        transformations=TransformSpec(operations=[operation, hashing], target="y"),
        selection=ExplicitFeatureSelection(
            mode="explicit",
            retained_features=[
                "x__standard_scale",
                *[f"x__hashing__hash_{index:04d}" for index in range(8)],
            ],
        ),
    )
    config = config.model_copy(
        update={
            "feature_engineering": feature_config.model_dump(mode="json"),
            "cleaning": CleaningConfig(
                columns=[
                    ColumnCleaningPolicy(
                        column="x",
                        kind="numeric",
                        imputation="numeric_median",
                    )
                ]
            ).model_dump(mode="json"),
        }
    )
    trainer = default_registry().get("logistic")
    sources, config_json = generate_sources(config, config.model, trainer)
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    for filename, source in sources.items():
        target = source_dir / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8")
    rows = 240
    dataset = tmp_path / "feature_engineered.parquet"
    pq.write_table(
        pa.table(
            {
                "x": np.where(
                    np.arange(rows) % 17 == 0,
                    np.nan,
                    np.arange(rows, dtype=np.float32),
                ),
                "y": ["1" if i % 2 else "0" for i in range(rows)],
            }
        ),
        dataset,
    )
    updated = json.loads(config_json)
    updated["dataset_hash"] = dataset_hash(dataset)
    updated["schema_hash"] = schema_hash(parquet_schema(dataset))
    (source_dir / "config.json").write_text(json.dumps(updated), encoding="utf-8")
    output = tmp_path / "output"
    result = subprocess.run(
        [
            sys.executable,
            str(source_dir / "training.py"),
            "--data",
            str(dataset),
            "--out",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    run_info = json.loads((output / "run_info.json").read_text(encoding="utf-8"))
    executed = run_info["feature_engineering"]
    assert executed["operation_order"] == ["scale_x", "hash_x"]
    assert len(executed["selected_feature_names"]) == 9
    assert run_info["cleaning"]["fitted_columns"] == ["x"]
    state = json.loads((output / "feature_engineering_state.json").read_text())
    assert state["training_subset_identity"] == run_info["training_subset_identity"]
    assert (
        state["cleaning_state"]["state_identity"]
        == run_info["cleaning"]["state_identity"]
    )

    package = tmp_path / "package"
    build_package(
        package,
        source_files=sources,
        config_json=json.dumps(updated),
        model_dir=output / "model",
        metadata_files={
            "feature-engineering.json": state,
            "dataset.json": {"hash": updated["dataset_hash"]},
        },
        comparison={"selected_model": "logistic"},
        metrics=json.loads((output / "metrics.json").read_text()),
        environment={"threads": 2},
        model_name="logistic",
    )
    assert verify_manifest(package) == []

    predictions = tmp_path / "predictions.parquet"
    prediction = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(dataset),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(predictions),
            "--chunk-rows",
            "60",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert prediction.returncode == 0, prediction.stdout + prediction.stderr
    assert pq.read_table(predictions).num_rows == rows
    assert verify_manifest(package) == []
    exported_dir = tmp_path / "transformed-export"
    export_result = export_package_features(
        package, dataset, exported_dir, chunk_rows=31
    )
    assert export_result["row_count"] == rows
    assert export_result["column_count"] == 9
    assert export_result["representation"] == "sparse_npz"
    assert verify_export(exported_dir) == []
    from scipy import sparse

    transformed = sparse.load_npz(exported_dir / "features.npz")
    assert transformed.shape == (rows, 9)
    assert sparse.isspmatrix_csr(transformed)
    import joblib

    exported_input = pq.read_table(dataset, columns=["x"]).to_pandas()
    expected_matrix = (
        joblib.load(package / "model" / "model.joblib")
        .named_steps["preprocessor"]
        .transform(exported_input)
    )
    assert sparse.issparse(expected_matrix)
    assert (transformed != expected_matrix).nnz == 0
    schema = json.loads(
        (exported_dir / "sparse-schema.json").read_text(encoding="utf-8")
    )
    assert schema["shape"] == [rows, 9]
    assert schema["feature_names"] == executed["selected_feature_names"]

    # A package with no sparse-producing operation exercises the dense Parquet
    # export path against a separately fitted but otherwise identical fixture.
    dense_feature_config = FeatureEngineeringConfig(
        transformations=TransformSpec(operations=[operation], target="y"),
        selection=ExplicitFeatureSelection(
            mode="explicit", retained_features=["x__standard_scale"]
        ),
    )
    dense_config = config.model_copy(
        update={"feature_engineering": dense_feature_config.model_dump(mode="json")}
    )
    dense_trainer = default_registry().get("logistic")
    dense_sources, dense_config_json = generate_sources(
        dense_config, dense_config.model, dense_trainer
    )
    dense_source_dir = tmp_path / "dense-source"
    dense_source_dir.mkdir()
    for filename, source_text in dense_sources.items():
        destination = dense_source_dir / filename
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(source_text, encoding="utf-8")
    dense_updated = json.loads(dense_config_json)
    dense_updated["dataset_hash"] = dataset_hash(dataset)
    dense_updated["schema_hash"] = schema_hash(parquet_schema(dataset))
    (dense_source_dir / "config.json").write_text(
        json.dumps(dense_updated), encoding="utf-8"
    )
    dense_output = tmp_path / "dense-output"
    dense_run = subprocess.run(
        [
            sys.executable,
            str(dense_source_dir / "training.py"),
            "--data",
            str(dataset),
            "--out",
            str(dense_output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dense_run.returncode == 0, dense_run.stdout + dense_run.stderr
    dense_package = tmp_path / "dense-package"
    dense_state = json.loads(
        (dense_output / "feature_engineering_state.json").read_text(encoding="utf-8")
    )
    build_package(
        dense_package,
        source_files=dense_sources,
        config_json=json.dumps(dense_updated),
        model_dir=dense_output / "model",
        metadata_files={"feature-engineering.json": dense_state},
        comparison={"selected_model": "logistic"},
        metrics=json.loads((dense_output / "metrics.json").read_text()),
        environment={"threads": 2},
        model_name="logistic",
    )
    dense_export_dir = tmp_path / "dense-export"
    dense_export = export_package_features(
        dense_package, dataset, dense_export_dir, chunk_rows=31
    )
    assert dense_export["representation"] == "dense_parquet"
    assert verify_export(dense_export_dir) == []
    dense_table = pq.read_table(dense_export_dir / "features.parquet")
    assert dense_table.num_rows == rows
    assert dense_table.column_names == ["x__standard_scale", "_glassbox_row_index"]
    assert dense_table["_glassbox_row_index"].to_pylist() == list(range(rows))
    assert "y" not in dense_table.column_names
    dense_model = _load_packaged_model(
        dense_package, dense_package / "model" / "model.joblib"
    )
    dense_expected = dense_model.named_steps["preprocessor"].transform(
        pq.read_table(dataset, columns=["x"]).to_pandas()
    )
    np.testing.assert_allclose(
        dense_table["x__standard_scale"].to_numpy(),
        np.asarray(dense_expected).reshape(-1),
        rtol=0,
        atol=0,
    )
    capped_export = tmp_path / "capped-sparse-export"
    with pytest.raises(MemoryError, match="over cap"):
        export_package_features(
            package,
            dataset,
            capped_export,
            chunk_rows=31,
            max_output_bytes=1024,
        )
    assert not capped_export.exists()
    # The failed stage must be removed without publishing an incomplete export.
    original_save = sparse.save_npz

    def interrupted_save(*args, **kwargs):
        raise OSError("injected interrupted sparse export")

    monkeypatch.setattr(sparse, "save_npz", interrupted_save)
    failed_export = tmp_path / "failed-sparse-export"
    with pytest.raises(OSError, match="injected interrupted"):
        export_package_features(package, dataset, failed_export, chunk_rows=31)
    assert not failed_export.exists()
    monkeypatch.setattr(sparse, "save_npz", original_save)

    original_write_text = Path.write_text

    def interrupted_manifest(self, data, *args, **kwargs):
        if self.name == "export-manifest.json":
            raise OSError("injected manifest publication failure")
        return original_write_text(self, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", interrupted_manifest)
    failed_manifest = tmp_path / "failed-manifest-export"
    with pytest.raises(OSError, match="manifest publication"):
        export_package_features(package, dataset, failed_manifest, chunk_rows=31)
    assert not failed_manifest.exists()
    assert not list(tmp_path.glob(".glassbox-stage-*-feature-export-*"))
    assert not list(tmp_path.glob(".glassbox-stage-*-feature-export-*.owner.json"))
    monkeypatch.setattr(Path, "write_text", original_write_text)
    with pytest.raises(FileExistsError, match="already exists"):
        export_package_features(package, dataset, exported_dir, chunk_rows=31)
    export_manifest_path = exported_dir / "export-manifest.json"
    export_manifest = json.loads(export_manifest_path.read_text(encoding="utf-8"))
    export_manifest["column_count"] += 1
    export_manifest_path.write_text(json.dumps(export_manifest), encoding="utf-8")
    assert verify_export(exported_dir) == ["export manifest integrity check failed"]
    assert verify_manifest(package) == []


def test_generated_cleaning_without_m3_transforms_is_portable(tmp_path: Path) -> None:
    import json
    import subprocess
    import sys

    import pyarrow as pa
    import pyarrow.parquet as pq

    from glassbox.artifacts.generator import generate_sources
    from glassbox.artifacts.package import build_package, verify_manifest
    from glassbox.features.cleaning import CleaningConfig, ColumnCleaningPolicy
    from glassbox.ingest.hashing import dataset_hash, parquet_schema, schema_hash

    config = _config()
    cleaning = CleaningConfig(
        columns=[
            ColumnCleaningPolicy(
                column="x", kind="numeric", imputation="numeric_median"
            )
        ]
    )
    config = config.model_copy(update={"cleaning": cleaning.model_dump(mode="json")})
    sources, config_json = generate_sources(
        config, config.model, default_registry().get("logistic")
    )
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    for filename, contents in sources.items():
        target_path = source_dir / filename
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(contents, encoding="utf-8")
    dataset = tmp_path / "raw.parquet"
    values = np.arange(180, dtype=np.float32)
    values[::13] = np.nan
    pq.write_table(
        pa.table({"x": values, "y": [str(i % 2) for i in range(len(values))]}),
        dataset,
    )
    generated_config = json.loads(config_json)
    generated_config["dataset_hash"] = dataset_hash(dataset)
    generated_config["schema_hash"] = schema_hash(parquet_schema(dataset))
    (source_dir / "config.json").write_text(
        json.dumps(generated_config), encoding="utf-8"
    )
    output = tmp_path / "training-output"
    result = subprocess.run(
        [
            sys.executable,
            str(source_dir / "training.py"),
            "--data",
            str(dataset),
            "--out",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    run_info = json.loads((output / "run_info.json").read_text(encoding="utf-8"))
    assert run_info["cleaning"]["fitted_columns"] == ["x"]
    assert run_info["feature_engineering"]["operation_order"] == []
    feature_state = json.loads(
        (output / "feature_engineering_state.json").read_text(encoding="utf-8")
    )
    assert feature_state["approved_config_identity"] is None
    assert feature_state["cleaning_state"] is not None
    package = tmp_path / "package"
    build_package(
        package,
        source_files=sources,
        config_json=json.dumps(generated_config),
        model_dir=output / "model",
        metadata_files={"feature-engineering.json": feature_state},
        comparison={"selected_model": "logistic"},
        metrics=json.loads((output / "metrics.json").read_text()),
        environment={"threads": 1},
        model_name="logistic",
    )
    assert verify_manifest(package) == []
    prediction_path = tmp_path / "predictions.parquet"
    prediction = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(dataset),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(prediction_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert prediction.returncode == 0, prediction.stdout + prediction.stderr
    assert pq.read_table(prediction_path).num_rows == len(values)
    assert verify_manifest(package) == []


@pytest.mark.parametrize("name", ["random_forest", "hist_gradient_boosting"])
def test_new_trainer_generated_script_preserves_string_classes(
    tmp_path, name: str
) -> None:
    import json
    import subprocess
    import sys

    import pyarrow as pa
    import pyarrow.parquet as pq

    from glassbox.artifacts.generator import generate_sources
    from glassbox.ingest.hashing import dataset_hash, parquet_schema, schema_hash

    config = _config()
    family = "linear" if name == "random_forest" else "gbdt"
    preprocessing = config.preprocessing.model_copy(
        update={
            "model_family": family,
            "scale_numeric": family == "linear",
        }
    )
    trainer = default_registry().get(name)
    params = {
        "task": "binary_classification",
        "n_estimators": 8,
        "max_iter": 8,
        "max_depth": 4,
        "max_leaf_nodes": 7,
        "min_samples_leaf": 2,
        "early_stopping": False,
    }
    if name == "hist_gradient_boosting":
        params.pop("n_estimators")
        params.pop("max_depth")
    else:
        params.pop("max_iter")
        params.pop("max_leaf_nodes")
        params.pop("early_stopping")
    model = ModelSpec(name=name, params=params, seed=7, threads=1)
    config = config.model_copy(update={"model": model, "preprocessing": preprocessing})
    sources, config_json = generate_sources(config, model, trainer)
    source_dir = tmp_path / name
    source_dir.mkdir()
    for filename, source in sources.items():
        (source_dir / filename).write_text(source, encoding="utf-8")
    frame = pa.table(
        {
            "x": [float(index % 13) for index in range(240)],
            "y": [
                "charged off" if index % 3 == 0 else "Fully Paid"
                for index in range(240)
            ],
        }
    )
    dataset = tmp_path / f"{name}.parquet"
    pq.write_table(frame, dataset)
    updated = json.loads(config_json)
    updated["dataset_hash"] = dataset_hash(dataset)
    updated["schema_hash"] = schema_hash(parquet_schema(dataset))
    updated["problem"]["classes"] = ["Fully Paid", "charged off"]
    updated["problem"]["positive_class"] = "charged off"
    updated["problem"]["target"] = "y"
    updated["preprocessing"]["target"] = "y"
    (source_dir / "config.json").write_text(json.dumps(updated), encoding="utf-8")
    output = tmp_path / f"out_{name}"
    result = subprocess.run(
        [
            sys.executable,
            str(source_dir / "training.py"),
            "--data",
            str(dataset),
            "--out",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    metrics = json.loads((output / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["validation"]["class_mapping"] == {
        "0": "Fully Paid",
        "1": "charged off",
    }
    from glassbox.artifacts.package import build_package, verify_manifest

    package = tmp_path / f"package_{name}"
    config_json = json.dumps(updated, ensure_ascii=False, indent=2)
    build_package(
        package,
        source_files=sources,
        config_json=config_json,
        model_dir=output / "model",
        metadata_files={"dataset.json": {"hash": updated["dataset_hash"]}},
        comparison={"selected_model": name},
        metrics=metrics,
        environment={"seed": 7, "threads": 1},
        model_name=name,
    )
    assert verify_manifest(package) == []
    prediction_path = tmp_path / f"predictions_{name}.parquet"
    prediction_result = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(dataset),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(prediction_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert prediction_result.returncode == 0, prediction_result.stderr
    predicted = pq.read_table(prediction_path)
    assert predicted.num_rows == 240
    assert set(predicted["prediction"].to_pylist()).issubset(
        {"Fully Paid", "charged off"}
    )
    assert predicted["prediction"].null_count == 0
    assert "probability_charged off" in predicted.column_names


def test_metrics_threshold_batches_and_metric_helpers() -> None:
    result = compute_metrics(
        "binary_classification", [0, 1, 1], [0, 1, 0], [0.1, 0.9, 0.4]
    )
    assert result["accuracy"] == pytest.approx(2 / 3)
    assert result["roc_auc"] == pytest.approx(1)
    assert result["confusion_matrix"] == [[1, 0], [1, 1]]
    missing = compute_metrics("binary_classification", [1, 1], [1, 0], [0.6, 0.4])
    assert missing["roc_auc"] is None and missing["roc_auc_reason"]
    multi = compute_metrics(
        "multiclass_classification", [0, 1, 2], [0, 1, 2], np.eye(3)
    )
    assert multi["f1_macro"] == 1
    reg = compute_metrics("regression", [0, 2], [1, 3])
    assert reg["rmse"] == pytest.approx(1)
    assert reg["mape"] is None and "zero" in reg["mape_reason"]
    assert tune_threshold([0, 1], [0.5, 0.5]) == 0.5


def test_bootstrap_intervals_are_deterministic_bounded_and_handle_undefined_draws() -> (
    None
):
    actual = np.asarray([0, 0, 0, 1, 1, 1])
    scores = np.asarray([0.1, 0.2, 0.3, 0.7, 0.8, 0.9])
    predicted = (scores >= 0.5).astype(int)
    first = compute_bootstrap_intervals(
        "binary_classification",
        actual,
        predicted,
        scores,
        positive_class=1,
        repetitions=200,
        seed=13,
    )
    second = compute_bootstrap_intervals(
        "binary_classification",
        actual,
        predicted,
        scores,
        positive_class=1,
        repetitions=200,
        seed=13,
    )
    assert first == second
    assert first["average_precision"]["lower"] <= first["average_precision"]["upper"]
    assert first["roc_auc"]["undefined_repetitions"] > 0
    regression = compute_bootstrap_intervals(
        "regression", [1.0, 2.0, 3.0], [1.2, 2.2, 2.8], repetitions=50
    )
    assert regression["mae"]["lower"] <= regression["mae"]["upper"]


def test_bootstrap_reports_metrics_with_no_valid_repetitions() -> None:
    intervals = compute_bootstrap_intervals(
        "binary_classification",
        [1, 1, 1],
        [1, 1, 1],
        [0.5, 0.6, 0.7],
        positive_class=1,
        repetitions=20,
        seed=4,
    )
    assert intervals["roc_auc"]["lower"] is None
    assert intervals["roc_auc"]["valid_repetitions"] == 0


def test_threshold_tuning_matches_brute_force_with_many_scores() -> None:
    import numpy as np
    from sklearn.metrics import f1_score

    rng = np.random.default_rng(42)
    labels = rng.integers(0, 2, size=250)
    scores = rng.random(size=250)
    candidates = np.unique(np.concatenate(([0.0, 1.0], scores)))
    expected = max(
        candidates,
        key=lambda threshold: (
            f1_score(labels, scores >= threshold, zero_division=0),
            threshold,
        ),
    )

    assert tune_threshold(labels, scores) == expected


def test_threshold_tuning_handles_large_validation_vectors() -> None:
    import numpy as np

    rng = np.random.default_rng(7)
    labels = rng.integers(0, 2, size=200_000)
    scores = rng.random(size=200_000)

    threshold = tune_threshold(labels, scores)

    assert 0.0 <= threshold <= 1.0
    assert metric_direction("rmse") == "minimize"
    assert primary_metric("binary_classification", 0.1) == "average_precision"

    class Predictor:
        def predict(self, frame: pd.DataFrame) -> np.ndarray:
            return frame["x"].to_numpy()

    frame = pd.DataFrame({"x": np.arange(11)})
    assert np.array_equal(predict_in_batches(Predictor(), frame, 3), frame.x.to_numpy())


def test_comparison_uses_validation_and_requires_dummy() -> None:
    compared = compare_runs(
        [
            {
                "model": "dummy",
                "validation_metrics": {"average_precision": 0.4},
                "test_metrics": {"average_precision": 0.99},
            },
            {
                "model": "logistic",
                "validation_metrics": {"average_precision": 0.6},
                "test_metrics": {"average_precision": 0.1},
            },
        ],
        "average_precision",
        "maximize",
    )
    assert compared.selected_model == "logistic"
    with pytest.raises(ValueError, match="dummy"):
        compare_runs([], "rmse", "minimize")
    single_candidate = compare_runs(
        [{"model": "sgd_regressor", "validation_metrics": {"rmse": 0.5}}],
        "rmse",
        "minimize",
        require_dummy_baseline=False,
    )
    assert single_candidate.selected_model == "sgd_regressor"
    assert single_candidate.warning is not None


def test_registry_duplicates_and_dummy_warning() -> None:
    from glassbox.core.errors import InvalidConfigError
    from glassbox.modeling.trainers import DummyTrainer, TrainerRegistry

    registry = TrainerRegistry()
    registry.register(DummyTrainer())
    with pytest.raises(InvalidConfigError):
        registry.register(DummyTrainer())
    result = compare_runs(
        [
            {"model": "dummy", "validation_metrics": {"rmse": 1.0}},
            {"model": "logistic", "validation_metrics": {"rmse": 1.0}},
        ],
        "rmse",
        "minimize",
    )
    assert result.warning is not None
    assert result.selected_model == "dummy"


def test_test_lockbox_evaluation_is_one_use() -> None:
    from glassbox.modeling.evaluation import evaluate_on_test
    from glassbox.modeling.split import TestSetAlreadyAccessedError, make_split

    split = make_split(np.tile([0, 1], 50), SplitSpec(seed=3), run_id="run-a")
    measured = evaluate_on_test(split.test_set, "run-a", lambda indices: len(indices))
    assert measured == split.test_set.count
    with pytest.raises(TestSetAlreadyAccessedError):
        evaluate_on_test(split.test_set, "run-a", lambda indices: len(indices))


def test_interrupted_package_build_does_not_publish_partial_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import glassbox.artifacts.package as package_module

    model_dir = tmp_path / "model"
    model_dir.mkdir()
    (model_dir / "model.joblib").write_bytes(b"trusted test model bytes")
    destination = tmp_path / "published-package"
    original_write = package_module._write

    def fail_manifest(path: Path, content: str) -> None:
        if path.name == "manifest.json":
            raise OSError("injected manifest write interruption")
        original_write(path, content)

    monkeypatch.setattr(package_module, "_write", fail_manifest)
    with pytest.raises(OSError, match="injected manifest write interruption"):
        package_module.build_package(
            destination,
            source_files={},
            config_json="{}",
            model_dir=model_dir,
            metadata_files={},
            comparison={},
            metrics={},
            environment={"seed": 1, "threads": 1},
            model_name="dummy",
        )

    assert not destination.exists()
    assert list(tmp_path.glob(".glassbox-stage-*")) == []


def test_package_manifest_is_verified_before_atomic_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import glassbox.artifacts.package as package_module

    model_dir = tmp_path / "model"
    model_dir.mkdir()
    (model_dir / "model.joblib").write_bytes(b"trusted test model bytes")
    destination = tmp_path / "published-package"
    monkeypatch.setattr(
        package_module,
        "verify_manifest",
        lambda _path: ["metrics.json"],
    )
    with pytest.raises(package_module.DataError, match="before publication"):
        package_module.build_package(
            destination,
            source_files={},
            config_json="{}",
            model_dir=model_dir,
            metadata_files={},
            comparison={},
            metrics={},
            environment={"seed": 1, "threads": 1},
            model_name="dummy",
        )
    assert not destination.exists()
    assert list(tmp_path.glob(".glassbox-stage-*")) == []
