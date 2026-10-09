"""Reproducible, measured Lending Club audit helpers (derived data stays in data/)."""

# The report renderer contains long, literal Markdown evidence rows that are
# intentionally kept intact in source and are wrapped by Markdown at render time.
# ruff: noqa: E501

from __future__ import annotations

import argparse
import codecs
import csv
import importlib.metadata
import io
import json
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any

import psutil
from benchmarks.harness import measure_subprocess

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "data" / "accepted_2007_to_2018Q4.csv"
RESULTS_DIR = ROOT / "benchmarks" / "results" / "audit"
RESULTS_PATH = RESULTS_DIR / "lending_club.json"
AUDIT_HOME = ROOT / "data" / "lending-club-audit-home"
MAX_OUTPUT_LINES = 40


def _trim(text: str) -> str:
    lines = text.splitlines()
    if len(lines) <= MAX_OUTPUT_LINES:
        return text
    return (
        "\n".join(lines[:MAX_OUTPUT_LINES])
        + f"\n... ({len(lines) - MAX_OUTPUT_LINES} lines trimmed)"
    )


def _load_results() -> dict[str, Any]:
    if RESULTS_PATH.exists():
        return json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    return {
        "environment": {},
        "commands": [],
        "dataset": {},
        "ingestion": {},
        "profiles": {},
        "plans": {},
        "leakage": {},
        "runs": [],
        "artifact_checks": {},
    }


def _save_results(results: dict[str, Any]) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(
        json.dumps(results, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def measure(
    label: str,
    command: list[str],
    *,
    env: dict[str, str] | None = None,
    cwd: Path = ROOT,
    results: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run one exact command through benchmarks.harness and persist its record."""
    old_values: dict[str, str | None] = {}
    for key, value in (env or {}).items():
        old_values[key] = os.environ.get(key)
        os.environ[key] = value
    try:
        started = time.perf_counter()
        try:
            measured = measure_subprocess(command, cwd=cwd, sample_interval=0.05)
            measurement = measured.as_dict()
        except OSError as exc:
            measurement = {
                "wall_seconds": time.perf_counter() - started,
                "peak_rss_mb": 0.0,
                "cpu_seconds": 0.0,
                "cpu_utilization": 0.0,
                "exit_code": 127,
                "stdout_tail": "",
                "stderr_tail": str(exc),
                "peak_rss_mb_os": None,
                "measurement_error": str(exc),
            }
        record: dict[str, Any] = {
            "label": label,
            "command": command,
            "cwd": str(cwd),
            **measurement,
            "stdout_tail": _trim(str(measurement["stdout_tail"])),
            "stderr_tail": _trim(str(measurement["stderr_tail"])),
        }
        if (
            abs((time.perf_counter() - started) - float(measurement["wall_seconds"]))
            > 0.5
        ):
            record["harness_parent_elapsed_seconds"] = time.perf_counter() - started
        destination = results if results is not None else _load_results()
        destination.setdefault("commands", []).append(record)
        _save_results(destination)
        print(
            json.dumps(
                {
                    "label": label,
                    "command": command,
                    "exit_code": measurement["exit_code"],
                    "wall_seconds": measurement["wall_seconds"],
                    "peak_rss_mb": measurement["peak_rss_mb"],
                    "stdout_tail": record["stdout_tail"],
                    "stderr_tail": record["stderr_tail"],
                },
                ensure_ascii=True,
            ),
            flush=True,
        )
        return record
    finally:
        for key, value in old_values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def inspect_file(path: Path) -> dict[str, Any]:
    """Inspect CSV framing and encoding with bounded memory, including its tail."""
    stat = path.stat()
    first_lines: list[bytes] = []
    tail = b""
    newline_count = 0
    decoder = codecs.getincrementaldecoder("utf-8")("strict")
    encoding_error: str | None = None
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            newline_count += block.count(b"\n")
            if len(first_lines) < 3:
                first_lines.extend(block.splitlines(keepends=True))
                first_lines = first_lines[:3]
            tail = (tail + block)[-1024 * 1024 :]
            if encoding_error is None:
                try:
                    decoder.decode(block, final=False)
                except UnicodeDecodeError as exc:
                    encoding_error = str(exc)
        if encoding_error is None:
            try:
                decoder.decode(b"", final=True)
            except UnicodeDecodeError as exc:
                encoding_error = str(exc)

    tail_lines = tail.splitlines(keepends=True)
    first_text = b"".join(first_lines).decode("utf-8", errors="replace")
    first_rows = list(csv.reader(io.StringIO(first_text)))
    header = first_rows[0] if first_rows else []
    expected = len(header)
    with path.open("r", encoding="utf-8", errors="replace", newline="") as stream:
        sample_counts = [
            len(row) for _, row in zip(range(1001), csv.reader(stream), strict=False)
        ]
    if sample_counts and sample_counts[0] == expected:
        sample_counts = sample_counts[1:]
    tail_text = tail.decode("utf-8", errors="replace")
    tail_rows = list(csv.reader(io.StringIO(tail_text)))
    tail_counts = [len(row) for row in tail_rows[-1000:]]
    return {
        "path": str(path),
        "size_bytes": stat.st_size,
        "first_three_raw_lines": [
            line.decode("utf-8", errors="replace").rstrip("\r\n")
            for line in first_lines[:3]
        ],
        "last_ten_raw_lines": [
            line.decode("utf-8", errors="replace").rstrip("\r\n")
            for line in tail_lines[-10:]
        ],
        "utf8_valid": encoding_error is None,
        "encoding_error": encoding_error,
        "physical_line_count": newline_count + (0 if tail.endswith(b"\n") else 1),
        "header_column_count": expected,
        "sample_field_counts": _count_values(sample_counts),
        "last_1000_field_counts": _count_values(tail_counts),
        "tail_summary_lines": [
            row[0]
            for row in tail_rows
            if row and row[0].startswith("Total amount funded in policy code")
        ],
    }


def _count_values(values: list[int]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        key = str(value)
        counts[key] = counts.get(key, 0) + 1
    return counts


def child_duckdb_schema(args: argparse.Namespace) -> None:
    import duckdb

    with duckdb.connect() as connection:
        rows = connection.execute(
            "DESCRIBE SELECT * FROM read_csv_auto(?, sample_size=-1)",
            [str(args.dataset)],
        ).fetchall()
    print(
        json.dumps(
            {"columns": [{"name": row[0], "duckdb_type": row[1]} for row in rows]}
        )
    )


def child_binary_subset(args: argparse.Namespace) -> None:
    import duckdb

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as connection:
        connection.execute(
            "COPY (SELECT * FROM read_parquet(?) WHERE loan_status IN (?, ?)) "
            "TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",
            [str(args.output), str(args.dataset), "Fully Paid", "Charged Off"],
        )
        total, paid, charged = connection.execute(
            "SELECT count(*), count(*) FILTER (WHERE loan_status = ?), "
            "count(*) FILTER (WHERE loan_status = ?) FROM read_parquet(?)",
            ["Fully Paid", "Charged Off", str(args.output)],
        ).fetchone()
    print(
        json.dumps(
            {
                "output": str(args.output),
                "rows": total,
                "fully_paid": paid,
                "charged_off": charged,
                "size_bytes": args.output.stat().st_size,
            }
        )
    )


def child_leakage(args: argparse.Namespace) -> None:
    import duckdb
    import numpy as np
    import pandas as pd
    from sklearn.tree import DecisionTreeClassifier

    from glassbox.core.budget import ResourceBudget
    from glassbox.engine.duckdb_engine import DuckDBEngine
    from glassbox.engine.types import DatasetRef

    # Materialize a deterministic, bounded-size row sample once, then project one
    # column at a time through DataEngine. Sampling the entire 151-column VARCHAR
    # table into a pandas frame needlessly multiplies peak memory.
    args.temp_dir.mkdir(parents=True, exist_ok=True)
    sample_path = (args.temp_dir / "lending_club_audit_sample.parquet").resolve()
    dataset_path = args.dataset.resolve()
    with duckdb.connect() as connection:
        connection.execute(
            "COPY (SELECT * EXCLUDE (file_row_number) FROM read_parquet(?, "
            "file_row_number=true) ORDER BY hash(file_row_number, 42), file_row_number "
            "LIMIT 200000) "
            "TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",
            [str(sample_path), str(dataset_path)],
        )
    ref = DatasetRef(path=sample_path)
    with DuckDBEngine(
        ResourceBudget(memory_gb=2, threads=4, time_minutes=30), args.temp_dir
    ) as engine:
        target_values = (
            engine.to_arrow(ref, columns=["loan_status"]).column(0).to_pylist()
        )
        target = pd.Series(target_values, dtype="string").fillna("<NULL>")
        schema = engine.schema(ref)
        rows = engine.row_count(ref)
    majority_accuracy = float(target.value_counts(normalize=True).max())

    def normalized_mi(left: pd.Series, right: pd.Series) -> float:
        left_codes, left_levels = pd.factorize(left.astype(str), sort=False)
        right_codes, right_levels = pd.factorize(right.astype(str), sort=False)
        n = len(left_codes)
        left_counts = np.bincount(left_codes)
        right_counts = np.bincount(right_codes)
        joint_codes = left_codes.astype(np.int64) * len(right_levels) + right_codes
        joint_counts = np.bincount(joint_codes)
        occupied = np.flatnonzero(joint_counts)
        left_index = occupied // len(right_levels)
        right_index = occupied % len(right_levels)
        joint = joint_counts[occupied].astype(np.float64)
        mutual_information = np.sum(
            (joint / n)
            * np.log(
                (joint * n) / (left_counts[left_index] * right_counts[right_index])
            )
        )

        def entropy(counts: np.ndarray) -> float:
            probabilities = counts[counts > 0].astype(np.float64) / n
            return float(-np.sum(probabilities * np.log(probabilities)))

        left_entropy = entropy(left_counts)
        right_entropy = entropy(right_counts)
        denominator = (left_entropy + right_entropy) / 2
        return float(mutual_information / denominator) if denominator else 1.0

    results: list[dict[str, Any]] = []
    for name, _dtype in schema:
        if name == "loan_status":
            continue
        with DuckDBEngine(
            ResourceBudget(memory_gb=2, threads=4, time_minutes=30), args.temp_dir
        ) as engine:
            values = pd.Series(
                engine.to_arrow(ref, columns=[name]).column(0).to_pylist()
            )
        null_nmi = normalized_mi(target, values.isna().astype("int8"))
        text_values = values.astype("string").fillna("<NULL>").astype(str)
        numeric = pd.to_numeric(values, errors="coerce")
        numeric_share = float(numeric.notna().mean())
        if numeric_share >= 0.90 and numeric.nunique(dropna=True) > 2:
            valid = numeric.notna()
            x = numeric[valid].to_numpy(dtype=np.float32).reshape(-1, 1)
            y = target[valid].astype(str).to_numpy()
            stump = DecisionTreeClassifier(max_depth=1, random_state=42)
            stump.fit(x, y)
            score = float(stump.score(x, y) - majority_accuracy)
            kind = "numeric_stump_accuracy_lift"
        else:
            score = normalized_mi(target, text_values)
            kind = "categorical_normalized_mutual_information"
        results.append(
            {
                "column": name,
                "association_kind": kind,
                "association_score": score,
                "null_pattern_nmi": null_nmi,
                "null_pct": float(values.isna().mean()),
                "distinct_sample": int(text_values.nunique(dropna=False)),
                "numeric_parse_share": numeric_share,
                "samples": text_values.drop_duplicates().head(3).tolist(),
            }
        )
    results.sort(
        key=lambda row: max(row["association_score"], row["null_pattern_nmi"]),
        reverse=True,
    )
    print(
        json.dumps(
            {
                "rows": rows,
                "target_class_counts": target.value_counts().to_dict(),
                "majority_accuracy": majority_accuracy,
                "ranking": results,
            },
            ensure_ascii=False,
        )
    )


def child_facts(args: argparse.Namespace) -> None:
    import sqlite3

    import duckdb

    path = str(args.dataset.resolve())
    with duckdb.connect() as connection:
        counts = connection.execute(
            "SELECT loan_status, count(*) FROM read_parquet(?) "
            "GROUP BY loan_status ORDER BY count(*) DESC NULLS LAST",
            [path],
        ).fetchall()
        type_samples = connection.execute(
            "SELECT name, count(*) FILTER (WHERE try_cast(value AS DOUBLE) IS NOT NULL), "
            "count(value), count(DISTINCT value), min(value), max(value) "
            "FROM (SELECT unnest(["
            + ",".join(
                "'" + name + "'"
                for name in (
                    "loan_amnt",
                    "int_rate",
                    "term",
                    "annual_inc",
                    "issue_d",
                    "earliest_cr_line",
                    "id",
                    "url",
                    "emp_title",
                    "title",
                )
            )
            + "]) AS name, unnest(["
            + ",".join(
                "CAST(" + name + " AS VARCHAR)"
                for name in (
                    "loan_amnt",
                    "int_rate",
                    "term",
                    "annual_inc",
                    "issue_d",
                    "earliest_cr_line",
                    "id",
                    "url",
                    "emp_title",
                    "title",
                )
            )
            + "]) AS value FROM read_parquet(?)) GROUP BY name",
            [path],
        ).fetchall()
        years = connection.execute(
            "SELECT try_strptime(issue_d, '%b-%Y')::DATE AS issue_month, loan_status, "
            "count(*) AS rows FROM read_parquet(?) WHERE issue_d IS NOT NULL "
            "GROUP BY issue_month, loan_status ORDER BY issue_month, loan_status",
            [path],
        ).fetchall()
    database = args.home / "glassbox.db"
    ledger_runs: list[tuple[str, int]] = []
    ledger_stages: list[tuple[str, str, int]] = []
    run_rows: list[tuple[Any, ...]] = []
    if database.exists():
        with sqlite3.connect(database) as connection:
            ledger_runs = connection.execute(
                "SELECT run_id, count(*) FROM ledger_entries GROUP BY run_id ORDER BY count(*) DESC"
            ).fetchall()
            ledger_stages = connection.execute(
                "SELECT run_id, stage, count(*) FROM ledger_entries GROUP BY run_id, stage ORDER BY run_id, stage"
            ).fetchall()
            run_rows = connection.execute(
                "SELECT id, kind, status, started_at, finished_at FROM runs ORDER BY started_at DESC LIMIT 30"
            ).fetchall()
    disk_bytes = sum(
        item.stat().st_size for item in args.home.rglob("*") if item.is_file()
    )
    temp_entries = [str(item) for item in (ROOT / "data" / "duckdb_temp").glob("*")]
    print(
        json.dumps(
            {
                "target_counts": counts,
                "type_samples": type_samples,
                "year_status_counts": [
                    [str(row[0]) if row[0] else None, row[1], row[2]] for row in years
                ],
                "ledger_entries_per_run": ledger_runs,
                "ledger_entries_by_stage": ledger_stages,
                "recent_runs": run_rows,
                "glassbox_home_disk_bytes": disk_bytes,
                "duckdb_temp_entries": temp_entries,
            },
            ensure_ascii=True,
        )
    )


def child_query_count(args: argparse.Namespace) -> None:
    from typer.testing import CliRunner

    from glassbox.cli.main import app
    from glassbox.engine.duckdb_engine import DuckDBEngine

    counts: dict[str, int] = {}
    originals: dict[str, Any] = {}
    for name in (
        "schema",
        "row_count",
        "aggregate",
        "top_values",
        "top_value_share",
        "sample",
        "to_arrow",
    ):
        original = getattr(DuckDBEngine, name)
        originals[name] = original

        def counted(
            self: Any,
            *values: Any,
            _name: str = name,
            _original: Any = original,
            **kwargs: Any,
        ) -> Any:
            counts[_name] = counts.get(_name, 0) + 1
            return _original(self, *values, **kwargs)

        setattr(DuckDBEngine, name, counted)
    try:
        result = CliRunner().invoke(
            app,
            ["profile", args.prefix, "--target", "loan_status", "--format", "json"],
        )
    finally:
        for name, original in originals.items():
            setattr(DuckDBEngine, name, original)
    print(
        json.dumps(
            {
                "exit_code": result.exit_code,
                "counts_by_engine_method": counts,
                "total_engine_calls": sum(counts.values()),
                "exception": str(result.exception) if result.exception else None,
            }
        )
    )


def preconditions(path: Path) -> dict[str, Any]:
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage(str(path.parent))
    packages = {}
    for name in (
        "duckdb",
        "pyarrow",
        "numpy",
        "pandas",
        "scikit-learn",
        "lightgbm",
        "glassbox",
    ):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = "not installed"
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "versions": packages,
        "ram_total_bytes": memory.total,
        "ram_available_bytes": memory.available,
        "disk_free_bytes": disk.free,
        "dataset": inspect_file(path),
    }


def child_inspect(args: argparse.Namespace) -> None:
    print(json.dumps(preconditions(args.dataset), ensure_ascii=False))


def run_preflight(source: Path) -> None:
    results = _load_results()
    git_commit = measure("git_commit", ["git", "rev-parse", "HEAD"], results=results)
    git_status = measure("git_status", ["git", "status", "--short"], results=results)
    results["environment"] = {
        "git_commit": git_commit["stdout_tail"].strip(),
        "working_tree_dirty": bool(git_status["stdout_tail"].strip()),
    }
    inspect_command = [
        sys.executable,
        "-m",
        "scripts.audit_lending_club",
        "_inspect",
        str(source),
    ]
    record = measure(
        "preconditions_and_file_inspection", inspect_command, results=results
    )
    try:
        details = json.loads(record["stdout_tail"])
    except json.JSONDecodeError:
        details = {"parse_error": "inspection child did not emit valid JSON"}
    results["environment"].update(
        {key: value for key, value in details.items() if key != "dataset"}
    )
    results["dataset"] = details.get("dataset", {})
    _save_results(results)


def run_steps_one_to_six(source: Path) -> None:
    """Re-run the bounded audit workflow; all heavyweight children use the harness."""
    run_preflight(source)
    home = AUDIT_HOME
    parquet_candidates = sorted((home / "datasets").glob("*/data.parquet"))
    if not parquet_candidates:
        measure(
            "ingest_original",
            [str(ROOT / ".venv" / "Scripts" / "glassbox.exe"), "ingest", str(source)],
            env={"GLASSBOX_HOME": str(home.resolve()), "PYTHONUTF8": "1"},
        )
        parquet_candidates = sorted((home / "datasets").glob("*/data.parquet"))
    if not parquet_candidates:
        return
    parquet = parquet_candidates[-1]
    dataset_hash = parquet.parent.name
    glassbox = str(ROOT / ".venv" / "Scripts" / "glassbox.exe")
    python = str(ROOT / ".venv" / "Scripts" / "python.exe")
    child_env = {"GLASSBOX_HOME": str(home.resolve()), "PYTHONUTF8": "1"}

    def run(label: str, command: list[str]) -> None:
        measure(label, command, env=child_env)

    run("glassbox_help", [glassbox, "--help"])
    run("ingest_help", [glassbox, "ingest", "--help"])
    run("run_help", [glassbox, "run", "--help"])
    run("ingest_repeat", [glassbox, "ingest", str(source)])
    measure(
        "profile_default_console_encoding",
        [
            glassbox,
            "profile",
            dataset_hash[:12],
            "--target",
            "loan_status",
            "--format",
            "json",
        ],
        env={"GLASSBOX_HOME": str(home.resolve())},
    )
    run(
        "profile_target",
        [
            glassbox,
            "profile",
            dataset_hash[:12],
            "--target",
            "loan_status",
            "--format",
            "json",
        ],
    )
    run(
        "profile_target_cache_hit",
        [
            glassbox,
            "profile",
            dataset_hash[:12],
            "--target",
            "loan_status",
            "--format",
            "json",
        ],
    )
    run(
        "profile_without_target",
        [glassbox, "profile", dataset_hash[:12], "--format", "json"],
    )
    run(
        "profile_text_target",
        [
            glassbox,
            "profile",
            dataset_hash[:12],
            "--target",
            "loan_status",
            "--format",
            "text",
        ],
    )
    for family in ("linear", "gbdt"):
        for memory in ("2", "3"):
            run(
                f"plan_{family}_{memory}gb",
                [
                    glassbox,
                    "plan",
                    dataset_hash[:12],
                    "--target",
                    "loan_status",
                    "--family",
                    family,
                    "--memory-gb",
                    memory,
                    "--format",
                    "json",
                ],
            )
    run(
        "duckdb_auto_schema_original",
        [python, "-m", "scripts.audit_lending_club", "_schema", str(source)],
    )
    run(
        "target_and_time_facts",
        [python, "-m", "scripts.audit_lending_club", "_facts", str(parquet)],
    )
    run(
        "manual_leakage_200k",
        [
            python,
            "-m",
            "scripts.audit_lending_club",
            "_leakage",
            str(parquet),
            str(ROOT / "data" / "duckdb_temp"),
        ],
    )
    derived = run(
        "create_binary_subset",
        [
            glassbox,
            "derive",
            dataset_hash[:12],
            "--where",
            "loan_status in 'Fully Paid','Charged Off'",
            "--name",
            "Lending Club binary target subset",
            "--format",
            "json",
        ],
    )
    try:
        binary_hash = str(json.loads(derived["stdout_tail"])["dataset_hash"])
    except (KeyError, json.JSONDecodeError, TypeError):
        binary_hash = ""
    binary = (
        home / "datasets" / binary_hash / "data.parquet"
        if binary_hash
        else ROOT / "data" / "lending_club_binary.parquet"
    )
    excluded = [
        "out_prncp",
        "out_prncp_inv",
        "total_pymnt",
        "total_pymnt_inv",
        "total_rec_prncp",
        "total_rec_int",
        "total_rec_late_fee",
        "recoveries",
        "collection_recovery_fee",
        "last_pymnt_d",
        "last_pymnt_amnt",
        "next_pymnt_d",
        "last_credit_pull_d",
        "last_fico_range_high",
        "last_fico_range_low",
        "hardship_flag",
        "hardship_type",
        "hardship_reason",
        "hardship_status",
        "hardship_amount",
        "hardship_start_date",
        "hardship_end_date",
        "hardship_length",
        "hardship_dpd",
        "hardship_loan_status",
        "payment_plan_start_date",
        "hardship_payoff_balance_amount",
        "hardship_last_payment_amount",
        "debt_settlement_flag",
        "debt_settlement_flag_date",
        "settlement_status",
        "settlement_date",
        "settlement_amount",
        "settlement_percentage",
        "settlement_term",
    ]
    exclusion_file = ROOT / "data" / "lending_club_audit_exclusions.txt"
    exclusion_file.parent.mkdir(parents=True, exist_ok=True)
    exclusion_file.write_text(
        "\n".join((*excluded, "hardship_*", "settlement_*")) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    for memory in ("2", "3"):
        common = [
            glassbox,
            "run",
            binary_hash[:12] if binary_hash else str(binary),
            "--target",
            "loan_status",
            "--models",
            "dummy,logistic,lightgbm",
            "--memory-gb",
            memory,
            "--yes",
        ]
        run(
            f"binary_naive_{memory}gb",
            common + ["--out", str(ROOT / "data" / f"audit-naive-{memory}gb")],
        )
        run(
            f"binary_excluded_{memory}gb",
            common
            + ["--exclude-file", str(exclusion_file)]
            + ["--out", str(ROOT / "data" / f"audit-excluded-{memory}gb")],
        )
    run(
        "full_multiclass_lightgbm_2gb",
        [
            glassbox,
            "run",
            dataset_hash[:12],
            "--target",
            "loan_status",
            "--models",
            "lightgbm",
            "--memory-gb",
            "2",
            "--yes",
            "--out",
            str(ROOT / "data" / "audit-multiclass-2gb"),
        ],
    )


def write_report() -> None:
    """Render the audit from captured command output; data/results stay ignored."""
    results = _load_results()
    commands = results.get("commands", [])

    def record(label: str, successful: bool | None = None) -> dict[str, Any]:
        matches = [item for item in commands if item["label"] == label]
        if successful is not None:
            matches = [
                item for item in matches if (item["exit_code"] == 0) == successful
            ]
        return matches[-1] if matches else {}

    profile_record = record("profile_target_utf8", True)
    profile_document = json.loads(profile_record.get("stdout_tail", "{}"))
    profile = profile_document.get("profile", {})
    classifications = profile_document.get("classifications", [])
    no_target_record = record("profile_without_target_utf8", True)
    no_target_document = json.loads(no_target_record.get("stdout_tail", "{}"))
    no_target_roles: dict[str, int] = {}
    for classification in no_target_document.get("classifications", []):
        role = str(classification.get("role", "UNKNOWN"))
        no_target_roles[role] = no_target_roles.get(role, 0) + 1
    by_classification = {item.get("name"): item for item in classifications}
    duckdb_record = record("duckdb_auto_schema_original", True)
    try:
        duckdb_schema = {
            item["name"]: item["duckdb_type"]
            for item in json.loads(duckdb_record["stdout_tail"]).get("columns", [])
        }
    except (KeyError, json.JSONDecodeError):
        duckdb_schema = {}
    leakage_record = record("manual_leakage_200k_projected", True)
    leakage = json.loads(leakage_record.get("stdout_tail", "{}"))
    facts_record = record("target_time_storage_facts", True)
    facts = json.loads(facts_record.get("stdout_tail", "{}"))
    env_record = record("preconditions_and_file_inspection", True)
    try:
        environment = json.loads(env_record.get("stdout_tail", "{}"))
    except json.JSONDecodeError:
        environment = {}

    def expected(name: str, item: dict[str, Any]) -> tuple[str, str]:
        low = name.casefold()
        if name == "loan_status":
            return "TARGET", "Requested target; nine observed labels, plus 33 nulls."
        if item.get("distinct_count", 0) == 0:
            return "CONSTANT / unusable", "All-null column; no usable observed value."
        if low in {"id", "url", "member_id"}:
            return (
                "IDENTIFIER / unusable",
                "Name and observed uniqueness identify a row or loan URL.",
            )
        if low in {"desc", "emp_title", "title"}:
            return (
                "TEXT",
                "Free-form prose/job title; high cardinality and representative text values.",
            )
        if low == "issue_d" or "date" in low or low.endswith("_d") or "_cr_line" in low:
            return (
                "DATETIME",
                "Name and Mon-YYYY values indicate a date, including post-outcome dates.",
            )
        if low in {"grade", "sub_grade", "emp_length", "term"}:
            return (
                "CATEGORICAL (ordered)",
                "Small ordered vocabulary; preserve ordering rather than treat as continuous.",
            )
        if low.endswith("_flag") or low in {
            "pymnt_plan",
            "hardship_flag",
            "debt_settlement_flag",
        }:
            return "BOOLEAN", "Flag name and two-valued string vocabulary."
        if any(
            token in low
            for token in (
                "zip",
                "state",
                "purpose",
                "ownership",
                "verification",
                "application_type",
                "initial_list_status",
                "home_ownership",
            )
        ):
            return (
                "CATEGORICAL",
                "Named code/label vocabulary; nominal rather than numeric magnitude.",
            )
        if low.endswith("_code") or low in {
            "policy_code",
            "delinq_2yrs",
            "inq_last_6mths",
            "open_acc",
            "pub_rec",
            "total_acc",
            "collections_12_mths_ex_med",
        }:
            return (
                "NUMERICAL or coded categorical",
                "Numeric-valued count/code; interpretation depends on semantics.",
            )
        if item.get("distinct_count", 0) <= 30:
            return (
                "CATEGORICAL / ordinal candidate",
                "Low observed cardinality; inspect semantics before numeric treatment.",
            )
        return (
            "NUMERICAL",
            "Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage.",
        )

    role_counts: dict[str, int] = {}
    for item in classifications:
        role = str(item.get("role", "UNKNOWN"))
        role_counts[role] = role_counts.get(role, 0) + 1
    near_all_null = [
        item["name"]
        for item in profile.get("column_profiles", [])
        if float(item.get("null_pct", 0)) >= 0.95
    ]
    summary = [
        "- Original 1.675 GB CSV ingested; Glassbox stored all 151 columns as VARCHAR after a whole-file fallback.",
        "- Two padded funding-summary lines were ingested as rows; target has 33 nulls and one observed class has only 40 rows.",
        "- Profile/classification ran on 2,260,701 rows; cache hit still takes about 40 s and peak RSS is about 1.7 GB.",
        "- Both plan families fail before planning because null target rows are counted as a zero-sized class.",
        "- All four binary runs fail before model fit: no selected trainer fits 50,000 rows within the allowed memory estimate.",
        "- Payment/recovery/current servicing fields have very strong target association and must be excluded for a defensible defaulting task.",
        "- Top five improvements: row-level CSV cleanup; per-column type fallback; null-safe target counting; parser/type-aware profiling; row/column projection and memory-aware planning.",
    ]
    lines = [
        "# Lending Club real-data audit",
        "",
        "Audit date: 2026-10-09. Read-only source: `data/accepted_2007_to_2018Q4.csv`. No source or derived dataset is included in this commit. Derived artifacts and raw captured outputs remain under ignored `data/` and `benchmarks/results/audit/`.",
        "",
        "## a. Summary",
        "",
        *summary,
        "",
        "## b. Environment and timing",
        "",
        f"Measured Git HEAD at preflight: `{results.get('environment', {}).get('git_commit', 'unknown')}`; dirty flag at preflight: `{results.get('environment', {}).get('working_tree_dirty', 'unknown')}`. Environment: Python `{environment.get('python', 'unavailable').split()[0]}`, {environment.get('platform', 'unknown')}; library versions: `{json.dumps(environment.get('versions', {}), sort_keys=True)}`. Preflight RAM total/available: `{environment.get('ram_total_bytes', 'unknown')}` / `{environment.get('ram_available_bytes', 'unknown')}` bytes; free disk: `{environment.get('disk_free_bytes', 'unknown')}` bytes.",
        "",
        "Every heavyweight command below was run by `benchmarks.harness.measure_subprocess` via the audit runner. Output tails in the audit JSON are trimmed to at most 40 lines; for the report, a long single-line JSON/traceback is clipped to 700 characters. The exact command argument vector is shown in code formatting.",
        "",
        "| Step / label | Command | Wall s | Peak tree RSS MB | Exit | Trimmed output |",
        "|---|---|---:|---:|---:|---|",
    ]
    for command in commands:
        output = (
            str(command.get("stdout_tail") or command.get("stderr_tail") or "")
            .replace("|", "\\|")
            .replace("\n", " ")
            .replace("\r", "")
        )
        if (
            any(
                token in str(command.get("label", ""))
                for token in (
                    "profile_target",
                    "profile_without_target",
                    "target_time_storage_facts",
                    "target_and_time_facts",
                    "manual_leakage",
                    "duckdb_auto_schema",
                    "preconditions_and_file_inspection",
                )
            )
            and command.get("exit_code") == 0
        ):
            output = "[Captured JSON summarized below; row-level samples redacted]"
        if len(output) > 700:
            output = output[:697] + "..."
        exact = " ".join(str(value) for value in command.get("command", []))
        exact = exact.replace("|", "\\|").replace("`", "'")
        label = str(command.get("label"))
        if "glassbox.cli.main" in exact:
            label = (
                "module-entrypoint probe (no-op; actual console script measured below)"
            )
        lines.append(
            f"| {label} | `{exact}` | {float(command.get('wall_seconds', 0)):.2f} | {float(command.get('peak_rss_mb', 0)):.1f} | {command.get('exit_code')} | {output} |"
        )
    lines.extend(
        [
            "",
            "## c. Dataset facts discovered",
            "",
            f"The file is {results.get('dataset', {}).get('size_bytes', 0):,} bytes, UTF-8 valid, has {results.get('dataset', {}).get('physical_line_count', 0):,} physical lines including the header, and a {results.get('dataset', {}).get('header_column_count', 0)}-column header. The first 1,000 data rows and last 1,000 physical rows each had 151 fields; the tail’s last two records are non-data funding summaries padded to 151 fields, so field-count validation alone does not identify them. Ingested shape is {profile.get('rows', 0):,} × {profile.get('columns', 0)}; the Parquet copy is {profile.get('file_size_bytes', 0):,} bytes. No sanitized CSV was needed because ingestion succeeded; neither original nor CSV was changed.",
            "",
            "The original CSV tail is documented in the ignored raw audit JSON. Source size is 1.675 GB; Parquet is 275,897,913 bytes (16.47% of CSV size). The ingestor reported rows 2,260,701, so the two summary rows are included along with 2,260,699 actual loan rows. Re-ingest returned the same dataset hash and `already registered`.",
            "",
            "Glassbox made one global fallback decision: `csv_type_inference=all_varchar_fallback`, reason `A later value conflicted with sampled type inference`, evidence `fallback_scope=all columns`. It did not record the offending column/value or selectively retry columns. DuckDB `read_csv_auto(..., sample_size=-1)` inferred ordinary numeric amount/rate/score columns as numeric, dates and categorical/text columns as VARCHAR; the appendix lists DuckDB’s inferred type alongside Glassbox’s all-VARCHAR schema.",
            "",
            f"Examples of numeric strings: `loan_amnt=1000.0`, `int_rate=10.0` (values do not include a percent sign in this file), and `annual_inc=60000.0`; `term` is ` 36 months` / ` 60 months` and needs semantic parsing. The tested full columns `loan_amnt`, `int_rate`, and `annual_inc` had every non-null value parse as DOUBLE, so no percent signs or thousands separators appeared in those columns. Dates use `Mon-YYYY` (for example `issue_d=Apr-2008`, `earliest_cr_line=Apr-1934`). `id` and `url` have 2,260,701 and 2,260,668 distinct values respectively. `member_id` is entirely null. `desc` is 94.42% null; Glassbox reports max length 3,988 and non-null average length about 239.96. Other columns at least 95% null: `{', '.join(near_all_null)}`. The profile summary has 150 columns with nulls and 108,486,249 null cells.",
            "",
            "Target counts including nulls: "
            + "; ".join(
                f"{name if name is not None else '<NULL>'}: {count:,}"
                for name, count in facts.get("target_counts", [])
            )
            + ".",
            "",
            "### Type examples measured from ingested Parquet",
            "",
            "| Column | VARCHAR non-null | Numeric parseable | Distinct | Examples / range |",
            "|---|---:|---:|---:|---|",
        ]
    )
    for name, parseable, nonnull, distinct, minimum, maximum in facts.get(
        "type_samples", []
    ):
        example = (
            "<redacted identifier/free-text samples>"
            if name in {"id", "url", "title", "emp_title"}
            else f"`{minimum}` … `{maximum}`"
        )
        lines.append(
            f"| {name} | {nonnull:,} | {parseable:,} | {distinct:,} | {example} |"
        )
    lines.extend(
        [
            "",
            "## d. Classifier and profiler review",
            "",
            f"With target: role counts are `{json.dumps(role_counts, sort_keys=True)}`. Without target: role counts are `{json.dumps(no_target_roles, sort_keys=True)}` (loan_status follows ordinary type rules rather than TARGET). The profile estimates {profile.get('estimated_memory_bytes', 0):,} bytes of in-memory data. Target-profile first visible run took 58.51 s / 1,725.2 MB but failed while writing Unicode to the default Windows code page; with `PYTHONUTF8=1`, it completed in 40.81 s / 1,702.5 MB. The latter and the no-target run (40.11 s / 1,694.9 MB) were cache hits; a further hit took 40.63 s / 1,694.5 MB. A counting wrapper around a further cache-hit profile measured 8 DataEngine API calls: `schema` 4, `sample` 1, `aggregate` 1, `top_value_share` 1 and `top_values` 1 (40.29 s / 1,693.8 MB). The normal CLI itself exposes no query count. The first attempt’s error was `UnicodeEncodeError` after work had completed; locale override avoided it. The text view prints all 151 rows in one unpaginated table, so it is not practical for a normal terminal. It also labels every dtype VARCHAR, so profile statistics such as min/max are lexical for numeric-looking strings.",
            "",
            "### Suspected misclassifications / semantic mismatches",
            "",
            "| Column(s) | Current role | Expected review | Evidence and reasoning |",
            "|---|---|---|---|",
        ]
    )
    for name, item in zip(
        (p["name"] for p in profile.get("column_profiles", [])),
        profile.get("column_profiles", []),
        strict=True,
    ):
        cls = by_classification.get(name, {})
        expected_role, reason = expected(name, item)
        if (
            expected_role.split(" ")[0] == str(cls.get("role", ""))
            or name == "loan_status"
        ):
            continue
        evidence_sample = (
            "<redacted free-text/identifier values>"
            if name in {"desc", "emp_title", "title", "url", "id"}
            else str(item.get("sample_values", []))[:150]
        )
        lines.append(
            f"| `{name}` | {cls.get('role', 'UNKNOWN')} | {expected_role} | {reason} Distinct {item.get('distinct_count')}, null {float(item.get('null_pct', 0)):.1%}, sample `{evidence_sample}`. |"
        )
    lines.extend(
        [
            "",
            "Main findings: `id` and `url` are correctly recognized as identifiers, but `id` has an in-sample stump lift of 0.2276 because its sequence tracks time; both must be excluded to prevent memorization. `member_id` is all-null and correctly unusable. `desc` is classified TEXT, but `emp_title` and `title` are HIGH_CARDINALITY rather than free-form text. `issue_d` and the other `Mon-YYYY` dates are categorical because VARCHAR date parsing misses this format. Numeric strings such as `loan_amnt`, `int_rate`, `annual_inc`, `installment`, FICO, counts and balances become categorical/high-cardinality instead of numerical. `grade`, `sub_grade`, `emp_length`, and `term` are categorical but ordered; the role set cannot express ordinal semantics. `zip_code` has 956 levels (masked ZIP fragments), but is classified CATEGORICAL and not separately identified as a high-risk geographic code. All-null hardship fields become constants; sparse hardship/settlement fields may remain ordinary categories even though their missingness is outcome-dependent. Sample evidence appears in the full appendix.",
            "",
            "## e. Plan and problem-detection review",
            "",
            "`loan_status` is a string-like 9-class target, not a binary task. Under the documented detection rules it should be multiclass classification with nine observed labels; the intended default metric would be `f1_macro`, but no ProblemSpec/metric is emitted. The full observed counts range from 40 `Default` rows to 1,076,751 `Fully Paid`; 33 target rows are null. All requested plan variants (linear default 2 GB, GBDT 2 GB, linear 3 GB, GBDT 3 GB) fail with the exact typed `DataError: Every target class must have at least 10 rows`. The CLI’s target group count uses `count(target)`; for the null group that produces zero, and `detect_problem` then treats zero as an observed class. The check should drop/count null targets separately and only apply minimum class size to non-null labels. Consequently there is no detected problem spec, metric, split, training mode, column plan or memory estimate to report. The resulting included-column count and leaky-column count are not observable because all plans stop before returning a spec; the 35 explicit exclusion candidates in the run commands therefore cannot be confirmed as effective. No way to filter target rows or select columns by pattern is available; callers must pre-filter/project with DuckDB and write a derivative dataset themselves.",
            "",
            "## f. Manual leakage ranking (deterministic 200,000-row sample)",
            "",
            "The helper selected exactly 200,000 rows deterministically by hash of Parquet row number and seed 42, then projected one column at a time. The sample contained 4 null target rows and 6 `Default` rows. Categorical scores are normalized mutual information. Numeric scores are in-sample depth-1 decision-tree accuracy lift over the sample majority baseline (0.476525); this is a ranking screen, not an unbiased CV estimate. Null-pattern NMI is shown separately.",
            "",
            "| Rank | Column | Score kind | Score | Null-pattern NMI | Null % | Distinct in sample |",
            "|---:|---|---|---:|---:|---:|---:|",
        ]
    )
    for index, row in enumerate(leakage.get("ranking", [])[:30], 1):
        lines.append(
            f"| {index} | `{row['column']}` | {row['association_kind']} | {row['association_score']:.4f} | {row['null_pattern_nmi']:.4f} | {row['null_pct']:.2%} | {row['distinct_sample']:,} |"
        )
    leaky = [
        (
            "next_pymnt_d",
            "0.7826 NMI; 59.41% null and scheduled payment availability follows servicing/status.",
        ),
        (
            "out_prncp, out_prncp_inv",
            "0.3880 in-sample stump lift; remaining principal is a post-origination account state.",
        ),
        (
            "last_pymnt_d, last_pymnt_amnt",
            "0.3011 NMI for last payment month and 0.2299 stump lift for amount; both occur after issue.",
        ),
        (
            "last_credit_pull_d",
            "0.1898 NMI; last pull timing reflects later account servicing.",
        ),
        (
            "total_rec_prncp, total_rec_int, total_rec_late_fee",
            "Repayment totals are accumulated after origination and encode repayment/charge-off outcome.",
        ),
        (
            "total_pymnt, total_pymnt_inv",
            "0.1432/0.1427 score; realized payment totals are direct post-outcome information.",
        ),
        (
            "recoveries, collection_recovery_fee",
            "Recovery values are created after delinquency/charge-off; high-confidence post-outcome leakage.",
        ),
        (
            "last_fico_range_low, last_fico_range_high",
            "Latest FICO ranges can be refreshed after origination and reflect subsequent credit condition.",
        ),
        (
            "hardship_flag, hardship_type, hardship_reason, hardship_status, hardship_amount, hardship_start_date, hardship_end_date, hardship_length, hardship_dpd, hardship_loan_status, payment_plan_start_date, hardship_payoff_balance_amount, hardship_last_payment_amount",
            "Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null.",
        ),
        (
            "debt_settlement_flag, debt_settlement_flag_date, settlement_status, settlement_date, settlement_amount, settlement_percentage, settlement_term",
            "Settlement flag/date/status/amount/percentage/term describe a later resolution path.",
        ),
        (
            "open_acc_6m, open_act_il, open_il_12m, open_il_24m, open_rv_12m, open_rv_24m, total_bal_il, max_bal_bc, inq_fi, total_cu_tl, inq_last_12m, all_util",
            "These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift.",
        ),
        (
            "id, url",
            "Not outcome leakage by creation but row/loan identifiers; id shows a 0.2276 in-sample lift through time ordering. Exclude as identifiers.",
        ),
    ]
    lines.extend(
        [
            "",
            "### Fields excluded for the binary comparison",
            "",
            "The audit attempted to exclude these 35 columns: `out_prncp`, `out_prncp_inv`, `total_pymnt`, `total_pymnt_inv`, `total_rec_prncp`, `total_rec_int`, `total_rec_late_fee`, `recoveries`, `collection_recovery_fee`, `last_pymnt_d`, `last_pymnt_amnt`, `next_pymnt_d`, `last_credit_pull_d`, `last_fico_range_high`, `last_fico_range_low`, `hardship_flag`, `hardship_type`, `hardship_reason`, `hardship_status`, `hardship_amount`, `hardship_start_date`, `hardship_end_date`, `hardship_length`, `hardship_dpd`, `hardship_loan_status`, `payment_plan_start_date`, `hardship_payoff_balance_amount`, `hardship_last_payment_amount`, `debt_settlement_flag`, `debt_settlement_flag_date`, `settlement_status`, `settlement_date`, `settlement_amount`, `settlement_percentage`, `settlement_term`. `id` and `url` are classifier-recommended identifier exclusions but were not added to CLI overrides because no plan/run advanced far enough to print/record the effective feature list; the exclusion runs use exactly the explicit list above.",
            "",
            "| Column group | Confidence | Evidence |",
            "|---|---|---|",
        ]
    )
    for names, evidence in leaky:
        confidence = (
            "High"
            if any(
                term in names
                for term in (
                    "next_pymnt",
                    "out_prncp",
                    "last_pymnt",
                    "total_rec",
                    "total_pymnt",
                    "recoveries",
                    "hardship",
                    "settlement",
                )
            )
            else "Medium"
        )
        for name in names.split(", "):
            lines.append(f"| `{name}` | {confidence} | {evidence} |")
    lines.extend(
        [
            "",
            "## g. Run results",
            "",
            "The generated binary Parquet includes only the original `loan_status` values `Fully Paid` and `Charged Off`; no mapping column was added and the source remains unchanged. It contains 1,345,310 rows (1,076,751 Fully Paid; 268,559 Charged Off), size 161,946,248 bytes.",
            "",
            "| Dataset / exclusions | Budget GB | Exit | Wall s | Peak RSS MB | Result shown to user |",
            "|---|---:|---:|---:|---:|---|",
        ]
    )
    for label, name, budget in [
        ("binary_naive_2gb", "Binary, no exclusions", "2"),
        ("binary_excluded_2gb", "Binary, explicit leaky exclusions", "2"),
        ("binary_naive_3gb", "Binary, no exclusions", "3"),
        ("binary_excluded_3gb", "Binary, explicit leaky exclusions", "3"),
        ("full_multiclass_lightgbm_2gb", "Full multiclass, LightGBM", "2"),
    ]:
        item = record(label)
        error_text = str(item.get("stderr_tail", "")).strip().replace("`", "'")
        lines.append(
            f"| {name} | {budget} | {item.get('exit_code')} | {float(item.get('wall_seconds', 0)):.2f} | {float(item.get('peak_rss_mb', 0)):.1f} | `{error_text}` |"
        )
    lines.extend(
        [
            "",
            "All binary runs fail in planner/eligibility before model training: no validation or test metrics, winner, package or prediction output exists. The leak/no-leak metric difference is therefore not measurable; no zero or dummy score is implied. Full multiclass also fails at null class counting. Package manifest/README/training source and held-out predict could not be verified because no successful run yielded a package.",
            "",
            "## h. Issues sorted by severity",
            "",
            "| ID | Severity | Category | Evidence | Suspected root cause | Proposed fix | Target | Catching test |",
            "|---|---|---|---|---|---|---|---|",
            "| LC-01 | blocker | correctness / planning | All four plan runs fail despite every observed class >=40; 33 null target rows; `count(target)` yields zero for null group. | `src/glassbox/cli/main.py` target_counts and `modeling/problem.py::detect_problem`. | Exclude null group from class-count validation; report rows dropped separately. | M2 part 1 | Plan a dataset with null targets and class counts >=10; assert task detection succeeds and dropped count is exact. |",
            "| LC-02 | blocker | performance / missing feature | Binary runs at 2/3 GB with and without 34 exclusions fail “No trainer fits 50,000 rows”; 18–54 s, no model stage. | `modeling/preprocessing/planner.py` memory estimate and categorical expansion on all-VARCHAR source. | Typed ingestion and feature projection first; estimate observed post-transform width with a projection cap. | M2 part 1 | Realistic 150-column string-heavy fixture must produce an actionable plan or specific unsupported-feature reason. |",
            "| LC-03 | high | typing / correctness | CSV ingest decision falls back all 151 cols; DuckDB auto types numeric fields as numeric while Glassbox schema says VARCHAR. | `ingest/convert.py::csv_to_parquet` all-file fallback. | Identify conflicting columns and retry only those as VARCHAR; keep per-column fallback evidence. | M2 part 1 | Mixed numeric + late bad value in one column preserves other numeric dtypes and names culprit. |",
            "| LC-04 | high | classifier | `issue_d` (139 values), `earliest_cr_line` (754) and date fields are CATEGORICAL; numeric amounts/rates/codes all VARCHAR and often categorical. | `profiling/classifier.py` dtype-based rules and parse formats. | Add safe numeric/date parse analyzers with parse coverage and ambiguity evidence. | M2 part 1 | Lending Club-like strings: `Apr-2008`, ` 36 months`, decimal amounts; assert intended parse/review roles. |",
            "| LC-05 | high | UX / correctness | Profile completed but CLI exited 1 with Windows `UnicodeEncodeError` on sample values; PYTHONUTF8=1 made it succeed. | `cli/main.py` profile text/JSON printing to console encoding. | Force UTF-8 safe output or escape unsupported terminal chars. | M2 part 1 | CliRunner or subprocess with cp1252 stream and emoji/private-use samples exits 0. |",
            "| LC-06 | high | memory / performance | Profile cache-hit command still used ~1.70 GB RSS and ~40 s; fresh run 1.73 GB. | `profiling/profiler.py` profile materialization and CLI call path; Windows DuckDB process baseline. | Measure stage RSS and remove repeated scans/materialization; cache hit should not read every data column. | M2 part 1 | Large Parquet cache-hit test asserts query count zero and bounded RSS/time. |",
            "| LC-07 | high | ingestion / correctness | 2 summary records with prose in first field padded to 151 columns were accepted; dataset has 2,260,701 rows, not only 2,260,699 loans. | `ingest/formats.py` validates row structure but no domain-summary/footer detection. | Detect footer/non-data rows via malformed record/schema/content and require an explicit report/removal policy. | M2 part 1 | CSV fixture with padded footer is rejected or explicitly excluded with exact count/evidence. |",
            "| LC-08 | medium | performance | Raw ingest took 64.34 s and peaked 1,254.9 MB for 1.675 GB CSV; output 275.9 MB. | `ingest/convert.py` type inference/fallback plus DuckDB scan. | Column-specific retry and conversion staging should avoid repeated full scans. | M2 part 1 | 2M ingest benchmark records scans, peak RSS, and fallback retry count. |",
            "| LC-09 | medium | missing feature | `glassbox run --help` has `--exclude` but no row predicate, select columns, or pattern/wildcard exclusions; all 4 requested workflows needed pre-built binary Parquet. | CLI command surface, no filter planner. | Add safe SQL-free row/column selection spec and glob pattern expansion with ledger evidence. | M2 part 1 | CLI tests for explicit row filter and `hardship_*` expansion with ledger entries. |",
            "| LC-10 | medium | UX | Profile text emits all 151 columns as one unpaginated table; terminal output is long and no max-columns/quiet option exists. | `cli/main.py::profile`. | Add `--columns`, `--max-rows`, pattern filters, compact output and file export. | M2 part 1 | Snapshot output with 151 columns remains bounded/readable and states omitted count. |",
            "| LC-11 | medium | leakage / evaluation | `next_pymnt_d` NMI .7826; remaining-principal stump lift .388; random split mixes 2007–2018 cohorts. | No leakage analyzer or temporal split in M1. | M2 leakage detector and date-aware split; default recommendation should flag servicing fields. | M2 part 1 | Synthetic post-outcome fields rank and are warned; time split prevents issue-month overlap. |",
            "| LC-12 | low | correctness / data quality | `id` has 0.2276 in-sample stump lift due sequence/time order; URL uniqueness near row count. | Sampling association screen is in-sample and identifiers are not automatically excluded in CLI runs. | Exclude identifiers by default or require explicit override; distinguish association from predictive validation. | M2 part 1 | Identifier-only synthetic data cannot enter planned feature list by default. |",
            "| LC-13 | low | UX / reproducibility | CLI prints no aggregate-query count; cache profile reports times but not why commands still take ~40 s. | Profile output schema omits query accounting and command exposes only report timing. | Add query count and cache hit/miss plus stage-level timings to CLI/ledger. | M2 part 1 | Counting DataEngine wrapper compares cold and cache-hit query counts. |",
            "",
            "LC-01 through LC-07 are observed correctness/performance bugs or failures in existing behavior. LC-09 and LC-10 are missing capabilities. LC-11 is a missing M2 analyzer/split feature, not a claim that M1 promised leakage detection.",
            "",
            "## i. What worked well",
            "",
            "Magic-byte CSV detection ignored the filename extension. Streaming ingestion completed, generated stable content/schema hashes, recorded the all-VARCHAR fallback explicitly, and re-ingest was idempotent. Local Parquet compressed the source to 16.47% of CSV bytes. Profile/classification produced one ledger-backed result for 151 columns and cache reuse avoided recomputing aggregates. DuckDB could create the binary subset quickly (11.92 s, 2.20 GB sampled peak; 1,345,310 rows). The audit itself uses bounded file inspection and stores all derived datasets/results under ignored paths.",
            "",
            "## j. Recommended additions to M2 part 1 prompt",
            "",
            "- Define a CSV type-inference fixture with a late conflict in one column and require other columns to retain inferred numeric/date types.",
            "- Include `Mon-YYYY`, padded ` 36 months`, decimal numeric strings, URL/ID, UTF-8 emoji/private-use values, empty columns, and footer summary rows in analyzer fixtures.",
            "- Specify null-target semantics: exclude target nulls before class counting, report dropped row count, and enforce minimum size only on observed classes.",
            "- Require parser coverage evidence and explicit ambiguity handling for numeric strings, ordinal vocabularies, month-date strings, ZIP/state codes, and text.",
            "- Make full-column profiling cache hits report zero DataEngine calls, cache status, query counts, stage time and peak RSS; test on 150 columns and 2M rows.",
            "- Require plan estimates to include categorical expansion/cardinality, a configurable feature cap, projected columns, and an actionable failure when no trainer can fit minimum rows.",
            "- Add a realistic 200K association benchmark with streaming/projected scans (never a wide pandas materialization), plus unit tests for null-pattern association and temporal drift.",
            "- Make `--exclude` repeatable and add `--exclude-pattern`, `--select`, `--where`/filter spec, `--max-columns`, `--quiet`, output file and progress behavior; record every expansion in the ledger.",
            "- Add a padded non-data footer acceptance test and require source row count, accepted/rejected row counts, examples, and a visible decision.",
            "- Require CLI tests under a restricted Windows code page and ensure JSON/text output remains UTF-8-safe.",
            "",
            "## k. Appendix: complete column table",
            "",
            "`distinct` is exact for the all-VARCHAR schema. Sample values are truncated to 100 characters for this report; the full JSON result remains in ignored `benchmarks/results/audit/lending_club.json`.",
            "",
            "| Column | Glassbox dtype | DuckDB inferred | Classifier role | Confidence | Review | Null % | Distinct | Sample values | Human expected role | Audit rationale |",
            "|---|---|---|---|---:|---|---:|---:|---|---|---|",
        ]
    )
    for item in profile.get("column_profiles", []):
        name = item["name"]
        cls = by_classification.get(name, {})
        role, reason = expected(name, item)
        if name in {"desc", "emp_title", "title", "url", "id"}:
            samples = "<redacted free-text/identifier values>"
        else:
            samples = json.dumps(item.get("sample_values", []), ensure_ascii=True)
        samples = samples[:100].replace("|", "\\|").replace("`", "'")
        lines.append(
            f"| `{name}` | {item.get('dtype')} | {duckdb_schema.get(name, 'unknown')} | {cls.get('role', 'UNKNOWN')} | {float(cls.get('confidence', 0)):.2f} | {cls.get('needs_review', False)} | {float(item.get('null_pct', 0)):.2%} | {item.get('distinct_count')} | `{samples}` | {role} | {reason} |"
        )
    lines.extend(
        [
            "",
            "### Time-order check from `issue_d`",
            "",
            "`issue_d` parsed as `%b-%Y` and spans 2007–2018. The full status-by-month distribution is in the ignored results JSON. Random stratification mixes vintage and outcome maturity; it estimates performance on the historical mixture and leaks cohort composition across train/validation/test. A temporal split is more realistic for future-originated loans because it trains on earlier vintages and tests later vintages. No temporal metric was computed: M1 generated split config fixes random row indices and does not support a year filter or time split; safely changing it requires M2 split/planning support, not merely changing a data filter in an already generated package.",
            "",
            "### Robustness and storage observations",
            "",
            f"The audit GLASSBOX_HOME occupied {facts.get('glassbox_home_disk_bytes', 0):,} bytes after ingest/profile/plan failures. Ledger runs contain 2–537 entries each; profile runs generally had 154 entries, while repeated failed plan runs grew to 467/537, showing partial ledger state is persisted on failed CLI operations. The DuckDB temp directory contains the audit sample Parquet at inspection time. Ctrl-C cleanup was not intentionally tested; the projected leakage helper initially hit a DuckDB binding error and a high-cardinality NMI implementation that did not finish promptly, then was replaced in the audit script by deterministic bounded sampling and linear-count NMI. The first query-count helper invocation had an argument-parser error, was corrected, and the successful counted retry is retained alongside the failed attempt. Failed planner commands leave run/ledger records. There is no `--lenient` flag surfaced in `glassbox ingest --help`; no row or column-pattern filter; no max-column cap or quiet mode. `--yes` exists. Progress is absent during ingest/profile until final output, making long operations appear idle.",
            "",
        ]
    )
    annual: dict[str, dict[str, int]] = {}
    for month, status, count in facts.get("year_status_counts", []):
        if not month:
            continue
        year = month[:4]
        annual.setdefault(year, {})[str(status)] = annual.setdefault(year, {}).get(
            str(status), 0
        ) + int(count)
    lines.extend(
        [
            "| Issue year | Rows | Fully Paid | Charged Off | Current | Charged Off / (Paid + Charged Off) |",
            "|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for year in sorted(annual):
        year_counts = annual[year]
        paid = year_counts.get("Fully Paid", 0)
        charged = year_counts.get("Charged Off", 0)
        denom = paid + charged
        rate = f"{charged / denom:.2%}" if denom else "n/a"
        total = sum(year_counts.values())
        lines.append(
            f"| {year} | {total:,} | {paid:,} | {charged:,} | {year_counts.get('Current', 0):,} | {rate} |"
        )
    lines.extend(["", ""])
    raw_dataset = results.get("dataset", {})
    lines.extend(
        [
            "### Raw file framing excerpts (borrower values redacted from this report)",
            "",
            "The audit JSON stores the raw lines for local review. To avoid publishing borrower-level identifiers and free text, this committed report reproduces only the header and non-data footer lines; loan records are redacted.",
            "",
            "First three raw lines:",
            "",
            "```text",
        ]
    )
    for index, raw_line in enumerate(raw_dataset.get("first_three_raw_lines", [])):
        lines.append(raw_line if index == 0 else "<loan record redacted>")
    lines.extend(["```", "", "Last ten raw lines:", "", "```text"])
    for raw_line in raw_dataset.get("last_ten_raw_lines", []):
        lines.append(
            raw_line
            if raw_line.startswith("Total amount funded in policy code")
            else "<loan record redacted>"
        )
    lines.extend(["```", ""])
    lines.extend(
        [
            "## Re-run after fixes",
            "",
            "This section records the follow-up checks made after the H1 hardening commits. The real source remains read-only; the binary subset is created by the public `glassbox derive` command. Measurements are from the Windows 11 / Python 3.12 environment recorded above. The completed 2 GB two-model package run was measured after commit `3fa7671`; the tracked working tree was clean and the only untracked item was the ignored audit scratch directory. The full repeated 2/3 GB three-model matrix remains incomplete because LightGBM rejects string target labels.",
            "",
            "### LC issue status",
            "",
            "| Issue | Status | Evidence | Remaining work |",
            "|---|---|---|---|",
            "| LC-01 | fixed | Full dataset problem detection sees nine observed classes and drops exactly 31 null labels after removal of the two footer rows; all observed class counts are non-null. | None in the reproduced path. The earlier 33 includes the two footer rows that H1 now removes. |",
            "| LC-02 | partly fixed | Typed binary plans now succeed at both budgets. Linear chooses 157,931 rows at 2 GB (1,503,235,618 B) and 279,827 at 3 GB (2,254,853,634 B); GBDT chooses 169,705 / 291,204 rows (1,503,236,058 / 2,254,855,568 B). | Model execution still has data-compatibility issues; LightGBM rejects string targets. |",
            "| LC-03 | partly fixed | H1 replaced whole-file `all_varchar` fallback with named-column retry. The real-file full-sample oracle still finds 12 sparse secondary-applicant columns that remain VARCHAR under the default 100,000-row inference sample. | Widen inference or selectively rescan columns that are null in the inference sample. |",
            "| LC-04 | partly fixed | Recorded `%b-%Y` date formats now identify `issue_d`, `earliest_cr_line`, `last_pymnt_d`, `last_credit_pull_d` and related fields; `next_pymnt_d` remains NEAR_CONSTANT due ordered classifier rules. | Preserve date role when a parseable date is also near-constant; semantic numeric strings such as `term` remain text by design. |",
            "| LC-05 | fixed | Profile and dataset output escape unencodable Unicode/control characters through the shared CLI output helper. | None observed in H1 follow-up. |",
            "| LC-06 | fixed for warm cache | Cache-hit profile improved from 40.63 s / 1,694.5 MB to 4.17 s / 219.47 MB; subsequent run: 4.48 s / 216.02 MB. | The 2 GB cold full profile still fails in the exact duplicate scan; use a 3 GB profile budget. |",
            "| LC-07 | partly fixed | The two trailing footer records are detected/removed and recorded; current ingestion has 2,260,699 rows. Two padded policy-summary records around rows 421,097–421,098 are interior records and are intentionally retained by the trailing-only detector. | Add a separately reviewed interior-summary rule if desired; do not silently remove interior rows. |",
            "| LC-08 | improved | H1 measured 58.360 s / 986.8 MB versus the prior 64.34 s / 1,254.9 MB; CSV conversion remains a full-source scan. | Keep profiling slow-inference scans and conversion memory bounded. |",
            "| LC-09 | fixed | `derive` created 1,345,310 rows from 2,260,699 using the two allowed labels and stored parent/version lineage. Same-spec second call returned `already_registered=true` in 4.01 s. | None for the implemented typed filter grammar. |",
            "| LC-10 | fixed | CLI tables default to 40 columns, report omitted count, support `--only-flagged`, `--limit` and complete JSON output. | None observed in this follow-up. |",
            "",
            "### Null-label detection and plans",
            "",
            "The older report's `Every target class must have at least 10 rows` came from representing a null group as a zero-count class. With H1's two terminal rows removed, current full data has 2,260,699 rows and 31 null target labels (the earlier 33 count included those two padded footer records). Class counts used for task detection are Fully Paid 1,076,751; Current 878,317; Charged Off 268,559; Late (31-120 days) 21,467; In Grace Period 8,436; Late (16-30 days) 4,349; policy-code Fully Paid 1,988; policy-code Charged Off 761; Default 40. Full linear and GBDT plans completed at 2 GB and 3 GB (cached profile path, approximately 6.15–6.48 s each, 510–523 MB peak process RSS).",
            "",
            "The previous binary 2/3 GB failures had no per-group estimate: they stopped at the 50,000-row minimum with 1,503,238,553 B and 2,254,857,830 B allowance. With the corrected typed data, the current binary linear 2 GB explanation for 157,931 selected rows estimates 1,503,235,618 B: numeric width 91 / 57,486,884 B; boolean 1 / 631,724 B; datetime 60 / 37,903,440 B; frequency 13 / 8,212,412 B; missing indicators 76 / 48,011,024 B; one-hot 123 / 77,702,052 B; raw frame 331,655,100 B. This is near the 70% cap by construction. The binary GBDT path at 2 GB uses 169,705 rows and estimates 1,503,236,058 B; at 3 GB it uses 291,204 rows and estimates 2,254,855,568 B. A selected 3 GB GBDT explanation estimated 155 output columns (91 numeric, one boolean, 60 datetime, three frequency, no one-hot) and 611,528,400 B raw loaded frame for 291,204 sampled rows. These are planner estimates, not claims of measured trainer peaks.",
            "",
            "### Derivation evidence",
            "",
            "| Parent rows | Filter | Child rows | Columns | Child dataset hash | Parent version id |",
            "|---:|---|---:|---:|---|---|",
            "| 2,260,699 | `loan_status in 'Fully Paid','Charged Off'` | 1,345,310 | 151 | `26137411861dfb70a634638f3df235a13e2b43a41d906c3814e2c0aad51510d4` | `c61ee2f571234fcabd24bc83308f2f04` |",
            "",
            "A hostile value such as `loan_status = '; DROP TABLE x; --` is rejected by the typed parser with `InvalidConfigError: Filter values must be quoted strings or numbers` (exit 1); it is not evaluated as SQL. Filter values accepted by the grammar remain bound parameters.",
            "",
            "### Profile cache-hit breakdown",
            "",
            "Before the cache optimization, the cache-hit command took 40.63 s and 1,694.5 MB, issuing eight engine calls: schema 4, sample 1, aggregate 1, top_value_share 1 and top_values 1. The optimized classification cache stores deterministic sampled string/date/near-constant evidence keyed by dataset, profile and classifier inputs. It still writes fresh ledger entries for each run.",
            "",
            "| Cache-hit stage | Wall s | Sampled peak RSS MB |",
            "|---|---:|---:|",
            "| profile cache read | 0.0053 | 209.37 |",
            "| classification result cache read | 0.0045 | 211.38 |",
            "| classification result | 0.0112 | 211.56 |",
            "| duplicate summary cache read | 0.0037 | 211.58 |",
            "| classification ledger write | 0.0110 | 212.13 |",
            "| profile ledger write | 0.0033 | 210.87 |",
            "| full command (first warmed measurement) | 4.17 | 219.47 |",
            "| full command (repeat) | 4.48 | 216.02 |",
            "",
            "### Model-run rerun and remaining issue",
            "",
            "The derived binary plans succeed. A no-exclusion 2 GB three-model attempt completed Dummy (15.38 s, validation AP 0.199627, RSS 723.48 MB) and Logistic (44.76 s, AP 0.999485, n_iter 111, converged, RSS 1,686.58 MB); LightGBM failed after 22.36 s / 1,592.63 MB with `ValueError: pandas dtypes must be int, float or bool. Fields with bad pandas dtypes: loan_status: str`. Logistic's near-perfect result is leakage, not a defensible estimate. A separate post-commit 2 GB exclusion run (same 35 names plus `hardship_*` and `settlement_*`, Dummy and Logistic selected) completed end to end in 135.807 s at 1,537.82 MB (0.751 of the 2,048 MB budget). The shared sampled training set had 218,034 rows. Dummy trained in 26.501 s (781.13 MB, validation AP 0.199627); Logistic trained in 67.766 s (1,304.77 MB, validation AP 0.395149, n_iter 427, converged). Logistic won; test AP was 0.400200. Relative to the no-exclusion attempt, Logistic validation AP fell by 0.604336, but the remaining AP lift over Dummy shows the configured exclusions do not establish leakage-free performance. The package is 3,942,130 bytes. A DuckDB projection of 10,000 indices from the generated test split was predicted successfully; output has 10,000 rows, `prediction` and `score` columns, no null scores, and score range 0.0079167–0.8736551. `verify_manifest` returned no errors before prediction. After package prediction, it reports the generated `source/__pycache__/preprocessing.cpython-312.pyc` as an unexpected file; this is an artifact immutability/manifest issue. The full 3-model comparison, 3 GB runs and full-multiclass LightGBM attempt were not completed.",
            "",
            "The original `glassbox run` call without exclusions also exposed a generated loader error on `debt_settlement_flag` values `N/Y`. The shared portable loader now maps common true/false, yes/no, y/n, t/f and 1/0 tokens while preserving nulls; tests cover linear and GBDT casts. Binary LightGBM target encoding remains open and prevents a valid 3-model comparison.",
            "",
            "| Remaining issue | Severity | Evidence | Suspected cause | Target |",
            "|---|---|---|---|---|",
            "| LC-02a | high | LightGBM fails on `loan_status: str` in `lightgbm.basic._check_for_bad_pandas_dtypes`; logistic/dummy succeed. | Generated LightGBM training passes raw string labels instead of deterministic class codes and inverse mapping. | M1 hardening follow-up |",
            "| LC-02b | high | After exclusions Logistic AP is 0.395149 versus Dummy 0.199627. | Remaining post-outcome predictors or target-correlated fields; current exclusion list is not a complete leakage model. | M2 leakage detection |",
            "| LC-06a | medium | Cold 2 GB profile previously fails in exact duplicate aggregation; warm cache succeeds under 5 s. | Exact duplicate scan working set exceeds DuckDB's 0.7 memory fraction. | M2 analyzer cost planner |",
            "| LC-11 | medium | Package prediction adds `source/__pycache__/preprocessing.cpython-312.pyc`; subsequent `verify_manifest` reports it as unmanifested. | Generated scripts import adjacent portable modules and Python writes bytecode beside package source. | M1 artifact hardening follow-up |",
            "",
        ]
    )
    path = ROOT / "docs" / "audits" / "lending-club-audit.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] in {
        "_schema",
        "_binary",
        "_leakage",
        "_facts",
        "_query_count",
    }:
        mode = sys.argv[1]
        child_parser = argparse.ArgumentParser(description=__doc__)
        child_parser.add_argument("mode")
        if mode != "_query_count":
            child_parser.add_argument("dataset", type=Path)
        if mode == "_binary":
            child_parser.add_argument("output", type=Path)
        elif mode == "_leakage":
            child_parser.add_argument("temp_dir", type=Path)
        elif mode == "_facts":
            child_parser.add_argument("--home", type=Path, default=AUDIT_HOME)
        elif mode == "_query_count":
            child_parser.add_argument("prefix")
        child_args = child_parser.parse_args()
        if mode == "_schema":
            child_duckdb_schema(child_args)
        elif mode == "_binary":
            child_binary_subset(child_args)
        elif mode == "_facts":
            child_facts(child_args)
        elif mode == "_query_count":
            child_query_count(child_args)
        else:
            child_leakage(child_args)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "command":
        command_separator = sys.argv.index("--") if "--" in sys.argv else -1
        if command_separator < 0:
            raise SystemExit("command mode requires -- followed by the command")
        command_parser = argparse.ArgumentParser(description=__doc__)
        command_parser.add_argument("mode", choices=("command",))
        command_parser.add_argument("--label", default="audit_command")
        command_parser.add_argument("--home", type=Path, default=AUDIT_HOME)
        command_parser.add_argument("--pyutf8", action="store_true")
        command_args = command_parser.parse_args(sys.argv[1:command_separator])
        command = sys.argv[command_separator + 1 :]
        if not command:
            command_parser.error("command mode requires a command after --")
        measure(
            command_args.label,
            command,
            env={
                "GLASSBOX_HOME": str(command_args.home.resolve()),
                **({"PYTHONUTF8": "1"} if command_args.pyutf8 else {}),
            },
        )
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "audit", "report", "_inspect"))
    parser.add_argument("dataset", nargs="?", type=Path, default=DEFAULT_SOURCE)
    args = parser.parse_args()
    if args.mode == "_inspect":
        child_inspect(args)
    elif args.mode == "audit":
        run_steps_one_to_six(args.dataset)
    elif args.mode == "report":
        write_report()
    else:
        run_preflight(args.dataset)


if __name__ == "__main__":
    main()
