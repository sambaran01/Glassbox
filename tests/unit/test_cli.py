import json
from pathlib import Path

from benchmarks.generate import generate
from typer.testing import CliRunner

from glassbox.cli.main import app


def test_version_command() -> None:
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == "0.0.1"


def test_profile_command_ingests_and_profiles_file(tmp_path: Path) -> None:
    dataset = tmp_path / "tiny.parquet"
    generate(rows=300, cols=10, out=dataset, chunk_rows=100)
    result = CliRunner().invoke(
        app,
        ["profile", str(dataset), "--target", "churn", "--format", "json"],
        env={"GLASSBOX_HOME": str(tmp_path / "home")},
    )
    assert result.exit_code == 0, result.stdout + str(result.exception)
    assert '"rows": 300' in result.stdout
    assert "column_classification" not in result.stdout


def test_plan_command_prints_json_for_both_families(tmp_path: Path) -> None:
    dataset = tmp_path / "tiny.parquet"
    generate(rows=500, cols=12, out=dataset, chunk_rows=100)
    env = {"GLASSBOX_HOME": str(tmp_path / "home")}
    ingest_result = CliRunner().invoke(app, ["ingest", str(dataset)], env=env)
    assert ingest_result.exit_code == 0, ingest_result.stdout + str(
        ingest_result.exception
    )
    dataset_hash = json.loads(ingest_result.stdout)["dataset_hash"]
    for family in ("linear", "gbdt"):
        result = CliRunner().invoke(
            app,
            [
                "plan",
                dataset_hash[:8],
                "--target",
                "churn",
                "--family",
                family,
                "--memory-gb",
                "2",
                "--threads",
                "2",
                "--time-minutes",
                "5",
                "--exclude",
                "normal_01",
                "--include",
                "merchant_id",
                "--format",
                "json",
            ],
            env=env,
        )
        assert result.exit_code == 0, result.stdout + str(result.exception)
        assert '"binary_classification"' in result.stdout
        assert f'"model_family": "{family}"' in result.stdout
