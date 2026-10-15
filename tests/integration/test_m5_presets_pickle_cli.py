"""Public preset, generated execution, export and replay workflows."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.plans import load_plan

PREDICTION_RTOL = 1e-6
PREDICTION_ATOL = 1e-6


def _invoke(runner: CliRunner, args: list[str], env: dict[str, str]) -> str:
    result = runner.invoke(app, args, env=env)
    assert result.exit_code == 0, result.output + str(result.exception)
    return result.stdout


def _run_plan(
    runner: CliRunner, plan_file: Path, env: dict[str, str], home: Path
) -> Path:
    packages_before = set((home / "experiments").glob("EXP-*/package"))
    _invoke(runner, ["plan-validate", str(plan_file)], env)
    _invoke(runner, ["plan-approve", str(plan_file)], env)
    _invoke(runner, ["run", "--plan", str(plan_file), "--yes"], env)
    packages_after = set((home / "experiments").glob("EXP-*/package"))
    published = packages_after - packages_before
    assert len(published) == 1, "generated run did not publish exactly one package"
    return published.pop()


def _export_and_compare(
    runner: CliRunner,
    package: Path,
    raw_input: Path,
    output_root: Path,
    env: dict[str, str],
) -> None:
    predictions = output_root / f"{package.parent.name}-package-predictions.csv"
    _invoke(
        runner,
        [
            "predict",
            str(package),
            "--input",
            str(raw_input),
            "--output",
            str(predictions),
        ],
        env,
    )
    exported_path = output_root / f"{package.parent.name}.pkl"
    _invoke(
        runner,
        ["export-pkl", str(package), "--output", str(exported_path)],
        env,
    )
    report = json.loads(_invoke(runner, ["verify-pkl", str(exported_path)], env))
    assert report["status"] == "integrity_verified"
    # Demonstrate that trusted loading needs neither the source package nor
    # the experiment home where its model and training data were registered.
    shutil.rmtree(package)
    code = (
        "import json,pickle,sys,pandas as pd; "
        "model=pickle.load(open(sys.argv[1],'rb')); "
        "frame=pd.read_csv(sys.argv[2]); "
        "prediction=model.predict(frame).tolist(); "
        "probabilities=(model.predict_proba(frame).tolist() "
        "if hasattr(model.estimator,'predict_proba') else None); "
        "print(json.dumps({'prediction':prediction,'probabilities':probabilities,"
        "'threshold':model.threshold}))"
    )
    isolated_env = {
        **os.environ,
        "GLASSBOX_HOME": str(output_root / "empty-home"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    isolated = subprocess.run(
        [sys.executable, "-B", "-c", code, str(exported_path), str(raw_input)],
        cwd=output_root,
        env=isolated_env,
        capture_output=True,
        text=True,
        check=True,
    )
    export_result = json.loads(isolated.stdout.strip())
    exported_predictions = np.asarray(export_result["prediction"])
    expected_frame = pd.read_csv(predictions)
    expected = expected_frame["prediction"].to_numpy()
    if np.issubdtype(exported_predictions.dtype, np.number):
        np.testing.assert_allclose(
            exported_predictions,
            expected,
            rtol=PREDICTION_RTOL,
            atol=PREDICTION_ATOL,
        )
    else:
        disagreements = exported_predictions != expected
        if np.any(disagreements):
            probabilities = np.asarray(export_result["probabilities"])
            threshold = export_result["threshold"]
            assert threshold is not None
            positive_column = next(
                index
                for index, name in enumerate(expected_frame.columns)
                if name == "probability_yes"
            )
            positive_scores = probabilities[:, positive_column - 1]
            reference_scores = expected_frame["probability_yes"].to_numpy()
            np.testing.assert_allclose(
                positive_scores,
                reference_scores,
                rtol=PREDICTION_RTOL,
                atol=PREDICTION_ATOL,
            )
            assert np.all(
                np.abs(reference_scores[disagreements] - threshold) <= PREDICTION_ATOL
            )
        probability_columns = [
            name for name in expected_frame.columns if name.startswith("probability_")
        ]
        if probability_columns:
            exported_probabilities = np.asarray(export_result["probabilities"])
            for index, column in enumerate(probability_columns):
                np.testing.assert_allclose(
                    exported_probabilities[:, index],
                    expected_frame[column].to_numpy(),
                    rtol=PREDICTION_RTOL,
                    atol=PREDICTION_ATOL,
                )


@pytest.mark.slow
def test_public_experiment_preset_and_pickle_workflows(tmp_path: Path) -> None:
    seed = 512
    rng = np.random.default_rng(seed)
    count = 720
    x1 = rng.normal(size=count)
    x2 = rng.normal(size=count)
    classification = np.where(x1 + 0.5 * x2 > 0, "yes", "no")
    regression = 2.0 * x1 - 0.75 * x2 + rng.normal(scale=0.2, size=count)
    x1[::71] = np.nan
    source = tmp_path / "preset-export-fixture.parquet"
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame(
                {
                    "x1": x1,
                    "x2": x2,
                    "classification": classification,
                    "regression": regression,
                },
            ),
            preserve_index=False,
        ),
        source,
    )
    home = tmp_path / "home"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "10",
    }
    runner = CliRunner()
    listed = json.loads(_invoke(runner, ["presets", "list", "--format", "json"], env))
    assert any(
        item["preset_id"] == "quick" and item["kind"] == "eda" for item in listed
    )
    assert any(
        item["preset_id"] == "ooc-sgd-regression" and item["kind"] == "experiment"
        for item in listed
    )
    registered = json.loads(_invoke(runner, ["ingest", str(source)], env))
    dataset_id = registered["dataset_hash"][:12]
    classification_input = tmp_path / "classification-input.csv"
    pd.DataFrame({"x1": x1, "x2": x2, "regression": regression}).to_csv(
        classification_input, index=False
    )
    regression_input = tmp_path / "regression-input.csv"
    pd.DataFrame({"x1": x1, "x2": x2, "classification": classification}).to_csv(
        regression_input, index=False
    )

    # Workflow A: classification preset with explicit resource overrides.
    classification_plan = tmp_path / "classification.yaml"
    _invoke(
        runner,
        [
            "plan",
            dataset_id,
            "--target",
            "classification",
            "--preset",
            "fast-classification",
            "--memory-gb",
            "2",
            "--threads",
            "1",
            "--output-yaml",
            str(classification_plan),
        ],
        env,
    )
    plan = load_plan(classification_plan)
    provenance = plan.configurations["logistic"].preset_provenance
    assert provenance is not None
    assert provenance["preset_id"] == "fast-classification"
    assert provenance["explicit_overrides"] == {
        "resources.memory_gb": 2.0,
        "resources.threads": 1,
    }
    assert any(
        decision.action == "resolved experiment preset" for decision in plan.decisions
    )
    classification_package = _run_plan(runner, classification_plan, env, home)
    assert (classification_package / "source" / "training.py").is_file()
    package_report = _invoke(runner, ["verify", str(classification_package)], env)
    assert package_report.startswith("Verification passed")

    # Workflow B: regression preset, generated training, pickle inference.
    regression_plan = tmp_path / "regression.yaml"
    _invoke(
        runner,
        [
            "plan",
            dataset_id,
            "--target",
            "regression",
            "--preset",
            "fast-regression",
            "--output-yaml",
            str(regression_plan),
        ],
        env,
    )
    regression_package = _run_plan(runner, regression_plan, env, home)
    _export_and_compare(runner, regression_package, regression_input, tmp_path, env)

    # Workflow C: generated OOC SGD, frozen incremental preprocessing export.
    ooc_plan = tmp_path / "ooc-sgd.yaml"
    _invoke(
        runner,
        [
            "plan",
            dataset_id,
            "--target",
            "classification",
            "--preset",
            "ooc-sgd-classification",
            "--output-yaml",
            str(ooc_plan),
        ],
        env,
    )
    out_of_core_package = _run_plan(runner, ooc_plan, env, home)
    ooc_config = json.loads(
        (out_of_core_package / "config" / "config.json").read_text(encoding="utf-8")
    )
    assert ooc_config["training_mode"] == "OUT_OF_CORE"
    assert (
        out_of_core_package / "metadata" / "incremental-preprocessing.json"
    ).is_file()
    assert (out_of_core_package / "manifest.json").is_file()
    _export_and_compare(
        runner, out_of_core_package, classification_input, tmp_path, env
    )
