"""Validate the isolated generated-script variant used by H3-E acceptance."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
from pathlib import Path

from tests.unit.test_training_ir import _approved_plan

from glassbox.artifacts import plan_aware_codegen
from glassbox.artifacts.training_ir import compile_training_ir
from glassbox.experiments import run_experiment
from glassbox.modeling.trainers import default_registry


def test_deliberate_leak_variant_is_a_hashed_generated_executable() -> None:
    hook_path = (
        Path(__file__).parents[1]
        / "fixtures"
        / "provenance_leaky_test_hook"
        / "sitecustomize.py"
    )
    spec = importlib.util.spec_from_file_location("h3_e_test_hook", hook_path)
    assert spec is not None and spec.loader is not None
    hook = importlib.util.module_from_spec(spec)
    original_generate = plan_aware_codegen.generate_approved_sources
    original_run_generate = run_experiment.generate_approved_sources
    try:
        spec.loader.exec_module(hook)
        sources, _config, record = hook._generate_deliberately_leaky(
            compile_training_ir(_approved_plan(), "logistic"),
            default_registry().get("logistic"),
        )
    finally:
        plan_aware_codegen.generate_approved_sources = original_generate
        run_experiment.generate_approved_sources = original_run_generate

    source = sources["training.py"]
    ast.parse(source)
    assert "_leak_fit_X = pd.concat([X_train, _leak_holdout_X]" in source
    assert 'fit_partition="train,validation"' in source
    assert 'input_partition="train,validation"' in source
    assert (
        record["training_sha256"] == hashlib.sha256(source.encode("utf-8")).hexdigest()
    )
    assert record["training_size_bytes"] == len(source.encode("utf-8"))
    assert record["test_only_instrumentation"] == (
        "preprocessor_fit_on_train_and_validation"
    )


def test_deliberate_leak_hook_leaves_unfitted_baseline_unchanged() -> None:
    hook_path = (
        Path(__file__).parents[1]
        / "fixtures"
        / "provenance_leaky_test_hook"
        / "sitecustomize.py"
    )
    spec = importlib.util.spec_from_file_location("h3_e_test_hook_baseline", hook_path)
    assert spec is not None and spec.loader is not None
    hook = importlib.util.module_from_spec(spec)
    original_generate = plan_aware_codegen.generate_approved_sources
    original_run_generate = run_experiment.generate_approved_sources
    try:
        spec.loader.exec_module(hook)
        plan = _approved_plan()
        trainer = default_registry().get("dummy")
        sources, config, record = hook._generate_deliberately_leaky(
            compile_training_ir(plan, "dummy"),
            trainer,
        )
        original_sources, original_config, original_record = original_generate(
            compile_training_ir(plan, "dummy"),
            trainer,
        )
    finally:
        plan_aware_codegen.generate_approved_sources = original_generate
        run_experiment.generate_approved_sources = original_run_generate

    assert sources == original_sources
    assert config == original_config
    assert record == original_record
