from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import benchmarks.harness as harness_module
import duckdb
import pytest
from benchmarks.eda_scenarios import run_eda_scenario
from benchmarks.generate import generate
from benchmarks.harness import measure_subprocess
from benchmarks.report import render_report
from benchmarks.run import (
    collect_environment,
    run_benchmarks,
    validate_memory_estimates,
)
from benchmarks.scenarios import SCENARIOS
from benchmarks.split_scenarios import run_split_scenario
from benchmarks.validate import _correlation_violations, validate_dataset
from benchmarks.worker import SpillMonitor
from scripts.schema_oracle import _reason, run_oracle

from glassbox.core.budget import ResourceBudget
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from tests.resource_requirements import require_available_memory

_PROCESS_TREE_TEST_MEMORY = 768 * 1024**2


def test_eda_scenarios_report_cost_modes_and_cache_hits(tmp_path: Path) -> None:
    dataset_path = tmp_path / "eda-small.parquet"
    generate(rows=1000, cols=10, out=dataset_path, seed=42, chunk_rows=250)
    dataset = DatasetRef(path=dataset_path)
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=2)
    cache_dir = tmp_path / "cache"
    with DuckDBEngine(budget, tmp_path / "duckdb-temp") as engine:
        first = run_eda_scenario(
            "eda_advanced", engine, dataset, budget, cache_dir, target="churn"
        )
        second = run_eda_scenario(
            "eda_advanced", engine, dataset, budget, cache_dir, target="churn"
        )
    assert first["status"] == second["status"] == "succeeded"
    assert {item["analyzer"] for item in first["estimates"]} == {
        "datetime",
        "target",
        "quality",
        "correlation",
    }
    assert not any(first["cache_hits"].values())
    assert all(second["cache_hits"].values())


def test_leakage_scenario_reports_tiers_sample_and_cache(tmp_path: Path) -> None:
    dataset_path = tmp_path / "leakage-small.parquet"
    generate(rows=1_000, cols=50, out=dataset_path, seed=42, chunk_rows=250)
    dataset = DatasetRef(path=dataset_path)
    budget = ResourceBudget(memory_gb=2, threads=1, time_minutes=2)
    cache_dir = tmp_path / "leakage-cache"
    with DuckDBEngine(budget, tmp_path / "leakage-temp") as engine:
        first = run_eda_scenario(
            "eda_leakage", engine, dataset, budget, cache_dir, target="churn"
        )
        second = run_eda_scenario(
            "eda_leakage", engine, dataset, budget, cache_dir, target="churn"
        )
    measured = next(
        item for item in first["estimates"] if item["analyzer"] == "leakage"
    )
    assert first["status"] == second["status"] == "succeeded"
    assert measured["sample_rows"] == 1_000
    assert measured["actual_wall_seconds"] is not None
    assert not measured["cache_hit"]
    assert next(item for item in second["estimates"] if item["analyzer"] == "leakage")[
        "cache_hit"
    ]
    leakage = next(item for item in first["analyzers"] if item["analyzer"] == "leakage")
    assert leakage["timings"]["tier_1_seconds"] >= 0
    assert leakage["timings"]["tier_2_seconds"] >= 0
    assert leakage["timings"]["tier_3_seconds"] >= 0


def test_split_benchmark_scenarios_construct_disjoint_partitions(
    tmp_path: Path,
) -> None:
    dataset = tmp_path / "split-small.parquet"
    generate(rows=1_000, cols=50, out=dataset, seed=42, chunk_rows=250)
    temporal = run_split_scenario("split_temporal", dataset)
    grouped = run_split_scenario("split_group", dataset)
    assert temporal["status"] == grouped["status"] == "succeeded"
    assert temporal["sampling_fraction"] == grouped["sampling_fraction"] == 1.0
    assert grouped["group_overlap"] is False
    assert temporal["split_seconds"] >= 0
    assert grouped["split_seconds"] >= 0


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


def test_harness_passes_explicit_environment() -> None:
    result = measure_subprocess(
        [
            sys.executable,
            "-c",
            "import os; print(os.environ['GLASSBOX_BENCHMARK_SENTINEL'])",
        ],
        env={"GLASSBOX_BENCHMARK_SENTINEL": "isolated"},
    )
    assert result.exit_code == 0
    assert result.stdout_tail.strip() == "isolated"


@pytest.mark.parametrize("grandchild", [False, True])
def test_harness_measures_process_tree_memory(grandchild: bool) -> None:
    require_available_memory(
        required_bytes=_PROCESS_TREE_TEST_MEMORY,
        purpose="process-tree RSS sampler allocation test",
    )
    allocate = (
        "import time; x=bytearray(150*1024*1024); "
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
    assert result.last_observed_process_tree_rss_mb is not None
    assert result.host_available_before_bytes > 0
    assert result.minimum_host_available_bytes > 0
    assert result.host_available_after_bytes > 0


def test_harness_separates_concurrent_tree_working_set_from_individual_peaks() -> None:
    require_available_memory(
        required_bytes=_PROCESS_TREE_TEST_MEMORY,
        purpose="concurrent process-tree working-set sampler test",
    )
    allocator = (
        "import time; x=bytearray(80*1024*1024); "
        "[x.__setitem__(i,1) for i in range(0,len(x),4096)]; time.sleep(.35)"
    )
    command = (
        "import subprocess,sys; code="
        + repr(allocator)
        + "; subprocess.run([sys.executable,'-c',code],check=True); "
        + "subprocess.run([sys.executable,'-c',code],check=True)"
    )
    result = measure_subprocess([sys.executable, "-c", command], sample_interval=0.02)
    assert result.exit_code == 0
    assert result.peak_rss_mb >= 70
    if result.sampled_peak_process_tree_working_set_mb is not None:
        assert result.sum_individual_peak_working_sets_mb is not None
        assert len(result.per_process_peak_working_sets) >= 3
        # The child runs sequentially, so the sum of lifetime per-process
        # peaks must bound (but need not exceed by a fixed amount) the maximum
        # concurrently sampled working set. Windows working-set accounting
        # and scheduler pressure make a fixed 40 MiB gap invalid.
        assert (
            result.sum_individual_peak_working_sets_mb + 1
            >= result.sampled_peak_process_tree_working_set_mb
        )


def test_harness_stops_owned_process_after_measurement_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import psutil

    parent_pid_file = tmp_path / "owned-parent.pid"
    descendant_pid_file = tmp_path / "owned-descendant.pid"
    descendant_code = (
        "import os,time; from pathlib import Path; "
        f"Path({str(descendant_pid_file)!r}).write_text(str(os.getpid())); "
        "time.sleep(30)"
    )
    child_code = (
        "import os,subprocess,sys,time; from pathlib import Path; "
        f"Path({str(parent_pid_file)!r}).write_text(str(os.getpid())); "
        f"subprocess.Popen([sys.executable,'-c',{descendant_code!r}]); "
        "time.sleep(30)"
    )
    original_sleep = time.sleep

    def interrupt_after_child_starts(_: float) -> None:
        deadline = time.monotonic() + 5
        while (
            not parent_pid_file.exists() or not descendant_pid_file.exists()
        ) and time.monotonic() < deadline:
            original_sleep(0.01)
        assert parent_pid_file.exists(), "measurement child failed to publish its PID"
        assert descendant_pid_file.exists(), "measurement descendant failed to start"
        raise KeyboardInterrupt

    monkeypatch.setattr(
        harness_module,
        "time",
        SimpleNamespace(
            perf_counter=time.perf_counter,
            sleep=interrupt_after_child_starts,
        ),
    )
    with pytest.raises(KeyboardInterrupt):
        measure_subprocess([sys.executable, "-c", child_code], sample_interval=0.01)

    deadline = time.monotonic() + 3
    child_pids = [
        int(parent_pid_file.read_text(encoding="utf-8")),
        int(descendant_pid_file.read_text(encoding="utf-8")),
    ]
    while (
        any(psutil.pid_exists(pid) for pid in child_pids)
        and time.monotonic() < deadline
    ):
        original_sleep(0.02)
    assert all(not psutil.pid_exists(pid) for pid in child_pids)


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


def test_memory_calibration_check_enforces_one_to_one_point_six_range() -> None:
    checks = validate_memory_estimates(
        [
            {
                "rows": 100_000,
                "memory_gb": 2,
                "scenario": "glassbox_run",
                "worker": {
                    "runs": [
                        {
                            "model": "dummy",
                            "estimated_peak_bytes": 200 * 1024**2,
                            "peak_rss_mb": 150,
                        },
                        {
                            "model": "logistic",
                            "estimated_peak_bytes": 100 * 1024**2,
                            "peak_rss_mb": 150,
                        },
                    ]
                },
            }
        ]
    )
    assert [item["status"] for item in checks] == [
        "within_calibration",
        "underestimate",
    ]


def test_dummy_hash_reuse_is_reported_as_a_calibration_phase_mismatch() -> None:
    checks = validate_memory_estimates(
        [
            {
                "rows": 100_000,
                "memory_gb": 2,
                "scenario": "successive_halving",
                "worker": {
                    "runs": [
                        {
                            "model": "dummy",
                            "estimated_peak_bytes": 360 * 1024**2,
                            "peak_rss_mb": 175,
                            "run_info": {"hash_check": "skipped_by_runner"},
                        }
                    ]
                },
            }
        ]
    )
    assert checks[0]["status"] == "phase_mismatch_shared_hash"
    assert checks[0]["comparable_phase"] is False
    assert checks[0]["measurement_boundary"] == "generated_candidate_process_tree"


def test_spill_monitor_uses_peak_temp_directory_size(tmp_path: Path) -> None:
    monitor = SpillMonitor(tmp_path, interval=0.01)
    monitor.start()
    (tmp_path / "duckdb-spill.tmp").write_bytes(b"x" * (1024 * 1024 + 1))
    time.sleep(0.04)
    monitor.stop()
    assert monitor.peak_temp_dir_mb > 1
    assert monitor.spilled


def test_spill_monitor_can_exclude_staged_dataset_files(tmp_path: Path) -> None:
    staging = tmp_path / "ingest-stage"
    duckdb_temp = staging / "duckdb-tmp"
    duckdb_temp.mkdir(parents=True)
    (staging / "data.parquet").write_bytes(b"x" * (2 * 1024 * 1024))
    monitor = SpillMonitor(tmp_path, interval=0.01, temp_directory_name="duckdb-tmp")
    monitor.start()
    time.sleep(0.03)
    monitor.stop()
    assert monitor.peak_temp_dir_mb == 0
    assert not monitor.spilled


@pytest.mark.parametrize(
    ("scenario", "family"),
    [
        *((scenario, "linear") for scenario in (*SCENARIOS, "profile")),
        *(
            (scenario, family)
            for scenario in ("plan", "load_features", "fit_transform")
            for family in ("linear", "gbdt")
        ),
    ],
)
def test_worker_runs_each_scenario(tmp_path: Path, scenario: str, family: str) -> None:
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
            "2",
            "--threads",
            "1",
            "--family",
            family,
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
        [2.0],
        1,
        ["corr_matrix"],
        output,
        root=Path.cwd(),
        dataset_dir=tmp_path / "data",
        repeat_successes=2,
    )
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    assert (output / "latest.json").is_file()
    assert len(payload["results"]) == 3
    assert payload["results"][0]["scenario"] == "corr_matrix"
    assert payload["results"][0]["rows"] == 200
    assert payload["results"][0]["rows_processed"] == 200
    assert payload["results"][0]["worker"]["pairs"] == 465
    assert "peak_temp_dir_mb" in payload["results"][0]
    assert payload["environment"]["git_commit"]


def test_run_orchestration_records_split_measurements(tmp_path: Path) -> None:
    result_path = run_benchmarks(
        [200],
        [2.0],
        1,
        ["split_group"],
        tmp_path / "split-results",
        root=Path.cwd(),
        dataset_dir=tmp_path / "split-data",
    )
    record = json.loads(result_path.read_text(encoding="utf-8"))["results"][0]
    assert record["status"] == "succeeded"
    assert record["rows_processed"] == record["worker"]["rows"]
    assert record["operation_seconds"] == record["worker"]["split_seconds"]


def test_run_orchestration_records_eda_sampling_fraction(tmp_path: Path) -> None:
    result_path = run_benchmarks(
        [200],
        [2.0],
        1,
        ["eda_leakage"],
        tmp_path / "eda-results",
        root=Path.cwd(),
        dataset_dir=tmp_path / "eda-data",
    )
    record = json.loads(result_path.read_text(encoding="utf-8"))["results"][0]
    assert record["status"] == "succeeded"
    assert (
        record["sampling_fraction"]
        == record["worker"]["estimates"][0]["sampling_fraction"]
    )


@pytest.mark.parametrize("model", ["dummy", "logistic", "lightgbm"])
def test_train_model_worker_reports_validation_metrics(
    tmp_path: Path, model: str
) -> None:
    dataset = tmp_path / "train-small.parquet"
    generate(rows=5000, cols=50, out=dataset, seed=42, chunk_rows=1000)
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "benchmarks.worker",
            "--scenario",
            "train_model",
            "--model",
            model,
            "--dataset",
            str(dataset),
            "--memory-gb",
            "2",
            "--threads",
            "1",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    result = json.loads(completed.stdout)
    assert result["model"] == model
    assert result["rows_processed"] == 5000
    assert result["validation_metrics"]["average_precision"] is not None
    assert {
        "load_train",
        "fit_preprocessor",
        "transform_train",
        "fit_model",
        "predict_valid",
    } <= result["stage_timings"].keys()


def test_ingest_and_hash_benchmark_scenarios(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    result_path = run_benchmarks(
        [200],
        [2.0],
        1,
        ["ingest_csv", "dataset_hash"],
        tmp_path / "results",
        root=Path.cwd(),
        dataset_dir=data_dir,
    )
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    records = payload["results"]
    assert [item["scenario"] for item in records] == ["ingest_csv", "dataset_hash"]
    assert all(item["status"] == "succeeded" for item in records)
    assert records[0]["worker"]["csv_size_bytes"] > 0
    assert records[0]["worker"]["parquet_size_bytes"] > 0
    assert records[1]["worker"]["dataset_hash"]
    assert not list(data_dir.glob("glassbox-csv-*"))


def test_real_ingest_scenario_skips_when_source_is_absent(tmp_path: Path) -> None:
    output = tmp_path / "results"
    data_dir = tmp_path / "data"
    result_path = run_benchmarks(
        [2_000_000],
        [2.0],
        1,
        ["ingest_csv_real"],
        output,
        root=tmp_path,
        dataset_dir=data_dir,
    )
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    assert payload["results"][0]["status"] == "skipped_missing_input"
    assert not list(data_dir.glob("synth_*.parquet"))


def test_schema_oracle_measures_subprocess_and_records_differences(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.csv"
    source.write_text("id,value\n1,2.5\n2,3.5\n", encoding="utf-8")
    dataset_dir = tmp_path / "dataset"
    dataset_dir.mkdir()
    parquet = dataset_dir / "data.parquet"
    with duckdb.connect() as connection:
        destination = "'" + str(parquet).replace("'", "''") + "'"
        connection.execute(
            'COPY (SELECT CAST(id AS BIGINT) AS "id", '
            'CAST(value AS DOUBLE) AS "value" '
            "FROM read_csv_auto(?)) TO " + destination + " (FORMAT PARQUET)",
            [str(source)],
        )
    (dataset_dir / "metadata.json").write_text(
        json.dumps({"ingest_report": {"rows": 2, "decisions": []}}),
        encoding="utf-8",
    )
    result = run_oracle(source, parquet, tmp_path / "schema.json")
    assert result["oracle_exit_code"] == 0
    assert result["oracle_column_count"] == 2
    assert result["differences"] == []
    assert (tmp_path / "schema.json").is_file()
    assert "strict numeric rule" in _reason(
        "value",
        "VARCHAR",
        "DOUBLE",
        [
            {
                "subject": "value",
                "decision": "type_promoted_double",
                "reasons": ["numeric"],
            }
        ],
        [],
    )


def test_validator_runs_on_small_dataset(tmp_path: Path) -> None:
    dataset = tmp_path / "small.parquet"
    generate(rows=20000, cols=50, out=dataset, seed=42, chunk_rows=1000)
    checks = validate_dataset(dataset)
    assert len(checks) == 17
    assert all(check.passed for check in checks[-2:])
    assert all(check.observed for check in checks)
    assert next(
        check for check in checks if check.name == "exact_distinct_target"
    ).passed


def test_validator_allows_nan_only_for_constant_roles() -> None:
    values = {
        ("constant_value", "constant_value"): None,
        ("near_constant_value", "near_constant_value"): None,
        ("normal_01", "normal_01"): 1.0,
        ("normal_01", "normal_02"): None,
    }
    reverse = {
        ("constant_value", "constant_value"): None,
        ("near_constant_value", "near_constant_value"): None,
        ("normal_01", "normal_01"): 1.0,
        ("normal_02", "normal_01"): None,
    }
    roles = {
        "constant_value": "constant",
        "near_constant_value": "near_constant",
        "normal_01": "numerical",
        "normal_02": "numerical",
    }
    ranges, diagonals, symmetry = _correlation_violations(values, reverse, roles)
    assert ranges == ["normal_01 / normal_02: None"]
    assert not diagonals
    assert symmetry == ["normal_01 / normal_02: forward=None, reverse=None"]


def test_report_renders_measured_values_and_unmeasured_sections() -> None:
    fake = {
        "timestamp": "now",
        "memory_budgets_gb": [3],
        "environment": {
            "git_commit": "abc123",
            "versions": {},
            "working_tree_dirty": False,
        },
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
            },
            {
                "rows": 2_000_000,
                "scenario": "exact_distinct_all",
                "memory_gb": 3,
                "status": "succeeded",
                "metrics": {"wall_seconds": 4, "peak_rss_mb": 500},
                "worker": {
                    "metadata_distinct_count_columns": [],
                    "batches": [
                        {
                            "customer_id": {
                                "approx": 90,
                                "exact": 100,
                                "relative_error": 0.1,
                            }
                        }
                    ],
                },
            },
            {
                "rows": 2_000_000,
                "scenario": "ingest_csv",
                "memory_gb": 3,
                "status": "succeeded",
                "rows_per_second": 1000,
                "peak_temp_dir_mb": 0.25,
                "metrics": {"wall_seconds": 2000, "peak_rss_mb": 600},
                "worker": {"csv_size_bytes": 1048576, "parquet_size_bytes": 524288},
            },
            {
                "rows": 2_000_000,
                "scenario": "dataset_hash",
                "memory_gb": 3,
                "status": "succeeded",
                "rows_per_second": 2000,
                "metrics": {"wall_seconds": 1000, "peak_rss_mb": 400},
                "worker": {"parquet_size_bytes": 524288, "hash_seconds": 1000},
            },
        ],
    }
    report = render_report(fake)
    assert (
        "| 2,000,000 | 3 | row_count_schema | 8.000 | 300.0 | 0.00 | succeeded |"
        in report
    )
    assert "Not measured yet (milestone M1+)." in report
    assert "CSV type inference widened generator float32 columns to float64" in report
    assert "working tree: clean" in report
    assert "| customer_id | 90 | 100 | 0.100000 |" in report
    assert (
        "| 2000000 | 3 | 2000.000 | 600.0 | 0.25 | 1000.0 | 1.00 | 0.50 | succeeded |"
        in report
    )
    assert (
        "| 2000000 | 3 | 1000.000 | 400.0 | 0.00 | 2000.0 | 0.50 | succeeded |"
        in report
    )


def test_report_preserves_prior_m0_provenance() -> None:
    report = render_report(
        {
            "timestamp": "m1 now",
            "memory_budgets_gb": [3],
            "environment": {"git_commit": "m1commit", "versions": {}},
            "results": [],
            "prior_m0_results": {
                "timestamp": "m0 then",
                "memory_budgets_gb": [3],
                "environment": {"git_commit": "m0commit"},
                "results": [
                    {
                        "rows": 2_000_000,
                        "scenario": "row_count_schema",
                        "memory_gb": 3,
                        "status": "succeeded",
                        "metrics": {"wall_seconds": 1, "peak_rss_mb": 100},
                    }
                ],
            },
        }
    )
    assert (
        "Engine scan results carried forward from commit `m0commit` measured at m0 then"
        in report
    )
    assert "| 2,000,000 | 3 | row_count_schema | 1.000 | 100.0 |" in report


def test_report_never_treats_sum_of_process_peaks_as_concurrent_working_set() -> None:
    report = render_report(
        {
            "timestamp": "now",
            "environment": {"git_commit": "memory-test", "versions": {}},
            "results": [
                {
                    "rows": 10_000,
                    "scenario": "legacy-metric",
                    "memory_gb": 2,
                    "status": "succeeded",
                    "metrics": {
                        "peak_rss_mb": 100,
                        "peak_rss_mb_os": 1700,
                    },
                },
                {
                    "rows": 10_000,
                    "scenario": "concurrent-metric",
                    "memory_gb": 2,
                    "status": "succeeded",
                    "metrics": {
                        "peak_rss_mb": 100,
                        "memory_accounting": {
                            "sampled_peak_process_tree_working_set_mb": 125,
                            "sum_individual_peak_working_sets_mb": 1700,
                        },
                    },
                },
            ],
        }
    )
    assert "| 10000 | concurrent-metric | 0.000 | 100.0 | 125.0 |" in report
    assert "| 10000 | legacy-metric | 0.000 | 100.0 | n/a |" in report


def test_report_replaces_eda_placeholder_when_results_exist() -> None:
    report = render_report(
        {
            "timestamp": "now",
            "environment": {"git_commit": "eda-commit", "versions": {}},
            "results": [
                {
                    "rows": 100_000,
                    "memory_gb": 3,
                    "scenario": "eda_numerical",
                    "status": "succeeded",
                    "metrics": {"peak_rss_mb": 250},
                    "worker": {
                        "analyzers": [
                            {
                                "analyzer": "numerical",
                                "mode": "STREAMING",
                                "status": "SUCCESS",
                                "timings": {"wall_seconds": 1.0},
                                "columns_analyzed": 29,
                            }
                        ],
                        "estimates": [{"analyzer": "numerical", "est_seconds": 1.2}],
                    },
                }
            ],
        }
    )
    assert report.count("## EDA") == 1
    assert "| Rows | EDA s | Peak RSS MB | Rows/s |" not in report
    assert "| 100000 | 3 | numerical | STREAMING | 1.000 | 250.0 |" in report


def test_report_renders_profile_measurement_numbers() -> None:
    report = render_report(
        {
            "timestamp": "now",
            "environment": {"git_commit": "base", "versions": {}},
            "results": [],
            "profile_measurement": {
                "git_commit": "profile-commit",
                "working_tree_dirty": False,
                "results": [
                    {
                        "rows": 2_000_000,
                        "memory_gb": 2,
                        "status": "succeeded",
                        "rows_per_second": 10,
                        "peak_temp_dir_mb": 0,
                        "worker": {
                            "profile_seconds": 5,
                            "queries": 31,
                            "cache_hit_seconds": 0.5,
                            "ground_truth_comparisons": 50,
                            "ground_truth_disagreements": [],
                        },
                        "metrics": {"peak_rss_mb": 1000},
                    }
                ],
            },
        }
    )
    assert "profile-commit" in report
    assert "| 2000000 | 2 | 5.000 | 1000.0 | 0.00 | 31 | 10.0 | succeeded |" in report
    assert "2M cache-hit profile/classify median: 0.500 s." in report


def test_report_renders_memory_calibration_and_hash_diagnostics() -> None:
    report = render_report(
        {
            "timestamp": "calibration",
            "memory_budgets_gb": [1, 2],
            "environment": {"git_commit": "abc123", "versions": {}},
            "results": [
                {
                    "rows": 2_000_000,
                    "scenario": "exact_duplicates",
                    "memory_gb": 1,
                    "duckdb_memory_fraction": fraction,
                    "operation_seconds": 5.0,
                    "rss_budget_ratio": 0.75,
                    "spill_detected": False,
                    "status": "succeeded",
                    "metrics": {"peak_rss_mb": 768.0},
                }
                for fraction in (0.5, 0.7)
            ],
            "hash_memory_measurements": [
                {
                    "rows": 4_000_000,
                    "worker": {
                        "rss_start_mb": 70,
                        "rss_end_mb": 217,
                        "arrow_allocated_bytes_end": 0,
                        "arrow_pool_max_bytes": 102_680_512,
                        "hash_seconds": 6,
                    },
                    "metrics": {"peak_rss_mb": 220},
                }
            ],
        }
    )
    assert "## DuckDB memory calibration" in report
    assert "### Memory budget: 2.0 GB" not in report
    assert (
        "| 1 | 0.7 | exact_duplicates | succeeded | 5.000 | 768.0 | 0.7500 | False |"
        in report
    )
    assert "## Dataset hash memory calibration" in report
    assert "| 4000000 | 220.0 | 70.0 | 217.0 | 0.00 | 97.9 | 6.000 |" in report


def test_report_renders_end_to_end_table_with_aligned_cells() -> None:
    report = render_report(
        {
            "timestamp": "test",
            "environment": {"git_commit": "clean-commit", "working_tree_dirty": False},
            "round_trip_verification": {
                "winner": "lightgbm",
                "wall_seconds": 78.775426,
                "metrics_equal": True,
                "prediction_sample_equal": True,
                "prediction_rows": 1000,
                "code_commit": "clean-commit",
                "working_tree_dirty": True,
            },
            "results": [
                {
                    "rows": 2_000_000,
                    "scenario": "glassbox_run",
                    "memory_gb": 2,
                    "operation_seconds": 120,
                    "status": "succeeded",
                    "worker": {
                        "training_mode": "SAMPLED",
                        "rows_used": 600_000,
                        "winner": "lightgbm",
                        "primary_metric": "average_precision",
                        "validation_metrics": {"average_precision": 0.42},
                        "test_metrics": {"average_precision": 0.4},
                        "artifact_size_bytes": 1024 * 1024,
                        "timings": {"profile_and_problem_detection": 12.5},
                        "runs": [
                            {
                                "model": "dummy",
                                "validation_metrics": {"average_precision": 0.15},
                            },
                            {
                                "model": "logistic",
                                "validation_metrics": {"average_precision": 0.31},
                                "n_iter": 24,
                                "converged": True,
                            },
                            {
                                "model": "lightgbm",
                                "validation_metrics": {"average_precision": 0.32},
                            },
                        ],
                    },
                    "metrics": {"wall_seconds": 125, "peak_rss_mb": 1200},
                }
            ],
        }
    )
    assert (
        "| 2000000 | 2 | 1 | 125.000 | 120.000 | 1200.0 | 0.586 | no | 0.0 | "
        "0.000 | 0.0 | SAMPLED / 600000 | "
        "lightgbm | 0.42 | 0.4 | 1.00 | succeeded |" in report
    )
    assert "2M package-source round trip: lightgbm, 78.775 s" in report
    assert "| 2000000 | 2 | 1 | 0.150000 | 0.310000 | 24 | true | 0.320000 |" in report
    assert (
        "validation metrics exact=True, prediction sample exact=True (1000 rows)"
        in report
    )
    lines = report.splitlines()
    for index, line in enumerate(lines[:-2]):
        if (
            line.startswith("| Rows | GB | Trial | Total wall s |")
            or line.startswith("| Rows | GB | Trial | Register |")
            or line.startswith("| Rows | GB | Trial | Dummy AP |")
        ):
            expected = len(line.strip("|").split("|"))
            data_lines = lines[index + 2 :]
            for row in data_lines:
                if not row.startswith("|"):
                    break
                assert len(row.strip("|").split("|")) == expected


@pytest.mark.parametrize("failed_model", ["dummy", "logistic", "lightgbm"])
def test_end_to_end_report_keeps_failed_model_cell_aligned(
    failed_model: str,
) -> None:
    runs = []
    for name, score in (("dummy", 0.15), ("logistic", 0.33), ("lightgbm", 0.34)):
        runs.append(
            {
                "model": name,
                "status": "failed" if name == failed_model else "succeeded",
                "failure_reason": "MEMORY_LIMIT: exceeded watchdog"
                if name == failed_model
                else None,
                "validation_metrics": {}
                if name == failed_model
                else {"average_precision": score},
                "n_iter": 25 if name == "logistic" else None,
                "converged": True if name == "logistic" else None,
            }
        )
    report = render_report(
        {
            "timestamp": "test",
            "environment": {"git_commit": "test", "working_tree_dirty": False},
            "results": [
                {
                    "rows": 2_000_000,
                    "scenario": "glassbox_run",
                    "memory_gb": 3,
                    "operation_seconds": 1,
                    "status": "succeeded",
                    "worker": {
                        "training_mode": "SAMPLED",
                        "rows_used": 500_000,
                        "winner": "lightgbm",
                        "primary_metric": "average_precision",
                        "validation_metrics": {"average_precision": 0.34},
                        "test_metrics": {"average_precision": 0.33},
                        "runs": runs,
                    },
                    "metrics": {"wall_seconds": 1, "peak_rss_mb": 1000},
                }
            ],
        }
    )
    lines = report.splitlines()
    marker = next(
        index
        for index, line in enumerate(lines)
        if line.startswith("| Rows | GB | Trial | Dummy AP |")
    )
    header_cells = len(lines[marker].strip("|").split("|"))
    row = lines[marker + 2]
    cells = [cell.strip() for cell in row.strip("|").split("|")]
    assert len(cells) == header_cells
    failed_cell = {"dummy": 3, "logistic": 4, "lightgbm": 7}[failed_model]
    assert cells[failed_cell] == "failed: MEMORY_LIMIT"
    for model, cell in (("dummy", 3), ("logistic", 4), ("lightgbm", 7)):
        if model != failed_model:
            assert cells[cell] != "failed: MEMORY_LIMIT"
