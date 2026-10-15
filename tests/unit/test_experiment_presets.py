"""Strict declarative experiment preset contracts and plan binding."""

from __future__ import annotations

from pathlib import Path

import pytest

from glassbox.eda.presets import resolve_preset
from glassbox.presets import (
    ExperimentPreset,
    builtin_experiment_presets,
    load_experiment_preset,
    resolve_experiment_preset,
)


def test_builtins_are_valid_stable_and_bounded() -> None:
    presets = builtin_experiment_presets()
    assert set(presets) == {
        "fast-classification",
        "fast-regression",
        "ooc-sgd-classification",
        "ooc-sgd-regression",
        "ooc-sgd-bounded-search",
    }
    for preset in presets.values():
        assert preset.validate_semantics() == preset
        assert len(preset.content_sha256) == 64
        assert preset.content_sha256 == presets[preset.preset_id].content_sha256
    search = presets["ooc-sgd-bounded-search"]
    assert search.search is not None
    assert search.search.max_candidates <= 4
    assert search.search.max_rounds <= 8


def test_eda_presets_remain_unchanged_and_experiment_resolves() -> None:
    quick, _ = resolve_preset("quick")
    assert quick.analyzers == ["numerical", "categorical", "quality"]
    experiment, source = resolve_experiment_preset("fast-classification")
    assert source is None
    assert experiment.kind == "experiment"
    assert experiment.primary_metric == "roc_auc"


@pytest.mark.parametrize(
    "text, message",
    [
        (
            "schema_version: 2\npreset_id: bad\nkind: experiment\ndescription: x\n",
            "schema_version",
        ),
        (
            "schema_version: 1\npreset_id: bad\nkind: experiment\n"
            "description: x\nunknown: 1\n",
            "extra",
        ),
        (
            "schema_version: 1\npreset_id: bad\nkind: experiment\n"
            "description: x\npreprocessing:\n  ignored: 1\n",
            "extra",
        ),
        (
            "schema_version: 1\npreset_id: bad\nkind: experiment\n"
            "description: x\nplugin_config: {path: '${HOME}/data'}\n",
            "environment-variable",
        ),
    ],
)
def test_custom_preset_rejects_invalid_or_unsafe_fields(
    tmp_path: Path, text: str, message: str
) -> None:
    path = tmp_path / "preset.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_experiment_preset(path)


def test_custom_preset_rejects_aliases_duplicate_keys_and_large_files(
    tmp_path: Path,
) -> None:
    alias = tmp_path / "alias.yaml"
    alias.write_text(
        "base: &base {schema_version: 1}\n"
        "preset_id: x\nkind: experiment\ndescription: x\n<<: *base\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="aliases"):
        load_experiment_preset(alias)
    duplicate = tmp_path / "duplicate.yaml"
    duplicate.write_text(
        "schema_version: 1\nschema_version: 1\n"
        "preset_id: xx\nkind: experiment\ndescription: x\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate YAML key"):
        load_experiment_preset(duplicate)
    oversized = tmp_path / "large.yaml"
    oversized.write_bytes(b"#" + b"x" * (65 * 1024))
    with pytest.raises(ValueError, match="exceeds"):
        load_experiment_preset(oversized)


def test_provenance_hash_and_override_resolution_are_deterministic() -> None:
    preset = builtin_experiment_presets()["fast-classification"]
    first = preset.provenance(overrides={"resources.memory_gb": 3, "seed": 91})
    second = preset.provenance(overrides={"resources.memory_gb": 3, "seed": 91})
    assert first == second
    assert first["content_sha256"] == preset.content_sha256
    assert first["resolved_values"]["resources"]["memory_gb"] == 3
    assert first["resolved_values"]["seed"] == 91
    assert first["explicit_overrides"] == {
        "resources.memory_gb": 3,
        "seed": 91,
    }


def test_provenance_is_json_only_and_model_fields_are_typed() -> None:
    preset = ExperimentPreset(
        schema_version=1,
        preset_id="custom-baseline",
        kind="experiment",
        description="A safe baseline",
    )
    with pytest.raises(ValueError, match="JSON-safe"):
        ExperimentPreset.model_validate(
            {
                **preset.model_dump(),
                "plugin_config": {"value": object()},
            }
        ).validate_semantics()
