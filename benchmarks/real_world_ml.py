"""Paired real-world ML benchmarks using Glassbox's recorded row split.

The runner reads public UCI datasets supplied by the caller, normalizes only
their documented source format, trains one approved Glassbox logistic/Ridge
candidate, then runs a Dummy and a standard sklearn pipeline against the exact
train/test row assignments recorded in the Glassbox artifact.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import psutil

from benchmarks.harness import SubprocessResult, measure_subprocess

_ADULT_COLUMNS = (
    "age",
    "workclass",
    "fnlwgt",
    "education",
    "education_num",
    "marital_status",
    "occupation",
    "relationship",
    "race",
    "sex",
    "capital_gain",
    "capital_loss",
    "hours_per_week",
    "native_country",
    "income",
)
_COVTYPE_COLUMNS = (
    "Elevation",
    "Aspect",
    "Slope",
    "Horizontal_Distance_To_Hydrology",
    "Vertical_Distance_To_Hydrology",
    "Horizontal_Distance_To_Roadways",
    "Hillshade_9am",
    "Hillshade_Noon",
    "Hillshade_3pm",
    "Horizontal_Distance_To_Fire_Points",
    *(f"Wilderness_Area{index}" for index in range(1, 5)),
    *(f"Soil_Type{index}" for index in range(1, 41)),
    "Cover_Type",
)


@dataclass(frozen=True)
class DatasetSpec:
    source_relative_path: str
    target: str
    task: str
    positive_class: str | None
    split_strategy: str
    timestamp_column: str | None
    excluded_columns: tuple[str, ...]
    numeric_columns: tuple[str, ...] | None = None
    categorical_columns: tuple[str, ...] | None = None


DATASETS: dict[str, DatasetSpec] = {
    "adult-income": DatasetSpec(
        "adult/adult.data",
        "income",
        "binary_classification",
        ">50K",
        "stratified",
        None,
        (),
        (
            "age",
            "fnlwgt",
            "education_num",
            "capital_gain",
            "capital_loss",
            "hours_per_week",
        ),
        (
            "workclass",
            "education",
            "marital_status",
            "occupation",
            "relationship",
            "race",
            "sex",
            "native_country",
        ),
    ),
    "bike-sharing": DatasetSpec(
        "bike/hour.csv",
        "cnt",
        "regression",
        None,
        "temporal",
        "event_timestamp",
        ("casual", "registered", "instant", "dteday", "event_timestamp"),
        (
            "season",
            "yr",
            "mnth",
            "hr",
            "holiday",
            "weekday",
            "workingday",
            "weathersit",
            "temp",
            "atemp",
            "hum",
            "windspeed",
        ),
        (),
    ),
    "bank-marketing": DatasetSpec(
        "bank/bank-full.csv",
        "y",
        "binary_classification",
        "yes",
        "stratified",
        None,
        ("duration",),
        ("age", "balance", "day", "campaign", "pdays", "previous"),
        (
            "job",
            "marital",
            "education",
            "default",
            "housing",
            "loan",
            "contact",
            "month",
            "poutcome",
        ),
    ),
    "covertype": DatasetSpec(
        "covtype/covtype.data",
        "Cover_Type",
        "multiclass_classification",
        None,
        "stratified",
        None,
        (),
        (
            "Elevation",
            "Aspect",
            "Slope",
            "Horizontal_Distance_To_Hydrology",
            "Vertical_Distance_To_Hydrology",
            "Horizontal_Distance_To_Roadways",
            "Hillshade_9am",
            "Hillshade_Noon",
            "Hillshade_3pm",
            "Horizontal_Distance_To_Fire_Points",
        ),
        (
            *(f"Wilderness_Area{index}" for index in range(1, 5)),
            *(f"Soil_Type{index}" for index in range(1, 41)),
        ),
    ),
}

_SINGLE_THREAD_ENV = {
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "VECLIB_MAXIMUM_THREADS": "1",
}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _normalized_cell(value: str) -> str:
    cleaned = value.strip()
    return "" if cleaned == "?" else cleaned


def normalize_dataset(name: str, source: Path, destination: Path) -> dict[str, object]:
    """Write one normalized source CSV without changing the original bytes."""
    spec = DATASETS.get(name)
    if spec is None:
        raise ValueError(f"unknown benchmark dataset: {name}")
    if not source.is_file():
        raise FileNotFoundError(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    delimiter = ";" if name == "bank-marketing" else ","
    header = list(_ADULT_COLUMNS if name == "adult-income" else _COVTYPE_COLUMNS)
    if name == "bike-sharing":
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream)
            header = next(reader)
        if "event_timestamp" in header:
            raise ValueError("Bike source already contains reserved event_timestamp")
        header.append("event_timestamp")
    elif name == "bank-marketing":
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            header = next(csv.reader(stream, delimiter=delimiter))

    distribution: dict[str, int] = {}
    rows = 0
    with source.open("r", encoding="utf-8-sig", newline="") as input_stream:
        reader = csv.reader(input_stream, delimiter=delimiter)
        if name in {"bike-sharing", "bank-marketing"}:
            source_header = next(reader)
            if name == "bank-marketing" and source_header != header:
                raise ValueError("Bank Marketing header changed during normalization")
        else:
            source_header = None
        with destination.open("w", encoding="utf-8", newline="") as output_stream:
            writer = csv.writer(output_stream, lineterminator="\n")
            writer.writerow(header)
            for values in reader:
                if not values or all(not value.strip() for value in values):
                    continue
                if name == "adult-income":
                    if len(values) != len(_ADULT_COLUMNS):
                        raise ValueError(
                            f"Adult row {rows + 1} has {len(values)} fields"
                        )
                    normalized = [_normalized_cell(value) for value in values]
                elif name == "bank-marketing":
                    if len(values) != len(header):
                        raise ValueError(
                            f"Bank row {rows + 1} has {len(values)} fields"
                        )
                    normalized = [_normalized_cell(value) for value in values]
                elif name == "bike-sharing":
                    if source_header is None or len(values) != len(source_header):
                        raise ValueError(
                            f"Bike row {rows + 1} has an invalid field count"
                        )
                    row = dict(zip(source_header, values, strict=True))
                    timestamp = datetime.strptime(
                        f"{row['dteday']} {int(row['hr']):02d}", "%Y-%m-%d %H"
                    ).isoformat(timespec="hours")
                    normalized = [
                        *(_normalized_cell(value) for value in values),
                        timestamp,
                    ]
                else:
                    if len(values) != len(_COVTYPE_COLUMNS):
                        raise ValueError(
                            f"CoverType row {rows + 1} has {len(values)} fields"
                        )
                    normalized = [_normalized_cell(value) for value in values]
                target_index = header.index(spec.target)
                target_value = normalized[target_index]
                if not target_value:
                    raise ValueError(f"row {rows + 1} has a missing target")
                distribution[target_value] = distribution.get(target_value, 0) + 1
                writer.writerow(normalized)
                rows += 1
    return {
        "source_name": source.name,
        "source_sha256": _sha256_file(source),
        "source_size_bytes": source.stat().st_size,
        "normalized_sha256": _sha256_file(destination),
        "normalized_size_bytes": destination.stat().st_size,
        "rows": rows,
        "columns": header,
        "target": spec.target,
        "target_distribution": dict(sorted(distribution.items())),
        "task": spec.task,
        "split_strategy": spec.split_strategy,
        "excluded_columns": list(spec.excluded_columns),
    }


def _measurement(result: SubprocessResult) -> dict[str, object]:
    return {
        "status": "passed" if result.exit_code == 0 else "failed",
        "exit_code": result.exit_code,
        "wall_seconds": round(result.wall_seconds, 4),
        "peak_process_tree_rss_mb": round(result.peak_rss_mb, 2),
        "cpu_seconds": round(result.cpu_seconds, 4),
        "host_available_before_bytes": result.host_available_before_bytes,
        "minimum_host_available_bytes": result.minimum_host_available_bytes,
        "host_available_after_bytes": result.host_available_after_bytes,
        "stdout_tail": result.stdout_tail[-2000:],
        "stderr_tail": result.stderr_tail[-2000:],
    }


def _run_step(
    command: list[str], *, cwd: Path, env: dict[str, str]
) -> dict[str, object]:
    return _measurement(measure_subprocess(command, cwd=cwd, env=env))


def _glassbox_benchmark(
    name: str,
    spec: DatasetSpec,
    normalized: Path,
    work: Path,
    root: Path,
) -> dict[str, object]:
    home = work / "glassbox-home"
    package = work / "package"
    plan = work / "approved-plan.yaml"
    leak_report = work / "leakage.json"
    env = {
        "GLASSBOX_HOME": str(home),
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "60",
        **_SINGLE_THREAD_ENV,
    }
    python = str(root / ".venv" / "Scripts" / "python.exe")
    base = [python, "-m", "glassbox"]
    stages: dict[str, object] = {}

    ingest = _run_step([*base, "ingest", str(normalized)], cwd=root, env=env)
    stages["ingest"] = ingest
    if ingest["exit_code"] != 0:
        return {"status": "failed", "failure_stage": "ingest", "stages": stages}
    dataset_roots = list((home / "datasets").iterdir())
    if len(dataset_roots) != 1:
        return {
            "status": "failed",
            "failure_stage": "ingest_registration",
            "failure": f"expected one registered dataset, found {len(dataset_roots)}",
            "stages": stages,
        }
    dataset_id = dataset_roots[0].name[:12]

    eda_command = [
        *base,
        "eda",
        dataset_id,
        "--target",
        spec.target,
        "--analyzers",
        "leakage",
        "--memory-gb",
        "2",
        "--threads",
        "1",
        "--time-minutes",
        "30",
        "--format",
        "json",
        "--save-evidence",
        str(leak_report),
    ]
    stages["leakage_eda"] = _run_step(eda_command, cwd=root, env=env)

    plan_command = [
        *base,
        "plan",
        dataset_id,
        "--target",
        spec.target,
        "--model",
        "logistic",
        "--training-mode",
        "in_memory",
        "--memory-gb",
        "2",
        "--threads",
        "1",
        "--time-minutes",
        "60",
        "--seed",
        "42",
        "--split-strategy",
        spec.split_strategy,
        "--output-yaml",
        str(plan),
        "--quiet",
    ]
    if spec.timestamp_column:
        plan_command.extend(["--timestamp-column", spec.timestamp_column])
    for column in spec.excluded_columns:
        plan_command.extend(["--exclude", column])
    stages["plan"] = _run_step(plan_command, cwd=root, env=env)
    if stages["plan"]["exit_code"] != 0 or not plan.is_file():  # type: ignore[index]
        return {"status": "failed", "failure_stage": "plan", "stages": stages}

    for stage, command in (
        ("plan_validation", [*base, "plan-validate", str(plan), "--quiet"]),
        ("plan_approval", [*base, "plan-approve", str(plan), "--quiet"]),
    ):
        stages[stage] = _run_step(command, cwd=root, env=env)
        if stages[stage]["exit_code"] != 0:  # type: ignore[index]
            return {"status": "failed", "failure_stage": stage, "stages": stages}

    stages["training"] = _run_step(
        [*base, "run", "--plan", str(plan), "--out", str(package), "--yes", "--quiet"],
        cwd=root,
        env=env,
    )
    if stages["training"]["exit_code"] != 0:  # type: ignore[index]
        return {
            "status": "failed",
            "failure_stage": "training",
            "stages": stages,
        }
    try:
        from glassbox.artifacts.package import verify_manifest

        failures = verify_manifest(package)
        if failures:
            raise ValueError("package verification failed: " + ", ".join(failures))
        metrics = json.loads((package / "metrics.json").read_text(encoding="utf-8"))
        split = json.loads(
            (package / "metadata" / "split-provenance.json").read_text(encoding="utf-8")
        )
        split_bytes = (package / "metadata" / "split-assignments.bin").read_bytes()
        if split_bytes[:8] != b"GBXSPLT1":
            raise ValueError("split assignment header is invalid")
        row_count = int.from_bytes(split_bytes[8:16], "big")
        if (
            row_count != normalized_rows(normalized)
            or len(split_bytes) != row_count + 16
        ):
            raise ValueError("split assignment does not cover normalized source rows")
        np.savez_compressed(
            work / "split-indices.npz",
            train=np.flatnonzero(
                np.frombuffer(split_bytes, dtype=np.uint8, offset=16) == 1
            ),
            validation=np.flatnonzero(
                np.frombuffer(split_bytes, dtype=np.uint8, offset=16) == 2
            ),
            test=np.flatnonzero(
                np.frombuffer(split_bytes, dtype=np.uint8, offset=16) == 3
            ),
        )
        result: dict[str, object] = {
            "status": "passed",
            "winner": json.loads(
                (package / "metadata" / "experiment.json").read_text(encoding="utf-8")
            ).get("winner"),
            "test_metrics": metrics.get("test"),
            "train_validation_metrics": metrics.get("validation"),
            "test_rows": split.get("partition_counts", {}).get("test"),
            "train_rows": split.get("partition_counts", {}).get("train"),
            "validation_rows": split.get("partition_counts", {}).get("validation"),
            "split_identity": split.get("split_identity"),
            "split_assignment_sha256": hashlib.sha256(split_bytes).hexdigest(),
            "package_manifest_verified": True,
            "leakage_evidence": (
                json.loads(leak_report.read_text(encoding="utf-8"))
                if leak_report.is_file()
                else None
            ),
        }
        stage_results = [value for value in stages.values() if isinstance(value, dict)]
        result["total_wall_seconds"] = round(
            sum(float(value.get("wall_seconds", 0.0)) for value in stage_results), 4
        )
        result["total_cpu_seconds"] = round(
            sum(float(value.get("cpu_seconds", 0.0)) for value in stage_results), 4
        )
        result["peak_stage_process_tree_rss_mb"] = max(
            float(value.get("peak_process_tree_rss_mb", 0.0)) for value in stage_results
        )
        result["minimum_host_available_bytes"] = min(
            int(value.get("minimum_host_available_bytes", 0)) for value in stage_results
        )
        if not (work / "split-indices.npz").is_file():
            raise ValueError("benchmark split index file was not published")
        return {**result, "stages": stages, "package_path": str(package)}
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        return {
            "status": "failed",
            "failure_stage": "result_validation",
            "failure": str(exc),
            "stages": stages,
        }


def normalized_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8", newline="") as stream:
        return sum(1 for _ in csv.reader(stream)) - 1


def _baseline_worker(args: argparse.Namespace) -> int:
    import pyarrow as pa
    import pyarrow.csv as pacsv
    from sklearn.compose import ColumnTransformer
    from sklearn.dummy import DummyClassifier, DummyRegressor
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression, Ridge
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    from glassbox.modeling.evaluation import compute_metrics, tune_threshold

    spec = DATASETS[args.dataset]
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    data = pacsv.read_csv(
        args.data,
        convert_options=pacsv.ConvertOptions(
            null_values=[""], strings_can_be_null=True
        ),
    ).to_pandas()
    excluded = {spec.target, *spec.excluded_columns}
    feature_names = [column for column in data.columns if column not in excluded]
    x = data[feature_names]
    y = data[spec.target].to_numpy()
    indices = np.load(args.indices)
    train_indices = indices["train"]
    validation_indices = indices["validation"]
    test_indices = indices["test"]
    numeric = [
        column for column in (spec.numeric_columns or ()) if column in feature_names
    ]
    categorical = [
        column for column in (spec.categorical_columns or ()) if column in feature_names
    ]
    if set(numeric) | set(categorical) != set(feature_names):
        missing = sorted(set(feature_names) - set(numeric) - set(categorical))
        extra = sorted((set(numeric) | set(categorical)) - set(feature_names))
        raise ValueError(
            f"pipeline column contract mismatch; missing={missing}, extra={extra}"
        )
    if args.arm == "dummy":
        estimator: Any = (
            DummyRegressor(strategy="mean")
            if spec.task == "regression"
            else DummyClassifier(strategy="prior")
        )
        pipeline = estimator
    else:
        transformers: list[tuple[str, Any, list[str]]] = []
        if numeric:
            transformers.append(
                (
                    "numeric",
                    Pipeline(
                        [
                            ("imputer", SimpleImputer(strategy="median")),
                            ("scaler", StandardScaler()),
                        ]
                    ),
                    numeric,
                )
            )
        if categorical:
            transformers.append(
                (
                    "categorical",
                    Pipeline(
                        [
                            ("imputer", SimpleImputer(strategy="most_frequent")),
                            ("onehot", OneHotEncoder(handle_unknown="ignore")),
                        ]
                    ),
                    categorical,
                )
            )
        estimator = (
            Ridge(alpha=1.0)
            if spec.task == "regression"
            else LogisticRegression(
                max_iter=1000, solver="lbfgs", random_state=42, n_jobs=1
            )
        )
        pipeline = Pipeline(
            [
                (
                    "preprocess",
                    ColumnTransformer(transformers, remainder="drop"),
                ),
                ("model", estimator),
            ]
        )
    train_x, train_y = x.iloc[train_indices], y[train_indices]
    validation_x, validation_y = x.iloc[validation_indices], y[validation_indices]
    test_x, test_y = x.iloc[test_indices], y[test_indices]
    started = time.perf_counter()
    pipeline.fit(train_x, train_y)
    fit_seconds = time.perf_counter() - started
    predicted = pipeline.predict(test_x)
    probabilities = None
    threshold = None
    if hasattr(pipeline, "predict_proba"):
        probabilities = pipeline.predict_proba(test_x)
    if spec.task == "binary_classification" and spec.positive_class is not None:
        validation_probabilities = pipeline.predict_proba(validation_x)
        classes = np.asarray(pipeline.classes_)
        positive_indices = np.flatnonzero(classes == spec.positive_class)
        if len(positive_indices) != 1 or len(classes) != 2:
            raise ValueError("baseline positive class is not uniquely represented")
        positive_index = int(positive_indices[0])
        threshold = tune_threshold(
            (validation_y == spec.positive_class).astype(np.int8),
            validation_probabilities[:, positive_index],
        )
        negative_class = classes[1 - positive_index]
        assert probabilities is not None
        predicted = np.where(
            probabilities[:, positive_index] >= threshold,
            spec.positive_class,
            negative_class,
        )
    metrics = compute_metrics(
        spec.task,
        test_y,
        predicted,
        probabilities,
        positive_class=spec.positive_class,
        threshold=threshold,
    )
    Path(args.output).write_text(
        json.dumps(
            {
                "status": "passed",
                "arm": args.arm,
                "algorithm": type(estimator).__name__,
                "preprocessing": (
                    "median imputation + standard scaling + one-hot encoding"
                    if args.arm == "sklearn-pipeline"
                    else "none"
                ),
                "fit_seconds": fit_seconds,
                "test_rows": int(len(test_y)),
                "training_rows": int(len(train_y)),
                "validation_rows": int(len(validation_y)),
                "validation_f1_threshold": threshold,
                "metrics": metrics,
            },
            sort_keys=True,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


def benchmark_dataset(
    name: str, data_root: Path, workspace: Path, repo_root: Path
) -> dict[str, object]:
    if workspace.exists():
        raise ValueError(
            "benchmark workspace already exists; choose a new empty workspace"
        )
    spec = DATASETS[name]
    source = data_root / spec.source_relative_path
    normalized = workspace / "normalized.csv"
    source_metadata = normalize_dataset(name, source, normalized)
    workspace.mkdir(parents=True, exist_ok=True)
    glassbox = _glassbox_benchmark(name, spec, normalized, workspace, repo_root)
    arms: dict[str, object] = {}
    if glassbox.get("status") != "passed":
        return {
            "status": "failed",
            "dataset": source_metadata,
            "glassbox": glassbox,
            "arms": arms,
            "comparable": False,
        }
    for arm in ("dummy", "sklearn-pipeline"):
        output = workspace / f"{arm}.json"
        command = [
            str(repo_root / ".venv" / "Scripts" / "python.exe"),
            "-m",
            "benchmarks.real_world_ml",
            "--baseline-worker",
            "--dataset",
            name,
            "--arm",
            arm,
            "--data",
            str(normalized),
            "--indices",
            str(workspace / "split-indices.npz"),
            "--worker-output",
            str(output),
        ]
        measured = _run_step(command, cwd=repo_root, env=_SINGLE_THREAD_ENV)
        try:
            result = json.loads(output.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            result = {"status": "failed", "failure": measured["stderr_tail"]}
        arms[arm] = {**result, "measurement": measured}
        if measured["exit_code"] != 0 or result.get("status") != "passed":
            arms[arm] = {**result, "measurement": measured, "status": "failed"}
    all_passed = all(
        isinstance(value, dict) and value.get("status") == "passed"
        for value in arms.values()
    )
    return {
        "status": "passed" if all_passed else "failed",
        "dataset": source_metadata,
        "split": {
            "source": "Glassbox metadata/split-assignments.bin",
            "identity": glassbox.get("split_identity"),
            "assignment_sha256": glassbox.get("split_assignment_sha256"),
            "strategy": spec.split_strategy,
            "counts": {
                "train": glassbox.get("train_rows"),
                "validation": glassbox.get("validation_rows"),
                "test": glassbox.get("test_rows"),
            },
            "shared_exact_rows": True,
        },
        "target_timing_and_exclusions": {
            "target": spec.target,
            "task": spec.task,
            "positive_class": spec.positive_class,
            "split_strategy": spec.split_strategy,
            "excluded_columns": list(spec.excluded_columns),
            "rationale": (
                "Bank Marketing duration is observed after the call and is excluded "
                "for the pre-call prediction target."
                if name == "bank-marketing"
                else "Bike Sharing casual and registered counts sum to cnt and are "
                "excluded; instant and source date fields are not predictors."
                if name == "bike-sharing"
                else "Source and target timing policy is documented in the report."
            ),
        },
        "glassbox": glassbox,
        "arms": arms,
        "comparable": all_passed,
    }


def _write_json(path: Path, document: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(document, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--dataset", choices=sorted(DATASETS), action="append")
    parser.add_argument("--baseline-worker", action="store_true")
    parser.add_argument("--arm", choices=("dummy", "sklearn-pipeline"))
    parser.add_argument("--data", type=Path)
    parser.add_argument("--indices", type=Path)
    parser.add_argument("--worker-output", dest="worker_output", type=Path)
    args = parser.parse_args(argv)
    if args.baseline_worker:
        if args.dataset is None or len(args.dataset) != 1:
            parser.error("baseline worker requires one --dataset")
        if args.arm is None or args.data is None or args.indices is None:
            parser.error("baseline worker requires --arm, --data and --indices")
        if args.worker_output is None:
            parser.error("baseline worker requires --worker-output")
        try:
            return _baseline_worker(
                argparse.Namespace(
                    dataset=args.dataset[0],
                    arm=args.arm,
                    data=args.data,
                    indices=args.indices,
                    output=args.worker_output,
                )
            )
        except Exception as exc:
            print(f"baseline benchmark failed: {exc}", file=sys.stderr)
            return 1
    if args.data_root is None:
        parser.error("--data-root is required")
    repo_root = Path(__file__).resolve().parents[1]
    output = (
        args.output
        or repo_root / "docs" / "audits" / "real-world-ml-benchmarks-v1.0.json"
    )
    workspace = args.workspace or repo_root / ".build" / "real-world-ml-v1.0"
    document: dict[str, object] = {
        "schema_version": 1,
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=repo_root, text=True
        ).strip(),
        "environment": {
            "python": sys.version,
            "platform": sys.platform,
            "platform_release": platform.platform(),
            "processor": platform.processor(),
            "logical_cpu_count": os.cpu_count(),
            "host_memory_total_bytes": psutil.virtual_memory().total,
            "numpy": np.__version__,
            "scikit_learn": importlib.metadata.version("scikit-learn"),
            "pandas": importlib.metadata.version("pandas"),
            "pyarrow": importlib.metadata.version("pyarrow"),
        },
        "benchmark_source_sha256": hashlib.sha256(
            Path(__file__).read_bytes()
            + b"\n"
            + Path(__file__).with_name("harness.py").read_bytes()
        ).hexdigest(),
        "benchmark_policy": {
            "seed": 42,
            "glassbox_model": "logistic (Ridge for regression task)",
            "train_validation_test": "Glassbox approved plan defaults",
            "baseline_split_source": "Glassbox metadata/split-assignments.bin",
            "binary_threshold_selection": (
                "Dummy and sklearn classifiers tune F1 threshold on the shared "
                "validation partition; test metrics are calculated once."
            ),
            "numeric_thread_limit": 1,
            "resource_limits_relaxed": False,
        },
        "datasets": {},
    }
    results = document["datasets"]
    assert isinstance(results, dict)
    selected = args.dataset or list(DATASETS)
    for name in selected:
        try:
            results[name] = benchmark_dataset(
                name, args.data_root, workspace / name, repo_root
            )
        except Exception as exc:
            results[name] = {"status": "failed", "failure": str(exc)}
        _write_json(output, document)
    print(f"Wrote benchmark record: {output}")
    return (
        0
        if all(
            isinstance(result, dict) and result.get("status") == "passed"
            for result in results.values()
        )
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
