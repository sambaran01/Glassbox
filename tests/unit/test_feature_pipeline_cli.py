"""Explicit partition-only CLI execution coverage."""

import json
from pathlib import Path

import pandas as pd
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.core.budget import ResourceBudget
from glassbox.features import FeaturePipeline, TransformOperation, TransformSpec


def test_transform_cli_fits_train_and_exports_heldout_partitions(
    tmp_path: Path,
) -> None:
    train = tmp_path / "train.parquet"
    validation = tmp_path / "validation.parquet"
    output = tmp_path / "transformed"
    spec = tmp_path / "spec.json"
    pd.DataFrame({"amount": [1.0, 2.0, 3.0]}).to_parquet(train, index=False)
    pd.DataFrame({"amount": [1000.0]}).to_parquet(validation, index=False)
    spec.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "operations": [
                    {
                        "operation_id": "scale_amount",
                        "type": "standard_scale",
                        "sources": ["amount"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    result = CliRunner().invoke(
        app,
        [
            "features",
            "transform",
            "--spec",
            str(spec),
            "--train",
            str(train),
            "--validation",
            str(validation),
            "--output",
            str(output),
        ],
        env={"GLASSBOX_HOME": str(tmp_path / "home"), "GLASSBOX_THREADS": "1"},
    )
    assert result.exit_code == 0, result.output
    assert (output / "train.parquet").is_file()
    assert (output / "validation.parquet").is_file()
    state = json.loads((output / "fitted_state.json").read_text(encoding="utf-8"))
    assert state["lineage"][0]["output_name"] == "amount__standard_scale"
    transformed_validation = pd.read_parquet(output / "validation.parquet")
    assert transformed_validation.iloc[0, 0] > 500


def test_select_cli_uses_only_explicit_training_partition_and_records_ledger(
    tmp_path: Path,
) -> None:
    train_path = tmp_path / "selection-train.parquet"
    state_path = tmp_path / "fitted-state.json"
    config_path = tmp_path / "selection-config.json"
    output_path = tmp_path / "selection.json"
    dataset_fingerprint = "a" * 64
    frame = pd.DataFrame(
        {
            "signal": [float(index) for index in range(80)],
            "constant": [1.0] * 80,
            "label": ["loss" if index < 40 else "paid" for index in range(80)],
        }
    )
    frame.to_parquet(train_path, index=False)
    pipeline = FeaturePipeline(
        TransformSpec(
            target="label",
            dataset_fingerprint=dataset_fingerprint,
            split_identity="partition-train-identity",
            operations=[
                TransformOperation(
                    operation_id="signal_identity",
                    type="signed_log1p",
                    sources=["signal"],
                ),
                TransformOperation(
                    operation_id="constant_identity",
                    type="signed_log1p",
                    sources=["constant"],
                ),
            ],
        ),
        resource_budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=2),
    ).fit(frame.drop(columns="label"))
    state_path.write_text(
        json.dumps(pipeline.state_document(), sort_keys=True), encoding="utf-8"
    )
    config_path.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    result = CliRunner().invoke(
        app,
        [
            "features",
            "select",
            "--train",
            str(train_path),
            "--state",
            str(state_path),
            "--config",
            str(config_path),
            "--target",
            "label",
            "--dataset-fingerprint",
            dataset_fingerprint,
            "--partition-identity",
            "partition-train-identity",
            "--problem-type",
            "binary_classification",
            "--output",
            str(output_path),
        ],
        env={"GLASSBOX_HOME": str(tmp_path / "home"), "GLASSBOX_THREADS": "1"},
    )
    assert result.exit_code == 0, result.output
    artifact = json.loads(output_path.read_text(encoding="utf-8"))
    assert artifact["rows_evaluated"] == 80
    assert artifact["dataset_fingerprint"] == dataset_fingerprint
    assert artifact["partition_identity"] == "partition-train-identity"
    assert artifact["ledger_run_id"]
