# ADR-0014: Transactional leakage review and immutable plan revisions

- Status: Accepted
- Date: 2026-10-17

## Context

L3-A publishes verified, job-scoped scan artifacts. Existing plans are YAML
files, executable identities exclude review metadata, approvals are hash-bound,
and the Decision Ledger is stored as append-only `(run_id, seq)` records. A
project has an immutable registered dataset version and mutable target, but no
current-plan pointer. Corrective actions need stable provenance and concurrent
revision protection without rewriting historical plans or packages.

## Decision

Require a successful plan-bound leakage scan for every review action. Resolve
the finding from the artifact using the completed job's manifest checksum and
its project, dataset, target, task, detector, and request identities. Store the
four review choices as versioned decision rows that reference append-only
Decision Ledger entries. Use the selected metadata store transaction for the
decision, Ledger entry, and project revision head. SQLite is used for local
workflows; PostgreSQL service deployments use the same metadata implementation
after ADR-0015. The queue remains behind `JobQueue`.

An exclusion writes a new pending plan to a unique 32-hex revision file in the
existing plans directory. The plan's executable identity becomes the project
revision head, and its review decision references the Ledger entry. The base
plan stays untouched. A staged plan file is renamed into place before the
metadata transaction commits; rollback removes files created by that attempt.
A hard crash can leave an unreferenced complete file, which an identical retry
may adopt only after exact content comparison. The existing approval command
and canonical IR compiler operate on the proposed file without a special
training path.

## Consequences

Subsequent corrections must use the current head and a new scan. This protects
against competing leakage revisions. The L3-C workspace also uses
`ProjectPlanHead` as the explicit current-plan pointer: separately generated
plans are validated and selected with an expected-current-identity
compare-and-swap before scanning. Existing projects remain unselected until a
user chooses a compatible plan; no implicit or ambiguous plan selection is
performed. Selection does not approve a plan. No split assignments or
executed-pipeline evidence are manufactured. An individually verified finding
may be reviewed while other detector coverage is unsupported or incomplete;
the scan coverage remains visible and unchanged.
