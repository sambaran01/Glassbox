# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: failure-lab.spec.ts >> experiment Failure Lab presents a verified report and queues bounded analysis
- Location: e2e\failure-lab.spec.ts:222:1

# Error details

```
Error: expect(locator).toBeVisible() failed

Locator: getByText('427', { exact: true })
Expected: visible
Timeout: 5000ms
Error: element(s) not found

Call log:
  - Expect "toBeVisible" getByText('427', { exact: true }) with timeout 5000ms
  - waiting for getByText('427', { exact: true })

```

```yaml
- link "Skip to content":
  - /url: "#main-content"
- complementary "Workspace navigation":
  - link "Glassbox workspace overview":
    - /url: /workspace
    - img "Glassbox"
    - strong: GLASSBOX
    - text: See the Data. Understand the Decisions.
  - link "New Project":
    - /url: /projects
  - text: WORKSPACE
  - navigation "Main navigation":
    - link "Datasets":
      - /url: /datasets
    - link "Experiments":
      - /url: /experiments
    - link "Model Registry":
      - /url: /models
    - link "Reports":
      - /url: /reports
  - text: EXECUTION
  - navigation "Execution navigation":
    - link "Jobs":
      - /url: /jobs
    - link "Predictions":
      - /url: /predictions
  - link "Settings":
    - /url: /settings
  - link "Documentation":
    - /url: /documentation
  - strong: Transparent ML
  - text: for real data. Local service M6 · service preview Uicons by
  - link "Flaticon":
    - /url: https://www.flaticon.com/uicons
  - text: ·
  - link "About Glassbox":
    - /url: /welcome
- banner:
  - button "Collapse sidebar"
  - navigation "Breadcrumb":
    - list:
      - listitem:
        - link "Workspace":
          - /url: /workspace
      - listitem:
        - link "Experiments":
          - /url: /experiments
      - listitem: EXP-2026-0…
  - button "Search datasets, experiments, and jobs": Search records…
  - button "Switch to light mode" [pressed]
- main:
  - text: EXPERIMENT WORKSPACE
  - heading "EXP-2026-00001" [level=1]
  - paragraph: synthetic-acceptance.parquet · Binary Classification · seed 42
  - link "Open dataset & EDA":
    - /url: /datasets/4444444444444444444444444444444444444444444444444444444444444444
  - link "All experiments":
    - /url: /experiments
  - strong: Dataset registered
  - text: Oct 20, 2026, 3:30 PM
  - strong: Experiment record
  - text: Oct 20, 2026, 3:30 PM · Succeeded
  - strong: Training execution
  - link "aaaaaaaaaaaa…":
    - /url: /jobs/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
  - text: · Succeeded · Oct 20, 2026, 3:30 PM
  - paragraph: This view shows durable dataset, experiment, and training job records. The queue stores the latest progress snapshot, not a complete historical event log; stages without persisted events are not reconstructed here.
  - tablist:
    - tab "Overview"
    - tab "Data & EDA"
    - tab "Decisions"
    - tab "Features"
    - tab "Training"
    - tab "Evaluation"
    - tab "Diagnostics"
    - tab "Failure Lab" [selected]
    - tab "Artifacts"
    - tab "History"
  - tabpanel "Failure Lab":
    - region "Choose evidence and bounded controls":
      - text: VERIFIED PREDICTIONS
      - heading "Choose evidence and bounded controls" [level=2]
      - paragraph: Analysis uses the recorded validation predictions. It does not retrain the model or modify its package.
      - text: Training evidence
      - combobox "Training evidence":
        - option "aaaaaaaaaaaa… · 10/20/2026, 3:30:00 PM" [selected]
      - status:
        - strong: Server eligibility policy glassbox.failure-feature-eligibility/1
        - text: 2 feature(s) approved for cohort search; 5 plan feature(s) withheld by plan exclusions and server safety rules. Browser exclusions can only narrow eligibility.
      - group:
        - text: Eligible feature selection 2 selected · maximum 30
        - checkbox "first" [checked]
        - text: first
        - checkbox "second" [checked]
        - text: second
      - text: Minimum cohort rows
      - spinbutton "Minimum cohort rows": "30"
      - text: Maximum findings
      - spinbutton "Maximum findings": "20"
      - text: High-confidence threshold
      - spinbutton "High-confidence threshold": "0.9"
      - checkbox "Evaluate bounded two-feature intersections (maximum 100)"
      - text: Evaluate bounded two-feature intersections (maximum 100)
      - button "Analyze verified predictions"
    - text: SUCCEEDED Analysis uses the bounded worker; intermediate progress is not fabricated.
    - strong: Observed errors, not causes
    - paragraph: Cohorts describe measured associations in this held-out validation sample. They do not show that a feature caused an error. The validation partition may have informed approved threshold selection or early stopping; it is not the final test lockbox.
    - region "Failure overview":
      - text: HELD-OUT PERFORMANCE
      - heading "Failure overview" [level=2]
      - text: binary classification Held-out rows
      - strong: "96"
      - text: Accuracy
      - strong: 92.7%
      - text: Observed error rate
      - strong: 7.3%
      - text: Observed errors
      - strong: "7"
      - text: False positives
      - strong: "4"
      - text: False negatives
      - strong: "3"
      - heading "Confusion and class performance" [level=3]
      - table "Rows are actual labels; columns are predicted labels.":
        - caption: Rows are actual labels; columns are predicted labels.
        - rowgroup:
          - row "Actual ↓ / Predicted → no yes":
            - columnheader "Actual ↓ / Predicted →"
            - columnheader "no"
            - columnheader "yes"
        - rowgroup:
          - row "no 46 4":
            - rowheader "no"
            - cell "46"
            - cell "4"
          - row "yes 3 43":
            - rowheader "yes"
            - cell "3"
            - cell "43"
      - table:
        - rowgroup:
          - row "Class Support Precision Recall F1 Errors":
            - columnheader "Class"
            - columnheader "Support"
            - columnheader "Precision"
            - columnheader "Recall"
            - columnheader "F1"
            - columnheader "Errors"
        - rowgroup:
          - row "no 50 93.9% 92.0% 92.9% 4":
            - rowheader "no"
            - cell "50"
            - cell "93.9%"
            - cell "92.0%"
            - cell "92.9%"
            - cell "4"
          - row "yes 46 91.5% 93.5% 92.5% 3":
            - rowheader "yes"
            - cell "46"
            - cell "91.5%"
            - cell "93.5%"
            - cell "92.5%"
            - cell "3"
      - heading "Confidence and calibration" [level=3]
      - text: High-confidence errors
      - strong: "0"
      - text: High-confidence threshold
      - strong: 90.0%
      - text: Brier score
      - strong: "0.0644"
      - text: Expected calibration error
      - strong: "0.0601"
      - text: Mean true-class probability
      - strong: "0.8442"
      - table "Fixed equal-width top-label confidence bins; descriptive on this validation sample.":
        - caption: Fixed equal-width top-label confidence bins; descriptive on this validation sample.
        - rowgroup:
          - row "Confidence range Rows Mean confidence Accuracy":
            - columnheader "Confidence range"
            - columnheader "Rows"
            - columnheader "Mean confidence"
            - columnheader "Accuracy"
        - rowgroup:
          - row "0.0%–10.0% 0 — —":
            - cell "0.0%–10.0%"
            - cell "0"
            - cell "—"
            - cell "—"
          - row "10.0%–20.0% 0 — —":
            - cell "10.0%–20.0%"
            - cell "0"
            - cell "—"
            - cell "—"
          - row "20.0%–30.0% 0 — —":
            - cell "20.0%–30.0%"
            - cell "0"
            - cell "—"
            - cell "—"
          - row "30.0%–40.0% 0 — —":
            - cell "30.0%–40.0%"
            - cell "0"
            - cell "—"
            - cell "—"
          - row "40.0%–50.0% 0 — —":
            - cell "40.0%–50.0%"
            - cell "0"
            - cell "—"
            - cell "—"
          - row "50.0%–60.0% 7 55.1% 85.7%":
            - cell "50.0%–60.0%"
            - cell "7"
            - cell "55.1%"
            - cell "85.7%"
          - row "60.0%–70.0% 11 65.6% 63.6%":
            - cell "60.0%–70.0%"
            - cell "11"
            - cell "65.6%"
            - cell "63.6%"
          - row "70.0%–80.0% 8 76.5% 87.5%":
            - cell "70.0%–80.0%"
            - cell "8"
            - cell "76.5%"
            - cell "87.5%"
          - row "80.0%–90.0% 16 86.2% 93.8%":
            - cell "80.0%–90.0%"
            - cell "16"
            - cell "86.2%"
            - cell "93.8%"
          - row "90.0%–100.0% 54 97.5% 100.0%":
            - cell "90.0%–100.0%"
            - cell "54"
            - cell "97.5%"
            - cell "100.0%"
      - paragraph: Calibration and confidence summarize verified probabilities; they do not establish that probabilities are calibrated in future data.
    - region "Cohort explorer":
      - text: RANKED PATTERNS
      - heading "Cohort explorer" [level=2]
      - text: Observed associations
      - paragraph: Intervals and Holm-adjusted tests are shown where supported. Small or exploratory cohorts are labeled; ranking is not a causal or repair recommendation.
      - table:
        - rowgroup:
          - row "Observed pattern Metric Support Cohort Complement Difference · 95% interval Evidence status":
            - columnheader "Observed pattern"
            - columnheader "Metric"
            - columnheader "Support"
            - columnheader "Cohort"
            - columnheader "Complement"
            - columnheader "Difference · 95% interval"
            - columnheader "Evidence status"
        - rowgroup:
          - 'row "first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no first in [0.728097, 2.5997]; true class is \"no\": Observed class recall 0.3333 for 3 true-class rows versus 0.9574 in the complement. This is an observed association, not a causal claim. class recall 3 · 3.1% 33.3% 95.7% 0.624 · [0.154, 0.898] insufficient support exploratory association"':
            - 'cell "first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no first in [0.728097, 2.5997]; true class is \"no\": Observed class recall 0.3333 for 3 true-class rows versus 0.9574 in the complement. This is an observed association, not a causal claim."':
              - button "first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no" [pressed]
              - text: "first in [0.728097, 2.5997]; true class is \"no\": Observed class recall 0.3333 for 3 true-class rows versus 0.9574 in the complement. This is an observed association, not a causal claim."
            - cell "class recall"
            - cell "3 · 3.1%"
            - cell "33.3%"
            - cell "95.7%"
            - cell "0.624 · [0.154, 0.898]"
            - cell "insufficient support exploratory association"
          - 'row "second ∈ [-3.0397413452523465, -0.9217717516517153) AND actual_class = yes second in [-3.03974, -0.921772); true class is \"yes\": Observed class recall 0.5000 for 2 true-class rows versus 0.9545 in the complement. This is an observed association, not a causal claim. class recall 2 · 2.1% 50.0% 95.5% 0.455 · [0.035, 0.861] insufficient support exploratory association"':
            - 'cell "second ∈ [-3.0397413452523465, -0.9217717516517153) AND actual_class = yes second in [-3.03974, -0.921772); true class is \"yes\": Observed class recall 0.5000 for 2 true-class rows versus 0.9545 in the complement. This is an observed association, not a causal claim."':
              - button "second ∈ [-3.0397413452523465, -0.9217717516517153) AND actual_class = yes"
              - text: "second in [-3.03974, -0.921772); true class is \"yes\": Observed class recall 0.5000 for 2 true-class rows versus 0.9545 in the complement. This is an observed association, not a causal claim."
            - cell "class recall"
            - cell "2 · 2.1%"
            - cell "50.0%"
            - cell "95.5%"
            - cell "0.455 · [0.035, 0.861]"
            - cell "insufficient support exploratory association"
          - 'row "first ∈ [-0.8933903019526453, -0.3362211792590843) AND actual_class = yes first in [-0.89339, -0.336221); true class is \"yes\": Observed class recall 0.7143 for 7 true-class rows versus 0.9744 in the complement. This is an observed association, not a causal claim. class recall 7 · 7.3% 71.4% 97.4% 0.260 · [0.031, 0.616] insufficient support exploratory association"':
            - 'cell "first ∈ [-0.8933903019526453, -0.3362211792590843) AND actual_class = yes first in [-0.89339, -0.336221); true class is \"yes\": Observed class recall 0.7143 for 7 true-class rows versus 0.9744 in the complement. This is an observed association, not a causal claim."':
              - button "first ∈ [-0.8933903019526453, -0.3362211792590843) AND actual_class = yes"
              - text: "first in [-0.89339, -0.336221); true class is \"yes\": Observed class recall 0.7143 for 7 true-class rows versus 0.9744 in the complement. This is an observed association, not a causal claim."
            - cell "class recall"
            - cell "7 · 7.3%"
            - cell "71.4%"
            - cell "97.4%"
            - cell "0.260 · [0.031, 0.616]"
            - cell "insufficient support exploratory association"
          - 'row "first ∈ [0.3102230404668386, 0.7280966649203116) AND actual_class = no first in [0.310223, 0.728097); true class is \"no\": Observed class recall 0.7500 for 4 true-class rows versus 0.9348 in the complement. This is an observed association, not a causal claim. class recall 4 · 4.2% 75.0% 93.5% 0.185 · [-0.047, 0.636] insufficient support exploratory association"':
            - 'cell "first ∈ [0.3102230404668386, 0.7280966649203116) AND actual_class = no first in [0.310223, 0.728097); true class is \"no\": Observed class recall 0.7500 for 4 true-class rows versus 0.9348 in the complement. This is an observed association, not a causal claim."':
              - button "first ∈ [0.3102230404668386, 0.7280966649203116) AND actual_class = no"
              - text: "first in [0.310223, 0.728097); true class is \"no\": Observed class recall 0.7500 for 4 true-class rows versus 0.9348 in the complement. This is an observed association, not a causal claim."
            - cell "class recall"
            - cell "4 · 4.2%"
            - cell "75.0%"
            - cell "93.5%"
            - cell "0.185 · [-0.047, 0.636]"
            - cell "insufficient support exploratory association"
          - 'row "second ∈ [-0.9217717516517153, -0.36048414224745656) AND actual_class = no second in [-0.921772, -0.360484); true class is \"no\": Observed class recall 0.8462 for 13 true-class rows versus 0.9459 in the complement. This is an observed association, not a causal claim. class recall 13 · 13.5% 84.6% 94.6% 0.100 · [-0.066, 0.371] exploratory low expected count exploratory association"':
            - 'cell "second ∈ [-0.9217717516517153, -0.36048414224745656) AND actual_class = no second in [-0.921772, -0.360484); true class is \"no\": Observed class recall 0.8462 for 13 true-class rows versus 0.9459 in the complement. This is an observed association, not a causal claim."':
              - button "second ∈ [-0.9217717516517153, -0.36048414224745656) AND actual_class = no"
              - text: "second in [-0.921772, -0.360484); true class is \"no\": Observed class recall 0.8462 for 13 true-class rows versus 0.9459 in the complement. This is an observed association, not a causal claim."
            - cell "class recall"
            - cell "13 · 13.5%"
            - cell "84.6%"
            - cell "94.6%"
            - cell "0.100 · [-0.066, 0.371]"
            - cell "exploratory low expected count exploratory association"
    - region "Failure inspector":
      - text: VERIFIED ROW REFERENCES
      - heading "Failure inspector" [level=2]
      - text: No raw feature values copied
      - paragraph: These are references to verified held-out rows. Feature values are not copied into the report; open the authorized source dataset to inspect the row.
      - paragraph:
        - text: "Selected pattern:"
        - strong: first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no
      - table:
        - rowgroup:
          - row "Evaluation row Source row Actual Predicted Confidence Absolute error Why included":
            - columnheader "Evaluation row"
            - columnheader "Source row"
            - columnheader "Actual"
            - columnheader "Predicted"
            - columnheader "Confidence"
            - columnheader "Absolute error"
            - columnheader "Why included"
        - rowgroup:
          - row "37 153 no yes 77.4% — high confidence misclassification":
            - cell "37":
              - code: "37"
            - cell "153":
              - code: "153"
            - cell "no"
            - cell "yes"
            - cell "77.4%"
            - cell "—"
            - cell "high confidence misclassification"
          - row "76 358 no yes 58.0% — high confidence misclassification":
            - cell "76":
              - code: "76"
            - cell "358":
              - code: "358"
            - cell "no"
            - cell "yes"
            - cell "58.0%"
            - cell "—"
            - cell "high confidence misclassification"
    - region "Provenance and verification":
      - text: EVIDENCE BINDING
      - heading "Provenance and verification" [level=2]
      - text: Verified Experiment
      - code: EXP-2026-00001
      - text: Fitted estimator
      - code: sklearn.linear_model._logistic.LogisticRegression
      - text: Approved candidate
      - code: logistic
      - text: Task
      - code: binary classification
      - text: Evaluation partition
      - code: validation
      - text: Training mode
      - code: IN_MEMORY
      - text: Dataset SHA-256
      - code: 00cb1230277d5b3aaa07cacf0d293aabd229e7bad8d042cd7195e6492b620e99
      - text: Schema SHA-256
      - code: dba7b1095ecc242c6e73e206b8f32e1f2e371e8fe347ea78d0559ac711f0249d
      - text: Approved plan SHA-256
      - code: 8b3239d9124d5f7233c53e74270fbf928e4850ed363252f6d392eb92dfc04dfe
      - text: Model SHA-256
      - code: ca6bc6f4a731d4daf04fe080b65c559ddcacbaa2ccc893ed2f51efbabd208a60
      - text: Generated source SHA-256
      - code: b44acf9ae77d08508f64e47ad1a10014679ff97dfdef275575db6ab693616d21
      - text: Split assignment SHA-256
      - code: be6f93d8c4a6b5568210efaaf3cbecf8fb42fd720ce0ddb13eda3e5f4a447732
      - text: Prediction SHA-256
      - code: d58f7818c990677c124677b8441615c57d67835e56cdeac534ce02b94a24881f
      - text: Package manifest SHA-256
      - code: 68a69f2b1794b3573fc4fe10c10d65a9a6438ae1e5440e6fbc2e4e6bb9575161
      - text: F1-B report SHA-256
      - code: 0cce7b5856d1ef084fd25b7c2903eb19ea4d924457cd816307b41ff64ecc0c72
      - paragraph:
        - text: "Verification status:"
        - strong: Verified held-out evidence
        - text: . Engine glassbox.failure-analysis/1. Report content hash is checked by the API before it is returned.
      - group: Analysis limitations and coverage
- region "Notifications alt+T"
```

# Test source

```ts
  149 |     schema_hash: "5".repeat(64),
  150 |     name: "synthetic-acceptance.parquet",
  151 |     rows: 100,
  152 |     columns: 3,
  153 |     size_bytes: 4096,
  154 |     created_at: timestamp,
  155 |     schema: [],
  156 |     schema_status: "available",
  157 |   };
  158 |   const experiment = {
  159 |     id: experimentId,
  160 |     dataset_version_id: dataset.id,
  161 |     task: "binary_classification",
  162 |     config_hash: "6".repeat(64),
  163 |     status: "succeeded",
  164 |     seed: 42,
  165 |     created_at: timestamp,
  166 |     finished_at: timestamp,
  167 |   };
  168 | 
  169 |   await page.route("**/api/v1/**", async (route) => {
  170 |     const request = route.request();
  171 |     const url = new URL(request.url());
  172 |     const path = url.pathname;
  173 |     if (path === `/api/v1/experiments/${experimentId}`) {
  174 |       await route.fulfill(response(experiment));
  175 |     } else if (path === `/api/v1/experiments/${experimentId}/runs`) {
  176 |       await route.fulfill(response([]));
  177 |     } else if (path === `/api/v1/experiments/${experimentId}/jobs`) {
  178 |       await route.fulfill(response([trainingJob]));
  179 |     } else if (path === "/api/v1/datasets") {
  180 |       await route.fulfill(response([dataset]));
  181 |     } else if (path === `/api/v1/jobs/${trainingJobId}/result`) {
  182 |       await route.fulfill(response({ job_id: trainingJobId, status: "SUCCEEDED", operation: "training" }));
  183 |     } else if (path === `/api/v1/jobs/${trainingJobId}/artifacts`) {
  184 |       await route.fulfill(response({ job_id: trainingJobId, artifacts: [], pickle_export: null }));
  185 |     } else if (path === `/api/v1/results/training/${trainingJobId}`) {
  186 |       await route.fulfill(response({ job_id: trainingJobId, artifact: {} }));
  187 |     } else if (path === `/api/v1/experiments/${experimentId}/failure-analysis/options`) {
  188 |       await route.fulfill(response({
  189 |         schema_version: 1,
  190 |         policy_version: "glassbox.failure-feature-eligibility/1",
  191 |         experiment_id: experimentId,
  192 |         training_job_id: trainingJobId,
  193 |         package_manifest_sha256: "1".repeat(64),
  194 |         eligible_features: eligibleFeatures,
  195 |         eligible_feature_count: eligibleFeatures.length,
  196 |         excluded_feature_count: 5,
  197 |         feature_selection_limit: 30,
  198 |         supported: true,
  199 |       }));
  200 |     } else if (path === `/api/v1/experiments/${experimentId}/failure-analysis/jobs`) {
  201 |       await route.fulfill(response({ items: submittedJob ? [analysisJob] : [], total: submittedJob ? 1 : 0 }));
  202 |     } else if (path === `/api/v1/experiments/${experimentId}/failure-analysis` && request.method() === "POST") {
  203 |       submitted = request.postDataJSON() as Record<string, unknown>;
  204 |       submittedJob = true;
  205 |       await route.fulfill({
  206 |         status: 202,
  207 |         contentType: "application/json",
  208 |         body: JSON.stringify({ ...analysisJob, status: "QUEUED", report_url: `/api/v1/results/failure-analysis/${analysisJobId}` }),
  209 |       });
  210 |     } else if (path === `/api/v1/jobs/${analysisJobId}`) {
  211 |       await route.fulfill(response(analysisJob));
  212 |     } else if (path === `/api/v1/results/failure-analysis/${analysisJobId}`) {
  213 |       await route.fulfill(response({ job_id: analysisJobId, artifact: report }));
  214 |     } else {
  215 |       await route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
  216 |     }
  217 |   });
  218 | 
  219 |   return { getSubmitted: () => submitted };
  220 | }
  221 | 
  222 | test("experiment Failure Lab presents a verified report and queues bounded analysis", async ({ page }, testInfo) => {
  223 |   const browserErrors: string[] = [];
  224 |   page.on("pageerror", (error) => browserErrors.push(error.message));
  225 |   page.on("console", (message) => {
  226 |     if (message.type() === "error") browserErrors.push(message.text());
  227 |   });
  228 |   const reportPath = process.env.GLASSBOX_FAILURE_REPORT_PATH;
  229 |   const report = (reportPath ? JSON.parse(readFileSync(reportPath, "utf8")) : sampleReport) as FailureAnalysisReport;
  230 |   const api = await stubFailureLabApi(page, report);
  231 |   const expectedSourceRow = report.representative_failures[0]?.source_row_id;
  232 |   const expectedFeatures = [...new Set(
  233 |     report.cohort_findings.flatMap((finding) => finding.dimensions.map((item) => item.feature)),
  234 |   )].filter((feature) => feature !== "actual_class").sort();
  235 | 
  236 |   await page.goto(`/experiments/${experimentId}`);
  237 |   const failureLabTab = page.getByRole("tab", { name: "Failure Lab" });
  238 |   await failureLabTab.focus();
  239 |   await page.keyboard.press("Enter");
  240 |   await expect(failureLabTab).toHaveAttribute("aria-selected", "true");
  241 |   await expect(page.getByRole("button", { name: "Analyze verified predictions" })).toBeVisible();
  242 |   await page.getByRole("button", { name: "Analyze verified predictions" }).click();
  243 | 
  244 |   await expect(page.getByRole("heading", { name: "Failure overview" })).toBeVisible();
  245 |   await expect(page.getByRole("heading", { name: "Cohort explorer" })).toBeVisible();
  246 |   await expect(page.getByRole("heading", { name: "Failure inspector" })).toBeVisible();
  247 |   await expect(page.getByRole("heading", { name: "Provenance and verification" })).toBeVisible();
  248 |   if (expectedSourceRow !== undefined) {
> 249 |     await expect(page.getByText(String(expectedSourceRow), { exact: true })).toBeVisible();
      |                                                                              ^ Error: expect(locator).toBeVisible() failed
  250 |   }
  251 |   await expect(page.getByText("customerEmail", { exact: true })).toHaveCount(0);
  252 |   await expect(page.getByText(/do not show that a feature caused an error/)).toBeVisible();
  253 |   expect(api.getSubmitted()).toMatchObject({
  254 |     training_job_id: trainingJobId,
  255 |     selected_features: expectedFeatures,
  256 |     controls: { max_findings: 20, max_pairwise_intersections: 0 },
  257 |   });
  258 | 
  259 |   for (const width of [375, 768, 1280, 1536]) {
  260 |     await page.setViewportSize({ width, height: 1000 });
  261 |     await expect(page.getByRole("heading", { name: "Failure overview" })).toBeVisible();
  262 |     const layout = await page.evaluate(() => ({
  263 |       viewportWidth: window.innerWidth,
  264 |       documentWidth: document.documentElement.scrollWidth,
  265 |     }));
  266 |     expect(layout.documentWidth).toBeLessThanOrEqual(layout.viewportWidth + 1);
  267 |     await page.screenshot({
  268 |       path: testInfo.outputPath(`failure-lab-${width}.png`),
  269 |       fullPage: true,
  270 |     });
  271 |   }
  272 |   expect(browserErrors).toEqual([]);
  273 | });
  274 | 
```