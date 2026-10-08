"""Write profiling and classification outcomes to a run ledger."""

import hashlib
import json

from glassbox.engine.protocol import DataEngine
from glassbox.engine.types import DatasetRef
from glassbox.ledger.ledger import Ledger, LedgerDraft
from glassbox.profiling.models import ColumnClassification, ColumnRole, DatasetProfile
from glassbox.profiling.timing import StageTiming, measure_stage
from glassbox.storage.protocol import DatasetStorage


def _decision(role: str, recommend_exclude: bool) -> str:
    return f"role={role}, recommend_exclude={str(recommend_exclude).lower()}"


def write_classification_ledger(
    ledger: Ledger,
    profile: DatasetProfile,
    classifications: list[ColumnClassification],
    engine: DataEngine,
    dataset_ref: DatasetRef,
    *,
    storage: DatasetStorage | None = None,
    timings: dict[str, StageTiming] | None = None,
) -> DatasetProfile:
    """Record column roles and dataset findings, including exact duplicate counts."""
    identifiers = [
        item.name for item in classifications if item.role == ColumnRole.IDENTIFIER
    ]
    non_identifier_columns = [
        item.name for item in profile.column_profiles if item.name not in identifiers
    ]
    duplicate_namespace = hashlib.sha256(
        b"duplicates-excluding-identifiers-v1"
    ).hexdigest()
    duplicate_config = hashlib.sha256(
        json.dumps(
            {"columns": non_identifier_columns, "identifiers": identifiers},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    duplicate_timings = timings if timings is not None else {}
    with measure_stage(duplicate_timings, "duplicates_cache_read"):
        cached_duplicate = (
            storage.get_profile_cache(
                profile.dataset_hash, duplicate_namespace, duplicate_config
            )
            if storage is not None
            else None
        )
    if cached_duplicate is not None:
        duplicate_rows = int(json.loads(cached_duplicate)["duplicate_rows"])
        duplicate_total = profile.rows
    else:
        with measure_stage(duplicate_timings, "duplicates_excluding_identifiers"):
            duplicate = engine.duplicate_row_count(dataset_ref, non_identifier_columns)
        duplicate_rows = duplicate.duplicate_rows
        duplicate_total = duplicate.total_rows
        if storage is not None:
            with measure_stage(duplicate_timings, "duplicates_cache_write"):
                storage.put_profile_cache(
                    profile.dataset_hash,
                    duplicate_namespace,
                    duplicate_config,
                    json.dumps({"duplicate_rows": duplicate_rows}),
                )
    updated = profile.model_copy(
        update={
            "duplicates": profile.duplicates.model_copy(
                update={
                    "duplicates_excluding_identifiers": duplicate_rows,
                    "duplicate_fraction_excluding_identifiers": (
                        duplicate_rows / max(duplicate_total, 1)
                    ),
                }
            )
        }
    )
    drafts: list[LedgerDraft] = []
    for item in classifications:
        baseline = item.previous_role
        excluded_roles = {
            ColumnRole.IDENTIFIER.value,
            ColumnRole.CONSTANT.value,
            ColumnRole.NEAR_CONSTANT.value,
            ColumnRole.TEXT.value,
        }
        drafts.append(
            {
                "stage": "column_classification",
                "subject": item.name,
                "decision": _decision(
                    baseline,
                    baseline in excluded_roles,
                )
                if item.overridden and baseline
                else _decision(item.role.value, item.recommend_exclude),
                "reasons": item.previous_reasons if item.overridden else item.reasons,
                "evidence": item.evidence,
                "confidence": item.previous_confidence or item.confidence,
                "alternatives": item.alternatives,
                "actor": "system",
            }
        )
    drafts.append(
        {
            "stage": "profiling",
            "subject": "duplicates_excluding_identifiers",
            "decision": f"duplicate_rows={duplicate_rows}",
            "reasons": ["Exact duplicate count after excluding classified identifiers"],
            "evidence": {
                "identifier_columns": identifiers,
                "duplicate_rows": duplicate_rows,
                "rows": duplicate_total,
            },
        }
    )
    ledger_entries = ledger.record_many(drafts)
    for item, entry in zip(classifications, ledger_entries, strict=False):
        if item.overridden:
            ledger.override(
                entry.seq,
                _decision(item.role.value, item.recommend_exclude),
                item.override_reason or "User-supplied column role override",
                actor="user",
            )
    return updated
