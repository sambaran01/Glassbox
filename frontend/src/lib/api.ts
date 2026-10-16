export type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

export type JobStatus =
  | "QUEUED"
  | "RUNNING"
  | "SUCCEEDED"
  | "FAILED"
  | "CANCELLED"
  | "TIMED_OUT";

export interface ProgressSnapshot {
  schema_version?: number;
  stage?: string;
  status?: string;
  completed_units?: number | null;
  total_units?: number | null;
  message?: string | null;
  timestamp?: string;
  attempt?: number;
}

export interface JobRecord {
  id: string;
  kind: string;
  status: JobStatus;
  created_at: string;
  updated_at: string;
  attempts: number;
  progress: ProgressSnapshot | null;
  failure_reason: string | null;
  cancel_requested: boolean;
  status_url?: string;
  events_url?: string;
  plan_url?: string;
}

export interface DatasetRecord {
  id: string;
  dataset_hash: string;
  schema_hash: string;
  rows: number;
  columns: number;
  size_bytes: number;
  name: string;
  created_at: string;
}

export interface ExperimentRecord {
  id: string;
  dataset_version_id: string;
  task: string;
  config_hash: string;
  status: string;
  seed: number;
  created_at: string;
  finished_at: string | null;
}

export interface ExperimentRun {
  id: string;
  experiment_id: string;
  model: string;
  rung: number | null;
  metrics_json: string;
  train_seconds: number | null;
  peak_rss_mb: number | null;
  status: string;
  created_at: string;
}

export interface PlanDecision {
  decision_id: string;
  ledger_run_id: string;
  ledger_sequence: number;
  evidence_reference: string;
  action: string;
  explanation: string;
  evidence_summary: Record<string, JsonValue>;
  confidence: number;
  alternatives: string[];
  override_eligible: boolean;
}

export interface PlanConfiguration {
  dataset_hash: string;
  schema_hash: string;
  problem: {
    target: string;
    task: string;
    primary_metric: string;
    metric_direction: string;
    classes: string[];
  };
  model: { name: string; params: Record<string, JsonValue>; seed: number };
  preprocessing: {
    included_columns: string[];
    excluded_columns: { name: string; reason: string }[];
    numeric_columns: string[];
    boolean_columns: string[];
    categorical_low_columns: string[];
    categorical_high_columns: string[];
    datetime_columns: string[];
  };
  training_mode: string;
  budget: { memory_gb: number; threads: number; time_minutes: number };
  split: Record<string, JsonValue>;
  cleaning: Record<string, JsonValue> | null;
  feature_engineering: Record<string, JsonValue> | null;
}

export interface PlanDocument {
  schema_version: number;
  dataset: {
    reference: string;
    fingerprint: string;
    schema_fingerprint: string;
    columns: string[];
  };
  configurations: Record<string, PlanConfiguration>;
  suggested_configurations: Record<string, PlanConfiguration>;
  decisions: PlanDecision[];
  overrides: {
    field: string;
    previous_value: JsonValue;
    new_value: JsonValue;
    reason: string;
  }[];
  approval: {
    status: "pending" | "approved";
    approval_identity: string | null;
    executable_hash: string | null;
    actor: string | null;
  };
}

export interface PlanEnvelope {
  plan_id: string;
  job_status: JobStatus;
  plan_identity: string;
  approval_status: "pending" | "approved";
  dataset_fingerprint: string;
  schema_fingerprint: string;
  configurations: string[];
  plan: PlanDocument;
}

export interface UploadResult {
  upload_id: string;
  sha256: string;
  size_bytes: number;
  ingestion_job: JobRecord;
}

export interface ResultRecord {
  job_id: string;
  kind?: string;
  schema_version?: number;
  operation?: string;
  status?: string;
  attempt?: number;
  wall_seconds?: number;
  peak_rss_mb?: number;
  verification_status?: string;
  achieved_tier?: string | null;
  artifact?: JsonValue;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...init.headers },
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError("The Glassbox service could not be reached.", 0, "network_error");
  }
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const errorBody =
      typeof body === "object" && body !== null && "error" in body
        ? (body as { error: { code?: string; message?: string; details?: unknown } }).error
        : undefined;
    throw new ApiError(
      errorBody?.message ?? `Request failed (${response.status}).`,
      response.status,
      errorBody?.code ?? "request_failed",
      errorBody?.details,
    );
  }
  return (await response.json()) as T;
}

function jsonBody(value: unknown): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) };
}

export const api = {
  health: (signal?: AbortSignal) => request<{ status: string; service: string }>("/api/v1/health", { signal }),
  ready: (signal?: AbortSignal) => request<{ status: string; queue: string }>("/api/v1/ready", { signal }),
  jobs: (signal?: AbortSignal) => request<JobRecord[]>("/api/v1/jobs?limit=100", { signal }),
  job: (id: string, signal?: AbortSignal) => request<JobRecord>(`/api/v1/jobs/${encodeURIComponent(id)}`, { signal }),
  cancelJob: (id: string) => request<JobRecord>(`/api/v1/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
  submitJob: (kind: string, payload: Record<string, unknown>) => request<JobRecord>("/api/v1/jobs", jsonBody({ kind, payload })),
  datasets: (signal?: AbortSignal) => request<DatasetRecord[]>("/api/v1/datasets?limit=100", { signal }),
  dataset: (id: string, signal?: AbortSignal) => request<DatasetRecord>(`/api/v1/datasets/${encodeURIComponent(id)}`, { signal }),
  experiments: (signal?: AbortSignal) => request<ExperimentRecord[]>("/api/v1/experiments?limit=100", { signal }),
  experiment: (id: string, signal?: AbortSignal) => request<ExperimentRecord>(`/api/v1/experiments/${encodeURIComponent(id)}`, { signal }),
  experimentRuns: (id: string, signal?: AbortSignal) => request<ExperimentRun[]>(`/api/v1/experiments/${encodeURIComponent(id)}/runs?limit=100`, { signal }),
  createPlan: (datasetPrefix: string, target: string, excludeColumns: string[] = []) => request<JobRecord>("/api/v1/plans", jsonBody({ dataset_prefix: datasetPrefix, target, exclude_columns: excludeColumns })),
  plan: (id: string, signal?: AbortSignal) => request<PlanEnvelope>(`/api/v1/plans/${encodeURIComponent(id)}`, { signal }),
  validatePlan: (id: string) => request<JobRecord>(`/api/v1/plans/${encodeURIComponent(id)}/validate`, { method: "POST" }),
  approvePlan: (id: string, identity: string) => request<JobRecord>(`/api/v1/plans/${encodeURIComponent(id)}/approve`, jsonBody({ plan_identity: identity })),
  train: (id: string) => request<JobRecord>(`/api/v1/plans/${encodeURIComponent(id)}/training`, { method: "POST" }),
  verify: (id: string, body: { tier?: "T1" | "T2" | "T3"; execute_generated_code?: boolean; dataset?: string }) => request<JobRecord>(`/api/v1/jobs/${encodeURIComponent(id)}/verify`, jsonBody(body)),
  predict: (trainingJobId: string, uploadId: string) => request<JobRecord>(`/api/v1/jobs/${encodeURIComponent(trainingJobId)}/predict`, { method: "POST", headers: { "X-Glassbox-Upload-ID": uploadId } }),
  result: (kind: "eda" | "training" | "verification" | "prediction", id: string, signal?: AbortSignal) => request<ResultRecord>(`/api/v1/results/${kind}/${encodeURIComponent(id)}`, { signal }),
  uploadDataset: (file: File, onProgress: (loaded: number, total: number) => void, signal?: AbortSignal) => uploadDataset(file, onProgress, signal),
};

function uploadDataset(
  file: File,
  onProgress: (loaded: number, total: number) => void,
  signal?: AbortSignal,
): Promise<UploadResult> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const form = new FormData();
    form.append("file", file, file.name);
    xhr.open("POST", `${API_BASE}/api/v1/datasets/upload`);
    xhr.responseType = "json";
    xhr.setRequestHeader("Accept", "application/json");
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded, event.total);
    };
    xhr.onerror = () => reject(new ApiError("The Glassbox service could not be reached.", 0, "network_error"));
    xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(xhr.response as UploadResult);
        return;
      }
      const body = xhr.response as { error?: { code?: string; message?: string; details?: unknown } } | null;
      reject(new ApiError(body?.error?.message ?? `Upload failed (${xhr.status}).`, xhr.status, body?.error?.code ?? "upload_failed", body?.error?.details));
    };
    signal?.addEventListener("abort", () => xhr.abort(), { once: true });
    xhr.send(form);
  });
}

export function eventStreamUrl(id: string): string {
  return `${API_BASE}/api/v1/jobs/${encodeURIComponent(id)}/events`;
}
