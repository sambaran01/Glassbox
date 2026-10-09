"""Bridge ingestion reports into metadata and the decision ledger."""

from dataclasses import dataclass

from glassbox.ingest.decisions import IngestReport
from glassbox.ledger.ledger import Ledger
from glassbox.orchestration.metadata.protocol import MetadataStore


@dataclass(frozen=True)
class RegistrationResult:
    """Identifiers created while recording an ingestion run."""

    dataset_id: str
    dataset_version_id: str
    run_id: str
    already_registered: bool


def register_ingested_dataset(
    store: MetadataStore,
    report: IngestReport,
    *,
    storage_uri: str,
    code_version: str = "0.0.1",
    parent_version_id: str | None = None,
    derivation_json: str | None = None,
) -> RegistrationResult:
    """Persist an ingestion report and all its explicit decisions."""
    dataset_id, version_id, created = store.register_dataset(
        name=report.source_filename,
        dataset_hash=report.dataset_hash,
        schema_hash=report.schema_hash,
        source_sha256=report.source_sha256,
        rows=report.rows,
        columns=report.columns,
        size_bytes=report.size_bytes,
        storage_uri=storage_uri,
        parent_version_id=parent_version_id,
        derivation_json=derivation_json,
    )
    run_id = store.create_run(
        kind="ingest", dataset_version_id=version_id, code_version=code_version
    )
    ledger = Ledger(store.ledger_store_for(run_id), run_id)
    for decision in report.decisions:
        ledger.record(
            stage="ingestion",
            subject=decision.subject,
            decision=decision.decision,
            reasons=decision.reasons,
            evidence=decision.evidence,
            confidence=decision.confidence,
            alternatives=decision.alternatives,
            overridable=decision.overridable,
        )
    if not created and not any(
        decision.subject == "dataset_registration"
        and decision.decision.startswith("already registered")
        for decision in report.decisions
    ):
        ledger.record(
            stage="ingestion",
            subject="dataset_registration",
            decision="already registered",
            reasons=["Dataset hash already has a metadata version"],
            evidence={"dataset_hash": report.dataset_hash},
            confidence=1.0,
        )
    store.finish_run(run_id, "succeeded")
    return RegistrationResult(dataset_id, version_id, run_id, not created)
