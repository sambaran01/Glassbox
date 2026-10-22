import { expect, test } from "@playwright/test";

const datasetHash = "d66836a9c7284aa194d7226ff3683c7f";
const projectIds = ["a", "b", "c", "d", "e"].map((char) => char.repeat(32));
const jobIds = ["1", "2", "3", "4"].map((char) => char.repeat(32));
const projects = [
  { id: projectIds[0]!, name: "Browser review", target: "cnt", updated_at: "2026-10-18T08:55:02.438Z", current_plan_id: "f".repeat(32), current_plan_identity: "e".repeat(64) },
  { id: projectIds[1]!, name: "Bike Sharing demand", target: "casual", updated_at: "2026-10-17T18:54:24Z", current_plan_id: null, current_plan_identity: null },
  { id: projectIds[2]!, name: "Adult income run", target: "income", updated_at: "2026-10-16T12:00:00Z", current_plan_id: null, current_plan_identity: null },
  { id: projectIds[3]!, name: "Bank marketing check", target: "subscribed", updated_at: "2026-10-15T12:00:00Z", current_plan_id: null, current_plan_identity: null },
  { id: projectIds[4]!, name: "Covertype exploration", target: null, updated_at: "2026-10-14T12:00:00Z", current_plan_id: null, current_plan_identity: null },
].map((item, index) => ({
  ...item,
  dataset_version_id: `version-${index + 1}`,
  dataset_hash: datasetHash,
  schema_hash: "c".repeat(64),
  dataset_name: `${datasetHash}.csv`,
  rows: 17_379 + index,
  columns: 17,
  size_bytes: 153_600,
  current_plan_revision_id: null,
  created_at: item.updated_at,
}));

const job = (id: string, kind: string, status: string) => ({
  id,
  kind,
  status,
  created_at: "2026-10-18T08:00:00Z",
  updated_at: "2026-10-18T08:00:00Z",
  attempts: 1,
  progress: null,
  failure_reason: null,
  cancel_requested: false,
});

test("project list shows varied workflow evidence and stays readable across layouts", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("glassbox-theme", "dark"));
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/v1/projects") {
      await route.fulfill({ json: projects });
    } else if (path === "/api/v1/datasets") {
      await route.fulfill({ json: [{ id: "version-1", dataset_hash: datasetHash, schema_hash: "c".repeat(64), rows: 17_379, columns: 17, size_bytes: 153_600, name: `${datasetHash}.csv`, created_at: "2026-10-17T08:00:00Z" }] });
    } else if (path === `/api/v1/projects/${projectIds[0]}/jobs`) {
      await route.fulfill({ json: [job(jobIds[0]!, "eda", "SUCCEEDED")] });
    } else if (path === `/api/v1/projects/${projectIds[1]}/jobs`) {
      await route.fulfill({ json: [job(jobIds[1]!, "eda", "SUCCEEDED")] });
    } else if (path === `/api/v1/projects/${projectIds[2]}/jobs`) {
      await route.fulfill({ json: [job(jobIds[2]!, "training", "RUNNING")] });
    } else if (path === `/api/v1/projects/${projectIds[3]}/jobs`) {
      await route.fulfill({ json: [job(jobIds[3]!, "eda", "FAILED")] });
    } else if (path === `/api/v1/projects/${projectIds[0]}/plans/current`) {
      await route.fulfill({ json: { selected: true, project_id: projectIds[0], plan_id: "f".repeat(32), plan_identity: "e".repeat(64), revision_id: null, approval_status: "approved", target: "cnt", task: "regression", plan: {} } });
    } else if (path === `/api/v1/results/eda/${jobIds[0]}`) {
      await route.fulfill({ json: { job_id: jobIds[0], artifact: { target: "cnt" } } });
    } else if (path === `/api/v1/results/eda/${jobIds[1]}`) {
      await route.fulfill({ json: { job_id: jobIds[1], artifact: { target: "casual" } } });
    } else if (path === "/api/v1/health") {
      await route.fulfill({ json: { status: "ok", service: "glassbox-api" } });
    } else if (path === "/api/v1/ready") {
      await route.fulfill({ json: { status: "ready", queue: "ok" } });
    } else {
      await route.fulfill({ json: [] });
    }
  });

  await page.goto("/projects");
  const rows = page.locator(".project-list-row");
  await expect(rows).toHaveCount(5);
  const approved = page.getByRole("link", { name: /Browser review/ });
  await expect(approved).toContainText("Plan approved");
  await expect(approved).toContainText("d66836a9 · CSV · 17,379 rows · 17 cols");
  await expect(approved).toContainText("18 Oct");
  await expect(approved.locator(".project-target-value")).toHaveText("cnt");
  await expect(page.getByRole("link", { name: /Bike Sharing demand/ })).toContainText("EDA reviewed");
  await expect(page.getByRole("link", { name: /Adult income run/ })).toContainText("Running");
  await expect(page.getByRole("link", { name: /Bank marketing check/ })).toContainText("Failed");
  await expect(page.getByRole("link", { name: /Covertype exploration/ })).toContainText("Not set");
  await page.keyboard.press("Control+k");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByLabel("Search recent Glassbox records").fill("Bike Sharing demand");
  await expect(page.getByRole("dialog").getByRole("link", { name: /Bike Sharing demand/ })).toBeVisible();
  await page.keyboard.press("Escape");

  const desktopRowHeight = await approved.evaluate((element) => element.getBoundingClientRect().height);
  expect(desktopRowHeight).toBeGreaterThanOrEqual(64);
  expect(desktopRowHeight).toBeLessThanOrEqual(80);
  const beforeHover = await approved.evaluate((element) => getComputedStyle(element).backgroundColor);
  await approved.hover();
  const afterHover = await approved.evaluate((element) => getComputedStyle(element).backgroundColor);
  expect(afterHover).not.toBe(beforeHover);
  await expect(approved).toHaveCSS("border-bottom-width", "0px");

  await page.getByRole("button", { name: "Approved" }).click();
  await expect(rows).toHaveCount(1);
  await page.getByRole("button", { name: "All" }).click();
  await page.getByRole("button", { name: "Grid view" }).click();
  await expect(page.locator(".project-list-grid")).toBeVisible();
  await page.getByRole("button", { name: "List view" }).click();

  for (const width of [375, 768, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    const layout = async () => page.evaluate(() => ({
      overflow: document.documentElement.scrollWidth - window.innerWidth,
      offenders: [...document.querySelectorAll<HTMLElement>("body *")]
        .map((element) => ({ name: `${element.tagName.toLowerCase()}${element.id ? `#${element.id}` : ""}.${[...element.classList].join(".")}`, right: Math.round(element.getBoundingClientRect().right), width: Math.round(element.getBoundingClientRect().width) }))
        .filter((item) => item.right > window.innerWidth + 1)
        .sort((first, second) => second.right - first.right)
        .slice(0, 5),
    }));
    await expect.poll(async () => (await layout()).overflow).toBeLessThanOrEqual(1);
    const stableLayout = await layout();
    expect(stableLayout.overflow, `horizontal overflow at ${width}px: ${JSON.stringify(stableLayout.offenders)}`).toBeLessThanOrEqual(1);
  }

  const projectName = page.getByLabel("Project name");
  await projectName.fill("Bike Sharing demand");
  await expect(projectName).toBeFocused();
  await expect(projectName).toHaveCSS("outline-width", "2px");
  await page.getByLabel("Registered dataset").selectOption(datasetHash);
  const submit = page.getByRole("button", { name: "Create project" });
  await expect(submit).toBeEnabled();
  const buttonShadow = await submit.evaluate((element) => getComputedStyle(element).boxShadow);
  expect(buttonShadow).not.toBe("none");
  const selectStyle = await page.getByLabel("Registered dataset").evaluate((element) => ({
    appearance: getComputedStyle(element).appearance,
    backgroundImage: getComputedStyle(element).backgroundImage,
  }));
  expect(selectStyle.appearance).toBe("none");
  expect(selectStyle.backgroundImage).toContain("svg");
});
