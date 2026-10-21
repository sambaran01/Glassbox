const { chromium } = require('../../frontend/node_modules/playwright');
const fs = require('node:fs/promises');
const assert = require('node:assert/strict');
const baseUrl = 'http://127.0.0.1:4192';
const experimentId = 'EXP-2026-00001';
const baselineId = '768432a2403f4c289f55fbfdb5f28841';
const candidateId = 'ab9d9283f3de439284d7fade3799c81b';
const idempotencyKey = 'f1d-current-browser-acceptance-20261021';
const outputDir = './.f1d-validation-20261020/cross-browser-20261021/retry-current-source-20261021';
(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe' });
  const context = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
  const page = await context.newPage();
  const consoleErrors = [];
  const pageErrors = [];
  const failedRequests = [];
  const comparisonPosts = [];
  page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()); });
  page.on('pageerror', (error) => pageErrors.push(String(error)));
  page.on('requestfailed', (request) => { if (request.failure()?.errorText !== 'net::ERR_ABORTED') failedRequests.push({ url: request.url(), error: request.failure()?.errorText }); });
  page.on('request', (request) => { if (request.method() === 'POST' && request.url().includes('/model-comparisons')) comparisonPosts.push(request.url()); });
  await page.route('**/model-comparisons', async (route) => {
    if (route.request().method() === 'POST') {
      await route.continue({ headers: { ...route.request().headers(), 'Idempotency-Key': idempotencyKey } });
    } else await route.continue();
  });
  const getTrainingCount = async () => {
    const response = await context.request.get(`${baseUrl}/api/v1/experiments/${experimentId}/jobs`);
    assert.equal(response.status(), 200);
    return (await response.json()).filter((job) => job.kind === 'training').length;
  };
  const trainingBefore = await getTrainingCount();
  const navigation = await page.goto(`${baseUrl}/experiments/${experimentId}`, { waitUntil: 'domcontentloaded' });
  assert.equal(navigation.status(), 200);
  await page.getByRole('tab', { name: 'Failure Lab' }).click();
  await page.getByRole('heading', { name: 'Compare models' }).waitFor({ state: 'visible' });
  await page.getByRole('status', { name: 'Comparison evidence preflight' }).waitFor({ state: 'visible' });
  await page.getByLabel('Baseline model').selectOption(baselineId);
  await page.getByLabel('Candidate model').selectOption(candidateId);
  await page.getByText('Evidence identities loaded').waitFor({ state: 'visible' });
  const submitResponsePromise = page.waitForResponse((response) => response.request().method() === 'POST' && response.url().includes('/model-comparisons'));
  await page.getByRole('button', { name: 'Compare verified models' }).click();
  const submitResponse = await submitResponsePromise;
  assert.equal(submitResponse.status(), 202, 'comparison should be accepted as a durable job');
  const created = await submitResponse.json();
  assert.ok(['QUEUED', 'SUCCEEDED'].includes(created.status));
  let reportResponse;
  for (let attempt = 0; attempt < 40; attempt++) {
    reportResponse = await context.request.get(`${baseUrl}/api/v1/results/model-comparison/${created.id}`);
    if (reportResponse.status() === 200) break;
    await page.waitForTimeout(250);
  }
  assert.equal(reportResponse.status(), 200);
  const resultEnvelope = await reportResponse.json();
  const report = resultEnvelope.artifact;
  const reportHash = report.report_sha256;
  assert.equal(report.compatibility.outcome, 'compatible_paired');
  assert.equal(report.compatibility.aligned_rows, 800);
  assert.equal(report.baseline.training_job_id, baselineId);
  assert.equal(report.candidate.training_job_id, candidateId);
  await page.getByText(`Verified report · ${reportHash}`, { exact: false }).waitFor({ state: 'visible', timeout: 30000 });
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.getByRole('tab', { name: 'Failure Lab' }).click();
  await page.getByText(`Verified report · ${reportHash}`, { exact: false }).waitFor({ state: 'visible', timeout: 30000 });
  await page.getByRole('button', { name: 'Inspect paired rows in segment 1' }).waitFor({ state: 'visible' });
  await page.getByRole('button', { name: 'Inspect paired rows in segment 1' }).click();
  await page.getByText('Paired held-out rows are filtered to the selected exploratory segment.', { exact: false }).waitFor({ state: 'visible' });
  const rowTable = page.locator('.comparison-row-explorer tbody tr');
  await rowTable.first().waitFor({ state: 'visible' });
  const segmentRowCount = await rowTable.count();
  const firstRow = await rowTable.first().innerText();
  assert.ok(segmentRowCount > 0, 'selected segment should show matched held-out rows');
  const screenshots = [];
  for (const width of [375, 768, 1280, 1536]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.waitForTimeout(250);
    const dimensions = await page.evaluate(() => ({ viewport: window.innerWidth, document: document.documentElement.scrollWidth, body: document.body.scrollWidth }));
    const screenshotPath = `${outputDir}/submitted-${width}.png`;
    await page.screenshot({ path: screenshotPath, fullPage: true });
    screenshots.push({ ...dimensions, screenshotPath });
  }
  const trainingAfter = await getTrainingCount();
  const output = {
    browser: browser.version(),
    pageStatus: navigation.status(),
    selectedRuns: [{ id: baselineId, experiment_id: experimentId }, { id: candidateId, experiment_id: experimentId }],
    submitStatus: submitResponse.status(),
    idempotencyKey,
    comparisonJobId: created.id,
    comparisonJobStatus: created.status,
    comparisonPosts,
    reportStatus: reportResponse.status(),
    reportHash,
    compatibility: report.compatibility,
    alignmentSha256: report.alignment_sha256,
    rowIndexSha256: report.row_index_sha256,
    segmentRows: segmentRowCount,
    firstSegmentRow: firstRow,
    trainingJobsBefore: trainingBefore,
    trainingJobsAfter: trainingAfter,
    noRetraining: trainingBefore === trainingAfter,
    screenshots,
    consoleErrors,
    pageErrors,
    failedRequests,
  };
  await fs.writeFile(`${outputDir}/submitted-browser-results.json`, JSON.stringify(output, null, 2));
  console.log(JSON.stringify(output));
  await browser.close();
  assert.equal(comparisonPosts.length, 1);
  assert.ok(['QUEUED', 'SUCCEEDED'].includes(created.status));
  assert.equal(trainingAfter, trainingBefore);
  assert.equal(consoleErrors.length, 0);
  assert.equal(pageErrors.length, 0);
  assert.equal(failedRequests.length, 0);
  for (const item of screenshots) assert.ok(item.document <= item.viewport && item.body <= item.viewport, `horizontal overflow: ${JSON.stringify(item)}`);
})().catch((error) => { console.error(error?.stack || String(error)); process.exitCode = 1; });

