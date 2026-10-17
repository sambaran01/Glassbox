# ADR-0015: Shared PostgreSQL metadata backend

- Status: Accepted
- Date: 2026-10-17

## Context

The durable job queue already uses PostgreSQL in the service deployment, while
projects, registered datasets, selected plan heads, approvals, leakage
decisions, Decision Ledger rows, and experiment metadata were opened through a
SQLite-only store. This split made the service's durable workflow dependent on
two metadata authorities and left correction transactions outside PostgreSQL.
The local workflow must still work without a service dependency.

## Decision

Use one shared SQLAlchemy metadata-store implementation for SQLite and
PostgreSQL. Select PostgreSQL explicitly through the existing job backend and
database URL settings; keep SQLite as the default for local use. A configured
database failure must be surfaced and must not fall back to another store.
Apply the existing Alembic migrations to the configured database. Use
PostgreSQL row/advisory locks where write serialization is required, while
SQLite uses its existing serialized write transactions.

Do not move existing SQLite user rows automatically. Provide an explicit
dry-run-first import command. The import reads SQLite without write access,
validates source schema and empty local queue state, compares canonical row
identities, and copies rows in one PostgreSQL transaction. It preserves the
source database, rejects conflicting keys, and supports identical retries.

## Consequences

The service can use PostgreSQL as the authority for jobs and project/decision
metadata without duplicating domain logic. SQLite tests and no-service local
workflows remain supported. Deployments must explicitly configure PostgreSQL
and, where needed, explicitly import existing SQLite metadata. PostgreSQL
integration evidence uses isolated test schemas; it does not imply a live
production migration. Database row migration remains an operator-controlled
step.
