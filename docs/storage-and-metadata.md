# Storage and Metadata

## Principle

Large data lives in Parquet on disk or S3. The metadata database stores only metadata and URIs, never datasets.

## Local layout

```text
~/.glassbox/
  datasets/<dataset_hash>/data.parquet, schema.json, profile.json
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
| dataset_versions | id, dataset_id, dataset_hash, schema_hash, source_sha256, rows, columns, size_bytes, storage_uri |
| dataset_columns | version_id, name, dtype, role, confidence, stats_json |
| analysis_runs | id, version_id, planner_version, status, started_at, finished_at |
| analysis_results | run_id, analyzer, mode, status, failure_reason, result_uri |
| ledger_entries | id, run_id, stage, subject, decision, reasons_json, confidence, overridden_by |
| experiments | id (EXP-YYYY-NNNNN), version_id, task, split_json, config_json, code_version, seed, status |
| experiment_runs | experiment_id, model, rung, params_json, metrics_json, train_seconds, peak_rss_mb |
| artifacts | id, experiment_id, uri, manifest_sha256, tier |
| jobs | id, kind, state, progress, heartbeat_at, failure_reason, attempts |

SQLAlchemy 2 + Alembic on SQLite first; PostgreSQL later through the same models ([ADR-0004](adr/0004-sqlite-first-metadata.md)).

## Storage interfaces

`DatasetStorage` and `ArtifactStorage` with `Local*` and `S3*` implementations, selected by configuration.

## Caching

Profiles and analyses are content-addressed by `dataset_hash + analyzer_version + config`, so re-runs are free.
