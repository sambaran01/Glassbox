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
| dataset_versions | id, dataset_id, dataset_hash (unique), schema_hash, source_sha256, rows, columns, size_bytes, storage_uri, created_at |
| runs | id, kind, nullable dataset_version_id, status, started_at, finished_at, code_version |
| ledger_entries | id, run_id, seq, stage, subject, decision, reasons_json, evidence_json, confidence, alternatives_json, overridable, overrides_seq, actor, reason_for_override, timestamp |

The SQLite store lives at `GLASSBOX_HOME/glassbox.db`. It owns its SQLAlchemy
engine and applies the package's Alembic migrations on open. Foreign keys,
WAL mode and a 30-second busy timeout are configured on each connection.
Dataset versions are idempotent by `dataset_hash`; only the hash is used as a
dataset storage directory name. A run references a version optionally, and
ledger sequences are unique within a run.

The `runs` table is the minimal run abstraction used for ingestion now; profiler
and experiment-specific tables will be added with their milestones.

SQLAlchemy 2 + Alembic on SQLite first; PostgreSQL later through the same models ([ADR-0004](adr/0004-sqlite-first-metadata.md)).

## Storage interfaces

`DatasetStorage` and `ArtifactStorage` with `Local*` and `S3*` implementations, selected by configuration.

## Caching

The profiler cache contains profile statistics only and is content-addressed by
the dataset hash, profiler version and serialized `ProfilerConfig` hash. Column
classification and ledger decisions are recalculated for every new run. Cache
directories and filenames are built only from validated hashes.
