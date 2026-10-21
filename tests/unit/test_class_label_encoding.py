"""Class labels stay in JSON data and share one portable encoding path."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.artifacts.generator import generate_sources
from glassbox.artifacts.package import build_package
from glassbox.ingest.hashing import dataset_hash, parquet_schema, schema_hash
from glassbox.modeling.experiment import ModelSpec
from glassbox.modeling.labels import decode_class_labels, encode_class_labels
from glassbox.modeling.trainers import default_registry
from tests.unit.test_experiment_core import _config


def test_label_encoding_handles_varied_labels_and_hostile_data() -> None:
    classes = ["1", "3", "5", "'; DROP TABLE x; --\n雪", "🧪"]
    values = ["1", "3", "5", classes[3], classes[4]]
    codes = encode_class_labels(values, classes)
    assert codes.tolist() == list(range(5))
    assert decode_class_labels(codes, classes).tolist() == values
    assert encode_class_labels([True, False], ["False", "True"]).tolist() == [1, 0]


@pytest.mark.parametrize(
    ("labels", "task"),
    [
        (["Charged Off", '"quoted"\n\'; DROP TABLE x; --雪'], "binary_classification"),
        (
            ["Alpha", "Beta", '"quoted"\n\'; DROP TABLE x; --雪'],
            "multiclass_classification",
        ),
    ],
)
def test_generated_string_target_keeps_hostile_labels_in_json_and_predicts_them(
    tmp_path: Path, labels: list[str], task: str
) -> None:
    hostile = next(value for value in labels if "DROP TABLE" in value)
    config = _config()
    problem = config.problem.model_copy(
        update={
            "classes": sorted(labels),
            "task": task,
            "positive_class": hostile if task == "binary_classification" else None,
            "primary_metric": "average_precision"
            if task == "binary_classification"
            else "f1_macro",
        }
    )
    config = config.model_copy(update={"problem": problem})
    trainer = default_registry().get("dummy")
    model = ModelSpec(name="dummy", params={"task": task})
    config = config.model_copy(update={"model": model})
    sources, config_json = generate_sources(config, model, trainer)
    assert all(hostile not in source for source in sources.values())

    values = np.resize(np.asarray(labels, dtype=object), 2000)
    # Both labels are well represented, and every test/training row is labeled.
    data = tmp_path / "hostile-labels.parquet"
    pq.write_table(pa.table({"x": np.arange(len(values)), "y": values}), data)
    document = json.loads(config_json)
    document["dataset_hash"] = dataset_hash(data)
    document["schema_hash"] = schema_hash(parquet_schema(data))
    config_json = json.dumps(document, ensure_ascii=False)

    output = tmp_path / "run"
    source_dir = tmp_path / "work" / "source"
    source_dir.mkdir(parents=True)
    for name, source in sources.items():
        (source_dir / name).write_text(source, encoding="utf-8")
    (source_dir / "config.json").write_text(config_json, encoding="utf-8")
    training = subprocess.run(
        [
            sys.executable,
            str(source_dir / "training.py"),
            "--data",
            str(data),
            "--out",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert training.returncode == 0, training.stderr
    metrics = json.loads((output / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["validation"]["class_mapping"] == {
        str(index): value for index, value in enumerate(sorted(labels))
    }

    package = tmp_path / "package"
    build_package(
        package,
        source_files=sources,
        config_json=config_json,
        model_dir=output / "model",
        metadata_files={"dataset.json": {}},
        comparison={},
        metrics=metrics,
        environment={"seed": 42, "threads": 1},
        model_name="dummy",
    )
    predictions = tmp_path / "predictions.parquet"
    predict = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(data),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(predictions),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert predict.returncode == 0, predict.stderr
    table = pq.read_table(predictions)
    assert set(table["prediction"].to_pylist()) <= set(labels)
    assert {"probability_" + label for label in labels} <= set(table.column_names)

    semicolon_input = tmp_path / "semicolon-input.csv"
    semicolon_input.write_text(
        "x;unused\n" + "".join(f"{index};extra\n" for index in range(10)),
        encoding="utf-8",
    )
    semicolon_predictions = tmp_path / "semicolon-predictions.parquet"
    semicolon_predict = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(semicolon_input),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(semicolon_predictions),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert semicolon_predict.returncode == 0, semicolon_predict.stderr
    assert pq.read_table(semicolon_predictions).num_rows == 10


def test_generated_multiclass_logistic_diagnostics_map_each_class_to_features(
    tmp_path: Path,
) -> None:
    """Multiclass coefficients are class-by-feature, not one flat feature vector."""
    config = _config()
    problem = config.problem.model_copy(
        update={
            "classes": ["alpha", "bravo", "charlie"],
            "task": "multiclass_classification",
            "positive_class": None,
            "primary_metric": "f1_macro",
        }
    )
    config = config.model_copy(
        update={
            "problem": problem,
            "primary_metric": "f1_macro",
            "model": ModelSpec(
                name="logistic",
                params={
                    "task": "multiclass_classification",
                    "C": 1.0,
                    "solver": "lbfgs",
                    "max_iter": 2000,
                    "threads": 1,
                },
            ),
        }
    )
    model = config.model
    sources, config_json = generate_sources(
        config, model, default_registry().get("logistic")
    )

    per_class = 80
    x = np.concatenate(
        [
            np.linspace(-4.0, -2.0, per_class),
            np.linspace(-0.5, 0.5, per_class),
            np.linspace(2.0, 4.0, per_class),
        ]
    )
    labels = np.repeat(np.asarray(["alpha", "bravo", "charlie"]), per_class)
    data = tmp_path / "multiclass-logistic.parquet"
    pq.write_table(pa.table({"x": x, "y": labels}), data)
    document = json.loads(config_json)
    document["dataset_hash"] = dataset_hash(data)
    document["schema_hash"] = schema_hash(parquet_schema(data))
    source_dir = tmp_path / "work" / "source"
    source_dir.mkdir(parents=True)
    for name, source in sources.items():
        (source_dir / name).write_text(source, encoding="utf-8")
    (source_dir / "config.json").write_text(
        json.dumps(document, ensure_ascii=False), encoding="utf-8"
    )

    output = tmp_path / "out"
    result = subprocess.run(
        [
            sys.executable,
            str(source_dir / "training.py"),
            "--data",
            str(data),
            "--out",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    run_info = json.loads((output / "run_info.json").read_text(encoding="utf-8"))
    diagnostics = run_info["logistic_diagnostics"]
    coefficients = diagnostics["largest_coefficients"]
    assert coefficients
    assert all(item["feature"] == "x" for item in coefficients)
    assert {item["class"] for item in coefficients} == {"alpha", "bravo", "charlie"}
    assert diagnostics["positive_rate_train"] is None

    metrics = json.loads((output / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["validation"]["accuracy"] >= 0.9
