# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: failure-lab.spec.ts >> experiment Failure Lab presents a verified report and queues bounded analysis
- Location: e2e\failure-lab.spec.ts:228:1

# Error details

```
Error: expect(locator).toContainText(expected) failed

Locator: getByRole('region', { name: 'Failure inspector' }).getByRole('row').filter({ hasText: '66' })
Expected substring: "5.903485531897362"
Received string:    "14665.90355.5198—0.38371largest absolute error"
Timeout: 5000ms

Call log:
  - Expect "toContainText" getByRole('region', { name: 'Failure inspector' }).getByRole('row').filter({ hasText: '66' }) with timeout 5000ms
  - waiting for getByRole('region', { name: 'Failure inspector' }).getByRole('row').filter({ hasText: '66' })
    14 × locator resolved to <tr>…</tr>
       - unexpected value "14665.90355.5198—0.38371largest absolute error"

```

```yaml
- row "14 66 5.9035 5.5198 — 0.38371 largest absolute error":
  - cell "14":
    - code: "14"
  - cell "66":
    - code: "66"
  - cell "5.9035"
  - cell "5.5198"
  - cell "—"
  - cell "0.38371"
  - cell "largest absolute error"
```

# Test source

```ts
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
  212 |     } else if (path === `/api/v1/jobs/${analysisJobId}/events`) {
  213 |       await route.fulfill({
  214 |         status: 200,
  215 |         contentType: "text/event-stream",
  216 |         body: `event: snapshot\ndata: ${JSON.stringify({ schema_version: 1, job: analysisJob, progress: null })}\n\n`,
  217 |       });
  218 |     } else if (path === `/api/v1/results/failure-analysis/${analysisJobId}`) {
  219 |       await route.fulfill(response({ job_id: analysisJobId, artifact: report }));
  220 |     } else {
  221 |       await route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
  222 |     }
  223 |   });
  224 | 
  225 |   return { getSubmitted: () => submitted };
  226 | }
  227 | 
  228 | test("experiment Failure Lab presents a verified report and queues bounded analysis", async ({ page }, testInfo) => {
  229 |   const browserErrors: string[] = [];
  230 |   page.on("pageerror", (error) => browserErrors.push(error.message));
  231 |   page.on("console", (message) => {
  232 |     if (message.type() === "error") browserErrors.push(`${message.text()} ${JSON.stringify(message.location())}`);
  233 |   });
  234 |   page.on("response", (response) => {
  235 |     if (response.status() >= 400) browserErrors.push(`HTTP ${response.status()} ${response.url()}`);
  236 |   });
  237 |   const reportPath = process.env.GLASSBOX_FAILURE_REPORT_PATH;
  238 |   const report = (reportPath ? JSON.parse(readFileSync(reportPath, "utf8")) : sampleReport) as FailureAnalysisReport;
  239 |   const api = await stubFailureLabApi(page, report);
  240 |   const linkedExamples = (findingIndex: number) => {
  241 |     const finding = report.cohort_findings[findingIndex];
  242 |     if (!finding) return [];
  243 |     const rowIds = new Set(finding.representative_evaluation_row_ids);
  244 |     return report.representative_failures.filter((example) => rowIds.has(example.evaluation_row_id));
  245 |   };
  246 |   const expectedFeatures = [...new Set(
  247 |     report.cohort_findings.flatMap((finding) => finding.dimensions.map((item) => item.feature)),
  248 |   )].filter((feature) => feature !== "actual_class" && feature !== "target_value").sort();
  249 | 
  250 |   await page.goto(`/experiments/${experimentId}`);
  251 |   const failureLabTab = page.getByRole("tab", { name: "Failure Lab" });
  252 |   await failureLabTab.focus();
  253 |   await page.keyboard.press("Enter");
  254 |   await expect(failureLabTab).toHaveAttribute("aria-selected", "true");
  255 |   await expect(page.getByRole("button", { name: "Analyze verified predictions" })).toBeVisible();
  256 |   await page.getByRole("button", { name: "Analyze verified predictions" }).click();
  257 | 
  258 |   await expect(page.getByRole("heading", { name: "Failure overview" })).toBeVisible();
  259 |   await expect(page.getByRole("heading", { name: "Cohort explorer" })).toBeVisible();
  260 |   await expect(page.getByRole("heading", { name: "Failure inspector" })).toBeVisible();
  261 |   await expect(page.getByRole("heading", { name: "Provenance and verification" })).toBeVisible();
  262 |   const inspector = page.getByRole("region", { name: "Failure inspector" });
  263 |   const expectLinkedRows = async (findingIndex: number) => {
  264 |     for (const example of linkedExamples(findingIndex)) {
  265 |       const row = inspector.getByRole("row").filter({ hasText: String(example.source_row_id) });
  266 |       await expect(row).toHaveCount(1);
  267 |       await expect(row).toContainText(String(example.evaluation_position));
> 268 |       await expect(row).toContainText(String(example.actual));
      |                         ^ Error: expect(locator).toContainText(expected) failed
  269 |       await expect(row).toContainText(String(example.predicted));
  270 |     }
  271 |   };
  272 |   await expectLinkedRows(0);
  273 |   const cohortButtons = page.getByRole("region", { name: "Cohort explorer" }).getByRole("button");
  274 |   if (report.cohort_findings.length > 1) {
  275 |     await cohortButtons.nth(1).click();
  276 |     await expect(cohortButtons.nth(1)).toHaveAttribute("aria-pressed", "true");
  277 |     await expectLinkedRows(1);
  278 |   }
  279 |   await expect(page.getByText("customerEmail", { exact: true })).toHaveCount(0);
  280 |   await expect(page.getByText(/do not show that a feature caused an error/)).toBeVisible();
  281 |   expect(api.getSubmitted()).toMatchObject({
  282 |     training_job_id: trainingJobId,
  283 |     selected_features: expectedFeatures,
  284 |     controls: { max_findings: 20, max_pairwise_intersections: 0 },
  285 |   });
  286 | 
  287 |   for (const width of [375, 768, 1280, 1536]) {
  288 |     await page.setViewportSize({ width, height: 1000 });
  289 |     await page.goto(`/experiments/${experimentId}`);
  290 |     const viewportLabTab = page.getByRole("tab", { name: "Failure Lab" });
  291 |     await viewportLabTab.focus();
  292 |     await page.keyboard.press("Enter");
  293 |     await expect(viewportLabTab).toHaveAttribute("aria-selected", "true");
  294 |     await page.getByRole("button", { name: "Analyze verified predictions" }).click();
  295 |     await expect(page.getByRole("heading", { name: "Failure overview" })).toBeVisible();
  296 |     const layout = await page.evaluate(() => ({
  297 |       viewportWidth: window.innerWidth,
  298 |       documentWidth: document.documentElement.scrollWidth,
  299 |       bodyWidth: document.body.scrollWidth,
  300 |       documentClientWidth: document.documentElement.clientWidth,
  301 |       controlGrids: [...document.querySelectorAll<HTMLElement>(".failure-control-grid")].map((element) => {
  302 |         const rect = element.getBoundingClientRect();
  303 |         const style = getComputedStyle(element);
  304 |         return {
  305 |           left: Math.round(rect.left),
  306 |           right: Math.round(rect.right),
  307 |           width: Math.round(rect.width),
  308 |           scrollWidth: element.scrollWidth,
  309 |           gridTemplateColumns: style.gridTemplateColumns,
  310 |           fields: [...element.querySelectorAll<HTMLElement>(".failure-control-field")].map((field) => {
  311 |             const fieldRect = field.getBoundingClientRect();
  312 |             return {
  313 |               left: Math.round(fieldRect.left),
  314 |               right: Math.round(fieldRect.right),
  315 |               width: Math.round(fieldRect.width),
  316 |               minWidth: getComputedStyle(field).minWidth,
  317 |             };
  318 |           }),
  319 |         };
  320 |       }),
  321 |       failureLabOverflow: [...document.querySelectorAll<HTMLElement>(".failure-lab *")]
  322 |         .filter((element) => !element.closest(".failure-table-scroll"))
  323 |         .map((element) => {
  324 |           const rect = element.getBoundingClientRect();
  325 |           const style = getComputedStyle(element);
  326 |           return {
  327 |             tag: element.tagName,
  328 |             className: typeof element.className === "string" ? element.className : "",
  329 |             text: (element.innerText ?? "").slice(0, 70),
  330 |             left: Math.round(rect.left),
  331 |             right: Math.round(rect.right),
  332 |             width: Math.round(rect.width),
  333 |             clientWidth: element.clientWidth,
  334 |             scrollWidth: element.scrollWidth,
  335 |             minWidth: style.minWidth,
  336 |             whiteSpace: style.whiteSpace,
  337 |             overflowX: style.overflowX,
  338 |           };
  339 |         })
  340 |         .filter((element) => element.right > window.innerWidth + 1 || element.scrollWidth > element.clientWidth + 12)
  341 |         .slice(0, 20),
  342 |       overflow: [...document.querySelectorAll<HTMLElement>("body *")]
  343 |         .map((element) => {
  344 |           const rect = element.getBoundingClientRect();
  345 |           return {
  346 |             tag: element.tagName,
  347 |             className: typeof element.className === "string" ? element.className : "",
  348 |             left: Math.round(rect.left),
  349 |             right: Math.round(rect.right),
  350 |             clientWidth: element.clientWidth,
  351 |             scrollWidth: element.scrollWidth,
  352 |           };
  353 |         })
  354 |         .filter((element) => element.right > window.innerWidth + 1)
  355 |         .sort((left, right) => right.right - left.right)
  356 |         .slice(0, 8),
  357 |       cohortTableAncestors: (() => {
  358 |         const table = document.querySelector<HTMLElement>(".failure-cohort-table");
  359 |         const ancestors: Array<Record<string, string | number>> = [];
  360 |         let element = table;
  361 |         while (element) {
  362 |           const rect = element.getBoundingClientRect();
  363 |           const style = getComputedStyle(element);
  364 |           ancestors.push({
  365 |             tag: element.tagName,
  366 |             className: typeof element.className === "string" ? element.className : "",
  367 |             left: Math.round(rect.left),
  368 |             right: Math.round(rect.right),
```