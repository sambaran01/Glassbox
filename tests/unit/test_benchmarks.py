from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from benchmarks.generate import generate
from benchmarks.harness import measure_subprocess
from benchmarks.report import render_report
from benchmarks.run import collect_environment, run_benchmarks
from benchmarks.scenarios import SCENARIOS


def test_harness_measures_sleep_and_failure() -> None:
    result = measure_subprocess([sys.executable, "-c", "import time; time.sleep(.2)"])
    assert result.exit_code == 0
    assert 0.15 <= result.wall_seconds < 3
    failed = measure_subprocess(
        [
            sys.executable,
            "-c",
            "import sys; print('failure', file=sys.stderr); sys.exit(7)",
        ]
    )
    assert failed.exit_code == 7
    assert "failure" in failed.stderr_tail


@pytest.mark.parametrize("grandchild", [False, True])
def test_harness_measures_process_tree_memory(grandchild: bool) -> None:
    allocate = (
        "x=bytearray(150*1024*1024); "
        "[x.__setitem__(i,1) for i in range(0,len(x),4096)]; "
        "time.sleep(.5)"
    )
    if grandchild:
        code = (
            "import subprocess,sys,time; "
            f"p=subprocess.Popen([sys.executable,'-c',{allocate!r}]); "
            "time.sleep(.8); p.wait()"
        )
    else:
        code = f"import time; {allocate}"
    result = measure_subprocess([sys.executable, "-c", code], sample_interval=0.02)
    assert result.exit_code == 0
    assert result.peak_rss_mb >= 120


def test_environment_has_expected_keys() -> None:
    environment = collect_environment()
    assert {
        "cpu_model",
        "physical_cores",
        "logical_cores",
        "total_ram_bytes",
        "os",
        "python",
        "versions",
        "git_commit",
    } <= environment.keys()
    assert {
        "duckdb",
        "pyarrow",
        "numpy",
        "scikit_learn",
        "lightgbm",
        "glassbox",
    } <= environment["versions"].keys()  # type: ignore[operator]


@pytest.mark.parametrize("scenario", tuple(SCENARIOS))
def test_worker_runs_each_scenario(tmp_path: Path, scenario: str) -> None:
    dataset = tmp_path / "small.parquet"
    generate(rows=5000, cols=50, out=dataset, seed=42, chunk_rows=1000)
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "benchmarks.worker",
            "--scenario",
            scenario,
            "--dataset",
            str(dataset),
            "--memory-gb",
            "1",
            "--threads",
            "1",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    result = json.loads(completed.stdout)
    assert result["rows_processed"] > 0


def test_run_orchestration_writes_expected_json(tmp_path: Path) -> None:
    output = tmp_path / "results"
    result_path = run_benchmarks(
        [200],
        [1.0],
        1,
        ["row_count_schema"],
        output,
        root=Path.cwd(),
        dataset_dir=tmp_path / "data",
    )
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    assert (output / "latest.json").is_file()
    assert payload["results"][0]["scenario"] == "row_count_schema"
    assert payload["results"][0]["rows"] == 200
    assert payload["environment"]["git_commit"]


def test_report_renders_measured_values_and_unmeasured_sections() -> None:
    fake = {
        "timestamp": "now",
        "memory_budgets_gb": [3],
        "environment": {"git_commit": "abc123", "versions": {}},
        "results": [
            {
                "rows": 2_000_000,
                "scenario": "row_count_schema",
                "memory_gb": 3,
                "status": "succeeded",
                "rows_per_second": 250,
                "metrics": {
                    "wall_seconds": 8,
                    "peak_rss_mb": 300,
                    "cpu_utilization": 0.5,
                },
            }
        ],
    }
    report = render_report(fake)
    assert "| 2,000,000 | 3 | row_count_schema | 8.000 | 300.0 | succeeded |" in report
    assert "Not measured yet (milestone M1+)." in report
