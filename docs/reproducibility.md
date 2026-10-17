# Reproducibility

## Recorded for every experiment

Random seed, Python version, package versions, OS/platform, `dataset_hash`, `schema_hash`, config, model parameters, preprocessing config, feature list, split config, code version (git commit), training mode and shard order.

## Tiers

| Tier | Guarantee | Conditions |
|---|---|---|
| T1 Exact | Identical predictions | Same environment lockfile, deterministic settings (for example LightGBM `deterministic=True`), fixed threads, same seed |
| T2 Tolerance | Metrics within a declared epsilon | Same package versions, different machine |
| T3 Approximate | Same pipeline and data; metrics may drift | Different package versions |

Multithreaded gradient boosting is not bit-identical across machines, so Glassbox never promises more than the tier it verified.

M1 verifies generated-source execution and an in-environment round trip on a
fixed dataset, seed, package set and thread count. Metrics and validation
prediction previews are compared exactly in the deterministic smoke fixture.
The public verifier preserves the tier meanings in the table. Its no-tier
default is a separate offline integrity check; integrity does not claim a
reproduction tier.

## `glassbox verify <package>`

The default command verifies the package manifest and required layout offline.
It safely parses JSON and hashes files; it never imports a model or executes
package code. Reports use schema version 1 and distinguish `passed`, `failed`,
`missing_evidence`, `unsupported`, `resource_rejected`, and `execution_error`.

Explicit `--tier T1`, `--tier T2`, or `--tier T3` requests reproduction and
requires `--dataset` to resolve to the exact registered dataset identity. The
package must contain internally consistent approved-plan evidence. The
generated `source/training.py` is executed in an owned temporary output
directory under the approved resource budget and Glassbox's process-tree
watchdog. There is no tier downgrade. Exit codes are 0 for pass, 2 for failed
checks, 3 for missing evidence, 4 for unsupported conditions, 5 for resource
rejection, and 6 for execution errors.

T2 uses the fixed comparison tolerances relative=1e-10 and absolute=1e-12 for
numeric metrics and the bounded validation prediction preview. T3 uses
relative=0.05 and absolute=1e-12; this is a compatibility threshold, not a
claim that all package-version changes are harmless. Both reports include the
metric differences and process-tree peak reported by the runner. T1 requires
same Python, platform, and recorded package versions plus full reference
predictions. Newly generated in-memory packages include a full validation
prediction reference and compare it in bounded 65,536-row batches. Packages
carrying only the historical 1,000-row preview return `missing_evidence` for
T1 rather than claiming exact prediction equivalence. Out-of-core SGD records
only its bounded sample and cannot currently claim T1.

Out-of-core single-model reproduction uses the original sibling
`out_of_core_partitions/{train,validation}` directories when the package remains
in its producing experiment directory. It verifies both shard manifests,
dataset/split identities, role identities and row-order contract before running
the generated script. If those verified sources are unavailable (for example,
the portable package was moved elsewhere), it returns `missing_evidence`; it
does not regenerate a split or fall back to in-memory training. Search replay
still needs its approved rung/source evidence. Legacy packages can pass
integrity verification, but do not receive invented approval or comparison
evidence.

T2/T3 execute the generated training script. A subprocess and resource
watchdog are not a security sandbox; use these tiers only for trusted or
independently reviewed packages. Integrity mode is safe for untrusted package
contents and does not load pickle/joblib artifacts. Reports omit registered
dataset paths and environment variables. A SHA-256 manifest detects changes
relative to that manifest; it is not a publisher signature and does not prove
package authenticity.

Experiment presets are resolved before approval. The plan binds preset schema,
canonical content hash, resolved values, and explicit CLI overrides; execution
uses that frozen plan without rereading a potentially changed preset file.
Existing EDA preset resolution is separate and unchanged.

Optional `.pkl` exports are not canonical packages and do not establish T1,
T2, or T3. `glassbox verify-pkl` checks an external JSON sidecar and hashes
pickle bytes without deserialization. A valid checksum does not make a pickle
safe: deserialization can execute code. See
[presets and pickle exports](presets-and-pickle.md).

## Dataset identity

Datasets are identified by hashes, never filenames. A changed dataset becomes a new `dataset_version`; `glassbox profile-diff v1 v2` shows what changed.

## Leakage scan provenance boundary

Experiment diagnostics record split strategy, seed, identity digest and
partition counts. The generated training program computes exact row membership,
but ordinary packages do not retain the original-row assignment vector.
Out-of-core shard manifests store selected-index digests, not the membership
mapping itself. Seeds and counts are insufficient to authenticate a past split
when source ordering, target filtering, dependencies or split fallback can
change.

Packages hash `run_info.json`, diagnostics and generated source in
`manifest.json`. That checksum establishes integrity relative to the manifest,
not publisher authenticity. Experiment metadata does not yet pin the package
manifest digest or bind an authenticated runtime event stream to a project and
scan. Approved settings therefore do not prove the transformations that ran.
Integrated leakage scans keep historical partition contamination and pipeline
execution checks unsupported until exact assignments and an independent
run-to-artifact provenance anchor are available. Glassbox does not regenerate
a split during a leakage scan.

## M5 final acceptance status

The frozen fixture and Ubuntu acceptance workflow are documented in the
[M5 final acceptance audit](audits/m5-final-acceptance.md). Local Windows
wheel-build and T2 replay passed in separate non-editable Python 3.12
environments, with generated-script execution and zero validation metric and
prediction differences. The independently installed example trainer also
passed T2 locally. These are clean-environment results on one computer. The
hosted Ubuntu clean-machine workflow has not run, so M5 remains in progress and
no clean-machine reproduction is claimed.
