import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from benchmarks.harness import measure_subprocess

dataset, family, memory = sys.argv[1], sys.argv[2], sys.argv[3]
cmd = [
    r".venv\Scripts\glassbox.exe",
    "plan",
    dataset,
    "--target",
    "loan_status",
    "--family",
    family,
    "--memory-gb",
    memory,
    "--explain-memory",
    "--format",
    "json",
]
result = measure_subprocess(cmd, cwd=".", sample_interval=0.1)
summary = {
    "command": cmd,
    "wall_seconds": result.wall_seconds,
    "peak_rss_mb": result.peak_rss_mb,
    "exit_code": result.exit_code,
    "stderr_tail": result.stderr_tail[-1200:],
}
try:
    document = json.loads(result.stdout_tail)
    summary.update(
        {
            "task": document["problem"]["task"],
            "classes": document["problem"]["classes"],
            "dropped": document["problem"]["n_target_rows_dropped"],
            "training_mode": document["training_mode"],
            "training_rows_used": document["training_rows_used"],
            "memory_estimate_bytes": document["memory_estimate_bytes"],
            "memory_explanation": {
                "group_output_widths": document["memory_explanation"]["group_output_widths"],
                "group_estimated_bytes": document["memory_explanation"]["group_estimated_bytes"],
                "raw_loaded_frame_estimate_bytes": document["memory_explanation"]["raw_loaded_frame_estimate_bytes"],
                "allowed_bytes_at_70_percent": document["memory_explanation"]["allowed_bytes_at_70_percent"],
                "top_columns_by_contribution": document["memory_explanation"]["top_columns_by_raw_contribution"][:10],
            },
            "warnings": document["warnings"],
        }
    )
except (ValueError, KeyError, TypeError) as exc:
    summary["stdout_tail"] = result.stdout_tail[-2500:]
    summary["parse_error"] = str(exc)
print(json.dumps(summary, ensure_ascii=True))
