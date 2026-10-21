const { chromium } = require('../frontend/node_modules/playwright');
const fs = require('node:fs/promises');
const assert = require('node:assert/strict');
const baseUrl = 'http://127.0.0.1:4174';
const experimentId = 'EXP-2026-00001';
const baselineId = '768432a2403f4c289f55fbfdb5f28841';
const candidateId = 'ab9d9283f3de439284d7fade3799c81b';
const expectedReportHash = '72a672b3fb2f153ee458498d554a5c60eaaf7bda49bd3cd5c1ff080581d3e090';
const evidenceDir = './.f1d-validation-20261020/browser-f1d-acceptance-final3-20261021';
(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe' });
  const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
  const consoleErrors = [];
  const pageErrors = [];
  const failedRequests = [];
  const expectedNavigationAborts = [];
  const comparisonPosts = [];
  page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()); });
  page.on('pageerror', (error) => pageErrors.push(String(error)));
  page.on('requestfailed', (request) => { const item = { url: request.url(), failure: request.failure()?.errorText }; if (item.failure === 'net::ERR_ABORTED') expectedNavigationAborts.push(item); else failedRequests.push(item); });
  page.on('request', (request) => { if (request.method() === 'POST' && request.url().includes('/model-comparisons')) comparisonPosts.push(request.url()); });
  const getTrainingCount = async () => page.evaluate(async (id) => {
    const response = await fetch(`/api/v1/experiments/${encodeURIComponent(id)}/jobs`);
    if (!response.ok) throw new Error(`training job check returned ${response.status}`);
    const jobs = await response.json();
    return jobs.filter((job) => job.kind === 'training').length;
  }, experimentId);
  const navigation = await page.goto(`${baseUrl}/experiments/${experimentId}`, { waitUntil: 'domcontentloaded' });
  const beforeTrainingCount = await getTrainingCount();
  assert.equal(navigation.status(), 200, 'experiment page should load');
  await page.getByRole('tab', { name: 'Failure Lab' }).click();
  await page.getByRole('heading', { name: 'Compare models' }).waitFor({ state: 'visible' });
  await page.getByRole('status', { name: 'Comparison evidence preflight' }).waitFor({ state: 'visible' });
  await page.getByLabel('Baseline model').selectOption(baselineId);
  await page.getByLabel('Candidate model').selectOption(candidateId);
  await page.getByText('Evidence identities loaded').waitFor({ state: 'visible' });
  assert.notEqual(await page.getByLabel('Baseline model').inputValue(), await page.getByLabel('Candidate model').inputValue(), 'selector must keep distinct runs');
  await page.getByRole('button', { name: 'Compare verified models' }).click();
  await page.getByText(`Verified report · ${expectedReportHash}`, { exact: false }).waitFor({ state: 'visible', timeout: 30000 });
  await page.getByRole('button', { name: 'Inspect paired rows in segment 1' }).waitFor({ state: 'visible' });
  const reportVisible = await page.getByText(`Verified report · ${expectedReportHash}`, { exact: false }).isVisible();
  const segmentButton = page.getByRole('button', { name: 'Inspect paired rows in segment 1' });
  await segmentButton.click();
  await page.getByText('Paired held-out rows are filtered to the selected exploratory segment.', { exact: false }).waitFor({ state: 'visible' });
  await page.locator('.comparison-row-explorer tbody tr').first().waitFor({ state: 'visible' });
  const segmentRowsBeforeRefresh = await page.locator('.comparison-row-explorer tbody tr').count();
  assert.ok(segmentRowsBeforeRefresh > 0, 'selected segment should navigate to real paired rows');
  const segmentRowSource = await page.locator('.comparison-row-explorer tbody tr th').first().innerText();
  const screenshots = [];
  for (const width of [375, 768, 1280, 1536]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.waitForTimeout(150);
    const overflow = await page.evaluate(() => ({ innerWidth: window.innerWidth, doc: document.documentElement.scrollWidth, body: document.body.scrollWidth }));
    const screenshotPath = `${evidenceDir}/f1d-compare-${width}.png`;
    await page.screenshot({ path: screenshotPath, fullPage: true });
    screenshots.push({ width, ...overflow, screenshotPath });
  }
  await page.setViewportSize({ width: 1280, height: 1000 });
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.getByRole('tab', { name: 'Failure Lab' }).click();
  await page.getByText(`Verified report · ${expectedReportHash}`, { exact: false }).waitFor({ state: 'visible', timeout: 30000 });
  const afterTrainingCount = await getTrainingCount();
  const finalReportVisible = true;
  const output = {
    browser: await browser.version(),
    experimentId,
    baselineId,
    candidateId,
    reportHash: expectedReportHash,
    pageStatus: navigation.status(),
    reportVisible,
    refreshRestoredReport: finalReportVisible,
    comparisonPostCount: comparisonPosts.length,
    comparisonPosts,
    segmentRowsBeforeRefresh,
    firstSegmentSourceRow: segmentRowSource,
    trainingJobsBefore: beforeTrainingCount,
    trainingJobsAfter: afterTrainingCount,
    noRetraining: beforeTrainingCount === afterTrainingCount,
    screenshots,
    consoleErrors,
    pageErrors,
    failedRequests,
    expectedNavigationAbortCount: expectedNavigationAborts.length,
  };
  await fs.writeFile(`${evidenceDir}/browser-results.json`, JSON.stringify(output, null, 2));
  console.log(JSON.stringify(output));
  await browser.close();
  assert.equal(comparisonPosts.length, 1, 'browser should submit exactly one comparison request');
  assert.equal(afterTrainingCount, beforeTrainingCount, 'report navigation must not trigger training');
  assert.equal(consoleErrors.length, 0, 'browser console should have no errors');
  assert.equal(pageErrors.length, 0, 'page should have no uncaught errors');
  assert.equal(failedRequests.length, 0, 'no unexpected requests should fail');
  for (const result of screenshots) assert.ok(result.doc <= result.innerWidth && result.body <= result.innerWidth, `horizontal overflow at ${result.width}px: ${JSON.stringify(result)}`);
})().catch((error) => { console.error(error?.stack || String(error)); process.exitCode = 1; });






