import json
from pathlib import Path

import pytest
import yaml
from benchmarks.generate import generate
from pydantic import ValidationError
from typer.testing import CliRunner

from glassbox.cli.main import app
from glassbox.eda.presets import AnalysisPreset, resolve_preset


def test_builtin_presets_are_valid_deterministic_and_bounded() -> None:
    quick, _ = resolve_preset("quick")
    thorough, _ = resolve_preset("thorough")
    assert quick.identity == resolve_preset("quick")[0].identity
    assert quick.sample_rows < thorough.sample_rows
    assert quick.memory_gb <= thorough.memory_gb
    assert thorough.analyzers == ["all"]
    assert thorough.leakage_patterns


def test_custom_preset_rejects_unknown_and_duplicate_yaml_fields(
    tmp_path: Path,
) -> None:
    unknown = tmp_path / "unknown.yaml"
    unknown.write_text(
        "schema_version: 1\nanalyzers: [quality]\nmagic: true\n", encoding="utf-8"
    )
    with pytest.raises(ValidationError):
        AnalysisPreset.from_yaml(unknown)
    duplicate = tmp_path / "duplicate.yaml"
    duplicate.write_text(
        "schema_version: 1\nschema_version: 1\nanalyzers: [quality]\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate YAML key"):
        AnalysisPreset.from_yaml(duplicate)
    unsafe = tmp_path / "unsafe.yaml"
    unsafe.write_text("!!python/object/apply:os.system ['whoami']", encoding="utf-8")
    with pytest.raises(yaml.YAMLError):
        AnalysisPreset.from_yaml(unsafe)


@pytest.mark.parametrize(
    "body, message",
    [
        ("schema_version: 2\nanalyzers: [quality]\n", "schema_version"),
        ("schema_version: 1\nanalyzers: [quality]\nmemory_gb: .nan\n", "finite"),
        ("schema_version: 1\nanalyzers: [quality]\nthreads: '2'\n", "threads"),
        ("schema_version: 1\nanalyzers: &a [quality]\ncopy: *a\n", "aliases"),
    ],
)
def test_preset_rejects_unknown_or_unsafe_values(
    tmp_path: Path, body: str, message: str
) -> None:
    custom = tmp_path / "invalid.yaml"
    custom.write_text(body, encoding="utf-8")
    with pytest.raises((ValidationError, ValueError, yaml.YAMLError), match=message):
        AnalysisPreset.from_yaml(custom)


def test_preset_input_size_is_bounded_before_full_read(tmp_path: Path) -> None:
    custom = tmp_path / "large.yaml"
    custom.write_bytes(b" " * (64 * 1024 + 1))
    with pytest.raises(ValueError, match="exceeds 65536 bytes"):
        AnalysisPreset.from_yaml(custom)


def test_eda_preset_records_identity_and_explicit_analyzers_win(tmp_path: Path) -> None:
    dataset = tmp_path / "preset.parquet"
    generate(rows=300, cols=10, out=dataset, chunk_rows=100)
    env = {
        "GLASSBOX_HOME": str(tmp_path / "home"),
        "GLASSBOX_MEMORY_GB": "3",
        "GLASSBOX_THREADS": "1",
    }
    ingest = CliRunner().invoke(app, ["ingest", str(dataset)], env=env)
    assert ingest.exit_code == 0, ingest.output + str(ingest.exception)
    prefix = json.loads(ingest.stdout)["dataset_hash"][:8]
    evidence = tmp_path / "evidence.json"
    result = CliRunner().invoke(
        app,
        [
            "eda",
            prefix,
            "--preset",
            "thorough",
            "--analyzers",
            "quality",
            "--memory-gb",
            "2",
            "--save-evidence",
            str(evidence),
            "--format",
            "json",
        ],
        env=env,
    )
    assert result.exit_code == 0, result.output + str(result.exception)
    bundle = json.loads(result.stdout)
    assert [item["analyzer"] for item in bundle["results"]] == ["quality"]
    assert bundle["metadata"]["preset"] == "thorough"
    assert bundle["metadata"]["preset_schema_version"] == 1
    assert len(bundle["metadata"]["preset_identity"]) == 64
    assert bundle["metadata"]["resolved_configuration"]["memory_gb"] == 2
    assert bundle["metadata"]["explicit_overrides"]["memory_gb"] == 2
    saved = json.loads(evidence.read_text(encoding="utf-8"))
    assert saved["metadata"] == bundle["metadata"]


def test_custom_preset_rejects_unknown_analyzer(tmp_path: Path) -> None:
    custom = tmp_path / "bad-analyzer.yaml"
    custom.write_text("schema_version: 1\nanalyzers: [not_an_analyzer]\n")
    with pytest.raises(ValueError, match="unknown preset analyzers"):
        resolve_preset(str(custom))
