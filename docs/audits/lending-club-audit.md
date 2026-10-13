# Lending Club real-data audit

Audit date: 2026-10-09. Read-only source: `data/accepted_2007_to_2018Q4.csv`. No source or derived dataset is included in this commit. Derived artifacts and raw captured outputs remain under ignored `data/` and `benchmarks/results/audit/`.

## a. Summary

- Original 1.675 GB CSV ingested; Glassbox stored all 151 columns as VARCHAR after a whole-file fallback.
- Two padded funding-summary lines were ingested as rows; target has 33 nulls and one observed class has only 40 rows.
- Profile/classification ran on 2,260,701 rows; cache hit still takes about 40 s and peak RSS is about 1.7 GB.
- Both plan families fail before planning because null target rows are counted as a zero-sized class.
- All four binary runs fail before model fit: no selected trainer fits 50,000 rows within the allowed memory estimate.
- Payment/recovery/current servicing fields have very strong target association and must be excluded for a defensible defaulting task.
- Top five improvements: row-level CSV cleanup; per-column type fallback; null-safe target counting; parser/type-aware profiling; row/column projection and memory-aware planning.

## b. Environment and timing

Measured Git HEAD at preflight: `84ef0834b677f0849089bdb5da7467c2250f4fe2`; dirty flag at preflight: `True`. Environment: Python `3.12.10`, Windows-11-10.0.26300-SP0; library versions: `{"duckdb": "1.5.6", "glassbox": "0.0.1", "lightgbm": "4.7.0", "numpy": "2.5.3", "pandas": "3.0.6", "pyarrow": "25.0.1", "scikit-learn": "1.9.1"}`. Preflight RAM total/available: `8301043712` / `3047534592` bytes; free disk: `180875341824` bytes.

Every heavyweight command below was run by `benchmarks.harness.measure_subprocess` via the audit runner. Output tails in the audit JSON are trimmed to at most 40 lines; for the report, a long single-line JSON/traceback is clipped to 700 characters. The exact command argument vector is shown in code formatting.

| Step / label | Command | Wall s | Peak tree RSS MB | Exit | Trimmed output |
|---|---|---:|---:|---:|---|
| preconditions_and_file_inspection | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\python.exe -m scripts.audit_lending_club _inspect C:\Users\Lenovo\Desktop\Glassbox\data\accepted_2007_to_2018Q4.csv` | 5.34 | 47.0 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| git_commit | `git rev-parse HEAD` | 0.12 | 7.7 | 0 | 84ef0834b677f0849089bdb5da7467c2250f4fe2  |
| git_status | `git status --short` | 0.13 | 15.5 | 0 | ?? scripts/audit_lending_club.py  |
| preconditions_and_file_inspection | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\python.exe -m scripts.audit_lending_club _inspect C:\Users\Lenovo\Desktop\Glassbox\data\accepted_2007_to_2018Q4.csv` | 5.24 | 39.9 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| module-entrypoint probe (no-op; actual console script measured below) | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\python.exe -m glassbox.cli.main ingest data\accepted_2007_to_2018Q4.csv` | 5.27 | 204.0 | 0 |  |
| glassbox_help | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\glassbox.exe --help` | 4.77 | 212.1 | 0 |                                                                                  Usage: glassbox [OPTIONS] COMMAND [ARGS]...                                                                                                                     Glassbox command line tools.                                                                                                                                   +- Options -------------------------------------------------------------------+ \| --install-completion          Install completion for the current shell.     \| \| --show-completion             Show completion for the current shell, to     \| \|                               copy it or customize... |
| ingest_original | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\glassbox.exe ingest data\accepted_2007_to_2018Q4.csv` | 64.34 | 1254.9 | 0 | {"dataset_id": "33db00049cd3", "run_id": "7e9b1502b93f40a493c06e04a7d75319", "rows": 2260701, "columns": 151, "source_size_bytes": 1675133810, "size_bytes": 275897913, "source_sha256": "3eae03c28fd9d2e8a076ebeb73507e8d4d0f44d90500decdb0936e0933d1f36a", "schema_hash": "4621ec2205e96874efebf3d8bc471b191e1457c45018d0f0ff56d5664202d021", "dataset_hash": "33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b", "decisions": [{"subject": "source_format", "decision": "csv", "reasons": ["Input format detected from magic bytes"], "evidence": {"filename_extension_ignored": true}}, {"subject": "csv_type_inference", "decision": "all_varchar_fallback", "reasons": ["A later value conflicted w... |
| ingest_repeat | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\glassbox.exe ingest data\accepted_2007_to_2018Q4.csv` | 64.00 | 1237.4 | 0 | {"dataset_id": "33db00049cd3", "run_id": "ba77f0453d5e425ab334a3202dea45be", "rows": 2260701, "columns": 151, "source_size_bytes": 1675133810, "size_bytes": 275897913, "source_sha256": "3eae03c28fd9d2e8a076ebeb73507e8d4d0f44d90500decdb0936e0933d1f36a", "schema_hash": "4621ec2205e96874efebf3d8bc471b191e1457c45018d0f0ff56d5664202d021", "dataset_hash": "33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b", "decisions": [{"subject": "source_format", "decision": "csv", "reasons": ["Input format detected from magic bytes"], "evidence": {"filename_extension_ignored": true}}, {"subject": "csv_type_inference", "decision": "all_varchar_fallback", "reasons": ["A later value conflicted w... |
| profile_target | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\glassbox.exe profile 33db00049cd3 --target loan_status --format json` | 58.51 | 1725.2 | 1 | +--------------------- Traceback (most recent call last) ---------------------+ \| C:\Users\Lenovo\Desktop\Glassbox\src\glassbox\cli\main.py:284 in profile    \| \|                                                                             \| \|   281             metadata.finish_run(run_id, "failed")                     \| \|   282             raise                                                     \| \|   283     if output_format == "json":                                       \| \| > 284         typer.echo(                                                   \| \|   285             json.dumps(                                               \| \|   286                 {                 ... |
| profile_target_utf8 | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\glassbox.exe profile 33db00049cd3 --target loan_status --format json` | 40.81 | 1702.5 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| profile_without_target_utf8 | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\glassbox.exe profile 33db00049cd3 --format json` | 40.11 | 1694.9 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| plan_linear_2gb | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\glassbox.exe plan 33db00049cd3 --target loan_status --family linear --format json` | 45.14 | 1693.9 | 1 | ┌───────────────────── Traceback (most recent call last) ─────────────────────┐ │ C:\Users\Lenovo\Desktop\Glassbox\src\glassbox\cli\main.py:424 in plan       │ │                                                                             │ │   421 │   │   │   │   │   str(row[target]): int(row["count"])               │ │   422 │   │   │   │   │   for row in target_counts_table.to_pylist()        │ │   423 │   │   │   │   }                                                     │ │ > 424 │   │   │   │   problem = detect_problem(                             │ │   425 │   │   │   │   │   profile_result,                                   │ │   426 │   │   │   │   │   classifications,             ... |
| duckdb_auto_schema_original | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\python.exe -m scripts.audit_lending_club _schema data\accepted_2007_to_2018Q4.csv` | 17.08 | 1708.5 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| profile_target_cache_hit | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\glassbox.exe profile 33db00049cd3 --target loan_status --format json` | 40.63 | 1694.5 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| manual_leakage_200k_projected | `.venv\Scripts\python.exe -m scripts.audit_lending_club _leakage data\lending-club-audit-home\datasets\33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b\data.parquet data\duckdb_temp` | 16.76 | 185.0 | 1 | Traceback (most recent call last):   File "<frozen runpy>", line 198, in _run_module_as_main   File "<frozen runpy>", line 88, in _run_code   File "C:\Users\Lenovo\Desktop\Glassbox\scripts\audit_lending_club.py", line 444, in <module>     main()   File "C:\Users\Lenovo\Desktop\Glassbox\scripts\audit_lending_club.py", line 409, in main     child_leakage(child_args)   File "C:\Users\Lenovo\Desktop\Glassbox\scripts\audit_lending_club.py", line 256, in child_leakage     with duckdb.connect() as connection:          ^^^^^^^^^^^^^^^^   File "C:\Users\Lenovo\Desktop\Glassbox\scripts\audit_lending_club.py", line 257, in child_leakage     connection.execute( _duckdb.IOException: IO Error: No files... |
| plan_gbdt_2gb | `.venv\Scripts\glassbox.exe plan 33db00049cd3 --target loan_status --family gbdt --format json` | 25.17 | 1613.5 | 1 | ┌───────────────────── Traceback (most recent call last) ─────────────────────┐ │ C:\Users\Lenovo\Desktop\Glassbox\src\glassbox\cli\main.py:424 in plan       │ │                                                                             │ │   421 │   │   │   │   │   str(row[target]): int(row["count"])               │ │   422 │   │   │   │   │   for row in target_counts_table.to_pylist()        │ │   423 │   │   │   │   }                                                     │ │ > 424 │   │   │   │   problem = detect_problem(                             │ │   425 │   │   │   │   │   profile_result,                                   │ │   426 │   │   │   │   │   classifications,             ... |
| plan_linear_3gb | `.venv\Scripts\glassbox.exe plan 33db00049cd3 --target loan_status --family linear --memory-gb 3 --format json` | 25.61 | 2307.3 | 1 | ┌───────────────────── Traceback (most recent call last) ─────────────────────┐ │ C:\Users\Lenovo\Desktop\Glassbox\src\glassbox\cli\main.py:424 in plan       │ │                                                                             │ │   421 │   │   │   │   │   str(row[target]): int(row["count"])               │ │   422 │   │   │   │   │   for row in target_counts_table.to_pylist()        │ │   423 │   │   │   │   }                                                     │ │ > 424 │   │   │   │   problem = detect_problem(                             │ │   425 │   │   │   │   │   profile_result,                                   │ │   426 │   │   │   │   │   classifications,             ... |
| plan_gbdt_3gb | `.venv\Scripts\glassbox.exe plan 33db00049cd3 --target loan_status --family gbdt --memory-gb 3 --format json` | 24.25 | 2334.2 | 1 | ┌───────────────────── Traceback (most recent call last) ─────────────────────┐ │ C:\Users\Lenovo\Desktop\Glassbox\src\glassbox\cli\main.py:424 in plan       │ │                                                                             │ │   421 │   │   │   │   │   str(row[target]): int(row["count"])               │ │   422 │   │   │   │   │   for row in target_counts_table.to_pylist()        │ │   423 │   │   │   │   }                                                     │ │ > 424 │   │   │   │   problem = detect_problem(                             │ │   425 │   │   │   │   │   profile_result,                                   │ │   426 │   │   │   │   │   classifications,             ... |
| create_binary_subset | `.venv\Scripts\python.exe -m scripts.audit_lending_club _binary data\lending-club-audit-home\datasets\33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b\data.parquet data\lending_club_binary.parquet` | 1.51 | 102.3 | 1 | Traceback (most recent call last):   File "<frozen runpy>", line 198, in _run_module_as_main   File "<frozen runpy>", line 88, in _run_code   File "C:\Users\Lenovo\Desktop\Glassbox\scripts\audit_lending_club.py", line 445, in <module>     main()   File "C:\Users\Lenovo\Desktop\Glassbox\scripts\audit_lending_club.py", line 408, in main     child_binary_subset(child_args)   File "C:\Users\Lenovo\Desktop\Glassbox\scripts\audit_lending_club.py", line 216, in child_binary_subset     with duckdb.connect() as connection:          ^^^^^^^^^^^^^^^^   File "C:\Users\Lenovo\Desktop\Glassbox\scripts\audit_lending_club.py", line 217, in child_binary_subset     connection.execute( _duckdb.IOException: ... |
| create_binary_subset | `.venv\Scripts\python.exe -m scripts.audit_lending_club _binary data\lending-club-audit-home\datasets\33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b\data.parquet data\lending_club_binary.parquet` | 11.92 | 2199.1 | 0 | {"output": "data\\lending_club_binary.parquet", "rows": 1345310, "fully_paid": 1076751, "charged_off": 268559, "size_bytes": 161946248}  |
| manual_leakage_200k_projected | `.venv\Scripts\python.exe -m scripts.audit_lending_club _leakage data\lending-club-audit-home\datasets\33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b\data.parquet data\duckdb_temp` | 102.96 | 3725.0 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| run_help | `.venv\Scripts\glassbox.exe run --help` | 5.24 | 211.1 | 0 |                                                                                  Usage: glassbox run [OPTIONS] {path_or_prefix}                                                                                                                  Train, compare, evaluate once, and package a reproducible experiment.                                                                                          ┌─ Arguments ─────────────────────────────────────────────────────────────────┐ │ *    path_or_prefix      <str>  [required]                                  │ └─────────────────────────────────────────────────────────────────────────────┘ ┌─ Options ──────────────────────────────────────────────... |
| binary_naive_2gb | `.venv\Scripts\glassbox.exe run data\lending_club_binary.parquet --target loan_status --models dummy,logistic,lightgbm --memory-gb 2 --yes --out data\audit-naive-2gb` | 53.88 | 1725.8 | 1 | glassbox run failed: No trainer fits 50,000 rows within 1,503,238,553 bytes; out-of-core training arrives in M4  |
| binary_excluded_2gb | `.venv\Scripts\glassbox.exe run data\lending_club_binary.parquet --target loan_status --models dummy,logistic,lightgbm --memory-gb 2 --yes --exclude out_prncp --exclude out_prncp_inv --exclude total_pymnt --exclude total_pymnt_inv --exclude total_rec_prncp --exclude total_rec_int --exclude total_rec_late_fee --exclude recoveries --exclude collection_recovery_fee --exclude last_pymnt_d --exclude last_pymnt_amnt --exclude next_pymnt_d --exclude last_credit_pull_d --exclude last_fico_range_high --exclude last_fico_range_low --exclude hardship_flag --exclude hardship_type --exclude hardship_reason --exclude hardship_status --exclude hardship_amount --exclude hardship_start_date --exclude hardship_end_date --exclude hardship_length --exclude hardship_dpd --exclude hardship_loan_status --exclude payment_plan_start_date --exclude hardship_payoff_balance_amount --exclude hardship_last_payment_amount --exclude debt_settlement_flag --exclude debt_settlement_flag_date --exclude settlement_status --exclude settlement_date --exclude settlement_amount --exclude settlement_percentage --exclude settlement_term --out data\audit-excluded-2gb` | 18.24 | 880.5 | 1 | glassbox run failed: No trainer fits 50,000 rows within 1,503,238,553 bytes; out-of-core training arrives in M4  |
| binary_naive_3gb | `.venv\Scripts\glassbox.exe run data\lending_club_binary.parquet --target loan_status --models dummy,logistic,lightgbm --memory-gb 3 --yes --out data\audit-naive-3gb` | 17.17 | 858.3 | 1 | glassbox run failed: No trainer fits 50,000 rows within 2,254,857,830 bytes; out-of-core training arrives in M4  |
| binary_excluded_3gb | `.venv\Scripts\glassbox.exe run data\lending_club_binary.parquet --target loan_status --models dummy,logistic,lightgbm --memory-gb 3 --yes --exclude out_prncp --exclude out_prncp_inv --exclude total_pymnt --exclude total_pymnt_inv --exclude total_rec_prncp --exclude total_rec_int --exclude total_rec_late_fee --exclude recoveries --exclude collection_recovery_fee --exclude last_pymnt_d --exclude last_pymnt_amnt --exclude next_pymnt_d --exclude last_credit_pull_d --exclude last_fico_range_high --exclude last_fico_range_low --exclude hardship_flag --exclude hardship_type --exclude hardship_reason --exclude hardship_status --exclude hardship_amount --exclude hardship_start_date --exclude hardship_end_date --exclude hardship_length --exclude hardship_dpd --exclude hardship_loan_status --exclude payment_plan_start_date --exclude hardship_payoff_balance_amount --exclude hardship_last_payment_amount --exclude debt_settlement_flag --exclude debt_settlement_flag_date --exclude settlement_status --exclude settlement_date --exclude settlement_amount --exclude settlement_percentage --exclude settlement_term --out data\audit-excluded-3gb` | 17.35 | 873.6 | 1 | glassbox run failed: No trainer fits 50,000 rows within 2,254,857,830 bytes; out-of-core training arrives in M4  |
| full_multiclass_lightgbm_2gb | `.venv\Scripts\glassbox.exe run 33db00049cd3 --target loan_status --models lightgbm --memory-gb 2 --yes --out data\audit-multiclass-2gb` | 22.98 | 1607.5 | 1 | glassbox run failed: Every target class must have at least 10 rows  |
| profile_text_target | `.venv\Scripts\glassbox.exe profile 33db00049cd3 --target loan_status --format text` | 40.38 | 1698.5 | 0 | Dataset 33db00049cd3: 2260701 rows, 151 columns Roles: BOOLEAN=3, CATEGORICAL=92, CONSTANT=5, HIGH_CARDINALITY=41, IDENTIFIER=3, NEAR_CONSTANT=5, TARGET=1, TEXT=1 Name \| Dtype \| Role \| Confidence \| Null % \| Distinct \| Flags id \| VARCHAR \| IDENTIFIER \| 0.99 \| 0.0% \| 2260701 \| recommend_exclude member_id \| VARCHAR \| CONSTANT \| 1.00 \| 100.0% \| 0 \| recommend_exclude loan_amnt \| VARCHAR \| HIGH_CARDINALITY \| 0.85 \| 0.0% \| 1572 \|  funded_amnt \| VARCHAR \| HIGH_CARDINALITY \| 0.85 \| 0.0% \| 1572 \|  funded_amnt_inv \| VARCHAR \| HIGH_CARDINALITY \| 0.85 \| 0.0% \| 10057 \|  term \| VARCHAR \| CATEGORICAL \| 0.90 \| 0.0% \| 2 \|  int_rate \| VARCHAR \| CATEGORICAL \| 0.90... |
| target_and_time_facts | `.venv\Scripts\python.exe -m scripts.audit_lending_club _facts data\lending-club-audit-home\datasets\33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b\data.parquet` | 3.37 | 820.4 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| target_time_storage_facts | `.venv\Scripts\python.exe -m scripts.audit_lending_club _facts data\lending-club-audit-home\datasets\33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b\data.parquet --home data\lending-club-audit-home` | 3.26 | 822.3 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| render_report | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.39 | 28.6 | 0 |  |
| git_commit | `git rev-parse HEAD` | 0.12 | 14.5 | 0 | 84ef0834b677f0849089bdb5da7467c2250f4fe2  |
| git_status | `git status --short` | 0.12 | 14.9 | 0 | ?? docs/audits/ ?? scripts/audit_lending_club.py  |
| preconditions_and_file_inspection | `C:\Users\Lenovo\Desktop\Glassbox\.venv\Scripts\python.exe -m scripts.audit_lending_club _inspect data\accepted_2007_to_2018Q4.csv` | 5.42 | 37.2 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| refresh_raw_inspection | `.venv\Scripts\python.exe -m scripts.audit_lending_club preflight data\accepted_2007_to_2018Q4.csv` | 6.07 | 78.6 | 0 | {"label": "git_commit", "command": ["git", "rev-parse", "HEAD"], "exit_code": 0, "wall_seconds": 0.1229112000000896, "peak_rss_mb": 14.5234375, "stdout_tail": "84ef0834b677f0849089bdb5da7467c2250f4fe2\n", "stderr_tail": ""} {"label": "git_status", "command": ["git", "status", "--short"], "exit_code": 0, "wall_seconds": 0.12341609998838976, "peak_rss_mb": 14.91015625, "stdout_tail": "?? docs/audits/\n?? scripts/audit_lending_club.py\n", "stderr_tail": ""} {"label": "preconditions_and_file_inspection", "command": ["C:\\Users\\Lenovo\\Desktop\\Glassbox\\.venv\\Scripts\\python.exe", "-m", "scripts.audit_lending_club", "_inspect", "data\\accepted_2007_to_2018Q4.csv"], "exit_code": 0, "wall_sec... |
| render_report_final | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.33 | 27.9 | 0 |  |
| ingest_help | `.venv\Scripts\glassbox.exe ingest --help` | 4.49 | 211.0 | 0 |                                                                                  Usage: glassbox ingest [OPTIONS] {path}                                                                                                                         Validate and register a CSV or Parquet dataset.                                                                                                                ┌─ Arguments ─────────────────────────────────────────────────────────────────┐ │ *    path      <path>  [required]                                           │ └─────────────────────────────────────────────────────────────────────────────┘ ┌─ Options ──────────────────────────────────────────────... |
| render_report_final | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.39 | 29.0 | 0 |  |
| render_report_final | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.33 | 27.7 | 0 |  |
| target_time_storage_facts | `.venv\Scripts\python.exe -m scripts.audit_lending_club _facts data\lending-club-audit-home\datasets\33db00049cd31edc474287a43889e2729526d3cb65d3a040a50a08d0764f200b\data.parquet --home data\lending-club-audit-home` | 3.31 | 802.4 | 0 | [Captured JSON summarized below; row-level samples redacted] |
| ruff_check_audit | `.venv\Scripts\ruff.exe check scripts\audit_lending_club.py` | 1.59 | 13.6 | 1 | I001 [*] Import block is un-sorted or un-formatted   --> scripts\audit_lending_club.py:3:1    \|  1 \|   """Reproducible, measured Lending Club audit helpers (derived data stays in data/)."""  2 \|  3 \| / from __future__ import annotations  4 \| \|  5 \| \| import argparse  6 \| \| import codecs  7 \| \| import csv  8 \| \| import importlib.metadata  9 \| \| import io 10 \| \| import json 11 \| \| import os 12 \| \| import platform 13 \| \| import subprocess 14 \| \| import sys 15 \| \| import time 16 \| \| from pathlib import Path 17 \| \| from typing import Any 18 \| \| 19 \| \| import psutil 20 \| \| 21 \| \| from benchmarks.harness import measure_subprocess    \| \|__________________... |
| ruff_fix_audit | `.venv\Scripts\ruff.exe check --fix scripts\audit_lending_club.py` | 0.06 | 1.8 | 1 | E501 Line too long (105 > 88)   --> scripts\audit_lending_club.py:33:89    \| 31 \|     if len(lines) <= MAX_OUTPUT_LINES: 32 \|         return text 33 \|     return "\n".join(lines[:MAX_OUTPUT_LINES]) + f"\n... ({len(lines) - MAX_OUTPUT_LINES} lines trimmed)"    \|                                                                                         ^^^^^^^^^^^^^^^^^  E501 Line too long (91 > 88)    --> scripts\audit_lending_club.py:99:89     \|  97 \|             "stderr_tail": _trim(str(measurement["stderr_tail"])),  98 \|         }  99 \|         if abs((time.perf_counter() - started) - float(measurement["wall_seconds"])) > 0.5:     \|                                                ... |
| ruff_format_audit | `.venv\Scripts\ruff.exe format scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | 1 file reformatted  |
| ruff_check_audit_after_format | `.venv\Scripts\ruff.exe check scripts\audit_lending_club.py` | 0.07 | 1.8 | 1 | B905 `zip()` without an explicit `strict=` parameter    --> scripts\audit_lending_club.py:166:49     \| 164 \|     expected = len(header) 165 \|     with path.open("r", encoding="utf-8", errors="replace", newline="") as stream: 166 \|         sample_counts = [len(row) for _, row in zip(range(1001), csv.reader(stream))]     \|                                                 ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ 167 \|     if sample_counts and sample_counts[0] == expected: 168 \|         sample_counts = sample_counts[1:]     \| help: Add explicit value for parameter `strict=`  E501 Line too long (90 > 88)    --> scripts\audit_lending_club.py:378:89     \| 376 \|         ).fetchall() 377 \|  ... |
| ruff_format_audit_final | `.venv\Scripts\ruff.exe format scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | 1 file left unchanged  |
| ruff_check_audit_final | `.venv\Scripts\ruff.exe check scripts\audit_lending_club.py` | 0.07 | 1.8 | 1 | F821 Undefined name `run`    --> scripts\audit_lending_club.py:545:5     \| 543 \|     python = str(ROOT / ".venv" / "Scripts" / "python.exe") 544 \|     child_env = {"GLASSBOX_HOME": str(home.resolve()), "PYTHONUTF8": "1"} 545 \|     run("glassbox_help", [glassbox, "--help"])     \|     ^^^ 546 \|     run("ingest_help", [glassbox, "ingest", "--help"]) 547 \|     run("run_help", [glassbox, "run", "--help"])     \|  F821 Undefined name `run`    --> scripts\audit_lending_club.py:546:5     \| 544 \|     child_env = {"GLASSBOX_HOME": str(home.resolve()), "PYTHONUTF8": "1"} 545 \|     run("glassbox_help", [glassbox, "--help"]) 546 \|     run("ingest_help", [glassbox, "ingest", "--help"])     \... |
| ruff_check_audit_final | `.venv\Scripts\ruff.exe check scripts\audit_lending_club.py` | 0.07 | 1.8 | 1 | B905 `zip()` without an explicit `strict=` parameter    --> scripts\audit_lending_club.py:939:23     \| 937 \|           ] 938 \|       ) 939 \|       for name, item in zip(     \|  _______________________^ 940 \| \|         (p["name"] for p in profile.get("column_profiles", [])), 941 \| \|         profile.get("column_profiles", []), 942 \| \|     ):     \| \|_____^ 943 \|           cls = by_classification.get(name, {}) 944 \|           expected_role, reason = expected(name, item)     \| help: Add explicit value for parameter `strict=`  invalid-syntax: Cannot reuse outer quote character in f-strings on Python 3.11 (syntax was added in Python 3.12)     --> scripts\audit_lending_club.py:107... |
| ruff_check_audit_final | `.venv\Scripts\ruff.exe check scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | All checks passed!  |
| ruff_format_check_audit | `.venv\Scripts\ruff.exe format --check scripts\audit_lending_club.py` | 0.06 | 1.8 | 0 | 1 file already formatted  |
| render_report_final | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.39 | 27.7 | 0 |  |
| ruff_format_audit_final | `.venv\Scripts\ruff.exe format scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | 1 file reformatted  |
| ruff_check_audit_final | `.venv\Scripts\ruff.exe check scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | All checks passed!  |
| render_report_final | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.39 | 27.9 | 0 |  |
| profile_query_count_cache_hit | `.venv\Scripts\python.exe -m scripts.audit_lending_club _query_count 33db00049cd3` | 0.33 | 27.6 | 2 | usage: audit_lending_club.py [-h] mode dataset prefix audit_lending_club.py: error: the following arguments are required: prefix  |
| profile_query_count_cache_hit | `.venv\Scripts\python.exe -m scripts.audit_lending_club _query_count 33db00049cd3` | 40.29 | 1693.8 | 0 | {"exit_code": 0, "counts_by_engine_method": {"sample": 1, "schema": 4, "top_value_share": 1, "top_values": 1, "aggregate": 1}, "total_engine_calls": 8, "exception": null}  |
| check_audit_results_ignored | `git check-ignore -v benchmarks/results/audit/lending_club.json data/accepted_2007_to_2018Q4.csv data/lending_club_binary.parquet` | 0.12 | 6.8 | 0 | .gitignore:21:benchmarks/results/*	benchmarks/results/audit/lending_club.json .gitignore:15:data/	data/accepted_2007_to_2018Q4.csv .gitignore:15:data/	data/lending_club_binary.parquet  |
| ruff_format_audit_final | `.venv\Scripts\ruff.exe format scripts\audit_lending_club.py` | 0.07 | 13.3 | 0 | 1 file reformatted  |
| ruff_check_audit_final | `.venv\Scripts\ruff.exe check scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | All checks passed!  |
| render_report_final | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.39 | 29.1 | 0 |  |
| ruff_format_audit_final | `.venv\Scripts\ruff.exe format scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | 1 file left unchanged  |
| ruff_check_audit_final | `.venv\Scripts\ruff.exe check scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | All checks passed!  |
| compile_audit_script | `.venv\Scripts\python.exe -m py_compile scripts\audit_lending_club.py` | 0.17 | 16.6 | 0 |  |
| render_report_final | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.50 | 27.6 | 0 |  |
| ruff_format_audit_final | `.venv\Scripts\ruff.exe format scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | 1 file reformatted  |
| ruff_check_audit_final | `.venv\Scripts\ruff.exe check scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | All checks passed!  |
| render_report_final | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.33 | 27.9 | 0 |  |
| final_git_status_before_stage | `git status -sb` | 0.13 | 14.9 | 0 | ## main...origin/main [ahead 4]  M CHANGELOG.md  M STATE.md ?? docs/audits/ ?? scripts/audit_lending_club.py  |
| diff_check | `git diff --check` | 0.12 | 14.8 | 0 | warning: in the working copy of 'CHANGELOG.md', LF will be replaced by CRLF the next time Git touches it warning: in the working copy of 'STATE.md', LF will be replaced by CRLF the next time Git touches it  |
| render_report_final | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.39 | 27.8 | 0 |  |
| ruff_format_audit_final | `.venv\Scripts\ruff.exe format scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | 1 file left unchanged  |
| ruff_check_audit_final | `.venv\Scripts\ruff.exe check scripts\audit_lending_club.py` | 0.07 | 1.8 | 0 | All checks passed!  |
| render_report_final | `.venv\Scripts\python.exe -m scripts.audit_lending_club report` | 0.33 | 27.7 | 0 |  |
| stage_authorized_files | `git add CHANGELOG.md STATE.md scripts/audit_lending_club.py docs/audits/lending-club-audit.md` | 0.12 | 14.5 | 128 | fatal: Unable to create 'C:/Users/Lenovo/Desktop/Glassbox/.git/index.lock': Permission denied  |
| stage_authorized_files | `git add CHANGELOG.md STATE.md scripts/audit_lending_club.py docs/audits/lending-club-audit.md` | 0.08 | 5.2 | 0 | warning: in the working copy of 'CHANGELOG.md', LF will be replaced by CRLF the next time Git touches it warning: in the working copy of 'STATE.md', LF will be replaced by CRLF the next time Git touches it warning: in the working copy of 'docs/audits/lending-club-audit.md', LF will be replaced by CRLF the next time Git touches it warning: in the working copy of 'scripts/audit_lending_club.py', LF will be replaced by CRLF the next time Git touches it  |
| staged_stat | `git diff --cached --stat` | 0.12 | 6.8 | 0 |  CHANGELOG.md                      \|    3 +  STATE.md                          \|    6 +  docs/audits/lending-club-audit.md \|  604 ++++++++++++++++  scripts/audit_lending_club.py     \| 1364 +++++++++++++++++++++++++++++++++++++  4 files changed, 1977 insertions(+)  |
| staged_check | `git diff --cached --check` | 0.12 | 15.8 | 0 |  |
| staged_names | `git diff --cached --name-only` | 0.12 | 6.8 | 0 | CHANGELOG.md STATE.md docs/audits/lending-club-audit.md scripts/audit_lending_club.py  |
| commit_audit | `git commit -m docs(audit): add Lending Club real-data audit` | 0.63 | 21.1 | 0 | [main 27e9fd3] docs(audit): add Lending Club real-data audit  4 files changed, 1977 insertions(+)  create mode 100644 docs/audits/lending-club-audit.md  create mode 100644 scripts/audit_lending_club.py  |
| final_log | `git log --oneline -3` | 0.12 | 12.4 | 0 | 27e9fd3 docs(audit): add Lending Club real-data audit 84ef083 bench: record corrected end-to-end results 62b46fe fix(modeling): use supported LightGBM eval arguments  |

## c. Dataset facts discovered

The file is 1,675,133,810 bytes, UTF-8 valid, has 2,260,702 physical lines including the header, and a 151-column header. The first 1,000 data rows and last 1,000 physical rows each had 151 fields; the tail’s last two records are non-data funding summaries padded to 151 fields, so field-count validation alone does not identify them. Ingested shape is 2,260,701 × 151; the Parquet copy is 275,897,913 bytes. No sanitized CSV was needed because ingestion succeeded; neither original nor CSV was changed.

The original CSV tail is documented in the ignored raw audit JSON. Source size is 1.675 GB; Parquet is 275,897,913 bytes (16.47% of CSV size). The ingestor reported rows 2,260,701, so the two summary rows are included along with 2,260,699 actual loan rows. Re-ingest returned the same dataset hash and `already registered`.

Glassbox made one global fallback decision: `csv_type_inference=all_varchar_fallback`, reason `A later value conflicted with sampled type inference`, evidence `fallback_scope=all columns`. It did not record the offending column/value or selectively retry columns. DuckDB `read_csv_auto(..., sample_size=-1)` inferred ordinary numeric amount/rate/score columns as numeric, dates and categorical/text columns as VARCHAR; the appendix lists DuckDB’s inferred type alongside Glassbox’s all-VARCHAR schema.

Examples of numeric strings: `loan_amnt=1000.0`, `int_rate=10.0` (values do not include a percent sign in this file), and `annual_inc=60000.0`; `term` is ` 36 months` / ` 60 months` and needs semantic parsing. The tested full columns `loan_amnt`, `int_rate`, and `annual_inc` had every non-null value parse as DOUBLE, so no percent signs or thousands separators appeared in those columns. Dates use `Mon-YYYY` (for example `issue_d=Apr-2008`, `earliest_cr_line=Apr-1934`). `id` and `url` have 2,260,701 and 2,260,668 distinct values respectively. `member_id` is entirely null. `desc` is 94.42% null; Glassbox reports max length 3,988 and non-null average length about 239.96. Other columns at least 95% null: `member_id, revol_bal_joint, sec_app_fico_range_low, sec_app_fico_range_high, sec_app_earliest_cr_line, sec_app_inq_last_6mths, sec_app_mort_acc, sec_app_open_acc, sec_app_revol_util, sec_app_open_act_il, sec_app_num_rev_accts, sec_app_chargeoff_within_12_mths, sec_app_collections_12_mths_ex_med, sec_app_mths_since_last_major_derog, hardship_type, hardship_reason, hardship_status, deferral_term, hardship_amount, hardship_start_date, hardship_end_date, payment_plan_start_date, hardship_length, hardship_dpd, hardship_loan_status, orig_projected_additional_accrued_interest, hardship_payoff_balance_amount, hardship_last_payment_amount, debt_settlement_flag_date, settlement_status, settlement_date, settlement_amount, settlement_percentage, settlement_term`. The profile summary has 150 columns with nulls and 108,486,249 null cells.

Target counts including nulls: Fully Paid: 1,076,751; Current: 878,317; Charged Off: 268,559; Late (31-120 days): 21,467; In Grace Period: 8,436; Late (16-30 days): 4,349; Does not meet the credit policy. Status:Fully Paid: 1,988; Does not meet the credit policy. Status:Charged Off: 761; Default: 40; <NULL>: 33.

### Type examples measured from ingested Parquet

| Column | VARCHAR non-null | Numeric parseable | Distinct | Examples / range |
|---|---:|---:|---:|---|
| term | 2,260,668 | 0 | 2 | ` 36 months` … ` 60 months` |
| int_rate | 2,260,668 | 2,260,668 | 673 | `10.0` … `9.99` |
| loan_amnt | 2,260,668 | 2,260,668 | 1,572 | `1000.0` … `9975.0` |
| issue_d | 2,260,668 | 0 | 139 | `Apr-2008` … `Sep-2018` |
| url | 2,260,668 | 0 | 2,260,668 | <redacted identifier/free-text samples> |
| title | 2,237,343 | 130 | 63,155 | <redacted identifier/free-text samples> |
| emp_title | 2,093,699 | 133 | 512,694 | <redacted identifier/free-text samples> |
| earliest_cr_line | 2,260,639 | 0 | 754 | `Apr-1934` … `Sep-2015` |
| id | 2,260,701 | 2,260,668 | 2,260,701 | <redacted identifier/free-text samples> |
| annual_inc | 2,260,664 | 2,260,664 | 89,368 | `0.0` … `999999.0` |

## d. Classifier and profiler review

With target: role counts are `{"BOOLEAN": 3, "CATEGORICAL": 92, "CONSTANT": 5, "HIGH_CARDINALITY": 41, "IDENTIFIER": 3, "NEAR_CONSTANT": 5, "TARGET": 1, "TEXT": 1}`. Without target: role counts are `{"BOOLEAN": 3, "CATEGORICAL": 93, "CONSTANT": 5, "HIGH_CARDINALITY": 41, "IDENTIFIER": 3, "NEAR_CONSTANT": 5, "TEXT": 1}` (loan_status follows ordinary type rules rather than TARGET). The profile estimates 5,216,648,412 bytes of in-memory data. Target-profile first visible run took 58.51 s / 1,725.2 MB but failed while writing Unicode to the default Windows code page; with `PYTHONUTF8=1`, it completed in 40.81 s / 1,702.5 MB. The latter and the no-target run (40.11 s / 1,694.9 MB) were cache hits; a further hit took 40.63 s / 1,694.5 MB. A counting wrapper around a further cache-hit profile measured 8 DataEngine API calls: `schema` 4, `sample` 1, `aggregate` 1, `top_value_share` 1 and `top_values` 1 (40.29 s / 1,693.8 MB). The normal CLI itself exposes no query count. The first attempt’s error was `UnicodeEncodeError` after work had completed; locale override avoided it. The text view prints all 151 rows in one unpaginated table, so it is not practical for a normal terminal. It also labels every dtype VARCHAR, so profile statistics such as min/max are lexical for numeric-looking strings.

### Suspected misclassifications / semantic mismatches

| Column(s) | Current role | Expected review | Evidence and reasoning |
|---|---|---|---|
| `loan_amnt` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 1572, null 0.0%, sample `['1800.0', '5650.0', '25000.0', '25500.0', '15000.0']`. |
| `funded_amnt` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 1572, null 0.0%, sample `['1800.0', '5650.0', '25000.0', '25500.0', '15000.0']`. |
| `funded_amnt_inv` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 10057, null 0.0%, sample `['1800.0', '5650.0', '25000.0', '25500.0', '15000.0']`. |
| `int_rate` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 673, null 0.0%, sample `['7.49', '16.59', '9.76', '19.99', '7.89']`. |
| `installment` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 93301, null 0.0%, sample `['55.99', '200.29', '528.23', '675.46', '469.29']`. |
| `emp_title` | HIGH_CARDINALITY | TEXT | Free-form prose/job title; high cardinality and representative text values. Distinct 512694, null 7.4%, sample `<redacted free-text/identifier values>`. |
| `annual_inc` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 89368, null 0.0%, sample `['50000.0', '30000.0', '87000.0', '75072.0', '112000.0']`. |
| `issue_d` | CATEGORICAL | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 139, null 0.0%, sample `['Dec-2015', 'Dec-2015', 'Dec-2015', 'Dec-2015', 'Dec-2015']`. |
| `title` | HIGH_CARDINALITY | TEXT | Free-form prose/job title; high cardinality and representative text values. Distinct 63155, null 1.0%, sample `<redacted free-text/identifier values>`. |
| `dti` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 10845, null 0.1%, sample `['8.28', '16.08', '16.17', '13.12', '18.15']`. |
| `delinq_2yrs` | CATEGORICAL | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. Distinct 37, null 0.0%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `earliest_cr_line` | CATEGORICAL | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 754, null 0.0%, sample `['Dec-2001', 'Oct-2008', 'Oct-1987', 'Feb-2008', 'Mar-2001']`. |
| `fico_range_low` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 48, null 0.0%, sample `['690.0', '745.0', '695.0', '760.0', '745.0']`. |
| `fico_range_high` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 48, null 0.0%, sample `['694.0', '749.0', '699.0', '764.0', '749.0']`. |
| `inq_last_6mths` | CATEGORICAL | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. Distinct 28, null 0.0%, sample `['0.0', '2.0', '0.0', '1.0', '0.0']`. |
| `mths_since_last_delinq` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 173, null 51.2%, sample `['31.0', '25.0', '76.0', '25.0', '36.0']`. |
| `mths_since_last_record` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 129, null 84.1%, sample `['31.0', '80.0', '41.0', '85.0', '75.0']`. |
| `open_acc` | CATEGORICAL | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. Distinct 91, null 0.0%, sample `['6.0', '13.0', '17.0', '5.0', '4.0']`. |
| `pub_rec` | CATEGORICAL | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. Distinct 43, null 0.0%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `revol_bal` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 102251, null 0.0%, sample `['12327.0', '3354.0', '27964.0', '2904.0', '7392.0']`. |
| `revol_util` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 1430, null 0.1%, sample `['63.2', '14.5', '62.8', '17.1', '54.8']`. |
| `total_acc` | CATEGORICAL | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. Distinct 152, null 0.0%, sample `['12.0', '17.0', '29.0', '10.0', '13.0']`. |
| `out_prncp` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 356141, null 0.0%, sample `['0.0', '0.0', '10159.29', '0.0', '0.0']`. |
| `out_prncp_inv` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 368481, null 0.0%, sample `['0.0', '0.0', '10159.29', '0.0', '0.0']`. |
| `total_pymnt` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 1633878, null 0.0%, sample `['1825.83', '4080.85', '20567.08', '5141.87', '16681.0815213551']`. |
| `total_pymnt_inv` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 1311099, null 0.0%, sample `['1825.83', '4080.85', '20567.08', '5141.87', '16681.08']`. |
| `total_rec_prncp` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 486463, null 0.0%, sample `['1800.0', '758.88', '14840.71', '1028.02', '15000.0']`. |
| `total_rec_int` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 635921, null 0.0%, sample `['25.83', '437.65', '5726.37', '1645.5', '1681.08']`. |
| `total_rec_late_fee` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 18375, null 0.0%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `recoveries` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 132777, null 0.0%, sample `['0.0', '2884.32', '0.0', '2468.35', '0.0']`. |
| `collection_recovery_fee` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 146222, null 0.0%, sample `['0.0', '519.1776000014', '0.0', '444.30300000000005', '0.0']`. |
| `last_pymnt_d` | CATEGORICAL | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 136, null 0.1%, sample `['Jul-2016', 'Jul-2016', 'Mar-2019', 'May-2016', 'Jun-2018']`. |
| `last_pymnt_amnt` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 704467, null 0.0%, sample `['247.75', '200.29', '528.23', '675.46', '78.25']`. |
| `next_pymnt_d` | NEAR_CONSTANT | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 106, null 59.5%, sample `['Apr-2019', 'Apr-2019', 'Apr-2019', 'Apr-2019', 'Apr-2019']`. |
| `last_credit_pull_d` | CATEGORICAL | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 141, null 0.0%, sample `['Sep-2018', 'Mar-2019', 'Mar-2019', 'Nov-2016', 'Feb-2019']`. |
| `last_fico_range_high` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 72, null 0.0%, sample `['714.0', '654.0', '704.0', '524.0', '769.0']`. |
| `last_fico_range_low` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 71, null 0.0%, sample `['710.0', '650.0', '700.0', '520.0', '765.0']`. |
| `collections_12_mths_ex_med` | CATEGORICAL | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. Distinct 16, null 0.0%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `mths_since_last_major_derog` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 183, null 74.3%, sample `['76.0', '19.0', '52.0', '61.0', '18.0']`. |
| `policy_code` | CONSTANT | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. Distinct 1, null 0.0%, sample `['1.0', '1.0', '1.0', '1.0', '1.0']`. |
| `annual_inc_joint` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 17633, null 94.7%, sample `['88812.0', '86000.0', '105000.0', '151000.0', '216000.0']`. |
| `dti_joint` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 4018, null 94.7%, sample `['18.38', '8.09', '34.35', '32.34', '24.78']`. |
| `acc_now_delinq` | NEAR_CONSTANT | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. Distinct 9, null 0.0%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `tot_coll_amt` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 15574, null 3.1%, sample `['0.0', '0.0', '296.0', '0.0', '0.0']`. |
| `tot_cur_bal` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 487688, null 3.1%, sample `['182278.0', '102650.0', '229263.0', '151635.0', '48859.0']`. |
| `open_act_il` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 54, null 38.3%, sample `['0.0', '1.0', '2.0', '2.0', '1.0']`. |
| `open_il_24m` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 31, null 38.3%, sample `['0.0', '1.0', '0.0', '0.0', '1.0']`. |
| `mths_since_rcnt_il` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 405, null 40.3%, sample `['100.0', '12.0', '59.0', '31.0', '16.0']`. |
| `total_bal_il` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 162249, null 38.3%, sample `['0.0', '6079.0', '901.0', '20848.0', '15954.0']`. |
| `il_util` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 280, null 47.3%, sample `['76.0', '5.0', '63.0', '64.0', '42.0']`. |
| `open_rv_24m` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 50, null 38.3%, sample `['3.0', '4.0', '3.0', '1.0', '0.0']`. |
| `max_bal_bc` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 33726, null 38.3%, sample `['4288.0', '1435.0', '6680.0', '2889.0', '7392.0']`. |
| `all_util` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 188, null 38.3%, sample `['63.0', '30.0', '46.0', '48.0', '68.0']`. |
| `total_rev_hi_lim` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 34220, null 3.1%, sample `['19500.0', '23100.0', '44500.0', '17000.0', '13500.0']`. |
| `inq_fi` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 33, null 38.3%, sample `['0.0', '0.0', '1.0', '0.0', '1.0']`. |
| `total_cu_tl` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 62, null 38.3%, sample `['2.0', '0.0', '0.0', '0.0', '0.0']`. |
| `inq_last_12m` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 48, null 38.3%, sample `['0.0', '2.0', '0.0', '1.0', '0.0']`. |
| `acc_open_past_24mths` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 57, null 2.2%, sample `['4.0', '5.0', '3.0', '2.0', '1.0']`. |
| `avg_cur_bal` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 88597, null 3.1%, sample `['30380.0', '8554.0', '13486.0', '30327.0', '12215.0']`. |
| `bc_open_to_buy` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 91500, null 3.3%, sample `['3392.0', '5467.0', '12574.0', '14096.0', '6108.0']`. |
| `bc_util` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 1494, null 3.4%, sample `['72.4', '21.9', '67.2', '17.1', '54.8']`. |
| `delinq_amnt` | NEAR_CONSTANT | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 2617, null 0.0%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `mo_sin_old_il_acct` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 566, null 6.2%, sample `['101.0', '12.0', '148.0', '78.0', '160.0']`. |
| `mo_sin_old_rev_tl_op` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 787, null 3.1%, sample `['168.0', '86.0', '338.0', '71.0', '177.0']`. |
| `mo_sin_rcnt_rev_tl_op` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 333, null 3.1%, sample `['2.0', '1.0', '16.0', '2.0', '73.0']`. |
| `mo_sin_rcnt_tl` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 232, null 3.1%, sample `['2.0', '1.0', '16.0', '2.0', '16.0']`. |
| `mort_acc` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 47, null 2.2%, sample `['1.0', '2.0', '3.0', '3.0', '0.0']`. |
| `mths_since_recent_bc` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 546, null 3.2%, sample `['2.0', '13.0', '16.0', '2.0', '103.0']`. |
| `mths_since_recent_bc_dlq` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 177, null 77.0%, sample `['76.0', '25.0', '4.0', '61.0', '52.0']`. |
| `mths_since_recent_revol_delinq` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 179, null 67.3%, sample `['31.0', '76.0', '25.0', '36.0', '23.0']`. |
| `num_accts_ever_120_pd` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 44, null 3.1%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `num_actv_bc_tl` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 42, null 3.1%, sample `['3.0', '2.0', '8.0', '2.0', '1.0']`. |
| `num_actv_rev_tl` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 57, null 3.1%, sample `['4.0', '4.0', '11.0', '2.0', '1.0']`. |
| `num_bc_sats` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 60, null 2.6%, sample `['3.0', '4.0', '8.0', '2.0', '2.0']`. |
| `num_bc_tl` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 76, null 3.1%, sample `['4.0', '7.0', '10.0', '2.0', '8.0']`. |
| `num_il_tl` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 122, null 3.1%, sample `['3.0', '1.0', '9.0', '5.0', '4.0']`. |
| `num_op_rev_tl` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 81, null 3.1%, sample `['5.0', '11.0', '13.0', '2.0', '2.0']`. |
| `num_rev_accts` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 117, null 3.1%, sample `['8.0', '14.0', '17.0', '2.0', '8.0']`. |
| `num_rev_tl_bal_gt_0` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 50, null 3.1%, sample `['4.0', '4.0', '11.0', '2.0', '1.0']`. |
| `num_sats` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 91, null 2.6%, sample `['6.0', '13.0', '17.0', '5.0', '4.0']`. |
| `num_tl_120dpd_2m` | NEAR_CONSTANT | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. Distinct 7, null 6.8%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `num_tl_30dpd` | NEAR_CONSTANT | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. Distinct 5, null 3.1%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `num_tl_90g_dpd_24m` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 34, null 3.1%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `num_tl_op_past_12m` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 33, null 3.1%, sample `['1.0', '2.0', '0.0', '1.0', '0.0']`. |
| `pct_tl_nvr_dlq` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 690, null 3.1%, sample `['100.0', '100.0', '96.6', '100.0', '100.0']`. |
| `percent_bc_gt_75` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 284, null 3.3%, sample `['66.7', '33.3', '37.5', '0.0', '0.0']`. |
| `tax_liens` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 42, null 0.0%, sample `['0.0', '0.0', '0.0', '0.0', '0.0']`. |
| `tot_hi_cred_lim` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 529972, null 3.1%, sample `['194500.0', '137665.0', '304470.0', '181863.0', '71542.0']`. |
| `total_bal_ex_mort` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 212777, null 2.2%, sample `['12327.0', '9433.0', '28865.0', '23752.0', '48859.0']`. |
| `total_bc_limit` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 20309, null 2.2%, sample `['12300.0', '7000.0', '38300.0', '17000.0', '13500.0']`. |
| `total_il_high_credit_limit` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 194137, null 3.1%, sample `['0.0', '8000.0', '18370.0', '32996.0', '25000.0']`. |
| `revol_bal_joint` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 56875, null 95.2%, sample `['33792.0', '6094.0', '49811.0', '72841.0', '109782.0']`. |
| `sec_app_fico_range_low` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 62, null 95.2%, sample `['670.0', '760.0', '660.0', '755.0', '755.0']`. |
| `sec_app_fico_range_high` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 62, null 95.2%, sample `['674.0', '764.0', '664.0', '759.0', '759.0']`. |
| `sec_app_earliest_cr_line` | CATEGORICAL | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 663, null 95.2%, sample `['Dec-1992', 'Mar-1972', 'Sep-1998', 'Jul-2002', 'May-1985']`. |
| `sec_app_open_acc` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 67, null 95.2%, sample `['7.0', '13.0', '13.0', '12.0', '4.0']`. |
| `sec_app_revol_util` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 1216, null 95.3%, sample `['71.6', '12.4', '78.1', '31.3', '52.6']`. |
| `sec_app_open_act_il` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 40, null 95.2%, sample `['0.0', '0.0', '3.0', '4.0', '2.0']`. |
| `sec_app_num_rev_accts` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 86, null 95.2%, sample `['9.0', '13.0', '10.0', '8.0', '6.0']`. |
| `sec_app_mths_since_last_major_derog` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 140, null 98.4%, sample `['46.0', '35.0', '0.0', '47.0', '79.0']`. |
| `hardship_type` | CONSTANT | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. Distinct 1, null 99.5%, sample `['INTEREST ONLY-3 MONTHS DEFERRAL', 'INTEREST ONLY-3 MONTHS DEFERRAL', 'INTEREST ONLY-3 MONTHS DEFERRAL', 'INTEREST ONLY-3 MONTHS DEFERRAL', 'INTEREST`. |
| `deferral_term` | CONSTANT | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. Distinct 1, null 99.5%, sample `['3.0', '3.0', '3.0', '3.0', '3.0']`. |
| `hardship_amount` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 9162, null 99.5%, sample `['97.75', '40.24', '25.49', '120.77', '87.59']`. |
| `hardship_start_date` | CATEGORICAL | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 27, null 99.5%, sample `['Sep-2017', 'Sep-2018', 'Sep-2017', 'Oct-2017', 'Apr-2018']`. |
| `hardship_end_date` | CATEGORICAL | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 28, null 99.5%, sample `['Nov-2017', 'Dec-2018', 'Nov-2017', 'Jan-2018', 'Jun-2018']`. |
| `payment_plan_start_date` | CATEGORICAL | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 27, null 99.5%, sample `['Sep-2017', 'Oct-2018', 'Sep-2017', 'Nov-2017', 'Apr-2018']`. |
| `hardship_length` | CONSTANT | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. Distinct 1, null 99.5%, sample `['3.0', '3.0', '3.0', '3.0', '3.0']`. |
| `hardship_dpd` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 34, null 99.5%, sample `['0.0', '25.0', '0.0', '10.0', '25.0']`. |
| `orig_projected_additional_accrued_interest` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 7487, null 99.6%, sample `['293.25', '120.72', '76.47', '362.31', '262.77']`. |
| `hardship_payoff_balance_amount` | IDENTIFIER | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 10893, null 99.5%, sample `['8893.57', '3626.51', '3230.68', '18531.34', '16271.64']`. |
| `hardship_last_payment_amount` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 9045, null 99.5%, sample `['0.13', '52.53', '0.17', '158.4', '129.57']`. |
| `debt_settlement_flag_date` | CATEGORICAL | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 83, null 98.5%, sample `['Apr-2017', 'Aug-2018', 'Aug-2018', 'Oct-2018', 'May-2018']`. |
| `settlement_date` | CATEGORICAL | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. Distinct 90, null 98.5%, sample `['Apr-2017', 'Aug-2018', 'Jul-2018', 'Jul-2017', 'Apr-2018']`. |
| `settlement_amount` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 21941, null 98.5%, sample `['2684.32', '7002.8', '1429.56', '9186.31', '2164.44']`. |
| `settlement_percentage` | HIGH_CARDINALITY | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 2070, null 98.5%, sample `['51.68', '50.0', '45.0', '45.0', '50.0']`. |
| `settlement_term` | CATEGORICAL | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. Distinct 40, null 98.5%, sample `['1.0', '24.0', '12.0', '15.0', '12.0']`. |

Main findings: `id` and `url` are correctly recognized as identifiers, but `id` has an in-sample stump lift of 0.2276 because its sequence tracks time; both must be excluded to prevent memorization. `member_id` is all-null and correctly unusable. `desc` is classified TEXT, but `emp_title` and `title` are HIGH_CARDINALITY rather than free-form text. `issue_d` and the other `Mon-YYYY` dates are categorical because VARCHAR date parsing misses this format. Numeric strings such as `loan_amnt`, `int_rate`, `annual_inc`, `installment`, FICO, counts and balances become categorical/high-cardinality instead of numerical. `grade`, `sub_grade`, `emp_length`, and `term` are categorical but ordered; the role set cannot express ordinal semantics. `zip_code` has 956 levels (masked ZIP fragments), but is classified CATEGORICAL and not separately identified as a high-risk geographic code. All-null hardship fields become constants; sparse hardship/settlement fields may remain ordinary categories even though their missingness is outcome-dependent. Sample evidence appears in the full appendix.

## e. Plan and problem-detection review

`loan_status` is a string-like 9-class target, not a binary task. Under the documented detection rules it should be multiclass classification with nine observed labels; the intended default metric would be `f1_macro`, but no ProblemSpec/metric is emitted. The full observed counts range from 40 `Default` rows to 1,076,751 `Fully Paid`; 33 target rows are null. All requested plan variants (linear default 2 GB, GBDT 2 GB, linear 3 GB, GBDT 3 GB) fail with the exact typed `DataError: Every target class must have at least 10 rows`. The CLI’s target group count uses `count(target)`; for the null group that produces zero, and `detect_problem` then treats zero as an observed class. The check should drop/count null targets separately and only apply minimum class size to non-null labels. Consequently there is no detected problem spec, metric, split, training mode, column plan or memory estimate to report. The resulting included-column count and leaky-column count are not observable because all plans stop before returning a spec; the 35 explicit exclusion candidates in the run commands therefore cannot be confirmed as effective. No way to filter target rows or select columns by pattern is available; callers must pre-filter/project with DuckDB and write a derivative dataset themselves.

## f. Manual leakage ranking (deterministic 200,000-row sample)

The helper selected exactly 200,000 rows deterministically by hash of Parquet row number and seed 42, then projected one column at a time. The sample contained 4 null target rows and 6 `Default` rows. Categorical scores are normalized mutual information. Numeric scores are in-sample depth-1 decision-tree accuracy lift over the sample majority baseline (0.476525); this is a ranking screen, not an unbiased CV estimate. Null-pattern NMI is shown separately.

| Rank | Column | Score kind | Score | Null-pattern NMI | Null % | Distinct in sample |
|---:|---|---|---:|---:|---:|---:|
| 1 | `next_pymnt_d` | categorical_normalized_mutual_information | 0.7826 | 0.7797 | 59.41% | 71 |
| 2 | `out_prncp` | numeric_stump_accuracy_lift | 0.3880 | 0.0004 | 0.00% | 55,733 |
| 3 | `out_prncp_inv` | numeric_stump_accuracy_lift | 0.3880 | 0.0004 | 0.00% | 56,766 |
| 4 | `last_pymnt_d` | categorical_normalized_mutual_information | 0.3011 | 0.0047 | 0.11% | 132 |
| 5 | `last_pymnt_amnt` | numeric_stump_accuracy_lift | 0.2299 | 0.0004 | 0.00% | 107,031 |
| 6 | `id` | numeric_stump_accuracy_lift | 0.2276 | 0.0000 | 0.00% | 200,000 |
| 7 | `open_acc_6m` | categorical_normalized_mutual_information | 0.1402 | 0.2029 | 38.40% | 16 |
| 8 | `open_act_il` | categorical_normalized_mutual_information | 0.1170 | 0.2029 | 38.40% | 42 |
| 9 | `open_il_12m` | categorical_normalized_mutual_information | 0.1474 | 0.2029 | 38.40% | 14 |
| 10 | `open_il_24m` | categorical_normalized_mutual_information | 0.1297 | 0.2029 | 38.40% | 24 |
| 11 | `total_bal_il` | categorical_normalized_mutual_information | 0.1329 | 0.2029 | 38.40% | 62,500 |
| 12 | `open_rv_12m` | categorical_normalized_mutual_information | 0.1328 | 0.2029 | 38.40% | 22 |
| 13 | `open_rv_24m` | categorical_normalized_mutual_information | 0.1181 | 0.2029 | 38.40% | 38 |
| 14 | `max_bal_bc` | categorical_normalized_mutual_information | 0.0827 | 0.2029 | 38.40% | 20,023 |
| 15 | `inq_fi` | categorical_normalized_mutual_information | 0.1363 | 0.2029 | 38.40% | 24 |
| 16 | `total_cu_tl` | categorical_normalized_mutual_information | 0.1299 | 0.2029 | 38.40% | 45 |
| 17 | `inq_last_12m` | categorical_normalized_mutual_information | 0.1235 | 0.2029 | 38.40% | 34 |
| 18 | `all_util` | categorical_normalized_mutual_information | 0.0800 | 0.2027 | 38.41% | 157 |
| 19 | `last_credit_pull_d` | categorical_normalized_mutual_information | 0.1898 | 0.0004 | 0.00% | 127 |
| 20 | `total_rec_prncp` | numeric_stump_accuracy_lift | 0.1887 | 0.0004 | 0.00% | 77,772 |
| 21 | `mths_since_rcnt_il` | categorical_normalized_mutual_information | 0.0776 | 0.1772 | 40.35% | 282 |
| 22 | `url` | categorical_normalized_mutual_information | 0.1594 | 0.0004 | 0.00% | 199,997 |
| 23 | `total_pymnt` | numeric_stump_accuracy_lift | 0.1432 | 0.0004 | 0.00% | 180,892 |
| 24 | `total_pymnt_inv` | numeric_stump_accuracy_lift | 0.1427 | 0.0004 | 0.00% | 174,697 |
| 25 | `il_util` | categorical_normalized_mutual_information | 0.0535 | 0.1206 | 47.32% | 201 |
| 26 | `issue_d` | categorical_normalized_mutual_information | 0.1057 | 0.0004 | 0.00% | 140 |
| 27 | `emp_title` | categorical_normalized_mutual_information | 0.0841 | 0.0022 | 7.28% | 73,945 |
| 28 | `recoveries` | numeric_stump_accuracy_lift | 0.0811 | 0.0004 | 0.00% | 14,906 |
| 29 | `collection_recovery_fee` | numeric_stump_accuracy_lift | 0.0775 | 0.0004 | 0.00% | 14,785 |
| 30 | `desc` | categorical_normalized_mutual_information | 0.0682 | 0.0505 | 94.38% | 11,212 |

### Fields excluded for the binary comparison

The audit attempted to exclude these 35 columns: `out_prncp`, `out_prncp_inv`, `total_pymnt`, `total_pymnt_inv`, `total_rec_prncp`, `total_rec_int`, `total_rec_late_fee`, `recoveries`, `collection_recovery_fee`, `last_pymnt_d`, `last_pymnt_amnt`, `next_pymnt_d`, `last_credit_pull_d`, `last_fico_range_high`, `last_fico_range_low`, `hardship_flag`, `hardship_type`, `hardship_reason`, `hardship_status`, `hardship_amount`, `hardship_start_date`, `hardship_end_date`, `hardship_length`, `hardship_dpd`, `hardship_loan_status`, `payment_plan_start_date`, `hardship_payoff_balance_amount`, `hardship_last_payment_amount`, `debt_settlement_flag`, `debt_settlement_flag_date`, `settlement_status`, `settlement_date`, `settlement_amount`, `settlement_percentage`, `settlement_term`. `id` and `url` are classifier-recommended identifier exclusions but were not added to CLI overrides because no plan/run advanced far enough to print/record the effective feature list; the exclusion runs use exactly the explicit list above.

| Column group | Confidence | Evidence |
|---|---|---|
| `next_pymnt_d` | High | 0.7826 NMI; 59.41% null and scheduled payment availability follows servicing/status. |
| `out_prncp` | High | 0.3880 in-sample stump lift; remaining principal is a post-origination account state. |
| `out_prncp_inv` | High | 0.3880 in-sample stump lift; remaining principal is a post-origination account state. |
| `last_pymnt_d` | High | 0.3011 NMI for last payment month and 0.2299 stump lift for amount; both occur after issue. |
| `last_pymnt_amnt` | High | 0.3011 NMI for last payment month and 0.2299 stump lift for amount; both occur after issue. |
| `last_credit_pull_d` | Medium | 0.1898 NMI; last pull timing reflects later account servicing. |
| `total_rec_prncp` | High | Repayment totals are accumulated after origination and encode repayment/charge-off outcome. |
| `total_rec_int` | High | Repayment totals are accumulated after origination and encode repayment/charge-off outcome. |
| `total_rec_late_fee` | High | Repayment totals are accumulated after origination and encode repayment/charge-off outcome. |
| `total_pymnt` | High | 0.1432/0.1427 score; realized payment totals are direct post-outcome information. |
| `total_pymnt_inv` | High | 0.1432/0.1427 score; realized payment totals are direct post-outcome information. |
| `recoveries` | High | Recovery values are created after delinquency/charge-off; high-confidence post-outcome leakage. |
| `collection_recovery_fee` | High | Recovery values are created after delinquency/charge-off; high-confidence post-outcome leakage. |
| `last_fico_range_low` | Medium | Latest FICO ranges can be refreshed after origination and reflect subsequent credit condition. |
| `last_fico_range_high` | Medium | Latest FICO ranges can be refreshed after origination and reflect subsequent credit condition. |
| `hardship_flag` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_type` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_reason` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_status` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_amount` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_start_date` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_end_date` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_length` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_dpd` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_loan_status` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `payment_plan_start_date` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_payoff_balance_amount` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `hardship_last_payment_amount` | High | Hardship status, amounts, dates, reason and payment-plan fields describe post-origination interventions; many are sparse or all-null. |
| `debt_settlement_flag` | High | Settlement flag/date/status/amount/percentage/term describe a later resolution path. |
| `debt_settlement_flag_date` | High | Settlement flag/date/status/amount/percentage/term describe a later resolution path. |
| `settlement_status` | High | Settlement flag/date/status/amount/percentage/term describe a later resolution path. |
| `settlement_date` | High | Settlement flag/date/status/amount/percentage/term describe a later resolution path. |
| `settlement_amount` | High | Settlement flag/date/status/amount/percentage/term describe a later resolution path. |
| `settlement_percentage` | High | Settlement flag/date/status/amount/percentage/term describe a later resolution path. |
| `settlement_term` | High | Settlement flag/date/status/amount/percentage/term describe a later resolution path. |
| `open_acc_6m` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `open_act_il` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `open_il_12m` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `open_il_24m` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `open_rv_12m` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `open_rv_24m` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `total_bal_il` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `max_bal_bc` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `inq_fi` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `total_cu_tl` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `inq_last_12m` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `all_util` | Medium | These later-vintage credit-bureau fields have a 38.40% common null pattern (NMI 0.2029); likely availability/vintage signal. Medium confidence as leakage, high confidence as temporal/missingness shift. |
| `id` | Medium | Not outcome leakage by creation but row/loan identifiers; id shows a 0.2276 in-sample lift through time ordering. Exclude as identifiers. |
| `url` | Medium | Not outcome leakage by creation but row/loan identifiers; id shows a 0.2276 in-sample lift through time ordering. Exclude as identifiers. |

## g. Run results

The generated binary Parquet includes only the original `loan_status` values `Fully Paid` and `Charged Off`; no mapping column was added and the source remains unchanged. It contains 1,345,310 rows (1,076,751 Fully Paid; 268,559 Charged Off), size 161,946,248 bytes.

| Dataset / exclusions | Budget GB | Exit | Wall s | Peak RSS MB | Result shown to user |
|---|---:|---:|---:|---:|---|
| Binary, no exclusions | 2 | 1 | 53.88 | 1725.8 | `glassbox run failed: No trainer fits 50,000 rows within 1,503,238,553 bytes; out-of-core training arrives in M4` |
| Binary, explicit leaky exclusions | 2 | 1 | 18.24 | 880.5 | `glassbox run failed: No trainer fits 50,000 rows within 1,503,238,553 bytes; out-of-core training arrives in M4` |
| Binary, no exclusions | 3 | 1 | 17.17 | 858.3 | `glassbox run failed: No trainer fits 50,000 rows within 2,254,857,830 bytes; out-of-core training arrives in M4` |
| Binary, explicit leaky exclusions | 3 | 1 | 17.35 | 873.6 | `glassbox run failed: No trainer fits 50,000 rows within 2,254,857,830 bytes; out-of-core training arrives in M4` |
| Full multiclass, LightGBM | 2 | 1 | 22.98 | 1607.5 | `glassbox run failed: Every target class must have at least 10 rows` |

All binary runs fail in planner/eligibility before model training: no validation or test metrics, winner, package or prediction output exists. The leak/no-leak metric difference is therefore not measurable; no zero or dummy score is implied. Full multiclass also fails at null class counting. Package manifest/README/training source and held-out predict could not be verified because no successful run yielded a package.

## h. Issues sorted by severity

| ID | Severity | Category | Evidence | Suspected root cause | Proposed fix | Target | Catching test |
|---|---|---|---|---|---|---|---|
| LC-01 | blocker | correctness / planning | All four plan runs fail despite every observed class >=40; 33 null target rows; `count(target)` yields zero for null group. | `src/glassbox/cli/main.py` target_counts and `modeling/problem.py::detect_problem`. | Exclude null group from class-count validation; report rows dropped separately. | M2 part 1 | Plan a dataset with null targets and class counts >=10; assert task detection succeeds and dropped count is exact. |
| LC-02 | blocker | performance / missing feature | Binary runs at 2/3 GB with and without 34 exclusions fail “No trainer fits 50,000 rows”; 18–54 s, no model stage. | `modeling/preprocessing/planner.py` memory estimate and categorical expansion on all-VARCHAR source. | Typed ingestion and feature projection first; estimate observed post-transform width with a projection cap. | M2 part 1 | Realistic 150-column string-heavy fixture must produce an actionable plan or specific unsupported-feature reason. |
| LC-03 | high | typing / correctness | CSV ingest decision falls back all 151 cols; DuckDB auto types numeric fields as numeric while Glassbox schema says VARCHAR. | `ingest/convert.py::csv_to_parquet` all-file fallback. | Identify conflicting columns and retry only those as VARCHAR; keep per-column fallback evidence. | M2 part 1 | Mixed numeric + late bad value in one column preserves other numeric dtypes and names culprit. |
| LC-04 | high | classifier | `issue_d` (139 values), `earliest_cr_line` (754) and date fields are CATEGORICAL; numeric amounts/rates/codes all VARCHAR and often categorical. | `profiling/classifier.py` dtype-based rules and parse formats. | Add safe numeric/date parse analyzers with parse coverage and ambiguity evidence. | M2 part 1 | Lending Club-like strings: `Apr-2008`, ` 36 months`, decimal amounts; assert intended parse/review roles. |
| LC-05 | high | UX / correctness | Profile completed but CLI exited 1 with Windows `UnicodeEncodeError` on sample values; PYTHONUTF8=1 made it succeed. | `cli/main.py` profile text/JSON printing to console encoding. | Force UTF-8 safe output or escape unsupported terminal chars. | M2 part 1 | CliRunner or subprocess with cp1252 stream and emoji/private-use samples exits 0. |
| LC-06 | high | memory / performance | Profile cache-hit command still used ~1.70 GB RSS and ~40 s; fresh run 1.73 GB. | `profiling/profiler.py` profile materialization and CLI call path; Windows DuckDB process baseline. | Measure stage RSS and remove repeated scans/materialization; cache hit should not read every data column. | M2 part 1 | Large Parquet cache-hit test asserts query count zero and bounded RSS/time. |
| LC-07 | high | ingestion / correctness | 2 summary records with prose in first field padded to 151 columns were accepted; dataset has 2,260,701 rows, not only 2,260,699 loans. | `ingest/formats.py` validates row structure but no domain-summary/footer detection. | Detect footer/non-data rows via malformed record/schema/content and require an explicit report/removal policy. | M2 part 1 | CSV fixture with padded footer is rejected or explicitly excluded with exact count/evidence. |
| LC-08 | medium | performance | Raw ingest took 64.34 s and peaked 1,254.9 MB for 1.675 GB CSV; output 275.9 MB. | `ingest/convert.py` type inference/fallback plus DuckDB scan. | Column-specific retry and conversion staging should avoid repeated full scans. | M2 part 1 | 2M ingest benchmark records scans, peak RSS, and fallback retry count. |
| LC-09 | medium | missing feature | `glassbox run --help` has `--exclude` but no row predicate, select columns, or pattern/wildcard exclusions; all 4 requested workflows needed pre-built binary Parquet. | CLI command surface, no filter planner. | Add safe SQL-free row/column selection spec and glob pattern expansion with ledger evidence. | M2 part 1 | CLI tests for explicit row filter and `hardship_*` expansion with ledger entries. |
| LC-10 | medium | UX | Profile text emits all 151 columns as one unpaginated table; terminal output is long and no max-columns/quiet option exists. | `cli/main.py::profile`. | Add `--columns`, `--max-rows`, pattern filters, compact output and file export. | M2 part 1 | Snapshot output with 151 columns remains bounded/readable and states omitted count. |
| LC-11 | medium | leakage / evaluation | `next_pymnt_d` NMI .7826; remaining-principal stump lift .388; random split mixes 2007–2018 cohorts. | No leakage analyzer or temporal split in M1. | M2 leakage detector and date-aware split; default recommendation should flag servicing fields. | M2 part 1 | Synthetic post-outcome fields rank and are warned; time split prevents issue-month overlap. |
| LC-12 | low | correctness / data quality | `id` has 0.2276 in-sample stump lift due sequence/time order; URL uniqueness near row count. | Sampling association screen is in-sample and identifiers are not automatically excluded in CLI runs. | Exclude identifiers by default or require explicit override; distinguish association from predictive validation. | M2 part 1 | Identifier-only synthetic data cannot enter planned feature list by default. |
| LC-13 | low | UX / reproducibility | CLI prints no aggregate-query count; cache profile reports times but not why commands still take ~40 s. | Profile output schema omits query accounting and command exposes only report timing. | Add query count and cache hit/miss plus stage-level timings to CLI/ledger. | M2 part 1 | Counting DataEngine wrapper compares cold and cache-hit query counts. |

LC-01 through LC-07 are observed correctness/performance bugs or failures in existing behavior. LC-09 and LC-10 are missing capabilities. LC-11 is a missing M2 analyzer/split feature, not a claim that M1 promised leakage detection.

## i. What worked well

Magic-byte CSV detection ignored the filename extension. Streaming ingestion completed, generated stable content/schema hashes, recorded the all-VARCHAR fallback explicitly, and re-ingest was idempotent. Local Parquet compressed the source to 16.47% of CSV bytes. Profile/classification produced one ledger-backed result for 151 columns and cache reuse avoided recomputing aggregates. DuckDB could create the binary subset quickly (11.92 s, 2.20 GB sampled peak; 1,345,310 rows). The audit itself uses bounded file inspection and stores all derived datasets/results under ignored paths.

## j. Recommended additions to M2 part 1 prompt

- Define a CSV type-inference fixture with a late conflict in one column and require other columns to retain inferred numeric/date types.
- Include `Mon-YYYY`, padded ` 36 months`, decimal numeric strings, URL/ID, UTF-8 emoji/private-use values, empty columns, and footer summary rows in analyzer fixtures.
- Specify null-target semantics: exclude target nulls before class counting, report dropped row count, and enforce minimum size only on observed classes.
- Require parser coverage evidence and explicit ambiguity handling for numeric strings, ordinal vocabularies, month-date strings, ZIP/state codes, and text.
- Make full-column profiling cache hits report zero DataEngine calls, cache status, query counts, stage time and peak RSS; test on 150 columns and 2M rows.
- Require plan estimates to include categorical expansion/cardinality, a configurable feature cap, projected columns, and an actionable failure when no trainer can fit minimum rows.
- Add a realistic 200K association benchmark with streaming/projected scans (never a wide pandas materialization), plus unit tests for null-pattern association and temporal drift.
- Make `--exclude` repeatable and add `--exclude-pattern`, `--select`, `--where`/filter spec, `--max-columns`, `--quiet`, output file and progress behavior; record every expansion in the ledger.
- Add a padded non-data footer acceptance test and require source row count, accepted/rejected row counts, examples, and a visible decision.
- Require CLI tests under a restricted Windows code page and ensure JSON/text output remains UTF-8-safe.

## k. Appendix: complete column table

`distinct` is exact for the all-VARCHAR schema. Sample values are truncated to 100 characters for this report; the full JSON result remains in ignored `benchmarks/results/audit/lending_club.json`.

| Column | Glassbox dtype | DuckDB inferred | Classifier role | Confidence | Review | Null % | Distinct | Sample values | Human expected role | Audit rationale |
|---|---|---|---|---:|---|---:|---:|---|---|---|
| `id` | VARCHAR | VARCHAR | IDENTIFIER | 0.99 | False | 0.00% | 2260701 | `<redacted free-text/identifier values>` | IDENTIFIER / unusable | Name and observed uniqueness identify a row or loan URL. |
| `member_id` | VARCHAR | VARCHAR | CONSTANT | 1.00 | False | 100.00% | 0 | `[]` | CONSTANT / unusable | All-null column; no usable observed value. |
| `loan_amnt` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 1572 | `["1800.0", "5650.0", "25000.0", "25500.0", "15000.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `funded_amnt` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 1572 | `["1800.0", "5650.0", "25000.0", "25500.0", "15000.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `funded_amnt_inv` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 10057 | `["1800.0", "5650.0", "25000.0", "25500.0", "15000.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `term` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 2 | `[" 36 months", " 36 months", " 60 months", " 60 months", " 36 months"]` | CATEGORICAL (ordered) | Small ordered vocabulary; preserve ordering rather than treat as continuous. |
| `int_rate` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.00% | 673 | `["7.49", "16.59", "9.76", "19.99", "7.89"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `installment` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 93301 | `["55.99", "200.29", "528.23", "675.46", "469.29"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `grade` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 7 | `["A", "D", "B", "E", "A"]` | CATEGORICAL (ordered) | Small ordered vocabulary; preserve ordering rather than treat as continuous. |
| `sub_grade` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 35 | `["A4", "D2", "B3", "E4", "A5"]` | CATEGORICAL (ordered) | Small ordered vocabulary; preserve ordering rather than treat as continuous. |
| `emp_title` | VARCHAR | VARCHAR | HIGH_CARDINALITY | 0.85 | False | 7.39% | 512694 | `<redacted free-text/identifier values>` | TEXT | Free-form prose/job title; high cardinality and representative text values. |
| `emp_length` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 6.50% | 11 | `["10+ years", "7 years", "10+ years", "10+ years", "< 1 year"]` | CATEGORICAL (ordered) | Small ordered vocabulary; preserve ordering rather than treat as continuous. |
| `home_ownership` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 6 | `["MORTGAGE", "RENT", "MORTGAGE", "MORTGAGE", "RENT"]` | CATEGORICAL | Named code/label vocabulary; nominal rather than numeric magnitude. |
| `annual_inc` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 89368 | `["50000.0", "30000.0", "87000.0", "75072.0", "112000.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `verification_status` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 3 | `["Source Verified", "Not Verified", "Not Verified", "Verified", "Verified"]` | CATEGORICAL | Named code/label vocabulary; nominal rather than numeric magnitude. |
| `issue_d` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 139 | `["Dec-2015", "Dec-2015", "Dec-2015", "Dec-2015", "Dec-2015"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `loan_status` | VARCHAR | VARCHAR | TARGET | 0.99 | False | 0.00% | 9 | `["Fully Paid", "Charged Off", "Current", "Charged Off", "Fully Paid"]` | TARGET | Requested target; nine observed labels, plus 33 nulls. |
| `pymnt_plan` | VARCHAR | VARCHAR | BOOLEAN | 0.98 | False | 0.00% | 2 | `["n", "n", "n", "n", "n"]` | BOOLEAN | Flag name and two-valued string vocabulary. |
| `url` | VARCHAR | VARCHAR | IDENTIFIER | 0.99 | False | 0.00% | 2260668 | `<redacted free-text/identifier values>` | IDENTIFIER / unusable | Name and observed uniqueness identify a row or loan URL. |
| `desc` | VARCHAR | VARCHAR | TEXT | 0.90 | False | 94.42% | 124501 | `<redacted free-text/identifier values>` | TEXT | Free-form prose/job title; high cardinality and representative text values. |
| `purpose` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 14 | `["credit_card", "debt_consolidation", "debt_consolidation", "vacation", "debt_consolidation"]` | CATEGORICAL | Named code/label vocabulary; nominal rather than numeric magnitude. |
| `title` | VARCHAR | VARCHAR | HIGH_CARDINALITY | 0.85 | False | 1.03% | 63155 | `<redacted free-text/identifier values>` | TEXT | Free-form prose/job title; high cardinality and representative text values. |
| `zip_code` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 956 | `["331xx", "989xx", "080xx", "751xx", "947xx"]` | CATEGORICAL | Named code/label vocabulary; nominal rather than numeric magnitude. |
| `addr_state` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 51 | `["FL", "WA", "NJ", "TX", "CA"]` | CATEGORICAL | Named code/label vocabulary; nominal rather than numeric magnitude. |
| `dti` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.08% | 10845 | `["8.28", "16.08", "16.17", "13.12", "18.15"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `delinq_2yrs` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.00% | 37 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. |
| `earliest_cr_line` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 754 | `["Dec-2001", "Oct-2008", "Oct-1987", "Feb-2008", "Mar-2001"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `fico_range_low` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.00% | 48 | `["690.0", "745.0", "695.0", "760.0", "745.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `fico_range_high` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.00% | 48 | `["694.0", "749.0", "699.0", "764.0", "749.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `inq_last_6mths` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.00% | 28 | `["0.0", "2.0", "0.0", "1.0", "0.0"]` | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. |
| `mths_since_last_delinq` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 51.25% | 173 | `["31.0", "25.0", "76.0", "25.0", "36.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `mths_since_last_record` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 84.11% | 129 | `["31.0", "80.0", "41.0", "85.0", "75.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `open_acc` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.00% | 91 | `["6.0", "13.0", "17.0", "5.0", "4.0"]` | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. |
| `pub_rec` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.00% | 43 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. |
| `revol_bal` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 102251 | `["12327.0", "3354.0", "27964.0", "2904.0", "7392.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `revol_util` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.08% | 1430 | `["63.2", "14.5", "62.8", "17.1", "54.8"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_acc` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.00% | 152 | `["12.0", "17.0", "29.0", "10.0", "13.0"]` | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. |
| `initial_list_status` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 2 | `["w", "w", "w", "w", "f"]` | CATEGORICAL | Named code/label vocabulary; nominal rather than numeric magnitude. |
| `out_prncp` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 356141 | `["0.0", "0.0", "10159.29", "0.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `out_prncp_inv` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 368481 | `["0.0", "0.0", "10159.29", "0.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_pymnt` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 1633878 | `["1825.83", "4080.85", "20567.08", "5141.87", "16681.0815213551"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_pymnt_inv` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 1311099 | `["1825.83", "4080.85", "20567.08", "5141.87", "16681.08"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_rec_prncp` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 486463 | `["1800.0", "758.88", "14840.71", "1028.02", "15000.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_rec_int` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 635921 | `["25.83", "437.65", "5726.37", "1645.5", "1681.08"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_rec_late_fee` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 18375 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `recoveries` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 132777 | `["0.0", "2884.32", "0.0", "2468.35", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `collection_recovery_fee` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 146222 | `["0.0", "519.1776000014", "0.0", "444.30300000000005", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `last_pymnt_d` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.11% | 136 | `["Jul-2016", "Jul-2016", "Mar-2019", "May-2016", "Jun-2018"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `last_pymnt_amnt` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 0.00% | 704467 | `["247.75", "200.29", "528.23", "675.46", "78.25"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `next_pymnt_d` | VARCHAR | VARCHAR | NEAR_CONSTANT | 0.99 | False | 59.51% | 106 | `["Apr-2019", "Apr-2019", "Apr-2019", "Apr-2019", "Apr-2019"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `last_credit_pull_d` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 141 | `["Sep-2018", "Mar-2019", "Mar-2019", "Nov-2016", "Feb-2019"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `last_fico_range_high` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.00% | 72 | `["714.0", "654.0", "704.0", "524.0", "769.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `last_fico_range_low` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.00% | 71 | `["710.0", "650.0", "700.0", "520.0", "765.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `collections_12_mths_ex_med` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.01% | 16 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. |
| `mths_since_last_major_derog` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 74.31% | 183 | `["76.0", "19.0", "52.0", "61.0", "18.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `policy_code` | VARCHAR | DOUBLE | CONSTANT | 1.00 | False | 0.00% | 1 | `["1.0", "1.0", "1.0", "1.0", "1.0"]` | NUMERICAL or coded categorical | Numeric-valued count/code; interpretation depends on semantics. |
| `application_type` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 2 | `["Individual", "Individual", "Individual", "Individual", "Individual"]` | CATEGORICAL | Named code/label vocabulary; nominal rather than numeric magnitude. |
| `annual_inc_joint` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 94.66% | 17633 | `["88812.0", "86000.0", "105000.0", "151000.0", "216000.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `dti_joint` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 94.66% | 4018 | `["18.38", "8.09", "34.35", "32.34", "24.78"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `verification_status_joint` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 94.88% | 3 | `["Source Verified", "Not Verified", "Not Verified", "Source Verified", "Not Verified"]` | CATEGORICAL | Named code/label vocabulary; nominal rather than numeric magnitude. |
| `acc_now_delinq` | VARCHAR | DOUBLE | NEAR_CONSTANT | 0.99 | False | 0.00% | 9 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `tot_coll_amt` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 3.11% | 15574 | `["0.0", "0.0", "296.0", "0.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `tot_cur_bal` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 3.11% | 487688 | `["182278.0", "102650.0", "229263.0", "151635.0", "48859.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `open_acc_6m` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 38.31% | 19 | `["1.0", "1.0", "0.0", "1.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `open_act_il` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 38.31% | 54 | `["0.0", "1.0", "2.0", "2.0", "1.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `open_il_12m` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 38.31% | 19 | `["0.0", "1.0", "0.0", "0.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `open_il_24m` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 38.31% | 31 | `["0.0", "1.0", "0.0", "0.0", "1.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `mths_since_rcnt_il` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 40.25% | 405 | `["100.0", "12.0", "59.0", "31.0", "16.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_bal_il` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 38.31% | 162249 | `["0.0", "6079.0", "901.0", "20848.0", "15954.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `il_util` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 47.28% | 280 | `["76.0", "5.0", "63.0", "64.0", "42.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `open_rv_12m` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 38.31% | 29 | `["1.0", "1.0", "0.0", "1.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `open_rv_24m` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 38.31% | 50 | `["3.0", "4.0", "3.0", "1.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `max_bal_bc` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 38.31% | 33726 | `["4288.0", "1435.0", "6680.0", "2889.0", "7392.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `all_util` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 38.32% | 188 | `["63.0", "30.0", "46.0", "48.0", "68.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_rev_hi_lim` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 3.11% | 34220 | `["19500.0", "23100.0", "44500.0", "17000.0", "13500.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `inq_fi` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 38.31% | 33 | `["0.0", "0.0", "1.0", "0.0", "1.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_cu_tl` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 38.31% | 62 | `["2.0", "0.0", "0.0", "0.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `inq_last_12m` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 38.31% | 48 | `["0.0", "2.0", "0.0", "1.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `acc_open_past_24mths` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 2.21% | 57 | `["4.0", "5.0", "3.0", "2.0", "1.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `avg_cur_bal` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 3.11% | 88597 | `["30380.0", "8554.0", "13486.0", "30327.0", "12215.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `bc_open_to_buy` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 3.32% | 91500 | `["3392.0", "5467.0", "12574.0", "14096.0", "6108.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `bc_util` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 3.37% | 1494 | `["72.4", "21.9", "67.2", "17.1", "54.8"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `chargeoff_within_12_mths` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.01% | 11 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `delinq_amnt` | VARCHAR | DOUBLE | NEAR_CONSTANT | 0.99 | False | 0.00% | 2617 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `mo_sin_old_il_acct` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 6.15% | 566 | `["101.0", "12.0", "148.0", "78.0", "160.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `mo_sin_old_rev_tl_op` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 787 | `["168.0", "86.0", "338.0", "71.0", "177.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `mo_sin_rcnt_rev_tl_op` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 333 | `["2.0", "1.0", "16.0", "2.0", "73.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `mo_sin_rcnt_tl` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 232 | `["2.0", "1.0", "16.0", "2.0", "16.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `mort_acc` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 2.21% | 47 | `["1.0", "2.0", "3.0", "3.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `mths_since_recent_bc` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.25% | 546 | `["2.0", "13.0", "16.0", "2.0", "103.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `mths_since_recent_bc_dlq` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 77.01% | 177 | `["76.0", "25.0", "4.0", "61.0", "52.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `mths_since_recent_inq` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 13.07% | 26 | `["1.0", "13.0", "2.0", "16.0", "6.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `mths_since_recent_revol_delinq` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 67.25% | 179 | `["31.0", "76.0", "25.0", "36.0", "23.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_accts_ever_120_pd` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 44 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_actv_bc_tl` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 42 | `["3.0", "2.0", "8.0", "2.0", "1.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_actv_rev_tl` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 57 | `["4.0", "4.0", "11.0", "2.0", "1.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_bc_sats` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 2.59% | 60 | `["3.0", "4.0", "8.0", "2.0", "2.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_bc_tl` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 76 | `["4.0", "7.0", "10.0", "2.0", "8.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_il_tl` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 122 | `["3.0", "1.0", "9.0", "5.0", "4.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_op_rev_tl` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 81 | `["5.0", "11.0", "13.0", "2.0", "2.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_rev_accts` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 117 | `["8.0", "14.0", "17.0", "2.0", "8.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_rev_tl_bal_gt_0` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 50 | `["4.0", "4.0", "11.0", "2.0", "1.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_sats` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 2.59% | 91 | `["6.0", "13.0", "17.0", "5.0", "4.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_tl_120dpd_2m` | VARCHAR | DOUBLE | NEAR_CONSTANT | 0.99 | False | 6.80% | 7 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `num_tl_30dpd` | VARCHAR | DOUBLE | NEAR_CONSTANT | 0.99 | False | 3.11% | 5 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `num_tl_90g_dpd_24m` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 34 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `num_tl_op_past_12m` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.11% | 33 | `["1.0", "2.0", "0.0", "1.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `pct_tl_nvr_dlq` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.12% | 690 | `["100.0", "100.0", "96.6", "100.0", "100.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `percent_bc_gt_75` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 3.34% | 284 | `["66.7", "33.3", "37.5", "0.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `pub_rec_bankruptcies` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.06% | 12 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `tax_liens` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 0.01% | 42 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `tot_hi_cred_lim` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 3.11% | 529972 | `["194500.0", "137665.0", "304470.0", "181863.0", "71542.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_bal_ex_mort` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 2.21% | 212777 | `["12327.0", "9433.0", "28865.0", "23752.0", "48859.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_bc_limit` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 2.21% | 20309 | `["12300.0", "7000.0", "38300.0", "17000.0", "13500.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `total_il_high_credit_limit` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 3.11% | 194137 | `["0.0", "8000.0", "18370.0", "32996.0", "25000.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `revol_bal_joint` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 95.22% | 56875 | `["33792.0", "6094.0", "49811.0", "72841.0", "109782.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `sec_app_fico_range_low` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 95.22% | 62 | `["670.0", "760.0", "660.0", "755.0", "755.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `sec_app_fico_range_high` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 95.22% | 62 | `["674.0", "764.0", "664.0", "759.0", "759.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `sec_app_earliest_cr_line` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 95.22% | 663 | `["Dec-1992", "Mar-1972", "Sep-1998", "Jul-2002", "May-1985"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `sec_app_inq_last_6mths` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 95.22% | 7 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `sec_app_mort_acc` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 95.22% | 23 | `["6.0", "3.0", "0.0", "4.0", "4.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `sec_app_open_acc` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 95.22% | 67 | `["7.0", "13.0", "13.0", "12.0", "4.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `sec_app_revol_util` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 95.30% | 1216 | `["71.6", "12.4", "78.1", "31.3", "52.6"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `sec_app_open_act_il` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 95.22% | 40 | `["0.0", "0.0", "3.0", "4.0", "2.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `sec_app_num_rev_accts` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 95.22% | 86 | `["9.0", "13.0", "10.0", "8.0", "6.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `sec_app_chargeoff_within_12_mths` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 95.22% | 22 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `sec_app_collections_12_mths_ex_med` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 95.22% | 18 | `["0.0", "0.0", "0.0", "0.0", "0.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `sec_app_mths_since_last_major_derog` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 98.41% | 140 | `["46.0", "35.0", "0.0", "47.0", "79.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `hardship_flag` | VARCHAR | VARCHAR | BOOLEAN | 0.98 | False | 0.00% | 2 | `["N", "N", "N", "N", "N"]` | BOOLEAN | Flag name and two-valued string vocabulary. |
| `hardship_type` | VARCHAR | VARCHAR | CONSTANT | 1.00 | False | 99.52% | 1 | `["INTEREST ONLY-3 MONTHS DEFERRAL", "INTEREST ONLY-3 MONTHS DEFERRAL", "INTEREST ONLY-3 MONTHS DEFER` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `hardship_reason` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 99.52% | 9 | `["NATURAL_DISASTER", "INCOME_CURTAILMENT", "NATURAL_DISASTER", "MEDICAL", "EXCESSIVE_OBLIGATIONS"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `hardship_status` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 99.52% | 3 | `["COMPLETED", "COMPLETED", "COMPLETED", "COMPLETED", "COMPLETED"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `deferral_term` | VARCHAR | DOUBLE | CONSTANT | 1.00 | False | 99.52% | 1 | `["3.0", "3.0", "3.0", "3.0", "3.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `hardship_amount` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 99.52% | 9162 | `["97.75", "40.24", "25.49", "120.77", "87.59"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `hardship_start_date` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 99.52% | 27 | `["Sep-2017", "Sep-2018", "Sep-2017", "Oct-2017", "Apr-2018"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `hardship_end_date` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 99.52% | 28 | `["Nov-2017", "Dec-2018", "Nov-2017", "Jan-2018", "Jun-2018"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `payment_plan_start_date` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 99.52% | 27 | `["Sep-2017", "Oct-2018", "Sep-2017", "Nov-2017", "Apr-2018"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `hardship_length` | VARCHAR | DOUBLE | CONSTANT | 1.00 | False | 99.52% | 1 | `["3.0", "3.0", "3.0", "3.0", "3.0"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `hardship_dpd` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 99.52% | 34 | `["0.0", "25.0", "0.0", "10.0", "25.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `hardship_loan_status` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 99.52% | 5 | `["Current", "Late (16-30 days)", "Current", "In Grace Period", "Late (31-120 days)"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `orig_projected_additional_accrued_interest` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 99.62% | 7487 | `["293.25", "120.72", "76.47", "362.31", "262.77"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `hardship_payoff_balance_amount` | VARCHAR | DOUBLE | IDENTIFIER | 0.99 | False | 99.52% | 10893 | `["8893.57", "3626.51", "3230.68", "18531.34", "16271.64"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `hardship_last_payment_amount` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 99.52% | 9045 | `["0.13", "52.53", "0.17", "158.4", "129.57"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `disbursement_method` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 0.00% | 2 | `["Cash", "Cash", "Cash", "Cash", "Cash"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `debt_settlement_flag` | VARCHAR | VARCHAR | BOOLEAN | 0.98 | False | 0.00% | 2 | `["N", "Y", "N", "N", "N"]` | BOOLEAN | Flag name and two-valued string vocabulary. |
| `debt_settlement_flag_date` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 98.49% | 83 | `["Apr-2017", "Aug-2018", "Aug-2018", "Oct-2018", "May-2018"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `settlement_status` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 98.49% | 3 | `["COMPLETE", "ACTIVE", "ACTIVE", "COMPLETE", "ACTIVE"]` | CATEGORICAL / ordinal candidate | Low observed cardinality; inspect semantics before numeric treatment. |
| `settlement_date` | VARCHAR | VARCHAR | CATEGORICAL | 0.90 | False | 98.49% | 90 | `["Apr-2017", "Aug-2018", "Jul-2018", "Jul-2017", "Apr-2018"]` | DATETIME | Name and Mon-YYYY values indicate a date, including post-outcome dates. |
| `settlement_amount` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 98.49% | 21941 | `["2684.32", "7002.8", "1429.56", "9186.31", "2164.44"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `settlement_percentage` | VARCHAR | DOUBLE | HIGH_CARDINALITY | 0.85 | False | 98.49% | 2070 | `["51.68", "50.0", "45.0", "45.0", "50.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |
| `settlement_term` | VARCHAR | DOUBLE | CATEGORICAL | 0.90 | False | 98.49% | 40 | `["1.0", "24.0", "12.0", "15.0", "12.0"]` | NUMERICAL | Values parse as numeric amounts, rates, scores or counts despite VARCHAR storage. |

### Time-order check from `issue_d`

`issue_d` parsed as `%b-%Y` and spans 2007–2018. The full status-by-month distribution is in the ignored results JSON. Random stratification mixes vintage and outcome maturity; it estimates performance on the historical mixture and leaks cohort composition across train/validation/test. A temporal split is more realistic for future-originated loans because it trains on earlier vintages and tests later vintages. No temporal metric was computed: M1 generated split config fixes random row indices and does not support a year filter or time split; safely changing it requires M2 split/planning support, not merely changing a data filter in an already generated package.

### Robustness and storage observations

The audit GLASSBOX_HOME occupied 440,892,877 bytes after ingest/profile/plan failures. Ledger runs contain 2–537 entries each; profile runs generally had 154 entries, while repeated failed plan runs grew to 467/537, showing partial ledger state is persisted on failed CLI operations. The DuckDB temp directory contains the audit sample Parquet at inspection time. Ctrl-C cleanup was not intentionally tested; the projected leakage helper initially hit a DuckDB binding error and a high-cardinality NMI implementation that did not finish promptly, then was replaced in the audit script by deterministic bounded sampling and linear-count NMI. The first query-count helper invocation had an argument-parser error, was corrected, and the successful counted retry is retained alongside the failed attempt. Failed planner commands leave run/ledger records. There is no `--lenient` flag surfaced in `glassbox ingest --help`; no row or column-pattern filter; no max-column cap or quiet mode. `--yes` exists. Progress is absent during ingest/profile until final output, making long operations appear idle.

| Issue year | Rows | Fully Paid | Charged Off | Current | Charged Off / (Paid + Charged Off) |
|---:|---:|---:|---:|---:|---:|
| 2007 | 603 | 206 | 45 | 0 | 17.93% |
| 2008 | 2,393 | 1,315 | 247 | 0 | 15.81% |
| 2009 | 5,281 | 4,122 | 594 | 0 | 12.60% |
| 2010 | 12,537 | 10,049 | 1,487 | 0 | 12.89% |
| 2011 | 21,721 | 18,424 | 3,297 | 0 | 15.18% |
| 2012 | 53,367 | 44,723 | 8,644 | 0 | 16.20% |
| 2013 | 134,814 | 113,780 | 21,024 | 6 | 15.60% |
| 2014 | 235,629 | 181,941 | 41,161 | 11,919 | 18.45% |
| 2015 | 421,095 | 299,742 | 75,803 | 43,299 | 20.18% |
| 2016 | 434,407 | 224,853 | 68,242 | 134,061 | 23.28% |
| 2017 | 443,579 | 130,152 | 39,148 | 261,851 | 23.12% |
| 2018 | 495,242 | 47,444 | 8,867 | 427,181 | 15.75% |


### Raw file framing excerpts (borrower values redacted from this report)

The audit JSON stores the raw lines for local review. To avoid publishing borrower-level identifiers and free text, this committed report reproduces only the header and non-data footer lines; loan records are redacted.

First three raw lines:

```text
id,member_id,loan_amnt,funded_amnt,funded_amnt_inv,term,int_rate,installment,grade,sub_grade,emp_title,emp_length,home_ownership,annual_inc,verification_status,issue_d,loan_status,pymnt_plan,url,desc,purpose,title,zip_code,addr_state,dti,delinq_2yrs,earliest_cr_line,fico_range_low,fico_range_high,inq_last_6mths,mths_since_last_delinq,mths_since_last_record,open_acc,pub_rec,revol_bal,revol_util,total_acc,initial_list_status,out_prncp,out_prncp_inv,total_pymnt,total_pymnt_inv,total_rec_prncp,total_rec_int,total_rec_late_fee,recoveries,collection_recovery_fee,last_pymnt_d,last_pymnt_amnt,next_pymnt_d,last_credit_pull_d,last_fico_range_high,last_fico_range_low,collections_12_mths_ex_med,mths_since_last_major_derog,policy_code,application_type,annual_inc_joint,dti_joint,verification_status_joint,acc_now_delinq,tot_coll_amt,tot_cur_bal,open_acc_6m,open_act_il,open_il_12m,open_il_24m,mths_since_rcnt_il,total_bal_il,il_util,open_rv_12m,open_rv_24m,max_bal_bc,all_util,total_rev_hi_lim,inq_fi,total_cu_tl,inq_last_12m,acc_open_past_24mths,avg_cur_bal,bc_open_to_buy,bc_util,chargeoff_within_12_mths,delinq_amnt,mo_sin_old_il_acct,mo_sin_old_rev_tl_op,mo_sin_rcnt_rev_tl_op,mo_sin_rcnt_tl,mort_acc,mths_since_recent_bc,mths_since_recent_bc_dlq,mths_since_recent_inq,mths_since_recent_revol_delinq,num_accts_ever_120_pd,num_actv_bc_tl,num_actv_rev_tl,num_bc_sats,num_bc_tl,num_il_tl,num_op_rev_tl,num_rev_accts,num_rev_tl_bal_gt_0,num_sats,num_tl_120dpd_2m,num_tl_30dpd,num_tl_90g_dpd_24m,num_tl_op_past_12m,pct_tl_nvr_dlq,percent_bc_gt_75,pub_rec_bankruptcies,tax_liens,tot_hi_cred_lim,total_bal_ex_mort,total_bc_limit,total_il_high_credit_limit,revol_bal_joint,sec_app_fico_range_low,sec_app_fico_range_high,sec_app_earliest_cr_line,sec_app_inq_last_6mths,sec_app_mort_acc,sec_app_open_acc,sec_app_revol_util,sec_app_open_act_il,sec_app_num_rev_accts,sec_app_chargeoff_within_12_mths,sec_app_collections_12_mths_ex_med,sec_app_mths_since_last_major_derog,hardship_flag,hardship_type,hardship_reason,hardship_status,deferral_term,hardship_amount,hardship_start_date,hardship_end_date,payment_plan_start_date,hardship_length,hardship_dpd,hardship_loan_status,orig_projected_additional_accrued_interest,hardship_payoff_balance_amount,hardship_last_payment_amount,disbursement_method,debt_settlement_flag,debt_settlement_flag_date,settlement_status,settlement_date,settlement_amount,settlement_percentage,settlement_term
<loan record redacted>
<loan record redacted>
```

Last ten raw lines:

```text
<loan record redacted>
<loan record redacted>
<loan record redacted>
<loan record redacted>
<loan record redacted>
<loan record redacted>
<loan record redacted>
<loan record redacted>
Total amount funded in policy code 1: 1465324575,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,
Total amount funded in policy code 2: 521953170,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,,
```

## Re-run after fixes

This section records the follow-up checks made after the H1 hardening commits. The real source remains read-only; the binary subset is created by the public `glassbox derive` command. Measurements are from the Windows 11 / Python 3.12 environment recorded above. The completed 2 GB two-model package run was measured after commit `3fa7671`; the tracked working tree was clean and the only untracked item was the ignored audit scratch directory. The full repeated 2/3 GB three-model matrix remains incomplete because LightGBM rejects string target labels.

### LC issue status

| Issue | Status | Evidence | Remaining work |
|---|---|---|---|
| LC-01 | fixed | Full dataset problem detection sees nine observed classes and drops exactly 31 null labels after removal of the two footer rows; all observed class counts are non-null. | None in the reproduced path. The earlier 33 includes the two footer rows that H1 now removes. |
| LC-02 | partly fixed | Typed binary plans now succeed at both budgets. Linear chooses 157,931 rows at 2 GB (1,503,235,618 B) and 279,827 at 3 GB (2,254,853,634 B); GBDT chooses 169,705 / 291,204 rows (1,503,236,058 / 2,254,855,568 B). | Model execution still has data-compatibility issues; LightGBM rejects string targets. |
| LC-03 | partly fixed | H1 replaced whole-file `all_varchar` fallback with named-column retry. The real-file full-sample oracle still finds 12 sparse secondary-applicant columns that remain VARCHAR under the default 100,000-row inference sample. | Widen inference or selectively rescan columns that are null in the inference sample. |
| LC-04 | partly fixed | Recorded `%b-%Y` date formats now identify `issue_d`, `earliest_cr_line`, `last_pymnt_d`, `last_credit_pull_d` and related fields; `next_pymnt_d` remains NEAR_CONSTANT due ordered classifier rules. | Preserve date role when a parseable date is also near-constant; semantic numeric strings such as `term` remain text by design. |
| LC-05 | fixed | Profile and dataset output escape unencodable Unicode/control characters through the shared CLI output helper. | None observed in H1 follow-up. |
| LC-06 | fixed for warm cache | Cache-hit profile improved from 40.63 s / 1,694.5 MB to 4.17 s / 219.47 MB; subsequent run: 4.48 s / 216.02 MB. | The 2 GB cold full profile still fails in the exact duplicate scan; use a 3 GB profile budget. |
| LC-07 | partly fixed | The two trailing footer records are detected/removed and recorded; current ingestion has 2,260,699 rows. Two padded policy-summary records around rows 421,097–421,098 are interior records and are intentionally retained by the trailing-only detector. | Add a separately reviewed interior-summary rule if desired; do not silently remove interior rows. |
| LC-08 | improved | H1 measured 58.360 s / 986.8 MB versus the prior 64.34 s / 1,254.9 MB; CSV conversion remains a full-source scan. | Keep profiling slow-inference scans and conversion memory bounded. |
| LC-09 | fixed | `derive` created 1,345,310 rows from 2,260,699 using the two allowed labels and stored parent/version lineage. Same-spec second call returned `already_registered=true` in 4.01 s. | None for the implemented typed filter grammar. |
| LC-10 | fixed | CLI tables default to 40 columns, report omitted count, support `--only-flagged`, `--limit` and complete JSON output. | None observed in this follow-up. |

### Null-label detection and plans

The older report's `Every target class must have at least 10 rows` came from representing a null group as a zero-count class. With H1's two terminal rows removed, current full data has 2,260,699 rows and 31 null target labels (the earlier 33 count included those two padded footer records). Class counts used for task detection are Fully Paid 1,076,751; Current 878,317; Charged Off 268,559; Late (31-120 days) 21,467; In Grace Period 8,436; Late (16-30 days) 4,349; policy-code Fully Paid 1,988; policy-code Charged Off 761; Default 40. Full linear and GBDT plans completed at 2 GB and 3 GB (cached profile path, approximately 6.15–6.48 s each, 510–523 MB peak process RSS).

The previous binary 2/3 GB failures had no per-group estimate: they stopped at the 50,000-row minimum with 1,503,238,553 B and 2,254,857,830 B allowance. With the corrected typed data, the current binary linear 2 GB explanation for 157,931 selected rows estimates 1,503,235,618 B: numeric width 91 / 57,486,884 B; boolean 1 / 631,724 B; datetime 60 / 37,903,440 B; frequency 13 / 8,212,412 B; missing indicators 76 / 48,011,024 B; one-hot 123 / 77,702,052 B; raw frame 331,655,100 B. This is near the 70% cap by construction. The binary GBDT path at 2 GB uses 169,705 rows and estimates 1,503,236,058 B; at 3 GB it uses 291,204 rows and estimates 2,254,855,568 B. A selected 3 GB GBDT explanation estimated 155 output columns (91 numeric, one boolean, 60 datetime, three frequency, no one-hot) and 611,528,400 B raw loaded frame for 291,204 sampled rows. These are planner estimates, not claims of measured trainer peaks.

### Derivation evidence

| Parent rows | Filter | Child rows | Columns | Child dataset hash | Parent version id |
|---:|---|---:|---:|---|---|
| 2,260,699 | `loan_status in 'Fully Paid','Charged Off'` | 1,345,310 | 151 | `26137411861dfb70a634638f3df235a13e2b43a41d906c3814e2c0aad51510d4` | `c61ee2f571234fcabd24bc83308f2f04` |

A hostile value such as `loan_status = '; DROP TABLE x; --` is rejected by the typed parser with `InvalidConfigError: Filter values must be quoted strings or numbers` (exit 1); it is not evaluated as SQL. Filter values accepted by the grammar remain bound parameters.

### Profile cache-hit breakdown

Before the cache optimization, the cache-hit command took 40.63 s and 1,694.5 MB, issuing eight engine calls: schema 4, sample 1, aggregate 1, top_value_share 1 and top_values 1. The optimized classification cache stores deterministic sampled string/date/near-constant evidence keyed by dataset, profile and classifier inputs. It still writes fresh ledger entries for each run.

| Cache-hit stage | Wall s | Sampled peak RSS MB |
|---|---:|---:|
| profile cache read | 0.0053 | 209.37 |
| classification result cache read | 0.0045 | 211.38 |
| classification result | 0.0112 | 211.56 |
| duplicate summary cache read | 0.0037 | 211.58 |
| classification ledger write | 0.0110 | 212.13 |
| profile ledger write | 0.0033 | 210.87 |
| full command (first warmed measurement) | 4.17 | 219.47 |
| full command (repeat) | 4.48 | 216.02 |

### Model-run rerun and remaining issue

The derived binary plans succeed. A no-exclusion 2 GB three-model attempt completed Dummy (15.38 s, validation AP 0.199627, RSS 723.48 MB) and Logistic (44.76 s, AP 0.999485, n_iter 111, converged, RSS 1,686.58 MB); LightGBM failed after 22.36 s / 1,592.63 MB with `ValueError: pandas dtypes must be int, float or bool. Fields with bad pandas dtypes: loan_status: str`. Logistic's near-perfect result is leakage, not a defensible estimate. A separate post-commit 2 GB exclusion run (same 35 names plus `hardship_*` and `settlement_*`, Dummy and Logistic selected) completed end to end in 135.807 s at 1,537.82 MB (0.751 of the 2,048 MB budget). The shared sampled training set had 218,034 rows. Dummy trained in 26.501 s (781.13 MB, validation AP 0.199627); Logistic trained in 67.766 s (1,304.77 MB, validation AP 0.395149, n_iter 427, converged). Logistic won; test AP was 0.400200. Relative to the no-exclusion attempt, Logistic validation AP fell by 0.604336, but the remaining AP lift over Dummy shows the configured exclusions do not establish leakage-free performance. The package is 3,942,130 bytes. A DuckDB projection of 10,000 indices from the generated test split was predicted successfully; output has 10,000 rows, `prediction` and `score` columns, no null scores, and score range 0.0079167–0.8736551. `verify_manifest` returned no errors before prediction. After package prediction, it reports the generated `source/__pycache__/preprocessing.cpython-312.pyc` as an unexpected file; this is an artifact immutability/manifest issue. The full 3-model comparison, 3 GB runs and full-multiclass LightGBM attempt were not completed.

The original `glassbox run` call without exclusions also exposed a generated loader error on `debt_settlement_flag` values `N/Y`. The shared portable loader now maps common true/false, yes/no, y/n, t/f and 1/0 tokens while preserving nulls; tests cover linear and GBDT casts. Binary LightGBM target encoding remains open and prevents a valid 3-model comparison.

| Remaining issue | Severity | Evidence | Suspected cause | Target |
|---|---|---|---|---|
| LC-02a | high | LightGBM fails on `loan_status: str` in `lightgbm.basic._check_for_bad_pandas_dtypes`; logistic/dummy succeed. | Generated LightGBM training passes raw string labels instead of deterministic class codes and inverse mapping. | M1 hardening follow-up |
| LC-02b | high | After exclusions Logistic AP is 0.395149 versus Dummy 0.199627. | Remaining post-outcome predictors or target-correlated fields; current exclusion list is not a complete leakage model. | M2 leakage detection |
| LC-06a | medium | Cold 2 GB profile previously fails in exact duplicate aggregation; warm cache succeeds under 5 s. | Exact duplicate scan working set exceeds DuckDB's 0.7 memory fraction. | M2 analyzer cost planner |
| LC-11 | medium | Package prediction adds `source/__pycache__/preprocessing.cpython-312.pyc`; subsequent `verify_manifest` reports it as unmanifested. | Generated scripts import adjacent portable modules and Python writes bytecode beside package source. | M1 artifact hardening follow-up |

## Round 3: implementation verification status

This section records changes and checks made in the round-3 source pass. It does
not claim a fresh real-data run. Available RAM was measured at 1,952,391,168
bytes after tests and 2,047,008,768 bytes at the final check, below the 2 GB
budget before leaving memory for Windows or the supervising process. A fresh
ingest attempt used the process-tree harness but was interrupted before it
returned a result: its staging directory showed successive full-size filtered
CSVs as typed-read retries found sparse conflicts one at a time. No ingest
timing, RSS, final row count, or schema result is claimed from that attempt. The
requested 2/3/4 GB training matrix and 3 GB full-data EDA were not launched;
prior H2 figures below remain historical and are not round-3 results.

| Issue | Status | Evidence in this pass | Remaining evidence needed |
|---|---|---|---|
| LC-01 null labels in target counts | Fixed in code; real-data recheck open | Generated class encoding and target null summary tests pass; null/blank labels are mapped as missing before encoding | Run `glassbox plan --target loan_status` on the newly ingested file and record observed counts |
| LC-02 string class labels rejected by LightGBM | Fixed in generated path; real-data recheck open | Binary and multiclass hostile-label generated training/predict tests pass | Execute real binary/full-data LightGBM runs |
| LC-03 footer/interior summary handling | Fixed in fixture; real-data status open | Fixture test removes two typed-rejected sparse interior rows; normal/trailing mode regression passes. Fresh full-file retries repeatedly copied the input after successive sparse conflicts. | Batch sparse rows implicated by a typed column rejection and verify exactly four removals and the expected row count |
| LC-04 sparse numeric typing | Partly fixed | Fixture verifies sparse numeric promotion and leading-zero text preservation | Compare every column with DuckDB full-file inferred types on source |
| LC-05 CLI output and progress | Partly fixed | Tiny null rendering test passes | Capture full 151-column profile CLI output on source |
| LC-06 duplicate/profile performance | Partly fixed | Wide hash matches exact duplicate count on test tables; historical synthetic duplicate checks remain unchanged | Cold/warm full-data stage measurements and 2 GB threshold check |
| LC-07 fast ingest and type fallback | Partly fixed | Fixture verifies fast-path hit/miss and column-local fallback | Fresh source ingest timing, RSS, schema and metadata audit |
| LC-08 null token behavior | Fixed in code; real-data recheck open | Null tokens and literal `NAME` behavior covered by fixture tests | Confirm on fresh real ingestion |
| LC-09 dataset derivation | Existing implementation retained | Historical H2 derivation produced 1,345,310 rows from 2,260,699 parent rows | Re-run derivation against the new 2,260,697-row source-derived dataset |
| LC-10 interrupt and cleanup behavior | Partly fixed | In-process interruption fixture checks staging cleanup | Full CLI signal behavior remains platform-specific |
| LC-11 manifest bytecode | Fixed in code | Test verifies prediction then manifest check, unexpected `.py` detection and tampered model detection | Repeat on the final real-data package |
| M2-P1 EDA/analyzer | Partly fixed | Sampled entropy correction and synthetic cost-model validation added | Real 150-column plan, findings, estimates and runtime/RSS validation |

Additional source-level fixes in this pass: `ProblemSpec.classes` now defines
integer label encoding for all generated trainers; package prediction maps
scores and labels back to original classes; dataset hashes are verified once
per experiment; wide duplicate counting uses two salted 64-bit row hashes; and
positive null shares below 0.05% render as `<0.1%`. The new synthetic/fixture
tests and lint/type checks are recorded with the implementation commit. No
real-data derived file was changed or staged.

### Round-3 open verification items

| Item | Severity | Evidence | Next action |
|---|---|---|---|
| 2/3/4 GB run matrix, package verification and leakage comparison | Blocker for real-data sign-off | Host available RAM was 1,952,391,168 bytes after tests; requested budgets are 2, 3 and 4 GB | Repeat on a host with sufficient RAM and swap monitoring; capture every run through the process-tree harness |
| Fresh full-file ingest schema equality and row count | High | Fresh attempt emitted no result before interruption; fixture covers sparse interior rows | Optimize targeted conflict collection, then ingest separately; verify 2,260,697 rows and compare schema fields |
| Cold/warm full-data profile and EDA accuracy/cost validation | High | Synthetic analyzer data only; full-data process not run | Run the prescribed 2 GB and 3 GB profile/EDA commands, store stage timing and RSS |

### Round 3 measured addendum

The source-level implementation verification above was followed by measured
real-data work. These measurements were captured while the worktree was dirty
(before the sparse-row batching and categorical-cost follow-up commit), so they
are evidence for behavior and resource use, not clean-tree benchmark results.
The available-memory constraint prevented the requested model-run matrix.

| Operation | Command / input | Exit | Wall s | Peak process-tree RSS MB | Result |
|---|---|---:|---:|---:|---|
| Fresh ingest | `glassbox ingest data\accepted_2007_to_2018Q4.csv` | 0 | 184.351 | 1,911.2 | 2,260,668 rows × 151 columns; Parquet 268,610,372 bytes |
| Full profile | `glassbox profile 6e48bbff0863 --target loan_status --limit 40` | 0 | 71.350 | 910.7 | 2,260,668 rows; 151 columns; 66.429 s CLI stage |
| Full EDA | `glassbox eda 6e48bbff0863 --target loan_status --memory-gb 3 --threads 4 --time-minutes 10 --format text` | 0 | 21.107 | 318.9 | Numerical 16.226 s; categorical 0.601 s |
| Binary derive | `glassbox derive 6e48bbff0863 --where "loan_status in 'Fully Paid','Charged Off'"` | 0 | 22.082 | 1,198.7 | 1,345,310 rows × 151 columns |
| Binary EDA | `glassbox eda f315632a1220 --target loan_status --memory-gb 3 --threads 4 --time-minutes 10 --format text` | 0 | 60.677 | 743.7 | Numerical 10.323 s; categorical 0.515 s |

The source scan found 33 sparse summary records matching the implemented
criteria: 32 `Total amount funded in policy code` rows and one `Loans that do
not meet the credit policy` row. There are 31 interior and two trailing rows.
All have at most two non-empty fields and fill ratio 1/151. Removing 33 yields
2,260,668 rows; the requested expectation of four removals / 2,260,697 rows is
inconsistent with the observed source and detector criteria. The ingestion
target (<90 s, <1.5 GB) was missed. DuckDB full-file schema-oracle comparison
was not captured; no schema equality claim is made.

The full profile reported role counts: 105 NUMERICAL, 17 CATEGORICAL, 10
DATETIME, 5 CONSTANT, 5 NEAR_CONSTANT, 3 BOOLEAN, 2 IDENTIFIER, 2
HIGH_CARDINALITY, 1 TEXT and 1 TARGET. A forced profile recomputation took
51.584 s / 913.7 MB at the 2 GB setting and 51.928 s / 847.4 MB at 3 GB.
The warm cache-hit CLI invocation took 4.214 s / 221.5 MB (CLI-reported
stage time 0.194 s); its cached profile, classifier and duplicate stages
issued no data queries. It printed 40 columns and explicitly reported 111
omitted. Full EDA returned Numerical WARNING
(105 analyzed, 46 skipped) and Categorical WARNING (22 analyzed, 129 skipped),
with 216 findings total. Annual income had skew 493.886; `dti` ranged from -1
to 999 and skew 29.2019. High-cardinality text-like `emp_title` and `title`
were classified HIGH_CARDINALITY. These are review signals, not automatic
corrections.

The measured categorical EDA time was 0.6011658 s for 2,260,668 rows and 22
columns. The follow-up cost slope is 0.018 seconds per million row-columns;
the estimate is approximately 1.72× this measured time, within the configured
1–2× validation range. Numerical estimate/actual is approximately 1.21×.
For sampled entropy on the 2M synthetic dataset, corrected absolute error was
0.0019093 nats for `email_domain_id` and 0.0008326 nats for `merchant_id`.

| Issue | Round-3 status | Evidence / remaining work |
|---|---|---|
| LC-01 null target labels | Fixed in code; real plan not rerun | Generated label/null tests pass; fresh profile target null count is 0 after ingestion token handling |
| LC-02 string target labels | Fixed in generated code; real trainer run open | Portable binary label encoding tests pass; no real training matrix due RAM headroom |
| LC-03 summary records | Partly fixed | 33 sparse rows removed; expected 4-row count is contradicted by source scan. Real output is 2,260,668 rows |
| LC-04 sparse numeric typing | Partly fixed | Strict numeric promotion is covered synthetically; full DuckDB schema oracle was not captured |
| LC-05 CLI output | Partly fixed | Limited CLI output works; full profile output omitted 111 columns as designed |
| LC-06 profile cost | Open against target | Profile 71.350 s / 910.7 MB; cache target under 5 s / 250 MB missed |
| LC-07 fast ingest | Partly fixed | One fresh measured ingest 184.351 s / 1,911.2 MB; fast-path repeat not captured |
| LC-08 null tokens | Fixed in fixture; real review incomplete | Fresh profile shows zero null target labels; literal-category exhaustive review not done |
| LC-09 derive | Fixed for this operation | Derived binary dataset has 1,345,310 rows; lineage is registered |
| LC-10 interruption | Partly fixed | Fixture cleanup test passes; no OS-signal interruption run |
| LC-11 manifest | Fixed in tests; real package not built | Bytecode/unexpected-file tests pass; no round-3 package exists |
| M2-P1 EDA | Partly fixed | Full and binary EDA completed, but cold profile/cost targets and full real-data semantic review remain open |

The requested 2/3/4 GB binary training runs, no-exclusion comparison, full
multiclass attempt, package prediction and round-trip were not run. Physical
RAM available after the test suite was below the 2 GB budget before reserving
headroom for Windows and the supervisor; starting these trials would risk
system swapping or termination. Rerun this matrix on a host with adequate RAM
and swap monitoring. These limitations are open audit items, not successful
results.

After the source and report commits, clean-tree cache-hit EDA was also measured
at commit `dc73ae6` (the measured implementation commit was clean; generated
data and its cache live under ignored `data/`). The full dataset cache hit was
4.271 s / 223.1 MB, exit 0; numerical was WARNING/STREAMING with 105 analyzed
and 46 skipped, categorical WARNING/EXACT with 22 analyzed and 129 skipped.
The binary dataset cache hit was 4.275 s / 221.1 MB, exit 0; numerical was
WARNING/STREAMING with 103 analyzed and 48 skipped, categorical WARNING/EXACT
with 20 analyzed and 131 skipped. Analyzer cache reads took 0.0135 s and
0.0137 s on the binary run. These are cache-hit readings and do not replace the
dirty-tree cold analyzer measurements above.

## Round 3 ingest regression and schema follow-up

This follow-up measured four revisions in separate clean Git worktrees, with
`PYTHONPATH` set to each checkout's `src` and a new empty `GLASSBOX_HOME` for
each run. The source size measured 1,675,133,810 bytes. Each command exited 0.

| Commit | Dirty | Wall s | Peak process-tree RSS MiB | Rows |
|---|---:|---:|---:|---:|
| `f3981b8fb3b18f7b151cef841d526945c32b1f82` | false | 68.399 | 970.386 | 2,260,699 |
| `fc42773403816f742a4b0be351239c5229bcf3cd` | false | 891.068 | 1,920.636 | 2,260,679 |
| `acdb3caababe7bac3b2538c4d41015f4dd013e80` | false | 180.037 | 2,014.058 | 2,260,668 |
| `05f6e793992612b6b53de8d916ba1dbc8389e8e0` (pre-fix HEAD) | false | 185.934 | 2,059.977 | 2,260,668 |

The worst revision was `fc42773`: its interior sparse-row handling repeatedly
created filtered CSV copies. The measured pre-fix HEAD stage trace follows.
Pass counts are full-file logical reads/writes; bounded footer and sample reads
are identified separately. RSS is each stage's observed process-tree peak.

| Stage | Seconds | Peak RSS MiB | Full-file passes |
|---|---:|---:|---:|
| Source SHA-256 | 3.223 | 102.5 | 1 read |
| Trailing summary detection | 0.043 | 0.0 (0 RSS samples) | 0 (bounded head/tail) |
| Median fill sample | 0.050 | 105.8 | 0 (2,000-row sample) |
| Type detection + first conversion attempt | 6.832 | 599.7 | 1 conversion attempt |
| Sparse rejected-row retrieval | 45.929 | 150.9 | 1 read |
| Summary-row removal | 51.300 | 150.9 | 1 read + write |
| Typed conversion retry | 35.161 | 902.6 | 1 read + write |
| Promotion aggregate query | 2.549 | 367.9 | 1 Parquet scan |
| Promotion rewrite | 19.034 | 1,997.7 | 1 Parquet read + write |
| Dataset hash | 7.267 | 658.4 | 1 Parquet scan |
| Storage / metadata writes | 0.161 | 495.9 | 1 Parquet copy; no logical scan |

The three separate rejected-row/rewrite stages consumed 132.390 s combined.
The promotion rewrite had the largest stage RSS peak. The fix uses DuckDB's
reject table during the typed conversion so sparse rejects are collected and
excluded in one source pass. It preserves the full sparse-row evidence in the
ledger. The CLI also now applies `GLASSBOX_MEMORY_GB` and
`GLASSBOX_DUCKDB_MEMORY_FRACTION` to the ingest budget.

Fresh ingest on clean commit `e511569` (dirty=false), with memory budget 2 GB,
DuckDB fraction 0.6 and 4 threads, took 79.073 s and peaked at 1,440.191 MiB;
it produced 2,260,668 rows and 151 columns. This met the 90 s and 1.5 GB
targets. The repeat against the registered source hash on clean commit
`f694d6d` (dirty=false) took 6.632 s and peaked at 211.102 MiB. The harness
real-file scenario on `f694d6d` took 79.329 s / 1,420.539 MiB; it observed
808.522 MiB peak DuckDB temp storage. The clean 2M synthetic CSV scenario took
18.996 s / 592.395 MiB end-to-end and processed 2,000,000 rows without spill.

### Schema oracle

`scripts/schema_oracle.py` ran DuckDB `read_csv_auto(sample_size=-1)` in a
measured subprocess and compared its 151 columns with the fresh Glassbox
Parquet schema. The wrapper took 18.184 s / 1,744.7 MiB; the DuckDB worker
itself took 16.885 s / 1,705.2 MiB. It found one difference and zero
unexplained differences:

| Column | DuckDB full-file type | Glassbox type | Reason |
|---|---|---|---|
| `id` | VARCHAR | BIGINT | DuckDB sees text in the 33 source sparse summary rows; Glassbox removes those ledgered rejects before conversion. |

JSON details are in ignored `benchmarks/results/audit/schema_oracle.json`.
The final direct-ingest output and the harness run agree on row count and
Parquet size. The earlier revision row counts differ because each historical
revision classified a different number of sparse source rows; the post-fix
behavior preserves the 33 measured ledger entries and 2,260,668-row result.

### Implementation and verification

Commits: `e511569` (`perf(ingest): remove redundant passes from interior summary detection and numeric promotion`) and `f694d6d` (`feat(benchmarks): add real-file ingest scenario and schema oracle`). The real-file harness case is skipped automatically when its source is absent. It is not part of model training. Remaining M2 work includes deciding how the schema oracle should inform sparse-column inference and completing the separately scoped model matrix.

### M2 Part 2 follow-up: bounded EDA

Read-only EDA was run on the existing binary dataset (identity
`477e1eca3bee5552c9a4c9dfac8af4c81ffe2e9bc0b8acdba78d31543d051b01`). DuckDB
measured 1,345,310 rows and 151 columns. The exact target analyzer result was
1,076,751 `Fully Paid` and 268,559 `Charged Off`, with zero null target rows.
The deterministic datetime sample parsed all 198,969 sampled `issue_d` values;
the recorded formats included `%b-%Y`. These EDA measurements used the existing
profile/classifier cache and did not train a model.

The quality analyzer was explicitly configured with `dti` sentinel string
`"999"`, because this ingested column is `VARCHAR`. The sample measured zero
occurrences in 19,512 rows, and a separate exact projected DuckDB count found
zero in all 1,345,310 rows. Structural missingness produced sampled findings
for `desc`, `member_id`, and `mths_since_last_record`; correlation evaluated
100 pairs over 19,512 rows after selecting 30 of 122 eligible columns. The
classifier marked `id` and `url` identifier-like; their high cardinalities
were not forced into categorical association tables.

The preserved full-data Parquet in the audit home measured 2,260,701 rows ×
151 columns, while the H4 fresh-ingest record above measured 2,260,668 rows ×
151. The 33-row discrepancy is retained as a lineage discrepancy; this
follow-up did not re-ingest, change, or reconcile the data. H3 remains partially
verified and resource-blocked. The current bounded analysis report and clean
synthetic matrix are in [the advanced model-free EDA benchmark section](../benchmarks.md#m2-part-2-advanced-eda-matrix-2026-10-13).

### M2 Part 3: configured leakage screen

The existing binary derivative was screened with the M2 Part 3 leakage analyzer
on clean commit `2795084e68a6a42bea1ab41a6ebd0a93e2ceb38d`
(`working_tree_dirty=false`). At a 2 GB budget, available RAM was
2,444,570,624 bytes before and 2,448,269,312 after; swap use was
815,255,552 bytes at both checks. The analyzer finished in 0.997 s over 20,220
sampled rows, screened 30 features, ran 14 single-feature probes, and returned
30 review findings. The probes fit on their training subset and were scored on
validation rows only. No feature was automatically excluded.

Configured post-outcome patterns prioritized repayment, recovery, servicing,
hardship, and settlement columns within the 30-feature cap. `id` was flagged
using identifier metadata; `issue_d` was identified as DATETIME and given
prediction-time review evidence. The cached profiler evidence for `issue_d`
records format `%b-%Y`, 1.0 parse coverage over a 10,000-value sample, and
unambiguous format classification. The direct profile CLI invocation did not
produce captured JSON; the evidence cited here comes from the recorded profile
cache and the bounded EDA run. This is screening evidence only: no full
Lending Club model matrix, temporal model evaluation, or test-set comparison
was run. The raw measurement is the ignored
`benchmarks/results/audit/lending_club_leakage_prioritized.json`; benchmark
context and limitations are documented in [docs/benchmarks.md](../benchmarks.md#m2-part-3-leakage-and-split-measurements-2026-10-13).

The version-2 analyzer adds a deterministic `split_identity` to completed
probes and versions its cache key. It was measured on clean commit
`57195ac4e13d515f45541fb38262bea784986ebc`: a second 2 GB read-only scan
completed in 1.188 analyzer seconds, screened the same 30 configured-priority
features over 20,220 rows, and ran 14 validation probes. No feature was
automatically removed. Available RAM was 2,383,581,184 bytes before and
2,557,022,208 after; swap stayed at 788,254,719 bytes. The recorded probe
partition identity is
`b17f5335145a5652175cce196dd40c4ae6380f0064a7a4e7d9498eb087539c68`; the
version-2 JSON is ignored at
`benchmarks/results/audit/lending_club_leakage_v2.json`.
The cardinality cap skipped statistical encoding/probing for ten selected
fields, including `issue_d`, `id`, `total_pymnt`, `recoveries`, and settlement
amounts; their Tier 1 evidence remains review-only and does not prove leakage.
