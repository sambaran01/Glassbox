from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pytest
from benchmarks.real_world_ml import (
    DATASETS,
    _baseline_worker,
    benchmark_dataset,
    normalize_dataset,
)
from benchmarks.render_real_world_report import render_report


def test_bank_pre_call_policy_excludes_duration() -> None:
    spec = DATASETS["bank-marketing"]
    assert spec.target == "y"
    assert "duration" in spec.excluded_columns


def test_bike_policy_excludes_target_components_and_builds_timestamp(
    tmp_path: Path,
) -> None:
    source = tmp_path / "hour.csv"
    source.write_text(
        "instant,dteday,season,hr,casual,registered,cnt\n"
        "1,2011-01-01,1,0,3,13,16\n"
        "2,2011-01-01,1,1,8,32,40\n",
        encoding="utf-8",
    )
    normalized = tmp_path / "normalized.csv"
    result = normalize_dataset("bike-sharing", source, normalized)

    assert result["rows"] == 2
    assert "normalized_path" not in result
    assert "event_timestamp" in result["columns"]
    assert {"casual", "registered", "instant", "dteday"}.issubset(
        DATASETS["bike-sharing"].excluded_columns
    )
    assert "event_timestamp" in normalized.read_text(encoding="utf-8")


def test_adult_normalization_trims_values_and_converts_question_mark_to_null(
    tmp_path: Path,
) -> None:
    source = tmp_path / "adult.data"
    source.write_text(
        "39, State-gov, 77516, Bachelors, 13, Never-married, Adm-clerical, "
        "Not-in-family, White, Male, 2174, 0, 40, United-States, <=50K\n"
        "50, ?, 83311, HS-grad, 9, Married-civ-spouse, Craft-repair, "
        "Husband, White, Male, 0, 0, 13, United-States, <=50K\n",
        encoding="utf-8",
    )
    normalized = tmp_path / "adult.csv"
    result = normalize_dataset("adult-income", source, normalized)
    rows = normalized.read_text(encoding="utf-8").splitlines()

    assert result["rows"] == 2
    assert rows[0].startswith("age,")
    assert ", ?," not in rows[2]
    assert rows[2].split(",")[1] == ""


def test_unknown_benchmark_name_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown benchmark"):
        normalize_dataset("unknown", tmp_path / "input", tmp_path / "output")


def test_existing_benchmark_workspace_fails_before_overwriting_artifacts(
    tmp_path: Path,
) -> None:
    existing_workspace = tmp_path / "existing"
    existing_workspace.mkdir()

    with pytest.raises(ValueError, match="new empty workspace"):
        benchmark_dataset(
            "adult-income", tmp_path / "missing-data", existing_workspace, tmp_path
        )


def test_binary_baseline_uses_validation_for_threshold_and_test_once(
    tmp_path: Path,
) -> None:
    columns = [
        *DATASETS["adult-income"].numeric_columns,
        *DATASETS["adult-income"].categorical_columns,
        "income",
    ]
    data = tmp_path / "adult.csv"
    with data.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        for index in range(40):
            positive = index % 2 == 1
            writer.writerow(
                [
                    20 + index,
                    100_000 + index,
                    9 if positive else 13,
                    0,
                    0,
                    40 if positive else 20,
                    "Private",
                    "Bachelors" if positive else "HS-grad",
                    "Married" if positive else "Never-married",
                    "Tech" if positive else "Admin",
                    "Husband" if positive else "Not-in-family",
                    "White",
                    "Female" if positive else "Male",
                    "United-States",
                    ">50K" if positive else "<=50K",
                ]
            )
    indices = tmp_path / "indices.npz"
    np.savez_compressed(
        indices,
        train=np.arange(24),
        validation=np.arange(24, 32),
        test=np.arange(32, 40),
    )
    output = tmp_path / "result.json"

    result = _baseline_worker(
        type(
            "Args",
            (),
            {
                "dataset": "adult-income",
                "arm": "sklearn-pipeline",
                "data": data,
                "indices": indices,
                "output": output,
            },
        )()
    )

    assert result == 0
    report = __import__("json").loads(output.read_text(encoding="utf-8"))
    assert report["training_rows"] == 24
    assert report["validation_rows"] == 8
    assert report["test_rows"] == 8
    assert isinstance(report["validation_f1_threshold"], float)


def test_report_renderer_preserves_measured_results_and_review_limits() -> None:
    report = render_report(
        {
            "git_commit": "a" * 40,
            "benchmark_source_sha256": "b" * 64,
            "environment": {
                "platform_release": "Windows fixture",
                "processor": "CPU fixture",
                "logical_cpu_count": 8,
                "host_memory_total_bytes": 8 * 1024**3,
            },
            "datasets": {
                "adult-income": {
                    "status": "passed",
                    "dataset": {"rows": 40, "task": "binary_classification"},
                    "split": {"counts": {"train": 24, "validation": 8, "test": 8}},
                    "target_timing_and_exclusions": {
                        "target": "income",
                        "excluded_columns": [],
                        "rationale": (
                            "Source and target timing policy is documented "
                            "in the report."
                        ),
                    },
                    "glassbox": {
                        "status": "passed",
                        "test_metrics": {"accuracy": 0.75, "f1": 0.5},
                        "total_wall_seconds": 10.0,
                        "peak_stage_process_tree_rss_mb": 100.0,
                        "stages": {"training": {"wall_seconds": 2.0}},
                        "leakage_evidence": {
                            "results": [
                                {
                                    "analyzer": "leakage",
                                    "status": "WARNING",
                                    "mode": "SAMPLED",
                                    "findings": [
                                        {
                                            "columns": ["review_me"],
                                            "severity": "WARNING",
                                        }
                                    ],
                                }
                            ]
                        },
                    },
                    "arms": {
                        "dummy": {
                            "status": "passed",
                            "metrics": {"accuracy": 0.5, "f1": 0.2},
                            "measurement": {
                                "wall_seconds": 1.0,
                                "peak_process_tree_rss_mb": 50.0,
                            },
                        },
                        "sklearn-pipeline": {
                            "status": "passed",
                            "metrics": {"accuracy": 0.75, "f1": 0.5},
                            "measurement": {
                                "wall_seconds": 2.0,
                                "peak_process_tree_rss_mb": 75.0,
                            },
                        },
                    },
                }
            },
        }
    )

    assert "Adult Income — Glassbox" in report
    assert "accuracy=0.750, f1=0.500" in report
    assert "review flags: review_me" in report
    assert "not automatic feature removals or proof of leakage" in report
    assert "not a hard memory bound" in report
    assert "| passed |" in report
    assert "{result_text}" not in report
    assert "14 supplied non-target census attributes" in report
