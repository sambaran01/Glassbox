# M5 acceptance bundle

The current `m5-acceptance-v2.json` file freezes the data recipe, approved
training intent, comparison tolerances, and required evidence. The original
`m5-acceptance-v1.json` remains unchanged as historical evidence. `dataset.csv`
is deterministically generated; `dataset-evidence.json` records its SHA-256.
The canonical package is produced by the public `glassbox` CLI and contains
the approved plan, generated `training.py`, validation evidence, and its own
manifest.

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
absolute floor `1e-12` for metrics. For binary classification, `actual` and
`predicted` labels must match exactly; only the `score` column uses the
versioned `glassbox.t2.binary-score.v1` bound (`rtol=4e-6`, `atol=1e-12`).
Other numeric prediction fields keep the tier's existing comparison. The
report records maximum absolute and relative score differences, and rejects
non-finite values. Dataset, plan, generated source, model/artifact hashes,
feature schema/order, preprocessing, splits, labels, shapes, and provenance
remain strict. The tolerance is based on measured float32 score differences
from cross-CPU LogisticRegression fitting; it is not a claim of bitwise
reproducibility. The independently installed example plugin wheel in the
bundle is optional for the built-in canonical replay; it is used by the
separate plugin lifecycle acceptance.
