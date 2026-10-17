# ADR-0016: Capture authenticated training execution provenance

- Status: Accepted
- Date: 2026-10-17

## Context

Leakage scans can prove arithmetic relationships from a registered dataset,
but the integrated workflow does not yet possess authenticated partition
membership or preprocessing fit-boundary evidence. A split seed and an approved
plan describe intent; neither proves which rows or operations the training
process actually used.

The main generated in-memory path filters invalid targets, establishes row
partitions, selects the training subset, and then fits cleaning, feature
engineering, and preprocessing stages before fitting the estimator. The
out-of-core coordinator establishes partitions and writes manifest-verified
train/validation shard collections; generated code fits from those sources and
test rows remain a separately accessed lockbox. Historical model packages do
not contain row-level assignments or fit events.

## Decision

New controlled training executions may emit a versioned execution-provenance
contract, a compact assignment file, and an ordered pipeline event stream.
Physical row identity is the zero-based ordinal in the immutable registered
Parquet file, interpreted only together with that file's dataset fingerprint.
This distinguishes duplicate-valued records and follows the canonical
registered row order across filtering and partitioning.

The compact assignment file stores one byte per physical row. It distinguishes
target-filtered rows, train rows used for fitting, train rows omitted by a
bounded training sample, validation rows, test rows, and split-omitted rows.
The separate manifest records row counts and binds the file to dataset, schema,
plan, canonical IR, split, and training run identities.

The generated executable emits pipeline events adjacent to actual fit and
transform calls. The controlled runner verifies that the generated source did
not change across execution and binds the package checksum to the durable
training-job result. The package's existing manifest verifies file integrity.
Leakage jobs may treat the evidence as verified execution only after checking
those external job references, package contents, file checksums, identities,
and event sequence.

H3-B implements compact split capture for generated in-memory and supported
out-of-core training. H3-C emits fit-boundary events for cleaning, the grouped
in-memory preprocessor, feature operations, the incremental preprocessor, and
model fitting. The coordinator validates event bindings and stores the event
manifest; the worker verifies it against the approved plan and dataset before
completing the durable job. H3-D now lets a leakage scan opt into one verified
successful training job for the selected plan and dataset. The scan worker
re-verifies the package and sends mmap-backed assignments and validated
runtime events to the existing contamination and pipeline detectors. Historical
runs and scans without a selected verified run remain unsupported for those
checks. Fresh actual-training-to-scan acceptance is still required before H3
can be called complete.

## Trust boundary

A checksum proves integrity relative to a trusted reference. It does not prove
that a producer's claim is true. The trust anchor is the Glassbox-controlled
training worker and its durable successful job record, which records the
verified package manifest identity after the monitored subprocess exits. This
is an application provenance guarantee for the trusted-local deployment; it is
not a cryptographic signature, remote attestation, or defense against a host
administrator who can rewrite both the database and package.

Approved-plan configuration without runtime events is `verified_configuration`
only. Old package metadata is `historical_metadata`. Missing or mismatched
artifacts are `unsupported` or invalid; they are never reconstructed from a
seed or retrofitted into historical packages.

## Consequences

- Package manifest v1 and historical package contents remain valid.
- Assignment storage is bounded at one byte per physical source row; access
  should remain memory-mapped in scanners.
- Runs that do not pass through the controlled runner cannot claim verified
  execution provenance.
- Historical artifacts remain unchanged and unsupported where provenance was
  not captured at execution time.
- Cross-validation fold assignments are not represented by version 1; any
  fold-specific claim remains unsupported.
- Runtime events cover the instrumented Glassbox operation boundaries, not
  independent host attestation or arbitrary third-party estimator internals.
- End-to-end detector acceptance must demonstrate the worker-produced evidence
  is consumed by the scan; schemas and artifact integrity alone are not enough.
