"""Bounded loading and schema validation for report evidence."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from glassbox.eda.models import AnalysisBundle
from glassbox.ledger.models import LedgerEntry

MAX_EVIDENCE_BYTES = 20 * 1024 * 1024
_PACKAGE_JSON_FILES = {
    "manifest.json": "manifest",
    "metrics.json": "metrics",
    "comparison.json": "comparison",
    "config/config.json": "config",
    "environment.json": "environment",
    "metadata/dataset.json": "dataset",
    "metadata/experiment.json": "experiment",
    "metadata/model.json": "model",
    "metadata/features.json": "features",
    "metadata/ledger.json": "ledger",
    "metadata/search-results.json": "search",
    "metadata/search-plan.json": "search_plan",
    "metadata/plan.json": "plan",
    "metadata/feature-engineering.json": "feature_engineering",
}
_PACKAGE_TEXT_FILES = {"requirements.txt": "requirements"}


@dataclass(frozen=True)
class ReportEvidence:
    """Validated, JSON-only evidence with a stable content identity."""

    kind: str
    payload: dict[str, Any]
    source_identity: str
    manifest_status: str


def _read_json(path: Path) -> Any:
    size = path.stat().st_size
    if size > MAX_EVIDENCE_BYTES:
        raise ValueError(
            f"Evidence file exceeds the {MAX_EVIDENCE_BYTES}-byte report input "
            f"limit: {path.name}"
        )

    def reject_constant(value: str) -> None:
        raise ValueError(
            f"Non-finite JSON number is not valid report evidence: {value}"
        )

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)


def _validate_ledger(payload: dict[str, Any]) -> None:
    entries = payload.get("ledger")
    if entries is None:
        return
    if not isinstance(entries, list):
        raise ValueError("Decision Ledger evidence must be a JSON array")
    try:
        for entry in entries:
            LedgerEntry.model_validate(entry)
    except ValidationError as exc:
        raise ValueError(f"Invalid Decision Ledger entry: {exc}") from exc


def _identity(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def load_evidence(path: str | Path) -> ReportEvidence:
    """Load an EDA bundle, experiment evidence JSON, or package directory.

    Package loading reads only the known JSON evidence files, never joblib or
    generated Python. No dataset is opened and no analysis is recomputed.
    """
    source = Path(path).expanduser().resolve()
    manifest_status = "not applicable"
    if source.is_dir():
        payload: dict[str, Any] = {}
        total = 0
        for relative, key in _PACKAGE_JSON_FILES.items():
            candidate = source / relative
            if candidate.is_file():
                total += candidate.stat().st_size
                if total > MAX_EVIDENCE_BYTES:
                    raise ValueError(
                        f"Package evidence exceeds the {MAX_EVIDENCE_BYTES}-byte "
                        "report input limit"
                    )
                payload[key] = _read_json(candidate)
        for relative, key in _PACKAGE_TEXT_FILES.items():
            candidate = source / relative
            if candidate.is_file():
                total += candidate.stat().st_size
                if total > MAX_EVIDENCE_BYTES:
                    raise ValueError(
                        f"Package evidence exceeds the {MAX_EVIDENCE_BYTES}-byte "
                        "report input limit"
                    )
                payload[key] = candidate.read_text(encoding="utf-8")
        manifest_status = "unverified"
        manifest_path = source / "manifest.json"
        if manifest_path.is_file():
            manifest_status = "present; verification not requested"
        if not payload:
            raise ValueError(f"No supported JSON evidence found in {source}")
        kind = "experiment"
    else:
        payload_raw = _read_json(source)
        if not isinstance(payload_raw, dict):
            raise ValueError("Report evidence JSON must contain an object")
        payload = payload_raw
        if "results" in payload and "dataset_hash" in payload:
            try:
                bundle = AnalysisBundle.model_validate(payload)
            except ValidationError as exc:
                raise ValueError(f"Invalid AnalysisBundle: {exc}") from exc
            extras = {
                key: value
                for key, value in payload.items()
                if key
                not in {"results", "dataset_hash", "config_hash", "schema_version"}
            }
            payload = {**bundle.model_dump(mode="json"), **extras}
            kind = "eda"
        else:
            kind = "experiment"
    if kind == "experiment" and not any(
        key in payload for key in ("metrics", "comparison", "experiment", "runs")
    ):
        raise ValueError("Experiment evidence has no recognized result fields")
    _validate_ledger(payload)
    return ReportEvidence(
        kind=kind,
        payload=payload,
        source_identity=_identity(payload),
        manifest_status=manifest_status,
    )


def evidence_from_payload(
    payload: dict[str, Any], *, kind: str, manifest_status: str = "not applicable"
) -> ReportEvidence:
    """Validate an in-memory evidence object assembled from persisted records."""
    normalized = dict(payload)
    if kind == "eda":
        try:
            bundle = AnalysisBundle.model_validate(normalized)
        except ValidationError as exc:
            raise ValueError(f"Invalid AnalysisBundle: {exc}") from exc
        normalized = {
            **bundle.model_dump(mode="json"),
            **{
                key: value
                for key, value in normalized.items()
                if key
                not in {"results", "dataset_hash", "config_hash", "schema_version"}
            },
        }
    _validate_ledger(normalized)
    return ReportEvidence(
        kind=kind,
        payload=normalized,
        source_identity=_identity(normalized),
        manifest_status=manifest_status,
    )
