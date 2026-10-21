const { chromium } = require('../../frontend/node_modules/playwright');
const fs = require('node:fs/promises');
const assert = require('node:assert/strict');
const baseUrl = 'http://127.0.0.1:4182';
const baselineId = '768432a2403f4c289f55fbfdb5f28841';
const candidateId = 'ab9d9283f3de439284d7fade3799c81b';
const outputDir = './.f1d-validation-20261020/cross-browser-20261021';
(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe' });
  const context = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
  const page = await context.newPage();
  const consoleErrors = [];
  const pageErrors = [];
  const failedRequests = [];
  page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()); });
  page.on('pageerror', (error) => pageErrors.push(String(error)));
  page.on('requestfailed', (request) => { if (request.failure()?.errorText !== 'net::ERR_ABORTED') failedRequests.push({ url: request.url(), error: request.failure()?.errorText }); });
  const started = Date.now();
  const runsResponse = await context.request.get(`${baseUrl}/api/v1/model-comparison-runs?limit=100`);
  assert.equal(runsResponse.status(), 200, 'global completed-run list should be available');
  const runsJson = await runsResponse.json();
  const runs = runsJson.items ?? [];
  const baseline = runs.find((item) => item.id === baselineId);
  const candidate = runs.find((item) => item.id === candidateId);
  assert.ok(baseline && candidate, 'both real training jobs should be present in the global selector API');
  const evidenceResponses = await Promise.all([
    context.request.get(`${baseUrl}/api/v1/experiments/${baseline.experiment_id}/failure-analysis/options?training_job_id=${baseline.id}`),
    context.request.get(`${baseUrl}/api/v1/experiments/${candidate.experiment_id}/failure-analysis/options?training_job_id=${candidate.id}`),
  ]);
  assert.deepEqual(evidenceResponses.map((response) => response.status()), [200, 200], 'each selected run should resolve its evidence under its own experiment');
  const historyUrl = `${baseUrl}/api/v1/experiments/${baseline.experiment_id}/model-comparisons?baseline_training_job_id=${baseline.id}&candidate_training_job_id=${candidate.id}`;
  const historyResponse = await context.request.get(historyUrl);
  assert.equal(historyResponse.status(), 200, 'comparison history should load');
  const history = await historyResponse.json();
  const comparison = (history.items ?? []).find((item) => item.status === 'SUCCEEDED');
  assert.ok(comparison, 'a completed durable comparison job should be available');
  const reportResponse = await context.request.get(`${baseUrl}/api/v1/results/model-comparison/${comparison.id}`);
  assert.equal(reportResponse.status(), 200, 'persisted report should verify and load');
  const resultEnvelope = await reportResponse.json();
  const report = resultEnvelope.artifact;
  const apiPreflightWallMs = Date.now() - started;
  assert.ok(report?.report_sha256, 'verified report should include its digest');
  assert.equal(report.baseline.training_job_id, baseline.id);
  assert.equal(report.candidate.training_job_id, candidate.id);
  const browserFlowStarted = Date.now();
  const pageResponse = await page.goto(`${baseUrl}/experiments/${baseline.experiment_id}`, { waitUntil: 'domcontentloaded' });
  assert.equal(pageResponse.status(), 200);
  await page.getByRole('tab', { name: 'Failure Lab' }).click();
  await page.getByRole('heading', { name: 'Compare models' }).waitFor({ state: 'visible' });
  await page.getByLabel('Baseline model').selectOption(baseline.id);
  await page.getByLabel('Candidate model').selectOption(candidate.id);
  await page.getByText('Evidence identities loaded').waitFor({ state: 'visible' });
  await page.getByText(`Verified report · ${report.report_sha256}`, { exact: false }).waitFor({ state: 'visible', timeout: 30000 });
  const rowTable = page.locator('.comparison-row-explorer tbody tr');
  await rowTable.first().waitFor({ state: 'visible' });
  const rowCount = await rowTable.count();
  const firstRow = await rowTable.first().innerText();
  const screenshots = [];
  for (const width of [375, 768, 1280, 1536]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.waitForTimeout(250);
    const overflow = await page.evaluate(() => ({ viewport: window.innerWidth, document: document.documentElement.scrollWidth, body: document.body.scrollWidth }));
    const wideElements = width === 375 ? await page.evaluate(() => Array.from(document.body.querySelectorAll('*')).map((element) => {
      const rect = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return { tag: element.tagName, className: typeof element.className === 'string' ? element.className : '', id: element.id, left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width), scrollWidth: element.scrollWidth, clientWidth: element.clientWidth, overflowX: style.overflowX };
    }).filter((item) => item.right > window.innerWidth + 1 || item.scrollWidth > item.clientWidth + 1).sort((left, right) => right.right - left.right).slice(0, 30)) : undefined;
    const tableAncestors = width === 375 ? await page.evaluate(() => {
      const result = [];
      let element = document.querySelector('.comparison-row-explorer table');
      while (element) {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        result.push({ tag: element.tagName, className: typeof element.className === 'string' ? element.className : '', id: element.id, left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width), clientWidth: element.clientWidth, scrollWidth: element.scrollWidth, overflowX: style.overflowX, display: style.display, minWidth: style.minWidth, maxWidth: style.maxWidth });
        element = element.parentElement;
      }
      return result;
    }) : undefined;
    const screenshotPath = `${outputDir}/cross-run-${width}.png`;
    await page.screenshot({ path: screenshotPath, fullPage: true });
    screenshots.push({ ...overflow, screenshotPath, ...(wideElements ? { wideElements, tableAncestors } : {}) });
  }
  const output = {
    browser: browser.version(),
    globalRunsStatus: runsResponse.status(),
    globalRunCount: runs.length,
    selectedRuns: [{ id: baseline.id, experiment_id: baseline.experiment_id }, { id: candidate.id, experiment_id: candidate.experiment_id }],
    evidenceStatusByRun: evidenceResponses.map((response) => response.status()),
    historyStatus: historyResponse.status(),
    comparisonJobId: comparison.id,
    comparisonJobStatus: comparison.status,
    reportStatus: reportResponse.status(),
    reportHash: report.report_sha256,
    compatibility: report.compatibility,
    alignedRows: report.compatibility?.aligned_rows ?? null,
    rowExplorerCount: rowCount,
    firstRow,
    apiPreflightWallMs,
    browserFlowWallMs: Date.now() - browserFlowStarted,
    screenshots,
    consoleErrors,
    pageErrors,
    failedRequests,
  };
  await fs.writeFile(`${outputDir}/cross-run-browser-results.json`, JSON.stringify(output, null, 2));
  console.log(JSON.stringify(output));
  await browser.close();
  assert.equal(consoleErrors.length, 0);
  assert.equal(pageErrors.length, 0);
  assert.equal(failedRequests.length, 0);
  for (const item of screenshots) assert.ok(item.document <= item.viewport && item.body <= item.viewport, `horizontal overflow: ${JSON.stringify(item)}`);
})().catch((error) => { console.error(error?.stack || String(error)); process.exitCode = 1; });








