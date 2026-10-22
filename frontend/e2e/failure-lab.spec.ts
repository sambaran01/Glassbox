import { readFileSync } from "node:fs";
import { test, expect, type Page } from "@playwright/test";
import type { FailureAnalysisReport } from "../src/lib/api";

const experimentId = "EXP-2026-00001";
const trainingJobId = "a".repeat(32);
const analysisJobId = "b".repeat(32);
const timestamp = "2026-10-20T10:00:00Z";

const sampleReport = {
  schema_version: 1,
  evidence_identity: {
    package_manifest_sha256: "1".repeat(64),
    evaluation_manifest_sha256: "2".repeat(64),
    prediction_sha256: "3".repeat(64),
    dataset_fingerprint: "4".repeat(64),
    schema_fingerprint: "5".repeat(64),
    approved_plan_identity: "6".repeat(64),
    approved_plan_sha256: "7".repeat(64),
    model_sha256: "8".repeat(64),
    generated_source_sha256: "9".repeat(64),
    split_identity: "a".repeat(64),
    split_assignments_sha256: "b".repeat(64),
    experiment_id: experimentId,
    model_name: "logistic",
    estimator_class: "LogisticRegression",
    task: "binary_classification",
    training_mode: "IN_MEMORY",
    evaluation_partition: "validation",
  },
  analysis_config: {
    min_cohort_rows: 2,
    max_findings: 5,
    max_features: 1,
    max_pairwise_intersections: 0,
    confidence_threshold: 0.9,
    excluded_features: ["customerEmail"],
  },
  task: "binary_classification",
  global_metrics: {
    evidence_kind: "verified_descriptive",
    evaluation_rows: 2,
    correct_predictions: 1,
    errors: 1,
    accuracy: 0.5,
    error_rate: 0.5,
    binary_positive_class: "yes",
    false_positives: 0,
    false_negatives: 1,
    confusion_matrix: {
      label_order: ["no", "yes"],
      actual_rows_predicted_columns: [[1, 0], [1, 0]],
    },
  },
  class_analysis: [
    { label: "no", support: 1, predicted_count: 2, true_positive: 1, errors: 0, precision: 0.5, recall: 1, f1: 0.67 },
    { label: "yes", support: 1, predicted_count: 0, true_positive: 0, errors: 1, precision: null, recall: 0, f1: null },
  ],
  regression_analysis: null,
  confidence_analysis: {
    status: "available",
    reason: null,
    predicted_confidence_correct: { mean: 0.8 },
    predicted_confidence_incorrect: { mean: 0.95 },
    true_class_probability_mean: 0.525,
    high_confidence_threshold: 0.9,
    high_confidence_error_count: 1,
    high_confidence_error_rate: 1,
    brier_score: 0.1,
    brier_positive_class: "yes",
    expected_calibration_error: 0.1,
    calibration_bins: [
      { lower: 0.9, upper: 1, rows: 1, mean_confidence: 0.95, accuracy: 0 },
    ],
  },
  cohort_findings: [
    {
      finding_id: "c".repeat(64),
    dimensions: [{ feature: "signal", kind: "numeric_range", lower: 40, upper: 80, upper_inclusive: true }],
      metric: "error_rate",
      cohort_rows: 2,
      evaluation_fraction: 1,
      performance: 0.5,
      complement_rows: 0,
      complement_performance: 0,
      overall_baseline: 0.5,
      absolute_difference: 0.5,
      relative_difference: 1,
      performance_interval_95: [0.1, 0.9],
      complement_interval_95: [0, 0],
      difference_interval_95: [0.1, 0.9],
      minimum_support_met: true,
      p_value: 0.5,
      adjusted_p_value: null,
      statistical_status: "exploratory",
      evidence_kind: "exploratory_association",
      description: "Observed error rate is 50.0% for 2 held-out rows.",
      representative_evaluation_row_ids: ["d".repeat(64)],
    },
  ],
  representative_failures: [
    {
      evaluation_row_id: "d".repeat(64),
      source_row_id: 314,
      evaluation_position: 0,
      actual: "yes",
      predicted: "no",
      reason: "high_confidence_error",
      confidence: 0.95,
      absolute_error: null,
      cohort_finding_id: "c".repeat(64),
    },
  ],
  limitations: ["Cohort findings are descriptive and do not establish causation."],
  provenance: { engine_version: "glassbox.failure-analysis/1" },
  report_hash: "e".repeat(64),
};

function response(body: unknown) {
  return { status: 200, contentType: "application/json", body: JSON.stringify(body) };
}

async function stubFailureLabApi(page: Page, report: FailureAnalysisReport) {
  const eligibleFeatures = [...new Set(
    report.cohort_findings.flatMap((finding) => finding.dimensions.map((item) => item.feature)),
  )].filter((feature) => feature !== "actual_class" && feature !== "target_value").sort();
  let submitted: Record<string, unknown> | null = null;
  let submittedJob = false;
  const trainingJob = {
    id: trainingJobId,
    kind: "training",
    status: "SUCCEEDED",
    created_at: timestamp,
    updated_at: timestamp,
    attempts: 1,
    progress: null,
    failure_reason: null,
    cancel_requested: false,
  };
  const analysisJob = {
    ...trainingJob,
    id: analysisJobId,
    kind: "failure_analysis",
    status: "SUCCEEDED",
  };
  const dataset = {
    id: "dataset-version",
    dataset_hash: "4".repeat(64),
    schema_hash: "5".repeat(64),
    name: "synthetic-acceptance.parquet",
    rows: 100,
    columns: 3,
    size_bytes: 4096,
    created_at: timestamp,
    schema: [],
    schema_status: "available",
  };
  const experiment = {
    id: experimentId,
    dataset_version_id: dataset.id,
    task: "binary_classification",
    config_hash: "6".repeat(64),
    status: "succeeded",
    seed: 42,
    created_at: timestamp,
    finished_at: timestamp,
  };

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (path === `/api/v1/experiments/${experimentId}`) {
      await route.fulfill(response(experiment));
    } else if (path === `/api/v1/experiments/${experimentId}/runs`) {
      await route.fulfill(response([]));
    } else if (path === `/api/v1/experiments/${experimentId}/jobs`) {
      await route.fulfill(response([trainingJob]));
    } else if (path === "/api/v1/model-comparison-runs") {
      await route.fulfill(response({ items: [], total: 0 }));
    } else if (path === `/api/v1/experiments/${experimentId}/improvement-advice`) {
      await route.fulfill(response({ items: [], total: 0 }));
    } else if (path === "/api/v1/datasets") {
      await route.fulfill(response([dataset]));
    } else if (path === `/api/v1/jobs/${trainingJobId}/result`) {
      await route.fulfill(response({ job_id: trainingJobId, status: "SUCCEEDED", operation: "training" }));
    } else if (path === `/api/v1/jobs/${trainingJobId}/artifacts`) {
      await route.fulfill(response({ job_id: trainingJobId, artifacts: [], pickle_export: null }));
    } else if (path === `/api/v1/results/training/${trainingJobId}`) {
      await route.fulfill(response({ job_id: trainingJobId, artifact: {} }));
    } else if (path === `/api/v1/experiments/${experimentId}/failure-analysis/options`) {
      await route.fulfill(response({
        schema_version: 1,
        policy_version: "glassbox.failure-feature-eligibility/1",
        experiment_id: experimentId,
        training_job_id: trainingJobId,
        package_manifest_sha256: "1".repeat(64),
        eligible_features: eligibleFeatures,
        eligible_feature_count: eligibleFeatures.length,
        excluded_feature_count: 5,
        feature_selection_limit: 30,
        supported: true,
      }));
    } else if (path === `/api/v1/experiments/${experimentId}/failure-analysis/jobs`) {
      await route.fulfill(response({ items: submittedJob ? [analysisJob] : [], total: submittedJob ? 1 : 0 }));
    } else if (path === `/api/v1/experiments/${experimentId}/failure-analysis` && request.method() === "POST") {
      submitted = request.postDataJSON() as Record<string, unknown>;
      submittedJob = true;
      await route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify({ ...analysisJob, status: "QUEUED", report_url: `/api/v1/results/failure-analysis/${analysisJobId}` }),
      });
    } else if (path === `/api/v1/jobs/${analysisJobId}`) {
      await route.fulfill(response(analysisJob));
    } else if (path === `/api/v1/jobs/${analysisJobId}/events`) {
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: `event: snapshot\ndata: ${JSON.stringify({ schema_version: 1, job: analysisJob, progress: null })}\n\n`,
      });
    } else if (path === `/api/v1/results/failure-analysis/${analysisJobId}`) {
      await route.fulfill(response({ job_id: analysisJobId, artifact: report }));
    } else {
      await route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
    }
  });

  return { getSubmitted: () => submitted };
}

test("experiment Failure Lab presents a verified report and queues bounded analysis", async ({ page }, testInfo) => {
  const browserErrors: string[] = [];
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") browserErrors.push(`${message.text()} ${JSON.stringify(message.location())}`);
  });
  page.on("response", (response) => {
    if (response.status() >= 400) browserErrors.push(`HTTP ${response.status()} ${response.url()}`);
  });
  const reportPath = process.env.GLASSBOX_FAILURE_REPORT_PATH;
  const report = (reportPath ? JSON.parse(readFileSync(reportPath, "utf8")) : sampleReport) as FailureAnalysisReport;
  const api = await stubFailureLabApi(page, report);
  const linkedExamples = (findingIndex: number) => {
    const finding = report.cohort_findings[findingIndex];
    if (!finding) return [];
    const rowIds = new Set(finding.representative_evaluation_row_ids);
    return report.representative_failures.filter((example) => rowIds.has(example.evaluation_row_id));
  };
  const expectedFeatures = [...new Set(
    report.cohort_findings.flatMap((finding) => finding.dimensions.map((item) => item.feature)),
  )].filter((feature) => feature !== "actual_class" && feature !== "target_value").sort();

  await page.goto(`/experiments/${experimentId}`);
  const failureLabTab = page.getByRole("tab", { name: "Failure Lab" });
  await failureLabTab.focus();
  await page.keyboard.press("Enter");
  await expect(failureLabTab).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("button", { name: "Analyze verified predictions" })).toBeVisible();
  await page.getByRole("button", { name: "Analyze verified predictions" }).click();

  await expect(page.getByRole("heading", { name: "Failure overview" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Cohort explorer" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Failure inspector" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Provenance and verification" })).toBeVisible();
  const inspector = page.getByRole("region", { name: "Failure inspector" });
  const expectLinkedRows = async (findingIndex: number) => {
    const rows = await inspector.getByRole("row").evaluateAll((items) =>
      items.map((row) => Array.from(row.cells, (cell) => cell.innerText.trim())),
    );
    const displayValue = (value: string | number | null) =>
      typeof value === "number"
        ? value.toLocaleString(undefined, { maximumFractionDigits: 4 })
        : String(value);
    for (const example of linkedExamples(findingIndex)) {
      const row = rows.find((cells) => Number(cells[0]) === example.evaluation_position);
      expect(row, `held-out row ${example.evaluation_position} should be rendered`).toBeDefined();
      if (!row) throw new Error(`held-out row ${example.evaluation_position} was not rendered`);
      expect(row[1]).toBe(String(example.source_row_id));
      expect(row[2]).toBe(displayValue(example.actual));
      expect(row[3]).toBe(displayValue(example.predicted));
    }
  };
  await expectLinkedRows(0);
  const cohortButtons = page.getByRole("region", { name: "Cohort explorer" }).getByRole("button");
  if (report.cohort_findings.length > 1) {
    await cohortButtons.nth(1).click();
    await expect(cohortButtons.nth(1)).toHaveAttribute("aria-pressed", "true");
    await expectLinkedRows(1);
  }
  await expect(page.getByText("customerEmail", { exact: true })).toHaveCount(0);
  await expect(page.getByText(/do not show that a feature caused an error/)).toBeVisible();
  expect(api.getSubmitted()).toMatchObject({
    training_job_id: trainingJobId,
    selected_features: expectedFeatures,
    controls: { max_findings: 20, max_pairwise_intersections: 0 },
  });

  for (const width of [390, 768, 1280, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.goto(`/experiments/${experimentId}`);
    const viewportLabTab = page.getByRole("tab", { name: "Failure Lab" });
    await viewportLabTab.focus();
    await page.keyboard.press("Enter");
    await expect(viewportLabTab).toHaveAttribute("aria-selected", "true");
    await page.getByRole("button", { name: "Analyze verified predictions" }).click();
    await expect(page.getByRole("heading", { name: "Failure overview" })).toBeVisible();
    const calibrationTable = page.locator(".failure-overview-grid > section:nth-child(2) .failure-table-scroll table");
    await expect(calibrationTable).toBeVisible();
    const calibrationLayout = await calibrationTable.evaluate((table) => {
      const wrapper = table.parentElement;
      return wrapper ? {
        overflow: wrapper.scrollWidth - wrapper.clientWidth,
        wrapperWidth: wrapper.clientWidth,
        tableWidth: table.getBoundingClientRect().width,
        tableLayout: getComputedStyle(table).tableLayout,
      } : { overflow: Number.POSITIVE_INFINITY, wrapperWidth: 0, tableWidth: 0, tableLayout: "missing" };
    });
    expect(calibrationLayout.overflow, `calibration table layout at ${width}px: ${JSON.stringify(calibrationLayout)}`).toBeLessThanOrEqual(1);
    const layout = await page.evaluate(() => ({
      viewportWidth: window.innerWidth,
      documentWidth: document.documentElement.scrollWidth,
      bodyWidth: document.body.scrollWidth,
      documentClientWidth: document.documentElement.clientWidth,
      controlGrids: [...document.querySelectorAll<HTMLElement>(".failure-control-grid")].map((element) => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return {
          left: Math.round(rect.left),
          right: Math.round(rect.right),
          width: Math.round(rect.width),
          scrollWidth: element.scrollWidth,
          gridTemplateColumns: style.gridTemplateColumns,
          fields: [...element.querySelectorAll<HTMLElement>(".failure-control-field")].map((field) => {
            const fieldRect = field.getBoundingClientRect();
            return {
              left: Math.round(fieldRect.left),
              right: Math.round(fieldRect.right),
              width: Math.round(fieldRect.width),
              minWidth: getComputedStyle(field).minWidth,
            };
          }),
        };
      }),
      failureLabOverflow: [...document.querySelectorAll<HTMLElement>(".failure-lab *")]
        .filter((element) => !element.closest(".failure-table-scroll"))
        .map((element) => {
          const rect = element.getBoundingClientRect();
          const style = getComputedStyle(element);
          return {
            tag: element.tagName,
            className: typeof element.className === "string" ? element.className : "",
            text: (element.innerText ?? "").slice(0, 70),
            left: Math.round(rect.left),
            right: Math.round(rect.right),
            width: Math.round(rect.width),
            clientWidth: element.clientWidth,
            scrollWidth: element.scrollWidth,
            minWidth: style.minWidth,
            whiteSpace: style.whiteSpace,
            overflowX: style.overflowX,
          };
        })
        .filter((element) => element.right > window.innerWidth + 1 || element.scrollWidth > element.clientWidth + 12)
        .slice(0, 20),
      overflow: [...document.querySelectorAll<HTMLElement>("body *")]
        .map((element) => {
          const rect = element.getBoundingClientRect();
          return {
            tag: element.tagName,
            className: typeof element.className === "string" ? element.className : "",
            left: Math.round(rect.left),
            right: Math.round(rect.right),
            clientWidth: element.clientWidth,
            scrollWidth: element.scrollWidth,
          };
        })
        .filter((element) => element.right > window.innerWidth + 1)
        .sort((left, right) => right.right - left.right)
        .slice(0, 8),
      cohortTableAncestors: (() => {
        const table = document.querySelector<HTMLElement>(".failure-cohort-table");
        const ancestors: Array<Record<string, string | number>> = [];
        let element = table;
        while (element) {
          const rect = element.getBoundingClientRect();
          const style = getComputedStyle(element);
          ancestors.push({
            tag: element.tagName,
            className: typeof element.className === "string" ? element.className : "",
            left: Math.round(rect.left),
            right: Math.round(rect.right),
            width: Math.round(rect.width),
            clientWidth: element.clientWidth,
            scrollWidth: element.scrollWidth,
            minWidth: style.minWidth,
            overflowX: style.overflowX,
            display: style.display,
            gridTemplateColumns: style.gridTemplateColumns,
          });
          element = element.parentElement;
        }
        return ancestors;
      })(),
    }));
    expect(layout.documentWidth, JSON.stringify(layout)).toBeLessThanOrEqual(layout.viewportWidth + 1);
    await page.screenshot({
      path: testInfo.outputPath(`failure-lab-${width}.png`),
      fullPage: true,
    });
  }
  expect(browserErrors).toEqual([]);
});
