from __future__ import annotations

import json
import sys
import time

from glassbox.core.settings import Settings
from glassbox.orchestration.queue_factory import open_job_queue
from glassbox.orchestration.worker import WorkerRuntime

settings = Settings()
with open_job_queue(settings) as handle:
    worker = WorkerRuntime(handle.queue, settings, worker_id="f1d-current-source-browser")
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        result = worker.once()
        if result.get("status") != "idle":
            print(json.dumps(result, sort_keys=True, default=str), flush=True)
            sys.exit(0 if result.get("status") == "SUCCEEDED" else 1)
        time.sleep(0.2)
print(json.dumps({"status": "timeout_waiting_for_comparison"}), flush=True)
sys.exit(2)
