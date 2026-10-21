from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from glassbox.orchestration import failure_analysis_job as analysis_job
from glassbox.reporting.failure_analysis import FailureAnalysisConfig


def test_worker_rejects_evidence_linked_to_another_training_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    package = home / "packages" / "package"
    dataset = home / "datasets" / "dataset.parquet"
    attempt = home / "jobs" / ("c" * 32) / "attempt-1"
    package.mkdir(parents=True)
    dataset.parent.mkdir(parents=True)
    dataset.write_bytes(b"registered dataset placeholder")
    attempt.mkdir(parents=True)
    request_path = attempt / "request.json"
    report_path = attempt / "report.json"
    request_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "experiment_id": "EXP-2026-00001",
                "training_job_id": "a" * 32,
                "package_path": str(package),
                "dataset_path": str(dataset),
                "expected_package_manifest_sha256": "b" * 64,
                "analysis_config": FailureAnalysisConfig().model_dump(mode="json"),
                "report_path": str(report_path),
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        analysis_job,
        "Settings",
        lambda: SimpleNamespace(home=home),
    )
    monkeypatch.setattr(
        analysis_job,
        "analyze_model_failures",
        lambda *_args, **_kwargs: SimpleNamespace(
            evidence_identity=SimpleNamespace(experiment_id="EXP-2026-00001")
        ),
    )
    monkeypatch.setattr(
        analysis_job,
        "verify_evaluation_evidence",
        lambda *_args, **_kwargs: SimpleNamespace(
            status="available",
            manifest=SimpleNamespace(
                experiment_id="EXP-2026-00001", training_job_id="d" * 32
            ),
        ),
    )

    with pytest.raises(ValueError, match="does not match the selected training job"):
        analysis_job.run_request(request_path)

    assert not report_path.exists()


def test_cli_writes_failure_context_to_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    request_path = tmp_path / "request.json"

    def fail_request(_path: Path) -> dict[str, str]:
        raise ValueError("held-out actual value differs from the registered source row")

    monkeypatch.setattr(
        sys,
        "argv",
        ["failure-analysis-job", "--request", str(request_path)],
    )
    monkeypatch.setattr(analysis_job, "run_request", fail_request)

    assert analysis_job.main() == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "held-out actual value differs" in captured.err
