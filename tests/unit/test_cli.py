import json
from pathlib import Path

from benchmarks.generate import generate
from typer.testing import CliRunner

from glassbox.cli.main import _format_null_share, _ingest_budget, app
from glassbox.core.settings import Settings


def test_ingest_budget_uses_configured_limits() -> None:
    budget = _ingest_budget(Settings(memory_gb=2.5, threads=2, time_minutes=12))
    assert budget.memory_gb == 2.5
    assert budget.threads == 2
    assert budget.time_minutes == 12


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
        env={
            "GLASSBOX_HOME": str(tmp_path / "home"),
            "GLASSBOX_MEMORY_GB": "3",
            "GLASSBOX_THREADS": "1",
        },
    )
    assert result.exit_code == 0, result.stdout + str(result.exception)
    assert '"rows": 300' in result.stdout
    assert "column_classification" not in result.stdout


def test_profile_text_reports_target_nulls_and_tiny_null_share(tmp_path: Path) -> None:
    dataset = tmp_path / "tiny.parquet"
    generate(rows=300, cols=10, out=dataset, chunk_rows=100)
    result = CliRunner().invoke(
        app,
        ["profile", str(dataset), "--target", "churn", "--limit", "1"],
        env={
            "GLASSBOX_HOME": str(tmp_path / "home"),
            "GLASSBOX_MEMORY_GB": "3",
            "GLASSBOX_THREADS": "1",
        },
    )
    assert result.exit_code == 0, result.stdout + str(result.exception)
    assert "Target churn: null_count=0, null_pct=0.0%" in result.stdout
    assert _format_null_share(0.0004) == "<0.1%"


def test_plan_command_prints_json_for_both_families(tmp_path: Path) -> None:
    dataset = tmp_path / "tiny.parquet"
    generate(rows=500, cols=12, out=dataset, chunk_rows=100)
    env = {"GLASSBOX_HOME": str(tmp_path / "home"), "GLASSBOX_THREADS": "1"}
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
                "--exclude-pattern",
                "merchant_*",
                "--format",
                "json",
            ],
            env=env,
        )
        assert result.exit_code == 0, result.stdout + str(result.exception)
        assert '"binary_classification"' in result.stdout
        assert f'"model_family": "{family}"' in result.stdout
        document = json.loads(result.stdout)
        assert "merchant_id" in document["preprocessing"]["included_columns"]


def test_run_and_predict_cli_error_paths(tmp_path: Path) -> None:
    env = {"GLASSBOX_HOME": str(tmp_path / "home"), "GLASSBOX_THREADS": "1"}
    run_result = CliRunner().invoke(
        app, ["run", "invalid", "--target", "y", "--yes"], env=env
    )
    assert run_result.exit_code == 1
    assert "hexadecimal" in run_result.output
    predict_result = CliRunner().invoke(
        app,
        [
            "predict",
            str(tmp_path / "missing-package"),
            "--input",
            str(tmp_path / "input.parquet"),
            "--output",
            str(tmp_path / "out.parquet"),
        ],
        env=env,
    )
    assert predict_result.exit_code == 2
    assert "predict.py" in predict_result.output


def test_run_cli_executes_generated_dummy(tmp_path: Path) -> None:
    dataset = tmp_path / "tiny-run.parquet"
    generate(rows=500, cols=12, out=dataset, chunk_rows=100)
    result = CliRunner().invoke(
        app,
        [
            "run",
            str(dataset),
            "--target",
            "churn",
            "--models",
            "dummy",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--time-minutes",
            "5",
            "--yes",
        ],
        env={"GLASSBOX_HOME": str(tmp_path / "home")},
    )
    assert result.exit_code == 0, result.output + str(result.exception)
    assert "Selected: dummy" in result.output
    assert "Leakage screening is available separately" in result.output


def test_eda_command_emits_complete_json_bundle(tmp_path: Path) -> None:
    dataset = tmp_path / "tiny-eda.parquet"
    generate(rows=500, cols=12, out=dataset, chunk_rows=100)
    env = {
        "GLASSBOX_HOME": str(tmp_path / "home"),
        "GLASSBOX_MEMORY_GB": "3",
        "GLASSBOX_THREADS": "1",
    }
    ingest_result = CliRunner().invoke(app, ["ingest", str(dataset)], env=env)
    assert ingest_result.exit_code == 0, ingest_result.output
    dataset_hash = json.loads(ingest_result.stdout)["dataset_hash"]
    result = CliRunner().invoke(
        app,
        ["eda", dataset_hash[:8], "--target", "churn", "--format", "json"],
        env=env,
    )
    assert result.exit_code == 0, result.output + str(result.exception)
    bundle = json.loads(result.stdout)
    assert [item["analyzer"] for item in bundle["results"]] == [
        "numerical",
        "categorical",
    ]


def test_eda_can_select_all_advanced_and_individual_analyzers(tmp_path: Path) -> None:
    dataset = tmp_path / "advanced-eda.parquet"
    generate(rows=300, cols=10, out=dataset, chunk_rows=100)
    env = {
        "GLASSBOX_HOME": str(tmp_path / "home"),
        "GLASSBOX_MEMORY_GB": "3",
        "GLASSBOX_THREADS": "1",
    }
    ingested = CliRunner().invoke(app, ["ingest", str(dataset)], env=env)
    assert ingested.exit_code == 0, ingested.output
    prefix = json.loads(ingested.stdout)["dataset_hash"][:8]

    selected = CliRunner().invoke(
        app,
        [
            "eda",
            prefix,
            "--target",
            "churn",
            "--analyzers",
            "datetime,target,quality,correlation",
            "--sentinels-json",
            '{"normal_01":[0.0]}',
            "--format",
            "json",
        ],
        env=env,
    )
    assert selected.exit_code == 0, selected.output + str(selected.exception)
    bundle = json.loads(selected.stdout)
    assert [item["analyzer"] for item in bundle["results"]] == [
        "datetime",
        "target",
        "quality",
        "correlation",
    ]
    quality = next(item for item in bundle["results"] if item["analyzer"] == "quality")
    assert quality["columns"]["normal_01"]["sentinel_counts_sample"] == [
        {"value": 0.0, "count": 0}
    ]
    target = next(item for item in bundle["results"] if item["analyzer"] == "target")
    assert target["columns"]["churn"]["task"] == "binary_classification"

    no_target = CliRunner().invoke(
        app,
        ["eda", prefix, "--analyzers", "target", "--format", "json"],
        env=env,
    )
    assert no_target.exit_code == 0, no_target.output + str(no_target.exception)
    target_result = json.loads(no_target.stdout)["results"][0]
    assert target_result["status"] == "SKIPPED"
    assert "requires --target" in target_result["failure_reason"]
