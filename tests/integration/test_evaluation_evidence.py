"""Real generated-training evidence acceptance for classification and regression."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import psutil
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from sklearn.linear_model import LogisticRegression, Ridge
from tests.resource_requirements import require_generated_training_test_memory
from typer.testing import CliRunner

from glassbox.artifacts.package import verify_manifest
from glassbox.cli.main import app
from glassbox.modeling.diagnostics import deterministic_sample_indices
from glassbox.provenance.evaluation import (
    MAX_EVALUATION_ROWS,
    verify_evaluation_evidence,
)
from glassbox.provenance.runtime import evaluation_row_identity
from glassbox.reporting.failure_analysis import (
    FailureAnalysisConfig,
    FailureAnalysisError,
    analyze_model_failures,
)
from glassbox.storage.local import LocalDatasetStorage


@pytest.mark.parametrize(
    "task",
    [
        "binary_classification",
        "multiclass_classification",
        "regression",
    ],
)
def test_f1a_prediction_evidence(tmp_path: Path, task: str) -> None:
    require_generated_training_test_memory(
        purpose=f"F1-A generated {task} evidence integration"
    )
    rng = np.random.default_rng(8162)
    rows = 480
    first = rng.normal(size=rows)
    second = rng.normal(size=rows)
    if task == "binary_classification":
        target = np.where(
            first + 0.6 * second + rng.normal(scale=0.3, size=rows) > 0, "yes", "no"
        )
    elif task == "multiclass_classification":
        signal = first + 0.6 * second + rng.normal(scale=0.3, size=rows)
        target = np.where(
            signal < -0.45,
            "class_a",
            np.where(signal > 0.45, "class_c", "class_b"),
        )
    else:
        target = 4.0 * first - 1.7 * second + rng.normal(scale=0.2, size=rows)
    source = tmp_path / f"f1-{task}.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame({"first": first, "second": second, "target": target}),
            preserve_index=False,
        ),
        source,
    )
    home = tmp_path / f"glassbox-{task}"
    environment = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "10",
    }
    cli = CliRunner()
    ingested = cli.invoke(app, ["ingest", str(source)], env=environment)
    assert ingested.exit_code == 0, ingested.output + str(ingested.exception)
    dataset_fingerprint = json.loads(ingested.stdout)["dataset_hash"]
    plan_path = tmp_path / f"f1-{task}-approved.yaml"
    planned = cli.invoke(
        app,
        [
            "plan",
            dataset_fingerprint[:12],
            "--target",
            "target",
            "--model",
            "logistic",
            "--family",
            "linear",
            "--seed",
            "8162",
            "--training-mode",
            "auto",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "10",
            "--output-yaml",
            str(plan_path),
        ],
        env=environment,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    approved = cli.invoke(app, ["plan-approve", str(plan_path)], env=environment)
    assert approved.exit_code == 0, approved.output + str(approved.exception)
    execution = cli.invoke(
        app, ["run", "--plan", str(plan_path), "--yes"], env=environment
    )
    assert execution.exit_code == 0, execution.output + str(execution.exception)

    package_paths = list(home.rglob("package/manifest.json"))
    assert package_paths
    packages = [manifest_path.parent for manifest_path in package_paths]
    selected = next(
        (
            package
            for package in packages
            if json.loads(
                (package / "metadata" / "model.json").read_text(encoding="utf-8")
            )["name"]
            == "logistic"
        ),
        None,
    )
    assert selected is not None, (
        "the generated linear model should win this signal fixture"
    )
    assert verify_manifest(selected) == []
    verified = verify_evaluation_evidence(selected)
    assert verified.status == "available"
    assert verified.manifest is not None
    evidence = verified.manifest
    assert evidence.model_artifact_path is not None
    assert evidence.split_identity is not None
    assert evidence.task == task
    assert evidence.training_mode == "IN_MEMORY"
    assert evidence.estimator_class is not None
    assert evidence.dataset_fingerprint == dataset_fingerprint
    assert evidence.approved_plan_identity
    assert (
        evidence.approved_plan_sha256
        == hashlib.sha256(
            (selected / "metadata" / "plan.json").read_bytes()
        ).hexdigest()
    )
    assert evidence.predictions is not None
    assert evidence.predictions.rows <= 20_000
    assert (
        evidence.schema_fingerprint
        == json.loads(
            (selected / "metadata" / "dataset.json").read_text(encoding="utf-8")
        )["schema_hash"]
    )
    assert (
        evidence.approved_plan_identity
        == json.loads(
            (selected / "metadata" / "plan.json").read_text(encoding="utf-8")
        )["plan_identity"]
    )
    assert (
        evidence.predictions.sha256
        == hashlib.sha256(
            (selected / evidence.predictions.path).read_bytes()
        ).hexdigest()
    )
    model_path = selected / evidence.model_artifact_path
    assert evidence.model_sha256 == hashlib.sha256(model_path.read_bytes()).hexdigest()
    assert (
        evidence.generated_source_sha256
        == hashlib.sha256(
            (selected / "source" / "training.py").read_bytes()
        ).hexdigest()
    )
    assert (
        evidence.split_assignments_sha256
        == hashlib.sha256(
            (selected / "metadata" / "split-assignments.bin").read_bytes()
        ).hexdigest()
    )
    assert verify_evaluation_evidence(selected) == verified

    # This artifact was generated in this test's temporary home; do not load
    # model files supplied by external packages because joblib can execute code.
    serialized_model = joblib.load(model_path)
    fitted_estimator = serialized_model.named_steps["estimator"]
    estimator_class = (
        f"{type(fitted_estimator).__module__}.{type(fitted_estimator).__qualname__}"
    )
    model_metadata = json.loads(
        (selected / "metadata" / "model.json").read_text(encoding="utf-8")
    )
    run_info = json.loads(
        (selected / "metadata" / "run-info.json").read_text(encoding="utf-8")
    )
    assert evidence.estimator_class == estimator_class
    assert model_metadata["estimator_class"] == estimator_class
    assert model_metadata["display_name"] == type(fitted_estimator).__name__
    assert run_info["estimator_class"] == estimator_class
    if task == "regression":
        assert isinstance(fitted_estimator, Ridge)
        assert evidence.model_name == "logistic"  # approved linear candidate ID
        assert model_metadata["display_name"] == "Ridge"
    else:
        assert isinstance(fitted_estimator, LogisticRegression)

    rows_file = selected / "metadata" / "evaluation-predictions.parquet"
    actual_predictions = pq.read_table(rows_file)
    validation_predictions = pq.read_table(
        selected / "metadata" / "validation-predictions.parquet"
    )
    positions = actual_predictions["evaluation_position"].to_pylist()
    expected_positions = np.arange(
        min(validation_predictions.num_rows, 20_000), dtype=np.int64
    ).tolist()
    assert positions == expected_positions
    assert len(set(positions)) == evidence.predictions.rows
    assert actual_predictions["actual"].to_pylist() == [
        validation_predictions["actual"][position].as_py() for position in positions
    ]
    assert actual_predictions["predicted"].to_pylist() == [
        validation_predictions["predicted"][position].as_py() for position in positions
    ]

    registered_dataset = (
        LocalDatasetStorage(home).dataset_path(dataset_fingerprint) / "data.parquet"
    )
    source_targets = pq.read_table(registered_dataset, columns=["target"])["target"]
    physical_rows = actual_predictions["source_row_id"].to_pylist()
    assert actual_predictions["evaluation_row_id"].to_pylist() == [
        evaluation_row_identity(
            evidence.dataset_fingerprint,
            evidence.split_identity,
            "validation",
            source_row_id,
        )
        for source_row_id in physical_rows
    ]
    observed_actual = source_targets.take(pa.array(physical_rows)).to_pylist()
    exported_actual = actual_predictions["actual"].to_pylist()
    if task == "regression":
        assert np.allclose(observed_actual, exported_actual, rtol=0.0, atol=0.0)
        assert evidence.probability_columns == []
    else:
        assert observed_actual == exported_actual
        assert evidence.probability_columns == [
            f"probability_{index}" for index in range(len(evidence.class_labels))
        ]
        assert evidence.probability_class_labels == evidence.class_labels
        probability_matrix = np.column_stack(
            [
                np.asarray(actual_predictions[column].to_numpy(), dtype=np.float64)
                for column in evidence.probability_columns
            ]
        )
        assert probability_matrix.shape == (
            evidence.predictions.rows,
            len(evidence.class_labels),
        )
        assert np.isfinite(probability_matrix).all()
        assert (probability_matrix >= 0.0).all()
        assert (probability_matrix <= 1.0).all()
        np.testing.assert_allclose(
            probability_matrix.sum(axis=1), 1.0, rtol=0.0, atol=1e-6
        )

        validation_scores = validation_predictions
        if task == "binary_classification":
            score = np.asarray(validation_scores["score"].to_numpy())
            assert any(
                np.array_equal(
                    score,
                    np.asarray(actual_predictions[column].to_numpy()),
                )
                for column in evidence.probability_columns
            )
        else:
            for index, column in enumerate(evidence.probability_columns):
                assert np.array_equal(
                    np.asarray(validation_scores[f"score_{index}"].to_numpy()),
                    np.asarray(actual_predictions[column].to_numpy()),
                )

    assignments = (selected / "metadata" / "split-assignments.bin").read_bytes()
    assert assignments[:8] == b"GBXSPLT1"
    assert int.from_bytes(assignments[8:16], "big") == len(assignments) - 16
    assert all(assignments[16 + row] == 2 for row in physical_rows)

    original_package_manifest_sha256 = hashlib.sha256(
        (selected / "manifest.json").read_bytes()
    ).hexdigest()
    original_prediction_sha256 = hashlib.sha256(
        (selected / evidence.predictions.path).read_bytes()
    ).hexdigest()
    analysis = analyze_model_failures(
        selected,
        registered_dataset,
        FailureAnalysisConfig(min_cohort_rows=10, max_pairwise_intersections=20),
    )
    repeated_analysis = analyze_model_failures(
        selected,
        registered_dataset,
        FailureAnalysisConfig(min_cohort_rows=10, max_pairwise_intersections=20),
    )
    assert analysis.report_hash == repeated_analysis.report_hash
    assert analysis.verify_hash()
    assert analysis.evidence_identity.package_manifest_sha256 == (
        original_package_manifest_sha256
    )
    assert (
        hashlib.sha256((selected / "manifest.json").read_bytes()).hexdigest()
        == original_package_manifest_sha256
    )
    assert (
        hashlib.sha256((selected / evidence.predictions.path).read_bytes()).hexdigest()
        == original_prediction_sha256
    )
    assert analysis.evidence_identity.prediction_sha256 == evidence.predictions.sha256
    assert analysis.evidence_identity.model_sha256 == evidence.model_sha256
    assert analysis.evidence_identity.generated_source_sha256 == (
        evidence.generated_source_sha256
    )
    assert analysis.global_metrics["evaluation_rows"] == len(positions) == 96
    assert all(
        dimension.feature != "target"
        for finding in analysis.cohort_findings
        for dimension in finding.dimensions
    )
    assert all(
        item.evaluation_row_id in actual_predictions["evaluation_row_id"].to_pylist()
        for item in analysis.representative_failures
    )
    if task == "regression":
        observed = np.asarray(actual_predictions["actual"].to_numpy(), dtype=np.float64)
        predicted = np.asarray(
            actual_predictions["predicted"].to_numpy(), dtype=np.float64
        )
        assert analysis.global_metrics["mae"] == pytest.approx(
            float(np.mean(np.abs(predicted - observed)))
        )
        assert analysis.confidence_analysis.status == "not_applicable"
    else:
        actual_labels = actual_predictions["actual"].to_pylist()
        predicted_labels = actual_predictions["predicted"].to_pylist()
        label_index = {
            label: index for index, label in enumerate(evidence.class_labels)
        }
        expected_matrix = np.zeros(
            (len(evidence.class_labels), len(evidence.class_labels)), dtype=np.int64
        )
        for actual_label, predicted_label in zip(
            actual_labels, predicted_labels, strict=True
        ):
            expected_matrix[
                label_index[actual_label], label_index[predicted_label]
            ] += 1
        assert (
            analysis.global_metrics["confusion_matrix"]["actual_rows_predicted_columns"]
            == expected_matrix.tolist()
        )
        assert analysis.confidence_analysis.status == "available"

    if task == "binary_classification":
        wrong_dataset = tmp_path / "wrong-analysis-dataset.parquet"
        pq.write_table(pa.table({"different": [1, 2, 3]}), wrong_dataset)
        with pytest.raises(FailureAnalysisError, match="fingerprint mismatch"):
            analyze_model_failures(selected, wrong_dataset)

        corrupted_package = tmp_path / "corrupted-analysis-package"
        shutil.copytree(selected, corrupted_package)
        prediction_file = (
            corrupted_package / "metadata" / "evaluation-predictions.parquet"
        )
        prediction_file.write_bytes(prediction_file.read_bytes() + b"corruption")
        with pytest.raises(FailureAnalysisError, match="evidence verification failed"):
            analyze_model_failures(corrupted_package, registered_dataset)


def test_f1a_20k_export_is_bounded_deterministic_and_measured(
    tmp_path: Path,
) -> None:
    rows = 1_200_000
    estimated_peak_bytes = rows * 2 * 10 + 320 * 1024**2
    require_generated_training_test_memory(
        purpose="F1-A 20,000-row generated export benchmark",
        estimated_peak_bytes=estimated_peak_bytes,
    )
    rng = np.random.default_rng(99217)
    first = rng.normal(size=rows).astype(np.float32)
    second = rng.normal(size=rows).astype(np.float32)
    latent = first + 0.45 * second + rng.normal(scale=0.35, size=rows)
    target = np.where(latent > 0.0, "positive", "negative")
    source = tmp_path / "f1a-large.parquet"
    pq.write_table(
        pa.table({"first": first, "second": second, "target": target}), source
    )
    del first, second, latent, target

    home = tmp_path / "glassbox-f1a-large"
    environment = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "30",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
    }
    cli = CliRunner()
    ingested = cli.invoke(app, ["ingest", str(source)], env=environment)
    assert ingested.exit_code == 0, ingested.output + str(ingested.exception)
    dataset_fingerprint = json.loads(ingested.stdout)["dataset_hash"]
    plan_path = tmp_path / "f1a-large-approved.yaml"
    planned = cli.invoke(
        app,
        [
            "plan",
            dataset_fingerprint[:12],
            "--target",
            "target",
            "--model",
            "logistic",
            "--family",
            "linear",
            "--seed",
            "99217",
            "--training-mode",
            "auto",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "30",
            "--output-yaml",
            str(plan_path),
        ],
        env=environment,
    )
    assert planned.exit_code == 0, planned.output + str(planned.exception)
    approved = cli.invoke(app, ["plan-approve", str(plan_path)], env=environment)
    assert approved.exit_code == 0, approved.output + str(approved.exception)
    trained = cli.invoke(
        app, ["run", "--plan", str(plan_path), "--yes"], env=environment
    )
    assert trained.exit_code == 0, trained.output + str(trained.exception)

    package_paths = list(home.rglob("package/manifest.json"))
    package = next(
        candidate.parent
        for candidate in package_paths
        if json.loads(
            (candidate.parent / "metadata" / "model.json").read_text(encoding="utf-8")
        )["name"]
        == "logistic"
    )
    verified = verify_evaluation_evidence(package)
    assert verified.status == "available"
    assert verified.manifest is not None
    evidence = verified.manifest
    assert evidence.predictions is not None
    assert evidence.predictions.source_partition_rows > MAX_EVALUATION_ROWS
    assert evidence.predictions.rows == MAX_EVALUATION_ROWS
    assert verify_manifest(package) == []
    original_package_manifest_sha256 = hashlib.sha256(
        (package / "manifest.json").read_bytes()
    ).hexdigest()
    original_prediction_sha256 = hashlib.sha256(
        (package / evidence.predictions.path).read_bytes()
    ).hexdigest()

    packaged_predictions = pq.read_table(
        package / "metadata" / "evaluation-predictions.parquet"
    )
    packaged_positions = packaged_predictions["evaluation_position"].to_pylist()
    assert (
        packaged_positions
        == deterministic_sample_indices(
            evidence.predictions.source_partition_rows,
            maximum=MAX_EVALUATION_ROWS,
            seed=evidence.predictions.sampling_seed,
        ).tolist()
    )
    assert len(set(packaged_positions)) == MAX_EVALUATION_ROWS
    assert len(set(packaged_predictions["source_row_id"].to_pylist())) == (
        MAX_EVALUATION_ROWS
    )
    assignment_path = package / "metadata" / "split-assignments.bin"
    assignments_bytes = assignment_path.read_bytes()
    assert len(assignments_bytes) > 1024 * 1024
    assert all(
        assignments_bytes[16 + source_row] == 2
        for source_row in packaged_predictions["source_row_id"].to_pylist()
    )

    process = psutil.Process()
    peak_rss = [process.memory_info().rss]
    stop_rss_sampling = threading.Event()

    def sample_rss() -> None:
        while not stop_rss_sampling.wait(0.01):
            peak_rss[0] = max(peak_rss[0], process.memory_info().rss)

    rss_thread = threading.Thread(target=sample_rss, daemon=True)
    rss_thread.start()
    analysis_started = time.perf_counter()
    analysis_config = FailureAnalysisConfig(
        max_runtime_seconds=300, memory_bytes=512 * 1024**2
    )
    registered_dataset = (
        LocalDatasetStorage(home).dataset_path(dataset_fingerprint) / "data.parquet"
    )
    failure_report = analyze_model_failures(
        package, registered_dataset, analysis_config
    )
    analysis_wall_seconds = time.perf_counter() - analysis_started
    stop_rss_sampling.set()
    rss_thread.join(timeout=2)
    analysis_peak_rss = peak_rss[0]
    repeated_report = analyze_model_failures(
        package, registered_dataset, analysis_config
    )
    assert repeated_report.report_hash == failure_report.report_hash
    assert hashlib.sha256((package / "manifest.json").read_bytes()).hexdigest() == (
        original_package_manifest_sha256
    )
    assert (
        hashlib.sha256((package / evidence.predictions.path).read_bytes()).hexdigest()
        == original_prediction_sha256
    )
    assert verify_manifest(package) == []
    report_bytes = failure_report.canonical_bytes()
    assert failure_report.verify_hash()
    assert failure_report.provenance.eligible_feature_count == 2
    assert failure_report.provenance.analyzed_feature_count == 2
    assert failure_report.provenance.pairwise_intersection_count <= 100
    assert len(failure_report.cohort_findings) <= 20
    assert failure_report.global_metrics["evaluation_rows"] == MAX_EVALUATION_ROWS
    print(
        "F1B_20K_ANALYSIS "
        + json.dumps(
            {
                "dataset_rows": rows,
                "heldout_rows": evidence.predictions.source_partition_rows,
                "analyzed_rows": failure_report.global_metrics["evaluation_rows"],
                "analysis_wall_seconds": analysis_wall_seconds,
                "peak_rss_bytes": analysis_peak_rss,
                "report_bytes": len(report_bytes),
                "eligible_features": failure_report.provenance.eligible_feature_count,
                "evaluated_cohorts": failure_report.provenance.evaluated_cohort_count,
                "pair_intersections": (
                    failure_report.provenance.pairwise_intersection_count
                ),
                "returned_findings": len(failure_report.cohort_findings),
                "report_hash": failure_report.report_hash,
            },
            sort_keys=True,
        )
    )

    training_script = package / "source" / "training.py"
    script_hash = hashlib.sha256(training_script.read_bytes()).hexdigest()
    data_path = (
        LocalDatasetStorage(home).dataset_path(dataset_fingerprint) / "data.parquet"
    )
    run_metadata = json.loads(
        (package / "metadata" / "execution-provenance.json").read_text(encoding="utf-8")
    )
    run_id = evidence.training_run_id
    plan_identity = evidence.approved_plan_identity
    assert plan_identity is not None
    assert run_metadata["plan_identity"] == plan_identity
    assert run_metadata["training_run_id"] == run_id
    paired_measurements: dict[str, list[dict[str, float]]] = {
        "enabled": [],
        "disabled": [],
    }
    enabled_artifact_hashes: list[str] = []
    paired_model_hashes: dict[str, list[str]] = {"enabled": [], "disabled": []}
    paired_outputs: dict[str, list[Path]] = {"enabled": [], "disabled": []}
    env = os.environ.copy()
    env.update(environment)

    def run_generated(
        name: str, *, export_enabled: bool
    ) -> tuple[Path, dict[str, float]]:
        output = tmp_path / name
        command = [
            sys.executable,
            str(training_script),
            "--data",
            str(data_path),
            "--out",
            str(output),
            "--threads",
            "1",
            "--experiment-id",
            evidence.experiment_id,
            "--training-run-id",
            run_id,
            "--expected-script-sha256",
            script_hash,
        ]
        if export_enabled:
            command.extend(["--plan-identity", plan_identity])
        started = time.perf_counter()
        result = subprocess.run(
            command, capture_output=True, text=True, check=False, env=env
        )
        wall_seconds = time.perf_counter() - started
        assert result.returncode == 0, result.stdout + result.stderr
        run_info = json.loads((output / "run_info.json").read_text(encoding="utf-8"))
        assert run_info["transformer_fit_seconds"]
        assert run_info["transformer_transform_seconds"]
        paired_model_hashes["enabled" if export_enabled else "disabled"].append(
            hashlib.sha256((output / "model" / "model.joblib").read_bytes()).hexdigest()
        )
        metrics = {
            "wall_seconds": wall_seconds,
            "training_seconds": float(run_info["seconds"]["total"]),
            "write_outputs_seconds": float(run_info["stage_seconds"]["write_outputs"]),
            "peak_rss_bytes": float(run_info["peak_rss_bytes"]),
        }
        if export_enabled:
            prediction_path = output / "evaluation-predictions.parquet"
            assert prediction_path.is_file()
            enabled_artifact_hashes.append(
                hashlib.sha256(prediction_path.read_bytes()).hexdigest()
            )
        else:
            assert not (output / "evaluation-predictions.parquet").exists()
            assert not (output / "evaluation-predictions.parquet.tmp").exists()
        return output, metrics

    for repeat in range(3):
        for label, enabled in (("disabled", False), ("enabled", True)):
            output, measurements = run_generated(
                f"paired-{label}-{repeat}", export_enabled=enabled
            )
            paired_measurements[label].append(measurements)
            paired_outputs[label].append(output)

    for off_output, on_output in zip(
        paired_outputs["disabled"], paired_outputs["enabled"], strict=True
    ):
        assert (
            hashlib.sha256(
                (off_output / "split-assignments.bin").read_bytes()
            ).hexdigest()
            == evidence.split_assignments_sha256
        )
        assert (
            hashlib.sha256(
                (on_output / "split-assignments.bin").read_bytes()
            ).hexdigest()
            == evidence.split_assignments_sha256
        )
        assert pq.read_table(off_output / "predictions_validation.parquet").equals(
            pq.read_table(on_output / "predictions_validation.parquet")
        )
        off_model = joblib.load(off_output / "model" / "model.joblib")
        on_model = joblib.load(on_output / "model" / "model.joblib")
        off_estimator = off_model.named_steps["estimator"]
        on_estimator = on_model.named_steps["estimator"]
        assert type(off_estimator) is type(on_estimator) is LogisticRegression
        assert off_estimator.get_params(deep=False) == on_estimator.get_params(
            deep=False
        )
        np.testing.assert_array_equal(off_estimator.coef_, on_estimator.coef_)
        np.testing.assert_array_equal(off_estimator.intercept_, on_estimator.intercept_)
        np.testing.assert_array_equal(off_estimator.classes_, on_estimator.classes_)

    all_model_hashes = paired_model_hashes["enabled"] + paired_model_hashes["disabled"]
    assert len(set(all_model_hashes)) == 1

    verification_times: list[float] = []
    verification_peak_rss: list[int] = []
    verification_code = """
import json
import os
import time
import psutil
from glassbox.provenance.evaluation import verify_evaluation_evidence
process = psutil.Process()
started = time.perf_counter()
result = verify_evaluation_evidence(os.environ['F1A_PACKAGE_PATH'])
elapsed = time.perf_counter() - started
memory = process.memory_info()
peak = getattr(memory, 'peak_wset', None)
if peak is None:
    try:
        import resource
        peak = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        if os.name != 'darwin':
            peak *= 1024
    except ImportError:
        peak = memory.rss
if result.status != 'available':
    raise SystemExit('evaluation evidence was not available')
print(json.dumps({'seconds': elapsed, 'peak_rss_bytes': int(peak)}))
"""
    for _ in range(7):
        verification_environment = env.copy()
        verification_environment["F1A_PACKAGE_PATH"] = str(package)
        repeated = subprocess.run(
            [sys.executable, "-c", verification_code],
            capture_output=True,
            text=True,
            check=False,
            env=verification_environment,
        )
        assert repeated.returncode == 0, repeated.stdout + repeated.stderr
        verification_measurement = json.loads(repeated.stdout)
        verification_times.append(float(verification_measurement["seconds"]))
        verification_peak_rss.append(int(verification_measurement["peak_rss_bytes"]))

    enabled_hash = hashlib.sha256(
        (paired_outputs["enabled"][0] / "evaluation-predictions.parquet").read_bytes()
    ).hexdigest()
    assert enabled_artifact_hashes == [enabled_hash] * len(enabled_artifact_hashes)
    enabled_median = statistics.median(
        item["wall_seconds"] for item in paired_measurements["enabled"]
    )
    disabled_median = statistics.median(
        item["wall_seconds"] for item in paired_measurements["disabled"]
    )
    report = {
        "dataset_rows": rows,
        "heldout_rows": evidence.predictions.source_partition_rows,
        "exported_rows": evidence.predictions.rows,
        "split_assignment_bytes": assignment_path.stat().st_size,
        "export_bytes": (package / evidence.predictions.path).stat().st_size,
        "export_sha256": evidence.predictions.sha256,
        "repeat_export_sha256": enabled_artifact_hashes,
        "paired_model_sha256": paired_model_hashes,
        "paired_model_sha256_unique_count": len(set(all_model_hashes)),
        "paired_enabled_wall_median_seconds": enabled_median,
        "paired_disabled_wall_median_seconds": disabled_median,
        "paired_incremental_wall_median_seconds": enabled_median - disabled_median,
        "paired_enabled_training_median_seconds": statistics.median(
            item["training_seconds"] for item in paired_measurements["enabled"]
        ),
        "paired_disabled_training_median_seconds": statistics.median(
            item["training_seconds"] for item in paired_measurements["disabled"]
        ),
        "paired_enabled_write_median_seconds": statistics.median(
            item["write_outputs_seconds"] for item in paired_measurements["enabled"]
        ),
        "paired_disabled_write_median_seconds": statistics.median(
            item["write_outputs_seconds"] for item in paired_measurements["disabled"]
        ),
        "paired_max_training_peak_rss_bytes": max(
            item["peak_rss_bytes"]
            for values in paired_measurements.values()
            for item in values
        ),
        "verification_median_seconds": statistics.median(verification_times),
        "verification_peak_rss_bytes": max(verification_peak_rss),
        "machine": {
            "platform": os.name,
            "processor": __import__("platform").processor(),
            "logical_cpu_count": os.cpu_count(),
        },
    }
    print("F1A_20K_BENCHMARK=" + json.dumps(report, sort_keys=True))
