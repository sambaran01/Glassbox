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
    assert "|| true" in diagnostic["run"]
