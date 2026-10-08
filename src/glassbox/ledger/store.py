"""Ledger persistence protocol and in-memory implementation."""

from typing import Protocol

from glassbox.ledger.models import LedgerEntry


class LedgerStore(Protocol):
    """Append-only store for decision entries."""

    def append(self, entry: LedgerEntry) -> LedgerEntry: ...

    def append_many(self, entries: list[LedgerEntry]) -> list[LedgerEntry]: ...

    def list_for_run(self, run_id: str) -> list[LedgerEntry]: ...

    def get(self, run_id: str, seq: int) -> LedgerEntry | None: ...


class InMemoryLedgerStore:
    """Simple isolated ledger store, suitable for tests and short-lived jobs."""

    def __init__(self) -> None:
        self._entries: dict[str, list[LedgerEntry]] = {}

    def append(self, entry: LedgerEntry) -> LedgerEntry:
        return self.append_many([entry])[0]

    def append_many(self, entries: list[LedgerEntry]) -> list[LedgerEntry]:
        if not entries:
            return []
        run_id = entries[0].run_id
        if any(entry.run_id != run_id for entry in entries):
            raise ValueError("all ledger entries must belong to one run")
        stored = self._entries.setdefault(run_id, [])
        first_seq = len(stored) + 1
        assigned = [
            entry.model_copy(update={"seq": first_seq + index})
            for index, entry in enumerate(entries)
        ]
        stored.extend(assigned)
        return assigned

    def list_for_run(self, run_id: str) -> list[LedgerEntry]:
        return list(self._entries.get(run_id, []))

    def get(self, run_id: str, seq: int) -> LedgerEntry | None:
        entries = self._entries.get(run_id, [])
        return entries[seq - 1] if 0 < seq <= len(entries) else None
