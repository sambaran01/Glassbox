# ADR-0025: Evidence-backed trust history for training artifacts

- Status: Accepted
- Date: 2026-10-22

## Context

Glassbox packages are immutable and already bind model files to generated
training code, a selected plan, and execution provenance. Their validity can
change as later evidence is recorded: a newer approved plan can supersede a
historical model, while a confirmed leakage scan can show that a predictor in
the package was invalid. A display badge alone would not provide durable or
auditable evidence for those state changes.

## Decision

Persist artifact trust as append-only metadata events. Each event binds a
training job, project when known, dataset fingerprint, plan identity, package
manifest digest, status, reason, and evidence. Evidence and the canonical event
body receive SHA-256 digests. SQLite and PostgreSQL use the same versioned
metadata schema.

Statuses have these meanings:

- **Verified**: the successful worker result has a valid package manifest and
  verified execution provenance. This is an integrity/provenance statement; it
  does not assert model quality or absence of leakage.
- **Superseded**: a later plan approval selected a different plan identity in
  the same project. The earlier package remains immutable and available for
  historical inspection and analysis.
- **Invalidated**: an exact, verified leakage scan is bound to that training
  job, package, plan, dataset, schema, target, and split, and contains a
  `confirmed` finding intersecting a predictor actually included in the package.
  Sampled, suspected, mismatched, or excluded-column findings do not invalidate.
- **Unverified**: no durable trust record exists (including legacy jobs), or
  persisted trust evidence fails its content-hash checks. Corrupted trust
  history is ineligible for Failure Lab and comparison analysis.

Status is derived without rewriting historical events, with precedence
`Invalidated > Superseded > Verified`; absent history resolves to `Unverified`.
Each read verifies stored event and evidence digests. A valid `Invalidated`
status blocks Failure Lab and model-comparison use. The application adds trust
history to job history and exports it as a separate file in the downloaded ZIP;
the package files and manifest are never modified.

## Alternatives considered

- Rewrite package manifests when status changes: rejected because this would
  invalidate the original provenance and destroy historical identity.
- Treat every leakage warning as invalidation: rejected because sampled or
  suspected evidence is not a confirmed finding about a predictor used by the
  fitted package.
- Infer trust from a mutable project head or UI state: rejected because it is
  not a durable, job-bound record.

## Consequences

Legacy artifacts remain labeled Unverified and continue to rely on existing
manifest/provenance checks. If the worker completes but cannot persist a trust
event, it logs the failure and the artifact remains Unverified; no status is
fabricated. Event hashes make accidental or partial edits detectable, but are
not a signature or tamper-proof audit log against an operator who can rewrite
the metadata database. A later approved plan and a confirmed scan add history;
they never mutate an existing artifact package.
