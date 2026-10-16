# M5 final acceptance audit

**Status: In progress.** Local clean-environment replay and independently
installed example plugin passed. The hosted workflow ran and failed on
`ad1dfa89ccb97c5ed0faf32bc0308ecab2c357ac`; the failure is a workflow resource
configuration defect before canonical package creation. The browser-authenticated
Actions page and uploaded artifact were inspected. No hosted T2 or hosted
plugin acceptance is claimed. A local virtual environment is not counted as an
independent clean machine.

## Frozen acceptance contract

The versioned contract is
[`m5-acceptance-v1.json`](../../benchmarks/specs/m5-acceptance-v1.json). The
fixture generator is [`m5_acceptance_dataset.py`](../../benchmarks/m5_acceptance_dataset.py);
it uses Python `random.Random(512)` and emits exactly 6,000 rows in ascending
`row_id` order. There are three nullable numeric predictors (`signal_a`,
`signal_b`, `signal_c`), one boolean (`member_flag`), and a binary `target`.
The specified missing rates are 8% for `signal_a`, 12% for `signal_b`, and 0%
for `signal_c`. The target is sampled from the frozen logistic rule in the
specification; it is not a perfect-separation fixture.

The public Glassbox split is stratified, seed 512, 60/20/20: 3,600 train,
1,200 validation, and 1,200 test rows. Test labels are not used for model or
threshold selection. The registered dataset fingerprint is
`208f1cf3d9d93de03198696fd3ec44a2fb5dcfe8898f901b711782e8296bea5c`, schema
fingerprint `8a6cb2ca495ff0fcdd2ba1abe515618032dd56a4df6dedf51d02138bb303b657`,
and source CSV SHA-256
`bd881fda967946156cebe41fbdbf4fe450a7b43567df589deb1b59b329619037`.

The contract selects Glassbox's `logistic` model, one thread, 2 GiB approved
memory, 30-minute wall-time budget, seed 512, and validation ROC-AUC ranking.
Its approved configuration records `C=1`, `lbfgs`, and `max_iter=2000`; the
comparison also includes the normal dummy baseline. Preprocessing is fit on
training rows only: median imputation, standard scaling, Glassbox boolean
handling, and missing indicators for `signal_a` and `signal_b`. T2 uses the
existing verifier tolerances: relative `1e-10`, absolute `1e-12`. The
contract does not assert bitwise reproducibility.

## Local clean-environment reproduction

The Glassbox wheel was built from source commit
`a23203862995c3c265c17dac459df4dcb765def2` and installed non-editably into a
new Python 3.12.10 virtual environment outside the repository `.venv`. The
canonical package was produced through `glassbox ingest`, `glassbox plan`,
`glassbox plan-validate`, `glassbox plan-approve`, and `glassbox run --plan`.
The approved training plan identity is
`3d21e3c4df74b85dfb60af267ed10f60b3970d55366b13b8edb18ded4889e966`, and its
approval identity is
`c6c6720e31c757fd767bc6cb017a447d7c114e7955abdf77c9205923d0f5aa06`.

The canonical validation metrics were ROC-AUC `0.7667802105063797`, average
precision `0.7460151688989993`, and log loss `1.0935992002487183`. The
canonical manifest SHA-256 is
`3eef8a93827e2238401a38554bf8f846bc5c4ce20b6e3730b14816d922e68044`; the
Glassbox wheel SHA-256 is
`accf75826d9fbafd40cb3e578c49249611dad4220be4585fd82e6376580e31b4`.
The portable local evidence bundle was archived outside Git as
`m5-acceptance-bundle.zip` (SHA-256
`b98519034406734513d53e3dc7ef61a1c7185da150ad472085dc907c0d867a3a`). It
contains the canonical package, dataset, specification, install requirements,
verification report, and separate plugin package/evidence.

The bundle was copied to an independent workspace outside the repository and
registered under a separate `GLASSBOX_HOME` in a second fresh, non-editable
virtual environment on the same Windows computer. `glassbox verify --tier T2`
executed the packaged `source/training.py`; dataset identity, package
integrity, approval/configuration, validation metrics, and validation
predictions passed. Maximum absolute metric difference was `0.0`; maximum
absolute validation prediction difference was `0.0`. The verifier reported
T2 `passed` / achieved tier `T2`, with 3.63 seconds replay time and 174.98 MiB
sampled process-tree RSS. These are observed local clean-environment results,
not independent clean-machine evidence and not a hard memory guarantee.

The local recorded dependency versions were joblib 1.6.0, NumPy 2.5.4, pandas
3.0.6, PyArrow 26.0.0, and scikit-learn 1.9.1. Python was 3.12.10 on Windows
11 (10.0.26300). `metadata/dataset.json` was checked to contain no local
`storage_uri`; the complete local evidence bundle was also scanned for the
acceptance temporary-root path. Its canonical package remains in a temporary
directory outside Git; no generated dataset, package, or model was committed.

## Independent trainer and analyzer plugin

The separate `glassbox-example-plugins` 0.1.0 wheel
(SHA-256 `346b85cae5b66716a0db9d2b4d4dc96965301e6ed0a6a72b7fb8357970c65328`)
was installed through pip into the fresh replay environment. Metadata-only
discovery listed `example_tree` and `example_numeric_summary`; inspect and
validate passed for both. The `example_tree` plan was validated and approved,
its generated `training.py` ran, its package passed manifest verification,
and raw-input prediction returned 6,000 rows. The package binds plugin id
`example_tree`, distribution `glassbox-example-plugins`, distribution and
implementation version `0.1.0`, and API version 1. Its manifest SHA-256 is
`b66eafee9437d953cca76b24a96bfb8efd14073d7ff1f563f5fa5f7512992cd4`.

The plugin package also passed T2: status `passed`, achieved tier `T2`,
maximum metric and validation-prediction absolute differences both `0.0`.
The measured replay was 3.49 seconds and 186.55 MiB sampled process-tree RSS.
The analyzer smoke test used a separately registered feature-only CSV with no
target column. EDA returned the namespaced
`plugin.example_numeric_summary` result and the output schema contained no
target field. This verifies the public analyzer path with target data absent;
it does not establish that arbitrary third-party analyzers are safe.

## Failure checks and local verification

Focused coverage passed for package/model and generated-script corruption,
missing required package files, explicit T2 requests that cannot downgrade to
integrity-only mode, changed approved plugin distribution versions, and
deterministic acceptance data generation. The full suite also exercises T1,
T3 package-version differences, and T2 resource-admission rejection in
`tests/integration/test_training_mode_cli.py`. The full local suite passed **561
tests**, with **3 skipped** and **2 warnings**, in 1,050.24 seconds. Ruff check
and format passed. Strict mypy passed for
[`package.py`](../../src/glassbox/artifacts/package.py) and the configured core
and engine modules. The workflow YAML parsed locally. A final documentation
link scan is recorded with the closure commit.

This phase does not claim that every proposed environmental, admission, or
execution failure in the broader acceptance checklist was induced on a hosted
machine. Existing tests and the successful local public flows are the available
evidence; the hosted job will produce the independent runner logs and reports.

## Ubuntu clean-machine workflow

Workflow: [`.github/workflows/m5-acceptance.yml`](../../.github/workflows/m5-acceptance.yml).
The canonical-bundle job builds and trains on an Ubuntu hosted runner. A
separate `clean-machine-reproduction` job runs on another hosted runner,
without checking out the repository, downloads the bundle, recreates the
registered dataset, and performs the T2 verifier check. It also installs the
independent plugin wheels, exercises the trainer package and analyzer, asserts
their identities/results, and uploads reports and environment logs.

### Hosted Ubuntu run — failed before training

Workflow: [M5 clean-machine acceptance](https://github.com/sambaran01/Glassbox/actions/runs/38756308330).
Run ID `38756308330`, pushed commit
`ad1dfa89ccb97c5ed0faf32bc0308ecab2c357ac`, triggered 2026-10-15 at 20:29
Asia/Calcutta. Job `116495558471` (Build canonical acceptance bundle) failed;
job `116496055926` (T2 replay and independent plugin acceptance) was skipped.
The run lasted 58 seconds. The runner used `ubuntu-latest`; the captured step
environment reported Python 3.12.15. The wheel build and dependency install
completed, but the public workflow stopped during initial `glassbox ingest`.

The exact error was `Glassbox admission failed: resource admission rejected 4
threads: host reports 2 logical CPUs` (exit code 1). The workflow later supplied
`--threads 1` to `glassbox plan`, but `ingest` uses the environment-backed
`Settings.threads` and has no `--threads` option. With `GLASSBOX_THREADS`
unset, it used the default 4 and was rejected by normal admission. This was a
workflow configuration error; no resource limit was weakened and training did
not execute.

The uploaded artifact `m5-canonical-acceptance-bundle` (GitHub artifact ID
`11983970990`, 176 KB) has digest
`sha256:0cf21463dcffcd34fedee9e73de4368cef014300cbb0dfdb9c0a0f2af6b21f5c`;
the downloaded ZIP hash matched. Its contents were only `dataset.csv`,
`dataset-evidence.json`, and an empty `ingest.json`. The fixture has exactly
6,000 rows, seed 512, and source CSV SHA-256
`bd881fda967946156cebe41fbdbf4fe450a7b43567df589deb1b59b329619037`. No
registered Glassbox dataset identity, canonical package/hash, T2 report,
metric comparison, prediction comparison, or plugin artifacts were produced.

The local workflow correction sets job-level `GLASSBOX_MEMORY_GB=2`,
`GLASSBOX_THREADS=1`, and `GLASSBOX_TIME_MINUTES=30` in both Ubuntu jobs so
coordinator admission for ingest, replay, and analyzer work uses the approved
limits. A focused regression test asserts these settings. This fix still needs
to be pushed and exercised by a new hosted run; it does not change the frozen
acceptance specification or establish acceptance.

The repository's fetched `origin/main` is currently
`aeee2a927d0e066e8d6c210e02e550037e75ccaf`; the workflow correction is local
until its commit is published. After authorized publication, inspect the new
run with:

```bash
gh run list --repo sambaran01/Glassbox --workflow m5-acceptance.yml --branch main --limit 10
gh run view RUN_ID --repo sambaran01/Glassbox --json databaseId,headSha,status,conclusion,jobs,url
gh run download RUN_ID --repo sambaran01/Glassbox --name m5-clean-machine-results --dir m5-clean-machine-results
```

If no run exists, trigger the workflow with
`gh workflow run m5-acceptance.yml --repo sambaran01/Glassbox --ref main`, then
inspect that run and its uploaded evidence. M5 cannot close until a real
hosted run passes and its reports are reviewed.

## Verdict and limitations

| Evidence category | Result |
|---|---|
| Implemented | Versioned acceptance contract, deterministic generator, separate-runner Ubuntu workflow, portable package metadata fix; local job-resource fix prepared |
| Locally verified | Windows clean-environment generated package, T2 comparisons, and separately installed trainer/analyzer public workflows |
| Clean-environment verified | Yes, on two fresh non-editable environments on the same Windows 11 machine |
| Hosted workflow | Failed during initial ingest before training; corrected workflow has not been run |
| Clean-machine verified | No; no successful hosted T2 report exists |
| Third-party trainer | Locally verified from its separate wheel; hosted job was skipped |
| M5 verdict | **In progress** |

The demonstrated model is the built-in in-memory logistic trainer on this
fixture; this does not establish clean-machine support for every backend.
Cross-platform numerical behavior remains unverified until the Ubuntu run.
Native LightGBM/XGBoost behavior and search replay evidence retain their
existing limitations. T2 pins the package distributions recorded by the
canonical artifact; it permits platform/Python differences and does not claim
bitwise identity. The process-tree watchdog is not an OS-enforced resource
limit. Pickle loading remains executable and is never part of integrity-only
verification. M5 remains open for the hosted clean-machine T2 reproduction and
independent third-party trainer evidence.
