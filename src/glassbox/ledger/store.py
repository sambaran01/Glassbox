"""Ledger persistence protocol and in-memory implementation."""

from typing import Protocol

from glassbox.ledger.models import LedgerEntry


class LedgerStore(Protocol):
    """Append-only store for decision entries."""

    def append(self, entry: LedgerEntry) -> LedgerEntry: ...

    def list_for_run(self, run_id: str) -> list[LedgerEntry]: ...

    def get(self, run_id: str, seq: int) -> LedgerEntry | None: ...


class InMemoryLedgerStore:
    """Simple isolated ledger store, suitable for tests and short-lived jobs."""

    def __init__(self) -> None:
        self._entries: dict[str, list[LedgerEntry]] = {}

    def append(self, entry: LedgerEntry) -> LedgerEntry:
        entries = self._entries.setdefault(entry.run_id, [])
        if entry.seq != len(entries) + 1:
            raise ValueError("ledger sequence must increment per run")
        entries.append(entry)
        return entry

    def list_for_run(self, run_id: str) -> list[LedgerEntry]:
        return list(self._entries.get(run_id, []))

    def get(self, run_id: str, seq: int) -> LedgerEntry | None:
        entries = self._entries.get(run_id, [])
        return entries[seq - 1] if 0 < seq <= len(entries) else None
