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

## `glassbox verify <package>`

Checks manifest hashes, rebuilds the environment info, reruns `training.py`, compares metrics and predictions, and reports the tier achieved with a diff.

## Dataset identity

Datasets are identified by hashes, never filenames. A changed dataset becomes a new `dataset_version`; `glassbox profile-diff v1 v2` shows what changed.
