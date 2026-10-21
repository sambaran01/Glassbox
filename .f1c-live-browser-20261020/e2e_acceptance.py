from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import psutil


ROOT = Path(r"C:\Users\Lenovo\Desktop\Glassbox")
SCRATCH = ROOT / ".f1c-live-browser-20261020"
HOME = SCRATCH
BASE_URL = "http://127.0.0.1:8188"
CLI = ROOT / ".venv" / "Scripts" / "glassbox.exe"
MINIMUM_GENERATED_TRAINING_MEMORY = 1_342_177_280

environment = os.environ.copy()
environment.update(
    {
        "GLASSBOX_HOME": str(HOME),
        "GLASSBOX_JOB_BACKEND": "sqlite",
        "GLASSBOX_MEMORY_GB": "2",
        "GLASSBOX_THREADS": "1",
        "GLASSBOX_TIME_MINUTES": "10",
    }
)


def request(client: httpx.Client, method: str, path: str, **kwargs: object) -> dict:
    response = client.request(method, path, **kwargs)
    if response.is_error:
        raise RuntimeError(f"{method} {path} -> {response.status_code}: {response.text}")
    return response.json()


def run_worker(client: httpx.Client, job_id: str) -> dict:
    for _ in range(3):
        completed = subprocess.run(
            [str(CLI), "worker", "once", "--worker-id", "f1c-live-acceptance"],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        state = request(client, "GET", f"/api/v1/jobs/{job_id}")
        if state.get("status") in {"SUCCEEDED", "FAILED", "TIMED_OUT", "CANCELLED"}:
            if state["status"] != "SUCCEEDED":
                raise RuntimeError(
                    "worker job failed: "
                    + json.dumps(
                        {
                            "status": state.get("status"),
                            "failure_reason": state.get("failure_reason"),
                            "error_message": state.get("error_message"),
                            "stdout": completed.stdout[-4000:],
                            "stderr": completed.stderr[-4000:],
                        },
                        sort_keys=True,
                    )
                )
            return state
        time.sleep(0.25)
    raise RuntimeError(f"worker did not complete job {job_id}")


def main() -> None:
    if psutil.virtual_memory().available < MINIMUM_GENERATED_TRAINING_MEMORY:
        raise RuntimeError(
            "generated-training memory precondition not met; no training started"
        )
    SCRATCH.mkdir(parents=True, exist_ok=True)
    source = SCRATCH / "failure-lab-source.csv"
    with source.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["signal", "age", "customerEmail", "region", "target"])
        for index in range(480):
            signal = (index - 239.5) / 80.0
            age = 20 + index % 55
            region = ("north", "south", "east", "west")[index % 4]
            # Deterministic signal plus fixed variation creates non-perfect predictions.
            label = "yes" if signal + ((index % 9) - 4) * 0.09 > 0 else "no"
            writer.writerow(
                [f"{signal:.6f}", age, f"user{index}@example.test", region, label]
            )

    with httpx.Client(base_url=BASE_URL, timeout=90) as client:
        response = client.post(
            "/api/v1/datasets/upload",
            files={"file": (source.name, source.read_bytes(), "text/csv")},
        )
        if response.is_error:
            raise RuntimeError(f"upload failed: {response.status_code} {response.text}")
        upload = response.json()
        ingest_job_id = upload["ingestion_job"]["id"]
        run_worker(client, ingest_job_id)
        dataset = request(client, "GET", "/api/v1/datasets")[0]

        plan_job = request(
            client,
            "POST",
            "/api/v1/plans",
            json={"dataset_prefix": dataset["dataset_hash"][:12], "target": "target"},
        )
        plan_id = plan_job["id"]
        run_worker(client, plan_id)
        plan = request(client, "GET", f"/api/v1/plans/{plan_id}")

        validation_job = request(
            client, "POST", f"/api/v1/plans/{plan_id}/validate"
        )
        run_worker(client, validation_job["id"])
        approval_job = request(
            client,
            "POST",
            f"/api/v1/plans/{plan_id}/approve",
            json={"plan_identity": plan["plan_identity"]},
        )
        run_worker(client, approval_job["id"])

        training_job = request(
            client, "POST", f"/api/v1/plans/{plan_id}/training"
        )
        run_worker(client, training_job["id"])
        experiments = request(client, "GET", "/api/v1/experiments")
        experiment = next(
            item for item in experiments if item["dataset_version_id"] == dataset["id"]
        )
        experiment_id = experiment["id"]

        options = request(
            client,
            "GET",
            f"/api/v1/experiments/{experiment_id}/failure-analysis/options",
            params={"training_job_id": training_job["id"]},
        )
        eligible = options["eligible_features"]
        if "age" in eligible or "customerEmail" in eligible:
            raise RuntimeError(f"server eligibility leaked a blocked field: {eligible}")
        selected = [name for name in eligible if name in {"signal", "region"}]

        analysis_job = request(
            client,
            "POST",
            f"/api/v1/experiments/{experiment_id}/failure-analysis",
            json={
                "training_job_id": training_job["id"],
                "selected_features": selected,
                "controls": {
                    "min_cohort_rows": 2,
                    "max_findings": 10,
                    "max_examples": 10,
                    "max_pairwise_intersections": 0,
                },
            },
        )
        run_worker(client, analysis_job["id"])
        result = request(
            client,
            "GET",
            f"/api/v1/results/failure-analysis/{analysis_job['id']}",
        )
        report = result["artifact"]
        if report["evidence_identity"]["experiment_id"] != experiment_id:
            raise RuntimeError("report experiment identity mismatch")
        if report["evidence_identity"]["package_manifest_sha256"] != options[
            "package_manifest_sha256"
        ]:
            raise RuntimeError("report package identity mismatch")

        payload = {
            "experiment_id": experiment_id,
            "training_job_id": training_job["id"],
            "analysis_job_id": analysis_job["id"],
            "report_hash": report["report_hash"],
            "package_manifest_sha256": options["package_manifest_sha256"],
            "eligible_features": eligible,
            "selected_features": selected,
            "task": report["task"],
            "held_out_rows": report["global_metrics"]["evaluation_rows"],
            "cohort_findings": len(report["cohort_findings"]),
            "representative_failures": len(report["representative_failures"]),
            "report_path": str(
                HOME
                / "jobs"
                / analysis_job["id"]
                / "attempt-1"
                / "failure-analysis-report.json"
            ),
        }
        (SCRATCH / "acceptance.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8"
        )
        print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
