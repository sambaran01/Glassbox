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
