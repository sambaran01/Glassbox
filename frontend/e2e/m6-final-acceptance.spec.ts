import { createHash, randomUUID } from "node:crypto";
import { spawnSync } from "node:child_process";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

interface JobSnapshot {
  id: string;
  kind: string;
  status: string;
  failure_reason: string | null;
  progress: { stage?: string; message?: string } | null;
}

interface DatasetRecord {
  id: string;
  dataset_hash: string;
  schema_hash: string;
  rows: number;
  columns: number;
  name: string;
}

interface PlanConfiguration {
  problem: { target: string; task: string };
  model: { name: string; seed: number };
  split: {
    strategy: string;
    seed: number;
    train_fraction: number;
    valid_fraction: number;
    test_fraction: number;
  };
  budget: { memory_gb: number; threads: number; time_minutes: number };
}

interface PlanEnvelope {
  plan_identity: string;
  approval_status: string;
  plan: {
    configurations: Record<string, PlanConfiguration>;
    decisions: {
      evidence_reference: string;
      explanation: string;
      confidence: number;
      evidence_summary: Record<string, unknown>;
    }[];
    approval: { approval_identity: string | null; executable_hash: string | null };
  };
}

interface ResultEnvelope {
  job_id: string;
  status: string;
  verification_status?: string;
  achieved_tier?: string | null;
  artifact: unknown;
}

interface EdaArtifact {
  dataset_hash: string;
  dataset_profile: { rows: number; columns: number };
  results: {
    analyzer: string;
    mode: string;
    columns: Record<string, unknown>;
  }[];
}

interface ExperimentRecord {
  id: string;
  dataset_version_id: string;
  task: string;
  seed: number;
  status: string;
}

const API = (process.env.GLASSBOX_M6_API_BASE_URL ?? "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");
const BASE_SEED = 20261016;
const EXPECTED_ROWS = 256;
const JOB_TIMEOUTS: Record<string, number> = {
  ingest: 180_000,
  eda: 180_000,
  plan: 180_000,
  plan_validation: 180_000,
  plan_approval: 180_000,
  training: 300_000,
  verification: 180_000,
  prediction: 180_000,
};

function acceptanceCsv(seed: number): string {
  let state = seed >>> 0;
  const draw = () => {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0;
    return state / 0x1_0000_0000;
  };
  const rows = ["signal,context,target"];
  for (let index = 0; index < EXPECTED_ROWS; index += 1) {
    const signal = Number((draw() * 2 - 1).toFixed(6));
    const context = Number((draw() * 2 - 1).toFixed(6));
    const target = signal + 0.45 * context > 0 ? "positive" : "negative";
    rows.push(`${signal},${context},${target}`);
  }
  return `${rows.join("\n")}\n`;
}

function seedForRun(): number {
  const override = process.env.GLASSBOX_M6_ACCEPTANCE_SEED;
  if (override) {
    const seed = Number(override);
    if (!Number.isInteger(seed) || seed < 0 || seed > 0xffff_ffff) {
      throw new Error("GLASSBOX_M6_ACCEPTANCE_SEED must be a uint32");
    }
    return seed;
  }
  const suffix = Number.parseInt(randomUUID().replaceAll("-", "").slice(-8), 16);
  return (BASE_SEED ^ suffix) >>> 0;
}

async function apiJson<T>(page: Page, path: string): Promise<T> {
  const response = await page.request.get(`${API}${path}`);
  expect(response.status(), `${path} should be available`).toBe(200);
  return (await response.json()) as T;
}

async function waitForSuccess(page: Page, id: string, kind: string): Promise<JobSnapshot> {
  let last: JobSnapshot | undefined;
  let lastReadError: string | undefined;
  const timeout = JOB_TIMEOUTS[kind] ?? 180_000;
  const started = Date.now();
  let delay = 200;
  while (Date.now() - started < timeout) {
    try {
      last = await apiJson<JobSnapshot>(page, `/jobs/${id}`);
      lastReadError = undefined;
    } catch (error) {
      lastReadError = error instanceof Error ? error.message : String(error);
    }
    if (last?.status === "SUCCEEDED") {
      expect(last.failure_reason).toBeNull();
      return { ...last, progress: last.progress };
    }
    if (last?.status === "FAILED" || last?.status === "CANCELLED") {
      throw new Error(
        `Job ${id} (${kind}) entered ${last.status}; ` +
          `failure_reason=${last.failure_reason ?? "unknown"}; ` +
          `progress=${JSON.stringify(last.progress)}`,
      );
    }
    await page.waitForTimeout(delay);
    delay = Math.min(delay * 2, 2_000);
  }
  throw new Error(
    `Job ${id} (${kind}) did not succeed within ${timeout}ms; ` +
      `last_status=${last?.status ?? "unavailable"}; ` +
      `failure_reason=${last?.failure_reason ?? "unknown"}; ` +
      `last_read_error=${lastReadError ?? "none"}`,
  );
}

function finiteNumbers(value: unknown): number[] {
  if (typeof value === "number") return [value];
  if (Array.isArray(value)) return value.flatMap(finiteNumbers);
  if (typeof value === "object" && value !== null) {
    return Object.values(value).flatMap(finiteNumbers);
  }
  return [];
}

function compose(...args: string[]): string {
  const root = resolve(process.cwd(), "..");
  const result = spawnSync(
    "docker",
    ["compose", "--profile", "web", ...args],
    { cwd: root, encoding: "utf8", timeout: 180_000, env: process.env },
  );
  if (result.error || result.status !== 0) {
    throw new Error(
      `docker compose ${args.join(" ")} failed: ${result.error?.message ?? result.stderr ?? result.stdout}`,
    );
  }
  return result.stdout;
}

async function waitForApi(page: Page): Promise<void> {
  await expect
    .poll(
      async () => {
        try {
          return (await page.request.get(`${API}/ready`)).status();
        } catch {
          // A restart can close an in-flight TCP connection. Retry readiness
          // until the new API process accepts requests.
          return 0;
        }
      },
      {
      timeout: 120_000,
      intervals: [500, 1000, 2000],
      },
    )
    .toBe(200);
}

async function waitForWeb(page: Page): Promise<void> {
  const origin = new URL(page.url()).origin;
  await expect
    .poll(
      async () => {
        try {
          return (await page.request.get(origin)).status();
        } catch {
          return 0;
        }
      },
      {
        timeout: 120_000,
        intervals: [500, 1000, 2000],
      },
    )
    .toBe(200);
}

test("M6 v1 browser acceptance completes the real PostgreSQL-backed Glassbox workflow", async ({ page }) => {
  test.setTimeout(600_000);
  await page.addInitScript(() => {
    const nativeAdd = EventSource.prototype.addEventListener;
    EventSource.prototype.addEventListener = function (
      type: string,
      listener: EventListenerOrEventListenerObject,
      options?: boolean | AddEventListenerOptions,
    ) {
      if (type !== "snapshot") {
        return nativeAdd.call(this, type, listener, options);
      }
      const wrapped: EventListener = (event) => {
        const jobId = new URL(this.url).pathname.match(
          /^\/api\/v1\/jobs\/([^/]+)\/events$/,
        )?.[1];
        const message = event as MessageEvent<string>;
        if (jobId && message.lastEventId) {
          const capture = window as Window & {
            __glassboxSseLastEventIds?: Record<string, string>;
          };
          capture.__glassboxSseLastEventIds ??= {};
          capture.__glassboxSseLastEventIds[jobId] = message.lastEventId;
        }
        if (typeof listener === "function") listener.call(this, event);
        else listener.handleEvent(event);
      };
      return nativeAdd.call(this, type, wrapped, options);
    };
  });
  const seed = seedForRun();
  const csv = acceptanceCsv(seed);
  const csvBytes = Buffer.from(csv, "utf8");
  const csvSha256 = createHash("sha256").update(csvBytes).digest("hex");
  const beforeDatasets = await apiJson<DatasetRecord[]>(page, "/datasets?limit=100");
  const previousHashes = new Set(beforeDatasets.map((dataset) => dataset.dataset_hash));
  const beforeExperiments = await apiJson<ExperimentRecord[]>(page, "/experiments?limit=100");
  const previousExperimentIds = new Set(beforeExperiments.map((experiment) => experiment.id));
  test.info().annotations.push({ type: "acceptance-seed", description: String(seed) });

  await page.goto("/workspace");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  const startsDark = (await page.locator("html").getAttribute("class"))?.split(/\s+/).includes("dark") ?? false;
  if (startsDark) await page.getByRole("button", { name: "Switch to light mode" }).click();
  await page.screenshot({ path: test.info().outputPath("m6-acceptance-desktop.png"), fullPage: true });
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await expect.poll(() => page.locator("html").getAttribute("class")).toContain("dark");
  await page.screenshot({ path: test.info().outputPath("m6-acceptance-dark.png"), fullPage: true });
  if (!startsDark) await page.getByRole("button", { name: "Switch to light mode" }).click();

  await page.getByRole("link", { name: "Upload dataset" }).first().click();
  await page.getByLabel("Dataset file").setInputFiles({
    name: "unsupported.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("not a dataset"),
  });
  await expect(page.getByRole("alert")).toContainText("Choose a .csv or .parquet file.");

  await page.getByLabel("Dataset file").setInputFiles({
    name: `m6-acceptance-${seed}.csv`,
    mimeType: "text/csv",
    buffer: csvBytes,
  });
  const uploadResponsePromise = page.waitForResponse(
    (response) => response.url().endsWith("/api/v1/datasets/upload") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Upload and queue ingestion" }).click();
  const uploadResponse = await uploadResponsePromise;
  expect(uploadResponse.status()).toBe(202);
  const upload = (await uploadResponse.json()) as {
    upload_id: string;
    sha256: string;
    size_bytes: number;
    ingestion_job: JobSnapshot;
  };
  expect(upload.sha256).toBe(csvSha256);
  expect(upload.size_bytes).toBe(csvBytes.byteLength);
  expect(upload.ingestion_job.status).toBe("QUEUED");
  await waitForSuccess(page, upload.ingestion_job.id, "ingest");
  await expect(page.getByText("SUCCEEDED", { exact: true }).first()).toBeVisible();

  await page.getByRole("link", { name: "Datasets", exact: true }).click();
  const datasetResponse = await apiJson<DatasetRecord[]>(page, "/datasets?limit=100");
  const dataset = datasetResponse.find(
    (item) => item.rows === EXPECTED_ROWS && item.columns === 3 && !previousHashes.has(item.dataset_hash),
  );
  expect(dataset, "this upload should register a fresh content identity").toBeDefined();
  expect(dataset!.schema_hash).toMatch(/^[0-9a-f]{64}$/);
  const datasetRow = page.locator("tr").filter({ hasText: dataset!.dataset_hash.slice(0, 14) });
  await expect(datasetRow).toBeVisible();
  await datasetRow.getByRole("link", { name: "Open →" }).click();
  await expect(page.getByText(dataset!.dataset_hash)).toBeVisible();
  expect(await page.locator("body").innerText()).toContain("256");

  await page.getByLabel("Target column").selectOption("target");
  await page.getByRole("button", { name: "Run target-aware EDA" }).click();
  await expect(page).toHaveURL(/eda=[0-9a-f]{32}/);
  const edaId = new URL(page.url()).searchParams.get("eda");
  expect(edaId).toBeTruthy();
  await waitForSuccess(page, edaId!, "eda");
  await expect(page.getByRole("heading", { name: "EDA report" })).toBeVisible({ timeout: 30_000 });
  const edaResult = await apiJson<ResultEnvelope>(page, `/results/eda/${edaId}`);
  expect(edaResult.job_id).toBe(edaId);
  expect((await apiJson<JobSnapshot>(page, `/jobs/${edaId}`)).kind).toBe("eda");
  expect(JSON.stringify(edaResult.artifact)).toContain(dataset!.dataset_hash);
  await expect(page.getByText(dataset!.dataset_hash).first()).toBeVisible();
  const edaArtifact = edaResult.artifact as EdaArtifact;
  expect(edaArtifact.dataset_hash).toBe(dataset!.dataset_hash);
  expect(edaArtifact.dataset_profile).toEqual({ rows: EXPECTED_ROWS, columns: 3 });
  const numericalEda = edaArtifact.results.find((result) => result.analyzer === "numerical");
  const qualityEda = edaArtifact.results.find((result) => result.analyzer === "quality");
  expect(numericalEda?.mode).toBe("STREAMING");
  const signalStats = numericalEda?.columns.signal as {
    mean: number;
    histogram: { counts: number[]; underflow: number; overflow: number };
  };
  expect(Number.isFinite(signalStats.mean)).toBe(true);
  expect(
    signalStats.histogram.counts.reduce((sum, count) => sum + count, 0) +
      signalStats.histogram.underflow +
      signalStats.histogram.overflow,
  ).toBe(EXPECTED_ROWS);
  const qualityDataset = qualityEda?.columns.__dataset__ as { rows: number; columns: number };
  expect(qualityDataset).toMatchObject({ rows: EXPECTED_ROWS, columns: 3 });
  await expect(page.locator(".result-block")).toContainText("signal");
  await expect(page.locator(".result-block")).toContainText("256");

  const riskAcknowledgment = page.getByRole("checkbox", {
    name: /I reviewed the flagged feature risks/,
  });
  if (await riskAcknowledgment.count()) await riskAcknowledgment.check();
  const planResponsePromise = page.waitForResponse(
    (response) => response.url().endsWith("/api/v1/plans") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Generate plan" }).click();
  const planResponse = await planResponsePromise;
  expect(planResponse.status()).toBe(202);
  const planJob = (await planResponse.json()) as JobSnapshot;
  await expect(page).toHaveURL(new RegExp(`/plans/${planJob.id}$`));
  await expect(page.getByText("Canonical identity")).toBeVisible({ timeout: 180_000 });
  const plan = await apiJson<PlanEnvelope>(page, `/plans/${planJob.id}`);
  const planIdentity = plan.plan_identity;
  expect(planIdentity).toMatch(/^[0-9a-f]{64}$/);
  const configuration = Object.values(plan.plan.configurations)[0];
  expect(configuration).toBeDefined();
  if (!configuration) throw new Error("The validated plan has no configuration");
  expect(configuration.problem.target).toBe("target");
  expect(configuration.problem.task).toBe("binary_classification");
  expect(configuration.model.seed).toBe(42);
  expect(configuration.split).toMatchObject({
    strategy: "stratified",
    seed: 42,
    train_fraction: 0.6,
    valid_fraction: 0.2,
    test_fraction: 0.2,
  });
  expect(configuration.budget).toMatchObject({ memory_gb: 2, threads: 1, time_minutes: 30 });
  expect(Object.keys(plan.plan.configurations)).toContain(configuration.model.name);
  await expect(page.getByText(planIdentity, { exact: true })).toBeVisible();

  await page.getByRole("tab", { name: "Decision Ledger" }).click();
  expect(plan.plan.decisions.length).toBeGreaterThan(0);
  const firstDecision = plan.plan.decisions[0]!;
  expect(firstDecision.evidence_reference).not.toBe("");
  expect(firstDecision.explanation).not.toBe("");
  expect(firstDecision.confidence).toBeGreaterThanOrEqual(0);
  expect(firstDecision.confidence).toBeLessThanOrEqual(1);
  const decisionCard = page.locator("details.decision-card").first();
  await decisionCard.locator("summary").click();
  await expect(decisionCard.locator(".decision-evidence")).toContainText(firstDecision.evidence_reference);
  await expect(decisionCard.locator(".decision-evidence")).toBeVisible();

  await expect(page.getByRole("button", { name: "Submit approved training" })).toHaveCount(0);
  const unapprovedTraining = await page.request.post(`${API}/plans/${planJob.id}/training`);
  expect(unapprovedTraining.status()).toBe(409);
  expect((await unapprovedTraining.json()).error.code).toBe("plan_not_approved");

  const validationResponsePromise = page.waitForResponse(
    (response) => response.url().endsWith(`/api/v1/plans/${planJob.id}/validate`) && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Validate plan" }).click();
  const validationResponse = await validationResponsePromise;
  expect(validationResponse.status()).toBe(202);
  const validationJob = (await validationResponse.json()) as JobSnapshot;
  await waitForSuccess(page, validationJob.id, "plan_validation");
  await expect(page.getByRole("button", { name: "Plan validated" })).toBeVisible();

  await page.getByRole("button", { name: "Review and approve" }).click();
  await expect(page.getByRole("dialog")).toContainText(planIdentity);
  await page.getByRole("checkbox", { name: /I reviewed the recommendation and approve/ }).check();
  const approvalResponsePromise = page.waitForResponse(
    (response) => response.url().endsWith(`/api/v1/plans/${planJob.id}/approve`) && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Approve this plan" }).click();
  const approvalResponse = await approvalResponsePromise;
  expect(approvalResponse.status()).toBe(202);
  const approvalJob = (await approvalResponse.json()) as JobSnapshot;
  await waitForSuccess(page, approvalJob.id, "plan_approval");
  await expect(page.getByText("Approved frozen configuration")).toBeVisible({ timeout: 30_000 });
  const approvedPlan = await apiJson<PlanEnvelope>(page, `/plans/${planJob.id}`);
  expect(approvedPlan.plan_identity).toBe(planIdentity);
  expect(approvedPlan.approval_status).toBe("approved");
  const expectedApprovalIdentity = createHash("sha256")
    .update(`glassbox-approval-v1:${planIdentity}`)
    .digest("hex");
  expect(approvedPlan.plan.approval.approval_identity).toBe(expectedApprovalIdentity);
  expect(approvedPlan.plan.approval.executable_hash).toBe(planIdentity);

  let trainingJob: JobSnapshot | undefined;
  const eventStreamRequests: Array<{
    url: string;
    headers: Promise<Record<string, string>>;
  }> = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (/^\/api\/v1\/jobs\/[^/]+\/events$/.test(url.pathname)) {
      eventStreamRequests.push({ url: request.url(), headers: request.allHeaders() });
    }
  });
  compose("pause", "worker");
  try {
    const trainingResponsePromise = page.waitForResponse(
      (response) =>
        response.url().endsWith(`/api/v1/plans/${planJob.id}/training`) &&
        response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "Submit approved training" }).click();
    const trainingResponse = await trainingResponsePromise;
    expect(trainingResponse.status()).toBe(202);
    const submittedTrainingJob = (await trainingResponse.json()) as JobSnapshot;
    trainingJob = submittedTrainingJob;
    await expect(page).toHaveURL(new RegExp(`/jobs/${submittedTrainingJob.id}$`));
    await expect(page.getByText("Live snapshot stream")).toBeVisible({
      timeout: 15_000,
    });
    await expect
      .poll(
        async () =>
          (await apiJson<JobSnapshot>(page, `/jobs/${submittedTrainingJob.id}`))
            .status,
        { timeout: 30_000, intervals: [200, 500, 1000] },
      )
      .toBe("QUEUED");
    await expect(page.getByText("QUEUED", { exact: true }).first()).toBeVisible();
    await expect
      .poll(() =>
        page.evaluate((jobId) => {
          const capture = window as Window & {
            __glassboxSseLastEventIds?: Record<string, string>;
          };
          return capture.__glassboxSseLastEventIds?.[jobId] ?? "";
        }, submittedTrainingJob.id),
      )
      .toMatch(new RegExp(`^${submittedTrainingJob.id}:`));

    // Keep this job queued while recreating the API so its durable SSE stream
    // stays nonterminal. This isolates EventSource reconnect/replay from model
    // runtime and ensures the browser has received an initial event ID first.
    compose("up", "-d", "--no-deps", "--force-recreate", "api");
    await waitForApi(page);
    await expect
      .poll(
        async () => {
          const matching = eventStreamRequests.filter((request) =>
            request.url.includes(
              `/api/v1/jobs/${submittedTrainingJob.id}/events`,
            ),
          );
          const lastEventId = await page.evaluate((jobId) => {
            const capture = window as Window & {
              __glassboxSseLastEventIds?: Record<string, string>;
            };
            return capture.__glassboxSseLastEventIds?.[jobId] ?? "";
          }, submittedTrainingJob.id);
          const headers = await Promise.all(
            matching.map((request) => request.headers),
          );
          return headers.some(
            (requestHeaders) =>
              requestHeaders["last-event-id"] === lastEventId,
          );
        },
        { timeout: 20_000, intervals: [250, 500, 1000] },
      )
      .toBe(true);
  } finally {
    compose("unpause", "worker");
  }
  if (!trainingJob) throw new Error("The approved training job was not submitted");
  await waitForSuccess(page, trainingJob.id, "training");
  await expect(page.getByText("SUCCEEDED", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Training result" })).toBeVisible({ timeout: 30_000 });
  const trainingResult = await apiJson<ResultEnvelope>(page, `/results/training/${trainingJob.id}`);
  expect(trainingResult.job_id).toBe(trainingJob.id);
  expect((await apiJson<JobSnapshot>(page, `/jobs/${trainingJob.id}`)).kind).toBe("training");
  expect(trainingResult.status.toLowerCase()).toBe("succeeded");
  expect(finiteNumbers(trainingResult.artifact).every(Number.isFinite)).toBe(true);
  const trainingMetrics = trainingResult.artifact as {
    test?: { accuracy?: number; roc_auc?: number };
    validation?: { accuracy?: number; roc_auc?: number };
  };
  expect(trainingMetrics.test).toBeDefined();
  if (!trainingMetrics.test) throw new Error("The training result has no test metrics");
  expect(Number.isFinite(trainingMetrics.test.accuracy)).toBe(true);
  expect(Number.isFinite(trainingMetrics.test.roc_auc)).toBe(true);
  expect(Number.isFinite(trainingMetrics.validation?.accuracy)).toBe(true);
  expect(Number.isFinite(trainingMetrics.validation?.roc_auc)).toBe(true);
  const trainingResultPanel = page
    .locator("section.result-panel")
    .filter({ has: page.getByRole("heading", { name: "Training result" }) });
  await expect(trainingResultPanel).toContainText(/roc auc/i);
  await expect(trainingResultPanel).toContainText(String(trainingMetrics.test.accuracy));

  await page.getByRole("tab", { name: "Package verification" }).click();
  await page.getByLabel("Verification request").selectOption("integrity");
  const verifyResponsePromise = page.waitForResponse(
    (response) => response.url().endsWith(`/api/v1/jobs/${trainingJob.id}/verify`) && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Queue verification" }).click();
  const verifyResponse = await verifyResponsePromise;
  expect(verifyResponse.status()).toBe(202);
  const verificationJob = (await verifyResponse.json()) as JobSnapshot;
  await waitForSuccess(page, verificationJob.id, "verification");
  await expect(page.getByRole("heading", { name: "Verification result" })).toBeVisible({ timeout: 30_000 });
  const verificationResult = await apiJson<ResultEnvelope>(page, `/results/verification/${verificationJob.id}`);
  expect(verificationResult.job_id).toBe(verificationJob.id);
  expect((await apiJson<JobSnapshot>(page, `/jobs/${verificationJob.id}`)).kind).toBe("verification");
  expect(verificationResult.verification_status).toBe("passed");
  expect(verificationResult.achieved_tier).toBe("integrity");
  const verificationArtifact = verificationResult.artifact as {
    requested_tier: string;
    package_identity: string;
    checks: { result: string }[];
  };
  expect(verificationArtifact.requested_tier).toBe("integrity");
  expect(verificationArtifact.checks.length).toBeGreaterThan(0);
  expect(verificationArtifact.checks.every((check) => check.result === "passed")).toBe(true);
  const verificationResultPanel = page
    .locator("section.result-panel")
    .filter({ has: page.getByRole("heading", { name: "Verification result" }) });
  await expect(verificationResultPanel).toContainText("integrity");
  await expect(verificationResultPanel).toContainText("passed");

  const packageIdentityScript = [
    "import hashlib, json, os, sys",
    "from pathlib import Path",
    "from glassbox.artifacts.package import verify_manifest",
    "from glassbox.orchestration.postgres_jobs import PostgreSQLJobQueue",
    "queue = PostgreSQLJobQueue.connect(os.environ['GLASSBOX_DATABASE_URL'], migrate=False)",
    "training = queue.get(sys.argv[1]); verification = queue.get(sys.argv[2])",
    "assert training is not None and verification is not None",
    "package = training.result['package_path']",
    "assert verification.payload['package_path'] == package",
    "assert verify_manifest(package) == []",
    "digest = hashlib.sha256((Path(package) / 'manifest.json').read_bytes()).hexdigest()",
    "print(json.dumps({'same_package': True, 'manifest_sha256': digest, 'integrity': 'verified'}))",
    "queue.close()",
  ].join("; ");
  const packageIdentity = JSON.parse(
    compose("exec", "-T", "worker", "python", "-c", packageIdentityScript, trainingJob.id, verificationJob.id),
  ) as { same_package: boolean; manifest_sha256: string; integrity: string };
  expect(packageIdentity).toMatchObject({ same_package: true, integrity: "verified" });
  expect(packageIdentity.manifest_sha256).toMatch(/^[0-9a-f]{64}$/);
  expect(verificationArtifact.package_identity).toBe(packageIdentity.manifest_sha256);

  await page.getByRole("link", { name: "Predictions", exact: true }).click();
  await page.getByLabel("Completed training jobs").selectOption(trainingJob.id);
  const invalidInput = "signal,unexpected\n0.2,1\n-0.5,0\n";
  await page.getByLabel("Upload CSV or Parquet").setInputFiles({
    name: `m6-invalid-prediction-${seed}.csv`,
    mimeType: "text/csv",
    buffer: Buffer.from(invalidInput),
  });
  await page.getByRole("button", { name: "Upload prediction input" }).click();
  await expect(page.getByText(/Raw upload ready/)).toBeVisible({ timeout: 30_000 });
  const badPredictionResponsePromise = page.waitForResponse(
    (response) => response.url().endsWith(`/api/v1/jobs/${trainingJob.id}/predict`) && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Submit prediction job" }).click();
  const badPredictionResponse = await badPredictionResponsePromise;
  expect(badPredictionResponse.status()).toBe(202);
  const badPredictionJob = (await badPredictionResponse.json()) as JobSnapshot;
  await expect
    .poll(async () => (await apiJson<JobSnapshot>(page, `/jobs/${badPredictionJob.id}`)).status, {
      timeout: JOB_TIMEOUTS.prediction,
      intervals: [200, 500, 1000, 2000],
    })
    .toBe("FAILED");
  await expect(page.getByText("FAILED", { exact: true }).first()).toBeVisible();
  expect((await apiJson<JobSnapshot>(page, `/jobs/${badPredictionJob.id}`)).failure_reason).not.toBeNull();
  expect(await page.locator("body").innerText()).not.toMatch(/Traceback|password=|postgresql:\/\//i);

  await page.goto("/predictions");
  await page.getByLabel("Completed training jobs").selectOption(trainingJob.id);
  const rawPredictionCsv = [
    "signal,context",
    "-0.9,0.1",
    "0.8,-0.2",
    "-0.4,-0.7",
    "0.7,0.6",
    "-0.1,0.9",
    "0.3,-0.8",
    "-0.8,-0.3",
    "0.95,0.05",
    "",
  ].join("\n");
  await page.getByLabel("Upload CSV or Parquet").setInputFiles({
    name: `m6-prediction-${seed}.csv`,
    mimeType: "text/csv",
    buffer: Buffer.from(rawPredictionCsv),
  });
  await page.getByRole("button", { name: "Upload prediction input" }).click();
  await expect(page.getByText(/Raw upload ready/)).toBeVisible({ timeout: 30_000 });
  const goodPredictionResponsePromise = page.waitForResponse(
    (response) => response.url().endsWith(`/api/v1/jobs/${trainingJob.id}/predict`) && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Submit prediction job" }).click();
  const goodPredictionResponse = await goodPredictionResponsePromise;
  expect(goodPredictionResponse.status()).toBe(202);
  const predictionJob = (await goodPredictionResponse.json()) as JobSnapshot;
  await waitForSuccess(page, predictionJob.id, "prediction");
  await expect(page.getByRole("heading", { name: "Prediction result" })).toBeVisible({ timeout: 30_000 });
  const predictionResult = await apiJson<ResultEnvelope>(page, `/results/prediction/${predictionJob.id}`);
  expect(predictionResult.job_id).toBe(predictionJob.id);
  expect((await apiJson<JobSnapshot>(page, `/jobs/${predictionJob.id}`)).kind).toBe("prediction");
  const predictionArtifact = predictionResult.artifact as {
    rows: Record<string, string>[];
    truncated: boolean;
  };
  expect(predictionArtifact.rows).toHaveLength(8);
  expect(predictionArtifact.truncated).toBe(false);
  expect(predictionArtifact.rows.every((row) => "prediction" in row)).toBe(true);
  expect(
    predictionArtifact.rows
      .map((row) => row.prediction)
      .every((value) => typeof value === "string" && ["negative", "positive"].includes(value)),
  ).toBe(true);
  expect(finiteNumbers(predictionArtifact).every(Number.isFinite)).toBe(true);
  const displayedPredictionValues = await page.locator(".result-panel .json-scalar").allTextContents();
  for (const prediction of ["negative", "positive"]) {
    const expectedCount = predictionArtifact.rows.filter((row) => row.prediction === prediction).length;
    const displayedCount = displayedPredictionValues.filter((value) => value === prediction).length;
    expect(displayedCount).toBe(expectedCount);
  }

  // Leave one EDA job queued, then cancel it through the browser. This proves
  // the UI request and durable queue state without a timing-sensitive race.
  compose("stop", "worker");
  await page.goto(`/datasets/${dataset!.dataset_hash}`);
  const queuedEdaPromise = page.waitForResponse(
    (response) => response.url().endsWith("/api/v1/jobs") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Run numerical + quality EDA" }).click();
  const queuedEdaResponse = await queuedEdaPromise;
  expect(queuedEdaResponse.status()).toBe(202);
  const queuedEda = (await queuedEdaResponse.json()) as JobSnapshot;
  await expect.poll(async () => (await apiJson<JobSnapshot>(page, `/jobs/${queuedEda.id}`)).status).toBe("QUEUED");
  await page.goto(`/jobs/${queuedEda.id}`);
  await page.getByRole("button", { name: "Cancel job" }).click();
  await page.getByRole("button", { name: "Request cancellation" }).click();
  await expect.poll(async () => (await apiJson<JobSnapshot>(page, `/jobs/${queuedEda.id}`)).status).toBe("CANCELLED");
  expect((await apiJson<JobSnapshot>(page, `/jobs/${queuedEda.id}`)).failure_reason).toBeNull();
  compose("start", "worker");

  const experiments = await apiJson<ExperimentRecord[]>(
    page,
    `/experiments?dataset_id=${dataset!.dataset_hash}&limit=100`,
  );
  const newExperiments = experiments.filter(
    (experiment) => !previousExperimentIds.has(experiment.id),
  );
  expect(newExperiments).toHaveLength(1);
  const experiment = newExperiments[0]!;
  expect(experiment.id).toMatch(/^EXP-\d{4}-\d{5}$/);
  expect(experiment.dataset_version_id).toBe(dataset!.id);
  expect(experiment.task).toBe("binary_classification");
  expect(experiment.seed).toBe(42);
  expect(experiment.status).not.toBe("");
  expect(await apiJson<ExperimentRecord>(page, `/experiments/${experiment.id}`)).toMatchObject({
    id: experiment.id,
    dataset_version_id: dataset!.id,
    task: "binary_classification",
    seed: 42,
  });

  await page.goto(`/experiments/${experiment.id}`);
  await page.getByRole("tab", { name: "Diagnostics" }).click();
  await expect(page.getByRole("heading", { name: "Model diagnostics" })).toBeVisible();
  for (const width of [375, 768, 1280, 1440, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await expect(page.getByRole("heading", { name: "Confusion matrix" })).toBeVisible();
    if (width === 375) {
      const tableRegions = await page.locator(".diagnostics-data-table-wrap").evaluateAll((elements) =>
        elements.map((element) => ({
          right: element.getBoundingClientRect().right,
          visible: element.clientWidth,
          content: element.scrollWidth,
          overflowX: getComputedStyle(element).overflowX,
        })),
      );
      expect(tableRegions.length).toBeGreaterThan(0);
      for (const region of tableRegions) {
        expect(region.right).toBeLessThanOrEqual(width);
        expect(region.content).toBeGreaterThanOrEqual(region.visible);
        expect(region.overflowX).toMatch(/auto|scroll/);
      }
      await page.screenshot({ path: test.info().outputPath("m6-diagnostics-mobile.png"), fullPage: true });
    }
    if (width === 1440) {
      await page.screenshot({ path: test.info().outputPath("m6-diagnostics-desktop.png"), fullPage: true });
    }
  }

  const allSuccessful = [upload.ingestion_job.id, edaId!, planJob.id, validationJob.id, approvalJob.id, trainingJob.id, verificationJob.id, predictionJob.id];
  expect(new Set(allSuccessful).size).toBe(allSuccessful.length);
  for (const id of allSuccessful) {
    expect((await apiJson<JobSnapshot>(page, `/jobs/${id}`)).status).toBe("SUCCEEDED");
  }

  const mobileSize = { width: 390, height: 844 };
  await page.setViewportSize(mobileSize);
  await page.goto("/predictions");
  await expect(page.getByRole("heading", { name: "Predictions" })).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: test.info().outputPath("m6-acceptance-mobile.png"), fullPage: true });
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(page.getByRole("navigation", { name: "Workspace navigation" }).getByRole("link", { name: "Datasets" })).toBeVisible();

  const composeEnabled = process.env.GLASSBOX_M6_RESTART_COMPOSE === "1";
  if (composeEnabled) {
    compose("restart", "api");
    await waitForApi(page);
    await page.goto(`/datasets/${dataset!.dataset_hash}`);
    await expect(page.getByText(dataset!.dataset_hash)).toBeVisible();
    await page.goto(`/jobs/${trainingJob.id}`);
    await expect(page.getByRole("heading", { name: "Training result" })).toBeVisible();
    await expect(page.getByText("SUCCEEDED", { exact: true }).first()).toBeVisible();

    compose("restart", "worker");
    compose("up", "-d", "--force-recreate", "postgres", "api", "worker", "web");
    await waitForApi(page);
    await waitForWeb(page);
    await page.goto(`/jobs/${verificationJob.id}`);
    await expect(page.getByRole("heading", { name: "Verification result" })).toBeVisible();
    await page.goto(`/jobs/${predictionJob.id}`);
    await expect(page.getByRole("heading", { name: "Prediction result" })).toBeVisible();
    const persistedPrediction = await apiJson<ResultEnvelope>(page, `/results/prediction/${predictionJob.id}`);
    expect(persistedPrediction.artifact).toEqual(predictionArtifact);
    const predictionResultPanel = page
      .locator("section.result-panel")
      .filter({ has: page.getByRole("heading", { name: "Prediction result" }) });
    await expect(predictionResultPanel).toContainText(String(predictionArtifact.rows[0]?.prediction));
    expect((await apiJson<DatasetRecord>(page, `/datasets/${dataset!.dataset_hash}`)).dataset_hash).toBe(dataset!.dataset_hash);
    for (const id of [trainingJob.id, verificationJob.id, predictionJob.id]) {
      expect((await apiJson<JobSnapshot>(page, `/jobs/${id}`)).status).toBe("SUCCEEDED");
    }
  }

  console.log(
    `[M6_ACCEPTANCE_EVIDENCE] ${JSON.stringify({
      seed,
      csv_sha256: csvSha256,
      dataset_hash: dataset!.dataset_hash,
      experiment_id: experiment.id,
      eda_job_id: edaId,
      plan_job_id: planJob.id,
      plan_identity: planIdentity,
      approval_identity: approvedPlan.plan.approval.approval_identity,
      training_job_id: trainingJob.id,
      verification_job_id: verificationJob.id,
      verification_tier: verificationArtifact.requested_tier,
      package_manifest_sha256: packageIdentity.manifest_sha256,
      prediction_job_id: predictionJob.id,
      prediction_rows: predictionArtifact.rows.length,
      invalid_prediction_status: (await apiJson<JobSnapshot>(page, `/jobs/${badPredictionJob.id}`)).status,
      cancelled_queued_job_id: queuedEda.id,
      compose_restart_verified: composeEnabled,
    })}`,
  );
});
