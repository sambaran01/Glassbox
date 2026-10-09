import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from benchmarks.harness import measure_subprocess

result = measure_subprocess(
    [
        r".venv\Scripts\glassbox.exe",
        "profile",
        "2f89496a",
        "--target",
        "loan_status",
        "--limit",
        "40",
        "--only-flagged",
        "--format",
        "json",
    ],
    cwd=".",
    sample_interval=0.1,
)
print(json.dumps({"wall": result.wall_seconds, "rss": result.peak_rss_mb, "exit": result.exit_code}))
output = result.stdout_tail
marker = '"stage_timings": '
offset = output.find(marker)
if offset >= 0:
    decoder = json.JSONDecoder()
    timings, _end = decoder.raw_decode(output[offset + len(marker) :])
    print(json.dumps(timings, sort_keys=True))
