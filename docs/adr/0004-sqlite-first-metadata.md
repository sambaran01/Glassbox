# ADR-0004: SQLite first, PostgreSQL later

- Status: Accepted
- Date: 2026-10-08

## Context

Metadata must be persisted, but local development should need no services.

## Decision

Use SQLAlchemy 2 + Alembic on SQLite behind a `MetadataStore` interface. Move to PostgreSQL in the service layer using the same models. Datasets never live in the database.

## Alternatives considered

- PostgreSQL from day one: extra RAM and setup cost during early development.

## Consequences

Zero-service local setup; some SQL dialect care to keep migrations portable.
