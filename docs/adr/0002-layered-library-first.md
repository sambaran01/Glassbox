# ADR-0002: Library and CLI first; API, UI and cloud later

- Status: Accepted
- Date: 2026-10-08

## Context

The first design bundled FastAPI, Redis, PostgreSQL, a React UI and AWS from day one. That consumes RAM in development and delays the core value.

## Decision

Build Layer 1 (core library + CLI) first with zero required services. Add orchestration (Layer 2) and experience (Layer 3) only after Layer 1 exit criteria are met. Dependencies flow strictly upward (see architecture.md).

## Alternatives considered

- Full platform from the start: slower, harder to test, heavier locally.

## Consequences

Faster feedback, simpler tests, cleaner interfaces; the API and UI become thin layers over the same core.
