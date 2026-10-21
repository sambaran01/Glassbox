from __future__ import annotations

from pathlib import Path

import yaml


def test_m6_browser_failure_diagnostics_include_training_error_message() -> None:
    root = Path(__file__).parents[2]
    workflow = yaml.safe_load(
        (root / ".github/workflows/m6-browser-acceptance.yml").read_text(
            encoding="utf-8"
        )
    )
    steps = workflow["jobs"]["browser-acceptance"]["steps"]
    diagnostic = next(
        step
        for step in steps
        if step.get("name") == "Report failed training job details on failure"
    )

    assert diagnostic["if"] == "failure()"
    assert "docker compose exec -T postgres psql" in diagnostic["run"]
    assert "failure_reason, error_message" in diagnostic["run"]
    assert "kind = 'training' AND status = 'FAILED'" in diagnostic["run"]
    assert "WITH failed_jobs AS" in diagnostic["run"]
    assert "LEFT JOIN runs AS r" in diagnostic["run"]
    assert "LEFT JOIN experiments AS e ON e.run_id = r.id" in diagnostic["run"]
    assert "LEFT JOIN experiment_runs AS er" in diagnostic["run"]
    assert "r.started_at >= j.created_at" in diagnostic["run"]
    assert "r.started_at <= j.updated_at" in diagnostic["run"]
    assert "candidate_failure_reason" in diagnostic["run"]
    assert "candidate_stdout_tail" in diagnostic["run"]
    assert "candidate_stderr_tail" in diagnostic["run"]
    assert "|| true" in diagnostic["run"]


def test_container_runtime_lock_includes_generated_source_formatter() -> None:
    root = Path(__file__).parents[2]
    requirements = (root / "requirements.txt").read_text(encoding="utf-8")
    runtime_lock = (root / "docker/requirements-runtime.lock").read_text(
        encoding="utf-8"
    )
    dockerfile = (root / "docker/Dockerfile.service").read_text(encoding="utf-8")
    formatter_requirement = next(
        line for line in requirements.splitlines() if line.startswith("ruff==")
    )

    assert any(
        line.startswith(formatter_requirement) for line in runtime_lock.splitlines()
    )
    assert "docker/requirements-runtime.lock" in dockerfile
    assert "--require-hashes" in dockerfile
