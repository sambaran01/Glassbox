import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

test("public page is responsive, navigable, and loads real brand assets", async ({ page, request }) => {
  test.setTimeout(180_000);
  const output = resolve("../docs/design-review");
  mkdirSync(output, { recursive: true });
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  const measurements = [];
  for (const width of [375, 768, 1024, 1280, 1536, 1920]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.goto("/welcome");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    for (const section of await page.locator("[data-reveal]").all()) await section.scrollIntoViewIfNeeded();
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect(page.locator("[data-reveal].is-revealed")).toHaveCount(4);
    await page.waitForTimeout(700);
    const layout = await page.evaluate(() => ({ width: innerWidth, scroll: document.documentElement.scrollWidth, font: getComputedStyle(document.querySelector("h1")!).fontFamily }));
    expect(layout.scroll).toBeLessThanOrEqual(width);
    expect(layout.font).toContain("Geist Variable");
    await expect(page.locator(".hero-copy").getByRole("link", { name: "Open workspace" })).toBeVisible();
    if ([375, 768, 1280, 1536].includes(width)) await page.screenshot({ path: resolve(output, `landing-${width}.png`), fullPage: true });
    measurements.push(layout);
    if (width === 375) {
      await page.getByRole("button", { name: "Open menu" }).click();
      await expect(page.getByRole("link", { name: "Workspace", exact: true })).toBeVisible();
      await page.screenshot({ path: resolve(output, "mobile-menu.png") });
      await page.getByRole("link", { name: "Workflow", exact: true }).click();
      await expect(page.getByRole("button", { name: "Open menu" })).toHaveAttribute("aria-expanded", "false");
    }
  }
  for (const label of ["Leakage evidence", "Decision Ledger", "Training execution", "Generated code", "Model results"]) {
    await page.getByRole("tab", { name: label, exact: true }).click();
    const image = page.getByRole("tabpanel").locator("img");
    await expect(image).toBeVisible();
    await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth > 0)).toBeTruthy();
  }
  for (const size of [16, 32]) {
    const favicon = await request.get(`/brand/icon-${size}-v1.png`);
    expect(favicon.ok()).toBeTruthy();
    expect((await favicon.body()).subarray(1, 4).toString()).toBe("PNG");
  }
  const ico = await request.get("/brand/favicon-v1.ico");
  expect((await ico.body()).subarray(0, 4)).toEqual(Buffer.from([0, 0, 1, 0]));
  await page.locator(".hero-copy").getByRole("link", { name: "Open workspace" }).click();
  await expect(page).toHaveURL(/\/workspace$/);
  await expect(page.locator(".sidebar .glassbox-logo img")).toBeVisible();
  await page.goto("/workspace");
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();
  await page.goto("/welcome");
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).scrollBehavior)).toBe("auto");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  expect(errors).toEqual([]);
  writeFileSync(resolve(output, "measurements.json"), JSON.stringify(measurements, null, 2));
});
