/* global fetch, window, document */
import { log } from "node:console";
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import process from "node:process";
import { performance } from "node:perf_hooks";
import { chromium } from "@playwright/test";

const apiBase = "http://127.0.0.1:4173/api/v1";
const experimentId = process.env.GLASSBOX_LIVE_EXPERIMENT_ID;
const trainingJobId = process.env.GLASSBOX_LIVE_TRAINING_JOB_ID;
const analysisJobId = process.env.GLASSBOX_LIVE_ANALYSIS_JOB_ID;
const expectedReportHash = process.env.GLASSBOX_EXPECTED_FAILURE_REPORT_HASH;
const expectedEstimator = process.env.GLASSBOX_EXPECTED_ESTIMATOR;
const expectedTask = process.env.GLASSBOX_EXPECTED_TASK ?? "binary_classification";
const expectedFeatures = JSON.parse(process.env.GLASSBOX_EXPECTED_ELIGIBLE_FEATURES ?? '["signal"]');
const screenshots = resolve(
  process.env.GLASSBOX_SCREENSHOT_DIR ?? ".f1c-recovery-acceptance-20261020/live-api-screenshots",
);
mkdirSync(screenshots, { recursive: true });

function expectedDisplayedValue(value) {
  return typeof value === "number"
    ? value.toLocaleString(undefined, { maximumFractionDigits: 4 })
    : String(value);
}

for (const [name, value] of Object.entries({ experimentId, trainingJobId, analysisJobId, expectedReportHash, expectedEstimator })) {
  assert.ok(value, `Missing required environment variable for ${name}`);
}

async function getJson(path) {
  const start = performance.now();
  const response = await fetch(`${apiBase}${path}`);
  const elapsedMs = performance.now() - start;
  assert.equal(response.status, 200, `${path} returned ${response.status}`);
  return { body: await response.json(), elapsedMs };
}

const trainingJobsBefore = await getJson(`/experiments/${experimentId}/jobs`);
const analysisJobsBefore = await getJson(
  `/experiments/${experimentId}/failure-analysis/jobs?training_job_id=${trainingJobId}`,
);
assert.ok(trainingJobsBefore.body.some((job) => job.id === trainingJobId && job.status === "SUCCEEDED"));
assert.ok(analysisJobsBefore.body.items.some((job) => job.id === analysisJobId && job.status === "SUCCEEDED"));

const options = await getJson(
  `/experiments/${experimentId}/failure-analysis/options?training_job_id=${trainingJobId}`,
);
assert.deepEqual(options.body.eligible_features, expectedFeatures);
assert.ok(!options.body.eligible_features.includes("target"));

const reportResponse = await getJson(`/results/failure-analysis/${analysisJobId}`);
const report = reportResponse.body.artifact;
assert.equal(report.report_hash, expectedReportHash);
assert.equal(report.evidence_identity.experiment_id, experimentId);
assert.equal(report.evidence_identity.estimator_class, expectedEstimator);
assert.equal(report.task, expectedTask);
if (report.task === "multiclass_classification" && report.global_metrics.errors === 0) {
  assert.equal(report.cohort_findings.length, 0, "perfect multiclass predictions should not fabricate error cohorts");
  assert.equal(report.representative_failures.length, 0, "perfect multiclass predictions should not fabricate failures");
} else {
  assert.ok(report.cohort_findings.length > 0);
  assert.ok(report.representative_failures.length > 0);
}

const blocked = await fetch(`${apiBase}/experiments/${experimentId}/failure-analysis`, {
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify({
    training_job_id: trainingJobId,
    selected_features: ["target"],
    controls: { min_cohort_rows: 2, max_findings: 5, max_pairwise_intersections: 0 },
  }),
});
assert.equal(blocked.status, 422, "the server must reject the target as a cohort feature");
const blockedBody = await blocked.json();
assert.equal(blockedBody.error.code, "invalid_failure_analysis_controls");

const trainingJobsAfter = await getJson(`/experiments/${experimentId}/jobs`);
const analysisJobsAfter = await getJson(
  `/experiments/${experimentId}/failure-analysis/jobs?training_job_id=${trainingJobId}`,
);
assert.deepEqual(
  trainingJobsAfter.body.map((job) => job.id),
  trainingJobsBefore.body.map((job) => job.id),
  "opening the report must not retrain",
);
assert.deepEqual(
  analysisJobsAfter.body.items.map((job) => job.id),
  analysisJobsBefore.body.items.map((job) => job.id),
  "report retrieval must not enqueue another analysis",
);

const browserErrors = [];
const analysisPosts = [];
let linkedExamplesChecked = 0;
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") browserErrors.push(message.text());
  });
  page.on("response", (response) => {
    if (response.status() >= 400) browserErrors.push(`HTTP ${response.status()} ${response.url()}`);
  });
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().includes("/failure-analysis")) {
      analysisPosts.push(request.url());
    }
  });

  await page.goto(`http://127.0.0.1:4173/experiments/${experimentId}`);
  const labTab = page.getByRole("tab", { name: "Failure Lab" });
  await labTab.focus();
  await page.keyboard.press("Enter");
  await page.getByRole("heading", { name: "Failure overview" }).waitFor({ state: "visible", timeout: 20_000 });
  await page.getByRole("heading", { name: "Cohort explorer" }).waitFor({ state: "visible" });
  await page.getByRole("heading", { name: "Failure inspector" }).waitFor({ state: "visible" });
  await page.getByRole("heading", { name: "Provenance and verification" }).waitFor({ state: "visible" });
  assert.equal(await labTab.getAttribute("aria-selected"), "true");
  await page.getByText(expectedReportHash, { exact: true }).waitFor({ state: "visible" });
  await page.getByText(report.evidence_identity.estimator_class, { exact: true }).waitFor({ state: "visible" });
  if (report.task === "regression") {
    await page.getByRole("heading", { name: "Residual distribution" }).waitFor({ state: "visible" });
    for (const [label, value] of [
      ["Mean absolute error", report.global_metrics.mae],
      ["Root mean squared error", report.global_metrics.rmse],
      ["Residual bias · predicted − actual", report.global_metrics.residual_bias_predicted_minus_actual],
    ]) {
      const metric = page.locator(".failure-mini-metric").filter({ hasText: label });
      await metric.locator("strong").getByText(expectedDisplayedValue(value), { exact: true }).waitFor({ state: "visible" });
    }
  } else {
    await page.getByRole("heading", { name: "Confusion and class performance" }).waitFor({ state: "visible" });
    const expectedOrder = report.global_metrics.confusion_matrix.label_order;
    const matrix = page.locator(".failure-matrix");
    const allHeaders = await matrix.locator("thead tr th").allTextContents();
    const columnLabels = allHeaders.slice(1).map((label) => label.trim());
    const rowLabels = await matrix.locator("tbody tr th[scope='row']").allTextContents();
    assert.deepEqual(columnLabels, expectedOrder, "confusion matrix columns must preserve verified label order");
    assert.deepEqual(rowLabels.map((label) => label.trim()), expectedOrder, "confusion matrix rows must preserve verified label order");
  }
  if (report.confidence_analysis.status === "available") {
    await page.getByText("Brier score", { exact: true }).waitFor({ state: "visible" });
    await page.getByText("Expected calibration error", { exact: true }).waitFor({ state: "visible" });
  } else {
    await page.getByText(new RegExp(`Probability analysis is ${report.confidence_analysis.status}`)).waitFor({ state: "visible" });
  }

  if (report.cohort_findings.length > 0) {
    const finding = report.cohort_findings[0];
    const cohortButton = page.locator(".failure-cohort-table button").first();
    await cohortButton.click();
    assert.equal(await cohortButton.getAttribute("aria-pressed"), "true");
    const inspector = page.getByRole("region", { name: "Failure inspector" });
    const inspectorRows = await inspector.locator(".failure-table-scroll table tbody tr").evaluateAll((rows) =>
      rows.map((row) => Array.from(row.cells, (cell) => cell.innerText.trim())),
    );
    const rowIds = new Set(finding.representative_evaluation_row_ids);
    const linkedExamples = report.representative_failures.filter((item) => rowIds.has(item.evaluation_row_id));
    assert.ok(linkedExamples.length > 0, "selected cohort must have verified representative rows");
    for (const example of linkedExamples) {
      const row = inspectorRows.find((cells) => Number(cells[0]) === example.evaluation_position);
      assert.ok(row, `held-out evaluation position ${example.evaluation_position} is visible`);
      assert.equal(row[1], String(example.source_row_id));
      assert.equal(row[2], expectedDisplayedValue(example.actual));
      assert.equal(row[3], expectedDisplayedValue(example.predicted));
    }
    linkedExamplesChecked = linkedExamples.length;
  } else {
    assert.equal(await page.locator(".failure-cohort-table button").count(), 0);
    assert.equal(report.representative_failures.length, 0);
  }

  if (report.task === "multiclass_classification") {
    const expectedOrder = report.global_metrics.confusion_matrix.label_order;
    const classTable = page.locator(".failure-class-table");
    const visibleLabels = await classTable.locator("tbody tr th[scope='row']").allTextContents();
    assert.deepEqual(visibleLabels.map((label) => label.trim()), expectedOrder, "UI must preserve verified class order");
  }

  for (const width of [375, 768, 1280, 1536]) {
    await page.setViewportSize({ width, height: 1000 });
    // Load at the target viewport so the app-shell margin transition does not
    // make a transient desktop width look like persistent mobile overflow.
    await page.goto(`http://127.0.0.1:4173/experiments/${experimentId}`);
    await page.getByRole("tab", { name: "Failure Lab" }).click();
    await page.getByText(expectedReportHash, { exact: true }).waitFor({ state: "visible", timeout: 20_000 });
    const layout = await page.evaluate(() => ({
      viewport: window.innerWidth,
      document: document.documentElement.scrollWidth,
      overflow: [...document.querySelectorAll("body *")]
        .map((element) => {
          const rect = element.getBoundingClientRect();
          return {
            tag: element.tagName,
            className: typeof element.className === "string" ? element.className : "",
            left: Math.round(rect.left),
            right: Math.round(rect.right),
            width: Math.round(rect.width),
            scrollWidth: element.scrollWidth,
            clientWidth: element.clientWidth,
            text: (element.textContent ?? "").trim().slice(0, 100),
          };
        })
        .filter((item) => item.right > window.innerWidth + 1 || item.left < -1)
        .slice(0, 20),
    }));
    const path = resolve(screenshots, `failure-lab-${width}.png`);
    await page.screenshot({ path, fullPage: true });
    assert.ok(layout.document <= layout.viewport, `horizontal overflow at ${width}px: ${JSON.stringify(layout)}`);
  }

  await page.reload();
  await page.getByRole("tab", { name: "Failure Lab" }).click();
  await page.getByText(expectedReportHash, { exact: true }).waitFor({ state: "visible", timeout: 20_000 });
  assert.deepEqual(browserErrors, [], "browser console and HTTP responses must be clean");
  assert.deepEqual(analysisPosts, [], "viewing a saved report must not start a new analysis");
} finally {
  await browser.close();
}

const result = {
  experiment_id: experimentId,
  training_job_id: trainingJobId,
  analysis_job_id: analysisJobId,
  task: report.task,
  estimator_class: report.evidence_identity.estimator_class,
  report_hash: report.report_hash,
  report_rows: report.global_metrics.evaluation_rows,
  cohort_findings: report.cohort_findings.length,
  linked_examples_checked: linkedExamplesChecked,
  server_eligible_features: options.body.eligible_features,
  malicious_target_feature_status: blocked.status,
  training_jobs_unchanged: true,
  analysis_jobs_unchanged: true,
  report_get_elapsed_ms: reportResponse.elapsedMs,
  screenshot_viewports: [375, 768, 1280, 1536],
  screenshot_directory: screenshots,
  browser_errors: browserErrors,
  analysis_posts_during_navigation: analysisPosts,
};
writeFileSync(resolve(screenshots, "acceptance-result.json"), `${JSON.stringify(result, null, 2)}\n`);
log(JSON.stringify(result, null, 2));
