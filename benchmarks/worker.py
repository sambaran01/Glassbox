"""Run exactly one DuckDB scan scenario and emit one JSON result line."""

from __future__ import annotations

import argparse
import json
import tempfile
import threading
import time
from contextlib import ExitStack
from pathlib import Path

import psutil
import pyarrow as pa
import pyarrow.parquet as pq

from benchmarks.eda_scenarios import run_eda_scenario
from benchmarks.harness import SAMPLE_INTERVAL_SECONDS
from benchmarks.modeling_scenarios import run_modeling_scenario
from benchmarks.scenarios import SCENARIOS
from benchmarks.split_scenarios import run_split_scenario
from benchmarks.training_scenarios import run_train_model
from glassbox.core.budget import ResourceBudget
from glassbox.core.errors import GlassboxError
from glassbox.core.settings import Settings
from glassbox.engine.duckdb_engine import DuckDBEngine
from glassbox.engine.types import DatasetRef, DuplicateCount
from glassbox.experiments.run_experiment import run_experiment
from glassbox.ingest.hashing import dataset_hash, source_sha256
from glassbox.ingest.registry import ingest_dataset
from glassbox.ledger import InMemoryLedgerStore, Ledger
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore
from glassbox.orchestration.register import register_ingested_dataset
from glassbox.orchestration.runner import run_subprocess
from glassbox.profiling import (
    ClassifierConfig,
    ProfilerConfig,
    classify_columns,
    profile_dataset,
)
from glassbox.profiling.ledgering import write_classification_ledger
from glassbox.profiling.timing import StageTiming, measure_stage
from glassbox.storage.local import LocalDatasetStorage

MIB = 1024 * 1024
SPILL_THRESHOLD_BYTES = MIB
INGEST_SCENARIOS = {"ingest_csv", "ingest_csv_real", "dataset_hash"}
EDA_SCENARIOS = {
    "eda_numerical",
    "eda_categorical",
    "eda_datetime",
    "eda_target",
    "eda_quality",
    "eda_correlation",
    "eda_leakage",
    "eda_advanced",
    "eda_all",
}
SPLIT_SCENARIOS = {"split_temporal", "split_group"}
META_ROLE_TO_CLASSIFIER = {
    "identifier": "IDENTIFIER",
    "numerical": "NUMERICAL",
    "categorical": "CATEGORICAL",
    "high_cardinality": "HIGH_CARDINALITY",
    "boolean": "BOOLEAN",
    "datetime": "DATETIME",
    "constant": "CONSTANT",
    "near_constant": "NEAR_CONSTANT",
    "leaky": "BOOLEAN",
    "temporal_leaky": "DATETIME",
    "target": "TARGET",
}


class _CountingEngine:
    """Delegate engine calls while counting aggregate queries."""

    def __init__(self, engine: DuckDBEngine) -> None:
        self._engine = engine
        self.aggregate_queries = 0
        self.query_count = 0
        self.timings: dict[str, StageTiming] = {}

    def __getattr__(self, name: str) -> object:
        return getattr(self._engine, name)

    def aggregate(self, dataset: DatasetRef, specs: list[object]) -> pa.Table:
        self.aggregate_queries += 1
        self.query_count += 1
        with measure_stage(self.timings, f"engine_aggregate_{self.aggregate_queries}"):
            return self._engine.aggregate(dataset, specs)  # type: ignore[arg-type]

    def schema(self, dataset: DatasetRef) -> list[tuple[str, str]]:
        self.query_count += 1
        with measure_stage(self.timings, "engine_schema"):
            return self._engine.schema(dataset)

    def row_count(self, dataset: DatasetRef) -> int:
        self.query_count += 1
        with measure_stage(self.timings, "engine_row_count"):
            return self._engine.row_count(dataset)

    def top_values(self, dataset: DatasetRef, column: str, k: int) -> pa.Table:
        self.query_count += 1
        with measure_stage(self.timings, f"engine_top_values:{column}"):
            return self._engine.top_values(dataset, column, k)

    def top_value_share(self, dataset: DatasetRef, column: str) -> float:
        self.query_count += 1
        with measure_stage(self.timings, f"engine_top_value_share:{column}"):
            return self._engine.top_value_share(dataset, column)

    def histogram(
        self, dataset: DatasetRef, column: str, bins: int, lo: float, hi: float
    ) -> pa.Table:
        self.query_count += 1
        return self._engine.histogram(dataset, column, bins, lo, hi)

    def outlier_counts(
        self, dataset: DatasetRef, column: str, bounds: list[tuple[float, float]]
    ) -> pa.Table:
        self.query_count += 1
        return self._engine.outlier_counts(dataset, column, bounds)

    def mad(self, dataset: DatasetRef, column: str, median: float) -> float | None:
        self.query_count += 1
        return self._engine.mad(dataset, column, median)

    def category_stats(
        self, dataset: DatasetRef, column: str, top_k: int, rare_threshold: int
    ) -> pa.Table:
        self.query_count += 1
        return self._engine.category_stats(dataset, column, top_k, rare_threshold)

    def category_stats_sample(
        self,
        dataset: DatasetRef,
        column: str,
        top_k: int,
        rare_threshold: int,
        fraction: float,
        seed: int,
        stratify_on: str | None = None,
    ) -> pa.Table:
        self.query_count += 1
        return self._engine.category_stats_sample(
            dataset, column, top_k, rare_threshold, fraction, seed, stratify_on
        )

    def duplicate_row_count(
        self, dataset: DatasetRef, columns: list[str] | None = None
    ) -> DuplicateCount:
        self.query_count += 1
        stage = (
            "engine_duplicate_row_count:full"
            if columns is None
            else "engine_duplicate_row_count:excluded_columns"
        )
        with measure_stage(self.timings, stage):
            return self._engine.duplicate_row_count(dataset, columns)

    def sample(
        self,
        dataset: DatasetRef,
        fraction: float,
        seed: int,
        stratify_on: str | None = None,
    ) -> pa.Table:
        self.query_count += 1
        with measure_stage(self.timings, "engine_sample"):
            return self._engine.sample(dataset, fraction, seed, stratify_on)

    def to_arrow(
        self,
        dataset: DatasetRef,
        columns: list[str] | None = None,
        limit: int | None = None,
    ) -> pa.Table:
        self.query_count += 1
        with measure_stage(self.timings, "engine_to_arrow"):
            return self._engine.to_arrow(dataset, columns, limit)


def _profile_once(
    engine: _CountingEngine,
    dataset: DatasetRef,
    budget: ResourceBudget,
    cache: LocalDatasetStorage,
    identity: str,
    run_id: str,
    *,
    force: bool = False,
) -> tuple[dict[str, object], list[object]]:
    ledger = Ledger(InMemoryLedgerStore(), run_id)
    started = time.perf_counter()
    query_start = engine.query_count
    engine.timings = {}
    profile_result = profile_dataset(
        engine,
        dataset,
        ledger,
        ProfilerConfig(),
        budget,
        storage=cache,
        dataset_hash=identity,
        force=force,
    )
    stage_timings = dict(profile_result.timings)
    with measure_stage(stage_timings, "classification_and_datetime_parsing"):
        classifications = classify_columns(
            profile_result,
            ClassifierConfig(),
            target="churn"
            if any(item.name == "churn" for item in profile_result.column_profiles)
            else "price",
            engine=engine,
            dataset_ref=dataset,
            storage=cache,
            timings=stage_timings,
        )
    with measure_stage(stage_timings, "classification_ledger_writing"):
        final_profile = write_classification_ledger(
            ledger,
            profile_result,
            classifications,
            engine,
            dataset,
            storage=cache,
            timings=stage_timings,
        )
    stage_timings.update(
        {f"{name}_engine_call": value for name, value in engine.timings.items()}
    )
    final_profile = final_profile.model_copy(update={"timings": stage_timings})
    elapsed = time.perf_counter() - started
    result: dict[str, object] = {
        "rows_processed": final_profile.rows,
        "columns": final_profile.columns,
        "profile_seconds": elapsed,
        "aggregate_queries": engine.aggregate_queries,
        "queries": engine.query_count - query_start,
        "timings": {
            name: timing.model_dump(mode="json")
            for name, timing in final_profile.timings.items()
        },
        "role_counts": {
            role: sum(item.role.value == role for item in classifications)
            for role in sorted({item.role.value for item in classifications})
        },
        "duplicate_summary": final_profile.duplicates.model_dump(mode="json"),
        "classifications": [item.model_dump(mode="json") for item in classifications],
    }
    return result, classifications


def _run_profile_scenario(
    args: argparse.Namespace, temp_path: Path, cache_home: Path
) -> int:
    dataset = DatasetRef(path=args.dataset)
    process = psutil.Process()
    rss_start_mb = process.memory_info().rss / MIB
    budget = ResourceBudget(
        memory_gb=args.memory_gb, threads=args.threads, time_minutes=24 * 60
    )
    cache = LocalDatasetStorage(cache_home)
    identity = source_sha256(args.dataset)
    duckdb_temp = temp_path / "duckdb-tmp"
    duckdb_temp.mkdir(parents=True, exist_ok=True)
    monitor = SpillMonitor(temp_path, temp_directory_name="duckdb-tmp")
    try:
        with DuckDBEngine(
            budget,
            duckdb_temp,
            settings=Settings(duckdb_memory_fraction=args.duckdb_memory_fraction),
        ) as raw_engine:
            engine = _CountingEngine(raw_engine)
            monitor.start()
            first, classes = _profile_once(
                engine, dataset, budget, cache, identity, "profile-first"
            )
            first_queries = engine.aggregate_queries
            first_call_count = engine.query_count
            cache_started = time.perf_counter()
            cached, _ = _profile_once(
                engine, dataset, budget, cache, identity, "profile-cache"
            )
            cache_seconds = time.perf_counter() - cache_started
            cache_queries = engine.aggregate_queries - first_queries
            cache_call_count = engine.query_count - first_call_count
        monitor.stop()
        rss_end_mb = process.memory_info().rss / MIB
        sidecar_path = Path(f"{args.dataset}.meta.json")
        disagreements: list[dict[str, str]] = []
        comparisons = 0
        if sidecar_path.is_file():
            sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
            intended = sidecar.get("columns", {})
            by_name = {item.name: item.role.value for item in classes}
            for name, detail in intended.items():
                expected = META_ROLE_TO_CLASSIFIER.get(str(detail.get("role")))
                if expected is None:
                    continue
                comparisons += 1
                actual = by_name.get(name, "MISSING")
                if actual != expected:
                    disagreements.append(
                        {"column": name, "expected": expected, "actual": actual}
                    )
        result = {
            **first,
            "scenario": "profile",
            "status": "succeeded",
            "spill_detected": monitor.spilled,
            "spill_bytes_peak": monitor.peak_bytes,
            "peak_temp_dir_mb": monitor.peak_temp_dir_mb,
            "cache_hit_seconds": cache_seconds,
            "cache_hit_aggregate_queries": cache_queries,
            "cache_hit_queries": cache_call_count,
            "cache_hit_rows_processed": cached["rows_processed"],
            "ground_truth_comparisons": comparisons,
            "ground_truth_disagreements": disagreements,
            "rss_start_mb": rss_start_mb,
            "rss_end_mb": rss_end_mb,
            "arrow_allocated_bytes_end": pa.total_allocated_bytes(),
            "arrow_pool_max_bytes": pa.default_memory_pool().max_memory(),
        }
        print(json.dumps(result, default=str, separators=(",", ":")))
        return 0
    except Exception:
        monitor.stop()
        raise


class SpillMonitor:
    """Track the largest temporary spill footprint observed during a scenario."""

    def __init__(
        self,
        directory: Path,
        interval: float = SAMPLE_INTERVAL_SECONDS,
        temp_directory_name: str | None = None,
    ) -> None:
        self.directory = directory
        self.interval = interval
        self.temp_directory_name = temp_directory_name
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._poll, daemon=True)
        self.peak_bytes = 0
        self._started = False

    @property
    def peak_temp_dir_mb(self) -> float:
        return self.peak_bytes / MIB

    @property
    def spilled(self) -> bool:
        return self.peak_bytes > SPILL_THRESHOLD_BYTES

    def start(self) -> None:
        self._thread.start()
        self._started = True

    def stop(self) -> None:
        if not self._started:
            self.peak_bytes = max(self.peak_bytes, self._directory_bytes())
            return
        self._stop.set()
        self._thread.join()
        self._started = False
        self.peak_bytes = max(self.peak_bytes, self._directory_bytes())

    def _poll(self) -> None:
        while not self._stop.wait(self.interval):
            self.peak_bytes = max(self.peak_bytes, self._directory_bytes())

    def _directory_bytes(self) -> int:
        total = 0
        try:
            directories = (
                [
                    path
                    for path in self.directory.rglob(self.temp_directory_name)
                    if path.is_dir()
                ]
                if self.temp_directory_name is not None
                else [self.directory]
            )
            for directory in directories:
                for path in directory.rglob("*"):
                    if not path.is_file():
                        continue
                    try:
                        total += path.stat().st_size
                    except OSError:
                        continue
        except OSError:
            return total
        return total


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario",
        choices=(
            *SCENARIOS,
            "profile",
            "plan",
            "load_features",
            "fit_transform",
            "plan_end_to_end",
            "train_model",
            "glassbox_run",
            "successive_halving",
            *sorted(EDA_SCENARIOS),
            *sorted(SPLIT_SCENARIOS),
            *sorted(INGEST_SCENARIOS),
        ),
        required=True,
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--memory-gb", type=float, required=True)
    parser.add_argument("--duckdb-memory-fraction", type=float, default=0.7)
    parser.add_argument("--threads", type=int, required=True)
    parser.add_argument("--family", choices=("linear", "gbdt"), default="linear")
    parser.add_argument("--model", choices=("dummy", "logistic", "lightgbm"))
    parser.add_argument("--profile-cache-dir", type=Path)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    monitor: SpillMonitor | None = None
    try:
        if args.scenario in INGEST_SCENARIOS:
            return _run_ingest_scenario(args)
        if args.scenario in {"glassbox_run", "successive_halving"}:
            return _run_glassbox_scenario(args)
        with ExitStack() as stack:
            temp = stack.enter_context(
                tempfile.TemporaryDirectory(
                    prefix="glassbox-duckdb-", dir=args.dataset.resolve().parent
                )
            )
            temp_path = Path(temp)
            cache_home = args.profile_cache_dir
            if cache_home is None:
                cache_home = Path(
                    stack.enter_context(
                        tempfile.TemporaryDirectory(
                            prefix="glassbox-worker-cache-",
                            dir=temp_path.parent,
                        )
                    )
                )
            if args.scenario == "profile":
                return _run_profile_scenario(args, temp_path, cache_home)
            duckdb_temp = temp_path / "duckdb-tmp"
            duckdb_temp.mkdir(parents=True, exist_ok=True)
            monitor = SpillMonitor(temp_path, temp_directory_name="duckdb-tmp")
            ref = DatasetRef(path=args.dataset)
            budget = ResourceBudget(
                memory_gb=args.memory_gb,
                threads=args.threads,
                time_minutes=24 * 60,
            )
            with DuckDBEngine(
                budget,
                duckdb_temp,
                settings=Settings(duckdb_memory_fraction=args.duckdb_memory_fraction),
            ) as engine:
                monitor.start()
                if args.scenario in EDA_SCENARIOS:
                    cache = LocalDatasetStorage(cache_home)
                    result = run_eda_scenario(
                        args.scenario, engine, ref, budget, cache.home, target=None
                    )
                    monitor.stop()
                    result.update(
                        {
                            "spill_detected": monitor.spilled,
                            "spill_bytes_peak": monitor.peak_bytes,
                            "peak_temp_dir_mb": monitor.peak_temp_dir_mb,
                        }
                    )
                    print(json.dumps(result, default=str, separators=(",", ":")))
                    return 0
                if args.scenario in SPLIT_SCENARIOS:
                    result = run_split_scenario(args.scenario, ref.path)
                    monitor.stop()
                    result.update(
                        {
                            "spill_detected": monitor.spilled,
                            "spill_bytes_peak": monitor.peak_bytes,
                            "peak_temp_dir_mb": monitor.peak_temp_dir_mb,
                        }
                    )
                    print(json.dumps(result, default=str, separators=(",", ":")))
                    return 0
                if args.scenario in {
                    "plan",
                    "load_features",
                    "fit_transform",
                    "plan_end_to_end",
                }:
                    cache = LocalDatasetStorage(cache_home)
                    result = run_modeling_scenario(
                        args.scenario,
                        engine,
                        ref,
                        args.family,
                        budget,
                        cache,
                    )
                    monitor.stop()
                    result.update(
                        {
                            "status": result.get("status", "succeeded"),
                            "spill_detected": monitor.spilled,
                            "spill_bytes_peak": monitor.peak_bytes,
                            "peak_temp_dir_mb": monitor.peak_temp_dir_mb,
                        }
                    )
                    print(json.dumps(result, default=str, separators=(",", ":")))
                    return 0

                if args.scenario == "train_model":
                    cache = LocalDatasetStorage(cache_home)
                    if args.model is None:
                        raise ValueError("train_model requires --model")
                    result = run_train_model(
                        engine, ref, args.model, budget, cache, temp_dir=temp_path
                    )
                    monitor.stop()
                    result.update(
                        {
                            "status": "succeeded",
                            "spill_detected": monitor.spilled,
                            "spill_bytes_peak": monitor.peak_bytes,
                            "peak_temp_dir_mb": monitor.peak_temp_dir_mb,
                        }
                    )
                    print(json.dumps(result, default=str, separators=(",", ":")))
                    return 0
                result = SCENARIOS[args.scenario](engine, ref)
            monitor.stop()
            result.update(
                {
                    "scenario": args.scenario,
                    "status": "succeeded",
                    "spill_detected": monitor.spilled,
                    "spill_bytes_peak": monitor.peak_bytes,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb,
                }
            )
            print(json.dumps(result, default=str, separators=(",", ":")))
            return 0
    except GlassboxError as exc:
        if monitor is not None:
            monitor.stop()
        print(
            json.dumps(
                {
                    "rows_processed": 0,
                    "status": "failed_typed",
                    "error_reason": exc.reason.value,
                    "error": str(exc),
                    "spill_detected": monitor.spilled if monitor else False,
                    "spill_bytes_peak": monitor.peak_bytes if monitor else 0,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb if monitor else 0.0,
                },
                separators=(",", ":"),
            )
        )
        return 1
    except Exception as exc:
        if monitor is not None:
            monitor.stop()
        print(
            json.dumps(
                {
                    "scenario": args.scenario,
                    "status": "failed",
                    "rows_processed": 0,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "spill_detected": monitor.spilled if monitor else False,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb if monitor else 0.0,
                },
                separators=(",", ":"),
            )
        )
        return 1


def _run_glassbox_scenario(args: argparse.Namespace) -> int:
    """Measure the actual generated-code orchestration path in an isolated home."""
    sidecar = Path(f"{args.dataset}.meta.json")
    metadata = json.loads(sidecar.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(
        prefix="glassbox-e2e-", dir=args.dataset.resolve().parent
    ) as temporary:
        home = Path(temporary)
        settings = Settings(
            home=home,
            duckdb_memory_fraction=args.duckdb_memory_fraction,
            max_input_gb=20,
        )
        budget = ResourceBudget(
            memory_gb=args.memory_gb, threads=args.threads, time_minutes=120
        )
        with SQLiteMetadataStore(home / "glassbox.db") as metadata_store:
            from glassbox.modeling.search import SearchSpec

            is_search = args.scenario == "successive_halving"
            result = run_experiment(
                args.dataset,
                target=str(metadata["target"]),
                metadata=metadata_store,
                settings=settings,
                budget=budget,
                runner=run_subprocess,
                register=lambda store, report, uri: register_ingested_dataset(
                    store, report, storage_uri=uri
                ),
                excludes=["refund_status", "post_event_date"],
                models=(
                    [
                        "dummy",
                        "logistic",
                        "lightgbm",
                        "random_forest",
                        "hist_gradient_boosting",
                    ]
                    if is_search
                    else None
                ),
                search_spec=SearchSpec(
                    strategy="successive_halving" if is_search else "existing",
                    initial_fraction=0.1,
                    reduction_factor=2,
                    max_rounds=3,
                    max_candidates=5,
                    bootstrap_repetitions=100,
                    seed=42,
                ),
                seed=42,
            )
            experiment_runs = metadata_store.list_runs(result["experiment_id"])
    output = {
        "scenario": args.scenario,
        "status": "succeeded",
        "rows_processed": metadata["rows"],
        "operation_seconds": result["elapsed_seconds"],
        "training_mode": result["training_mode"],
        "rows_used": result["training_rows_used"],
        "primary_metric": result["primary_metric"],
        "winner": result["winner"],
        "validation_metrics": next(
            item["validation_metrics"]
            for item in result["runs"]
            if item["model"] == result["winner"]
        ),
        "test_metrics": result["test_metrics"],
        "artifact_size_bytes": result["package_size_bytes"],
        "runs": result["runs"],
        "experiment_runs": experiment_runs,
        "timings": result.get("timings", {}),
    }
    print(json.dumps(output, default=str, separators=(",", ":")))
    return 0


def _run_ingest_scenario(args: argparse.Namespace) -> int:
    """Measure one ingestion or content-hash operation in this process."""
    if args.scenario == "dataset_hash":
        try:
            rows = pq.ParquetFile(args.dataset).metadata.num_rows
            process = psutil.Process()
            rss_start_mb = process.memory_info().rss / MIB
            started = time.perf_counter()
            identity = dataset_hash(args.dataset)
            hash_seconds = time.perf_counter() - started
            rss_end_mb = process.memory_info().rss / MIB
            print(
                json.dumps(
                    {
                        "scenario": args.scenario,
                        "status": "succeeded",
                        "rows_processed": rows,
                        "dataset_hash": identity,
                        "hash_seconds": hash_seconds,
                        "rss_start_mb": rss_start_mb,
                        "rss_end_mb": rss_end_mb,
                        "arrow_allocated_bytes_end": pa.total_allocated_bytes(),
                        "arrow_pool_max_bytes": pa.default_memory_pool().max_memory(),
                        "peak_temp_dir_mb": 0.0,
                        "spill_detected": False,
                    },
                    separators=(",", ":"),
                )
            )
            return 0
        except Exception as exc:
            print(
                json.dumps(
                    {
                        "scenario": args.scenario,
                        "status": "failed",
                        "rows_processed": 0,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    },
                    separators=(",", ":"),
                )
            )
            return 1

    monitor: SpillMonitor | None = None
    try:
        with tempfile.TemporaryDirectory(prefix="glassbox-ingest-") as home:
            settings = Settings(
                home=Path(home),
                duckdb_memory_fraction=args.duckdb_memory_fraction,
                _env_file=None,
            )
            budget = ResourceBudget(
                memory_gb=args.memory_gb,
                threads=args.threads,
                time_minutes=24 * 60,
            )
            monitor = SpillMonitor(
                settings.home / "tmp", temp_directory_name="duckdb-tmp"
            )
            monitor.start()
            report = ingest_dataset(
                args.dataset,
                LocalDatasetStorage(settings.home),
                settings,
                budget,
            )
            monitor.stop()
            print(
                json.dumps(
                    {
                        "scenario": args.scenario,
                        "status": "succeeded",
                        "rows_processed": report.rows,
                        "seconds": report.seconds,
                        "csv_size_bytes": report.source_size_bytes,
                        "parquet_size_bytes": report.size_bytes,
                        "dataset_hash": report.dataset_hash,
                        "spill_detected": monitor.spilled,
                        "spill_bytes_peak": monitor.peak_bytes,
                        "peak_temp_dir_mb": monitor.peak_temp_dir_mb,
                    },
                    separators=(",", ":"),
                )
            )
            return 0
    except GlassboxError as exc:
        if monitor is not None:
            monitor.stop()
        print(
            json.dumps(
                {
                    "scenario": args.scenario,
                    "status": "failed_typed",
                    "rows_processed": 0,
                    "error_reason": exc.reason.value,
                    "error": str(exc),
                    "spill_detected": monitor.spilled if monitor else False,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb if monitor else 0.0,
                },
                separators=(",", ":"),
            )
        )
        return 1
    except Exception as exc:
        if monitor is not None:
            monitor.stop()
        print(
            json.dumps(
                {
                    "scenario": args.scenario,
                    "status": "failed",
                    "rows_processed": 0,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "spill_detected": monitor.spilled if monitor else False,
                    "peak_temp_dir_mb": monitor.peak_temp_dir_mb if monitor else 0.0,
                },
                separators=(",", ":"),
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
