# M5 acceptance bundle

The `m5-acceptance-v1.json` file freezes the data recipe, approved training
intent, comparison tolerances, and required evidence. `dataset.csv` is its
deterministically generated fixture; `dataset-evidence.json` records its
SHA-256. The canonical package is produced by the public `glassbox` CLI and
contains the approved plan, generated `training.py`, validation evidence, and
its own manifest.

To replay in an isolated Python 3.12 environment, install the runtime
dependencies from the included `requirements.txt` and the Glassbox wheel
included in the bundle. Install the exact distributions and versions named in
`canonical-package/requirements.txt`, then install the included Glassbox wheel
without dependencies. Set `GLASSBOX_HOME` to a new empty directory, register
the bundled CSV with `glassbox ingest`, and use the resulting dataset hash with:

```console
glassbox verify canonical-package --tier T2 --dataset DATASET_HASH --output t2-report.json
```

A passing report must request and achieve T2 and have status `passed`. T2
executes the package's generated training script. Only replay trusted or
independently reviewed artifacts; the process watchdog is not a security
sandbox. T2 compares with the verifier's fixed relative tolerance `1e-10` and
absolute tolerance `1e-12`; platform and Python differences are recorded but
are not a claim of bitwise equality. The independently installed example
plugin wheel in the bundle is optional for the built-in canonical replay; it is
used by the separate plugin lifecycle acceptance.
