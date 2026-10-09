import json, sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from benchmarks.harness import measure_subprocess

src = str(Path("data/accepted_2007_to_2018Q4.csv").resolve())
code = """import duckdb,sys\nc=duckdb.connect()
c.execute("SET enable_progress_bar=false")\ntry:\n c.execute("SELECT count(*) FROM read_csv(?, auto_detect=true, header=true, delim=',', sample_size=100000, strict_mode=true, ignore_errors=false)",[sys.argv[1]]).fetchone()\n print("SUCCESS")\nexcept Exception as e:\n print(type(e).__name__+": "+str(e))\n"""
r = measure_subprocess(
    [sys.executable, "-c", code, src], cwd=Path.cwd(), sample_interval=0.05
)
print(
    json.dumps(
        {
            "wall_seconds": r.wall_seconds,
            "peak_rss_mb": r.peak_rss_mb,
            "exit_code": r.exit_code,
            "stdout_tail": r.stdout_tail[-4000:],
            "stderr_tail": r.stderr_tail[-1000:],
        }
    )
)
