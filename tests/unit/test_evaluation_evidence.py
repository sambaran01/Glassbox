"""Contract and corruption tests for generated prediction evidence."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from glassbox.artifacts.package import build_package
from glassbox.provenance import runtime
from glassbox.provenance.evaluation import (
    MAX_EVALUATION_ROWS,
    EvaluationEvidenceError,
    EvaluationPredictionArtifact,
    canonical_json_bytes,
    create_evaluation_evidence_manifest,
    package_metadata_sha256,
    verify_evaluation_evidence,
)
from glassbox.provenance.runtime import (
    evaluation_row_identity,
    write_parquet_atomic,
    write_split_assignments,
)

DATASET = "a" * 64
SCHEMA = "b" * 64
PLAN = "c" * 64
SPLIT = "d" * 64
TRAINING_RUN = "EXP-2026-00001:fixture"
TRAINING_JOB = "fixture-job"
EXPERIMENT = "EXP-2026-00001"


@pytest.mark.parametrize(
    ("task", "probabilities"),
    [
        ("binary_classification", True),
        ("multiclass_classification", True),
        ("regression", False),
    ],
)
def test_package_prediction_evidence_is_bound_and_traceable(
    tmp_path: Path, task: str, probabilities: bool
) -> None:
    package = _build_package(tmp_path, task=task, probabilities=probabilities)

    verified = verify_evaluation_evidence(package)

    assert verified.status == "available"
    assert verified.manifest is not None
    assert verified.manifest.task == task
    assert verified.manifest.predictions is not None
    assert verified.manifest.predictions.rows == 2
    assert verified.manifest.predictions.coverage == "complete_partition"
    assert verified.manifest.dataset_sha256 == DATASET
    assert verified.manifest.approved_plan_identity == PLAN
    assert verified.manifest.probability_columns == (
        [
            f"probability_{index}"
            for index in range(3 if task == "multiclass_classification" else 2)
        ]
        if probabilities
        else []
    )


def test_historical_package_reports_unsupported_without_reconstruction(
    tmp_path: Path,
) -> None:
    package = _build_package(
        tmp_path,
        task="binary_classification",
        probabilities=False,
        include_evidence=False,
    )

    result = verify_evaluation_evidence(package)

    assert result.status == "unsupported"
    assert result.manifest is None
    assert "Historical package" in (result.reason or "")


def test_out_of_core_manifest_does_not_claim_unbound_predictions() -> None:
    evidence = create_evaluation_evidence_manifest(
        experiment_id=EXPERIMENT,
        model_name="lightgbm",
        metric="rmse",
        training_run_id=TRAINING_RUN,
        training_job_id=TRAINING_JOB,
        task="regression",
        training_mode="OUT_OF_CORE",
        dataset_fingerprint=DATASET,
        schema_fingerprint=SCHEMA,
        class_labels=[],
        unsupported_reason=(
            "The out-of-core prediction path does not provide stable source rows."
        ),
    )

    assert evidence.status == "unsupported"
    assert evidence.predictions is None
    assert evidence.unsupported_reason is not None


def test_prediction_corruption_is_detected_by_package_manifest(tmp_path: Path) -> None:
    package = _build_package(tmp_path, task="regression", probabilities=False)
    artifact = package / "metadata" / "evaluation-predictions.parquet"
    artifact.write_bytes(artifact.read_bytes() + b"corruption")

    with pytest.raises(EvaluationEvidenceError, match="package integrity"):
        verify_evaluation_evidence(package)


def test_fitted_estimator_identity_is_bound_to_model_metadata(tmp_path: Path) -> None:
    package = _build_package(tmp_path, task="regression", probabilities=False)
    model_path = package / "metadata" / "model.json"
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["estimator_class"] = "sklearn.linear_model._logistic.LogisticRegression"
    model["display_name"] = "LogisticRegression"
    model_path.write_text(json.dumps(model), encoding="utf-8")
    _refresh_package_manifest(package)

    with pytest.raises(EvaluationEvidenceError, match="fitted estimator"):
        verify_evaluation_evidence(package)


def test_corrupted_parquet_is_rejected_after_all_hashes_are_refreshed(
    tmp_path: Path,
) -> None:
    package = _build_package(tmp_path, task="binary_classification", probabilities=True)
    prediction_path = package / "metadata" / "evaluation-predictions.parquet"
    prediction_path.write_bytes(b"not a parquet file")
    _refresh_evidence_prediction_binding(package, prediction_path)
    _refresh_package_manifest(package)

    with pytest.raises(
        EvaluationEvidenceError, match="Parquet artifact is corrupt or unreadable"
    ):
        verify_evaluation_evidence(package)


def test_modified_predictions_are_rejected_even_if_package_manifest_is_refreshed(
    tmp_path: Path,
) -> None:
    package = _build_package(tmp_path, task="regression", probabilities=False)
    artifact = package / "metadata" / "evaluation-predictions.parquet"
    table = pq.read_table(artifact)
    changed = table.set_column(
        table.schema.get_field_index("predicted"),
        "predicted",
        pa.array([900.0, 901.0]),
    )
    pq.write_table(changed, artifact)
    _refresh_package_manifest(package)

    with pytest.raises(EvaluationEvidenceError, match="prediction artifact binding"):
        verify_evaluation_evidence(package)


@pytest.mark.parametrize(
    ("invalid_artifact", "message"),
    [
        ("schema", "schema or row count"),
        ("label", "classification prediction label"),
        ("probability", "class probabilities are invalid"),
        ("probability_out_of_range", "class probabilities are invalid"),
        ("nonfinite_probability", "class probabilities are invalid"),
        ("split", "not held out for validation"),
        ("position", "evaluation positions do not match the split"),
        ("invalid_position", "evaluation positions are invalid"),
        ("duplicate_identity", "source row identities are invalid"),
        ("row_identity", "evaluation row identities are invalid"),
    ],
)
def test_prediction_contract_rejects_schema_and_label_mismatch(
    tmp_path: Path, invalid_artifact: str, message: str
) -> None:
    package = _build_package(
        tmp_path,
        task="binary_classification",
        probabilities=True,
        invalid_artifact=invalid_artifact,
    )

    with pytest.raises(EvaluationEvidenceError, match=message):
        verify_evaluation_evidence(package)


def test_predictions_require_the_approved_plan_contract(tmp_path: Path) -> None:
    package = _build_package(
        tmp_path,
        task="binary_classification",
        probabilities=True,
        invalid_artifact="plan",
    )

    with pytest.raises(EvaluationEvidenceError, match="approved plan identity"):
        verify_evaluation_evidence(package)


def test_nonfinite_regression_predictions_are_rejected(tmp_path: Path) -> None:
    package = _build_package(
        tmp_path,
        task="regression",
        probabilities=False,
        invalid_artifact="nonfinite",
    )

    with pytest.raises(
        EvaluationEvidenceError, match="regression predictions must be finite"
    ):
        verify_evaluation_evidence(package)


def test_altered_model_artifact_is_rejected_even_if_package_manifest_is_refreshed(
    tmp_path: Path,
) -> None:
    package = _build_package(tmp_path, task="regression", probabilities=False)
    model = package / "model" / "model.joblib"
    model.write_bytes(model.read_bytes() + b"changed")
    _refresh_package_manifest(package)

    with pytest.raises(EvaluationEvidenceError, match="model artifact binding"):
        verify_evaluation_evidence(package)


def test_altered_generated_source_is_rejected_after_package_rehash(
    tmp_path: Path,
) -> None:
    package = _build_package(tmp_path, task="regression", probabilities=False)
    source = package / "source" / "training.py"
    source.write_text("print('altered generated training')\n", encoding="utf-8")
    _refresh_package_manifest(package)

    with pytest.raises(
        EvaluationEvidenceError, match="generated training provenance binding"
    ):
        verify_evaluation_evidence(package)


@pytest.mark.parametrize(
    ("artifact_name", "binding_error"),
    [
        ("model.joblib", "model artifact binding"),
        ("training.py", "generated training provenance binding"),
    ],
)
def test_swapped_model_or_source_artifact_is_rejected(
    tmp_path: Path, artifact_name: str, binding_error: str
) -> None:
    (tmp_path / "first").mkdir()
    (tmp_path / "second").mkdir()
    first = _build_package(
        tmp_path / "first", task="regression", probabilities=False, variant="first"
    )
    second = _build_package(
        tmp_path / "second", task="regression", probabilities=False, variant="second"
    )
    if artifact_name == "model.joblib":
        source = second / "model" / artifact_name
        destination = first / "model" / artifact_name
    else:
        source = second / "source" / artifact_name
        destination = first / "source" / artifact_name
    destination.write_bytes(source.read_bytes())
    _refresh_package_manifest(first)

    with pytest.raises(EvaluationEvidenceError, match=binding_error):
        verify_evaluation_evidence(first)


def test_prediction_probability_class_order_is_strict(tmp_path: Path) -> None:
    package = _build_package(tmp_path, task="binary_classification", probabilities=True)
    prediction_path = package / "metadata" / "evaluation-predictions.parquet"
    table = pq.read_table(prediction_path)
    schema_metadata = dict(table.schema.metadata or {})
    schema_metadata[b"glassbox.probability_class_labels"] = b"[1,0]"
    pq.write_table(table.replace_schema_metadata(schema_metadata), prediction_path)
    _refresh_evidence_prediction_binding(package, prediction_path)
    _refresh_package_manifest(package)

    with pytest.raises(EvaluationEvidenceError, match="probability class ordering"):
        verify_evaluation_evidence(package)


def test_unsupported_evidence_schema_version_is_rejected(tmp_path: Path) -> None:
    package = _build_package(tmp_path, task="regression", probabilities=False)
    manifest_path = package / "metadata" / "evaluation-evidence.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["schema_version"] = 2
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    _refresh_package_manifest(package)

    with pytest.raises(EvaluationEvidenceError, match="manifest is invalid"):
        verify_evaluation_evidence(package)


def test_altered_evidence_manifest_checksum_is_rejected(tmp_path: Path) -> None:
    package = _build_package(tmp_path, task="regression", probabilities=False)
    manifest_path = package / "metadata" / "evaluation-evidence.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["metric"] = "mae"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    _refresh_package_manifest(package)

    with pytest.raises(EvaluationEvidenceError, match="manifest checksum"):
        verify_evaluation_evidence(package)


def test_evaluation_row_identity_binds_dataset_split_partition_and_source_row() -> None:
    first = evaluation_row_identity(DATASET, SPLIT, "validation", 9)

    assert len(first) == 64
    assert first == evaluation_row_identity(DATASET, SPLIT, "validation", 9)
    assert first != evaluation_row_identity(DATASET, SPLIT, "validation", 10)
    assert first != evaluation_row_identity(DATASET, SPLIT, "test", 9)
    assert first != evaluation_row_identity("e" * 64, SPLIT, "validation", 9)


def test_large_prediction_export_is_capped_and_sampling_is_explicit() -> None:
    reference = EvaluationPredictionArtifact(
        path="metadata/evaluation-predictions.parquet",
        sha256="e" * 64,
        size_bytes=1234,
        rows=MAX_EVALUATION_ROWS,
        source_partition_rows=MAX_EVALUATION_ROWS + 500,
        coverage="deterministic_sample",
        sampling_method="glassbox.deterministic_sample_indices/1",
        sampling_seed=42,
        row_identity_scheme=(
            "sha256(dataset_fingerprint,split_identity,partition,source_row_id)/1"
        ),
    )

    assert reference.rows == MAX_EVALUATION_ROWS
    with pytest.raises(ValueError, match="less than or equal to"):
        EvaluationPredictionArtifact(
            path="metadata/evaluation-predictions.parquet",
            sha256="e" * 64,
            size_bytes=1234,
            rows=MAX_EVALUATION_ROWS + 1,
            source_partition_rows=MAX_EVALUATION_ROWS + 500,
            coverage="deterministic_sample",
            sampling_method="glassbox.deterministic_sample_indices/1",
            sampling_seed=42,
            row_identity_scheme=(
                "sha256(dataset_fingerprint,split_identity,partition,source_row_id)/1"
            ),
        )


@pytest.mark.parametrize("failure_point", ["write", "replace"])
def test_atomic_prediction_export_failure_preserves_existing_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_point: str
) -> None:
    destination = tmp_path / "evaluation-predictions.parquet"
    destination.write_bytes(b"existing-valid-artifact")
    table = pa.table({"actual": [1], "predicted": [1]})

    if failure_point == "write":

        def fail_write(*args: Any, **kwargs: Any) -> None:
            temporary = Path(args[1])
            temporary.write_bytes(b"partial parquet")
            raise OSError("injected interrupted write")

        monkeypatch.setattr(pq, "write_table", fail_write)
    else:

        def fail_replace(source: Path, target: Path) -> None:
            raise OSError("injected atomic replace failure")

        monkeypatch.setattr(runtime.os, "replace", fail_replace)

    with pytest.raises(OSError, match="injected"):
        write_parquet_atomic(table, destination)

    assert destination.read_bytes() == b"existing-valid-artifact"
    assert not destination.with_name(destination.name + ".tmp").exists()


def _build_package(
    tmp_path: Path,
    *,
    task: str,
    probabilities: bool,
    include_evidence: bool = True,
    invalid_artifact: str | None = None,
    variant: str = "default",
    training_mode: Literal["IN_MEMORY", "OUT_OF_CORE"] = "IN_MEMORY",
) -> Path:
    regression = task == "regression"
    labels: list[Any] = (
        []
        if regression
        else [0, 1, 2]
        if task == "multiclass_classification"
        else [0, 1]
    )
    home = tmp_path / f"inputs-{task}-{invalid_artifact or 'valid'}-{variant}"
    home.mkdir(parents=True)
    model_dir = home / "model"
    model_dir.mkdir()
    model_path = model_dir / "model.joblib"
    model_path.write_bytes(f"model-artifact-{variant}".encode("ascii"))
    source_path = home / "training.py"
    source_path.write_text(
        f"print('generated training {variant}')\n", encoding="utf-8", newline="\n"
    )
    assignment_path = home / "split-assignments.bin"
    source_rows = (
        [2, 1]
        if invalid_artifact == "position"
        else [1, 1]
        if invalid_artifact == "duplicate_identity"
        else [1, 2]
    )
    evaluation_positions = [0, 2] if invalid_artifact == "invalid_position" else [0, 1]
    evaluation_ids = [
        (
            "0" * 64
            if invalid_artifact == "row_identity" and index == 0
            else evaluation_row_identity(DATASET, SPLIT, "validation", row)
        )
        for index, row in enumerate(source_rows)
    ]
    assignment_bytes = (
        bytes([1, 1, 2, 3, 4])
        if invalid_artifact == "split"
        else bytes([1, 2, 2, 3, 4])
    )
    counts = write_split_assignments(assignment_path, assignment_bytes)
    plan_document = {
        "plan_identity": PLAN,
        "approval_status": "pending" if invalid_artifact == "plan" else "approved",
        "winner": "logistic" if not regression else "hist_gradient_boosting",
        "resolved_configurations": {
            "logistic" if not regression else "hist_gradient_boosting": {
                "primary_metric": "rmse" if regression else "accuracy",
                "problem": {
                    "task": task,
                    "target": "target",
                    "classes": labels,
                },
                "preprocessing": {
                    "target": "target",
                    "included_columns": ["feature"],
                    "excluded_columns": [
                        {"name": "target", "reason": "target is never a predictor"}
                    ],
                },
            }
        },
    }
    execution = {
        "training_run_id": TRAINING_RUN,
        "training_job_id": TRAINING_JOB,
        "dataset_fingerprint": DATASET,
        "schema_fingerprint": SCHEMA,
        "plan_identity": PLAN,
        "generated_script_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "executed_script_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
    }
    split_document = {
        "split_identity": SPLIT,
        "dataset_fingerprint": DATASET,
        "schema_fingerprint": SCHEMA,
        "training_run_id": TRAINING_RUN,
        "training_job_id": TRAINING_JOB,
        "plan_identity": PLAN,
        "sha256": hashlib.sha256(assignment_path.read_bytes()).hexdigest(),
        "row_count": 5,
        "row_identity": "registered_parquet_physical_ordinal",
        "partition_counts": counts,
    }
    execution["split"] = split_document
    predictions_path = home / "evaluation-predictions.parquet"
    if invalid_artifact == "schema":
        columns: dict[str, Any] = {
            "evaluation_position": evaluation_positions,
            "evaluation_row_id": evaluation_ids,
            "source_row_id": source_rows,
            "observed": [0, 1],
            "predicted": [0, 1],
            "probability_0": [0.9, 0.2],
            "probability_1": [0.1, 0.8],
        }
    elif regression:
        actual_values = (
            [float("nan"), 2.5] if invalid_artifact == "nonfinite" else [1.5, 2.5]
        )
        columns = {
            "evaluation_position": evaluation_positions,
            "evaluation_row_id": evaluation_ids,
            "source_row_id": source_rows,
            "actual": actual_values,
            "predicted": [1.25, 2.75],
        }
    else:
        actual = [2, 1] if invalid_artifact == "label" else [0, 1]
        columns = {
            "evaluation_position": evaluation_positions,
            "evaluation_row_id": evaluation_ids,
            "source_row_id": source_rows,
            "actual": actual,
            "predicted": [0, 1],
        }
        if probabilities:
            if invalid_artifact == "probability":
                probability_rows = [[0.4, 0.4] for _ in range(2)]
            elif invalid_artifact == "nonfinite_probability":
                probability_rows = [[float("nan"), 0.1], [0.2, 0.8]]
            elif invalid_artifact == "probability_out_of_range":
                probability_rows = [[1.1, -0.1], [0.2, 0.8]]
            elif len(labels) == 3:
                probability_rows = [[0.8, 0.1, 0.1], [0.1, 0.8, 0.1]]
            else:
                probability_rows = [[0.9, 0.1], [0.2, 0.8]]
            for probability_index in range(len(probability_rows[0])):
                columns[f"probability_{probability_index}"] = [
                    row[probability_index] for row in probability_rows
                ]
    table = pa.Table.from_pydict(columns).replace_schema_metadata(
        {
            b"glassbox.source_partition_rows": b"2",
            b"glassbox.sampling_seed": b"42",
            b"glassbox.row_identity_scheme": (
                b"sha256(dataset_fingerprint,split_identity,partition,source_row_id)/1"
            ),
            b"glassbox.probability_class_labels": json.dumps(
                labels if probabilities else [], separators=(",", ":")
            ).encode(),
        }
    )
    pq.write_table(table, predictions_path)

    estimator_class = (
        "sklearn.ensemble._hist_gradient_boosting.gradient_boosting."
        "HistGradientBoostingRegressor"
        if regression
        else "sklearn.linear_model._logistic.LogisticRegression"
    )
    metadata: dict[str, Any] = {
        "dataset.json": {"dataset_hash": DATASET, "schema_hash": SCHEMA},
        "experiment.json": {
            "experiment_id": EXPERIMENT,
            "winner": "logistic" if not regression else "hist_gradient_boosting",
        },
        "model.json": {
            "name": "logistic" if not regression else "hist_gradient_boosting",
            "display_name": estimator_class.rsplit(".", maxsplit=1)[-1],
            "estimator_class": estimator_class,
            "task": task,
            "training_mode": training_mode,
        },
        "plan.json": plan_document,
        "execution-provenance.json": execution,
    }
    additional_paths: dict[str, Path] = {
        "metadata/split-assignments.bin": assignment_path,
        "metadata/split-provenance.json": _write_json(
            home / "split-provenance.json", split_document
        ),
    }
    if include_evidence:
        evidence = create_evaluation_evidence_manifest(
            experiment_id=EXPERIMENT,
            model_name="logistic" if not regression else "hist_gradient_boosting",
            estimator_class=estimator_class,
            metric="rmse" if regression else "accuracy",
            training_run_id=TRAINING_RUN,
            training_job_id=TRAINING_JOB,
            task=task,  # type: ignore[arg-type]
            training_mode=training_mode,
            dataset_fingerprint=DATASET,
            schema_fingerprint=SCHEMA,
            class_labels=labels,
            approved_plan_identity=PLAN,
            approved_plan_sha256=package_metadata_sha256(plan_document),
            model_artifact_path="model/model.joblib",
            model_path=model_path,
            generated_source_path=source_path,
            split_identity=SPLIT,
            split_assignments_path=assignment_path,
            predictions_path=predictions_path,
            unsupported_reason=(
                "This fixture represents unsupported out-of-core evidence."
                if training_mode == "OUT_OF_CORE"
                else None
            ),
        )
        metadata["evaluation-evidence.json"] = evidence.model_dump(mode="json")
        if evidence.status == "available":
            additional_paths["metadata/evaluation-predictions.parquet"] = (
                predictions_path
            )

    package = (
        tmp_path
        / f"package-{task}-{invalid_artifact or 'valid'}-{include_evidence}-{variant}"
    )
    return build_package(
        package,
        source_files={"training.py": source_path.read_text(encoding="utf-8")},
        config_json=json.dumps({"model": {"name": "fixture"}}),
        model_dir=model_dir,
        metadata_files=metadata,
        comparison={},
        metrics={"validation": {"rmse" if regression else "accuracy": 0.5}},
        environment={"threads": 1, "seed": 42},
        model_name="logistic" if not regression else "hist_gradient_boosting",
        additional_paths=additional_paths,
    )


def _write_json(path: Path, value: dict[str, Any]) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def _refresh_evidence_prediction_binding(package: Path, prediction_path: Path) -> None:
    manifest_path = package / "metadata" / "evaluation-evidence.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["predictions"]["sha256"] = hashlib.sha256(
        prediction_path.read_bytes()
    ).hexdigest()
    manifest["predictions"]["size_bytes"] = prediction_path.stat().st_size
    manifest.pop("integrity_sha256")
    manifest["integrity_sha256"] = hashlib.sha256(
        canonical_json_bytes(manifest)
    ).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


def _refresh_package_manifest(package: Path) -> None:
    manifest_path = package / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for relative_path, entry in manifest["files"].items():
        content = (package / relative_path).read_bytes()
        entry["sha256"] = hashlib.sha256(content).hexdigest()
        entry["size_bytes"] = len(content)
    manifest_path.write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
