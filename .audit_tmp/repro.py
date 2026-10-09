import csv, json, os, statistics, sys, time

sys.path.insert(0, os.getcwd())
from pathlib import Path
import duckdb
from benchmarks.harness import measure_subprocess

src = Path("data/accepted_2007_to_2018Q4.csv").resolve()
out = Path(".audit_tmp").resolve()
# Header and a first-window fill-rate sample.
with src.open("r", encoding="utf-8", newline="") as f:
    reader = csv.reader(f)
    header = next(reader)
    fills = []
    for i, row in enumerate(reader):
        if i >= 2000:
            break
        fills.append(sum(bool(v.strip()) for v in row) / len(header))
raw = src.read_bytes()[-65536:]
lines = raw.splitlines()
print("HEADER_COLUMNS", len(header), "MEDIAN_FIRST_2000_FILL", statistics.median(fills))
print("TAIL_LINES")
for x in lines[-10:]:
    print(repr(x.decode("utf-8", errors="replace")[:120]))
# DuckDB exact default-sample typed conversion failure. This child also measures the failed conversion.
code_a = """import duckdb,sys,time\nc=duckdb.connect()\nsrc=sys.argv[1]; dst=sys.argv[2]\ntry:\n c.execute("COPY (SELECT * FROM read_csv(?, auto_detect=true, header=true, delim=',', sample_size=-1, strict_mode=true, ignore_errors=false)) TO '"+dst.replace("'","''")+"' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 131072)",[src])\n print("A_SUCCESS")\nexcept Exception as e:\n print("A_ERROR_TYPE",type(e).__name__)\n print("A_ERROR_TEXT",str(e))\n raise\n"""
ra = measure_subprocess(
    [sys.executable, "-c", code_a, str(src), str((out / "a.parquet").resolve())],
    cwd=Path.cwd(),
    sample_interval=0.05,
)
print("A_RESULT", json.dumps(ra.as_dict()))
# Existing default sampling + global varchar retry, to capture baseline B cost.
code_b = (
    '''from pathlib import Path\nfrom glassbox.core.budget import ResourceBudget\nfrom glassbox.engine.duckdb_engine import DuckDBEngine\np=Path(r"'''
    + str(src)
    + '''"); d=Path(r"'''
    + str((out / "b.parquet").resolve())
    + '''")\nt=Path(r"'''
    + str((out / "tmp").resolve())
    + """"); t.mkdir(exist_ok=True)\nwith DuckDBEngine(ResourceBudget(memory_gb=3,threads=4,time_minutes=60),t) as e: print("B_FALLBACK",e.convert_csv_to_parquet(p,d))\n"""
)
rb = measure_subprocess(
    [sys.executable, "-c", code_b], cwd=Path.cwd(), sample_interval=0.05
)
print("B_RESULT", json.dumps(rb.as_dict()))
