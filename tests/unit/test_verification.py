from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.orchestration.verification import integrity_report


def _package(root: Path) -> Path:
    files = {
        "config/config.json": (
            '{"model":{"name":"logistic"},"preprocessing":{},'
            '"training_mode":"IN_MEMORY"}'
        ),
        "metrics.json": '{"validation":{"roc_auc":0.7}}',
        "environment.json": '{"packages":{}}',
        "model/model.joblib": "opaque bytes",
        "source/training.py": "raise RuntimeError('must not execute')\n",
        "source/predict.py": "raise RuntimeError('must not execute')\n",
        "metadata/model.json": '{"name":"logistic"}',
        "metadata/features.json": "{}",
    }
    entries: dict[str, dict[str, object]] = {}
    for name, contents in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = contents.encode()
        path.write_bytes(raw)
        entries[name] = {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "size_bytes": len(raw),
        }
    (root / "manifest.json").write_text(
        json.dumps({"manifest_schema_version": 1, "files": entries}),
        encoding="utf-8",
    )
    return root


def test_integrity_default_is_offline_and_does_not_execute(tmp_path: Path) -> None:
    package = _package(tmp_path / "package")
    output = tmp_path / "report.json"
    result = CliRunner().invoke(
        app,
        ["verify", str(package), "--output", str(output), "--quiet"],
    )
    assert result.exit_code == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["requested_tier"] == "integrity"
    assert report["achieved_tier"] == "integrity"
    assert report["status"] == "passed"


def test_manifest_rejects_traversal_and_duplicate_keys(tmp_path: Path) -> None:
    package = tmp_path / "package"
    package.mkdir()
    (package / "manifest.json").write_text(
        '{"manifest_schema_version":1,"files":{"../outside":{"sha256":"'
        + "0" * 64
        + '","size_bytes":0}}}',
        encoding="utf-8",
    )
    assert any("invalid manifest path" in item for item in verify_manifest(package))
    (package / "manifest.json").write_text(
        '{"manifest_schema_version":1,"manifest_schema_version":1,"files":{}}',
        encoding="utf-8",
    )
    assert any("duplicate JSON key" in item for item in verify_manifest(package))


def test_manifest_rejects_windows_drive_paths_and_case_collisions(
    tmp_path: Path,
) -> None:
    package = tmp_path / "package"
    package.mkdir()
    zero = "0" * 64
    entries = {
        "C:/outside.txt": {"sha256": zero, "size_bytes": 0},
        "folder/Item.txt": {"sha256": zero, "size_bytes": 0},
        "folder/item.txt": {"sha256": zero, "size_bytes": 0},
    }
    (package / "manifest.json").write_text(
        json.dumps({"manifest_schema_version": 1, "files": entries}),
        encoding="utf-8",
    )
    failures = verify_manifest(package)
    assert any("invalid manifest path" in item for item in failures)
    assert any("conflicting manifest path" in item for item in failures)


def test_integrity_detects_corrupt_file(tmp_path: Path) -> None:
    package = _package(tmp_path / "package")
    (package / "model" / "model.joblib").write_text("changed", encoding="utf-8")
    report = integrity_report(package)
    assert report["status"] == "failed"
    assert "model/model.joblib" in report["checks"][0]["evidence"]["failures"]


def test_integrity_detects_modified_generated_training_script(tmp_path: Path) -> None:
    package = _package(tmp_path / "package")
    (package / "source" / "training.py").write_text(
        "print('modified')\n", encoding="utf-8"
    )
    report = integrity_report(package)
    assert report["status"] == "failed"
    assert "source/training.py" in report["checks"][0]["evidence"]["failures"]


def test_integrity_rejects_missing_required_model_file(tmp_path: Path) -> None:
    package = _package(tmp_path / "package")
    (package / "model" / "model.joblib").unlink()
    report = integrity_report(package)
    assert report["status"] == "failed"
    required_check = next(
        item for item in report["checks"] if item["id"] == "package.required_files"
    )
    assert required_check["evidence"]["missing"] == ["model/model.joblib"]


def test_manifest_rejects_unsupported_schema_and_symlink_escape(
    tmp_path: Path,
) -> None:
    package = _package(tmp_path / "package")
    manifest_path = package / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["manifest_schema_version"] = 99
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert any("unsupported schema" in item for item in verify_manifest(package))
    manifest["manifest_schema_version"] = 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    outside = tmp_path / "outside.txt"
    outside.write_text("private", encoding="utf-8")
    link = package / "escape.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is unavailable on this Windows configuration")
    assert any("symlink not permitted" in item for item in verify_manifest(package))


def test_explicit_tier_never_downgrades_to_integrity(tmp_path: Path) -> None:
    package = _package(tmp_path / "package")
    output = tmp_path / "report.json"
    result = CliRunner().invoke(
        app,
        [
            "verify",
            str(package),
            "--tier",
            "T2",
            "--dataset",
            "deadbeef",
            "--output",
            str(output),
            "--quiet",
        ],
        env={"GLASSBOX_HOME": str(tmp_path / "home")},
    )
    assert result.exit_code != 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["requested_tier"] == "T2"
    assert report["achieved_tier"] is None
    assert report["status"] in {"missing_evidence", "failed"}


def test_complete_prediction_comparison_is_batched(tmp_path: Path) -> None:
    from glassbox.orchestration.verification import _compare_prediction_files

    values = list(range(70_000))
    left = tmp_path / "left.parquet"
    right = tmp_path / "right.parquet"
    table = pa.table({"actual": values, "predicted": values})
    pq.write_table(table, left, row_group_size=10_000)
    pq.write_table(table, right, row_group_size=10_000)
    result = _compare_prediction_files(left, right, 0.0, exact=True)
    assert result["result"] == "passed"
    assert result["evidence"]["rows"] == 70_000
    assert result["evidence"]["batch_rows"] == 65_536


def test_same_environment_binary_prediction_replay_remains_exact(
    tmp_path: Path,
) -> None:
    from glassbox.orchestration.verification import _compare_prediction_files

    expected_path = tmp_path / "expected.parquet"
    reproduced_path = tmp_path / "reproduced.parquet"
    prediction = pa.table(
        {
            "actual": ["negative", "positive"],
            "predicted": ["negative", "positive"],
            "score": [0.125, 0.875],
        }
    )
    pq.write_table(prediction, expected_path)
    pq.write_table(prediction, reproduced_path)

    result = _compare_prediction_files(
        expected_path,
        reproduced_path,
        0.0,
        exact=True,
        task="binary_classification",
    )

    assert result["result"] == "passed"
    assert result["evidence"]["exact"] is True
    assert result["evidence"]["maximum_absolute_difference"] == 0.0


def test_reproduction_requires_prediction_comparison_to_pass() -> None:
    from glassbox.orchestration.verification import (
        _reproduction_comparisons_pass,
    )

    assert not _reproduction_comparisons_pass(
        True, {"id": "comparison.validation_predictions", "result": "failed"}
    )
    assert _reproduction_comparisons_pass(
        True, {"id": "comparison.validation_predictions", "result": "passed"}
    )
    assert not _reproduction_comparisons_pass(
        False, {"id": "comparison.validation_predictions", "result": "passed"}
    )


def test_prediction_mismatch_reports_bounded_numeric_difference(
    tmp_path: Path,
) -> None:
    from glassbox.orchestration.verification import _compare_prediction_files

    left = tmp_path / "left.parquet"
    right = tmp_path / "right.parquet"
    pq.write_table(pa.table({"score": [0.2, 0.4]}), left)
    pq.write_table(pa.table({"score": [0.2001, 0.4]}), right)

    result = _compare_prediction_files(left, right, 1e-10, exact=False)

    assert result["result"] == "failed"
    assert result["evidence"]["column"] == "score"
    assert result["evidence"]["mismatch_batch_rows"] == 2
    assert result["evidence"]["maximum_absolute_difference"] == pytest.approx(1e-4)


def test_binary_t2_score_contract_accepts_measured_float32_roundoff(
    tmp_path: Path,
) -> None:
    import numpy as np

    from glassbox.orchestration.verification import (
        T2_BINARY_SCORE_POLICY_VERSION,
        _compare_prediction_files,
    )

    expected_path = tmp_path / "expected.parquet"
    reproduced_path = tmp_path / "reproduced.parquet"
    score = np.float32(0.5)
    adjacent_score = np.nextafter(score, np.float32(1.0))
    expected = pa.table(
        {
            "actual": [0, 1],
            "predicted": [0, 1],
            "score": pa.array([0.25, score], type=pa.float32()),
        }
    )
    reproduced = pa.table(
        {
            "actual": [0, 1],
            "predicted": [0, 1],
            "score": pa.array([0.25, adjacent_score], type=pa.float32()),
        }
    )
    pq.write_table(expected, expected_path)
    pq.write_table(reproduced, reproduced_path)

    result = _compare_prediction_files(
        expected_path,
        reproduced_path,
        1e-10,
        exact=False,
        task="binary_classification",
        t2_binary_score=True,
    )

    assert result["result"] == "passed"
    evidence = result["evidence"]
    assert evidence["policy"]["version"] == T2_BINARY_SCORE_POLICY_VERSION
    assert evidence["policy"]["label_columns_exact"] == ["actual", "predicted"]
    assert evidence["maximum_score_absolute_difference"] == pytest.approx(
        float(adjacent_score - score)
    )
    assert evidence["maximum_score_relative_difference"] == pytest.approx(
        float(adjacent_score - score) / float(score)
    )


def test_binary_t2_score_contract_rejects_changed_labels_and_large_score_drift(
    tmp_path: Path,
) -> None:
    from glassbox.orchestration.verification import _compare_prediction_files

    expected_path = tmp_path / "expected.parquet"
    reproduced_path = tmp_path / "reproduced.parquet"
    expected = pa.table(
        {"actual": [0], "predicted": [1], "score": pa.array([0.75], pa.float32())}
    )
    pq.write_table(expected, expected_path)

    pq.write_table(
        pa.table(
            {
                "actual": [0],
                "predicted": [0],
                "score": pa.array([0.75], pa.float32()),
            }
        ),
        reproduced_path,
    )
    changed_label = _compare_prediction_files(
        expected_path,
        reproduced_path,
        1e-10,
        exact=False,
        task="binary_classification",
        t2_binary_score=True,
    )
    assert changed_label["result"] == "failed"
    assert changed_label["evidence"]["column"] == "predicted"
    assert changed_label["evidence"]["policy"]["mode"] == "exact"

    pq.write_table(
        pa.table(
            {
                "actual": [0],
                "predicted": [1],
                "score": pa.array([0.75001], pa.float32()),
            }
        ),
        reproduced_path,
    )
    changed_score = _compare_prediction_files(
        expected_path,
        reproduced_path,
        1e-10,
        exact=False,
        task="binary_classification",
        t2_binary_score=True,
    )
    assert changed_score["result"] == "failed"
    assert changed_score["evidence"]["column"] == "score"
    assert changed_score["evidence"]["policy"]["rtol"] == 4e-6


def test_unknown_task_metadata_does_not_enable_binary_score_tolerance(
    tmp_path: Path,
) -> None:
    from glassbox.orchestration.verification import _compare_prediction_files

    expected_path = tmp_path / "expected.parquet"
    reproduced_path = tmp_path / "reproduced.parquet"
    pq.write_table(pa.table({"score": [0.5]}), expected_path)
    pq.write_table(pa.table({"score": [0.5000001]}), reproduced_path)

    result = _compare_prediction_files(
        expected_path,
        reproduced_path,
        1e-10,
        exact=False,
        task="unknown_task",
        t2_binary_score=True,
    )

    assert result["result"] == "failed"
    assert result["evidence"]["policy"]["rtol"] == 1e-10
    assert result["evidence"]["policy"].get("policy_version") is None


def test_binary_score_tolerance_is_not_used_for_regression_scores(
    tmp_path: Path,
) -> None:
    from glassbox.orchestration.verification import _compare_prediction_files

    expected_path = tmp_path / "expected.parquet"
    reproduced_path = tmp_path / "reproduced.parquet"
    pq.write_table(pa.table({"score": [0.5]}), expected_path)
    pq.write_table(pa.table({"score": [0.5000001]}), reproduced_path)

    result = _compare_prediction_files(
        expected_path,
        reproduced_path,
        1e-10,
        exact=False,
        task="regression",
        t2_binary_score=True,
    )

    assert result["result"] == "failed"
    assert result["evidence"]["policy"]["rtol"] == 1e-10
    assert result["evidence"]["policy"].get("policy_version") is None


def test_binary_score_tolerance_also_applies_to_bounded_preview(
    tmp_path: Path,
) -> None:
    import numpy as np

    from glassbox.orchestration.verification import _compare_previews

    expected_path = tmp_path / "expected.parquet"
    reproduced_path = tmp_path / "reproduced.parquet"
    score = np.float32(0.5)
    adjacent_score = np.nextafter(score, np.float32(1.0))
    pq.write_table(
        pa.table(
            {
                "actual": ["negative"],
                "predicted": ["positive"],
                "score": pa.array([score], type=pa.float32()),
            }
        ),
        expected_path,
    )
    pq.write_table(
        pa.table(
            {
                "actual": ["negative"],
                "predicted": ["positive"],
                "score": pa.array([adjacent_score], type=pa.float32()),
            }
        ),
        reproduced_path,
    )

    result = _compare_previews(
        expected_path,
        reproduced_path,
        1e-10,
        task="binary_classification",
        t2_binary_score=True,
    )

    assert result["result"] == "passed"
    assert result["evidence"]["maximum_absolute_difference"] == pytest.approx(
        float(adjacent_score - score)
    )
    assert result["evidence"]["policy"]["version"] == ("glassbox.t2.binary-score.v1")


def test_prediction_comparison_rejects_schema_shape_and_nonfinite_values(
    tmp_path: Path,
) -> None:
    from glassbox.orchestration.verification import _compare_prediction_files

    expected_path = tmp_path / "expected.parquet"
    reproduced_path = tmp_path / "reproduced.parquet"
    pq.write_table(pa.table({"actual": [0], "predicted": [1]}), expected_path)

    pq.write_table(
        pa.table({"actual": [0], "predicted": [1], "score": [0.8]}), reproduced_path
    )
    schema_mismatch = _compare_prediction_files(
        expected_path, reproduced_path, 1e-10, exact=False
    )
    assert schema_mismatch["result"] == "failed"

    pq.write_table(pa.table({"actual": [0, 1], "predicted": [1, 0]}), reproduced_path)
    shape_mismatch = _compare_prediction_files(
        expected_path, reproduced_path, 1e-10, exact=False
    )
    assert shape_mismatch["result"] == "failed"

    pq.write_table(
        pa.table({"actual": [0.0], "predicted": [float("nan")]}), expected_path
    )
    pq.write_table(
        pa.table({"actual": [0.0], "predicted": [float("nan")]}), reproduced_path
    )
    nonfinite = _compare_prediction_files(
        expected_path,
        reproduced_path,
        1e-10,
        exact=False,
        task="binary_classification",
        t2_binary_score=True,
    )
    assert nonfinite["result"] == "failed"
