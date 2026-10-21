"""Deterministic specialization of the approved in-memory training program.

The existing generated program contains the proven dataset, preprocessing,
evaluation and artifact lifecycle. This module specializes its executable
branches from the canonical approved-plan IR, then validates and persists the
result as the one script used by the monitored runner.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.metadata
import json
import subprocess
import sys
import textwrap
from dataclasses import dataclass
from typing import Any

from glassbox.artifacts.generator import _validate_source, generate_sources
from glassbox.artifacts.training_ir import PlanAwareTrainingIR
from glassbox.modeling.trainers.base import Trainer

PLAN_AWARE_GENERATOR_VERSION = "plan-aware-v2"

_SUPPORTED_IN_MEMORY_MODELS = frozenset(
    {
        "dummy",
        "logistic",
        "random_forest",
        "hist_gradient_boosting",
        "lightgbm",
    }
)
_UNKNOWN = object()
_PRESENT = object()


@dataclass(frozen=True)
class GeneratorSelection:
    """Selected backend and any explicit compatibility reason."""

    backend: str
    reason: str | None = None


def resolve_generator(ir: PlanAwareTrainingIR, trainer: Trainer) -> GeneratorSelection:
    """Choose specialization only for proven built-in in-memory paths."""
    if ir.task not in trainer.tasks:
        raise ValueError(
            f"trainer {trainer.name!r} does not support approved task {ir.task!r}"
        )
    plugin_binding = getattr(trainer, "plugin_binding", None)
    if plugin_binding is not None or "__glassbox_plugin__" in ir.model.params:
        return GeneratorSelection(
            "legacy-v1", "trainer plugins retain the generated compatibility path"
        )
    if ir.search.strategy == "successive_halving":
        return GeneratorSelection(
            "legacy-v1", "search candidates use the separate search coordinator"
        )
    if ir.training_mode == "OUT_OF_CORE":
        return GeneratorSelection(
            "legacy-v1", "out-of-core execution retains its versioned batch runtime"
        )
    if not trainer.supports_in_memory:
        raise ValueError(
            f"trainer {trainer.name!r} does not support in-memory execution"
        )
    if ir.model.name not in _SUPPORTED_IN_MEMORY_MODELS:
        return GeneratorSelection(
            "legacy-v1",
            f"model {ir.model.name!r} has no validated plan-aware capability",
        )
    return GeneratorSelection(PLAN_AWARE_GENERATOR_VERSION)


def generate_approved_sources(
    ir: PlanAwareTrainingIR, trainer: Trainer
) -> tuple[dict[str, str], str, dict[str, Any]]:
    """Generate from a revalidated IR and report the explicit backend choice."""
    validated_ir = PlanAwareTrainingIR.model_validate(ir.model_dump(mode="python"))
    if trainer.name != validated_ir.model.name:
        raise ValueError("trainer identity does not match the approved IR model")
    sources, config_json = generate_sources(
        validated_ir.execution_config, validated_ir.model, trainer
    )
    selection = resolve_generator(validated_ir, trainer)
    if selection.backend == PLAN_AWARE_GENERATOR_VERSION:
        sources["training.py"] = specialize_training_source(
            sources["training.py"], validated_ir, config_json
        )
    source_bytes = sources["training.py"].encode("utf-8")
    metadata: dict[str, Any] = {
        "backend": selection.backend,
        "ir_schema_version": validated_ir.ir_schema_version,
        "ir_identity": validated_ir.identity,
        "plan_identity": validated_ir.plan_identity,
        "approval_identity": validated_ir.approval_identity,
        "configuration_hash": validated_ir.configuration_hash,
        "training_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "training_size_bytes": len(source_bytes),
        "formatter": "ruff",
        "formatter_version": importlib.metadata.version("ruff"),
        "compatibility_reason": selection.reason,
    }
    return sources, config_json, metadata


def specialize_training_source(
    source: str, ir: PlanAwareTrainingIR, config_json: str
) -> str:
    """Fold approved model/task/mode branches and bind source to config bytes."""
    _validate_source(
        "training.py",
        source,
        allow_glassbox=bool(
            ir.feature_engineering is not None or ir.cleaning is not None
        ),
    )
    runtime_config = json.loads(config_json)
    if not isinstance(runtime_config, dict):
        raise ValueError("generated experiment configuration must be a JSON object")
    hash_config = dict(runtime_config)
    hash_config.pop("validation_threshold", None)
    config_identity = hashlib.sha256(
        json.dumps(
            hash_config,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    constants = _approved_constants(ir, config_identity)
    rendered = _replace_approved_references(source)
    rendered = _fold_conditional_expressions(rendered, runtime_config)
    rendered = _fold_static_branches(rendered, runtime_config)
    rendered = _inject_config_guard(rendered)
    rendered = _inject_run_info_identity(rendered)
    rendered = _insert_constants(rendered, constants)
    rendered = _prune_unused_imports(rendered)
    rendered = _insert_generator_header(rendered, ir.identity)
    rendered = _format_generated_source(rendered)
    _validate_source(
        "training.py",
        rendered,
        allow_glassbox=bool(
            ir.feature_engineering is not None or ir.cleaning is not None
        ),
    )
    return rendered


def _format_generated_source(source: str) -> str:
    """Use the project's pinned Ruff formatter without shell interpolation."""
    try:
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
                "-",
            ],
            input=source,
            capture_output=True,
            check=False,
            text=True,
            encoding="utf-8",
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("plan-aware generation requires the Ruff formatter") from exc
    if result.returncode != 0:
        diagnostic = result.stderr.strip()
        detail = f": {diagnostic[-1000:]}" if diagnostic else ""
        raise RuntimeError(f"Ruff could not format generated training.py{detail}")
    return result.stdout.replace("\r\n", "\n").replace("\r", "\n")


def _approved_constants(
    ir: PlanAwareTrainingIR, config_identity: str
) -> dict[str, Any]:
    config = ir.execution_config
    return {
        "GENERATOR_VERSION": PLAN_AWARE_GENERATOR_VERSION,
        "TRAINING_IR_IDENTITY": ir.identity,
        "APPROVED_CONFIG_SHA256": config_identity,
        "APPROVED_PLAN_IDENTITY": ir.plan_identity,
        "APPROVAL_IDENTITY": ir.approval_identity,
        "DATASET_IDENTITY": ir.dataset.fingerprint,
        "DATASET_SCHEMA_IDENTITY": ir.dataset.schema_fingerprint,
        "TARGET": ir.target,
        "TASK": ir.task,
        "CLASS_LABELS": list(config.problem.classes),
        "PRIMARY_METRIC": config.primary_metric,
        "METRIC_DIRECTION": config.problem.metric_direction,
        "MODEL_NAME": ir.model.name,
        "MODEL_PARAMS": dict(ir.model.params),
        "MODEL_SEED": ir.model.seed,
        "MODEL_THREADS": ir.model.threads,
        "EARLY_STOPPING": dict(ir.model.early_stopping),
        "TRAINING_MODE": ir.training_mode,
        "SPLIT_CONFIGURATION": ir.split.model_dump(mode="json"),
        "PREPROCESSING_CONFIGURATION": ir.preprocessing.model_dump(mode="json"),
        "APPROVED_EXCLUSIONS": [
            {"name": item.name, "reason": item.reason}
            for item in ir.approved_exclusions
        ],
        "FEATURE_OPERATIONS": ir.feature_engineering,
        "CLEANING_CONFIGURATION": ir.cleaning,
    }


@dataclass(frozen=True)
class _Presence:
    present: bool


def _subscript_path(node: ast.expr) -> tuple[str, ...] | None:
    keys: list[str] = []
    current = node
    while isinstance(current, ast.Subscript):
        if not isinstance(current.slice, ast.Constant) or not isinstance(
            current.slice.value, str
        ):
            return None
        keys.append(current.slice.value)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    return (current.id, *reversed(keys))


def _values_for_config(config: dict[str, Any]) -> dict[str, Any]:
    problem = config.get("problem", {})
    model = config.get("model", {})
    has_features = config.get("feature_engineering") is not None
    has_cleaning = config.get("cleaning") is not None
    return {
        "config": config,
        "problem": problem,
        "preprocessing": config.get("preprocessing", {}),
        "model_spec": model,
        "model": model,
        "TASK": problem.get("task"),
        "TARGET": problem.get("target"),
        "CLASS_LABELS": problem.get("classes", []),
        "PRIMARY_METRIC": problem.get("primary_metric"),
        "METRIC_DIRECTION": problem.get("metric_direction"),
        "MODEL_NAME": model.get("name"),
        "MODEL_PARAMS": model.get("params", {}),
        "MODEL_SEED": model.get("seed"),
        "MODEL_THREADS": model.get("threads"),
        "EARLY_STOPPING": model.get("early_stopping", {}),
        "TRAINING_MODE": config.get("training_mode"),
        "problem_task": problem.get("task"),
        "target_name": problem.get("target"),
        "is_dummy": model.get("name") == "dummy",
        "PLUGIN_ENABLED": False,
        "feature_config": _Presence(has_features),
        "cleaning_config": _Presence(has_cleaning),
        "feature_adapter": _Presence(has_features or has_cleaning),
        "cleaning_pipeline": _Presence(has_cleaning),
        "transformer": _Presence(model.get("name") != "dummy"),
        "search_config": config.get("search", {}),
        "early": model.get("early_stopping", {}),
    }


def _source_offsets(source: str) -> list[int]:
    offsets = [0]
    for index, character in enumerate(source):
        if character == "\n":
            offsets.append(index + 1)
    return offsets


def _node_span(node: ast.AST, source: str, offsets: list[int]) -> tuple[int, int]:
    start_line = getattr(node, "lineno", None)
    end_line = getattr(node, "end_lineno", None)
    start_column = getattr(node, "col_offset", None)
    end_column = getattr(node, "end_col_offset", None)
    if (
        not isinstance(start_line, int)
        or not isinstance(end_line, int)
        or not isinstance(start_column, int)
        or not isinstance(end_column, int)
    ):
        raise ValueError("source generation encountered a node without line data")
    lines = source.splitlines(keepends=True)
    start_prefix = lines[start_line - 1].encode("utf-8")[:start_column].decode("utf-8")
    end_prefix = lines[end_line - 1].encode("utf-8")[:end_column].decode("utf-8")
    start = offsets[start_line - 1] + len(start_prefix)
    end = offsets[end_line - 1] + len(end_prefix)
    return start, end


def _statement_span(node: ast.stmt, source: str, offsets: list[int]) -> tuple[int, int]:
    start_line = node.lineno
    end_line = node.end_lineno
    if end_line is None:
        raise ValueError("statement is missing an end line")
    start = offsets[start_line - 1]
    end = offsets[end_line] if end_line < len(offsets) else len(source)
    return start, end


def _apply_edits(source: str, edits: list[tuple[int, int, str]]) -> str:
    for start, end, replacement in sorted(edits, reverse=True):
        source = source[:start] + replacement + source[end:]
    return source


def _replace_approved_references(source: str) -> str:
    tree = ast.parse(source, filename="training.py")
    offsets = _source_offsets(source)
    replacements: dict[tuple[str, ...], str] = {
        ("problem", "task"): "TASK",
        ("problem", "target"): "TARGET",
        ("problem", "classes"): "CLASS_LABELS",
        ("problem", "primary_metric"): "PRIMARY_METRIC",
        ("problem", "metric_direction"): "METRIC_DIRECTION",
        ("model_spec", "name"): "MODEL_NAME",
        ("model_spec", "params"): "MODEL_PARAMS",
        ("model_spec", "seed"): "MODEL_SEED",
        ("model_spec", "threads"): "MODEL_THREADS",
        ("model_spec", "early_stopping"): "EARLY_STOPPING",
        ("model", "name"): "MODEL_NAME",
        ("model", "params"): "MODEL_PARAMS",
        ("model", "seed"): "MODEL_SEED",
        ("model", "threads"): "MODEL_THREADS",
        ("model", "early_stopping"): "EARLY_STOPPING",
        ("config", "problem", "task"): "TASK",
        ("config", "problem", "target"): "TARGET",
        ("config", "model", "name"): "MODEL_NAME",
        ("config", "model", "params"): "MODEL_PARAMS",
        ("config", "model", "seed"): "MODEL_SEED",
        ("config", "model", "threads"): "MODEL_THREADS",
        ("config", "model", "early_stopping"): "EARLY_STOPPING",
        ("config", "training_mode"): "TRAINING_MODE",
    }
    edits: list[tuple[int, int, str]] = []
    replaced_spans: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        replacement: str | None = None
        if isinstance(node, ast.Subscript):
            path = _subscript_path(node)
            if path is not None:
                replacement = replacements.get(path)
        elif (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and node.id in {"problem_task", "target_name"}
        ):
            replacement = "TASK" if node.id == "problem_task" else "TARGET"
        if replacement is None:
            continue
        start, end = _node_span(node, source, offsets)
        if any(
            start >= prior_start and end <= prior_end
            for prior_start, prior_end in replaced_spans
        ):
            continue
        edits.append((start, end, replacement))
        replaced_spans.append((start, end))
    return _apply_edits(source, edits)


def _fold_conditional_expressions(source: str, config: dict[str, Any]) -> str:
    values = _values_for_config(config)
    for _ in range(4):
        tree = ast.parse(source, filename="training.py")
        offsets = _source_offsets(source)
        candidates: list[tuple[ast.IfExp, ast.expr]] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.IfExp):
                continue
            condition = _static_value(node.test, values)
            if condition is not _UNKNOWN:
                candidates.append((node, node.body if bool(condition) else node.orelse))
        edits: list[tuple[int, int, str]] = []
        spans: list[tuple[int, int]] = []
        for node, selected in sorted(
            candidates,
            key=lambda pair: _node_span(pair[0], source, offsets)[0],
        ):
            start, end = _node_span(node, source, offsets)
            if any(
                start >= parent_start and end <= parent_end
                for parent_start, parent_end in spans
            ):
                continue
            selected_start, selected_end = _node_span(selected, source, offsets)
            edits.append((start, end, source[selected_start:selected_end].strip()))
            spans.append((start, end))
        if not edits:
            return source
        source = _apply_edits(source, edits)
    return source


def _direct_statement_children(node: ast.AST) -> list[ast.stmt]:
    statements: list[ast.stmt] = []

    def collect(parent: ast.AST) -> None:
        for child in ast.iter_child_nodes(parent):
            if isinstance(child, ast.stmt):
                statements.append(child)
            else:
                collect(child)

    collect(node)
    return statements


def _render_children(
    source: str,
    parent_start: int,
    parent_end: int,
    children: list[ast.stmt],
    values: dict[str, Any],
    offsets: list[int],
) -> str:
    edits: list[tuple[int, int, str]] = []
    for child in children:
        start, end = _statement_span(child, source, offsets)
        original = source[start:end]
        rendered = _render_statement(child, source, values, offsets)
        if original != rendered:
            edits.append((start - parent_start, end - parent_start, rendered))
    if not edits:
        return source[parent_start:parent_end]
    return _apply_edits(source[parent_start:parent_end], edits)


def _render_block(
    statements: list[ast.stmt], source: str, values: dict[str, Any], offsets: list[int]
) -> str:
    if not statements:
        return ""
    first, _ = _statement_span(statements[0], source, offsets)
    _, last = _statement_span(statements[-1], source, offsets)
    return _render_children(source, first, last, statements, values, offsets)


def _select_static_suite(node: ast.If, values: dict[str, Any]) -> list[ast.stmt] | None:
    current = node
    while True:
        condition = _static_value(current.test, values)
        if condition is _UNKNOWN:
            return None
        if bool(condition):
            return current.body
        if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
            current = current.orelse[0]
            continue
        return current.orelse


def _render_statement(
    node: ast.stmt, source: str, values: dict[str, Any], offsets: list[int]
) -> str:
    start, end = _statement_span(node, source, offsets)
    if isinstance(node, ast.If):
        selected = _select_static_suite(node, values)
        if selected is not None:
            body = _render_block(selected, source, values, offsets)
            node_indent = getattr(node, "col_offset", 0)
            prefix = source[
                offsets[node.lineno - 1] : offsets[node.lineno - 1] + node_indent
            ]
            if not body.strip():
                return ""
            dedented = textwrap.dedent(body)
            return "".join(
                prefix + line if line.strip() else line
                for line in dedented.splitlines(keepends=True)
            )
    return _render_children(
        source,
        start,
        end,
        _direct_statement_children(node),
        values,
        offsets,
    )


def _fold_static_branches(source: str, config: dict[str, Any]) -> str:
    tree = ast.parse(source, filename="training.py")
    offsets = _source_offsets(source)
    values = _values_for_config(config)
    return _render_children(source, 0, len(source), tree.body, values, offsets)


def _static_value(node: ast.expr, values: dict[str, Any]) -> Any:
    """Interpret a tiny, side-effect-free expression subset without eval."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        items = [_static_value(item, values) for item in node.elts]
        if any(value is _UNKNOWN for value in items):
            return _UNKNOWN
        if isinstance(node, ast.List):
            return items
        if isinstance(node, ast.Tuple):
            return tuple(items)
        return set(items)
    if isinstance(node, ast.Dict):
        keys = [
            _static_value(item, values) if item is not None else _UNKNOWN
            for item in node.keys
        ]
        items = [_static_value(item, values) for item in node.values]
        if any(item is _UNKNOWN for item in (*keys, *items)):
            return _UNKNOWN
        return dict(zip(keys, items, strict=True))
    if isinstance(node, ast.Name):
        value = values.get(node.id, _UNKNOWN)
        if isinstance(value, _Presence):
            return _PRESENT if value.present else None
        return value
    if isinstance(node, ast.Subscript):
        parent = _static_value(node.value, values)
        key = _static_value(node.slice, values)
        if parent is _UNKNOWN or key is _UNKNOWN:
            return _UNKNOWN
        try:
            return parent[key]
        except (KeyError, IndexError, TypeError):
            return _UNKNOWN
    if isinstance(node, ast.Attribute):
        parent = _static_value(node.value, values)
        if isinstance(parent, dict):
            return parent.get(node.attr, _UNKNOWN)
        return _UNKNOWN
    if isinstance(node, ast.Call):
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and not node.keywords
        ):
            parent = _static_value(node.func.value, values)
            args = [_static_value(argument, values) for argument in node.args]
            if isinstance(parent, dict) and all(arg is not _UNKNOWN for arg in args):
                if len(args) == 1:
                    return parent.get(args[0])
                if len(args) == 2:
                    return parent.get(args[0], args[1])
        if (
            isinstance(node.func, ast.Name)
            and node.func.id == "len"
            and len(node.args) == 1
        ):
            argument = _static_value(node.args[0], values)
            if isinstance(argument, (str, list, tuple, dict)):
                return len(argument)
        if (
            isinstance(node.func, ast.Name)
            and node.func.id == "hasattr"
            and len(node.args) == 2
        ):
            parent = _static_value(node.args[0], values)
            attr = _static_value(node.args[1], values)
            if isinstance(parent, dict) and isinstance(attr, str):
                return attr in parent
        return _UNKNOWN
    if isinstance(node, ast.NamedExpr):
        return _static_value(node.value, values)
    if isinstance(node, ast.UnaryOp):
        value = _static_value(node.operand, values)
        if value is _UNKNOWN:
            return _UNKNOWN
        if isinstance(node.op, ast.Not):
            return not bool(value)
    if isinstance(node, ast.BoolOp):
        evaluated = [_static_value(value, values) for value in node.values]
        if isinstance(node.op, ast.And):
            if any(value is not _UNKNOWN and not bool(value) for value in evaluated):
                return False
            if all(value is not _UNKNOWN for value in evaluated):
                return all(bool(value) for value in evaluated)
        else:
            if any(value is not _UNKNOWN and bool(value) for value in evaluated):
                return True
            if all(value is not _UNKNOWN for value in evaluated):
                return any(bool(value) for value in evaluated)
        return _UNKNOWN
    if isinstance(node, ast.Compare):
        left = _static_value(node.left, values)
        rights = [_static_value(item, values) for item in node.comparators]
        if left is _UNKNOWN or any(value is _UNKNOWN for value in rights):
            return _UNKNOWN
        current = left
        for operator, right in zip(node.ops, rights, strict=True):
            try:
                if isinstance(operator, ast.Eq):
                    matches = current == right
                elif isinstance(operator, ast.NotEq):
                    matches = current != right
                elif isinstance(operator, ast.In):
                    matches = current in right
                elif isinstance(operator, ast.NotIn):
                    matches = current not in right
                elif isinstance(operator, ast.Is):
                    matches = current is right
                elif isinstance(operator, ast.IsNot):
                    matches = current is not right
                elif isinstance(operator, ast.Gt):
                    matches = current > right
                elif isinstance(operator, ast.GtE):
                    matches = current >= right
                elif isinstance(operator, ast.Lt):
                    matches = current < right
                elif isinstance(operator, ast.LtE):
                    matches = current <= right
                else:
                    return _UNKNOWN
            except (TypeError, ValueError):
                return _UNKNOWN
            if not matches:
                return False
            current = right
        return True
    return _UNKNOWN


def _inject_config_guard(source: str) -> str:
    tree = ast.parse(source, filename="training.py")
    offsets = _source_offsets(source)
    for statement in tree.body:
        if not isinstance(statement, ast.FunctionDef) or statement.name != "main":
            continue
        for body_statement in statement.body:
            if not (
                isinstance(body_statement, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id == "config"
                    for target in body_statement.targets
                )
            ):
                continue
            _, end = _statement_span(body_statement, source, offsets)
            snippet = textwrap.indent(
                "\n".join(
                    (
                        'config.pop("validation_threshold", None)',
                        "config_identity = hashlib.sha256(",
                        "    json.dumps(",
                        "        config,",
                        "        sort_keys=True,",
                        '        separators=(",", ":"),',
                        "        ensure_ascii=False,",
                        "        allow_nan=False,",
                        '    ).encode("utf-8")',
                        ").hexdigest()",
                        "if config_identity != APPROVED_CONFIG_SHA256:",
                        "    print(",
                        '        "Approved config does not match source",',
                        "        file=sys.stderr,",
                        "    )",
                        "    return 3",
                    )
                ),
                "    ",
            )
            return source[:end] + snippet + "\n" + source[end:]
        break
    raise ValueError("generated main function does not load its runtime config")


def _inject_run_info_identity(source: str) -> str:
    tree = ast.parse(source, filename="training.py")
    offsets = _source_offsets(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Dict):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "run_info"
            for target in node.targets
        ):
            continue
        _, end = _statement_span(node, source, offsets)
        indentation = source[
            offsets[node.lineno - 1] : offsets[node.lineno - 1] + node.col_offset
        ]
        snippet = (
            indentation
            + "run_info.update(\n"
            + indentation
            + "    {\n"
            + indentation
            + '        "generator_version": GENERATOR_VERSION,\n'
            + indentation
            + '        "training_ir_identity": TRAINING_IR_IDENTITY,\n'
            + indentation
            + "    }\n"
            + indentation
            + ")\n"
        )
        return source[:end] + snippet + source[end:]
    raise ValueError("generated training source does not persist run_info")


def _inline_literal(value: Any) -> str:
    if value is None:
        return "None"
    if value is True:
        return "True"
    if value is False:
        return "False"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return json.dumps(value, allow_nan=False)
    if isinstance(value, list):
        return "[" + ", ".join(_inline_literal(item) for item in value) + "]"
    if isinstance(value, tuple):
        tuple_literal = ", ".join(_inline_literal(item) for item in value)
        return "(" + tuple_literal + ("," if len(value) == 1 else "") + ")"
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        dict_entries = [
            f"{_inline_literal(key)}: {_inline_literal(item)}"
            for key, item in sorted(value.items())
        ]
        return "{" + ", ".join(dict_entries) + "}"
    raise ValueError("approved source constants must contain JSON-compatible values")


def _literal_block(value: Any, indent: int) -> list[str]:
    spaces = " " * indent
    inline = _inline_literal(value)
    if len(spaces) + len(inline) <= 88:
        return [spaces + inline]
    if isinstance(value, dict):
        lines = [spaces + "{"]
        for key, item in sorted(value.items()):
            if not isinstance(key, str):
                raise ValueError("approved configuration keys must be strings")
            prefix = " " * (indent + 4) + _inline_literal(key) + ": "
            child = _literal_block(item, indent + 8)
            lines.append(prefix + child[0].lstrip())
            lines.extend(child[1:])
            lines[-1] += ","
        lines.append(spaces + "}")
        return lines
    if isinstance(value, (list, tuple)):
        opening, closing = ("[", "]") if isinstance(value, list) else ("(", ")")
        lines = [spaces + opening]
        for item in value:
            child = _literal_block(item, indent + 4)
            lines.extend(child)
            lines[-1] += ","
        lines.append(spaces + closing)
        return lines
    return [spaces + inline]


def _format_assignment(name: str, value: Any) -> list[str]:
    inline = _inline_literal(value)
    if len(name) + 3 + len(inline) <= 88:
        return [f"{name} = {inline}"]
    if not isinstance(value, (dict, list, tuple)):
        return [f"{name} = (", f"    {inline}", ")"]
    lines = _literal_block(value, 4)
    lines[0] = f"{name} = {lines[0].lstrip()}"
    return lines


def _insert_constants(source: str, constants: dict[str, Any]) -> str:
    tree = ast.parse(source, filename="training.py")
    offsets = _source_offsets(source)
    main = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "main"
        ),
        None,
    )
    if main is None:
        raise ValueError("generated training source does not define main")
    insert_at = offsets[main.lineno - 1]
    block = "\n".join(
        line
        for name, value in constants.items()
        for line in _format_assignment(name, value)
    )
    return source[:insert_at] + block + "\n\n" + source[insert_at:]


def _prune_unused_imports(source: str) -> str:
    tree = ast.parse(source, filename="training.py")
    offsets = _source_offsets(source)
    used = {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    edits: list[tuple[int, int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            continue
        if isinstance(node, ast.Import):
            names = [
                alias
                for alias in node.names
                if (alias.asname or alias.name.split(".", 1)[0]) in used
            ]
            if len(names) == len(node.names):
                continue
            if not names:
                replacement = ""
            else:
                replacement = _render_import(node, names, source, offsets)
        elif isinstance(node, ast.ImportFrom):
            names = [
                alias
                for alias in node.names
                if alias.name == "*" or (alias.asname or alias.name) in used
            ]
            if len(names) == len(node.names):
                continue
            replacement = (
                "" if not names else _render_import(node, names, source, offsets)
            )
        else:
            continue
        start, end = _statement_span(node, source, offsets)
        edits.append((start, end, replacement))
    return _apply_edits(source, edits)


def _render_import(
    node: ast.Import | ast.ImportFrom,
    aliases: list[ast.alias],
    source: str,
    offsets: list[int],
) -> str:
    line = source[offsets[node.lineno - 1] :]
    indentation = line[: len(line) - len(line.lstrip())]
    rendered_aliases = [
        alias.name + (f" as {alias.asname}" if alias.asname else "")
        for alias in aliases
    ]
    if isinstance(node, ast.Import):
        statement = f"import {', '.join(rendered_aliases)}"
    else:
        module = "." * node.level + (node.module or "")
        statement = f"from {module} import {', '.join(rendered_aliases)}"
    if len(statement) <= 88:
        return indentation + statement + "\n"
    if isinstance(node, ast.Import):
        return (
            indentation
            + "import (\n"
            + "".join(indentation + f"    {name},\n" for name in rendered_aliases)
            + indentation
            + ")\n"
        )
    module = "." * node.level + (node.module or "")
    return (
        indentation
        + f"from {module} import (\n"
        + "".join(indentation + f"    {name},\n" for name in rendered_aliases)
        + indentation
        + ")\n"
    )


def _insert_generator_header(source: str, ir_identity: str) -> str:
    tree = ast.parse(source, filename="training.py")
    offsets = _source_offsets(source)
    docstring = (
        tree.body[0]
        if tree.body
        and isinstance(tree.body[0], ast.Expr)
        and isinstance(tree.body[0].value, ast.Constant)
        and isinstance(tree.body[0].value.value, str)
        else None
    )
    if docstring is None:
        insert_at = 0
    else:
        _, insert_at = _statement_span(docstring, source, offsets)
    header = (
        "\n# Generator: plan-aware-v2\n"
        "# Approved training IR SHA-256:\n"
        f"# {ir_identity}\n"
        "# Sections: identity; dataset verification; approved features; split;\n"
        "# preprocessing; model construction; training; evaluation; artifacts.\n"
    )
    return source[:insert_at] + header + source[insert_at:]
