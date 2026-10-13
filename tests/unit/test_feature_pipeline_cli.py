"""Explicit partition-only CLI execution coverage."""

import json
from pathlib import Path

import pandas as pd
from typer.testing import CliRunner

from glassbox.cli.main import app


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
        env={"GLASSBOX_HOME": str(tmp_path / "home")},
    )
    assert result.exit_code == 0, result.output
    assert (output / "train.parquet").is_file()
    assert (output / "validation.parquet").is_file()
    state = json.loads((output / "fitted_state.json").read_text(encoding="utf-8"))
    assert state["lineage"][0]["output_name"] == "amount__standard_scale"
    transformed_validation = pd.read_parquet(output / "validation.parquet")
    assert transformed_validation.iloc[0, 0] > 500
