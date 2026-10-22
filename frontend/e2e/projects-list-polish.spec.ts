import { expect, test } from "@playwright/test";

const projectId = "a".repeat(32);
const datasetHash = "d66836a9c7284aa194d7226ff3683c7f";
const edaJobId = "b".repeat(32);

test("project rows, workflow evidence, and form controls stay readable", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("glassbox-theme", "light"));
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/v1/projects") {
      await route.fulfill({ json: [{
        id: projectId,
        name: "L3-D Browser Acceptance 2026-10-18T08:55:02.438Z",
        dataset_version_id: "version-1",
        dataset_hash: datasetHash,
        schema_hash: "c".repeat(64),
        dataset_name: `${datasetHash}.csv`,
        rows: 17_379,
        columns: 17,
        size_bytes: 153_600,
        target: "cnt",
        current_plan_id: null,
        current_plan_identity: null,
        current_plan_revision_id: null,
        created_at: "2026-10-17T08:00:00Z",
        updated_at: "2026-10-18T08:55:02.438Z",
      }] });
    } else if (path === "/api/v1/datasets") {
      await route.fulfill({ json: [{ id: "version-1", dataset_hash: datasetHash, schema_hash: "c".repeat(64), rows: 17_379, columns: 17, size_bytes: 153_600, name: `${datasetHash}.csv`, created_at: "2026-10-17T08:00:00Z" }] });
    } else if (path === `/api/v1/projects/${projectId}/jobs`) {
      await route.fulfill({ json: [{ id: edaJobId, kind: "eda", status: "SUCCEEDED", created_at: "2026-10-18T08:00:00Z", updated_at: "2026-10-18T08:00:00Z", attempts: 1, progress: null, failure_reason: null, cancel_requested: false }] });
    } else if (path === `/api/v1/results/eda/${edaJobId}`) {
      await route.fulfill({ json: { job_id: edaJobId, artifact: { target: "cnt" } } });
    } else if (path === "/api/v1/health") {
      await route.fulfill({ json: { status: "ok", service: "glassbox-api" } });
    } else if (path === "/api/v1/ready") {
      await route.fulfill({ json: { status: "ready", queue: "ok" } });
    } else {
      await route.fulfill({ json: [] });
    }
  });

  await page.goto("/projects");
  const row = page.locator(".project-list-row").first();
  await expect(row).toContainText("Browser review");
  await expect(row).toContainText("EDA reviewed");
  await expect(row).toContainText("Dataset d66836a9 · CSV");
  await expect(row).toContainText("Updated Oct 18, 2026");

  const beforeHover = await row.evaluate((element) => getComputedStyle(element).backgroundColor);
  await row.hover();
  const afterHover = await row.evaluate((element) => getComputedStyle(element).backgroundColor);
  expect(afterHover).not.toBe(beforeHover);
  await expect(row).toHaveCSS("border-bottom-width", "0px");
  await expect(row).toHaveCSS("transition-duration", "0.15s, 0.15s, 0.15s");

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
