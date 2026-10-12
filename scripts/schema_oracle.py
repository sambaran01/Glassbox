"""Compare a Glassbox Parquet schema with DuckDB's full-file CSV inference."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import duckdb


def _oracle_worker(source: Path) -> int:
    with duckdb.connect(config={"threads": "4", "memory_limit": "3GB"}) as connection:
        columns = connection.execute(
            "DESCRIBE SELECT * FROM read_csv_auto(?, sample_size=-1)",
            [str(source.resolve())],
        ).fetchall()
    print(json.dumps([{"name": row[0], "type": row[1]} for row in columns]))
    return 0


def _reason(
    column: str,
    duck_type: str | None,
    glassbox_type: str | None,
    decisions: list[dict[str, Any]],
    removed_rows: list[dict[str, Any]],
) -> str:
    column_decisions = [item for item in decisions if item.get("subject") == column]
    if any(item.get("decision") == "type_promoted_double" for item in column_decisions):
        return (
            "Glassbox promoted the column after every retained non-null value "
            "matched its strict numeric rule."
        )
    fallback = next(
        (
            item
            for item in column_decisions
            if item.get("decision") == "type_fallback_varchar"
        ),
        None,
    )
    if fallback is not None:
        return (
            "Glassbox retained VARCHAR after a typed conversion conflict: "
            + "; ".join(str(reason) for reason in fallback.get("reasons", []))
        )
    if (
        duck_type == "VARCHAR"
        and glassbox_type is not None
        and glassbox_type != "VARCHAR"
    ):
        if removed_rows:
            return (
                "DuckDB full-file inference saw source summary text; Glassbox removed "
                f"{len(removed_rows)} ledgered sparse typed rejects before conversion."
            )
        return (
            "DuckDB inferred VARCHAR from full-file values; Glassbox's sampled "
            "conversion selected a typed representation."
        )
    if glassbox_type == "VARCHAR":
        return (
            "Glassbox preserved text because strict numeric promotion did not "
            "establish that all non-null values were numeric."
        )
    return "unexplained"


def _git_value(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def run_oracle(source: Path, parquet: Path, output: Path) -> dict[str, Any]:
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from benchmarks.harness import measure_subprocess

    worker_command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--oracle-worker",
        "--source",
        str(source.resolve()),
    ]
    measurement = measure_subprocess(worker_command, cwd=root)
    if measurement.exit_code != 0:
        raise RuntimeError(
            "DuckDB schema oracle failed: "
            + (measurement.stderr_tail or measurement.stdout_tail)
        )
    try:
        oracle_columns = json.loads(measurement.stdout_tail.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise RuntimeError("DuckDB schema oracle did not emit valid JSON") from exc

    with duckdb.connect() as connection:
        glassbox_columns = [
            {"name": row[0], "type": row[1]}
            for row in connection.execute(
                "DESCRIBE SELECT * FROM read_parquet(?)", [str(parquet.resolve())]
            ).fetchall()
        ]
    glassbox_by_name = {
        str(item["name"]): str(item["type"]) for item in glassbox_columns
    }
    metadata_path = parquet.parent / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    report = metadata.get("ingest_report", {})
    decisions = report.get("decisions", [])
    removed_rows = [
        item
        for item in decisions
        if item.get("decision") == "excluded"
        and item.get("subject") == "trailing_summary_rows"
    ]
    differences: list[dict[str, str]] = []
    oracle_by_name = {str(item["name"]): str(item["type"]) for item in oracle_columns}
    for name in sorted(set(oracle_by_name) | set(glassbox_by_name)):
        oracle_type = oracle_by_name.get(name)
        glassbox_type = glassbox_by_name.get(name)
        if oracle_type == glassbox_type:
            continue
        reason = _reason(
            name,
            oracle_type,
            glassbox_type,
            decisions,
            removed_rows,
        )
        differences.append(
            {
                "column": name,
                "duckdb_type": oracle_type or "MISSING",
                "glassbox_type": glassbox_type or "MISSING",
                "reason": reason,
            }
        )

    result: dict[str, Any] = {
        "commit": _git_value(root, "rev-parse", "HEAD"),
        "dirty": bool(_git_value(root, "status", "--porcelain")),
        "source": str(source.resolve()),
        "source_size_bytes": source.stat().st_size,
        "parquet": str(parquet.resolve()),
        "rows": report.get("rows"),
        "oracle_wall_seconds": measurement.wall_seconds,
        "oracle_peak_process_tree_rss_mb": measurement.peak_rss_mb,
        "oracle_exit_code": measurement.exit_code,
        "oracle_column_count": len(oracle_columns),
        "glassbox_column_count": len(glassbox_columns),
        "differences": differences,
        "unexplained_difference_count": sum(
            item["reason"] == "unexplained" for item in differences
        ),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=True), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=Path("data/accepted_2007_to_2018Q4.csv")
    )
    parser.add_argument("--parquet", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("benchmarks/results/audit/schema_oracle.json"),
    )
    parser.add_argument("--oracle-worker", action="store_true")
    args = parser.parse_args()
    if args.oracle_worker:
        return _oracle_worker(args.source)
    if args.parquet is None:
        parser.error("--parquet must identify the fresh Glassbox ingest output")
    result = run_oracle(args.source, args.parquet, args.output)
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
