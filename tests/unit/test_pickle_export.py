"""Non-deserializing pickle integrity checks and compatible export behavior."""

from __future__ import annotations

import hashlib
import json
import pickle
from importlib import metadata
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from glassbox.artifacts.package import verify_manifest
from glassbox.artifacts.pickle_export import (
    PortableModelExport,
    export_package_pickle,
    verify_pickle_export,
)
from glassbox.core.staging import publish_file_no_replace
from glassbox.modeling.labels import decode_class_labels


def _make_package(
    root: Path, task: str = "binary_classification"
) -> tuple[Path, Any, pd.DataFrame]:
    package = root / "package"
    (package / "model").mkdir(parents=True)
    (package / "source").mkdir()
    (package / "config").mkdir()
    (package / "source" / "preprocessing.py").write_text("", encoding="utf-8")
    values = np.asarray([-2.0, -1.5, -1.0, -0.5, 0.5, 1.0, 1.5, 2.0])
    frame = pd.DataFrame({"x": values})
    if task == "binary_classification":
        y = np.asarray([0, 0, 0, 0, 1, 1, 1, 1])
        estimator: Any = Pipeline(
            [("scale", StandardScaler()), ("model", LogisticRegression(random_state=3))]
        ).fit(frame, y)
        classes = ["negative", "positive"]
    else:
        y = 2.5 * values - 1
        estimator = Pipeline([("scale", StandardScaler()), ("model", Ridge())]).fit(
            frame, y
        )
        classes = []
    joblib.dump(estimator, package / "model" / "model.joblib")
    problem = {
        "target": "label",
        "task": task,
        "classes": classes,
        "positive_class": "positive" if classes else None,
        "primary_metric": "roc_auc" if classes else "rmse",
        "metric_direction": "maximize" if classes else "minimize",
        "n_target_rows_dropped": 0,
    }
    preprocessing = {
        "model_family": "linear",
        "included_columns": ["x"],
        "numeric_columns": ["x"],
        "boolean_columns": [],
        "categorical_low_columns": [],
        "categorical_high_columns": [],
        "datetime_columns": [],
        "datetime_formats": {},
        "gbdt_categorical_columns": [],
        "target": "label",
        "model_name": "logistic",
        "numeric_impute_strategy": "median",
        "scale_numeric": True,
        "log_transform_numeric": False,
        "min_frequency": 10,
        "frequency_smoothing": 1.0,
        "missing_indicator_columns": [],
        "nan_policy": "preserve",
        "low_cardinality_max": 30,
        "gbdt_category_max_levels": 5000,
    }
    config = {
        "model": {"name": "logistic", "params": {}, "seed": 3, "threads": 1},
        "problem": problem,
        "preprocessing": preprocessing,
        "training_mode": "IN_MEMORY",
        "feature_engineering": None,
        "cleaning": None,
        "validation_threshold": None,
    }
    (package / "config" / "config.json").write_text(
        json.dumps(config), encoding="utf-8"
    )
    names = {
        "numpy": "numpy",
        "pandas": "pandas",
        "scikit-learn": "scikit-learn",
        "joblib": "joblib",
    }
    (package / "environment.json").write_text(
        json.dumps(
            {
                "packages": {
                    name: metadata.version(distribution)
                    for name, distribution in names.items()
                }
            }
        ),
        encoding="utf-8",
    )
    files = {
        path.relative_to(package).as_posix(): {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "size_bytes": path.stat().st_size,
        }
        for path in package.rglob("*")
        if path.is_file()
    }
    (package / "manifest.json").write_text(
        json.dumps({"manifest_schema_version": 1, "files": files}),
        encoding="utf-8",
    )
    assert verify_manifest(package) == []
    return package, estimator, frame


def test_sklearn_package_export_is_raw_input_equivalent_and_checkable(
    tmp_path: Path,
) -> None:
    package, estimator, frame = _make_package(tmp_path)
    destination, sidecar = export_package_pickle(package, tmp_path / "model.pkl")
    assert destination.is_file()
    assert sidecar.is_file()
    assert verify_pickle_export(destination) == []
    with destination.open("rb") as stream:
        exported = pickle.load(stream)
    cast_frame = frame.astype(np.float32)
    expected = decode_class_labels(
        estimator.predict(cast_frame), ["negative", "positive"]
    )
    np.testing.assert_array_equal(exported.predict(frame), expected)
    np.testing.assert_allclose(
        exported.predict_proba(frame),
        estimator.predict_proba(cast_frame),
        rtol=0,
        atol=0,
    )


def test_regression_export_predicts_without_original_package(tmp_path: Path) -> None:
    package, estimator, frame = _make_package(tmp_path, "regression")
    destination, _ = export_package_pickle(package, tmp_path / "regression.pkl")
    # The package can be removed after explicit export; only the pickle and
    # installed runtime dependencies are needed for the adapter.
    import shutil

    shutil.rmtree(package)
    with destination.open("rb") as stream:
        exported: PortableModelExport = pickle.load(stream)
    np.testing.assert_allclose(
        exported.predict(frame), estimator.predict(frame.astype(np.float32)), atol=1e-12
    )


def test_integrity_verification_never_deserializes_and_detects_tampering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package, _, _ = _make_package(tmp_path)
    artifact, _ = export_package_pickle(package, tmp_path / "safe.pkl")

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("integrity verification attempted pickle deserialization")

    monkeypatch.setattr(pickle, "load", forbidden)
    assert verify_pickle_export(artifact) == []
    artifact.write_bytes(artifact.read_bytes() + b"tamper")
    assert "pickle size mismatch" in verify_pickle_export(artifact)


def test_existing_export_is_not_overwritten_without_opt_in(tmp_path: Path) -> None:
    package, _, _ = _make_package(tmp_path)
    destination = tmp_path / "existing.pkl"
    destination.write_bytes(b"caller data")
    with pytest.raises(FileExistsError):
        export_package_pickle(package, destination)
    assert destination.read_bytes() == b"caller data"


def test_sidecar_binds_pickle_digest_to_export_metadata(tmp_path: Path) -> None:
    package, _, _ = _make_package(tmp_path)
    artifact, sidecar = export_package_pickle(package, tmp_path / "bound.pkl")
    payload = json.loads(sidecar.read_text(encoding="utf-8"))
    payload["metadata"]["model_name"] = "changed"
    sidecar.write_text(json.dumps(payload), encoding="utf-8")
    assert "export metadata SHA-256 mismatch" in verify_pickle_export(artifact)
    payload = json.loads(sidecar.read_text(encoding="utf-8"))
    payload["metadata_sha256"] = "f" * 64
    sidecar.write_text(json.dumps(payload), encoding="utf-8")
    assert "export artifact/metadata binding mismatch" in verify_pickle_export(artifact)


def test_failed_sidecar_publication_preserves_unowned_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package, _, _ = _make_package(tmp_path)
    destination = tmp_path / "raced.pkl"
    sidecar = Path(str(destination) + ".manifest.json")
    import glassbox.artifacts.pickle_export as pickle_export

    actual_publish = publish_file_no_replace
    calls = 0

    def race_publish(source: str | Path, target: str | Path) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            Path(target).write_bytes(b"owned by another publisher")
            raise FileExistsError(str(target))
        actual_publish(source, target)

    monkeypatch.setattr(pickle_export, "publish_file_no_replace", race_publish)
    with pytest.raises(FileExistsError):
        export_package_pickle(package, destination)
    assert not destination.exists()
    assert sidecar.read_bytes() == b"owned by another publisher"


def test_native_backend_is_rejected_and_package_is_unmodified(tmp_path: Path) -> None:
    package, _, _ = _make_package(tmp_path)
    config_path = package / "config" / "config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["model"]["name"] = "lightgbm"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    manifest_path = package / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["config/config.json"] = {
        "sha256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
        "size_bytes": config_path.stat().st_size,
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="does not support .pkl"):
        export_package_pickle(package, tmp_path / "native.pkl")
    assert not (tmp_path / "native.pkl").exists()
