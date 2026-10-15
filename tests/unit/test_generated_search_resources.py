"""Generated coordinator fails closed when a rung misses resource admission."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from glassbox.artifacts.generator import generate_search_source


@pytest.mark.parametrize(
    ("stage", "failure_category"),
    [
        (
            {"estimated_peak_bytes": 2 * 1024**3},
            "SKIPPED_RESOURCE",
        ),
        (
            {
                "estimated_peak_bytes": 128 * 1024**2,
                "scratch_admission": {
                    "estimated_bytes": 1024,
                    "approved_limit_bytes": 512,
                },
            },
            "SCRATCH_LIMIT",
        ),
    ],
)
def test_generated_search_records_resource_failure_without_starting_trial(
    tmp_path: Path, stage: dict[str, object], failure_category: str
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    script = source / "search.py"
    script.write_text(generate_search_source(), encoding="utf-8")
    (source / "search-plan.json").write_text(
        json.dumps(
            {
                "candidate_order": ["trial"],
                "candidates": {"trial": {"stages": [{**stage, "directory": "trial"}]}},
                "candidate_eligibility": {},
                "fractions": [1.0],
                "reduction_factor": 2,
                "metric": "roc_auc",
                "direction": "maximize",
                "dataset_fingerprint": {"dataset_hash": "fixture"},
                "split_spec": {},
                "search_spec": {"max_candidates": 1, "max_rounds": 1},
                "final_refit_policy": "terminal rung",
                "training_mode": "IN_MEMORY",
            }
        ),
        encoding="utf-8",
    )
    data = tmp_path / "data.parquet"
    data.write_bytes(b"unused: resource admission rejects before opening data")
    output = tmp_path / "search-output"
    process = subprocess.run(
        [
            sys.executable,
            "-B",
            str(script),
            "--data",
            str(data),
            "--out",
            str(output),
            "--memory-gb",
            "2",
            "--time-minutes",
            "1",
            "--threads",
            "1",
        ],
        cwd=source,
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 1
    result = json.loads((output / "search-results.json").read_text(encoding="utf-8"))
    outcome = result["rounds"][0]["candidates"]["trial"]
    assert outcome["status"] == "SKIPPED_RESOURCE"
    assert outcome["failure_category"] == failure_category
    assert outcome["recovery_action"] == "candidate excluded from promotion"
    assert not (output / "candidates").exists()


@pytest.mark.parametrize(("flag", "value"), [("--memory-gb", "3"), ("--threads", "2")])
def test_generated_ooc_search_rejects_runtime_budget_mutation(
    tmp_path: Path, flag: str, value: str
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    script = source / "search.py"
    script.write_text(generate_search_source(), encoding="utf-8")
    (source / "search-plan.json").write_text(
        json.dumps(
            {
                "candidate_order": [],
                "candidates": {},
                "candidate_eligibility": {},
                "fractions": [],
                "reduction_factor": 2,
                "metric": "roc_auc",
                "direction": "maximize",
                "dataset_fingerprint": {"dataset_hash": "fixture"},
                "split_spec": {},
                "search_spec": {"max_candidates": 1, "max_rounds": 1},
                "final_refit_policy": "terminal rung",
                "training_mode": "OUT_OF_CORE",
                "resource_budget": {
                    "memory_gb": 2,
                    "threads": 1,
                    "time_minutes": 1,
                },
            }
        ),
        encoding="utf-8",
    )
    data = tmp_path / "data.parquet"
    data.write_bytes(b"unused")
    process = subprocess.run(
        [
            sys.executable,
            "-B",
            str(script),
            "--data",
            str(data),
            "--out",
            str(tmp_path / "search-output"),
            "--memory-gb",
            "2",
            "--time-minutes",
            "1",
            "--threads",
            "1",
            flag,
            value,
        ],
        cwd=source,
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 2
    assert "differs from approved search plan" in process.stderr


def test_generated_search_watchdog_terminates_candidate_process_tree(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    candidate = source / "trial"
    candidate.mkdir(parents=True)
    script = source / "search.py"
    script.write_text(generate_search_source(), encoding="utf-8")
    (candidate / "training.py").write_text(
        "import time\nallocation = bytearray(16 * 1024 * 1024)\ntime.sleep(10)\n",
        encoding="utf-8",
    )
    (source / "search-plan.json").write_text(
        json.dumps(
            {
                "candidate_order": ["trial"],
                "candidates": {
                    "trial": {
                        "stages": [{"estimated_peak_bytes": 0, "directory": "trial"}]
                    }
                },
                "candidate_eligibility": {},
                "fractions": [1.0],
                "reduction_factor": 2,
                "metric": "roc_auc",
                "direction": "maximize",
                "dataset_fingerprint": {"dataset_hash": "fixture"},
                "split_spec": {},
                "search_spec": {"max_candidates": 1, "max_rounds": 1},
                "final_refit_policy": "terminal rung",
                "training_mode": "IN_MEMORY",
            }
        ),
        encoding="utf-8",
    )
    data = tmp_path / "data.parquet"
    data.write_bytes(b"unused")
    output = tmp_path / "search-output"
    process = subprocess.run(
        [
            sys.executable,
            "-B",
            str(script),
            "--data",
            str(data),
            "--out",
            str(output),
            "--memory-gb",
            "0.000001",
            "--time-minutes",
            "1",
            "--threads",
            "1",
        ],
        cwd=source,
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert process.returncode == 1
    result = json.loads((output / "search-results.json").read_text(encoding="utf-8"))
    outcome = result["rounds"][0]["candidates"]["trial"]
    assert outcome["status"] == "SKIPPED_RESOURCE"
    assert outcome["failure_category"] == "SKIPPED_RESOURCE"
    assert "exceeded" in outcome["error"]
