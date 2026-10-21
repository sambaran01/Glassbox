"""Generated-training acceptance for a deliberately underperforming model."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from tests.resource_requirements import require_generated_training_test_memory
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.provenance.evaluation import verify_evaluation_evidence
from glassbox.reporting.failure_analysis import (
    FailureAnalysisConfig,
    analyze_model_failures,
)
from glassbox.storage.local import LocalDatasetStorage


def test_failure_analysis_finds_independently_known_numeric_failure_band(
    tmp_path: Path,
) -> None:
    require_generated_training_test_memory(
        purpose="F1-B underperforming-model generated integration"
    )
    rng = np.random.default_rng(41729)
    rows = 4_000
    signal = rng.uniform(0.0, 100.0, size=rows).astype(np.float64)
    positive = ((signal >= 40.0) & (signal < 50.0)) | (signal >= 80.0)
    target = np.where(positive, "positive", "negative")
    source = tmp_path / "f1b-underperforming.parquet"
    pq.write_table(pa.table({"signal": signal, "target": target}), source)

    home = tmp_path / "glassbox-f1b-underperforming"
    environment = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "15",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
    }
    cli = CliRunner()
    ingested = cli.invoke(app, ["ingest", str(source)], env=environment)
    assert ingested.exit_code == 0, ingested.output + str(ingested.exception)
    dataset_fingerprint = json.loads(ingested.stdout)["dataset_hash"]
    plan_path = tmp_path / "f1b-underperforming-approved.yaml"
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
            "41729",
            "--training-mode",
            "auto",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "15",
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

    packages = [path.parent for path in home.rglob("package/manifest.json")]
    package = next(
        item
        for item in packages
        if json.loads((item / "metadata" / "model.json").read_text())["name"]
        == "logistic"
    )
    verified = verify_evaluation_evidence(package)
    assert verified.status == "available"
    assert verified.manifest is not None
    assert verified.manifest.estimator_class == (
        "sklearn.linear_model._logistic.LogisticRegression"
    )
    data_path = (
        LocalDatasetStorage(home).dataset_path(dataset_fingerprint) / "data.parquet"
    )
    predictions = pq.read_table(package / "metadata" / "evaluation-predictions.parquet")
    source_rows = predictions["source_row_id"].to_pylist()
    heldout_signal = np.asarray(
        pq.read_table(data_path, columns=["signal"])["signal"]
        .take(pa.array(source_rows))
        .to_numpy(),
        dtype=np.float64,
    )
    actual = predictions["actual"].to_pylist()
    predicted = predictions["predicted"].to_pylist()
    errors = np.asarray(actual) != np.asarray(predicted)

    # Independently establish the expected failure before asking the engine.
    known_band = (heldout_signal >= 40.0) & (heldout_signal < 50.0)
    assert int(known_band.sum()) >= 30
    band_error_rate = float(errors[known_band].mean())
    complement_error_rate = float(errors[~known_band].mean())
    assert band_error_rate >= 0.7
    assert band_error_rate > complement_error_rate + 0.4

    report = analyze_model_failures(
        package,
        data_path,
        FailureAnalysisConfig(
            max_numeric_bins=10,
            max_pairwise_intersections=0,
            min_cohort_rows=30,
        ),
    )
    assert report.verify_hash()
    assert report.global_metrics["error_rate"] == float(errors.mean())
    band_findings = [
        finding
        for finding in report.cohort_findings
        if finding.metric == "error_rate"
        and any(
            dimension.feature == "signal"
            and dimension.kind == "numeric_range"
            and 38.0 <= float(dimension.lower) <= 42.0
            and 48.0 <= float(dimension.upper) <= 52.0
            for dimension in finding.dimensions
        )
    ]
    assert band_findings
    dimension = next(
        item for item in band_findings[0].dimensions if item.feature == "signal"
    )
    analysis_band = (heldout_signal >= dimension.lower) & (
        heldout_signal <= dimension.upper
        if dimension.upper_inclusive
        else heldout_signal < dimension.upper
    )
    independently_counted_rate = float(errors[analysis_band].mean())
    independently_counted_complement = float(errors[~analysis_band].mean())
    assert band_error_rate == 1.0
    assert complement_error_rate < 0.05
    assert independently_counted_rate == band_findings[0].performance
    assert independently_counted_complement == band_findings[0].complement_performance
    assert band_findings[0].performance >= 0.8
    assert band_findings[0].complement_performance < 0.05
    assert band_findings[0].minimum_support_met
    assert all(
        example.evaluation_row_id in predictions["evaluation_row_id"].to_pylist()
        for example in report.representative_failures
    )
