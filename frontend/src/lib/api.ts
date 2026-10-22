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
  report_url?: string;
  payload?: Record<string, JsonValue>;
  artifact_trust?: ArtifactTrustDocument;
}

export type ArtifactTrustStatus =
  | "Verified"
  | "Superseded"
  | "Invalidated"
  | "Unverified";

export interface ArtifactTrustEvent {
  event_id: string;
  schema_version: 1;
  training_job_id: string;
  project_id: string | null;
  status: Exclude<ArtifactTrustStatus, "Unverified">;
  reason_code: string;
  dataset_fingerprint: string;
  plan_identity: string;
  package_manifest_sha256: string;
  evidence: Record<string, JsonValue>;
  evidence_sha256: string;
  created_at: string;
}

export interface ArtifactTrustDocument {
  status: ArtifactTrustStatus;
  eligible_for_analysis: boolean;
  evidence_integrity: "absent" | "present" | "invalid";
  events: ArtifactTrustEvent[];
  evidence_sha256: string[];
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
  schema?: DatasetColumn[];
  schema_status?: "available" | "unavailable" | "too_large";
}

export interface DatasetColumn {
  name: string;
  logical_type: string;
  nullable: boolean | null;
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

export interface ProjectRecord {
  id: string;
  name: string;
  dataset_version_id: string;
  dataset_hash: string;
  dataset_name: string;
  rows: number;
  columns: number;
  size_bytes: number;
  target: string | null;
  schema_hash?: string;
  current_plan_id?: string | null;
  current_plan_identity?: string | null;
  current_plan_revision_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectPlanOption {
  plan_id: string;
  plan_identity: string;
  approval_status: "pending" | "approved";
  target: string | null;
  task: string;
  source: "generated" | "leakage_revision";
  decision_id?: string;
  created_at: string;
}

export interface ProjectPlanList {
  items: ProjectPlanOption[];
  total: number;
  current_plan_id: string | null;
  current_plan_identity: string | null;
}

export interface ProjectPlanEnvelope {
  selected?: boolean;
  plan_id: string;
  plan_identity: string;
  revision_id: string | null;
  approval_status: "pending" | "approved";
  target?: string;
  task?: string;
  plan: PlanDocument;
}

export type ProjectCurrentPlan =
  | { selected: false; project_id: string }
  | (ProjectPlanEnvelope & { selected: true; project_id: string });

export interface LeakageFinding {
  schema_version: number;
  finding_id: string;
  dataset_fingerprint: string;
  schema_fingerprint: string;
  target: string;
  task: string;
  detector: string;
  detector_version: string;
  status: "confirmed" | "strongly_suspected" | "requires_domain_review" | "inconclusive";
  severity: "critical" | "high" | "medium" | "informational";
  columns: string[];
  evidence: Record<string, JsonValue>;
  sampling_strategy: string;
  sample_size: number;
  verification_scope: string;
  rows_checked: number;
  resource_usage: Record<string, number>;
  limitations: string[];
  explanation: string;
  suggested_actions: string[];
  requires_approval: boolean;
}

export interface LeakageCoverage {
  detector: string;
  detector_version: string;
  status: "passed" | "findings" | "skipped" | "unsupported" | "incomplete" | "failed";
  rows_examined: number;
  columns_examined: number;
  candidates_examined: number;
  reason: string | null;
  measurements: Record<string, number>;
}

export interface LeakageTrainingRun {
  training_job_id: string;
  created_at: string;
  plan_identity: string;
  dataset_fingerprint: string;
  split_identity: string;
  generator_backend: "legacy-v1" | "plan-aware-v2";
  pipeline_event_count: number;
}

export interface LeakageTrainingRunsResult {
  plan_id: string;
  plan_identity: string;
  items: LeakageTrainingRun[];
  unsupported_successful_runs: number;
  results_limited: boolean;
  candidate_limit: number;
}

export interface LeakageScanSummary {
  job: JobRecord;
  dataset_fingerprint?: string;
  schema_fingerprint?: string;
  target?: string;
  task?: string;
  plan_id?: string | null;
  plan_identity?: string | null;
  scanner_version?: string;
  finding_count?: number;
  confirmed_count?: number;
  suspected_count?: number;
  inconclusive_count?: number;
  checks_passed?: number;
  checks_incomplete?: number;
  checks_unsupported?: number;
  checks_failed?: number;
  coverage_complete?: boolean;
  split_identity?: string | null;
  verification_provenance?: Record<string, JsonValue>;
  coverage_status?: string;
}

export interface LeakageDecision {
  schema_version: number;
  decision_id: string;
  project_id: string;
  dataset_fingerprint: string;
  scan_id: string;
  finding_id: string;
  artifact_manifest_sha256: string;
  decision: "exclude_features" | "dismiss" | "acknowledge" | "expected";
  selected_columns: string[];
  reason: string | null;
  base_plan_identity: string;
  proposed_plan_identity: string | null;
  proposed_plan_path: string | null;
  added_exclusions: string[];
  removed_predictors: string[];
  plan_changes: Record<string, JsonValue>[];
  ledger_run_id: string;
  ledger_sequence: number;
  requires_approval: boolean;
  created_at: string;
}

export interface LeakagePlanPreview {
  schema_version: number;
  project_id: string;
  scan_id: string;
  finding_id: string;
  base_plan_identity: string;
  proposed_plan_identity: string;
  selected_columns: string[];
  changes: Record<string, JsonValue>[];
  requires_approval: true;
}

export interface LeakagePlanRevision {
  decision: LeakageDecision;
  plan_id: string;
  plan_identity: string;
  approval_status: "pending" | "approved";
  approval_identity: string | null;
  plan_diff: {
    base_plan: string;
    proposed_plan: string;
    changes: Record<string, JsonValue>[];
    requires_approval: true;
  };
  plan: PlanDocument;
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
  dataset?: IngestionResultDataset | null;
  dataset_status?: "available" | "unavailable";
  dataset_message?: string;
}

export interface FailureAnalysisOptions {
  schema_version: 1;
  policy_version: string;
  experiment_id: string;
  training_job_id: string;
  package_manifest_sha256: string;
  model_name?: string;
  estimator_class?: string | null;
  task?: "binary_classification" | "multiclass_classification" | "regression";
  target_name?: string;
  dataset_fingerprint?: string;
  schema_fingerprint?: string;
  approved_plan_sha256?: string | null;
  model_sha256?: string | null;
  split_identity?: string | null;
  split_assignments_sha256?: string | null;
  evaluation_partition?: "validation";
  prediction_rows?: number;
  validation_partition_rows?: number;
  eligible_features: string[];
  eligible_feature_count: number;
  excluded_feature_count: number;
  feature_selection_limit: number;
  supported: true;
  artifact_trust: ArtifactTrustDocument;
}

export interface FailureAnalysisClassMetric {
  label: JsonValue;
  support: number;
  predicted_count: number;
  true_positive: number;
  errors: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
}

export interface FailureAnalysisCohort {
  finding_id: string;
  dimensions: {
    feature: string;
    kind: string;
    value?: JsonValue;
    lower?: number;
    upper?: number;
    upper_inclusive?: boolean;
  }[];
  metric: string;
  cohort_rows: number;
  evaluation_fraction: number;
  performance: number;
  complement_rows: number;
  complement_performance: number;
  overall_baseline: number;
  absolute_difference: number;
  relative_difference: number | null;
  performance_interval_95: number[];
  complement_interval_95: number[];
  difference_interval_95: number[];
  minimum_support_met: boolean;
  p_value: number | null;
  adjusted_p_value: number | null;
  statistical_status: string;
  evidence_kind: string;
  description: string;
  representative_evaluation_row_ids: string[];
}

export interface FailureAnalysisReport {
  schema_version: 1;
  evidence_identity: Record<string, JsonValue>;
  analysis_config: Record<string, JsonValue>;
  task: "binary_classification" | "multiclass_classification" | "regression";
  global_metrics: Record<string, JsonValue>;
  class_analysis: FailureAnalysisClassMetric[];
  regression_analysis: Record<string, JsonValue> | null;
  confidence_analysis: Record<string, JsonValue>;
  cohort_findings: FailureAnalysisCohort[];
  representative_failures: {
    evaluation_row_id: string;
    source_row_id: number;
    evaluation_position: number;
    actual: JsonValue;
    predicted: JsonValue;
    reason: string;
    confidence: number | null;
    absolute_error: number | null;
    cohort_finding_id: string | null;
  }[];
  limitations: string[];
  provenance: Record<string, JsonValue>;
  report_hash: string;
}

export interface FailureAnalysisJobList {
  items: JobRecord[];
  total: number;
}

export interface ModelComparisonRow {
  source_row_id: number;
  baseline_evaluation_row_id: string;
  candidate_evaluation_row_id: string;
  baseline_evaluation_position: number;
  candidate_evaluation_position: number;
  actual: JsonValue;
  baseline_prediction: JsonValue;
  candidate_prediction: JsonValue;
  transition: string;
  baseline_probabilities: { label: JsonValue; probability: number }[] | null;
  candidate_probabilities: { label: JsonValue; probability: number }[] | null;
  baseline_absolute_error: number | null;
  candidate_absolute_error: number | null;
  improvement: number | null;
  residual_delta_candidate_minus_baseline: number | null;
  segment_ids: string[];
}

export interface ModelComparisonReport {
  schema_version: 1;
  version: "glassbox.model-comparison/1";
  baseline: Record<string, JsonValue>;
  candidate: Record<string, JsonValue>;
  task: "binary_classification" | "multiclass_classification" | "regression" | "mixed";
  compatibility: {
    outcome: "compatible_paired" | "compatible_aggregate_only" | "incompatible" | "unsupported";
    reason_codes: string[];
    explanations: string[];
    baseline_only_rows: number;
    candidate_only_rows: number;
    aligned_rows: number;
    disclosures: string[];
  };
  aggregate_metrics: Record<string, JsonValue> | null;
  classification: Record<string, JsonValue> | null;
  regression: Record<string, JsonValue> | null;
  segments: Record<string, JsonValue>;
  metric_definitions: Record<string, string>;
  rows: ModelComparisonRow[];
  alignment_sha256: string | null;
  row_index_sha256: string | null;
  report_sha256: string;
  limitations: string[];
}

export interface ModelComparisonJobList {
  items: JobRecord[];
  total: number;
}

export interface ModelComparisonRun extends JobRecord {
  experiment_id: string;
}

export interface ModelComparisonRunList {
  items: ModelComparisonRun[];
  total: number;
}

export interface ModelComparisonRowsPage {
  job_id: string;
  report_sha256: string;
  transition: string | null;
  segment_id: string | null;
  sort_by: string;
  direction: "asc" | "desc";
  offset: number;
  limit: number;
  total: number;
  items: ModelComparisonRow[];
}

export interface IngestionResultDataset {
  id: string;
  dataset_hash: string;
  schema_hash: string;
  name: string;
  rows: number;
  columns: number;
  format: string;
  source_size_bytes: number;
  stored_size_bytes: number;
  schema: { name: string; logical_type: string; nullable: boolean | null }[];
  schema_truncated: boolean;
  warnings: string[];
  ingestion_decisions: Record<string, JsonValue>[];
}

export interface JobArtifact {
  id: string;
  label: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  identity_sha256: string | null;
  available?: boolean;
  unavailable_message?: string | null;
  download_url: string;
}

export interface JobArtifactList {
  job_id: string;
  artifacts: JobArtifact[];
  pickle_export: { available: boolean; message: string } | null;
  artifact_trust?: ArtifactTrustDocument | null;
}

export type JsonArtifactId = "configuration" | "metrics" | "preprocessing" | "decision-ledger" | "diagnostics" | "feature-importance" | "manifest";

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
  timeoutMs?: number,
): Promise<T> {
  const externalSignal = init.signal;
  const controller = timeoutMs === undefined ? undefined : new AbortController();
  let timedOut = false;
  let timeout: ReturnType<typeof setTimeout> | undefined;
  const relayAbort = () => controller?.abort(externalSignal?.reason);
  if (controller && externalSignal) {
    if (externalSignal.aborted) relayAbort();
    else externalSignal.addEventListener("abort", relayAbort, { once: true });
  }
  if (controller && timeoutMs !== undefined) {
    timeout = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);
  }
  const cleanup = () => {
    if (timeout !== undefined) clearTimeout(timeout);
    if (controller && externalSignal) {
      externalSignal.removeEventListener("abort", relayAbort);
    }
  };
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      ...init,
      ...(controller ? { signal: controller.signal } : {}),
      headers: { Accept: "application/json", ...init.headers },
    });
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
  } catch (error) {
    if (timedOut) {
      throw new ApiError(
        `The job result request timed out after ${Math.round((timeoutMs ?? 30_000) / 1_000)} seconds.`,
        0,
        "request_timeout",
      );
    }
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    if (error instanceof TypeError) {
      throw new ApiError("The Glassbox service could not be reached.", 0, "network_error");
    }
    throw error;
  } finally {
    cleanup();
  }
}

function jsonBody(value: unknown): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) };
}

export const api = {
  health: (signal?: AbortSignal) => request<{ status: string; service: string }>("/api/v1/health", { signal }),
  ready: (signal?: AbortSignal) => request<{ status: string; queue: string }>("/api/v1/ready", { signal }),
  jobs: (signal?: AbortSignal) => request<JobRecord[]>("/api/v1/jobs?limit=100", { signal }),
  job: (id: string, signal?: AbortSignal) => request<JobRecord>(`/api/v1/jobs/${encodeURIComponent(id)}`, { signal }),
  jobResult: (id: string, signal?: AbortSignal) => request<ResultRecord>(`/api/v1/jobs/${encodeURIComponent(id)}/result`, { signal }, 30_000),
  artifacts: (id: string, signal?: AbortSignal) => request<JobArtifactList>(`/api/v1/jobs/${encodeURIComponent(id)}/artifacts`, { signal }),
  artifactUrl: (id: string, artifactId: string) => `${API_BASE}/api/v1/jobs/${encodeURIComponent(id)}/artifacts/${encodeURIComponent(artifactId)}`,
  artifactText: (id: string, artifactId: "training-script", signal?: AbortSignal) => readArtifactText(id, artifactId, signal),
  artifactJson: (id: string, artifactId: JsonArtifactId, signal?: AbortSignal) => readArtifactJson(id, artifactId, signal),
  cancelJob: (id: string) => request<JobRecord>(`/api/v1/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
  submitJob: (kind: string, payload: Record<string, unknown>) => request<JobRecord>("/api/v1/jobs", jsonBody({ kind, payload })),
  datasets: (signal?: AbortSignal) => request<DatasetRecord[]>("/api/v1/datasets?limit=100", { signal }),
  dataset: (id: string, signal?: AbortSignal) => request<DatasetRecord>(`/api/v1/datasets/${encodeURIComponent(id)}`, { signal }),
  experiments: (signal?: AbortSignal) => request<ExperimentRecord[]>("/api/v1/experiments?limit=100", { signal }),
  projects: (signal?: AbortSignal) => request<ProjectRecord[]>("/api/v1/projects", { signal }),
  project: (id: string, signal?: AbortSignal) => request<ProjectRecord>(`/api/v1/projects/${encodeURIComponent(id)}`, { signal }),
  projectJobs: (id: string, signal?: AbortSignal) => request<JobRecord[]>(`/api/v1/projects/${encodeURIComponent(id)}/jobs`, { signal }),
  projectPlans: (id: string, signal?: AbortSignal) => request<ProjectPlanList>("/api/v1/projects/" + encodeURIComponent(id) + "/plans?limit=100", { signal }),
  projectPlan: (id: string, planId: string, signal?: AbortSignal) => request<ProjectPlanEnvelope>("/api/v1/projects/" + encodeURIComponent(id) + "/plans/" + encodeURIComponent(planId), { signal }),
  currentProjectPlan: (id: string, signal?: AbortSignal) => request<ProjectCurrentPlan>("/api/v1/projects/" + encodeURIComponent(id) + "/plans/current", { signal }),
  selectProjectPlan: (id: string, input: { plan_id: string; plan_identity: string; expected_current_identity: string | null }) => request<ProjectRecord>("/api/v1/projects/" + encodeURIComponent(id) + "/plans/select", jsonBody(input)),
  leakageScans: (id: string, signal?: AbortSignal) => request<{ items: JobRecord[]; total: number }>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/scans?limit=100", { signal }),
  submitLeakageScan: (id: string, idempotencyKey: string, trainingJobId?: string) => request<JobRecord>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/scans", { ...jsonBody({ ...(trainingJobId ? { training_job_id: trainingJobId } : {}) }), headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey } }),
  leakageScan: (id: string, scanId: string, signal?: AbortSignal) => request<LeakageScanSummary>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/scans/" + encodeURIComponent(scanId), { signal }),
  leakageFindings: (id: string, scanId: string, signal?: AbortSignal) => request<{ items: LeakageFinding[]; total: number }>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/scans/" + encodeURIComponent(scanId) + "/findings?limit=100", { signal }),
  leakageFinding: (id: string, scanId: string, findingId: string, signal?: AbortSignal) => request<LeakageFinding>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/scans/" + encodeURIComponent(scanId) + "/findings/" + encodeURIComponent(findingId), { signal }),
  leakageTrainingRuns: (id: string, signal?: AbortSignal) => request<LeakageTrainingRunsResult>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/training-runs", { signal }),
  leakageCoverage: (id: string, scanId: string, signal?: AbortSignal) => request<{ coverage: LeakageCoverage[]; coverage_complete: boolean; split_identity: string | null; execution_evidence: JsonValue | null; pipeline_provenance: JsonValue | null }>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/scans/" + encodeURIComponent(scanId) + "/coverage", { signal }),
  previewLeakageRevision: (id: string, scanId: string, input: { finding_id: string; decision: "exclude_features"; selected_columns: string[]; reason?: string }) => request<LeakagePlanPreview>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/scans/" + encodeURIComponent(scanId) + "/plan-preview", jsonBody(input)),
  leakageDecisions: (id: string, signal?: AbortSignal) => request<{ items: LeakageDecision[] }>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/decisions?limit=1000", { signal }),
  recordLeakageDecision: (id: string, scanId: string, input: { finding_id: string; decision: LeakageDecision["decision"]; selected_columns?: string[]; reason?: string }, idempotencyKey: string) => request<LeakageDecision>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/scans/" + encodeURIComponent(scanId) + "/decisions", { ...jsonBody(input), headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey } }),
  leakagePlanRevision: (id: string, decisionId: string, signal?: AbortSignal) => request<LeakagePlanRevision>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/decisions/" + encodeURIComponent(decisionId) + "/plan", { signal }),
  approveLeakageRevision: (id: string, decisionId: string, identity: string) => request<JobRecord>("/api/v1/projects/" + encodeURIComponent(id) + "/leakage/decisions/" + encodeURIComponent(decisionId) + "/approve", { ...jsonBody({ plan_identity: identity }), headers: { "Content-Type": "application/json", "Idempotency-Key": "leakage-approval-" + decisionId } }),
  createProject: (input: { name: string; dataset_hash: string; target?: string }) => request<ProjectRecord>("/api/v1/projects", jsonBody(input)),
  updateProject: (id: string, input: { name?: string; target?: string | null }) => request<ProjectRecord>(`/api/v1/projects/${encodeURIComponent(id)}`, { ...jsonBody(input), method: "PATCH" }),
  experiment: (id: string, signal?: AbortSignal) => request<ExperimentRecord>(`/api/v1/experiments/${encodeURIComponent(id)}`, { signal }),
  experimentRuns: (id: string, signal?: AbortSignal) => request<ExperimentRun[]>(`/api/v1/experiments/${encodeURIComponent(id)}/runs?limit=100`, { signal }),
  experimentJobs: (id: string, signal?: AbortSignal) => request<JobRecord[]>(`/api/v1/experiments/${encodeURIComponent(id)}/jobs`, { signal }),
  failureAnalysisOptions: (experimentId: string, trainingJobId: string, signal?: AbortSignal) => request<FailureAnalysisOptions>(`/api/v1/experiments/${encodeURIComponent(experimentId)}/failure-analysis/options?training_job_id=${encodeURIComponent(trainingJobId)}`, { signal }, 30_000),
  improvementAdviceJobs: (experimentId: string, trainingJobId: string, signal?: AbortSignal) => request<{ items: JobRecord[]; total: number }>(`/api/v1/experiments/${encodeURIComponent(experimentId)}/improvement-advice?training_job_id=${encodeURIComponent(trainingJobId)}`, { signal }, 30_000),
  submitImprovementAdvice: (experimentId: string, input: { training_job_id: string; failure_analysis_job_id?: string; model_comparison_job_id?: string }) => request<JobRecord>(`/api/v1/experiments/${encodeURIComponent(experimentId)}/improvement-advice`, jsonBody(input), 30_000),
  modelComparisonRuns: (signal?: AbortSignal) => request<ModelComparisonRunList>("/api/v1/model-comparison-runs?limit=100", { signal }, 60_000),
  failureAnalysisJobs: (experimentId: string, trainingJobId: string, signal?: AbortSignal) => request<FailureAnalysisJobList>(`/api/v1/experiments/${encodeURIComponent(experimentId)}/failure-analysis/jobs?training_job_id=${encodeURIComponent(trainingJobId)}`, { signal }, 30_000),
  submitFailureAnalysis: (experimentId: string, input: { training_job_id: string; selected_features: string[]; controls: { min_cohort_rows: number; max_findings: number; max_examples: number; max_numeric_bins: number; max_categorical_values: number; max_pairwise_intersections: number; confidence_threshold: number; significance_alpha: number } }, idempotencyKey: string) => request<JobRecord>(`/api/v1/experiments/${encodeURIComponent(experimentId)}/failure-analysis`, { ...jsonBody(input), headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey } }),
  modelComparisons: (experimentId: string, baselineId: string, candidateId: string, signal?: AbortSignal) => request<ModelComparisonJobList>(`/api/v1/experiments/${encodeURIComponent(experimentId)}/model-comparisons?baseline_training_job_id=${encodeURIComponent(baselineId)}&candidate_training_job_id=${encodeURIComponent(candidateId)}`, { signal }, 30_000),
  submitModelComparison: (experimentId: string, baselineId: string, candidateId: string) => request<JobRecord>(`/api/v1/experiments/${encodeURIComponent(experimentId)}/model-comparisons`, jsonBody({ baseline_training_job_id: baselineId, candidate_training_job_id: candidateId }), 30_000),
  modelComparisonRows: (id: string, input: { transition?: string; segment_id?: string; sort_by: string; direction: "asc" | "desc"; offset: number; limit: number }, signal?: AbortSignal) => {
    const query = new URLSearchParams({ sort_by: input.sort_by, direction: input.direction, offset: String(input.offset), limit: String(input.limit) });
    if (input.transition) query.set("transition", input.transition);
    if (input.segment_id) query.set("segment_id", input.segment_id);
    return request<ModelComparisonRowsPage>(`/api/v1/results/model-comparison/${encodeURIComponent(id)}/rows?${query}`, { signal }, 30_000);
  },
  modelComparisonSegments: (id: string, signal?: AbortSignal) => request<Record<string, JsonValue>>(`/api/v1/results/model-comparison/${encodeURIComponent(id)}/segments`, { signal }, 30_000),
  createPlan: (datasetPrefix: string, target: string, excludeColumns: string[] = []) => request<JobRecord>("/api/v1/plans", jsonBody({ dataset_prefix: datasetPrefix, target, exclude_columns: excludeColumns })),
  plan: (id: string, signal?: AbortSignal) => request<PlanEnvelope>(`/api/v1/plans/${encodeURIComponent(id)}`, { signal }),
  validatePlan: (id: string) => request<JobRecord>(`/api/v1/plans/${encodeURIComponent(id)}/validate`, { method: "POST" }),
  approvePlan: (id: string, identity: string) => request<JobRecord>(`/api/v1/plans/${encodeURIComponent(id)}/approve`, jsonBody({ plan_identity: identity })),
  train: (id: string) => request<JobRecord>(`/api/v1/plans/${encodeURIComponent(id)}/training`, { method: "POST" }),
  verify: (id: string, body: { tier?: "T1" | "T2" | "T3"; execute_generated_code?: boolean; dataset?: string }) => request<JobRecord>(`/api/v1/jobs/${encodeURIComponent(id)}/verify`, jsonBody(body)),
  predict: (trainingJobId: string, uploadId: string) => request<JobRecord>(`/api/v1/jobs/${encodeURIComponent(trainingJobId)}/predict`, { method: "POST", headers: { "X-Glassbox-Upload-ID": uploadId } }),
  result: (kind: "eda" | "training" | "verification" | "prediction" | "failure-analysis" | "model-comparison" | "improvement-advice", id: string, signal?: AbortSignal) => request<ResultRecord>(`/api/v1/results/${kind}/${encodeURIComponent(id)}`, { signal }, kind === "failure-analysis" || kind === "model-comparison" || kind === "improvement-advice" ? 30_000 : undefined),
  uploadDataset: (file: File, onProgress: (loaded: number, total: number) => void, signal?: AbortSignal) => uploadDataset(file, onProgress, signal),
};

async function readArtifactJson(jobId: string, artifactId: JsonArtifactId, signal?: AbortSignal): Promise<unknown> {
  try {
    const response = await fetch(`${API_BASE}/api/v1/jobs/${encodeURIComponent(jobId)}/artifacts/${encodeURIComponent(artifactId)}`, {
      headers: { Accept: "application/json" },
      signal,
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const errorBody = typeof body === "object" && body !== null && "error" in body
        ? (body as { error: { code?: string; message?: string; details?: unknown } }).error
        : undefined;
      throw new ApiError(errorBody?.message ?? `Artifact request failed (${response.status}).`, response.status, errorBody?.code ?? "artifact_request_failed", errorBody?.details);
    }
    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.toLowerCase().includes("application/json")) {
      throw new ApiError("This persisted artifact is not a JSON document.", 415, "artifact_type_mismatch");
    }
    const contentLength = Number(response.headers.get("content-length"));
    if (Number.isFinite(contentLength) && contentLength > 1_048_576) {
      throw new ApiError("This artifact is too large to preview. Use its download action instead.", 413, "artifact_preview_too_large");
    }
    const text = await response.text();
    if (text.length > 1_048_576) {
      throw new ApiError("This artifact is too large to preview. Use its download action instead.", 413, "artifact_preview_too_large");
    }
    try {
      return JSON.parse(text) as unknown;
    } catch {
      throw new ApiError("The persisted artifact is not valid JSON.", 422, "invalid_artifact_json");
    }
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    if (error instanceof TypeError) throw new ApiError("The Glassbox service could not be reached.", 0, "network_error");
    throw error;
  }
}

async function readArtifactText(
  jobId: string,
  artifactId: "training-script",
  signal?: AbortSignal,
): Promise<{ text: string; identitySha256: string | null }> {
  try {
    const response = await fetch(
      `${API_BASE}/api/v1/jobs/${encodeURIComponent(jobId)}/artifacts/${encodeURIComponent(artifactId)}`,
      { headers: { Accept: "text/plain, text/x-python" }, signal },
    );
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const errorBody = typeof body === "object" && body !== null && "error" in body
        ? (body as { error: { code?: string; message?: string; details?: unknown } }).error
        : undefined;
      throw new ApiError(errorBody?.message ?? `Artifact request failed (${response.status}).`, response.status, errorBody?.code ?? "artifact_request_failed", errorBody?.details);
    }
    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.toLowerCase().includes("text/")) {
      throw new ApiError("The stored training artifact is not plain text.", 415, "artifact_type_mismatch");
    }
    const contentLength = Number(response.headers.get("content-length"));
    if (Number.isFinite(contentLength) && contentLength > 1_048_576) {
      throw new ApiError("This training script is too large to preview. Download the verified artifact instead.", 413, "artifact_preview_too_large");
    }
    const text = await response.text();
    if (new TextEncoder().encode(text).byteLength > 1_048_576) {
      throw new ApiError("This training script is too large to preview. Download the verified artifact instead.", 413, "artifact_preview_too_large");
    }
    return { text, identitySha256: response.headers.get("X-Glassbox-Artifact-Identity") };
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    if (error instanceof TypeError) throw new ApiError("The Glassbox service could not be reached.", 0, "network_error");
    throw error;
  }
}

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
