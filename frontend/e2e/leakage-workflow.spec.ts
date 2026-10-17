import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

const seedProjectId = process.env.GLASSBOX_PROJECT_ID;

test.skip(!seedProjectId, "Set GLASSBOX_PROJECT_ID to a registered Bike Sharing project for the real PostgreSQL workflow.");

test("Bike Sharing leakage evidence flows through the real workspace and approval", async ({ page, request }, testInfo) => {
  test.setTimeout(300_000);
  const screenshots = resolve(
    process.env.GLASSBOX_SCREENSHOT_DIR ?? "test-results/leakage-l3d",
  );
  mkdirSync(screenshots, { recursive: true });
  const seedResponse = await request.get(`/api/v1/projects/${seedProjectId}`);
  expect(seedResponse.ok()).toBeTruthy();
  const seedProject = await seedResponse.json();
  const createdProjectResponse = await request.post("/api/v1/projects", {
    data: {
      name: `L3-D Browser Acceptance ${new Date().toISOString()}`,
      dataset_hash: seedProject.dataset_hash,
      target: "cnt",
    },
  });
  expect(createdProjectResponse.status()).toBe(201);
  const projectId = (await createdProjectResponse.json()).id as string;
  const projectRoot = `/api/v1/projects/${projectId}`;
  const browserErrors: string[] = [];
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") browserErrors.push(message.text());
  });
  page.on("response", (response) => {
    if (response.url().includes("/api/") && response.status() >= 400) {
      browserErrors.push(`API ${response.status()} ${response.url()}`);
    }
  });

  const ready = await request.get("/api/v1/ready");
  expect(ready.ok()).toBeTruthy();
  expect((await ready.json()).queue).toBe("postgresql");
  const projectResponse = await request.get(projectRoot);
  expect(projectResponse.ok()).toBeTruthy();
  const project = await projectResponse.json();
  expect(project.rows).toBe(17_379);
  expect(project.target).toBe("cnt");

  const plansResponse = await request.get(`${projectRoot}/plans`);
  expect(plansResponse.ok()).toBeTruthy();
  const plans = await plansResponse.json();
  const basePlan = plans.items.find((item: { target: string; approval_status: string }) => item.target === "cnt" && item.approval_status === "approved");
  expect(basePlan, "a project-owned approved cnt plan is required").toBeTruthy();
  const originalPlanResponse = await request.get(`/api/v1/plans/${basePlan.plan_id}`);
  expect(originalPlanResponse.ok()).toBeTruthy();
  const originalPlan = await originalPlanResponse.json();
  expect(originalPlan.plan_identity).toBe(basePlan.plan_identity);
  expect(originalPlan.approval_status).toBe("approved");
  const activePredictors = new Set<string>(
    Object.values(originalPlan.plan.configurations).flatMap((configuration: { preprocessing: { included_columns: string[] } }) => configuration.preprocessing.included_columns),
  );
  expect(activePredictors.has("casual")).toBeTruthy();
  expect(activePredictors.has("registered")).toBeTruthy();

  await page.addInitScript(() => window.localStorage.setItem("glassbox-theme", "light"));
  await page.goto(`/projects/${projectId}/leakage`);
  await expect(page.getByTestId("leakage-workspace")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Leakage & shortcuts" })).toBeVisible();
  const currentPlanResponse = await request.get(`${projectRoot}/plans/current`);
  const currentPlan = await currentPlanResponse.json();
  if (currentPlan.selected && currentPlan.plan_id === basePlan.plan_id) {
    const alternatePlan = plans.items.find((item: { plan_id: string }) => item.plan_id !== basePlan.plan_id);
    expect(alternatePlan, "a second plan revision is required to verify explicit plan selection").toBeTruthy();
    await page.getByLabel("Plan revision").selectOption(alternatePlan.plan_id);
    await page.getByRole("button", { name: "Select plan" }).click();
    await expect.poll(async () => (await (await request.get(`${projectRoot}/plans/current`)).json()).plan_id).toBe(alternatePlan.plan_id);
  }
  await page.getByLabel("Plan revision").selectOption(basePlan.plan_id);
  const selectPlanButton = page.getByRole("button", { name: "Select plan" });
  if (await selectPlanButton.isEnabled()) {
    await selectPlanButton.click();
    await expect.poll(async () => (await (await request.get(`${projectRoot}/plans/current`)).json()).plan_identity).toBe(basePlan.plan_identity);
  }
  await expect(page.getByText("Selected plan", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Run leakage scan" })).toBeEnabled();
  const scanSubmission = page.waitForResponse((response) => response.url().includes(`${projectRoot}/leakage/scans`) && response.request().method() === "POST" && response.status() === 202);
  await page.getByRole("button", { name: "Run leakage scan" }).click();
  await expect(page.getByRole("heading", { name: "Scan execution" })).toBeVisible();
  const scanId = (await (await scanSubmission).json()).id as string;
  await expect.poll(async () => {
    const response = await request.get(`${projectRoot}/leakage/scans/${scanId}`);
    if (!response.ok()) return "missing";
    return (await response.json()).job.status;
  }, { timeout: 240_000, intervals: [1_000, 2_000, 3_000, 5_000] }).toBe("SUCCEEDED");

  const summaryResponse = await request.get(`${projectRoot}/leakage/scans/${scanId}`);
  expect(summaryResponse.ok()).toBeTruthy();
  const summary = await summaryResponse.json();
  expect(summary.dataset_fingerprint).toBe(project.dataset_hash);
  expect(summary.target).toBe("cnt");
  expect(summary.coverage_complete).toBe(false);
  await expect(page.getByRole("heading", { name: "Coverage has limitations" })).toBeVisible({ timeout: 30_000 });

  const findingsResponse = await request.get(`${projectRoot}/leakage/scans/${scanId}/findings?limit=100`);
  expect(findingsResponse.ok()).toBeTruthy();
  const findings = await findingsResponse.json();
  const finding = findings.items.find((item: { detector: string; columns: string[] }) => item.detector === "target_arithmetic_identity" && item.columns.includes("casual") && item.columns.includes("registered"));
  expect(finding, "verified target reconstruction finding is missing").toBeTruthy();
  expect(finding.status).toBe("confirmed");
  expect(finding.evidence.expression).toBe("cnt = casual + registered");
  expect(finding.rows_checked).toBe(17_379);
  expect(finding.evidence.rows_eligible).toBe(17_379);
  expect(finding.evidence.rows_matching).toBe(17_379);
  expect(finding.evidence.rows_mismatching).toBe(0);
  expect(finding.evidence.max_deviation).toBe(0);
  await page.getByRole("button", { name: /Target Arithmetic Identity/ }).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("#finding-evidence")).toContainText("cnt = casual + registered");
  await expect(page.locator("#finding-evidence")).toContainText("17,379");
  await expect(page.locator(".leak-detail-column")).toContainText("no persisted split supplied");
  await expect(page.locator(".leak-detail-column")).toContainText("no training execution was selected");

  await page.getByRole("checkbox", { name: "casual" }).check();
  await page.getByRole("checkbox", { name: "registered" }).check();
  await page.getByLabel("Reason").fill("The Bike Sharing target is composed from these demand counts; remove both from this prediction plan.");
  await page.getByRole("button", { name: "Preview plan changes" }).click();
  await expect(page.locator(".leak-diff-preview")).toContainText(basePlan.plan_identity);
  await expect(page.locator(".leak-diff-preview")).toContainText("casual");
  await expect(page.locator(".leak-diff-preview")).toContainText("registered");
  await page.getByRole("button", { name: "Confirm exclusion decision" }).click();

  let decision: { decision_id: string; selected_columns: string[] } | undefined;
  await expect.poll(async () => {
    const response = await request.get(`${projectRoot}/leakage/decisions?limit=100`);
    const result = await response.json();
    decision = result.items.find((item: { scan_id: string; finding_id: string }) => item.scan_id === scanId && item.finding_id === finding.finding_id);
    return decision ? "recorded" : "pending";
  }).toBe("recorded");
  expect(decision!.selected_columns).toEqual(["casual", "registered"]);

  const pendingRevisionResponse = await request.get(`${projectRoot}/leakage/decisions/${decision!.decision_id}/plan`);
  expect(pendingRevisionResponse.ok()).toBeTruthy();
  const pendingRevision = await pendingRevisionResponse.json();
  expect(pendingRevision.approval_status).toBe("pending");
  expect(pendingRevision.plan_identity).not.toBe(originalPlan.plan_identity);
  const activeAfterCorrection = Object.values(pendingRevision.plan.configurations).flatMap((configuration: { preprocessing: { included_columns: string[] } }) => configuration.preprocessing.included_columns);
  expect(activeAfterCorrection).not.toContain("casual");
  expect(activeAfterCorrection).not.toContain("registered");
  expect(activeAfterCorrection).toContain("hr");
  const baseAfterCorrection = await (await request.get(`/api/v1/plans/${basePlan.plan_id}`)).json();
  expect(baseAfterCorrection.plan_identity).toBe(originalPlan.plan_identity);
  expect(baseAfterCorrection.plan).toEqual(originalPlan.plan);
  expect(baseAfterCorrection.approval_status).toBe("approved");
  await expect(page.getByRole("heading", { name: "Proposed plan revision" })).toBeVisible();
  await expect(page.locator(".leak-revision-panel")).toContainText("pending");

  const approvalResponse = page.waitForResponse((response) => response.url().includes(`/leakage/decisions/${decision!.decision_id}/approve`) && response.status() === 202);
  await page.getByRole("button", { name: "Approve revised plan" }).click();
  const approvalJob = await (await approvalResponse).json();
  await expect.poll(async () => {
    const response = await request.get(`/api/v1/jobs/${approvalJob.id}`);
    return (await response.json()).status;
  }, { timeout: 90_000, intervals: [1_000, 2_000, 3_000] }).toBe("SUCCEEDED");
  await expect(page.getByText("Approved through the existing plan approval workflow.")).toBeVisible({ timeout: 30_000 });
  const approvedRevision = await (await request.get(`${projectRoot}/leakage/decisions/${decision!.decision_id}/plan`)).json();
  expect(approvedRevision.approval_status).toBe("approved");
  expect(approvedRevision.approval_identity).toBeTruthy();
  const baseAfterApproval = await (await request.get(`/api/v1/plans/${basePlan.plan_id}`)).json();
  expect(baseAfterApproval.plan_identity).toBe(originalPlan.plan_identity);
  expect(baseAfterApproval.plan).toEqual(originalPlan.plan);

  await page.reload();
  await expect(page.getByTestId("leakage-workspace")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Decision Ledger" })).toBeVisible();
  await expect(page.locator(".leak-ledger-panel")).toContainText("Exclude Features");
  await expect(page.locator(".leak-ledger-panel")).toContainText("casual, registered");
  await page.getByRole("link", { name: "Inspect evidence" }).first().click();
  await expect(page.locator("#finding-evidence")).toContainText("cnt = casual + registered");
  const afterRefresh = await (await request.get(`${projectRoot}/leakage/decisions/${decision!.decision_id}/plan`)).json();
  expect(afterRefresh.approval_status).toBe("approved");
  const afterRefreshSummary = await (await request.get(`${projectRoot}/leakage/scans/${scanId}`)).json();
  expect(afterRefreshSummary.dataset_fingerprint).toBe(project.dataset_hash);

  const viewportResults: Array<{ width: number; viewport: number; document: number }> = [];
  for (const width of [375, 768, 1280, 1536]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.evaluate(() => window.scrollTo(0, 0));
    const dimensions = await page.evaluate(() => {
      const viewport = document.documentElement.clientWidth;
      const documentWidth = document.documentElement.scrollWidth;
      const offenders = [...document.querySelectorAll<HTMLElement>("body *")]
        .map((element) => ({
          tag: element.tagName,
          className: typeof element.className === "string" ? element.className : "",
          id: element.id,
          left: Math.round(element.getBoundingClientRect().left),
          right: Math.round(element.getBoundingClientRect().right),
          width: Math.round(element.getBoundingClientRect().width),
        }))
        .filter((element) => element.width > 0 && (element.left < -1 || element.right > viewport + 1))
        .slice(0, 12);
      return { viewport, document: documentWidth, offenders };
    });
    viewportResults.push({ width, ...dimensions });
    expect(dimensions.document, `horizontal overflow at ${width}px`).toBeLessThanOrEqual(dimensions.viewport + 1);
    await page.screenshot({ path: resolve(screenshots, `leakage-${width}.png`), fullPage: true, animations: "disabled" });
  }
  expect(browserErrors).toEqual([]);
  const report = {
    project_id: projectId,
    dataset_fingerprint: project.dataset_hash,
    scan_id: scanId,
    job_status: "SUCCEEDED",
    finding_id: finding.finding_id,
    relationship: finding.evidence.expression,
    rows_checked: finding.rows_checked,
    matching: finding.evidence.rows_matching,
    mismatching: finding.evidence.rows_mismatching,
    deviation: finding.evidence.max_deviation,
    coverage_complete: summary.coverage_complete,
    decision_id: decision!.decision_id,
    proposed_plan_id: pendingRevision.plan_id,
    approval_status: approvedRevision.approval_status,
    original_plan_unchanged: baseAfterApproval.plan_identity === originalPlan.plan_identity && JSON.stringify(baseAfterApproval.plan) === JSON.stringify(originalPlan.plan),
    viewports: viewportResults,
  };
  console.log(`L3-D Bike Sharing acceptance: ${JSON.stringify(report)}`);
  await testInfo.attach("bike-sharing-leakage-acceptance.json", { body: JSON.stringify(report, null, 2), contentType: "application/json" });
});
