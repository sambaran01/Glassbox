"""Test-only generation hook for a deliberately leaky execution fixture.

The durable worker injects this directory only for the negative acceptance
case. The hook modifies the generated executable before its source hash is
bound, so the runtime event describes an actual train-plus-validation
preprocessing fit.
No production configuration or ordinary training command enables this hook.
"""

from __future__ import annotations

import ast
import hashlib
import subprocess
import sys
from typing import Any

from glassbox.artifacts import plan_aware_codegen

_original_generate = plan_aware_codegen.generate_approved_sources

_FIT_CALL = """    fit_preprocessor_in_groups(
        transformer,
        X_train,
        y_train,
"""
_PREPARE_LEAKY_INPUT = """    _leak_holdout_X, _leak_holdout_y, _ = (
        load_features_from_parquet(args.data, preprocessing, problem, valid_rows)
    )
    if problem["task"] != "regression":
        _leak_holdout_y = encode_class_labels(
            _leak_holdout_y, list(problem["classes"])
        )
    _leak_fit_X = pd.concat([X_train, _leak_holdout_X], ignore_index=True)
    _leak_fit_y = pd.concat(
        [pd.Series(y_train), pd.Series(_leak_holdout_y)], ignore_index=True
    )
"""
_LEAKY_FIT_CALL = """    fit_preprocessor_in_groups(
        transformer,
        _leak_fit_X,
        _leak_fit_y,
"""
_FIT_STARTED_MARKER = """    event_writer.record(
        "preprocessing_fit_started","""


def _replace_fit_event(source: str, event_type: str) -> str:
    old = f'''        "{event_type}",
        "glassbox.column_transformer",
        operation_version="1",
        input_partition="train",
        fit_partition="train",
        rows=len(X_train),
'''
    new = f'''        "{event_type}",
        "glassbox.column_transformer",
        operation_version="1",
        input_partition="train,validation",
        fit_partition="train,validation",
        rows=len(_leak_fit_X),
'''
    if source.count(old) != 1:
        raise RuntimeError("deliberate-leak hook did not find exactly one fit event")
    return source.replace(old, new, 1)


def _format_source(source: str) -> str:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "format",
            "--stdin-filename",
            "training.py",
            "--isolated",
            "--line-length",
            "88",
            "--target-version",
            "py311",
        ],
        input=source,
        text=True,
        capture_output=True,
        check=True,
    )
    return result.stdout


def _generate_deliberately_leaky(
    ir: Any, trainer: Any
) -> tuple[dict[str, str], str, dict[str, Any]]:
    sources, config_json, record = _original_generate(ir, trainer)
    source = sources["training.py"]
    fit_call_count = source.count(_FIT_CALL)
    if fit_call_count == 0:
        # Baseline candidates such as DummyClassifier have no learned
        # preprocessing operation to contaminate. Keep those generated files
        # byte-for-byte unchanged and instrument the fitted candidate only.
        return sources, config_json, record
    if fit_call_count != 1:
        raise RuntimeError("deliberate-leak hook did not find exactly one fit call")
    if source.count(_FIT_STARTED_MARKER) != 1:
        raise RuntimeError("deliberate-leak hook did not find exactly one fit start")
    source = source.replace(
        _FIT_STARTED_MARKER, _PREPARE_LEAKY_INPUT + _FIT_STARTED_MARKER, 1
    )
    source = source.replace(_FIT_CALL, _LEAKY_FIT_CALL, 1)
    source = _replace_fit_event(source, "preprocessing_fit_started")
    source = _replace_fit_event(source, "preprocessing_fit_completed")
    ast.parse(source)
    source = _format_source(source)
    sources["training.py"] = source
    encoded = source.encode("utf-8")
    updated_record = dict(record)
    updated_record["training_sha256"] = hashlib.sha256(encoded).hexdigest()
    updated_record["training_size_bytes"] = len(encoded)
    updated_record["test_only_instrumentation"] = (
        "preprocessor_fit_on_train_and_validation"
    )
    return sources, config_json, updated_record


plan_aware_codegen.generate_approved_sources = _generate_deliberately_leaky
try:
    from glassbox.experiments import run_experiment

    run_experiment.generate_approved_sources = _generate_deliberately_leaky
except ImportError:
    # The worker's leakage-scan child does not import the experiment runner.
    pass
