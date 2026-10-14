"""Slow, full-path validation that production training is generated and isolated."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pyarrow as pa
import pyarrow.csv as arrow_csv
import pyarrow.parquet as pq
import pytest
from benchmarks.generate import generate
from sklearn.metrics import average_precision_score

from glassbox.artifacts.package import verify_manifest
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import FailureReason
from glassbox.core.settings import Settings
from glassbox.experiments.run_experiment import run_experiment
from glassbox.modeling.search import SearchSpec
from glassbox.modeling.split import SplitSpec, split_indices
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.register import register_ingested_dataset
from glassbox.orchestration.runner import RunnerFailure, RunnerResult, run_subprocess


def _refresh_package_manifest_entry(package: Path, relative_path: str) -> None:
    """Keep intentional package-fixture edits internally integrity-consistent."""
    manifest_path = package / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    target = package / relative_path
    content = target.read_bytes()
    manifest["files"][relative_path] = {
        "size_bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")


@pytest.mark.slow
def test_generated_run_compares_models_packages_and_predicts(tmp_path: Path) -> None:
    source = tmp_path / "generated.parquet"
    generate(rows=20_000, cols=50, out=source, chunk_rows=10_000)
    settings = Settings(home=tmp_path / "home")
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=15)
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        result = run_experiment(
            source,
            target="churn",
            metadata=metadata,
            settings=settings,
            budget=budget,
            runner=run_subprocess,
            register=lambda store, report, uri: register_ingested_dataset(
                store, report, storage_uri=uri
            ),
            excludes=["refund_status", "post_event_date"],
            seed=42,
        )
        assert result["winner"] != "dummy"
        logistic_result = next(
            row for row in result["runs"] if row["model"] == "logistic"
        )
        assert logistic_result["validation_metrics"]["average_precision"] >= 0.315
        assert logistic_result["converged"] is True
        package = Path(result["package_path"])
        assert verify_manifest(package) == []
        assert result["test_metrics"]
        assert len(metadata.list_experiments()) == 1
        assert len(metadata.list_runs(result["experiment_id"])) == 3
        lightgbm_script = (
            settings.home
            / "experiments"
            / result["experiment_id"]
            / "runs"
            / "lightgbm"
            / "training.py"
        ).read_text(encoding="utf-8")
        assert "eval_X=valid_matrix" in lightgbm_script
        assert "eval_y=y_valid" in lightgbm_script
        assert "eval_set=" not in lightgbm_script
        lightgbm_result = next(
            row for row in result["runs"] if row["model"] == "lightgbm"
        )
        assert not any(
            "deprecated" in warning.lower() for warning in lightgbm_result["warnings"]
        )
        dummy_result = next(row for row in result["runs"] if row["model"] == "dummy")
        dummy_run = (
            settings.home / "experiments" / result["experiment_id"] / "runs" / "dummy"
        )
        dummy_features = json.loads(
            (dummy_run / "output" / "features.json").read_text(encoding="utf-8")
        )
        assert dummy_features == {
            "input": [],
            "output": [],
            "reason": "Dummy estimator ignores predictor feature values",
        }
        dummy_config = json.loads(
            (dummy_run / "config.json").read_text(encoding="utf-8")
        )
        assert dummy_config["preprocessing"]["included_columns"] == []
        assert dummy_config["preprocessing"]["feature_use_reason"] == (
            "Dummy estimator ignores predictor feature values"
        )
        dummy_seconds = json.loads(
            (dummy_run / "output" / "run_info.json").read_text(encoding="utf-8")
        )["seconds"]
        assert dummy_seconds["load"] < 15
        assert dummy_seconds["fit_preprocessor"] < 0.01
        assert (
            json.loads(
                (dummy_run / "output" / "run_info.json").read_text(encoding="utf-8")
            )["hash_check"]
            == "skipped_by_runner"
        )
        dummy_run_info = json.loads(
            (dummy_run / "output" / "run_info.json").read_text(encoding="utf-8")
        )
        assert dummy_run_info["hash_verified_by_runner"] is True
        assert len(dummy_run_info["partition_identity"]) == 64
        assert dummy_run_info["partition_rows"]["omitted"] == 0
        logistic_run_info = json.loads(
            (
                settings.home
                / "experiments"
                / result["experiment_id"]
                / "runs"
                / "logistic"
                / "output"
                / "run_info.json"
            ).read_text(encoding="utf-8")
        )
        assert logistic_run_info["hash_check"] == "skipped_by_runner"
        assert logistic_run_info["hash_verified_by_runner"] is True
        labels = pq.read_table(source, columns=["churn"])["churn"].to_numpy()
        _train, valid, _test, _fallback = split_indices(
            labels,
            len(labels),
            42,
            "stratified",
            (0.6, 0.2, 0.2),
            10,
        )
        in_package_ap = average_precision_score(
            labels[valid],
            np.full(len(valid), float(np.mean(labels[valid]))),
        )
        assert dummy_result["validation_metrics"]["average_precision"] == pytest.approx(
            in_package_ap
        )

        def fail_logistic(command: list[str], **kwargs: object) -> RunnerResult:
            script = next(
                (Path(part) for part in command if part.endswith("training.py")),
                Path("missing"),
            )
            if script.parent.name == "logistic":
                empty = RunnerResult(1, 0.01, 100.0, "", "injected failure", ())
                raise RunnerFailure(
                    FailureReason.TRAINER_ERROR, "injected trainer failure", empty
                )
            return run_subprocess(command, **kwargs)  # type: ignore[arg-type]

        failed_model_result = run_experiment(
            result["dataset_hash"],
            target="churn",
            metadata=metadata,
            settings=settings,
            budget=budget,
            runner=fail_logistic,
            register=lambda store, report, uri: register_ingested_dataset(
                store, report, storage_uri=uri
            ),
            models=["dummy", "logistic"],
            excludes=["refund_status", "post_event_date"],
            seed=42,
        )
        assert failed_model_result["winner"] == "dummy"
        dummy_package = Path(failed_model_result["package_path"])
        assert (dummy_package / "manifest.json").is_file()
        assert (
            next(
                row for row in failed_model_result["runs"] if row["model"] == "logistic"
            )["status"]
            == "failed"
        )

    csv_input = tmp_path / "prediction.csv"
    arrow_csv.write_csv(pq.read_table(source), csv_input)
    prediction = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(csv_input),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(tmp_path / "predictions.parquet"),
            "--chunk-rows",
            "2000",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert prediction.returncode == 0, prediction.stderr
    predictions = pq.read_table(tmp_path / "predictions.parquet")
    assert predictions.num_rows == 20_000
    assert {"prediction", "score"}.issubset(predictions.column_names)
    assert (
        json.loads((package / "manifest.json").read_text())["manifest_schema_version"]
        == 1
    )
    dummy_prediction = subprocess.run(
        [
            sys.executable,
            str(dummy_package / "source" / "predict.py"),
            "--input",
            str(csv_input),
            "--model",
            str(dummy_package / "model" / "model.joblib"),
            "--output",
            str(tmp_path / "dummy_predictions.parquet"),
            "--chunk-rows",
            "2000",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dummy_prediction.returncode == 0, dummy_prediction.stderr
    assert "requires no input features" in dummy_prediction.stdout
    assert pq.read_table(tmp_path / "dummy_predictions.parquet").num_rows == 20_000

    threshold_package = tmp_path / "threshold_dummy_package"
    shutil.copytree(dummy_package, threshold_package)
    threshold_config_path = threshold_package / "config" / "config.json"
    threshold_config = json.loads(threshold_config_path.read_text(encoding="utf-8"))
    raw_code = int(
        joblib.load(threshold_package / "model" / "model.joblib").predict(
            np.zeros((1, 1), dtype=np.float32)
        )[0]
    )
    raw_label = threshold_config["problem"]["classes"][raw_code]
    positive = threshold_config["problem"]["positive_class"]
    threshold_config["validation_threshold"] = 0.0 if raw_label != positive else 1.01
    threshold_config_path.write_text(json.dumps(threshold_config), encoding="utf-8")
    _refresh_package_manifest_entry(threshold_package, "config/config.json")
    threshold_output = tmp_path / "threshold_dummy_predictions.parquet"
    threshold_prediction = subprocess.run(
        [
            sys.executable,
            str(threshold_package / "source" / "predict.py"),
            "--input",
            str(csv_input),
            "--model",
            str(threshold_package / "model" / "model.joblib"),
            "--output",
            str(threshold_output),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert threshold_prediction.returncode == 0, threshold_prediction.stderr
    output_labels = set(pq.read_table(threshold_output)["prediction"].to_pylist())
    assert output_labels == {
        positive
        if raw_label != positive
        else next(
            label
            for label in threshold_config["problem"]["classes"]
            if label != positive
        )
    }


@pytest.mark.slow
def test_generated_dummy_training_stage_is_cheap_on_two_million_rows(
    tmp_path: Path,
) -> None:
    source = tmp_path / "two_million.parquet"
    generate(rows=2_000_000, cols=50, out=source, chunk_rows=100_000)
    settings = Settings(home=tmp_path / "home")
    budget = ResourceBudget(memory_gb=2, threads=2, time_minutes=30)
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        result = run_experiment(
            source,
            target="churn",
            metadata=metadata,
            settings=settings,
            budget=budget,
            runner=run_subprocess,
            register=lambda store, report, uri: register_ingested_dataset(
                store, report, storage_uri=uri
            ),
            models=["dummy"],
            excludes=["refund_status", "post_event_date"],
            seed=42,
        )
    assert result["timings"]["training_dummy"] < 15


@pytest.mark.slow
def test_successive_halving_runs_generated_rounds_and_logs_promotions(
    tmp_path: Path,
) -> None:
    source = generate(rows=3_000, cols=50, out=tmp_path / "halving.parquet")
    table = pq.read_table(source)
    numeric_labels = table["churn"].to_numpy()
    string_labels = pa.array(
        ["Charged Off" if value else "Fully Paid" for value in numeric_labels]
    )
    table = table.set_column(table.column_names.index("churn"), "churn", string_labels)
    pq.write_table(table, source)
    settings = Settings(home=tmp_path / "halving-home")
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=10)
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        result = run_experiment(
            source,
            target="churn",
            metadata=metadata,
            settings=settings,
            budget=budget,
            runner=run_subprocess,
            register=lambda store, report, uri: register_ingested_dataset(
                store, report, storage_uri=uri
            ),
            models=["dummy", "logistic"],
            search_spec=SearchSpec(
                strategy="successive_halving",
                initial_fraction=0.5,
                reduction_factor=2,
                max_rounds=2,
                max_candidates=2,
                bootstrap_repetitions=10,
                seed=29,
            ),
            seed=29,
        )
        assert result["search"]["strategy"] == "successive_halving"
        assert result["winner"] in {"dummy", "logistic"}
        assert result["test_metrics"]
        search_runs = metadata.list_runs(result["experiment_id"])
        assert len(search_runs) == 4
        assert {row["rung"] for row in search_runs} == {0, 1}
        entries = metadata.ledger_store_for(result["run_id"]).list_for_run(
            result["run_id"]
        )
        search_decisions = [
            entry.decision for entry in entries if entry.stage == "model_search"
        ]
        assert "eligible=task_and_resources" in search_decisions
        assert any(decision.startswith("promoted=") for decision in search_decisions)
        assert "selected=validation_rank" in search_decisions

    package = Path(result["package_path"])
    assert verify_manifest(package) == []
    assert (package / "source" / "search.py").is_file()
    assert (package / "source" / "search-plan.json").is_file()
    assert "python source/search.py --data PATH" in (package / "README.md").read_text(
        encoding="utf-8"
    )
    original_results_path = (
        settings.home
        / "experiments"
        / result["experiment_id"]
        / "search_output"
        / "search-results.json"
    )
    original_search = json.loads(original_results_path.read_text(encoding="utf-8"))
    replay_output = tmp_path / "isolated-search-replay"
    replay_started = time.perf_counter()
    replay_process = run_subprocess(
        [
            sys.executable,
            "-B",
            str(package / "source" / "search.py"),
            "--data",
            str(source),
            "--out",
            str(replay_output),
            "--memory-gb",
            "2",
            "--time-minutes",
            "10",
            "--threads",
            "1",
        ],
        cwd=package / "source",
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=600,
        budget=budget,
    )
    replay_wall_seconds = time.perf_counter() - replay_started
    replay_search = json.loads(
        (replay_output / "search-results.json").read_text(encoding="utf-8")
    )

    def decision_signature(search: dict[str, object]) -> list[dict[str, object]]:
        rounds = search["rounds"]
        assert isinstance(rounds, list)
        return [
            {
                "round": item["round"],
                "training_fraction": item["training_fraction"],
                "promoted": item["promoted"],
                "decisions": item["decisions"],
                "candidates": {
                    name: {
                        "status": outcome["status"],
                        "validation_metrics": outcome.get("validation_metrics"),
                        "training_subset_identity": outcome.get("run_info", {}).get(
                            "training_subset_identity"
                        ),
                    }
                    for name, outcome in item["candidates"].items()
                },
            }
            for item in rounds
        ]

    assert replay_process.exit_code == 0
    assert replay_search["status"] == original_search["status"] == "succeeded"
    assert replay_search["candidate_order"] == original_search["candidate_order"]
    assert (
        replay_search["candidate_eligibility"]
        == original_search["candidate_eligibility"]
    )
    assert all(
        outcome["run_info"]["hash_check"] == "skipped_by_runner"
        and outcome["run_info"]["hash_verified_by_runner"] is True
        for outcome in original_search["rounds"][0]["candidates"].values()
    )
    assert (
        replay_search["rounds"][0]["candidates"]["dummy"]["run_info"]["hash_check"]
        == "verified"
    )
    assert (
        replay_search["rounds"][0]["candidates"]["logistic"]["run_info"]["hash_check"]
        == "skipped_by_runner"
    )
    assert replay_search["selected_candidate"] == original_search["selected_candidate"]
    assert decision_signature(replay_search) == decision_signature(original_search)
    assert replay_search["test_metrics"] == original_search["test_metrics"]
    assert verify_manifest(package) == []

    target_values = table["churn"].to_pylist()
    _train, _valid, test_indices, _fallback = split_indices(
        np.asarray(target_values, dtype=object),
        len(target_values),
        29,
        "stratified",
        (0.6, 0.2, 0.2),
        10,
    )
    test_sample = tmp_path / "held-out-test-sample.parquet"
    pq.write_table(table.take(pa.array(test_indices[:100])), test_sample)
    replay_stage = replay_search["rounds"][-1]["candidates"][
        replay_search["selected_candidate"]
    ]["output_directory"]
    replay_model = replay_output / replay_stage / "model" / "model.joblib"
    replay_eval_package = tmp_path / "replay-evaluation-package"
    shutil.copytree(package, replay_eval_package)
    shutil.copyfile(replay_model, replay_eval_package / "model" / "model.joblib")
    _refresh_package_manifest_entry(replay_eval_package, "model/model.joblib")
    prediction_paths = [
        tmp_path / "original-predictions.parquet",
        tmp_path / "replay-predictions.parquet",
    ]
    prediction_models = [
        package / "model" / "model.joblib",
        replay_eval_package / "model" / "model.joblib",
    ]
    for output_path, model_path in zip(
        prediction_paths, prediction_models, strict=True
    ):
        completed = subprocess.run(
            [
                sys.executable,
                str(package / "source" / "predict.py"),
                "--input",
                str(test_sample),
                "--model",
                str(model_path),
                "--output",
                str(output_path),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
    original_predictions = pq.read_table(prediction_paths[0])
    replay_predictions = pq.read_table(prediction_paths[1])
    assert original_predictions.equals(replay_predictions)
    assert original_predictions.column_names == [
        "prediction",
        "probability_Charged Off",
        "probability_Fully Paid",
        "score",
    ]
    assert set(replay_predictions["prediction"].to_pylist()) <= {
        "Fully Paid",
        "Charged Off",
    }
    assert verify_manifest(package) == []
    print(
        "M2P4_SEARCH_REPLAY_MEASURED "
        + json.dumps(
            {
                "original_wall_seconds": result["elapsed_seconds"],
                "replay_wall_seconds": replay_wall_seconds,
                "replay_process_tree_peak_rss_mb": replay_process.peak_rss_mb,
                "candidate_count": len(replay_search["candidate_order"]),
                "round_count": len(replay_search["rounds"]),
                "decisions_and_metrics_identical": True,
                "test_metrics_identical": True,
                "100_held_out_predictions_identical": True,
            },
            sort_keys=True,
        )
    )


@pytest.mark.parametrize("strategy", ["temporal", "group"])
def test_generated_run_executes_target_aware_split_and_lockbox(
    tmp_path: Path, strategy: str
) -> None:
    rows = 600
    table = pa.table(
        {
            "target": ["paid", "charged"] * (rows // 2),
            "issued": pa.array(
                np.datetime64("2021-01-01") + np.arange(rows).astype("timedelta64[D]")
            ),
            "entity": np.repeat(np.arange(rows // 5), 5),
            "signal": np.arange(rows, dtype=np.float32),
        }
    )
    source = tmp_path / f"{strategy}.parquet"
    pq.write_table(table, source)
    spec = (
        SplitSpec(strategy="temporal", timestamp_column="issued")
        if strategy == "temporal"
        else SplitSpec(strategy="group", group_column="entity")
    )
    settings = Settings(home=tmp_path / f"{strategy}-home")
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=5)
    with SQLiteMetadataStore(settings.home / "glassbox.db") as metadata:
        result = run_experiment(
            source,
            target="target",
            metadata=metadata,
            settings=settings,
            budget=budget,
            runner=run_subprocess,
            register=lambda store, report, uri: register_ingested_dataset(
                store, report, storage_uri=uri
            ),
            models=["dummy"],
            split_spec=spec,
        )
    package = Path(result["package_path"])
    assert verify_manifest(package) == []
    package_config = json.loads(
        (package / "config" / "config.json").read_text(encoding="utf-8")
    )
    assert package_config["split"]["strategy"] == strategy
    run_info = json.loads(
        (
            settings.home
            / "experiments"
            / result["experiment_id"]
            / "runs"
            / "dummy"
            / "output"
            / "run_info.json"
        ).read_text(encoding="utf-8")
    )
    assert len(run_info["partition_identity"]) == 64
    split_data = table.to_pandas()
    labels = split_data["target"].to_numpy()
    split_kwargs = (
        {"timestamps": split_data["issued"].to_numpy()}
        if strategy == "temporal"
        else {"groups": split_data["entity"].to_numpy()}
    )
    train, valid, test, _ = split_indices(
        labels,
        rows,
        spec.seed,
        strategy,
        (spec.train_fraction, spec.valid_fraction, spec.test_fraction),
        spec.min_stratum_size,
        **split_kwargs,
    )
    assert run_info["partition_rows"] == {
        "train": len(train),
        "validation": len(valid),
        "test": len(test),
        "omitted": 0,
    }
    assert result["test_metrics"]
    test_input = tmp_path / f"{strategy}-test-input.parquet"
    pq.write_table(table.take(pa.array(test[:20])), test_input)
    predictions = tmp_path / f"{strategy}-test-predictions.parquet"
    completed = subprocess.run(
        [
            sys.executable,
            str(package / "source" / "predict.py"),
            "--input",
            str(test_input),
            "--model",
            str(package / "model" / "model.joblib"),
            "--output",
            str(predictions),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    predicted = pq.read_table(predictions)
    assert predicted.num_rows == 20
    assert set(predicted["prediction"].to_pylist()) <= {"paid", "charged"}

    replay_settings = Settings(home=tmp_path / f"{strategy}-replay-home")
    with SQLiteMetadataStore(replay_settings.home / "glassbox.db") as metadata:
        replay = run_experiment(
            source,
            target="target",
            metadata=metadata,
            settings=replay_settings,
            budget=budget,
            runner=run_subprocess,
            register=lambda store, report, uri: register_ingested_dataset(
                store, report, storage_uri=uri
            ),
            models=["dummy"],
            split_spec=spec,
        )
    replay_package = Path(replay["package_path"])
    assert verify_manifest(replay_package) == []
    assert replay["winner"] == result["winner"]
    assert (
        replay["runs"][0]["validation_metrics"]
        == result["runs"][0]["validation_metrics"]
    )
    replay_run_info = json.loads(
        (
            replay_settings.home
            / "experiments"
            / replay["experiment_id"]
            / "runs"
            / "dummy"
            / "output"
            / "run_info.json"
        ).read_text(encoding="utf-8")
    )
    assert replay_run_info["partition_identity"] == run_info["partition_identity"]
    replay_predictions = tmp_path / f"{strategy}-replay-predictions.parquet"
    replay_completed = subprocess.run(
        [
            sys.executable,
            str(replay_package / "source" / "predict.py"),
            "--input",
            str(test_input),
            "--model",
            str(replay_package / "model" / "model.joblib"),
            "--output",
            str(replay_predictions),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert replay_completed.returncode == 0, (
        replay_completed.stdout + replay_completed.stderr
    )
    assert pq.read_table(replay_predictions).equals(predicted)
