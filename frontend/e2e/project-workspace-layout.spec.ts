import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Request } from "@playwright/test";

const projectId = process.env.GLASSBOX_PROJECT_ID;

test.skip(!projectId, "Set GLASSBOX_PROJECT_ID to inspect a real local Glassbox project.");

test("project actions, brand spacing, and the wrapped pipeline stay readable", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("glassbox-theme", "light"));
  await page.goto(`/projects/${projectId}`);
  await expect(page.getByTestId("project-workspace")).toBeVisible();

  for (const width of [375, 427, 560, 681, 768, 1536]) {
    await page.setViewportSize({ width, height: 900 });
    const actionStyles = await page.locator(".project-heading-actions .button").evaluateAll((elements) => elements.map((element) => {
      const style = getComputedStyle(element);
      return { display: style.display, alignItems: style.alignItems, whiteSpace: style.whiteSpace };
    }));
    expect(actionStyles).toHaveLength(2);
    for (const style of actionStyles) {
      expect(style).toEqual({ display: "flex", alignItems: "center", whiteSpace: "nowrap" });
    }

    const layout = await page.evaluate(() => {
      const brand = document.querySelector<HTMLElement>(".sidebar .brand")!;
      const quickAction = document.querySelector<HTMLElement>(".sidebar-quick-action")!;
      const pipeline = document.querySelector<HTMLElement>(".pipeline-track")!;
      const topbar = document.querySelector<HTMLElement>(".topbar")!;
      const breadcrumb = document.querySelector<HTMLElement>(".breadcrumb-nav")!;
      const search = document.querySelector<HTMLElement>(".workspace-search-trigger")!;
      const theme = topbar.querySelector<HTMLElement>(".topbar-right > .icon-button")!;
      const topbarPaddingRight = Number.parseFloat(getComputedStyle(topbar).paddingRight);
      return {
        brandBottom: brand.getBoundingClientRect().bottom,
        quickActionTop: quickAction.getBoundingClientRect().top,
        scrollbarWidth: getComputedStyle(pipeline).scrollbarWidth,
        pipelineOverflow: getComputedStyle(pipeline).overflowX,
        pipelineColumns: getComputedStyle(pipeline).gridTemplateColumns.split(/\s+/).length,
        breadcrumbSearchGap: search.getBoundingClientRect().left - breadcrumb.getBoundingClientRect().right,
        searchThemeGap: theme.getBoundingClientRect().left - search.getBoundingClientRect().right,
        themeRightInset: topbar.getBoundingClientRect().right - topbarPaddingRight - theme.getBoundingClientRect().right,
      };
    });
    expect(layout.brandBottom, `brand overlaps the quick action at ${width}px`).toBeLessThanOrEqual(layout.quickActionTop);
    expect(layout.scrollbarWidth).toBe("none");
    expect(layout.pipelineOverflow).toBe("visible");
    expect(layout.pipelineColumns).toBe(width <= 620 ? 2 : width <= 1250 ? 4 : 7);
    expect(layout.breadcrumbSearchGap, `breadcrumb crowds search at ${width}px`).toBeGreaterThanOrEqual(0);
    expect(layout.searchThemeGap, `search overlaps theme control at ${width}px`).toBeGreaterThanOrEqual(8);
    expect(layout.themeRightInset, `theme control is clipped by the viewport at ${width}px`).toBeGreaterThanOrEqual(-1);
  }

  await page.setViewportSize({ width: 1536, height: 900 });
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await expect(page.locator(".sidebar")).toHaveCSS("width", "64px");
  await expect(page.locator(".sidebar-tagline")).toBeHidden();
  const railBounds = await page.locator(".sidebar").evaluate((sidebar) => {
    const quickAction = sidebar.querySelector<HTMLElement>(".sidebar-quick-action")!;
    return { sidebarRight: sidebar.getBoundingClientRect().right, quickActionRight: quickAction.getBoundingClientRect().right };
  });
  expect(railBounds.quickActionRight).toBeLessThanOrEqual(railBounds.sidebarRight);
});

test("real project workspace remains readable across desktop, tablet, and mobile widths", async ({ page }, testInfo) => {
  test.setTimeout(180_000);
  const browserErrors: string[] = [];
  const apiResponses: Array<{ path: string; status: number; firstByteMs: number; durationMs: number | null }> = [];
  const apiResponseStatuses = new Map<Request, number>();
  page.on("console", (message) => { if (message.type() === "error") browserErrors.push(message.text()); });
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("response", (response) => {
    if (response.url().includes("/api/")) {
      if (response.status() >= 400) browserErrors.push(`API ${response.status()} ${response.url()}`);
      apiResponseStatuses.set(response.request(), response.status());
    }
  });
  page.on("requestfinished", (request) => {
    const status = apiResponseStatuses.get(request);
    if (status === undefined) return;
    const timing = request.timing();
    apiResponses.push({
      path: new URL(request.url()).pathname,
      status,
      firstByteMs: Math.max(0, Math.round(timing.responseStart)),
      durationMs: timing.responseEnd >= 0 ? Math.round(timing.responseEnd) : null,
    });
  });
  const evidenceDirectory = resolve("test-results", "project-workspace-visual-review");
  mkdirSync(evidenceDirectory, { recursive: true });

  await page.addInitScript(() => window.localStorage.setItem("glassbox-theme", "light"));
  await page.goto(`/projects/${projectId}`);
  await expect(page.getByTestId("project-workspace")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Decision Ledger" })).toBeVisible();
  const navigationTiming = await page.evaluate(() => {
    const entry = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
    return entry ? {
      responseStartMs: Math.round(entry.responseStart),
      domContentLoadedMs: Math.round(entry.domContentLoadedEventEnd),
      loadEventMs: Math.round(entry.loadEventEnd),
    } : null;
  });

  const findings = page.locator(".project-findings-card");
  await expect(findings).toContainText("A bounded numeric feature pair reproduces the selected target through an arithmetic identity.");
  const arithmeticEvidence = findings.locator("details.recorded-finding-evidence").filter({ hasText: "cnt - registered" }).first();
  await arithmeticEvidence.locator("summary").click();
  await expect(arithmeticEvidence).toContainText("cnt - registered");
  const ledgerIdentity = page.locator(".project-ledger-card .eda-ledger-record").filter({ hasText: "target_arithmetic_identity" }).first();
  await ledgerIdentity.locator(":scope > summary").click();
  await expect(ledgerIdentity).toContainText("cnt - registered");
  await arithmeticEvidence.locator("summary").click();
  await ledgerIdentity.locator(":scope > summary").click();

  const layoutResults: Array<{ width: number; columns: number; viewport: number; page: number; mainLeft: number; sidebarRight: number; ledgerWidth: number; decisionLines: number; ledgerPosition: string; ledgerTop: string; bottomGap: number; gridHeight: number; primaryHeight: number }> = [];
  for (const width of [375, 768, 1024, 1280, 1440, 1536]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.waitForTimeout(220); // Let the responsive sidebar width transition settle before measuring geometry.
    await page.evaluate(() => window.scrollTo(0, 0));
    const layout = await page.locator(".project-dashboard-grid").evaluate((grid) => {
      const ledger = grid.querySelector<HTMLElement>(".project-ledger-card");
      const decision = grid.querySelector<HTMLElement>(".project-ledger-card .eda-ledger-decision");
      const primary = grid.querySelector<HTMLElement>(".project-primary-column");
      const main = document.querySelector<HTMLElement>("#main-content");
      const sidebar = document.querySelector<HTMLElement>(".sidebar");
      const style = decision ? getComputedStyle(decision) : null;
      const ledgerStyle = ledger ? getComputedStyle(ledger) : null;
      const lineHeight = style ? Number.parseFloat(style.lineHeight) : 0;
      const gridBottom = grid.getBoundingClientRect().bottom + window.scrollY;
      return {
        columns: getComputedStyle(grid).gridTemplateColumns.split(/\s+/).length,
        viewport: document.documentElement.clientWidth,
        page: document.documentElement.scrollWidth,
        mainLeft: main?.getBoundingClientRect().left ?? 0,
        sidebarRight: sidebar?.getBoundingClientRect().right ?? 0,
        ledgerWidth: ledger?.getBoundingClientRect().width ?? 0,
        ledgerPosition: ledgerStyle?.position ?? "unknown",
        ledgerTop: ledgerStyle?.top ?? "unknown",
        decisionLines: decision && lineHeight > 0 ? Math.ceil(decision.scrollHeight / lineHeight) : 0,
        bottomGap: Math.max(0, document.documentElement.scrollHeight - gridBottom),
        gridHeight: grid.getBoundingClientRect().height,
        primaryHeight: primary?.getBoundingClientRect().height ?? 0,
        writingMode: style?.writingMode ?? "unknown",
        whiteSpace: style?.whiteSpace ?? "unknown",
      };
    });
    layoutResults.push({ width, ...layout });
    expect(layout.page, `horizontal overflow at ${width}px: ${JSON.stringify(layout)}`).toBeLessThanOrEqual(layout.viewport + 1);
    if (width > 640) expect(layout.mainLeft, `workspace is hidden under sidebar at ${width}px`).toBeGreaterThanOrEqual(layout.sidebarRight - 1);
    else expect(layout.mainLeft, "mobile workspace should use the full viewport while navigation is closed").toBe(0);
    expect(layout.ledgerWidth, `ledger is too narrow to read at ${width}px`).toBeGreaterThan(250);
    expect(layout.bottomGap, `unexpected blank region below the bento grid at ${width}px`).toBeLessThan(200);
    expect(layout.decisionLines, `ledger values wrapped vertically at ${width}px`).toBeLessThanOrEqual(2);
    expect(layout.writingMode).toBe("horizontal-tb");
    expect(layout.whiteSpace).toBe("nowrap");
    if (width >= 1440) {
      expect(layout.columns).toBe(12);
      expect(layout.ledgerPosition).toBe("sticky");
      expect(layout.ledgerTop).toBe("82px");
    }
    else expect(layout.columns).toBe(1);
    if (width > 1250) expect(layout.ledgerPosition).toBe("sticky");
    else expect(layout.ledgerPosition).toBe("static");
    await page.screenshot({
      path: resolve(evidenceDirectory, `workspace-${width}-light.png`),
      fullPage: true,
      animations: "disabled",
    });
    await page.screenshot({
      path: resolve(evidenceDirectory, `workspace-${width}-light-viewport.png`),
      animations: "disabled",
    });
    if (width === 375) {
      await page.getByRole("button", { name: "Open navigation" }).click();
      await expect(page.locator(".sidebar")).toHaveClass(/sidebar-mobile-open/);
      const quickAction = await page.locator(".sidebar-quick-action").boundingBox();
      const firstNavigationGroup = await page.locator(".sidebar nav").first().boundingBox();
      expect(quickAction).not.toBeNull();
      expect(firstNavigationGroup).not.toBeNull();
      expect(firstNavigationGroup!.y).toBeLessThan(quickAction!.y + 180);
      await page.screenshot({
        path: resolve(evidenceDirectory, "workspace-375-navigation-open.png"),
        animations: "disabled",
      });
      await page.locator(".mobile-overlay").click({ position: { x: 320, y: 500 } });
      await expect(page.locator(".sidebar")).not.toHaveClass(/sidebar-mobile-open/);
    }
  }

  await page.setViewportSize({ width: 1536, height: 1000 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: resolve(evidenceDirectory, "workspace-1536-light-viewport.png"),
    animations: "disabled",
  });
  await page.locator(".project-model-card").scrollIntoViewIfNeeded();
  await page.screenshot({
    path: resolve(evidenceDirectory, "workspace-1536-model-comparison.png"),
    animations: "disabled",
  });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: resolve(evidenceDirectory, "workspace-1536-ledger-expanded.png"),
    fullPage: true,
    animations: "disabled",
  });
  const themeSwitch = page.getByRole("button", { name: /Switch to dark mode/ });
  await themeSwitch.click();
  await expect(page.locator("html")).toHaveAttribute("class", /dark/);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: resolve(evidenceDirectory, "workspace-1536-dark-viewport.png"),
    animations: "disabled",
  });
  await page.screenshot({
    path: resolve(evidenceDirectory, "workspace-1536-dark.png"),
    fullPage: true,
    animations: "disabled",
  });
  expect(browserErrors, "real project route emitted browser or API errors").toEqual([]);

  const countsByPath = new Map<string, number>();
  for (const response of apiResponses) countsByPath.set(response.path, (countsByPath.get(response.path) ?? 0) + 1);
  const performanceReport = {
    navigationTiming,
    apiRequestCount: apiResponses.length,
    duplicatePaths: [...countsByPath].filter(([, count]) => count > 1).map(([path, count]) => ({ path, count })),
    slowestApiRequests: [...apiResponses].sort((first, second) => (second.durationMs ?? second.firstByteMs) - (first.durationMs ?? first.firstByteMs)).slice(0, 8),
  };
  const report = { projectId, performance: performanceReport, viewports: layoutResults };
  console.log(`Project workspace measurements: ${JSON.stringify(report)}`);
  await testInfo.attach("workspace-layout-measurements.json", {
    body: JSON.stringify(report, null, 2),
    contentType: "application/json",
  });
});
