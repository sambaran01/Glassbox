"""Cross-experiment comparison of genuinely generated model evidence."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from tests.resource_requirements import require_generated_training_test_memory
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.provenance.evaluation import verify_evaluation_evidence
from glassbox.reporting.model_comparison import compare_verified_models


@pytest.mark.parametrize(
    "task", ["binary_classification", "multiclass_classification", "regression"]
)
def test_comparison_uses_distinct_generated_models_and_exact_pairs(
    tmp_path: Path, task: str
) -> None:
    require_generated_training_test_memory(
        purpose=f"F1-D generated {task} model comparison integration"
    )
    rng = np.random.default_rng(204811)
    rows = 480
    values = rng.normal(size=(rows, 4)).astype(np.float32)
    noise = rng.normal(scale=0.2, size=rows)
    signal = values[:, 0] * values[:, 1] + 0.35 * values[:, 2] + noise
    if task == "binary_classification":
        target = np.where(signal > 0, "yes", "no")
    elif task == "multiclass_classification":
        signal = values[:, 0] + 0.6 * values[:, 1] + noise
        target = np.where(
            signal < -0.45,
            "class_a",
            np.where(signal > 0.45, "class_c", "class_b"),
        )
    else:
        target = (
            4.0 * values[:, 0]
            - 1.7 * values[:, 1]
            + 2.5 * values[:, 2] * values[:, 3]
            + noise
        )
    source = tmp_path / f"{task}.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame(
                {
                    "feature_a": values[:, 0],
                    "feature_b": values[:, 1],
                    "feature_c": values[:, 2],
                    "feature_d": values[:, 3],
                    "target": target,
                }
            ),
            preserve_index=False,
        ),
        source,
    )
    home = tmp_path / "home"
    environment = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "10",
    }
    cli = CliRunner()
    ingested = cli.invoke(app, ["ingest", str(source)], env=environment)
    assert ingested.exit_code == 0, ingested.output + str(ingested.exception)
    fingerprint = json.loads(ingested.stdout)["dataset_hash"]

    packages: dict[str, Path] = {}
    for name, family in (("logistic", "linear"), ("random_forest", "gbdt")):
        plan_path = tmp_path / f"{name}.yaml"
        planned = cli.invoke(
            app,
            [
                "plan",
                fingerprint[:12],
                "--target",
                "target",
                "--model",
                name,
                "--family",
                family,
                "--seed",
                "8162",
                "--training-mode",
                "in_memory",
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
        executed = cli.invoke(
            app, ["run", "--plan", str(plan_path), "--yes"], env=environment
        )
        assert executed.exit_code == 0, executed.output + str(executed.exception)
        matches = [
            path.parent
            for path in home.rglob("package/manifest.json")
            if json.loads(
                (path.parent / "metadata" / "model.json").read_text(encoding="utf-8")
            )["name"]
            == name
        ]
        assert len(matches) == 1
        packages[name] = matches[0]

    baseline = verify_evaluation_evidence(packages["logistic"])
    candidate = verify_evaluation_evidence(packages["random_forest"])
    assert baseline.status == candidate.status == "available"
    assert baseline.manifest is not None and candidate.manifest is not None
    assert baseline.manifest.experiment_id != candidate.manifest.experiment_id
    assert baseline.manifest.model_sha256 != candidate.manifest.model_sha256
    assert baseline.manifest.predictions is not None
    assert candidate.manifest.predictions is not None
    assert baseline.manifest.predictions.sha256 != candidate.manifest.predictions.sha256

    dataset = home / "datasets" / fingerprint / "data.parquet"
    report = compare_verified_models(
        packages["logistic"],
        packages["random_forest"],
        dataset,
        dataset,
        row_index_path=tmp_path / "paired-rows.jsonl",
    )
    assert report.compatibility.outcome == "compatible_paired"
    assert report.compatibility.aligned_rows == 96
    assert report.baseline.experiment_id != report.candidate.experiment_id
    assert report.verify_hash()
    assert report.alignment_sha256
