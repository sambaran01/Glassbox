# Experiment package format

## Current format

Published Glassbox experiment packages use `manifest_schema_version: 1`. The
manifest maps every package-relative POSIX path, except the manifest itself, to
its SHA-256 and byte size. Verification rejects missing/changed files, unsafe
paths, symlinks, case-colliding paths, unlisted files and unsupported manifest
versions.

The package currently includes a subset selected by the model and training
configuration. Common entries include:

```text
README.md
comparison.json
config/config.json
environment.json
manifest.json
metadata/plan.json             # approved-plan runs
metadata/diagnostics.json
metrics.json
model/model.joblib             # model-dependent name/format
requirements.txt
source/training.py
source/preprocessing.py
source/evaluation.py
source/predict.py
source/diagnostics.py
```

Out-of-core, search, feature-engineering, cleaning, diagnostics, and model
families can add runtime modules, candidate programs, and state files. The
manifest is authoritative for the exact files in a particular package.

`source/training.py` is generated into the run directory, executed there by the
monitored runner, then copied from those persisted bytes into the package.
`config/config.json`, `metadata/plan.json`, metrics, runtime environment, and
artifact identities provide the associated execution evidence. Model files
are trusted executable serialization formats; only use packages from trusted
sources. Glassbox verifies package integrity before package operations.

The v1 manifest has no dedicated generator-version entry. Existing packages
must remain immutable and verifiable. Readers must treat packages without new
provenance metadata as legacy rather than rewriting them.

## Plan-aware generator migration status

The current change adds a canonical `glassbox-training-ir/1` representation
compiled from one approved plan configuration. It does **not** yet change the
package layout or generate `experiment.ipynb`. Specialized code generation,
generator metadata in a future package schema, notebook hashes, and UI access
remain pending. Their format must be versioned and additive so that v1 package
verification and raw-input prediction continue to work.

When notebook generation is implemented, the notebook should be included as a
manifest-hashed package file. It must reuse recorded plan and run evidence,
must not launch a second training fit, and must record whether it was actually
executed. Existing packages without a notebook should continue to report that
it is unavailable for that historical run.
