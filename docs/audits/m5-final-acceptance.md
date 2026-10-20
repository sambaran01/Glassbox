# M5 final acceptance audit

**Status: Done against the original M5 exit criterion.** The fully green hosted
Ubuntu acceptance is run
[38878005806](https://github.com/sambaran01/Glassbox/actions/runs/38878005806)
on commit `27be2eeec066b70523397048cd9baf6c9efd0a1a`. Both hosted jobs passed,
including canonical T2 replay, independent third-party trainer T2, and the
corrected analyzer assertion. The reports and artifact digests are recorded
below. Earlier failed attempts are retained as historical diagnostics; they
are superseded by this final run. A local virtual environment is not counted
as an independent clean machine.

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

The correction sets job-level `GLASSBOX_MEMORY_GB=2`, `GLASSBOX_THREADS=1`,
and `GLASSBOX_TIME_MINUTES=30` in both Ubuntu jobs. It was pushed in commit
`dcc81cbc2d6ce352f50b6e263b242737cefdbdc6` and addressed the admission error:
the second canonical job completed ingestion, plan validation/approval,
generated training, package publication, and the package integrity check.

### Hosted Ubuntu run — canonical bundle created; workflow assertion failed

Run [38869003793](https://github.com/sambaran01/Glassbox/actions/runs/38869003793),
run ID `38869003793`, tested commit
`dcc81cbc2d6ce352f50b6e263b242737cefdbdc6` on `main`. The hosted runner was
Ubuntu 24.04.5 LTS with Python 3.12.15. Canonical job ID `116868396480` failed
after 1m 7s; clean-machine replay/plugin job ID `116868779832` was skipped.
The warning about `ubuntu-latest` moving to Ubuntu 26 is informational and did
not cause this failure.

The canonical job completed the public `glassbox ingest`, `plan`,
`plan-validate`, `plan-approve`, and `run` commands. Generated training
produced a logistic package with validation ROC-AUC `0.7667802105063797`,
average precision `0.7460151688989993`, and log loss `1.0935992002487183`.
The public offline verifier printed `Verification passed` for the package.
The registered dataset identity is
`208f1cf3d9d93de03198696fd3ec44a2fb5dcfe8898f901b711782e8296bea5c`; the source
CSV SHA-256 remains
`bd881fda967946156cebe41fbdbf4fe450a7b43567df589deb1b59b329619037`. The
canonical package manifest SHA-256 is
`bfc44939a927d39bca391f85315f30df141bb98d35f345c5416661d90c1a537f`.

The exact failure was in workflow reporting, after package verification:
`glassbox verify PACKAGE` writes its human-readable summary to stdout, but the
workflow redirected that text to `integrity-report.json` and then called
`json.load()` on it. The step failed with
`JSONDecodeError: Expecting value: line 1 column 1 (char 0)` (exit code 1).
The downloaded `m5-canonical-acceptance-bundle` artifact (GitHub artifact ID
`12032520718`, 646 KB) has SHA-256
`a317080a669338a928953454710f29e17eee3c2f35f443fde76f1ac4e34e49f6`, matching
the Actions digest. It contains the package and run evidence, but no successful
T2 report or plugin results because the second job was skipped. This run does
not satisfy either hosted acceptance requirement.

At that point the smallest correction was to pass `--output
"$bundle/integrity-report.json"` to `glassbox verify` and redirect the human
summary separately. That uses the existing atomic JSON-report interface and
does not alter the frozen acceptance contract or weaken verification. This
correction was pushed and verified in the later run documented below.

### Hosted Ubuntu run — plugin T2 passed; canonical prediction comparison failed

Run [38870239528](https://github.com/sambaran01/Glassbox/actions/runs/38870239528),
run ID `38870239528`, tested commit
`93432e450992136c8b31145b9b648c335ffeaf57`. The canonical job
`116872359583` succeeded in 1m 9s. The replay/plugin job `116872768303` failed
after 1m 48s; total run duration was 3m 3s. Both ran on hosted Ubuntu
24.04.5/Python 3.12.15, x86_64, with the recorded Glassbox dependencies,
including NumPy 2.5.4, pandas 3.0.6, PyArrow 26.0.0, and scikit-learn 1.9.1.

The canonical package manifest SHA-256 and T2 package identity are
`d064f7f1a84ecf7aec8f5122ee06a8cc86497105474bb99e6ab110812e22309b`. Dataset
identity is
`208f1cf3d9d93de03198696fd3ec44a2fb5dcfe8898f901b711782e8296bea5c`; source
CSV SHA-256 is
`bd881fda967946156cebe41fbdbf4fe450a7b43567df589deb1b59b329619037`. The
canonical report records generated `source/training.py` replay and all numeric
validation metric differences as `0.0`, within the frozen `1e-10` relative /
`1e-12` absolute policy. Its full validation prediction check **failed** on the
`score` column at the first batch (`rows_compared: 0`). The report did not
record the numeric score difference, so its magnitude cannot be independently
read from this artifact. Although that report says `status: passed` and
`achieved_tier: T2`, its own failed prediction check means this is not a
successful canonical T2 reproduction. The verifier incorrectly based its
overall status on metrics alone; the local correction now requires both metric
and prediction checks to pass and records the maximum numeric difference on a
mismatch. No tolerance was changed.

The independent plugin report records a genuine T2 pass for package identity
`312725695c50faecb06a5fc804dcce1ba19a2fb39656412d306839db101ea93c`. All five
checks passed; validation metric differences and maximum prediction difference
were `0.0` over 1,200 rows under the same frozen tolerance. The separately
installed `glassbox-example-plugins` 0.1.0 distribution was discovered through
both entry points, validated, included in the approved plan/package identity,
and its generated trainer produced the package. Raw-input prediction produced
6,000 rows. The plugin's offline integrity summary says `Verification passed`.
The analyzer ran as `plugin.example_numeric_summary`, produced namespaced
structured results, and declared `requires_target: false`; the reported result
contains only the four feature columns.

The replay/plugin job failed in its final reporting assertion because the
workflow redirected the human-readable plugin integrity summary to
`plugin/integrity.json` and then parsed it as JSON. The downloaded
`m5-canonical-acceptance-bundle` artifact (ID `12032806897`, 647 KB) has SHA-256
`db1aefffe729263122baaef7bf68111ecf47701ae2696f386cf15216986b6666`. The
downloaded `m5-clean-machine-results` artifact (ID `12032467958`, 886 KB) has
SHA-256 `43fe8288035104a5a0a0c6ae7b8bab48f43cc6a70848ff311125b394cf61021d`;
both local hashes match the Actions digests. The local workflow correction
uses `--output` for the plugin JSON integrity report and writes human output to
a separate summary file. This fixes the job assertion, but does not fix the
failed canonical prediction comparison. Focused verification, acceptance, and
replay tests passed (17 passed, 1 skipped); Ruff, formatting, strict mypy,
changed-document links, and `git diff --check` passed. The full local pytest run
reported 560 passed, 4 failed, and 3 skipped in 975.95 seconds. All four
failures were LightGBM tests rejected by resource admission because host
available memory (about 1.05–1.23 GB) was below the planner's approximately
1.275 GB requirement. No limits were weakened. M5 remains **In progress**.

At this historical point, `origin/main` was `93432e450992136c8b31145b9b648c335ffeaf57` and the follow-up verification and workflow-report corrections were not yet hosted. Those corrections were subsequently published in commit `27be2eeec066b70523397048cd9baf6c9efd0a1a`; the fully green run below supersedes this pending state.

## Final hosted acceptance — run 38878005806

Run [M5 clean-machine acceptance](https://github.com/sambaran01/Glassbox/actions/runs/38878005806) completed with conclusion **success** on commit `27be2eeec066b70523397048cd9baf6c9efd0a1a` (push event; run 5). It ran on 2026-10-16 using two GitHub-hosted Ubuntu 24.04.5 LTS runners, Python 3.12.15, x86_64. Canonical job [116897632576](https://github.com/sambaran01/Glassbox/actions/runs/38878005806/job/116897632576) and replay/plugin job [116898079168](https://github.com/sambaran01/Glassbox/actions/runs/38878005806/job/116898079168) both concluded success. The replay job's generated-script T2 step and the combined plugin trainer/analyzer lifecycle step passed; artifact upload also passed.

### Canonical clean-machine T2

The canonical bundle records 6,000 deterministic rows, dataset identity `208f1cf3d9d93de03198696fd3ec44a2fb5dcfe8898f901b711782e8296bea5c`, source CSV SHA-256 `bd881fda967946156cebe41fbfdbf4fe450a7b43567df589deb1b59b329619037`, and package manifest identity `3afce8026de7045cf2259b598e5a0d272aac071522dbdcaffe882df4630d8b15`. The wheel-based Glassbox install had SHA-256 `2f8f242c344df778ff2da6e81a8e4db9ad90c6156fddc60cb3f11f0a6e875fc3`; the frozen acceptance spec was included unchanged (local SHA-256 `207aa6d7090d1425fdbe6232478182740380f20be45400d4ad1c01e4f4d9844a`).

In the separate replay job workspace, the public `glassbox verify --tier T2` executed generated `source/training.py`. The report achieved T2 with status `passed`; all package integrity, required-file, metadata, metric, and prediction checks passed. All 1,200 validation rows were compared across `actual`, `predicted`, and `score`; maximum absolute prediction difference was `0.0` (and relative difference is `0.0` because every paired value matched), within the frozen `rtol=1e-10`, `atol=1e-12` policy. All nine reported metric differences were `0.0`; validation ROC-AUC was `0.7667802105063797`, average precision `0.7460151688989993`, and log loss `1.0935992002487183`. The report records the same package/environment dependency versions on both sides: joblib 1.6.0, NumPy 2.5.4, pandas 3.0.6, PyArrow 26.0.0, and scikit-learn 1.9.1, with Python 3.12.15 and one thread. Replay sampled peak process-tree RSS was 239.24 MiB; this is sampled evidence, not an OS-enforced memory limit.

### Independent trainer and analyzer

The replay job independently installed the `glassbox-example-plugins` 0.1.0 wheel (SHA-256 `b9d8ae14013e47d61ee59374a961ae063ba420cf2320872e61c2adf234b69d7e`) alongside the Glassbox wheel. Entry-point discovery returned both `example_tree` and `example_numeric_summary`. The trainer was inspected and validated; its approved plan bound plugin ID `example_tree` and distribution version `0.1.0`. Generated training ran, published a canonical package, raw-input prediction produced 6,000 rows, and package integrity passed. Plugin T2 achieved T2 with all checks passed; all eight metric differences and the maximum validation prediction difference over 1,200 rows were `0.0`, under the same frozen tolerance. Plugin package identity was `e65e14363dd998f6d71ec58a4287cbea5552f7c5485702969a6918c4f50cb944`.

The corrected analyzer assertion also passed as part of the successful plugin lifecycle step. `plugin.example_numeric_summary` returned a successful namespaced streaming result over the four feature columns; its binding declared `requires_target: false`, and the report had no target column in its result. The separate feature-only ingest JSON reported `columns: 4`, matching the corrected assertion. The plugin integrity command's JSON report was published separately from its human-readable summary and reported `passed`.

### Hosted artifacts

Authenticated GitHub artifact metadata and downloaded ZIP hashes matched:

- `m5-canonical-acceptance-bundle`, artifact ID `12035803143`, SHA-256 `23e7a73d70da3f99be234c176496a9c1f4278eab1a4e4df440529d57e5ee9013`.
- `m5-clean-machine-results`, artifact ID `12035709786`, SHA-256 `71d57040da54fa3d70f995ece662f73e6c1fb492cb3b9ae2d27edc9c3a3bb2fd`.

Both archives were downloaded and inspected. The canonical bundle contains the acceptance spec, dataset and identity evidence, wheel hashes, plan/approval, canonical package and integrity report. The replay results contain the T2 JSON report, replay environment, plugin discovery and validation, plugin plan/approval/package, raw predictions, plugin T2 and integrity reports, analyzer report and feature-only ingest evidence. The complete workflow is green; the earlier analyzer type assertion and prior score mismatch do not reproduce on this final run. The acceptance spec and tolerances were not changed.

## Verdict and limitations

| Evidence category | Result |
|---|---|
| Implemented | Versioned acceptance contract, generated training/replay, entry-point plugin lifecycle, and hosted acceptance workflow |
| Locally verified | Windows clean-environment T2 and independent example trainer/analyzer workflows |
| Clean-environment verified | Yes, with fresh non-editable environments on Windows; this is distinct from hosted evidence |
| Hosted clean-machine verified | Yes; run 38878005806 passed both Ubuntu jobs on commit `27be2eeec066b70523397048cd9baf6c9efd0a1a` |
| Canonical T2 | Passed; generated `source/training.py` executed, 1,200 validation rows compared, maximum prediction and metric differences were 0.0 |
| Third-party trainer | Passed; separately installed 0.1.0 plugin completed discovery, validation, approved generated training, packaging, raw prediction, integrity, and T2 replay |
| Analyzer smoke test | Passed; namespaced streaming output, four feature columns, no target access, corrected `columns == 4` assertion |
| M5 verdict | **Done** against the original exit criterion |

Acceptance covers the tested built-in logistic model and example decision-tree plugin configurations; it does not establish clean-machine reproducibility for every backend. LightGBM/XGBoost and search replay retain their documented evidence limitations. T2 pins the recorded package distributions and does not claim universal bitwise reproducibility. The process-tree watchdog is not an OS-enforced resource cap. Plugin distributions are trusted installed code, and pickle loading remains executable and is excluded from integrity-only verification. Earlier failed runs remain documented above as diagnostic history; the final run is the authoritative hosted acceptance result.

## H3-E10 cross-CPU replay investigation

The canonical M5 workflow later passed exact T2 replay on commit
`77740be10f4f61e53ec0c26cc42ce4ae23fd402f` in run
[`39386749569`](https://github.com/sambaran01/Glassbox/actions/runs/39386749569):
all nine metric comparisons and all 1,200 `actual`, `predicted`, and `score`
rows matched exactly. This supersedes the earlier hosted failure as the latest
run result, but controlled experiments still reproduced the numerical boundary
that caused the older failure.

The earlier run
[`39299055644`](https://github.com/sambaran01/Glassbox/actions/runs/39299055644)
had exact dataset identity, dependency versions, approved configuration,
feature schema/order, preprocessing state, split, class labels, and model
family. Its float32 score column differed by at most
`1.1920928955078125e-7` on 222 of 1,200 rows; the maximum relative difference
was `2.856955114378198e-6`. Controlled experiments forced OpenBLAS `HASWELL`
and `SANDYBRIDGE` dispatch on the same Windows host. Haswell reproduced the
canonical fitted coefficients and scores; Sandy Bridge changed fitted
LogisticRegression coefficients and probabilities at float32 precision while
class labels and metrics remained exact. Thread count did not explain the
difference. With fixed coefficients, inference across those CPU dispatch modes
varied by at most `2.22e-16` in float64 and became identical after the
artifact's float32 serialization. The earliest measured divergence is model
fitting under CPU-specific BLAS vectorization/reduction behavior, before
prediction serialization; no input, dtype, column order, preprocessing, or
feature-matrix mismatch was found. Package versions alone therefore do not
guarantee bitwise equality for this fitter across CPU instruction sets.

With explicit user approval, the local implementation adds an output-aware,
versioned T2 policy: only binary-classification `score` values use
`rtol=4e-6`, `atol=1e-12`; `actual` and `predicted` labels must compare exactly.
The bound covers the measured maximum relative drift with about 40% headroom;
meaningful score changes fail. All non-finite values fail. Metrics retain
`rtol=1e-10` and `atol=1e-12`; other prediction columns retain the existing
tier-specific policy. Package/model/source hashes, dataset/plan identity,
feature schema/order, preprocessing state, splits, labels, shapes, and
provenance remain strict. The report records the policy version and maximum
absolute and relative differences. Regression tests cover exact replay,
accepted float32 drift, rejected score/label changes, schema/shape mismatch,
non-finite values, unknown task metadata, and model artifact corruption.

The new frozen contract is
[`m5-acceptance-v2.json`](../../benchmarks/specs/m5-acceptance-v2.json);
`m5-acceptance-v1.json` remains unchanged. These source changes have not yet
been published or hosted-verified. The exact run #13 result is evidence for the
old v1 strict comparison; it does not verify the v2 contract.

### Local v2 and Windows metadata-store investigation

On Windows 11/Python 3.12.10, a fresh 6,000-row canonical package was built
through `glassbox run --plan` using a new repository-local `GLASSBOX_HOME`.
Package integrity and T2 passed against the exact registered dataset. The
report used `glassbox.t2.binary-score.v1`; all nine metric comparisons and all
1,200 `actual`, `predicted`, and `score` values were exact. This verifies the
same-environment end-to-end path, not the cross-CPU tolerance behavior or a
hosted v2 run. The report and package are preserved under the local
`.h3e10-m5-v2-local-20261020/` scratch directory.

The earlier Windows SQLite failure's original exception text was not preserved
in the available scratch logs. The code resolves SQLite to
`<GLASSBOX_HOME>/glassbox.db`; the normal user home directory has a full-control
NTFS ACL for the signed-in user but lies outside this task's writable sandbox
roots. A clean repository-local metadata home opened successfully, and the
database was left untouched. The evidence points to sandbox write confinement,
but cannot prove that was the exact cause of the earlier SQLite exception. A
separate first T2 attempt failed when Python tried to clean its default
AppData temporary directory (`PermissionError: [WinError 5]`); setting
`TEMP`, `TMP`, and `TMPDIR` to a repository-local scratch path allowed T2 to
pass. This is confirmed sandbox behavior for temporary-file cleanup, not an
SQLite failure.
