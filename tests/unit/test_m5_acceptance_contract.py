from __future__ import annotations

import json
from pathlib import Path

import yaml
from benchmarks.m5_acceptance_dataset import generate


def test_m5_acceptance_spec_freezes_small_t2_contract() -> None:
    spec_path = Path(__file__).parents[2] / "benchmarks/specs/m5-acceptance-v1.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    assert spec["schema_version"] == "glassbox.m5_acceptance.v1"
    assert spec["dataset"]["rows"] == 6000
    assert spec["dataset"]["seed"] == 512
    assert spec["verification"]["tier"] == "T2"
    assert spec["verification"]["tolerance"] == {
        "metric_relative": 1e-10,
        "metric_absolute_floor": 1e-12,
        "prediction_relative": 1e-10,
        "prediction_absolute": 1e-12,
    }
    assert spec["split"]["test_labels_for_selection"] is False


def test_m5_acceptance_dataset_is_exact_and_deterministic(tmp_path: Path) -> None:
    first = generate(tmp_path / "first.csv")
    second = generate(tmp_path / "second.csv")
    first_path = tmp_path / "first.csv"
    second_path = tmp_path / "second.csv"
    assert first["rows"] == second["rows"] == 6000
    assert first["sha256"] == second["sha256"]
    assert first_path.read_bytes() == second_path.read_bytes()
    assert len(first_path.read_text(encoding="utf-8").splitlines()) == 6001


def test_m5_acceptance_generator_refuses_overwrite(tmp_path: Path) -> None:
    path = tmp_path / "dataset.csv"
    path.write_text("preserve me", encoding="utf-8")
    try:
        generate(path)
    except FileExistsError:
        pass
    else:
        raise AssertionError("generator should refuse to overwrite existing files")
    assert path.read_text(encoding="utf-8") == "preserve me"


def test_m5_acceptance_jobs_bind_single_thread_resource_budget() -> None:
    workflow_path = Path(__file__).parents[2] / ".github/workflows/m5-acceptance.yml"
    workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))

    for job_name in ("canonical-bundle", "clean-machine-reproduction"):
        job = workflow["jobs"][job_name]
        assert job["runs-on"] == "ubuntu-latest"
        assert job["env"]["GLASSBOX_MEMORY_GB"] == "2"
        assert job["env"]["GLASSBOX_THREADS"] == "1"
        assert job["env"]["GLASSBOX_TIME_MINUTES"] == "30"

    canonical_script = "\n".join(
        step.get("run", "") for step in workflow["jobs"]["canonical-bundle"]["steps"]
    )
    assert (
        'verify "$bundle/canonical-package" --output "$bundle/integrity-report.json"'
        in canonical_script
    )
    assert "integrity-summary.txt" in canonical_script

    plugin_script = "\n".join(
        step.get("run", "")
        for step in workflow["jobs"]["clean-machine-reproduction"]["steps"]
    )
    assert (
        'verify "$workspace/plugin-package" --output "$workspace/integrity.json"'
        in plugin_script
    )
    assert "integrity-summary.txt" in plugin_script
    assert 'd["columns"] == 4' in plugin_script
    assert "verify_with_diagnostics()" in plugin_script
    assert 'cat "$summary"' in plugin_script
    assert 'cat "$report"' in plugin_script
    assert 'return "$status"' in plugin_script
    assert '"$workspace/t2-report.json"' in plugin_script
    assert '"$workspace/plugin-t2.json"' in plugin_script
