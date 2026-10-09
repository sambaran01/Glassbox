# Storage and Metadata

## Principle

Large data lives in Parquet on disk or S3. The metadata database stores only metadata and URIs, never datasets.

## Local layout

```text
~/.glassbox/
  datasets/<dataset_hash>/data.parquet, schema.json, metadata.json
  analyses/<dataset_hash>/profile_<profiler_hash>_<config_hash>.json
  samples/<dataset_hash>/<seed>_<fraction>.parquet
  analyses/<dataset_hash>/<analyzer>_<version>.json
  experiments/EXP-2026-00042/...
  tmp/
  glassbox.db
```

Override the root with `GLASSBOX_HOME`.

## Tables

| Table | Key columns |
|---|---|
| datasets | id, name, created_at |
| dataset_versions | id, dataset_id, dataset_hash (unique), schema_hash, source_sha256, rows, columns, size_bytes, storage_uri, created_at, parent_version_id (nullable self-FK), derivation_json |
| runs | id, kind, nullable dataset_version_id, status, started_at, finished_at, code_version |
| ledger_entries | id, run_id, seq, stage, subject, decision, reasons_json, evidence_json, confidence, alternatives_json, overridable, overrides_seq, actor, reason_for_override, timestamp |
| experiments | id (`EXP-YYYY-NNNNN`), run_id, dataset_version_id, task, config_json, config_hash, status, seed, code_version, created_at, finished_at |
| experiment_runs | id, experiment_id, model, rung, params_json, metrics_json, train_seconds, peak_rss_mb, status, failure_reason, created_at |
| ingest_sources | source_sha256, options_hash, dataset_hash, created_at |

The SQLite store lives at `GLASSBOX_HOME/glassbox.db`. It owns its SQLAlchemy
engine and applies the package's Alembic migrations on open. Foreign keys,
WAL mode and a 30-second busy timeout are configured on each connection.
Dataset versions are idempotent by `dataset_hash`; only the hash is used as a
dataset storage directory name. A run references a version optionally, and
ledger sequences are unique within a run.

`ingest_sources` is an idempotent source/options index for fast re-ingest. Its
composite key is the streamed source SHA-256 and a hash of footer mode, effective
null-token settings, lenient mode, and ingest implementation version. The
indexed `dataset_hash` is data only; source filenames never contribute to a
storage path. A cache hit is accepted only if all three registered dataset
files still exist.

`glassbox derive` registers an immutable child version. Its
`parent_version_id` points to the parent version and `derivation_json` stores
the normalized typed filter, projection, drop names and expanded glob patterns.
Repeating the same normalized spec for the same parent returns the prior
version; storage paths continue to use only content hashes.

The `runs` table is the minimal run abstraction used for ingestion now; profiler
and experiment-specific tables will be added with their milestones.

Experiment IDs are allocated as a per-year increasing sequence inside a
`BEGIN IMMEDIATE` transaction. Each experiment run stores validation and (once
available) test metrics in its JSON payload; model selection consumes only the
validation portion. Experiment decision history reuses the generic
`ledger_entries` rows associated with the experiment's `run_id`.

SQLAlchemy 2 + Alembic on SQLite first; PostgreSQL later through the same models ([ADR-0004](adr/0004-sqlite-first-metadata.md)).

## Storage interfaces

`DatasetStorage` and `ArtifactStorage` with `Local*` and `S3*` implementations, selected by configuration.

## Caching

The profiler cache contains profile statistics only and is content-addressed by
the dataset hash, profiler version and serialized `ProfilerConfig` hash. Column
classification and ledger decisions are recalculated for every new run. Cache
directories and filenames are built only from validated hashes.

EDA `AnalysisResult` JSON files are stored under
`GLASSBOX_HOME/analyses/<dataset_hash>/` with analyzer name/version and the
first 20 hex characters of the config hash in the filename. The complete hash
is validated as the cache identity; directory traversal is rejected. Cache
hits skip analyzer engine calls, while planner and ledger work runs each time.
