"""Write profiling and classification outcomes to a run ledger."""

from glassbox.engine.protocol import DataEngine
from glassbox.engine.types import DatasetRef
from glassbox.ledger.ledger import Ledger, LedgerDraft
from glassbox.profiling.models import ColumnClassification, ColumnRole, DatasetProfile


def _decision(role: str, recommend_exclude: bool) -> str:
    return f"role={role}, recommend_exclude={str(recommend_exclude).lower()}"


def write_classification_ledger(
    ledger: Ledger,
    profile: DatasetProfile,
    classifications: list[ColumnClassification],
    engine: DataEngine,
    dataset_ref: DatasetRef,
) -> DatasetProfile:
    """Record column roles and dataset findings, including exact duplicate counts."""
    identifiers = [
        item.name for item in classifications if item.role == ColumnRole.IDENTIFIER
    ]
    non_identifier_columns = [
        name for name, _ in engine.schema(dataset_ref) if name not in identifiers
    ]
    duplicate = engine.duplicate_row_count(dataset_ref, non_identifier_columns)
    updated = profile.model_copy(
        update={
            "duplicates": profile.duplicates.model_copy(
                update={
                    "duplicates_excluding_identifiers": duplicate.duplicate_rows,
                    "duplicate_fraction_excluding_identifiers": (
                        duplicate.duplicate_rows / max(duplicate.total_rows, 1)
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
            "decision": f"duplicate_rows={duplicate.duplicate_rows}",
            "reasons": ["Exact duplicate count after excluding classified identifiers"],
            "evidence": {
                "identifier_columns": identifiers,
                "duplicate_rows": duplicate.duplicate_rows,
                "rows": duplicate.total_rows,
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
