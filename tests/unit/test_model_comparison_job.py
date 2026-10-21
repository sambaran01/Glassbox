"""Worker artifact publication tests for verified model comparisons."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from glassbox.orchestration import model_comparison_job
from glassbox.reporting.model_comparison import ModelComparisonConfig


def test_run_request_removes_report_staging_file_after_publication(
    tmp_path: Path, monkeypatch
) -> None:
    home = tmp_path / "home"
    job_directory = home / "jobs" / "comparison" / "attempt-1"
    job_directory.mkdir(parents=True)
    package_paths = [home / "packages" / "baseline", home / "packages" / "candidate"]
    for package in package_paths:
        package.mkdir(parents=True)
    dataset_paths = [
        home / "datasets" / "baseline.parquet",
        home / "datasets" / "candidate.parquet",
    ]
    for dataset in dataset_paths:
        dataset.parent.mkdir(exist_ok=True)
        dataset.write_bytes(b"test dataset reference")

    baseline_job_id, candidate_job_id = "a" * 32, "b" * 32
    request = model_comparison_job.ModelComparisonJobRequest(
        baseline_experiment_id="EXP-2026-00001",
        candidate_experiment_id="EXP-2026-00002",
        baseline_training_job_id=baseline_job_id,
        candidate_training_job_id=candidate_job_id,
        baseline_package_path=str(package_paths[0]),
        candidate_package_path=str(package_paths[1]),
        baseline_dataset_path=str(dataset_paths[0]),
        candidate_dataset_path=str(dataset_paths[1]),
        expected_baseline_package_manifest_sha256="c" * 64,
        expected_candidate_package_manifest_sha256="d" * 64,
        comparison_config=ModelComparisonConfig(),
        report_path=str(job_directory / "model-comparison-report.json"),
        row_index_path=str(job_directory / "model-comparison-rows.jsonl"),
    )
    request_path = job_directory / "model-comparison-request.json"
    request_path.write_bytes(request.model_dump_json().encode("utf-8"))
    report = SimpleNamespace(
        baseline=SimpleNamespace(
            experiment_id=request.baseline_experiment_id,
            training_job_id=baseline_job_id,
        ),
        candidate=SimpleNamespace(
            experiment_id=request.candidate_experiment_id,
            training_job_id=candidate_job_id,
        ),
        compatibility=SimpleNamespace(outcome="compatible_paired"),
        alignment_sha256="e" * 64,
        row_index_sha256="f" * 64,
        canonical_bytes=lambda: b'{"version":"test"}',
        report_sha256="1" * 64,
    )
    monkeypatch.setattr(
        model_comparison_job,
        "Settings",
        lambda: SimpleNamespace(home=home),
    )
    monkeypatch.setattr(
        model_comparison_job,
        "compare_verified_models",
        lambda *_args, **_kwargs: report,
    )

    result = model_comparison_job.run_request(request_path)

    assert result["report_hash"] == "1" * 64
    assert Path(request.report_path).read_bytes() == b'{"version":"test"}\n'
    assert list(job_directory.glob(".model-comparison-*.tmp")) == []
