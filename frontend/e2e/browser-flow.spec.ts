import { expect, test } from "@playwright/test";

test("uploads a CSV and completes EDA, plan review, approval, and training", async ({ page }) => {
  test.setTimeout(600_000);
  await page.goto("/workspace");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.getByRole("link", { name: "Upload dataset" }).first().click();
  const rows = ["feature_a,feature_b,target", ...Array.from({ length: 120 }, (_, index) => `${index},${index % 7},${index % 2}`)];
  await page.getByLabel("Dataset file").setInputFiles({ name: "browser-acceptance.csv", mimeType: "text/csv", buffer: Buffer.from(rows.join("\n")) });
  const uploadResponsePromise = page.waitForResponse(
    (response) => response.url().endsWith("/api/v1/datasets/upload") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Upload and queue ingestion" }).click();
  const uploadResponse = await uploadResponsePromise;
  expect(uploadResponse.status()).toBe(202);
  const upload = (await uploadResponse.json()) as { ingestion_job: { id: string } };
  await page.goto(`/jobs/${upload.ingestion_job.id}`);
  await expect(page.getByText("SUCCEEDED", { exact: true }).first()).toBeVisible({ timeout: 180_000 });
  await expect(page.getByRole("heading", { name: "Ingested dataset" })).toBeVisible({ timeout: 30_000 });
  const ingestionPanel = page
    .locator("section.result-panel")
    .filter({ has: page.getByRole("heading", { name: "Ingested dataset" }) });
  await expect(ingestionPanel).toContainText("120 · 3");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Ingested dataset" })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("link", { name: "Open dataset" }).click();
  await expect(page.getByLabel("Target column")).toBeVisible();

  await page.getByLabel("Target column").selectOption("target");
  await page.getByRole("button", { name: "Run target-aware EDA" }).click();
  await expect(page.getByText("EDA report")).toBeVisible({ timeout: 60_000 });

  const riskAcknowledgment = page.getByRole("checkbox", {
    name: /I reviewed the flagged feature risks/,
  });
  if (await riskAcknowledgment.count()) await riskAcknowledgment.check();
  await page.getByRole("button", { name: "Generate plan" }).click();
  await expect(page.getByRole("heading", { name: "Review plan" })).toBeVisible();
  await expect(page.getByText("Canonical identity")).toBeVisible({ timeout: 120_000 });
  await page.getByRole("button", { name: "Validate plan" }).click();
  await expect(page.getByRole("button", { name: "Plan validated" })).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Review and approve" }).click();
  await page.getByRole("checkbox", { name: /I reviewed the recommendation and approve/ }).check();
  await page.getByRole("button", { name: "Approve this plan" }).click();
  await expect(page.getByText("Approved frozen configuration")).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Submit approved training" }).click();
  await expect(page.getByText("SUCCEEDED", { exact: false }).first()).toBeVisible({ timeout: 240_000 });
  await expect(page.getByRole("heading", { name: "Training result" })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("Roc Auc").first()).toBeVisible();
});
