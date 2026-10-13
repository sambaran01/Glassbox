import json
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
from benchmarks.generate import generate

from glassbox.artifacts.generator import generate_search_source
from glassbox.core.budget import ResourceBudget
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef
from glassbox.orchestration.runner import RunnerFailure, run_subprocess


def test_generation_is_deterministic(tmp_path: Path) -> None:
    output = tmp_path / "repeat.parquet"
    generate(rows=5_000, cols=48, out=output, seed=9, chunk_rows=1_000)
    first = pq.read_table(output)
    generate(rows=5_000, cols=48, out=output, seed=9, chunk_rows=1_000)
    second = pq.read_table(output)
    assert first.equals(second)


def test_smaller_dataset_is_prefix_of_larger_dataset(tmp_path: Path) -> None:
    smaller = tmp_path / "small.parquet"
    larger = tmp_path / "large.parquet"
    generate(rows=2_000, cols=47, out=smaller, seed=17, chunk_rows=1_000)
    generate(rows=5_000, cols=47, out=larger, seed=17, chunk_rows=1_000)
    small_table = pq.read_table(smaller)
    large_prefix = pq.read_table(larger).slice(0, 2_000)
    assert small_table.equals(large_prefix)


def test_metadata_matches_parquet_schema_and_requested_cols(tmp_path: Path) -> None:
    output = tmp_path / "nested" / "sample.parquet"
    generate(rows=2_500, cols=47, out=output, chunk_rows=1_000)
    table = pq.read_table(output)
    metadata = json.loads(Path(f"{output}.meta.json").read_text(encoding="utf-8"))
    assert metadata["rows"] == table.num_rows == 2_500
    assert metadata["cols"] == table.num_columns == 47
    assert metadata["requested_cols"] == 47
    assert list(metadata["columns"]) == table.column_names
    parquet = pq.ParquetFile(output)
    assert parquet.metadata.num_row_groups == 3


def test_identifiers_constant_and_near_constant_values(tmp_path: Path) -> None:
    output = tmp_path / "values.parquet"
    generate(rows=5_000, cols=50, out=output, chunk_rows=1_000)
    table = pq.read_table(output)
    customer_ids = table["customer_id"].to_numpy()
    assert len(np.unique(customer_ids)) == 5_000
    assert len(table["constant_value"].unique()) == 1
    near_constant = table["near_constant_value"].to_numpy()
    assert np.count_nonzero(near_constant == 1.0) / len(near_constant) >= 0.995


def test_generated_search_timeout_cleans_candidate_process_tree(
    tmp_path: Path,
) -> None:
    import psutil

    source_dir = tmp_path / "source"
    candidate_dir = source_dir / "candidates" / "fake" / "round_1"
    candidate_dir.mkdir(parents=True)
    (source_dir / "search.py").write_text(generate_search_source(), encoding="utf-8")
    marker = tmp_path / "grandchild.pid"
    child_code = (
        f"import os,time; open({str(marker)!r}, 'w').write(str(os.getpid())); "
        "time.sleep(30)"
    )
    candidate_code = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable, '-c', {child_code!r}]); "
        "time.sleep(30)"
    )
    (candidate_dir / "training.py").write_text(candidate_code, encoding="utf-8")
    (candidate_dir / "evaluation.py").write_text(
        "raise SystemExit(1)\n", encoding="utf-8"
    )
    plan = {
        "candidate_order": ["fake"],
        "candidates": {
            "fake": {
                "stages": [
                    {
                        "directory": "candidates/fake/round_1",
                        "estimated_peak_bytes": 1,
                    }
                ]
            }
        },
        "fractions": [1.0],
        "reduction_factor": 2,
        "metric": "average_precision",
        "direction": "maximize",
        "dataset_fingerprint": "test-fingerprint",
        "split_spec": {},
        "search_spec": {},
        "candidate_eligibility": {"fake": {"status": "eligible"}},
        "final_refit_policy": "no extra refit",
        "candidate_timeout_seconds": 0.5,
    }
    (source_dir / "search-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    dataset = tmp_path / "external.parquet"
    dataset.write_bytes(b"unused by injected candidate")
    output = tmp_path / "search-out"
    with pytest.raises(RunnerFailure) as failure:
        run_subprocess(
            [
                sys.executable,
                "-B",
                str(source_dir / "search.py"),
                "--data",
                str(dataset),
                "--out",
                str(output),
                "--memory-gb",
                "2",
                "--time-minutes",
                "1",
                "--threads",
                "1",
            ],
            cwd=source_dir,
            env={"PYTHONDONTWRITEBYTECODE": "1"},
            timeout=10,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )
    assert failure.value.result.exit_code == 1
    assert marker.is_file()
    child_pid = int(marker.read_text(encoding="utf-8"))
    time.sleep(0.1)
    assert not psutil.pid_exists(child_pid)
    results = json.loads((output / "search-results.json").read_text(encoding="utf-8"))
    assert results["rounds"][0]["candidates"]["fake"]["status"] == "TIMED_OUT"


def test_generated_search_records_corrupt_candidate_output(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    candidate_dir = source_dir / "candidates" / "fake" / "round_1"
    candidate_dir.mkdir(parents=True)
    (source_dir / "search.py").write_text(generate_search_source(), encoding="utf-8")
    (candidate_dir / "training.py").write_text(
        "raise SystemExit(0)\n", encoding="utf-8"
    )
    plan = {
        "candidate_order": ["fake"],
        "candidates": {
            "fake": {
                "stages": [
                    {
                        "directory": "candidates/fake/round_1",
                        "estimated_peak_bytes": 1,
                    }
                ]
            }
        },
        "fractions": [1.0],
        "reduction_factor": 2,
        "metric": "average_precision",
        "direction": "maximize",
        "dataset_fingerprint": "test-fingerprint",
        "split_spec": {},
        "search_spec": {},
        "candidate_eligibility": {"fake": {"status": "eligible"}},
        "final_refit_policy": "no extra refit",
        "candidate_timeout_seconds": 5,
    }
    (source_dir / "search-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    dataset = tmp_path / "external.parquet"
    dataset.write_bytes(b"unused by injected candidate")
    output = tmp_path / "search-out"
    with pytest.raises(RunnerFailure) as failure:
        run_subprocess(
            [
                sys.executable,
                "-B",
                str(source_dir / "search.py"),
                "--data",
                str(dataset),
                "--out",
                str(output),
                "--memory-gb",
                "2",
                "--time-minutes",
                "1",
                "--threads",
                "1",
            ],
            cwd=source_dir,
            env={"PYTHONDONTWRITEBYTECODE": "1"},
            timeout=10,
            budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
        )
    assert failure.value.result.exit_code == 1
    results = json.loads((output / "search-results.json").read_text(encoding="utf-8"))
    candidate = results["rounds"][0]["candidates"]["fake"]
    assert results["status"] == "FAILED"
    assert candidate["status"] == "FAILED"
    assert candidate["failure_category"] == "CORRUPT_OUTPUT"
    assert candidate["error"].startswith("could not read candidate output:")


def test_generated_search_recovers_after_nonzero_candidate_exit(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    bad_dir = source_dir / "candidates" / "bad" / "round_1"
    good_dir = source_dir / "candidates" / "good" / "round_1"
    bad_dir.mkdir(parents=True)
    good_dir.mkdir(parents=True)
    (source_dir / "search.py").write_text(generate_search_source(), encoding="utf-8")
    (bad_dir / "training.py").write_text("raise SystemExit(17)\n", encoding="utf-8")
    good_training = """import json
import sys
from pathlib import Path
out = Path(sys.argv[sys.argv.index('--out') + 1])
out.mkdir(parents=True, exist_ok=True)
(out / 'metrics.json').write_text(json.dumps({
    'validation': {'average_precision': 0.5},
}))
(out / 'run_info.json').write_text(json.dumps({
    'rows_used': 10,
    'hash_check': 'verified',
}))
"""
    good_evaluation = """import json
import sys
from pathlib import Path
out = Path(sys.argv[sys.argv.index('--out') + 1])
metrics = {'validation': {'average_precision': 0.5}, 'test': {'average_precision': 0.5}}
(out / 'metrics.json').write_text(json.dumps(metrics))
"""
    (good_dir / "training.py").write_text(good_training, encoding="utf-8")
    for candidate_dir in (bad_dir, good_dir):
        (candidate_dir / "evaluation.py").write_text(good_evaluation, encoding="utf-8")
    plan = {
        "candidate_order": ["bad", "good"],
        "candidates": {
            name: {
                "stages": [
                    {
                        "directory": f"candidates/{name}/round_1",
                        "estimated_peak_bytes": 1,
                    }
                ]
            }
            for name in ("bad", "good")
        },
        "fractions": [1.0],
        "reduction_factor": 2,
        "metric": "average_precision",
        "direction": "maximize",
        "dataset_fingerprint": "test-fingerprint",
        "split_spec": {},
        "search_spec": {},
        "candidate_eligibility": {
            "bad": {"status": "eligible"},
            "good": {"status": "eligible"},
        },
        "final_refit_policy": "no extra refit",
        "candidate_timeout_seconds": 5,
    }
    (source_dir / "search-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    dataset = tmp_path / "external.parquet"
    dataset.write_bytes(b"unused by injected candidates")
    output = tmp_path / "search-out"
    completed = run_subprocess(
        [
            sys.executable,
            "-B",
            str(source_dir / "search.py"),
            "--data",
            str(dataset),
            "--out",
            str(output),
            "--memory-gb",
            "2",
            "--time-minutes",
            "1",
            "--threads",
            "1",
        ],
        cwd=source_dir,
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        timeout=10,
        budget=ResourceBudget(memory_gb=2, threads=1, time_minutes=1),
    )
    assert completed.exit_code == 0
    results = json.loads((output / "search-results.json").read_text(encoding="utf-8"))
    failed = results["rounds"][0]["candidates"]["bad"]
    assert results["status"] == "succeeded"
    assert results["selected_candidate"] == "good"
    assert failed["status"] == "FAILED"
    assert failed["failure_category"] == "NONZERO_EXIT"
    assert failed["error"] == "candidate process exited with code 17"


def test_null_rates_match_ground_truth_with_tolerance(tmp_path: Path) -> None:
    output = tmp_path / "nulls.parquet"
    generate(rows=5_000, cols=50, out=output, seed=31, chunk_rows=1_000)
    table = pq.read_table(output)
    metadata = json.loads(Path(f"{output}.meta.json").read_text(encoding="utf-8"))
    for name, info in metadata["columns"].items():
        actual_rate = table[name].null_count / table.num_rows
        assert abs(actual_rate - info["null_rate"]) <= 0.04, name


def test_binary_target_leak_and_temporal_leakage(tmp_path: Path) -> None:
    output = tmp_path / "binary.parquet"
    generate(rows=5_000, cols=50, out=output, seed=23, chunk_rows=1_000)
    table = pq.read_table(output)
    target = table["churn"].to_numpy()
    refunds = table["refund_status"].to_numpy(zero_copy_only=False)
    valid = ~table["refund_status"].is_null().to_numpy()
    assert 0.11 <= target.mean() <= 0.19
    assert np.mean(target[valid] == refunds[valid]) >= 0.9
    event_dates = table["event_date"].to_numpy()
    post_dates = table["post_event_date"].to_numpy()
    valid_dates = (target == 1) & ~np.isnat(event_dates) & ~np.isnat(post_dates)
    assert np.all(post_dates[valid_dates] > event_dates[valid_dates])


def test_regression_target_is_skewed_and_refund_is_derived_from_price(
    tmp_path: Path,
) -> None:
    output = tmp_path / "regression.parquet"
    generate(
        rows=5_000,
        cols=44,
        out=output,
        seed=13,
        task="regression",
        chunk_rows=1_000,
    )
    table = pq.read_table(output)
    price = table["price"].to_numpy()
    refunds = table["refund_status"].to_numpy(zero_copy_only=False)
    valid = ~table["refund_status"].is_null().to_numpy()
    assert price.min() > 0
    assert float(np.quantile(price, 0.9)) > float(np.median(price))
    assert np.corrcoef(price[valid], refunds[valid])[0, 1] > 0.3


def test_low_cols_keeps_all_special_columns(tmp_path: Path) -> None:
    output = tmp_path / "minimum.parquet"
    generate(rows=10, cols=5, out=output, chunk_rows=10)
    metadata = json.loads(Path(f"{output}.meta.json").read_text(encoding="utf-8"))
    table = pq.read_table(output)
    assert table.num_columns == len(metadata["columns"]) > 5
    assert metadata["requested_cols"] == 5


def test_duplicate_feature_rows_exist_within_each_chunk(tmp_path: Path) -> None:
    output = tmp_path / "duplicates.parquet"
    generate(rows=2_000, cols=44, out=output, chunk_rows=1_000)
    parquet = pq.ParquetFile(output)
    for row_group_index in range(parquet.num_row_groups):
        rows = parquet.read_row_group(row_group_index).drop(["customer_id"]).to_pylist()
        row_keys = [tuple(row.values()) for row in rows]
        assert len(set(row_keys)) < len(row_keys)


def test_dataset_can_be_read_by_duckdb_engine(tmp_path: Path) -> None:
    output = tmp_path / "duckdb.parquet"
    generate(rows=1_250, cols=46, out=output, chunk_rows=500)
    with DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=1, time_minutes=1), tmp_path
    ) as engine:
        ref = DatasetRef(path=output)
        assert engine.row_count(ref) == 1_250
        assert len(engine.schema(ref)) == 46


@pytest.mark.slow
def test_default_chunk_size_generates_one_hundred_thousand_rows(
    tmp_path: Path,
) -> None:
    output = tmp_path / "slow.parquet"
    generate(rows=100_000, cols=44, out=output)
    parquet = pq.ParquetFile(output)
    assert parquet.metadata.num_rows == 100_000
    assert parquet.metadata.num_row_groups == 1
