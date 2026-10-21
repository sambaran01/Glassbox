# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: m6-final-acceptance.spec.ts >> M6 v1 browser acceptance completes the real PostgreSQL-backed Glassbox workflow
- Location: e2e/m6-final-acceptance.spec.ts:187:1

# Error details

```
Error: expect(received).toBe(expected) // Object.is equality

Expected: "SUCCEEDED"
Received: "FAILED"

Call Log:
- Timeout 300000ms exceeded while waiting on the predicate
```

# Page snapshot

```yaml
- generic [ref=e2]:
  - link "Skip to content" [ref=e3] [cursor=pointer]:
    - /url: "#main-content"
  - generic [ref=e4]:
    - complementary "Workspace navigation" [ref=e5]:
      - link "Glassbox workspace overview" [ref=e6] [cursor=pointer]:
        - /url: /workspace
        - img "Glassbox" [ref=e8]
        - generic [ref=e9]:
          - strong [ref=e10]: GLASSBOX
          - generic [ref=e11]: See the Data. Understand the Decisions.
      - link "New Project" [ref=e12] [cursor=pointer]:
        - /url: /projects
      - generic [ref=e16]: WORKSPACE
      - navigation "Main navigation" [ref=e17]:
        - link "Datasets" [ref=e18] [cursor=pointer]:
          - /url: /datasets
        - link "Experiments" [ref=e22] [cursor=pointer]:
          - /url: /experiments
        - link "Model Registry" [ref=e26] [cursor=pointer]:
          - /url: /models
        - link "Reports" [ref=e30] [cursor=pointer]:
          - /url: /reports
      - generic [ref=e34]: EXECUTION
      - navigation "Execution navigation" [ref=e35]:
        - link "Jobs" [ref=e36] [cursor=pointer]:
          - /url: /jobs
        - link "Predictions" [ref=e40] [cursor=pointer]:
          - /url: /predictions
      - generic [ref=e44]:
        - link "Settings" [ref=e45] [cursor=pointer]:
          - /url: /settings
        - link "Documentation" [ref=e49] [cursor=pointer]:
          - /url: /documentation
        - generic [ref=e53]:
          - strong [ref=e54]: Transparent ML
          - generic [ref=e55]: for real data.
        - generic [ref=e56]: Local service
        - generic [ref=e58]: M6 · service preview
        - generic [ref=e59]:
          - text: Uicons by
          - link "Flaticon" [ref=e60] [cursor=pointer]:
            - /url: https://www.flaticon.com/uicons
          - text: ·
          - link "About Glassbox" [ref=e61] [cursor=pointer]:
            - /url: /welcome
    - generic [ref=e62]:
      - banner [ref=e63]:
        - generic [ref=e64]:
          - button "Collapse sidebar" [ref=e65] [cursor=pointer]
          - navigation "Breadcrumb" [ref=e68]:
            - list [ref=e69]:
              - listitem [ref=e70]:
                - link "Workspace" [ref=e71] [cursor=pointer]:
                  - /url: /workspace
              - listitem [ref=e72]:
                - link "Jobs" [ref=e75] [cursor=pointer]:
                  - /url: /jobs
              - listitem [ref=e76]:
                - generic [ref=e79]: 8c2064af7c…
        - generic [ref=e80]:
          - button "Search datasets, experiments, and jobs" [ref=e81] [cursor=pointer]:
            - generic [ref=e84]: Search records…
          - button "Switch to light mode" [pressed] [ref=e85] [cursor=pointer]
      - main [ref=e88]:
        - generic [ref=e89]:
          - generic [ref=e90]:
            - generic [ref=e91]: EXECUTION / JOB
            - heading "Training" [level=1] [ref=e92]
            - paragraph [ref=e93]: Live status is updated from durable worker snapshots. Disconnected progress snapshots may be coalesced.
          - link "All jobs" [ref=e95] [cursor=pointer]:
            - /url: /jobs
        - generic [ref=e96]:
          - generic [ref=e97]:
            - heading "Execution status" [level=2] [ref=e98]
            - generic [ref=e99]: FAILED
          - generic [ref=e101]:
            - generic [ref=e102]:
              - generic [ref=e103]:
                - generic [ref=e104]: Job ID
                - code [ref=e105]: 8c2064af7cd04ca398dac778a3402752
              - generic [ref=e106]:
                - generic [ref=e107]: Operation
                - strong [ref=e108]: training
              - generic [ref=e109]:
                - generic [ref=e110]: Attempts
                - strong [ref=e111]: "1"
              - generic [ref=e112]:
                - generic [ref=e113]: Created
                - strong [ref=e114]: Oct 20, 2026, 7:33 AM
              - generic [ref=e115]:
                - generic [ref=e116]: Last updated
                - strong [ref=e117]: Oct 20, 2026, 7:33 AM
              - generic [ref=e118]:
                - generic [ref=e119]: Progress connection
                - strong [ref=e120]: Latest durable snapshot
            - generic [ref=e121]:
              - generic [ref=e122]: "!"
              - generic [ref=e123]:
                - strong [ref=e124]: failed
                - paragraph [ref=e125]: The queue has not recorded a progress message for this stage.
            - generic [ref=e126]:
              - strong [ref=e127]: Failure reason
              - paragraph [ref=e128]: TRAINER ERROR
              - generic [ref=e129]: The API exposes the stable failure category for this job. Internal exception details and paths are not returned.
        - generic [ref=e130]:
          - heading "Training artifacts" [level=2] [ref=e132]
          - generic [ref=e133]:
            - paragraph [ref=e134]: Files are read from this job’s persisted result. Training package files are checked against their manifest before access. Integrity confirms file identity, not model quality or leakage-free features.
            - generic [ref=e135]:
              - heading "No downloadable artifacts" [level=3] [ref=e136]
              - paragraph [ref=e137]: This completed job does not have a supported persisted artifact.
  - region "Notifications alt+T"
```

# Test source

```ts
  38  |   approval_status: string;
  39  |   plan: {
  40  |     configurations: Record<string, PlanConfiguration>;
  41  |     decisions: {
  42  |       evidence_reference: string;
  43  |       explanation: string;
  44  |       confidence: number;
  45  |       evidence_summary: Record<string, unknown>;
  46  |     }[];
  47  |     approval: { approval_identity: string | null; executable_hash: string | null };
  48  |   };
  49  | }
  50  | 
  51  | interface ResultEnvelope {
  52  |   job_id: string;
  53  |   status: string;
  54  |   verification_status?: string;
  55  |   achieved_tier?: string | null;
  56  |   artifact: unknown;
  57  | }
  58  | 
  59  | interface EdaArtifact {
  60  |   dataset_hash: string;
  61  |   dataset_profile: { rows: number; columns: number };
  62  |   results: {
  63  |     analyzer: string;
  64  |     mode: string;
  65  |     columns: Record<string, unknown>;
  66  |   }[];
  67  | }
  68  | 
  69  | interface ExperimentRecord {
  70  |   id: string;
  71  |   dataset_version_id: string;
  72  |   task: string;
  73  |   seed: number;
  74  |   status: string;
  75  | }
  76  | 
  77  | const API = "http://127.0.0.1:8000/api/v1";
  78  | const BASE_SEED = 20261016;
  79  | const EXPECTED_ROWS = 256;
  80  | const JOB_TIMEOUTS: Record<string, number> = {
  81  |   ingest: 180_000,
  82  |   eda: 180_000,
  83  |   plan: 180_000,
  84  |   plan_validation: 180_000,
  85  |   plan_approval: 180_000,
  86  |   training: 300_000,
  87  |   verification: 180_000,
  88  |   prediction: 180_000,
  89  | };
  90  | 
  91  | function acceptanceCsv(seed: number): string {
  92  |   let state = seed >>> 0;
  93  |   const draw = () => {
  94  |     state = (Math.imul(1664525, state) + 1013904223) >>> 0;
  95  |     return state / 0x1_0000_0000;
  96  |   };
  97  |   const rows = ["signal,context,target"];
  98  |   for (let index = 0; index < EXPECTED_ROWS; index += 1) {
  99  |     const signal = Number((draw() * 2 - 1).toFixed(6));
  100 |     const context = Number((draw() * 2 - 1).toFixed(6));
  101 |     const target = signal + 0.45 * context > 0 ? "positive" : "negative";
  102 |     rows.push(`${signal},${context},${target}`);
  103 |   }
  104 |   return `${rows.join("\n")}\n`;
  105 | }
  106 | 
  107 | function seedForRun(): number {
  108 |   const override = process.env.GLASSBOX_M6_ACCEPTANCE_SEED;
  109 |   if (override) {
  110 |     const seed = Number(override);
  111 |     if (!Number.isInteger(seed) || seed < 0 || seed > 0xffff_ffff) {
  112 |       throw new Error("GLASSBOX_M6_ACCEPTANCE_SEED must be a uint32");
  113 |     }
  114 |     return seed;
  115 |   }
  116 |   const suffix = Number.parseInt(randomUUID().replaceAll("-", "").slice(-8), 16);
  117 |   return (BASE_SEED ^ suffix) >>> 0;
  118 | }
  119 | 
  120 | async function apiJson<T>(page: Page, path: string): Promise<T> {
  121 |   const response = await page.request.get(`${API}${path}`);
  122 |   expect(response.status(), `${path} should be available`).toBe(200);
  123 |   return (await response.json()) as T;
  124 | }
  125 | 
  126 | async function waitForSuccess(page: Page, id: string, kind: string): Promise<JobSnapshot> {
  127 |   const observed = new Set<string>();
  128 |   let last: JobSnapshot | undefined;
  129 |   await expect
  130 |     .poll(
  131 |       async () => {
  132 |         last = await apiJson<JobSnapshot>(page, `/jobs/${id}`);
  133 |         observed.add(last.status);
  134 |         return last.status;
  135 |       },
  136 |       { timeout: JOB_TIMEOUTS[kind] ?? 180_000, intervals: [200, 500, 1000, 2000] },
  137 |     )
> 138 |     .toBe("SUCCEEDED");
      |      ^ Error: expect(received).toBe(expected) // Object.is equality
  139 |   expect(last?.failure_reason).toBeNull();
  140 |   return { ...last!, progress: last!.progress };
  141 | }
  142 | 
  143 | function finiteNumbers(value: unknown): number[] {
  144 |   if (typeof value === "number") return [value];
  145 |   if (Array.isArray(value)) return value.flatMap(finiteNumbers);
  146 |   if (typeof value === "object" && value !== null) {
  147 |     return Object.values(value).flatMap(finiteNumbers);
  148 |   }
  149 |   return [];
  150 | }
  151 | 
  152 | function compose(...args: string[]): string {
  153 |   const root = resolve(process.cwd(), "..");
  154 |   const result = spawnSync(
  155 |     "docker",
  156 |     ["compose", "--profile", "web", ...args],
  157 |     { cwd: root, encoding: "utf8", timeout: 180_000, env: process.env },
  158 |   );
  159 |   if (result.error || result.status !== 0) {
  160 |     throw new Error(
  161 |       `docker compose ${args.join(" ")} failed: ${result.error?.message ?? result.stderr ?? result.stdout}`,
  162 |     );
  163 |   }
  164 |   return result.stdout;
  165 | }
  166 | 
  167 | async function waitForApi(page: Page): Promise<void> {
  168 |   await expect
  169 |     .poll(
  170 |       async () => {
  171 |         try {
  172 |           return (await page.request.get(`${API}/ready`)).status();
  173 |         } catch {
  174 |           // A restart can close an in-flight TCP connection. Retry readiness
  175 |           // until the new API process accepts requests.
  176 |           return 0;
  177 |         }
  178 |       },
  179 |       {
  180 |       timeout: 120_000,
  181 |       intervals: [500, 1000, 2000],
  182 |       },
  183 |     )
  184 |     .toBe(200);
  185 | }
  186 | 
  187 | test("M6 v1 browser acceptance completes the real PostgreSQL-backed Glassbox workflow", async ({ page }) => {
  188 |   test.setTimeout(600_000);
  189 |   await page.addInitScript(() => {
  190 |     const nativeAdd = EventSource.prototype.addEventListener;
  191 |     EventSource.prototype.addEventListener = function (
  192 |       type: string,
  193 |       listener: EventListenerOrEventListenerObject,
  194 |       options?: boolean | AddEventListenerOptions,
  195 |     ) {
  196 |       if (type !== "snapshot") {
  197 |         return nativeAdd.call(this, type, listener, options);
  198 |       }
  199 |       const wrapped: EventListener = (event) => {
  200 |         const jobId = new URL(this.url).pathname.match(
  201 |           /^\/api\/v1\/jobs\/([^/]+)\/events$/,
  202 |         )?.[1];
  203 |         const message = event as MessageEvent<string>;
  204 |         if (jobId && message.lastEventId) {
  205 |           const capture = window as Window & {
  206 |             __glassboxSseLastEventIds?: Record<string, string>;
  207 |           };
  208 |           capture.__glassboxSseLastEventIds ??= {};
  209 |           capture.__glassboxSseLastEventIds[jobId] = message.lastEventId;
  210 |         }
  211 |         if (typeof listener === "function") listener.call(this, event);
  212 |         else listener.handleEvent(event);
  213 |       };
  214 |       return nativeAdd.call(this, type, wrapped, options);
  215 |     };
  216 |   });
  217 |   const seed = seedForRun();
  218 |   const csv = acceptanceCsv(seed);
  219 |   const csvBytes = Buffer.from(csv, "utf8");
  220 |   const csvSha256 = createHash("sha256").update(csvBytes).digest("hex");
  221 |   const beforeDatasets = await apiJson<DatasetRecord[]>(page, "/datasets?limit=100");
  222 |   const previousHashes = new Set(beforeDatasets.map((dataset) => dataset.dataset_hash));
  223 |   const beforeExperiments = await apiJson<ExperimentRecord[]>(page, "/experiments?limit=100");
  224 |   const previousExperimentIds = new Set(beforeExperiments.map((experiment) => experiment.id));
  225 |   test.info().annotations.push({ type: "acceptance-seed", description: String(seed) });
  226 | 
  227 |   await page.goto("/workspace");
  228 |   await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  229 |   const startsDark = (await page.locator("html").getAttribute("class"))?.split(/\s+/).includes("dark") ?? false;
  230 |   if (startsDark) await page.getByRole("button", { name: "Switch to light mode" }).click();
  231 |   await page.screenshot({ path: test.info().outputPath("m6-acceptance-desktop.png"), fullPage: true });
  232 |   await page.getByRole("button", { name: "Switch to dark mode" }).click();
  233 |   await expect.poll(() => page.locator("html").getAttribute("class")).toContain("dark");
  234 |   await page.screenshot({ path: test.info().outputPath("m6-acceptance-dark.png"), fullPage: true });
  235 |   if (!startsDark) await page.getByRole("button", { name: "Switch to light mode" }).click();
  236 | 
  237 |   await page.getByRole("link", { name: "Upload dataset" }).first().click();
  238 |   await page.getByLabel("Dataset file").setInputFiles({
```