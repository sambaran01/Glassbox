"""Render portable experiment source from specs and trusted project fragments."""

from __future__ import annotations

import ast
import inspect
import json
from types import ModuleType
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined

from glassbox.experiments import search_runtime
from glassbox.ingest import hashing
from glassbox.modeling import evaluation, labels
from glassbox.modeling.experiment import ExperimentConfig, ModelSpec
from glassbox.modeling.preprocessing import builder, portable, transformers
from glassbox.modeling.split import (
    _group_split,
    _is_timezone_aware,
    _temporal_split,
    nested_training_sample,
    split_indices,
)
from glassbox.modeling.trainers.base import Trainer

_ALLOWED_ROOTS = {
    "codecs",
    "__future__",
    "argparse",
    "collections",
    "ctypes",
    "csv",
    "gc",
    "datetime",
    "hashlib",
    "importlib",
    "inspect",
    "io",
    "json",
    "math",
    "os",
    "pathlib",
    "platform",
    "psutil",
    "re",
    "resource",
    "shutil",
    "statistics",
    "subprocess",
    "sys",
    "tempfile",
    "time",
    "typing",
    "warnings",
    "numpy",
    "pandas",
    "pyarrow",
    "sklearn",
    "lightgbm",
    "joblib",
    "preprocessing",
    "evaluation",
}


def _template(name: str, context: dict[str, Any]) -> str:
    environment = Environment(
        loader=PackageLoader("glassbox.artifacts", "templates"),
        undefined=StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )
    rendered = environment.get_template(name).render(**context)
    return rendered.replace("\r\n", "\n").replace("\r", "\n")


def _portable_source(module: ModuleType) -> str:
    return inspect.getsource(module).replace("from __future__ import annotations\n", "")


def _split_source() -> str:
    return "\n\n".join(
        inspect.getsource(function)
        for function in (
            split_indices,
            _temporal_split,
            _group_split,
            _is_timezone_aware,
            nested_training_sample,
        )
    )


def _validate_source(name: str, source: str) -> None:
    tree = ast.parse(source, filename=name)
    compile(tree, name, "exec")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots = [alias.name.split(".", 1)[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module_name = node.module or ""
            roots = [module_name.split(".", 1)[0]]
        else:
            continue
        if "glassbox" in roots:
            raise ValueError(f"Generated {name} imports glassbox")
        rejected = sorted(set(roots) - _ALLOWED_ROOTS)
        if rejected:
            raise ValueError(f"Generated {name} imports disallowed modules: {rejected}")


def generate_sources(
    experiment_config: ExperimentConfig,
    model_spec: ModelSpec,
    trainer: Trainer,
) -> tuple[dict[str, str], str]:
    """Render four safe Python files and canonical JSON config contents.

    Dataset names, target names, paths and feature values remain JSON data. The
    estimator class is selected from the trusted trainer implementation while
    every constructor value is read from config.json at runtime.
    """
    spec = experiment_config.model_copy(update={"model": model_spec})
    config = spec.model_dump(mode="json")
    config["validation_threshold"] = None
    config_json = (
        json.dumps(
            config, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        )
        + "\n"
    )
    preprocessing_context = {
        "transformer_source": _portable_source(transformers),
        "builder_helpers": "\n\n".join(
            inspect.getsource(function)
            for function in (builder._imputer, builder.build_preprocessor_from_dict)
        ),
        "loader_source": _portable_source(portable) + "\n\n" + _portable_source(labels),
        "split_source": (
            "import numpy as np\n"
            "from sklearn.model_selection import train_test_split\n\n"
        )
        + _split_source(),
    }
    preprocessing_source = _template("preprocessing.py.j2", preprocessing_context)
    evaluation_source = _template(
        "evaluation.py.j2", {"evaluation_source": _portable_source(evaluation)}
    )
    fragment = trainer.render_code(model_spec)
    estimator_class = (
        "DummyRegressor"
        if model_spec.name == "dummy" and spec.problem.task == "regression"
        else "DummyClassifier"
        if model_spec.name == "dummy"
        else "Ridge"
        if model_spec.name == "logistic" and spec.problem.task == "regression"
        else "LogisticRegression"
        if model_spec.name == "logistic"
        else "RandomForestRegressor"
        if model_spec.name == "random_forest" and spec.problem.task == "regression"
        else "RandomForestClassifier"
        if model_spec.name == "random_forest"
        else "HistGradientBoostingRegressor"
        if model_spec.name == "hist_gradient_boosting"
        and spec.problem.task == "regression"
        else "HistGradientBoostingClassifier"
        if model_spec.name == "hist_gradient_boosting"
        else "LGBMRegressor"
        if spec.problem.task == "regression"
        else "LGBMClassifier"
    )
    imports = [line for line in fragment.imports if "early_stopping" not in line]
    if model_spec.name == "dummy":
        imports = []
    training_source = _template(
        "training.py.j2",
        {
            "estimator_imports": "\n".join(imports),
            "estimator_class": estimator_class,
            "hashing_source": _portable_source(hashing),
        },
    )
    # Correct the standalone evaluation script's config location for both its
    # work directory and its final packaged source directory.
    predict_source = _template("predict.py.j2", {})
    source_files = {
        "training.py": training_source,
        "preprocessing.py": preprocessing_source,
        "evaluation.py": evaluation_source,
        "predict.py": predict_source,
    }
    columns = [
        *experiment_config.preprocessing.included_columns,
        *[entry.name for entry in experiment_config.preprocessing.excluded_columns],
        experiment_config.problem.target,
    ]
    for filename, source in source_files.items():
        _validate_source(filename, source)
        for column in columns:
            if len(column) > 3 and any(char in column for char in " \n\\'\"<>"):
                if (
                    column in source
                    or repr(column) in source
                    or json.dumps(column) in source
                ):
                    raise ValueError(
                        f"Dataset column name leaked into generated {filename}"
                    )
    return source_files, config_json


def generate_search_source() -> str:
    """Generate a standalone coordinator embedding the production search kernel."""
    runtime_source = "\n\n\n".join(
        inspect.getsource(item).rstrip()
        for item in (
            search_runtime.SearchExecutionError,
            search_runtime.CandidateOutputError,
            search_runtime._rank,
            search_runtime._promote,
            search_runtime._failure_category,
            search_runtime._failure_status,
            search_runtime.run_search_rounds,
        )
    )
    source = _template(
        "search.py.j2",
        {"runtime_source": runtime_source},
    )
    _validate_source("search.py", source)
    return source
