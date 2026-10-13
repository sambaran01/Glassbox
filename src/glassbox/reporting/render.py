"""Deterministic standalone HTML report rendering."""

from __future__ import annotations

import json
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined

from glassbox.reporting.evidence import ReportEvidence
from glassbox.reporting.view_model import build_view_model

MAX_REPORT_BYTES = 40 * 1024 * 1024


def _safe_json(value: Any) -> str:
    return (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def render_report(evidence: ReportEvidence) -> str:
    """Render a self-contained report with escaped content and no network assets."""
    environment = Environment(
        loader=PackageLoader("glassbox.reporting", "templates"),
        undefined=StrictUndefined,
        autoescape=True,
        keep_trailing_newline=True,
    )
    model = build_view_model(evidence)
    rendered = (
        environment.get_template("report.html.j2")
        .render(
            report=model,
            data_json=_safe_json(model),
        )
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )
    if len(rendered.encode("utf-8")) > MAX_REPORT_BYTES:
        raise ValueError(
            f"Rendered report exceeds the {MAX_REPORT_BYTES}-byte output limit"
        )
    return rendered
