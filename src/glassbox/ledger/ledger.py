"""Decision recording and querying operations."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, NotRequired, TypedDict

from pydantic import TypeAdapter

from glassbox.ledger.models import Actor, LedgerEntry
from glassbox.ledger.store import LedgerStore


class LedgerDraft(TypedDict):
    """Input fields accepted when recording a ledger entry."""

    stage: str
    subject: str
    decision: str
    reasons: list[str]
    evidence: dict[str, Any]
    confidence: NotRequired[float]
    alternatives: NotRequired[list[str]]
    overridable: NotRequired[bool]
    actor: NotRequired[Actor]
    overrides: NotRequired[int | None]
    reason_for_override: NotRequired[str | None]


class Ledger:
    """Record append-only decisions for one run."""

    def __init__(
        self,
        store: LedgerStore,
        run_id: str,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.run_id = run_id
        self.clock = clock or (lambda: datetime.now(UTC))
        self._next_seq = len(store.list_for_run(run_id)) + 1

    def record(
        self,
        *,
        stage: str,
        subject: str,
        decision: str,
        reasons: list[str],
        evidence: dict[str, Any],
        confidence: float = 1.0,
        alternatives: list[str] | None = None,
        overridable: bool = True,
        actor: Actor = "system",
        overrides: int | None = None,
        reason_for_override: str | None = None,
    ) -> LedgerEntry:
        """Append a validated entry to this run."""
        return self.record_many(
            [
                {
                    "stage": stage,
                    "subject": subject,
                    "decision": decision,
                    "reasons": reasons,
                    "evidence": evidence,
                    "confidence": confidence,
                    "alternatives": alternatives or [],
                    "overridable": overridable,
                    "actor": actor,
                    "overrides": overrides,
                    "reason_for_override": reason_for_override,
                }
            ]
        )[0]

    def record_many(self, drafts: list[LedgerDraft]) -> list[LedgerEntry]:
        """Validate and append a contiguous batch of decisions."""
        entries: list[LedgerEntry] = []
        for index, draft in enumerate(drafts):
            fields: dict[str, Any] = dict(draft)
            fields.setdefault("confidence", 1.0)
            entries.append(
                LedgerEntry(
                    run_id=self.run_id,
                    seq=self._next_seq + index,
                    timestamp=self.clock(),
                    **fields,
                )
            )
        stored = self.store.append_many(entries)
        if stored:
            self._next_seq = stored[-1].seq + 1
        return stored

    def override(
        self, seq: int, new_decision: str, reason: str, actor: Actor = "user"
    ) -> LedgerEntry:
        """Append a replacement decision without mutating its target."""
        target = self.store.get(self.run_id, seq)
        if target is None or not target.overridable:
            raise ValueError("ledger entry is missing or not overridable")
        return self.record(
            stage=target.stage,
            subject=target.subject,
            decision=new_decision,
            reasons=[reason],
            evidence={"overridden_entry": seq},
            confidence=1.0,
            overridable=target.overridable,
            actor=actor,
            overrides=seq,
            reason_for_override=reason,
        )

    def query(
        self,
        stage: str | None = None,
        subject: str | None = None,
        include_superseded: bool = False,
    ) -> list[LedgerEntry]:
        """Return filtered decisions, optionally excluding overridden entries."""
        entries = self.store.list_for_run(self.run_id)
        superseded = {
            entry.overrides for entry in entries if entry.overrides is not None
        }
        return [
            entry
            for entry in entries
            if (stage is None or entry.stage == stage)
            and (subject is None or entry.subject == subject)
            and (include_superseded or entry.seq not in superseded)
        ]

    def effective(self) -> list[LedgerEntry]:
        """Return the latest decision for each stage and subject."""
        current: dict[tuple[str, str], LedgerEntry] = {}
        for entry in self.query():
            current[(entry.stage, entry.subject)] = entry
        return list(current.values())

    def export_json(self) -> str:
        """Serialize this run's entries as JSON."""
        return (
            TypeAdapter(list[LedgerEntry])
            .dump_json(self.store.list_for_run(self.run_id), indent=2)
            .decode()
        )

    @classmethod
    def from_json(
        cls,
        data: str,
        store: LedgerStore,
        run_id: str,
        clock: Callable[[], datetime] | None = None,
    ) -> "Ledger":
        """Load serialized entries into a store and return their ledger."""
        entries = TypeAdapter(list[LedgerEntry]).validate_json(data)
        for entry in entries:
            if entry.run_id != run_id:
                raise ValueError("serialized ledger contains a different run id")
            if store.get(run_id, entry.seq) is None:
                store.append(entry)
        return cls(store, run_id, clock)
