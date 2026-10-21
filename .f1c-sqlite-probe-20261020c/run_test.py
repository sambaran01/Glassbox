from __future__ import annotations
import json
import subprocess
import sys
import time
from pathlib import Path
import psutil

repo = Path(r"C:\Users\Lenovo\Desktop\Glassbox")
root = repo / ".f1c-sqlite-probe-20261020c"
temp = root / "pytest-tmp"
stdout_path = root / "pytest.stdout.log"
stderr_path = root / "pytest.stderr.log"
monitor_path = root / "monitor.jsonl"
command = [str(repo / ".venv" / "Scripts" / "python.exe"), "-m", "pytest", "-vv", "tests/integration/test_api_workflow.py::test_http_upload_to_approved_training_and_prediction", "-o", "faulthandler_timeout=20", "--basetemp", str(temp)]
started = time.monotonic()
with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
    process = subprocess.Popen(command, cwd=repo, stdout=stdout, stderr=stderr)
    deadline = started + 180
    next_sample = started
    while process.poll() is None and time.monotonic() < deadline:
        now = time.monotonic()
        if now >= next_sample:
            try:
                root_process = psutil.Process(process.pid)
                children = root_process.children(recursive=True)
                tree_rss = sum(child.memory_info().rss for child in children if child.is_running())
                available = psutil.virtual_memory().available
                sample = {"elapsed_seconds": round(now - started, 2), "available_bytes": available, "pytest_tree_rss_bytes": tree_rss, "pytest_pid": process.pid, "children": [{"pid": child.pid, "name": child.name(), "cmdline": child.cmdline()} for child in children if child.is_running()]}
            except (psutil.NoSuchProcess, psutil.AccessDenied) as exc:
                sample = {"elapsed_seconds": round(now - started, 2), "diagnostic_error": type(exc).__name__}
            with monitor_path.open("a", encoding="utf-8") as monitor:
                monitor.write(json.dumps(sample, sort_keys=True) + "\n")
            print(json.dumps(sample, sort_keys=True), flush=True)
            next_sample = now + 10
        time.sleep(1)
    timed_out = process.poll() is None
    if timed_out:
        try:
            root_process = psutil.Process(process.pid)
            children = root_process.children(recursive=True)
            with monitor_path.open("a", encoding="utf-8") as monitor:
                monitor.write(json.dumps({"timeout": True, "elapsed_seconds": round(time.monotonic() - started, 2), "children": [{"pid": child.pid, "name": child.name(), "cmdline": child.cmdline()} for child in children]}, sort_keys=True) + "\n")
            for child in reversed(children):
                try:
                    child.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        process.kill()
    try:
        exit_code = process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        exit_code = None
summary = {"timed_out": timed_out, "exit_code": exit_code, "wall_seconds": round(time.monotonic() - started, 2), "stdout": str(stdout_path), "stderr": str(stderr_path), "monitor": str(monitor_path)}
(root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
print(json.dumps(summary, sort_keys=True), flush=True)
for path in (stdout_path, stderr_path):
    data = path.read_text(encoding="utf-8", errors="replace")
    print(f"--- {path.name} tail ---\n{data[-12000:]}", flush=True)

