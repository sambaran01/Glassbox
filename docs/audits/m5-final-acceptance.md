# M5 final acceptance audit

**Status: Done against the original M5 exit criterion.** Hosted Ubuntu run
[38873459401](https://github.com/sambaran01/Glassbox/actions/runs/38873459401)
passed canonical clean-machine T2 and the independent third-party trainer's
public lifecycle and T2 replay. The replay/plugin job concluded failure in a
supplementary analyzer assertion whose expected ingest JSON type was wrong;
the analyzer result itself was successful. A one-line correction is local and
unhosted. A local virtual
environment is not counted as an independent clean machine.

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

The pushed `origin/main` is
`93432e450992136c8b31145b9b648c335ffeaf57`. The verifier-status, mismatch
diagnostic, and plugin JSON-report corrections are local and unpushed. After
those changes are reviewed and published with user authorization, rerun the
workflow and inspect the evidence with:

```bash
gh run list --repo sambaran01/Glassbox --workflow m5-acceptance.yml --branch main --limit 10
gh run view RUN_ID --repo sambaran01/Glassbox --json databaseId,headSha,status,conclusion,jobs,url
gh run download RUN_ID --repo sambaran01/Glassbox --name m5-clean-machine-results --dir m5-clean-machine-results
```

If no run exists, trigger the workflow with
`gh workflow run m5-acceptance.yml --repo sambaran01/Glassbox --ref main`, then
inspect that run and its uploaded evidence. M5 cannot close until a real
hosted run passes and its reports are reviewed.

## Latest hosted acceptance — run 38873459401

Run [M5 clean-machine acceptance](https://github.com/sambaran01/Glassbox/actions/runs/38873459401), run ID `38873459401`, tested commit `e9d6b856f82f328234fe1946fea47bf8d71bf730`. The hosted runner was Ubuntu 24.04.5, Python 3.12.15, x86_64. Canonical job `116882804537` completed successfully. Replay/plugin job `116883207774` completed with failure in the final supplementary analyzer assertion; the canonical replay and third-party trainer acceptance steps completed successfully.

### Canonical clean-machine T2

The dataset identity is `208f1cf3d9d93de03198696fd3ec44a2fb5dcfe8898f901b711782e8296bea5c`; source CSV SHA-256 is `bd881fda967946156cebe41fbfdbf4fe450a7b43567df589deb1b59b329619037`. The canonical package identity (SHA-256 of manifest) is `401e367a65336c46ec457fce78d6f22f63b01324c4ad505f749e1e6adaeacea7`. Glassbox wheel SHA-256 is `c58842c199fd7a5ac5b51e5fdf433e22e4f44eabc2ae637038077d0fac140871`.

`glassbox verify --tier T2` executed generated `source/training.py` in the separate replay workspace and achieved T2. All 1,200 validation rows compared across `actual`, `predicted`, and `score`. Maximum absolute prediction difference was `0.0`; since all paired values were equal, maximum relative difference was also `0.0` (including equal zero pairs). The unchanged policy was relative tolerance `1e-10` and absolute tolerance `1e-12`. All nine validation metric comparisons passed with absolute difference `0.0`; validation ROC-AUC was `0.7667802105063797`, average precision `0.7460151688989993`, and log loss `1.0935992002487183`. The report records `status: passed`, `achieved_tier: T2`.

The previous run `38870239528` recorded a score mismatch but did not preserve its replay prediction vector or numeric difference, so that historical discrepancy cannot be assigned conclusively to preprocessing, model coefficients, numerical precision, or serialization. The latest run has no discrepancy to classify. Across independently generated canonical packages, recorded preprocessing summaries match while top logistic coefficient diagnostics vary by up to approximately `5.96e-8`; optimizer/numeric variation is plausible for the earlier mismatch, but is not proven. No tolerance was changed.

### Third-party trainer and analyzer

The separately installed `glassbox-example-plugins==0.1.0` distribution was discovered through entry points. Trainer `example_tree` was inspected and validated, bound into the approved plan, executed via generated `training.py`, and published as a canonical package. Raw-input prediction produced 6,000 rows. Offline integrity JSON passed. Plugin T2 achieved T2 with all checks passed; all eight validation metric differences and all 1,200 prediction differences were `0.0` (`rtol=1e-10`, `atol=1e-12`). Plugin package identity is `da2e7a7b3213b44a6367475292d953ade2b813fb087f89aca4068632a6b52780`.

The corrected plugin integrity JSON output worked: `plugin/integrity.json` contains a passed structured report while human-readable output is stored separately. The supplementary analyzer ran as `plugin.example_numeric_summary`, returned namespaced results for the four feature columns, and declared `requires_target: false`. The job failed because its final assertion expected `analyzer-ingest.json["columns"]` to be a list of feature names; the public ingest report returns the integer column count `4`. The smallest fix is to assert `d["columns"] == 4`; this workflow-only correction is local and unpushed.

### Hosted artifacts

- `m5-canonical-acceptance-bundle`, artifact ID `12034171742`, SHA-256 `059a5c34fbe25315d13184825a7934b3871f33eee2a658bb59f25578acfeb3ef`.
- `m5-clean-machine-results`, artifact ID `12034253726`, SHA-256 `d904e25b91a082a1b3c15e3bbed3fcc160e6d86e8b62d89c8a33c7516a128085`.
- Replay/plugin job `116883207774` logs were downloaded and inspected; the failure occurred after canonical and plugin T2 had passed, at the supplementary analyzer assertion.

The frozen acceptance specification `benchmarks/specs/m5-acceptance-v1.json` was not modified. M5's original clean-machine T2 and independent trainer exit criteria are satisfied. The overall hosted workflow remains red solely because the supplementary analyzer assertion uses the wrong ingest-report type; this does not hide or invalidate the successful analyzer output or trainer acceptance evidence.

## Verdict and limitations

| Evidence category | Result |
|---|---|
| Implemented | Versioned acceptance contract, deterministic generator, separate-runner Ubuntu workflow, portable package metadata fix, verifier status aggregation and prediction mismatch diagnostics |
| Locally verified | Windows clean-environment generated package, T2 comparisons, and separately installed trainer/analyzer public workflows |
| Clean-environment verified | Yes, on two fresh non-editable environments on the same Windows 11 machine |
| Hosted workflow | Run 38873459401: canonical bundle job passed; replay/plugin job completed with a supplementary analyzer assertion failure after canonical T2 and plugin acceptance checks passed |
| Clean-machine verified | Yes; hosted Ubuntu T2 executed generated `source/training.py` and compared all 1,200 rows |
| Third-party trainer | Separate 0.1.0 distribution completed approved generated training, package publication, raw-input prediction, integrity, and T2 replay |
| M5 verdict | **Done** against the original exit criterion |

The demonstrated models are the built-in in-memory logistic trainer and the
separately installed example tree plugin; this does not establish clean-machine
support for every backend. The prior run 38870239528 had a score mismatch but
did not preserve replay predictions or a numeric difference. The latest run
has exact prediction equality. Across independently generated canonical
packages, preprocessing summaries match while top logistic coefficients vary
by up to approximately `5.96e-8`; numeric optimizer variation is plausible for
the prior mismatch but is not proven. The latest plugin integrity JSON output
passed. Its overall job failed only because the supplemental analyzer assertion
expected ingest `columns` to be a list, while the public ingest report returns
the integer count `4`. The analyzer output itself passed with four namespaced
feature results and no target access. The one-line correction is local and
unhosted. Native LightGBM/XGBoost behavior and search replay evidence retain
their existing limitations. T2 pins the package distributions recorded by the
canonical artifact; it permits platform/Python differences and does not claim
bitwise identity. The process-tree watchdog is not an OS-enforced resource
limit. Pickle loading remains executable and is never part of integrity-only
verification. The workflow is not fully green until the analyzer assertion
correction is pushed and rerun, but the original M5 T2 and trainer-plugin exit
criteria are satisfied.
