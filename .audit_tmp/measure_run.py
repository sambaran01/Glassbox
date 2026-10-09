import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from benchmarks.harness import measure_subprocess

dataset, memory, *extra = sys.argv[1:]
command = [
    r".venv\Scripts\glassbox.exe",
    "run",
    dataset,
    "--target",
    "loan_status",
    "--models",
    "dummy,logistic,lightgbm",
    "--memory-gb",
    memory,
    "--threads",
    "4",
    "--time-minutes",
    "60",
    "--yes",
]
if extra:
    command.extend(["--exclude-file", extra[0]])
result = measure_subprocess(command, cwd=".", sample_interval=0.1)
print(
    json.dumps(
        {
            "command": command,
            "wall_seconds": result.wall_seconds,
            "peak_rss_mb": result.peak_rss_mb,
            "exit_code": result.exit_code,
            "stdout_tail": result.stdout_tail[-6000:],
            "stderr_tail": result.stderr_tail[-4000:],
        },
        ensure_ascii=True,
    )
)
