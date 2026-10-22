import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, type DatasetRecord, type JobArtifactList, type JobRecord, type PlanConfiguration, type ResultRecord } from "../lib/api";
import { getRecentUploads, rememberUpload } from "../lib/uploads";
import { useJob } from "../hooks/useJob";
import { JobProgress } from "../components/JobProgress";
import { ModelDiagnostics } from "../components/ModelDiagnostics";
import { FailureLab } from "../components/FailureLab";
import { EdaReport, LedgerRecords } from "../components/EdaReport";
import { Button, Checkbox, DataTable, Dialog, DialogContent, DialogTitle, EmptyState, ErrorNotice, FormLabel, Input, JsonTree, Loading, PageHeading, Panel, Select, StatusBadge, Tabs, TabsContent, TabsList, TabsTrigger, Tooltip } from "../components/ui";
import { formatDate, humanize } from "../lib/format";

const ACTIVE = new Set(["QUEUED", "RUNNING"]);
const MAX_UPLOAD_BYTES = 100 * 1024 * 1024;

function useWorkspaceData() {
  const datasets = useQuery({ queryKey: ["datasets"], queryFn: ({ signal }) => api.datasets(signal) });
  const experiments = useQuery({ queryKey: ["experiments"], queryFn: ({ signal }) => api.experiments(signal) });
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: ({ signal }) => api.jobs(signal), refetchInterval: 8_000 });
  return { datasets, experiments, jobs };
}

function errorText(error: unknown): string {
  if (!(error instanceof ApiError)) return error instanceof Error ? error.message : "The request failed.";
  if (error.code === "result_unavailable") return "This job is marked successful, but its persisted result is missing or inaccessible. The queue stores status and result together; retry the read, then inspect the worker and API logs if it persists.";
  if (error.code === "result_artifact_unavailable") return "The job result exists, but its report file is missing or unreadable. Retry the read, then inspect the job's artifact storage.";
  if (error.status === 409) return `${error.message} The selected resource may have changed; reload it and review the current state.`;
  if (error.code === "request_timeout") return `${error.message} Retry the result request or check that the API and shared Glassbox home are responsive.`;
  if (error.status === 413) return "The upload is larger than the configured service limit.";
  if (error.status === 422) return `${error.message}${typeof error.details === "string" ? ` ${error.details}` : " Check the submitted values and file format."}`;
  if (error.status === 503) return "The configured job backend is unavailable. Check the API and database readiness.";
  return error.message;
}

async function copyText(value: string, onCopied: (copied: boolean) => void): Promise<void> {
  try {
    if (!navigator.clipboard?.writeText) return;
    await navigator.clipboard.writeText(value);
    onCopied(true);
    window.setTimeout(() => onCopied(false), 1800);
  } catch {
    onCopied(false);
  }
}

function QueryError({ error, retry }: { error: unknown; retry?: () => void }) {
  return <ErrorNotice message={errorText(error)} onRetry={retry} />;
}

export function DashboardPage() {
  const { datasets, experiments, jobs } = useWorkspaceData();
  const ready = useQuery({ queryKey: ["ready"], queryFn: ({ signal }) => api.ready(signal), retry: false, refetchInterval: 15_000 });
  const error = datasets.error ?? experiments.error ?? jobs.error;
  if (error) return <><PageHeading eyebrow="WORKSPACE" title="Overview" description="A clear view of your active data and model work." /><QueryError error={error} retry={() => { void datasets.refetch(); void experiments.refetch(); void jobs.refetch(); }} /></>;
  if (datasets.isPending || experiments.isPending || jobs.isPending) return <Loading />;
  const allJobs = jobs.data ?? [];
  const activeJobs = allJobs.filter((job) => ACTIVE.has(job.status));
  const recentJobs = allJobs.slice(0, 6);
  const recentDatasets = datasets.data?.slice(0, 5) ?? [];
  const recentExperiments = experiments.data?.slice(0, 5) ?? [];
  return (
    <>
      <PageHeading eyebrow="WORKSPACE" title="Overview" actions={<Link className="button button-primary" to="/datasets/upload">Upload dataset <span aria-hidden="true">↗</span></Link>} />
      <section className="workspace-stat-strip" aria-label="Workspace at a glance">
        <StatValue label="Datasets" value={datasets.data?.length ?? 0} />
        <StatValue label="Experiments" value={experiments.data?.length ?? 0} />
        <StatValue label="Active jobs" value={activeJobs.length} />
        <span className={`readiness-pill ${ready.isSuccess ? "ready" : "not-ready"}`} role="status">
          <span className="status-dot" />
          {ready.isSuccess ? `${ready.data.queue} · ready` : ready.isPending ? "Checking queue" : "Queue unavailable"}
        </span>
        <span className="sr-only">Record counts reflect the latest records returned by the service.</span>
      </section>
      <Panel title="Recent activity" className="overview-activity" action={<Link className="text-link" to="/jobs">All jobs →</Link>}>
        {recentJobs.length ? <div className="table-wrap overview-table-wrap"><table className="overview-table"><thead><tr><th>Operation</th><th>Job ID</th><th>Status</th><th>Updated</th></tr></thead><tbody>{recentJobs.map((job) => <tr key={job.id}>
          <td><Link className="activity-operation" to={`/jobs/${job.id}`}>{job.kind.toLowerCase() === "eda" ? "EDA" : humanize(job.kind)}{job.progress?.stage && <small>{humanize(job.progress.stage)}</small>}</Link></td>
          <td><Link className="activity-job-id mono" title={job.id} to={`/jobs/${job.id}`}>{job.id}</Link></td>
          <td><StatusBadge status={job.status} /></td>
          <td><time className="activity-updated" dateTime={job.updated_at}>{formatDate(job.updated_at)}</time></td>
        </tr>)}</tbody></table></div> : <EmptyState title="No jobs yet" description="Upload a dataset to start the ingestion workflow." action={<Link className="text-link" to="/datasets/upload">Upload your first dataset →</Link>} />}
      </Panel>
      <div className="overview-secondary-grid">
        <Panel title="Recent datasets" action={<Link className="text-link" to="/datasets">All datasets →</Link>}>
          {recentDatasets.length ? <div className="overview-record-list">{recentDatasets.map((dataset) => <DatasetRow key={dataset.id} dataset={dataset} />)}</div> : <EmptyState title="No datasets registered" description="Upload a CSV or Parquet file. Ingestion runs in a background worker." action={<Link className="text-link" to="/datasets/upload">Upload a dataset →</Link>} />}
        </Panel>
        <Panel title="Recent experiments" action={<Link className="text-link" to="/experiments">All experiments →</Link>}>
          {recentExperiments.length ? <div className="overview-record-list">{recentExperiments.map((experiment) => <Link key={experiment.id} className="dataset-row" to={`/experiments/${experiment.id}`}><span className="dataset-row-main"><strong>{humanize(experiment.task)}</strong><small><code>{experiment.id}</code> · {humanize(experiment.status)} · {formatDate(experiment.created_at)}</small></span><span className="row-arrow" aria-hidden="true">↗</span></Link>)}</div> : <EmptyState title="No experiments yet" description="Approved training creates experiment records linked to their dataset and execution history." action={<Link className="text-link" to="/datasets">Choose a dataset →</Link>} />}
        </Panel>
      </div>
    </>
  );
}

function StatValue({ label, value }: { label: string; value: number }) {
  return <div className="workspace-stat"><span>{label}</span><strong>{value.toLocaleString()}</strong></div>;
}

function JobMini({ job }: { job: JobRecord }) {
  return <><span className="job-mini-main"><strong>{humanize(job.kind)}</strong><small>{job.progress?.stage ? humanize(job.progress.stage) : job.id.slice(0, 12)}</small></span><StatusBadge status={job.status} /><span className="row-arrow" aria-hidden="true">↗</span></>;
}

export function DatasetsPage() {
  const query = useQuery({ queryKey: ["datasets"], queryFn: ({ signal }) => api.datasets(signal) });
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: ({ signal }) => api.jobs(signal), refetchInterval: 8_000 });
  const ingestionJobs = (jobs.data ?? []).filter((job) => job.kind === "ingest").slice(0, 5);
  return (
    <>
      <PageHeading eyebrow="DATA" title="Datasets" description="Registered data identities and their workflow entry points." actions={<Link className="button button-primary" to="/datasets/upload">Upload dataset</Link>} />
      {query.isPending ? <Loading /> : query.error ? <QueryError error={query.error} retry={() => void query.refetch()} /> : (
        <Panel title={`${query.data.length} registered ${query.data.length === 1 ? "dataset" : "datasets"}`}>
          <DataTable
            headers={["Dataset", "Rows", "Columns", "Size", "Added", ""]}
            rows={query.data}
            renderRow={(dataset) => <tr key={dataset.id}><td><DatasetIdentity dataset={dataset} /></td><td>{dataset.rows.toLocaleString()}</td><td>{dataset.columns}</td><td>{formatBytes(dataset.size_bytes)}</td><td>{formatDate(dataset.created_at)}</td><td><Link className="table-link" to={`/datasets/${dataset.dataset_hash}`}>Open →</Link></td></tr>}
            empty={<EmptyState title="No datasets registered" description="Upload a CSV or Parquet file. Ingestion happens in a worker and may take a moment." action={<Link className="button button-primary" to="/datasets/upload">Upload dataset</Link>} />}
          />
        </Panel>
      )}
      <Panel title="Recent ingestion jobs">
        <p className="panel-intro">Uploads become registered datasets after their ingestion jobs succeed.</p>
        {jobs.error ? <QueryError error={jobs.error} retry={() => void jobs.refetch()} /> : ingestionJobs.length ? <div className="stack-list">{ingestionJobs.map((job) => <Link key={job.id} className="job-link-card" to={`/jobs/${job.id}`}><JobMini job={job} /></Link>)}</div> : <EmptyState title="No ingestion jobs" description="Your next upload will appear here while Glassbox validates and registers it." />}
      </Panel>
    </>
  );
}

function DatasetIdentity({ dataset }: { dataset: DatasetRecord }) {
  return <div className="identity-cell"><span className="dataset-glyph" aria-hidden="true">▤</span><span><strong title={dataset.name}>{datasetDisplayName(dataset)}</strong><small className="mono" title={dataset.dataset_hash}>{dataset.dataset_hash.slice(0, 14)}…</small></span></div>;
}

export function UploadPage() {
  const navigate = useNavigate();
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const [validationMessage, setValidationMessage] = useState<string | null>(null);
  const upload = useMutation({
    mutationFn: (selected: File) => api.uploadDataset(selected, (loaded, total) => setProgress(Math.min(100, Math.round((loaded / total) * 100)))),
    onSuccess: (result, selected) => {
      rememberUpload(selected.name, result);
      void navigate(`/jobs/${result.ingestion_job.id}?upload=${result.upload_id}`);
    },
  });
  function choose(next: File | undefined) {
    setLocalError(null);
    setValidationMessage(null);
    if (!next) return;
    const extension = next.name.toLowerCase().split(".").pop();
    if (extension !== "csv" && extension !== "parquet") {
      setFile(null);
      setLocalError("Choose a .csv or .parquet file.");
      return;
    }
    if (next.size > MAX_UPLOAD_BYTES) {
      setFile(null);
      setLocalError("This file exceeds the default 100 MiB limit. The service may be configured with a lower limit.");
      return;
    }
    setFile(next);
  }
  return <><PageHeading eyebrow="DATA / NEW UPLOAD" title="Upload a dataset" description="Glassbox will validate the file and queue ingestion. The browser never loads the dataset contents." actions={<Link className="button button-quiet" to="/datasets">Back to datasets</Link>} />
    <div className="upload-layout"><Panel title="Select source file"><div className={`drop-zone ${dragging ? "drop-active" : ""}`} onDragOver={(event) => { event.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={(event) => { event.preventDefault(); setDragging(false); choose(event.dataTransfer.files[0]); }}><input aria-label="Dataset file" id="dataset-file" type="file" accept=".csv,.parquet,text/csv,application/vnd.apache.parquet" onChange={(event) => choose(event.currentTarget.files?.[0])} /><label htmlFor="dataset-file" className="drop-icon" aria-hidden="true">↑</label><strong>Drop your file here</strong><span>or <label htmlFor="dataset-file" className="browse-link">browse files</label></span><small>CSV or Parquet · up to 100 MiB by default</small>{file && <div className="selected-file"><span>▤</span><span><strong>{file.name}</strong><small>{formatBytes(file.size)}</small></span><button className="remove-file" type="button" aria-label="Remove selected file" onClick={() => setFile(null)}>×</button></div>}</div>
      {(localError || upload.error) && <div className="form-error" role="alert">{localError ?? errorText(upload.error)}</div>}
      {validationMessage && <div role="status" className="form-success">{validationMessage}</div>}
      {progress !== null && upload.isPending && <div className="upload-progress" role="status"><div className="progress-copy"><span>Uploading file</span><span>{progress}%</span></div><div className="progress-track"><span style={{ width: `${progress}%` }} /></div></div>}
      <div className="form-footer"><span className="muted-text">The server checks the file type, content signature, and upload size.</span><Button disabled={!file || upload.isPending} onClick={() => { if (file) { setProgress(0); upload.mutate(file); } }}>{upload.isPending ? "Uploading…" : "Upload and queue ingestion"}</Button></div>
    </Panel><aside className="upload-aside"><div className="aside-icon" aria-hidden="true">✳</div><h3>Your data stays yours</h3><p>The file is streamed to the Glassbox service, assigned an opaque name, and hashed. A worker performs ingestion against the original Glassbox pipeline.</p><ul><li>No browser-side dataset parsing</li><li>No client filename used as a server path</li><li>Ingestion status remains visible as a durable job</li></ul><div className="aside-rule" /><p className="small-note">An upload also queues an ingestion job. It is not registered as a dataset until that job succeeds.</p></aside></div>
  </>;
}

interface LeakageReviewFinding {
  columns: string[];
  message: string;
  severity: string;
  evidence?: {
    requires_user_approval?: boolean;
    expression?: string;
    match_fraction?: number;
    matched_rows?: number;
    compared_rows?: number;
  };
}

interface DatasetEdaArtifact {
  target?: string | null;
  classifications?: Record<string, unknown>;
  results?: {
    analyzer: string;
    findings?: LeakageReviewFinding[];
  }[];
}

export function DatasetDetailPage() {
  const { datasetId = "" } = useParams();
  const [search, setSearch] = useSearchParams();
  const [target, setTarget] = useState("");
  const [edaJobId, setEdaJobId] = useState(search.get("eda") ?? "");
  const [edaTab, setEdaTab] = useState("run");
  const [excludedColumns, setExcludedColumns] = useState<string[]>([]);
  const [additionalExclusions, setAdditionalExclusions] = useState("");
  const [leakageReviewed, setLeakageReviewed] = useState(false);
  const [hashCopied, setHashCopied] = useState(false);
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const dataset = useQuery({
    queryKey: ["dataset", datasetId],
    queryFn: ({ signal }) => api.dataset(datasetId, signal),
  });
  const edaJob = useJob(edaJobId || undefined);
  const relatedExperiments = useQuery({
    queryKey: ["experiments", "dataset", datasetId],
    queryFn: ({ signal }) => api.experiments(signal),
  });
  const edaResult = useQuery({
    queryKey: ["result", "eda", edaJobId],
    queryFn: ({ signal }) => api.result("eda", edaJobId, signal),
    enabled: edaJob.data?.status === "SUCCEEDED",
  });
  const eda = useMutation({
    mutationFn: (input: { datasetPrefix: string; target: string }) =>
      api.submitJob("eda", {
        schema_version: 1,
        dataset_prefix: input.datasetPrefix,
        ...(input.target
          ? {
              target: input.target,
              analyzers: [
                "numerical",
                "categorical",
                "quality",
                "target",
                "correlation",
                "leakage",
              ],
            }
          : { analyzers: ["numerical", "quality"] }),
        memory_gb: 2,
        threads: 1,
        time_minutes: 30,
      }),
    onSuccess: (job) => {
      setEdaJobId(job.id);
      setEdaTab("run");
      setSearch({ eda: job.id });
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
  const plan = useMutation({
    mutationFn: () =>
      api.createPlan(
        dataset.data!.dataset_hash.slice(0, 12),
        target.trim(),
        resolvedExclusions,
      ),
    onSuccess: (job) => {
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      void navigate(`/plans/${job.id}`);
    },
  });

  const artifact = edaResult.data?.artifact as DatasetEdaArtifact | undefined;
  const analyses = artifact?.results ?? [];
  const leakageAnalysis = analyses.find((result) => result.analyzer === "leakage");
  const targetAwareEda = Boolean(
    target.trim() &&
      artifact?.target === target.trim() &&
      analyses.some((result) => result.analyzer === "target") &&
      leakageAnalysis,
  );
  const leakageFindings = targetAwareEda
    ? (leakageAnalysis?.findings ?? []).filter(
        (finding) =>
          finding.evidence?.requires_user_approval === true &&
          finding.columns.length > 0,
      )
    : [];
  const availableColumns = Object.keys(artifact?.classifications ?? {});
  const manualExclusions = additionalExclusions
    .split(",")
    .map((column) => column.trim())
    .filter(Boolean);
  const resolvedExclusions = Array.from(
    new Set([...excludedColumns, ...manualExclusions]),
  );
  const invalidExclusions = resolvedExclusions.filter(
    (column) => column === target.trim() || !availableColumns.includes(column),
  );
  const needsLeakageAcknowledgment = leakageFindings.length > 0;
  const planReady =
    targetAwareEda &&
    (!needsLeakageAcknowledgment || leakageReviewed) &&
    invalidExclusions.length === 0;

  useEffect(() => {
    if (edaJob.data?.status === "SUCCEEDED" && edaResult.data) {
      setEdaTab("result");
    }
  }, [edaJob.data?.status, edaResult.data]);
  if (dataset.isPending) return <Loading label="Loading dataset identity…" />;
  if (dataset.error) {
    return (
      <>
        <PageHeading title="Dataset" />
        <QueryError error={dataset.error} retry={() => void dataset.refetch()} />
      </>
    );
  }
  const record = dataset.data;
  const queueEda = (targetColumn: string) => {
    setExcludedColumns([]);
    setAdditionalExclusions("");
    setLeakageReviewed(false);
    eda.mutate({
      datasetPrefix: record.dataset_hash.slice(0, 12),
      target: targetColumn,
    });
  };
  return (
    <>
      <PageHeading
        eyebrow="DATASET"
        title={record.name || "Dataset detail"}
        description={`Registered dataset · ${record.dataset_hash.slice(0, 16)}…`}
        actions={
          <Link className="button button-secondary" to="/datasets">
            All datasets
          </Link>
        }
      />
      <div className="detail-grid">
        <Panel title="Dataset identity">
          <div className="identity-summary">
            <span className="dataset-glyph large" aria-hidden="true">
              ▤
            </span>
            <div>
              <h2>{record.name || "Dataset"}</h2>
              <div className="dataset-hash-line"><code title={record.dataset_hash}>{record.dataset_hash}</code><Button variant="quiet" className="copy-hash-button" onClick={() => { void copyText(record.dataset_hash, setHashCopied); }}>{hashCopied ? "Copied" : "Copy hash"}</Button></div>
            </div>
          </div>
          <div className="metadata-grid">
            <Meta label="Rows" value={record.rows.toLocaleString()} />
            <Meta label="Columns" value={record.columns.toLocaleString()} />
            <Meta label="Source size" value={formatBytes(record.size_bytes)} />
            <Meta label="Registered" value={formatDate(record.created_at)} />
            <Meta label="Schema fingerprint" value={`${record.schema_hash.slice(0, 20)}…`} mono />
          </div>
          <p className="small-note">
            Column names and types come from the registered processed schema.
            Statistical summaries and quality findings appear after EDA.
          </p>
          <div className="dataset-eda-status" role="status"><span className="field-label">EDA status</span>{edaJobId ? edaJob.isPending ? "Loading recorded EDA job…" : edaJob.data ? <><StatusBadge status={edaJob.data.status} /><Link className="text-link" to={`/jobs/${edaJobId}`}>Open EDA job</Link></> : edaJob.error ? "The linked EDA job is unavailable." : "No EDA job is linked to this dataset view." : "No EDA run is linked to this view."}</div>
        </Panel>
        <Panel title="Explore this dataset">
          <Tabs value={edaTab} onValueChange={setEdaTab}>
            <TabsList>
              <TabsTrigger value="run">Analysis</TabsTrigger>
              <TabsTrigger value="result" disabled={!edaResult.data}>
                EDA result
              </TabsTrigger>
            </TabsList>
            <TabsContent value="run">
              <p className="panel-intro">
                Choose a target before analysis to include target, correlation,
                and leakage evidence. Findings are review signals; Glassbox does
                not remove features automatically.
              </p>
              <div className="inline-actions">
                <Button
                  disabled={
                    eda.isPending ||
                    Boolean(edaJob.data && ACTIVE.has(edaJob.data.status))
                  }
                  onClick={() => queueEda(target.trim())}
                >
                  {eda.isPending
                    ? "Queueing…"
                    : edaJob.data && ACTIVE.has(edaJob.data.status)
                      ? "EDA in progress"
                      : target.trim()
                        ? "Run target-aware EDA"
                        : "Run numerical + quality EDA"}
                </Button>
                {edaJobId && (
                  <Link className="text-link" to={`/jobs/${edaJobId}`}>
                    Open EDA job →
                  </Link>
                )}
              </div>
              {eda.error && (
                <div className="form-error" role="alert">
                  {errorText(eda.error)}
                </div>
              )}
              {edaJob.data && (
                <div className="embedded-job">
                  <JobProgress job={edaJob.data} live={edaJob.streamConnected} />
                </div>
              )}
              {edaResult.error && (
                <QueryError
                  error={edaResult.error}
                  retry={() => void edaResult.refetch()}
                />
              )}
            </TabsContent>
            <TabsContent value="result">
              {edaResult.data && <EdaResult result={edaResult.data} />}
            </TabsContent>
          </Tabs>
        </Panel>
        <Panel title="Create a reviewable plan">
          <p className="panel-intro">
            Plan generation is available after successful target-aware EDA so
            you can inspect leakage evidence first.
          </p>
          <form
            className="verification-form"
            onSubmit={(event) => {
              event.preventDefault();
              plan.mutate();
            }}
          >
            <FormLabel htmlFor="target-column">Target column</FormLabel>
            <Select
              id="target-column"
              value={target}
              disabled={!record.schema?.length}
              required
              onChange={(event) => {
                setTarget(event.target.value);
                setLeakageReviewed(false);
                setExcludedColumns([]);
                setAdditionalExclusions("");
              }}
              aria-describedby="target-column-help"
            >
              <option value="">Choose a processed column…</option>
              {(record.schema ?? []).map((column) => (
                <option key={column.name} value={column.name}>
                  {column.name} · {column.logical_type}
                </option>
              ))}
            </Select>
            <p className="small-note" id="target-column-help">
              {record.schema?.length
                ? `Choose from ${record.schema.length.toLocaleString()} processed columns. The selected column is used for target-aware EDA and plan generation.`
                : record.schema_status === "too_large"
                  ? "The registered schema is too large to inspect here. You can still run numerical and quality EDA without selecting a target."
                  : "Processed column names are unavailable. You can still run numerical and quality EDA without selecting a target."}
            </p>
            {!target.trim() && (
              <p className="small-note" role="status">
                Select a target column to continue. Glassbox will analyze it
                before allowing plan generation.
              </p>
            )}
            {target.trim() && !targetAwareEda && (
              <div className="plan-prerequisite">
                <p className="small-note" role="status">
                  Run target-aware EDA for <code>{target.trim()}</code> first.
                  The plan stays locked until you can review its leakage findings.
                </p>
                <div className="inline-actions">
                  <Button
                    type="button"
                    disabled={
                      eda.isPending ||
                      Boolean(edaJob.data && ACTIVE.has(edaJob.data.status))
                    }
                    onClick={() => queueEda(target.trim())}
                  >
                    {eda.isPending
                      ? "Queueing EDA…"
                      : edaJob.data && ACTIVE.has(edaJob.data.status)
                        ? "EDA in progress"
                        : "Run EDA for selected target"}
                  </Button>
                  {edaJobId && edaJob.data && ACTIVE.has(edaJob.data.status) && (
                    <Link className="text-link" to={`/jobs/${edaJobId}`}>
                      Track EDA job →
                    </Link>
                  )}
                </div>
                {eda.error && (
                  <div role="alert" className="form-error">
                    Could not queue EDA: {errorText(eda.error)}
                  </div>
                )}
                {edaJob.data?.status === "FAILED" && (
                  <div role="alert" className="form-error">
                    Target-aware EDA failed: {edaJob.data.failure_reason ?? "The worker reported a failure."}
                  </div>
                )}
              </div>
            )}
            {targetAwareEda && leakageFindings.length > 0 && (
              <div className="warning-note" role="group" aria-label="Leakage review">
                <strong>Review flagged features</strong>
                <p>
                  Review these findings before creating a plan. The target is
                  shown as evidence but cannot be excluded here. Select any
                  predictor columns that will not be available at prediction
                  time, then acknowledge the remaining risks. Exclusions are
                  frozen into the plan; Glassbox does not remove them silently.
                </p>
                {leakageFindings.filter((finding) => typeof finding.evidence?.expression === "string").map((finding, index) => <p className="target-identity-evidence" key={`${finding.columns.join("-")}-${index}`}>
                  Recorded target relationship: <code>{finding.evidence!.expression}</code>
                  {typeof finding.evidence?.match_fraction === "number" && ` · ${(finding.evidence.match_fraction * 100).toPrecision(4)}% match`}
                  {typeof finding.evidence?.matched_rows === "number" && typeof finding.evidence?.compared_rows === "number" && ` (${finding.evidence.matched_rows.toLocaleString()} of ${finding.evidence.compared_rows.toLocaleString()} rows)`}.
                </p>)}
                {Array.from(
                  new Set(leakageFindings.flatMap((finding) => finding.columns)),
                ).filter((column) => column !== target.trim()).map((column) => {
                  const finding = leakageFindings.find((item) =>
                    item.columns.includes(column),
                  );
                  return (
                    <label className="checkline" key={column}>
                      <Checkbox
                        checked={excludedColumns.includes(column)}
                        onChange={(event) => {
                          setExcludedColumns((current) =>
                            event.target.checked
                              ? [...current, column]
                              : current.filter((item) => item !== column),
                          );
                        }}
                      />
                      <span>
                        Exclude <code>{column}</code> · {finding?.severity}: {finding?.message}
                      </span>
                    </label>
                  );
                })}
                <label className="checkline">
                  <Checkbox
                    checked={leakageReviewed}
                    onChange={(event) => setLeakageReviewed(event.target.checked)}
                  />
                  I reviewed the flagged feature risks and approve the remaining
                  selected inputs for plan generation.
                </label>
              </div>
            )}
            {targetAwareEda && (
              <>
                <FormLabel htmlFor="additional-exclusions">
                  Additional exclusions (optional)
                </FormLabel>
                <Input
                  id="additional-exclusions"
                  value={additionalExclusions}
                  onChange={(event) => setAdditionalExclusions(event.target.value)}
                  placeholder="Comma-separated column names"
                  aria-describedby="additional-exclusions-help"
                />
                <p className="small-note" id="additional-exclusions-help">
                  Use this for domain knowledge such as a post-outcome field.
                  The planner validates names against the registered schema.
                </p>
                {invalidExclusions.length > 0 && (
                  <div className="form-error" role="alert">
                    Remove the target or unknown column names: {invalidExclusions.join(", ")}.
                  </div>
                )}
              </>
            )}
            {targetAwareEda && (
              <Button disabled={plan.isPending || !planReady}>
                {plan.isPending ? "Generating…" : "Generate plan"}
              </Button>
            )}
            {plan.error && (
              <div role="alert" className="form-error">
                {errorText(plan.error)}
              </div>
            )}
          </form>
        </Panel>
      </div>
      <Panel title="Related experiments" action={<Link className="text-link" to="/experiments">All experiments →</Link>}>
        {relatedExperiments.isPending ? <Loading label="Loading experiments for this dataset…" /> : relatedExperiments.error ? <QueryError error={relatedExperiments.error} retry={() => void relatedExperiments.refetch()} /> : (() => {
          const related = (relatedExperiments.data ?? []).filter((experiment) => experiment.dataset_version_id === record.id);
          return related.length ? <div className="stack-list">{related.slice(0, 8).map((experiment) => <Link className="dataset-row" key={experiment.id} to={`/experiments/${experiment.id}`}><span className="job-mini-icon" aria-hidden="true">⌁</span><span className="dataset-row-main"><strong>{experiment.id} · {humanize(experiment.task)}</strong><small>{humanize(experiment.status)} · {formatDate(experiment.created_at)}</small></span><span className="row-arrow" aria-hidden="true">↗</span></Link>)}</div> : <EmptyState title="No related experiments yet" description="Experiments are linked after approved training completes for this registered dataset." />;
        })()}
      </Panel>
    </>
  );
}

function Meta({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return <div className="meta-item"><span className="field-label">{label}</span><strong className={mono ? "mono" : ""}>{value}</strong></div>;
}

function EdaResult({ result }: { result: ResultRecord }) {
  return <div className="result-block"><div className="result-title"><div><span className="eyebrow">GLASSBOX EVIDENCE</span><h3>EDA report</h3></div><span className="result-label">Persisted analyzer output</span></div><EdaReport value={result.artifact} /></div>;
}

export function ExperimentsPage() {
  const query = useQuery({ queryKey: ["experiments"], queryFn: ({ signal }) => api.experiments(signal) });
  return <><PageHeading eyebrow="MODEL WORK" title="Experiments" description="Recorded experiments and model runs from approved Glassbox workflows." />{query.isPending ? <Loading /> : query.error ? <QueryError error={query.error} retry={() => void query.refetch()} /> : <Panel title="Recorded experiments"><DataTable headers={["Experiment", "Task", "Status", "Seed", "Created", ""]} rows={query.data} renderRow={(experiment) => <tr key={experiment.id}><td><Link className="table-link mono" to={`/experiments/${experiment.id}`}>{experiment.id}</Link></td><td>{humanize(experiment.task)}</td><td><span className={`text-status text-status-${experiment.status.toLowerCase()}`}>{humanize(experiment.status)}</span></td><td>{experiment.seed}</td><td>{formatDate(experiment.created_at)}</td><td><Link className="table-link" to={`/experiments/${experiment.id}`}>Details →</Link></td></tr>} empty={<EmptyState title="No experiments recorded" description="Experiments appear after an approved training job completes." action={<Link className="text-link" to="/datasets">Choose a dataset →</Link>} />} /></Panel>}</>;
}

export function ExperimentDetailPage() {
  const { experimentId = "" } = useParams();
  const experiment = useQuery({ queryKey: ["experiment", experimentId], queryFn: ({ signal }) => api.experiment(experimentId, signal) });
  const runs = useQuery({ queryKey: ["experiment-runs", experimentId], queryFn: ({ signal }) => api.experimentRuns(experimentId, signal), enabled: experiment.isSuccess });
  const jobs = useQuery({ queryKey: ["experiment-jobs", experimentId], queryFn: ({ signal }) => api.experimentJobs(experimentId, signal), enabled: experiment.isSuccess });
  const datasets = useQuery({ queryKey: ["datasets"], queryFn: ({ signal }) => api.datasets(signal), enabled: experiment.isSuccess });
  const trainingJobId = jobs.data?.[0]?.id ?? "";
  const trainingResult = useQuery({ queryKey: ["result", "training", trainingJobId], queryFn: ({ signal }) => api.result("training", trainingJobId, signal), enabled: Boolean(trainingJobId) });
  const jobSummary = useQuery({ queryKey: ["job-result-summary", trainingJobId], queryFn: ({ signal }) => api.jobResult(trainingJobId, signal), enabled: Boolean(trainingJobId) });
  const artifacts = useQuery({ queryKey: ["job-artifacts", trainingJobId], queryFn: ({ signal }) => api.artifacts(trainingJobId, signal), enabled: Boolean(trainingJobId) });
  const hasArtifact = (id: string) => (artifacts.data?.artifacts ?? []).some((artifact) => artifact.id === id && artifact.available !== false);
  const configuration = useQuery({ queryKey: ["artifact-json", trainingJobId, "configuration"], queryFn: ({ signal }) => api.artifactJson(trainingJobId, "configuration", signal), enabled: hasArtifact("configuration") });
  const preprocessing = useQuery({ queryKey: ["artifact-json", trainingJobId, "preprocessing"], queryFn: ({ signal }) => api.artifactJson(trainingJobId, "preprocessing", signal), enabled: hasArtifact("preprocessing") });
  const decisionLedger = useQuery({ queryKey: ["artifact-json", trainingJobId, "decision-ledger"], queryFn: ({ signal }) => api.artifactJson(trainingJobId, "decision-ledger", signal), enabled: hasArtifact("decision-ledger") });
  const diagnostics = useQuery({ queryKey: ["artifact-json", trainingJobId, "diagnostics"], queryFn: ({ signal }) => api.artifactJson(trainingJobId, "diagnostics", signal), enabled: hasArtifact("diagnostics") });
  if (experiment.isPending) return <Loading />;
  if (experiment.error) return <><PageHeading title="Experiment" /><QueryError error={experiment.error} retry={() => void experiment.refetch()} /></>;
  if (runs.isPending || jobs.isPending || datasets.isPending) return <Loading />;
  if (runs.error) return <><PageHeading title={experiment.data.id} /><QueryError error={runs.error} retry={() => void runs.refetch()} /></>;
  if (jobs.error) return <><PageHeading title={experiment.data.id} /><QueryError error={jobs.error} retry={() => void jobs.refetch()} /></>;
  if (datasets.error) return <><PageHeading title={experiment.data.id} /><QueryError error={datasets.error} retry={() => void datasets.refetch()} /></>;
  const dataset = (datasets.data ?? []).find((item) => item.id === experiment.data.dataset_version_id);
  const latestRun = runs.data?.[runs.data.length - 1];
  const latestMetrics = latestRun ? parseJson(latestRun.metrics_json) : null;
  const config = objectRecord(configuration.data);
  const problem = objectRecord(config?.problem);
  const model = objectRecord(config?.model);
  const preprocessingConfig = objectRecord(config?.preprocessing);
  const excludedFeatures = Array.isArray(preprocessingConfig?.excluded_columns) ? preprocessingConfig.excluded_columns : [];
  const includedFeatures = Array.isArray(preprocessingConfig?.included_columns) ? preprocessingConfig.included_columns : [];
  return <>
    <PageHeading eyebrow="EXPERIMENT WORKSPACE" title={experiment.data.id} description={`${dataset?.name ?? "Registered dataset"} · ${humanize(experiment.data.task)} · seed ${experiment.data.seed}`} actions={<>{dataset && <Link className="button button-secondary" to={`/datasets/${dataset.dataset_hash}`}>Open dataset & EDA</Link>}<Link className="button button-quiet" to="/experiments">All experiments</Link></>} />
    <div className="experiment-provenance" aria-label="Recorded experiment provenance">
      <div className="provenance-node"><span className="provenance-marker provenance-recorded" /><div><strong>Dataset registered</strong><small>{dataset ? formatDate(dataset.created_at) : "Dataset record unavailable"}</small></div></div>
      <div className="provenance-node"><span className="provenance-marker provenance-recorded" /><div><strong>Experiment record</strong><small>{formatDate(experiment.data.created_at)} · {humanize(experiment.data.status)}</small></div></div>
      {(jobs.data ?? []).slice(0, 4).map((item) => <div className="provenance-node" key={item.id}><span className={`provenance-marker provenance-${item.status.toLowerCase()}`} /><div><strong>Training execution</strong><small><Link className="mono" to={`/jobs/${item.id}`}>{item.id.slice(0, 12)}…</Link> · {humanize(item.status)} · {formatDate(item.updated_at)}</small></div></div>)}
      <p className="provenance-note">This view shows durable dataset, experiment, and training job records. The queue stores the latest progress snapshot, not a complete historical event log; stages without persisted events are not reconstructed here.</p>
    </div>
    <Tabs defaultValue="overview" className="experiment-tabs" aria-label="Experiment sections">
      <TabsList><TabsTrigger value="overview">Overview</TabsTrigger><TabsTrigger value="data">Data & EDA</TabsTrigger><TabsTrigger value="decisions">Decisions</TabsTrigger><TabsTrigger value="features">Features</TabsTrigger><TabsTrigger value="training">Training</TabsTrigger><TabsTrigger value="evaluation">Evaluation</TabsTrigger><TabsTrigger value="diagnostics">Diagnostics</TabsTrigger><TabsTrigger value="failure-lab">Failure Lab</TabsTrigger><TabsTrigger value="artifacts">Artifacts</TabsTrigger><TabsTrigger value="history">History</TabsTrigger></TabsList>
      <TabsContent value="overview"><Panel title="Experiment record" action={trainingJobId ? <Link className="button button-secondary" to={`/jobs/${trainingJobId}`}>Open training job</Link> : undefined}><div className="metadata-grid">
        <Meta label="Task" value={humanize(experiment.data.task)} /><Meta label="Status" value={humanize(experiment.data.status)} /><Meta label="Dataset" value={dataset?.name ?? experiment.data.dataset_version_id} /><Meta label="Target" value={String(problem?.target ?? "Not present in summary")} /><Meta label="Model" value={String(model?.name ?? latestRun?.model ?? "Not present in summary")} /><Meta label="Training mode" value={String(config?.training_mode ?? objectRecord(config?.preprocessing)?.training_mode ?? "Not present in summary")} /><Meta label="Seed" value={String(experiment.data.seed)} /><Meta label="Configuration hash" value={experiment.data.config_hash} mono /><Meta label="Created" value={formatDate(experiment.data.created_at)} /><Meta label="Finished" value={formatDate(experiment.data.finished_at)} />
      </div>{latestRun && <div className="experiment-metric-preview"><span className="field-label">Latest recorded run metrics</span><JsonTree value={latestMetrics} /> </div>}</Panel></TabsContent>
      <TabsContent value="data"><Panel title="Registered data" action={dataset && <Link className="button button-secondary" to={`/datasets/${dataset.dataset_hash}`}>Open dataset & EDA</Link>}>
        {dataset ? <><div className="metadata-grid"><Meta label="Dataset" value={dataset.name} /><Meta label="Rows" value={dataset.rows.toLocaleString()} /><Meta label="Columns" value={dataset.columns.toLocaleString()} /><Meta label="Source size" value={formatBytes(dataset.size_bytes)} /><Meta label="Dataset identity" value={dataset.dataset_hash} mono /><Meta label="Registered" value={formatDate(dataset.created_at)} /></div><p className="panel-intro">The experiment endpoint does not attach a particular EDA job to this record. Open the dataset to inspect its actual EDA reports and analyzer findings.</p></> : <EmptyState title="Dataset record unavailable" description="This experiment references a dataset version that is not present in the current dataset listing." />}
      </Panel></TabsContent>
      <TabsContent value="decisions"><Panel title="Decision Ledger"><p className="panel-intro">These entries are read from the manifest-verified training package. They show recorded decisions; the plan and preprocessing artifact separately describe approved configuration and executed feature outputs.</p>{decisionLedger.isPending && decisionLedger.fetchStatus === "fetching" ? <Loading label="Loading package Decision Ledger…" /> : decisionLedger.error ? <QueryError error={decisionLedger.error} retry={() => void decisionLedger.refetch()} /> : decisionLedger.data ? <LedgerRecords value={decisionLedger.data} /> : <EmptyState title="Decision Ledger unavailable" description="No manifest-verified training package with a Decision Ledger is linked to this experiment." />}</Panel></TabsContent>
      <TabsContent value="features"><Panel title="Approved feature configuration"><p className="panel-intro">Configuration values are recommendations frozen into the approved training package. Executed preprocessing input/output names are shown separately below.</p>{artifacts.isPending && artifacts.fetchStatus === "fetching" ? <Loading label="Loading verified package artifacts…" /> : artifacts.error ? <QueryError error={artifacts.error} retry={() => void artifacts.refetch()} /> : !hasArtifact("configuration") ? <EmptyState title="Configuration artifact unavailable" description="No manifest-verified training configuration is linked to this experiment." /> : configuration.error ? <QueryError error={configuration.error} retry={() => void configuration.refetch()} /> : configuration.isPending && configuration.fetchStatus === "fetching" ? <Loading label="Loading approved configuration…" /> : <><div className="feature-group"><div><span className="field-label">Included input columns</span><div className="feature-chips">{includedFeatures.length ? includedFeatures.map((feature) => <code key={String(feature)}>{String(feature)}</code>) : <span className="small-note">No included columns are recorded.</span>}</div></div><div><span className="field-label">Excluded columns and reasons</span>{excludedFeatures.length ? <ul className="excluded-feature-list">{excludedFeatures.map((item, index) => { const excluded = objectRecord(item); return <li key={`${String(excluded?.name ?? "column")}-${index}`}><code>{String(excluded?.name ?? "Column not recorded")}</code><span>{String(excluded?.reason ?? "Reason not recorded")}</span></li>; })}</ul> : <p className="small-note">No excluded columns are recorded in this configuration.</p>}</div></div><div className="metadata-grid feature-meta"><Meta label="Numeric imputation" value={String(preprocessingConfig?.numeric_impute_strategy ?? "Not recorded")} /><Meta label="Missing-value policy" value={String(preprocessingConfig?.nan_policy ?? "Not recorded")} /><Meta label="Encoding columns" value={String((Array.isArray(preprocessingConfig?.categorical_low_columns) ? preprocessingConfig.categorical_low_columns.length : 0) + (Array.isArray(preprocessingConfig?.categorical_high_columns) ? preprocessingConfig.categorical_high_columns.length : 0))} /><Meta label="Numeric scaling" value={preprocessingConfig?.scale_numeric === true ? "Enabled" : preprocessingConfig?.scale_numeric === false ? "Disabled" : "Not recorded"} /></div></>}
        <section className="executed-feature-schema"><h3>Executed preprocessing schema</h3><p className="small-note">This comes from the persisted preprocessing output metadata, not from a recommendation.</p>{!hasArtifact("preprocessing") ? <p className="small-note">No executed preprocessing schema is available in this package.</p> : preprocessing.error ? <QueryError error={preprocessing.error} retry={() => void preprocessing.refetch()} /> : preprocessing.isPending && preprocessing.fetchStatus === "fetching" ? <Loading label="Loading executed feature schema…" /> : <JsonTree value={preprocessing.data} />}</section>
      </Panel></TabsContent>
      <TabsContent value="training"><Panel title="Training execution"><div className="metadata-grid"><Meta label="Model" value={String(model?.name ?? latestRun?.model ?? "Not recorded")} /><Meta label="Training mode" value={String(config?.training_mode ?? preprocessingConfig?.training_mode ?? "Not recorded")} /><Meta label="Artifact trust" value={artifacts.data?.artifact_trust?.status ?? "Unverified"} /><Meta label="Approved plan artifact" value={hasArtifact("approved-plan") ? "Present in verified package" : "Not available in linked package"} /><Meta label="Job" value={trainingJobId || "No linked training job"} mono /><Meta label="Execution duration" value={jobSummary.data?.wall_seconds == null ? "Not recorded" : `${jobSummary.data.wall_seconds.toFixed(2)} s`} /><Meta label="Peak sampled RSS" value={jobSummary.data?.peak_rss_mb == null ? "Not recorded" : `${jobSummary.data.peak_rss_mb.toFixed(1)} MiB`} /></div>{trainingResult.error && <QueryError error={trainingResult.error} retry={() => void trainingResult.refetch()} />}{trainingResult.data && <ResultView result={trainingResult.data} kind="training" />}</Panel></TabsContent>
      <TabsContent value="evaluation"><Panel title="Recorded model runs"><DataTable headers={["Model", "Status", "Run time", "Peak RSS", "Metrics"]} rows={runs.data ?? []} renderRow={(run) => <tr key={run.id}><td><strong>{humanize(run.model)}</strong></td><td>{humanize(run.status)}</td><td>{run.train_seconds == null ? "Not recorded" : `${run.train_seconds.toFixed(2)} s`}</td><td>{run.peak_rss_mb == null ? "Not recorded" : `${run.peak_rss_mb.toFixed(1)} MiB`}</td><td><JsonTree value={parseJson(run.metrics_json)} /></td></tr>} empty={<EmptyState title="No run records" description="No model run summary is available for this experiment." />} /></Panel></TabsContent>
      <TabsContent value="diagnostics"><ModelDiagnostics jobId={trainingJobId} available={hasArtifact("diagnostics")} query={diagnostics} /></TabsContent>
      <TabsContent value="failure-lab"><FailureLab experimentId={experiment.data.id} trainingJobs={jobs.data ?? []} /></TabsContent>
      <TabsContent value="artifacts"><ArtifactsPanel jobId={trainingJobId} query={artifacts} /></TabsContent>
      <TabsContent value="history"><Panel title="Durable job history"><p className="panel-intro">This endpoint links completed training jobs by package identity. Artifact trust is evidence-backed; older packages without trust records are labeled Unverified.</p><DataTable headers={["Job", "Type", "Status", "Artifact trust", "Attempts", "Created", "Updated", ""]} rows={jobs.data ?? []} renderRow={(item) => <tr key={item.id}><td><Link className="table-link mono" to={`/jobs/${item.id}`}>{item.id}</Link></td><td>{humanize(item.kind)}</td><td><StatusBadge status={item.status} /></td><td><StatusBadge status={item.artifact_trust?.status ?? "Unverified"} /></td><td>{item.attempts}</td><td>{formatDate(item.created_at)}</td><td>{formatDate(item.updated_at)}</td><td><Link className="table-link" to={`/jobs/${item.id}`}>Open →</Link></td></tr>} empty={<EmptyState title="No training job linked" description="The recent durable job window contains no completed training package for this experiment." />} /></Panel></TabsContent>
    </Tabs>
  </>;
}

function objectRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

function parseJson(value: string): unknown {
  try { return JSON.parse(value) as unknown; } catch { return value; }
}

export function PlanPage() {
  const { planJobId = "" } = useParams();
  const queryClient = useQueryClient();
  const planJob = useJob(planJobId);
  const planQuery = useQuery({ queryKey: ["plan", planJobId], queryFn: ({ signal }) => api.plan(planJobId, signal), enabled: planJob.data?.status === "SUCCEEDED" });
  const [validationId, setValidationId] = useState("");
  const [approvalId, setApprovalId] = useState("");
  const [approvalConfirmed, setApprovalConfirmed] = useState(false);
  const [approvalDialogOpen, setApprovalDialogOpen] = useState(false);
  const validationJob = useJob(validationId || undefined);
  const approvalJob = useJob(approvalId || undefined);
  const validate = useMutation({ mutationFn: () => api.validatePlan(planJobId), onSuccess: (job) => setValidationId(job.id) });
  const approve = useMutation({ mutationFn: (identity: string) => api.approvePlan(planJobId, identity), onSuccess: (job) => setApprovalId(job.id) });
  const navigate = useNavigate();
  const training = useMutation({ mutationFn: () => api.train(planJobId), onSuccess: (job) => { void queryClient.invalidateQueries({ queryKey: ["jobs"] }); void navigate(`/jobs/${job.id}`); } });
  useEffect(() => {
    if (approvalJob.data?.status === "SUCCEEDED") {
      void queryClient.invalidateQueries({ queryKey: ["plan", planJobId] });
    }
  }, [approvalJob.data?.status, planJobId, queryClient]);
  const identity = planQuery.data?.plan_identity;
  const approved = planQuery.data?.approval_status === "approved";
  const validationPassed = validationJob.data?.status === "SUCCEEDED";
  return <><PageHeading eyebrow="EXPERIMENT / PLAN REVIEW" title="Review plan" description="Inspect the frozen Glassbox recommendation and its Decision Ledger evidence before approving execution." actions={<Link className="button button-secondary" to="/experiments">Experiments</Link>} />
    {planJob.isPending ? <Loading /> : planJob.error ? <QueryError error={planJob.error} retry={() => void planJob.refetch()} /> : <JobProgress job={planJob.data} live={planJob.streamConnected} />}
    {planJob.data?.status === "FAILED" && <ErrorNotice message={`Plan generation failed: ${planJob.data.failure_reason ?? "The worker reported a failure."}`} />}
    {planQuery.isPending && planJob.data?.status === "SUCCEEDED" && <Loading label="Loading frozen plan and approval identity…" />}
    {planQuery.error && <QueryError error={planQuery.error} retry={() => void planQuery.refetch()} />}
    {planQuery.data && <div className="plan-layout"><div className="plan-main"><Tabs defaultValue="overview" aria-label="Plan review sections">
      <TabsList><TabsTrigger value="overview">Overview</TabsTrigger><TabsTrigger value="ledger">Decision Ledger</TabsTrigger><TabsTrigger value="frozen">Frozen plan</TabsTrigger></TabsList>
      <TabsContent value="overview"><PlanSummary plan={planQuery.data.plan.configurations} decisions={planQuery.data.plan.decisions} /></TabsContent>
      <TabsContent value="ledger"><Panel title="Decision Ledger"><p className="panel-intro">Recommendations below are returned from the plan’s ledger-linked evidence. They are not user overrides.</p>{planQuery.data.plan.decisions.length ? <div className="decision-list">{planQuery.data.plan.decisions.map((decision) => <details key={decision.decision_id} className="decision-card"><summary className="decision-top"><span className="decision-action">{humanize(decision.action)}</span><span className="confidence">{Math.round(decision.confidence * 100)}% confidence</span></summary><p>{decision.explanation}</p><div className="decision-evidence"><strong>Evidence · {decision.evidence_reference}</strong><JsonTree value={decision.evidence_summary} /></div>{decision.alternatives.length > 0 && <p className="decision-alternatives"><strong>Alternatives considered:</strong> {decision.alternatives.join(" · ")}</p>}</details>)}</div> : <EmptyState title="No decision details" description="This plan did not return Decision Ledger summaries." />}</Panel></TabsContent>
      <TabsContent value="frozen"><Panel title="Frozen plan details"><p className="small-note">This is the plan returned by Glassbox. Controls are read-only; edits require creating a revised plan through supported core workflows.</p><JsonTree value={planQuery.data.plan} /></Panel></TabsContent>
    </Tabs></div><aside className="plan-side"><Panel title="Plan identity"><span className="field-label identity-label">Canonical identity<Tooltip content="SHA-256 identity of the exact frozen configuration used by validation and approval."><button type="button" className="technical-help" aria-label="Plan identity explanation">?</button></Tooltip></span><code className="identity-code">{identity}</code><div className="approval-state"><span className={`approval-dot ${approved ? "approved" : "pending"}`} />{approved ? "Approved frozen configuration" : "Pending review"}</div><div className="plan-mini"><Meta label="Target" value={firstConfig(planQuery.data.plan.configurations)?.problem.target ?? "Not returned"} /><Meta label="Task" value={humanize(firstConfig(planQuery.data.plan.configurations)?.problem.task ?? "unknown")} /><Meta label="Training mode" value={firstConfig(planQuery.data.plan.configurations)?.training_mode ?? "Not returned"} /><Meta label="Candidates" value={String(planQuery.data.configurations.length)} /></div>
        <div className="approval-confirm"><strong>Review before approval</strong><p>Approval is bound to this exact plan identity. The worker rechecks it before training.</p>{!validationPassed && !approved && <p className="small-note">Validate this frozen plan before approval.</p>}
          {validationJob.data && <div className="mini-job"><StatusBadge status={validationJob.data.status} /><Link to={`/jobs/${validationJob.data.id}`}>Validation job</Link></div>}
          {approvalJob.data && <div className="mini-job"><StatusBadge status={approvalJob.data.status} /><Link to={`/jobs/${approvalJob.data.id}`}>Approval job</Link></div>}
          {!approved && <><Button variant="secondary" disabled={validate.isPending || validationPassed} onClick={() => validate.mutate()}>{validationPassed ? "Plan validated" : validate.isPending ? "Queueing validation…" : "Validate plan"}</Button><Dialog open={approvalDialogOpen} onOpenChange={setApprovalDialogOpen}><Button disabled={!validationPassed || approve.isPending || !identity} onClick={() => { setApprovalConfirmed(false); setApprovalDialogOpen(true); }}>Review and approve</Button><DialogContent aria-describedby="approval-dialog-description"><DialogTitle className="dialog-title">Approve this frozen plan?</DialogTitle><p id="approval-dialog-description" className="dialog-description">This action records approval for the exact configuration below. Glassbox will recheck its identity before generated training can run.</p><div className="approval-dialog-identity"><span className="field-label">Plan identity</span><code>{identity}</code><div><Meta label="Target" value={firstConfig(planQuery.data.plan.configurations)?.problem.target ?? "Not returned"} /><Meta label="Training mode" value={firstConfig(planQuery.data.plan.configurations)?.training_mode ?? "Not returned"} /><Meta label="Resource budget" value={`${firstConfig(planQuery.data.plan.configurations)?.budget.memory_gb ?? "—"} GiB · ${firstConfig(planQuery.data.plan.configurations)?.budget.threads ?? "—"} threads`} /></div></div><label className="checkline"><Checkbox checked={approvalConfirmed} onChange={(event) => setApprovalConfirmed(event.currentTarget.checked)} />I reviewed the recommendation and approve this plan identity.</label><div className="dialog-actions"><Button variant="secondary" onClick={() => setApprovalDialogOpen(false)}>Cancel</Button><Button disabled={!approvalConfirmed || approve.isPending || !identity} onClick={() => { if (identity) { approve.mutate(identity); setApprovalDialogOpen(false); } }}>{approve.isPending ? "Queueing approval…" : "Approve this plan"}</Button></div></DialogContent></Dialog></>}
          {approved && <div className="approved-box"><strong>Approval recorded</strong><p>{planQuery.data.plan.approval.actor ? `Approved by ${planQuery.data.plan.approval.actor}. ` : ""}The frozen identity remains {identity?.slice(0, 16)}…</p><Button disabled={training.isPending} onClick={() => training.mutate()}>{training.isPending ? "Queueing training…" : "Submit approved training"}</Button></div>}
          {(validate.error || approve.error || training.error) && <div role="alert" className="form-error">{errorText(validate.error ?? approve.error ?? training.error)}</div>}
          {approved && <Link className="text-link" to="/jobs">Monitor jobs →</Link>}
        </div>
      </Panel></aside></div>}
  </>;
}

function firstConfig(configurations: Record<string, PlanConfiguration>): PlanConfiguration | undefined {
  return Object.values(configurations)[0];
}

function PlanSummary({ plan, decisions }: { plan: Record<string, PlanConfiguration>; decisions: { action: string; explanation: string }[] }) {
  const configs = Object.values(plan);
  const chosen = configs[0];
  return <Panel title="Recommendation overview">
    <div className="plan-overview-grid">
      <div><span className="field-label">Target</span><strong>{chosen?.problem.target ?? "—"}</strong></div>
      <div><span className="field-label">Task</span><strong>{chosen ? humanize(chosen.problem.task) : "—"}</strong></div>
      <div><span className="field-label">Primary metric</span><strong>{chosen?.problem.primary_metric ?? "—"}</strong></div>
      <div><span className="field-label">Model candidates</span><strong>{configs.map((item) => humanize(item.model.name)).join(", ") || "—"}</strong></div>
    </div>
    {chosen && <div className="plan-detail-sections">
      <section className="plan-detail-section"><span className="field-label">Preprocessing & features</span><strong>{chosen.preprocessing.included_columns.length} included · {chosen.preprocessing.excluded_columns.length} excluded</strong><p>{chosen.preprocessing.included_columns.slice(0, 8).join(", ") || "No included feature list returned"}{chosen.preprocessing.included_columns.length > 8 ? ` and ${chosen.preprocessing.included_columns.length - 8} more` : ""}</p></section>
      <section className="plan-detail-section"><span className="field-label">Training setup</span><strong>{humanize(chosen.training_mode)} · {humanize(typeof chosen.split.strategy === "string" ? chosen.split.strategy : "strategy unavailable")}</strong><p>{chosen.model.name} · seed {chosen.model.seed} · {humanize(chosen.problem.primary_metric)}</p></section>
      <section className="plan-detail-section"><span className="field-label">Resource estimate</span><strong>{chosen.budget.memory_gb} GiB · {chosen.budget.threads} threads</strong><p>Time budget: {chosen.budget.time_minutes} minutes</p></section>
    </div>}
    <div className="recommendation-callout"><span className="recommendation-mark">✳</span><div><strong>{decisions.length} ledgered recommendation{decisions.length === 1 ? "" : "s"}</strong><p>Open Decision Ledger to review explanations, evidence, confidence, and alternatives.</p></div></div>
  </Panel>;
}

export function JobsPage() {
  const query = useQuery({ queryKey: ["jobs"], queryFn: ({ signal }) => api.jobs(signal), refetchInterval: 5_000 });
  const [filter, setFilter] = useState("ALL");
  const rows = useMemo(() => (query.data ?? []).filter((job) => filter === "ALL" || job.status === filter), [filter, query.data]);
  return <>
    <PageHeading eyebrow="EXECUTION" title="Jobs" description="Durable queue records and the latest progress snapshots reported by workers." />
    {query.isPending ? <Loading /> : query.error ? <QueryError error={query.error} retry={() => void query.refetch()} /> : <Panel title="Job queue" action={<label className="filter-select">Filter <select value={filter} onChange={(event) => setFilter(event.target.value)}><option value="ALL">All statuses</option>{["QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "CANCELLED", "TIMED_OUT"].map((status) => <option key={status}>{status}</option>)}</select></label>}>
      <DataTable headers={["Job", "Type", "Status", "Latest stage", "Updated"]} rows={rows} renderRow={(job) => <tr key={job.id}><td><Link className="table-link mono" to={`/jobs/${job.id}`}>{job.id.slice(0, 14)}…</Link></td><td>{humanize(job.kind)}</td><td><StatusBadge status={job.status} /></td><td>{job.progress?.stage ? humanize(job.progress.stage) : <span className="text-muted-foreground">No progress snapshot</span>}</td><td>{formatDate(job.updated_at)}</td></tr>} empty={<EmptyState title="No jobs match" description="Choose another status or submit work from a dataset or plan." />} />
    </Panel>}
  </>;
}

export function JobPage() {
  const { jobId = "" } = useParams();
  const job = useJob(jobId);
  const succeeded = job.data?.status === "SUCCEEDED";
  const supportedResults = ["eda", "training", "verification", "prediction", "failure_analysis"];
  const hasTypedResult = Boolean(job.data && supportedResults.includes(job.data.kind));
  const summary = useQuery({
    queryKey: ["job-result-summary", jobId],
    queryFn: ({ signal }) => api.jobResult(jobId, signal),
    enabled: succeeded,
    retry: false,
  });
  const result = useQuery({
    queryKey: ["result", job.data?.kind, jobId],
    queryFn: ({ signal }) => api.result(job.data!.kind === "failure_analysis" ? "failure-analysis" : job.data!.kind as "eda" | "training" | "verification" | "prediction", jobId, signal),
    enabled: succeeded && hasTypedResult,
  });
  const artifacts = useQuery({
    queryKey: ["job-artifacts", jobId],
    queryFn: ({ signal }) => api.artifacts(jobId, signal),
    enabled: succeeded && job.data?.kind !== "ingest" && supportedResults.includes(job.data?.kind ?? ""),
  });
  return (
    <>
      <PageHeading eyebrow="EXECUTION / JOB" title={job.data ? humanize(job.data.kind) : "Job detail"} description="Live status is updated from durable worker snapshots. Disconnected progress snapshots may be coalesced." actions={<Link className="button button-secondary" to="/jobs">All jobs</Link>} />
      {job.isPending ? <Loading /> : job.error ? <QueryError error={job.error} retry={() => void job.refetch()} /> : (
        <>
          <JobProgress job={job.data} live={job.streamConnected} />
          {succeeded && <>
            {summary.isPending && summary.fetchStatus === "fetching" && <Loading label="Loading persisted job summary…" />}
            {summary.error && <QueryError error={summary.error} retry={() => void summary.refetch()} />}
            {summary.data && <JobSummaryResult summary={summary.data} kind={job.data.kind} />}
          </>}
          {job.data.kind === "training" && job.data.status === "SUCCEEDED" ? <Tabs defaultValue="training" className="training-tabs">
            <TabsList aria-label="Training and verification"><TabsTrigger value="training">Training results</TabsTrigger><TabsTrigger value="verification">Package verification</TabsTrigger></TabsList>
            <TabsContent value="training">
              <ArtifactsPanel jobId={job.data.id} query={artifacts} />
              {result.isPending && result.fetchStatus === "fetching" && <Loading label="Loading verified training metrics…" />}
              {result.error && <QueryError error={result.error} retry={() => void result.refetch()} />}
              {result.data && <div id="result"><ResultView result={result.data} kind={job.data.kind} /></div>}
            </TabsContent>
            <TabsContent value="verification"><VerificationPanel trainingJobId={job.data.id} /></TabsContent>
          </Tabs> : hasTypedResult && <>
            {result.isPending && result.fetchStatus === "fetching" && <Loading label={`Loading ${humanize(job.data.kind).toLowerCase()} report…`} />}
            {result.error && <QueryError error={result.error} retry={() => void result.refetch()} />}
            {result.data && <div id="result"><ResultView result={result.data} kind={job.data.kind} /></div>}
              {supportedResults.includes(job.data.kind) && <ArtifactsPanel jobId={job.data.id} query={artifacts} />}
          </>}
        </>
      )}
    </>
  );
}

function JobSummaryResult({ summary, kind }: { summary: ResultRecord; kind: string }) {
  if (kind === "ingest") {
    const dataset = summary.dataset;
    if (!dataset) {
      return <Panel title="Ingestion result" className="result-panel"><EmptyState title="Dataset details are unavailable" description={summary.dataset_message ?? "The ingestion job completed, but its registered dataset could not be resolved."} /></Panel>;
    }
    return <Panel title="Ingested dataset" className="result-panel" action={<Link className="button button-secondary" to={`/datasets/${dataset.dataset_hash}`}>Open dataset</Link>}>
      <p className="panel-intro">Registered content identity and schema from the completed ingestion. Missing-value analysis is available from EDA, not this ingestion summary.</p>
      <div className="metadata-grid">
        <Meta label="Dataset" value={dataset.name} />
        <Meta label="Rows · columns" value={`${dataset.rows.toLocaleString()} · ${dataset.columns}`} />
        <Meta label="Source format" value={dataset.format.toUpperCase()} />
        <Meta label="Source file" value={formatBytes(dataset.source_size_bytes)} />
        <Meta label="Stored data" value={formatBytes(dataset.stored_size_bytes)} />
        <Meta label="Ingestion time" value={summary.wall_seconds == null ? "Not recorded" : `${summary.wall_seconds.toFixed(2)} s`} />
        <Meta label="Peak sampled RSS" value={summary.peak_rss_mb == null ? "Not recorded" : `${summary.peak_rss_mb.toFixed(1)} MiB`} />
        <Meta label="Dataset SHA-256" value={dataset.dataset_hash} mono />
      </div>
      {dataset.schema.length > 0 && <div className="table-wrap ingestion-schema"><DataTable headers={["Column", "Detected type", "Nullable"]} rows={dataset.schema} renderRow={(column) => <tr key={column.name}><td>{column.name}</td><td>{column.logical_type}</td><td>{column.nullable == null ? "Unknown" : column.nullable ? "Yes" : "No"}</td></tr>} empty={<EmptyState title="Schema unavailable" description="No schema summary was recorded." />} /></div>}
      {dataset.schema_truncated && <p className="small-note">The API limits this result preview to 200 columns. Open the dataset to continue review.</p>}
      {dataset.warnings.length > 0 && <div className="warning-note">{dataset.warnings.map((warning) => <p key={warning}>{warning}</p>)}</div>}
      <details className="ingestion-decisions"><summary>Recorded ingestion decisions ({dataset.ingestion_decisions.length})</summary><p className="small-note">These are persisted ingestion decisions, not EDA recommendations or training transformations.</p><JsonTree value={dataset.ingestion_decisions} /></details>
      <p className="small-note">Registration identity · <code className="mono">{dataset.id}</code></p>
    </Panel>;
  }
  return <Panel title={`${humanize(kind)} execution summary`} className="result-panel"><div className="metadata-grid">
    <Meta label="Operation" value={summary.operation ? humanize(summary.operation) : humanize(kind)} />
    <Meta label="Terminal state" value={summary.status ? humanize(summary.status) : "Succeeded"} />
    <Meta label="Attempt" value={summary.attempt == null ? "Not recorded" : String(summary.attempt)} />
    <Meta label="Execution time" value={summary.wall_seconds == null ? "Not recorded" : `${summary.wall_seconds.toFixed(2)} s`} />
    <Meta label="Peak sampled RSS" value={summary.peak_rss_mb == null ? "Not recorded" : `${summary.peak_rss_mb.toFixed(1)} MiB`} />
  </div></Panel>;
}

function ArtifactsPanel({ jobId, query }: { jobId: string; query: ReturnType<typeof useQuery<JobArtifactList>> }) {
  if (query.isPending && query.fetchStatus === "fetching") return <Loading label="Loading persisted artifact references…" />;
  if (query.error) return <QueryError error={query.error} retry={() => void query.refetch()} />;
  const artifacts = query.data?.artifacts ?? [];
  const featured = artifacts.filter((artifact) => artifact.available !== false && ["training-script", "model-package"].includes(artifact.id));
  return <Panel title="Training artifacts" className="result-panel">
    <p className="panel-intro">Files are read from this job’s persisted result. Training package files are checked against their manifest before access. Integrity confirms file identity, not model quality or leakage-free features.</p>
    <div className="failure-safe-policy" role="status"><strong>Artifact trust: {query.data?.artifact_trust?.status ?? "Unverified"}</strong><span>{query.data?.artifact_trust?.evidence_integrity === "invalid" ? "Stored trust evidence failed integrity verification and analysis is blocked. " : ""}The downloaded package ZIP includes this trust status and its evidence history as a separate transport file; the immutable package manifest and model bytes are unchanged.</span></div>
    {featured.length > 0 && <div className="artifact-featured"><span className="artifact-featured-label">Primary training outputs</span>{featured.map((artifact) => <a className="button artifact-download-primary" key={artifact.id} href={api.artifactUrl(jobId, artifact.id)} download={artifact.filename}>{artifact.id === "training-script" ? "Download training.py" : "Download model package"}</a>)}</div>}
    {artifacts.length ? <ul className="artifact-list">{artifacts.filter((artifact) => !featured.some((item) => item.id === artifact.id)).map((artifact) => <li key={artifact.id}>
      <div><strong>{artifact.label}</strong><span className="small-note">{artifact.available === false ? artifact.unavailable_message ?? "This persisted artifact is unavailable." : `${artifact.filename} · ${formatBytes(artifact.size_bytes)}${artifact.id === "model-package" ? " uncompressed contents; ZIP size varies" : ""}${artifact.identity_sha256 ? ` · ${artifact.id === "model-package" ? "Manifest SHA-256" : "SHA-256"} ${artifact.identity_sha256}` : ""}`}</span></div>
      {artifact.available === false ? <span className="small-note">Unavailable</span> : <a className="button button-secondary artifact-download" href={api.artifactUrl(jobId, artifact.id)} download={artifact.filename}>Download</a>}
    </li>)}</ul> : <EmptyState title="No downloadable artifacts" description="This completed job does not have a supported persisted artifact." />}
    {query.data?.pickle_export && <p className="small-note pickle-note">{query.data.pickle_export.message} Pickle files can execute code when loaded; use only trusted exports.</p>}
  </Panel>;
}

const DISPLAY_METRICS = new Set([
  "accuracy",
  "precision",
  "recall",
  "f1",
  "roc_auc",
  "average_precision",
  "mae",
  "rmse",
  "r2",
  "log_loss",
]);

function RecordedTrainingMetrics({ value }: { value: unknown }) {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  const groups = Object.entries(value as Record<string, unknown>)
    .filter(([name, group]) => ["train", "validation", "test"].includes(name) && typeof group === "object" && group !== null && !Array.isArray(group))
    .map(([name, group]) => ({
      name,
      metrics: Object.entries(group as Record<string, unknown>).filter(
        ([metric, recorded]) => DISPLAY_METRICS.has(metric) && typeof recorded === "number" && Number.isFinite(recorded),
      ),
    }))
    .filter((group) => group.metrics.length > 0);

  if (!groups.length) return null;
  return <div className="recorded-training-metrics" aria-label="Recorded training metrics">
    {groups.map((group) => <section className="recorded-training-metric-group" key={group.name}>
      <h3>{humanize(group.name)} metrics</h3>
      <div className="recorded-training-metric-grid">{group.metrics.map(([name, value]) => <div className="recorded-training-metric" key={name}>
        <span className="field-label">{humanize(name)}</span>
        <strong>{new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 }).format(value as number)}</strong>
      </div>)}</div>
    </section>)}
  </div>;
}

function ResultView({ result, kind }: { result: ResultRecord; kind: string }) {
  const title = `${humanize(kind)} result`;
  return <Panel title={title} className="result-panel"><div className="result-meta"><span>{result.operation ? humanize(result.operation) : "Verified job artifact"}</span>{result.achieved_tier && <span className="tier-tag">{result.achieved_tier}</span>}{result.verification_status && <StatusBadge status={result.verification_status} />}</div>{kind === "training" && <p className="warning-note integrity-scope-note">Package integrity confirms that stored bytes match the manifest. It does not establish model quality or rule out feature leakage. Review the approved plan and Decision Ledger before treating this run as suitable for use; historical runs may predate target-aware leakage review.</p>}{result.artifact == null ? <EmptyState title="No report artifact was stored" description="The job completed, but this workflow did not persist an additional typed report." /> : kind === "training" ? <><RecordedTrainingMetrics value={result.artifact} /><details className="persisted-result-details"><summary>View full recorded training result</summary><JsonTree value={result.artifact} /></details></> : <JsonTree value={result.artifact} />}</Panel>;
}

function VerificationPanel({ trainingJobId }: { trainingJobId: string }) {
  const navigate = useNavigate();
  const [tier, setTier] = useState("integrity");
  const [authorized, setAuthorized] = useState(false);
  const [dataset, setDataset] = useState("");
  const verify = useMutation({ mutationFn: () => tier === "integrity" ? api.verify(trainingJobId, {}) : api.verify(trainingJobId, { tier: tier as "T1" | "T2" | "T3", execute_generated_code: true, ...(dataset ? { dataset } : {}) }), onSuccess: (job) => void navigate(`/jobs/${job.id}`) });
  return <Panel title="Verify package"><p className="panel-intro">Integrity verification checks the package manifest without loading the model or executing code. Reproduction tiers differ: T1 exact, T2 tolerance-based, and T3 approximate across package versions.</p><form className="verification-form" onSubmit={(event) => { event.preventDefault(); verify.mutate(); }}><FormLabel htmlFor="verify-tier">Verification request</FormLabel><Select id="verify-tier" value={tier} onChange={(event) => { setTier(event.target.value); setAuthorized(false); }}><option value="integrity">Package integrity (no code execution)</option><option value="T1">T1 · exact reproduction</option><option value="T2">T2 · tolerance-based reproduction</option><option value="T3">T3 · approximate reproduction</option></Select>{tier !== "integrity" && <><FormLabel htmlFor="verify-dataset">Registered dataset hash prefix</FormLabel><Input id="verify-dataset" value={dataset} onChange={(event) => setDataset(event.target.value)} minLength={8} maxLength={64} placeholder="Required by every reproduction tier" /><label className="checkline"><Checkbox checked={authorized} onChange={(event) => setAuthorized(event.target.checked)} />I trust this package and authorize execution of its generated training code.</label><p className="warning-note">Generated package code will run in a monitored subprocess. Monitoring is not a security sandbox.</p></>}<Button disabled={verify.isPending || (tier !== "integrity" && (!authorized || dataset.length < 8))}>{verify.isPending ? "Submitting…" : "Queue verification"}</Button>{verify.error && <div role="alert" className="form-error">{errorText(verify.error)}</div>}</form></Panel>;
}

export function PredictionsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: ({ signal }) => api.jobs(signal), refetchInterval: 8_000 });
  const [uploads, setUploads] = useState(getRecentUploads());
  const [trainingId, setTrainingId] = useState("");
  const [uploadId, setUploadId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const upload = useMutation({ mutationFn: (selected: File) => api.uploadDataset(selected, (loaded, total) => setUploadProgress(Math.round((loaded / total) * 100))), onSuccess: (result, selected) => { rememberUpload(selected.name, result); const recent = getRecentUploads(); setUploads(recent); setUploadId(result.upload_id); void queryClient.invalidateQueries({ queryKey: ["jobs"] }); } });
  const predict = useMutation({ mutationFn: () => api.predict(trainingId, uploadId), onSuccess: (job) => { void queryClient.invalidateQueries({ queryKey: ["jobs"] }); void navigate(`/jobs/${job.id}`); } });
  const packages = (jobs.data ?? []).filter((job) => job.kind === "training" && job.status === "SUCCEEDED");
  return <><PageHeading eyebrow="INFERENCE" title="Predictions" description="Select a verified training package and submit raw CSV or Parquet input through the existing Glassbox prediction workflow." />
    <div className="prediction-layout"><Panel title="1 · Choose a package"><p className="warning-note integrity-scope-note">Successful status and package integrity do not establish model quality or exclude data leakage. Older training jobs may predate target-aware review. Open the job and inspect its approved plan and Decision Ledger before using a package.</p><FormLabel htmlFor="training-package">Completed training jobs</FormLabel><Select id="training-package" value={trainingId} onChange={(event) => setTrainingId(event.target.value)}><option value="">Select a successful training job</option>{packages.map((job) => <option key={job.id} value={job.id}>{job.id.slice(0, 12)}… · {formatDate(job.updated_at)}</option>)}</Select>{!jobs.isPending && !packages.length && <p className="small-note">No completed training package is available yet. Approve a plan and submit training first.</p>}</Panel>
      <Panel title="2 · Choose raw input"><p className="panel-intro">Prediction accepts an upload ID created by the dataset upload endpoint. Uploading here also queues ingestion; prediction reads the original raw upload using the package schema.</p><FormLabel htmlFor="prediction-upload">Upload CSV or Parquet</FormLabel><Input id="prediction-upload" className="file-input" type="file" accept=".csv,.parquet" onChange={(event) => { const candidate = event.currentTarget.files?.[0]; if (!candidate) return; const ext = candidate.name.toLowerCase().split(".").pop(); if (ext !== "csv" && ext !== "parquet") { setFile(null); setFileError("Choose a CSV or Parquet file."); return; } if (candidate.size > MAX_UPLOAD_BYTES) { setFile(null); setFileError("This file exceeds the 100 MiB upload limit."); return; } setFile(candidate); setFileError(null); }} />{file && <div className="selected-file"><span aria-hidden="true">▤</span><span><strong>{file.name}</strong><small>{formatBytes(file.size)}</small></span></div>}{fileError && <div role="alert" className="form-error">{fileError}</div>}<div className="inline-actions"><Button variant="secondary" disabled={!file || upload.isPending} onClick={() => { if (file) { setUploadProgress(0); upload.mutate(file); } }}>{upload.isPending ? `Uploading ${uploadProgress ?? 0}%` : "Upload prediction input"}</Button></div>{upload.error && <div role="alert" className="form-error">{errorText(upload.error)}</div>}
        <FormLabel htmlFor="existing-upload">Or use a recent upload from this browser session</FormLabel><Select id="existing-upload" value={uploadId} onChange={(event) => setUploadId(event.target.value)}><option value="">Select a raw upload</option>{uploads.map((item) => <option key={item.uploadId} value={item.uploadId}>{item.filename} · {item.uploadId.slice(0, 8)}</option>)}</Select>{uploadId && <div className="upload-picked"><span className="status-dot" />Raw upload ready · {uploads.find((item) => item.uploadId === uploadId)?.filename ?? uploadId}</div>}
      </Panel><Panel title="3 · Submit prediction"><div className="schema-hint"><strong>Input schema</strong><p>The server verifies the uploaded columns against the frozen package schema. Do not include the training target. Mismatches fail with a Glassbox validation error.</p></div><Button disabled={!trainingId || !uploadId || predict.isPending} onClick={() => predict.mutate()}>{predict.isPending ? "Submitting job…" : "Submit prediction job"}</Button>{predict.error && <div role="alert" className="form-error">{errorText(predict.error)}</div>}</Panel></div>
    </>;
}

function DatasetRow({ dataset }: { dataset: DatasetRecord }) {
  return <Link className="dataset-row" to={`/datasets/${dataset.dataset_hash}`}><span className="dataset-row-main"><strong title={dataset.name}>{datasetDisplayName(dataset)}</strong><small>{dataset.rows.toLocaleString()} rows · {dataset.columns} columns · <code title={dataset.dataset_hash}>{dataset.dataset_hash.slice(0, 12)}…</code></small></span><span className="row-arrow" aria-hidden="true">↗</span></Link>;
}

function datasetDisplayName(dataset: DatasetRecord): string {
  const upload = getRecentUploads().find((item) => item.sha256 === dataset.dataset_hash);
  if (upload?.filename) return upload.filename;
  const name = dataset.name.trim();
  const baseName = name.replace(/\.[^.]+$/, "");
  if (/^[a-f\d]{24,64}$/i.test(baseName)) return "Uploaded dataset";
  return name || `Dataset · ${dataset.dataset_hash.slice(0, 8)}…`;
}

export function NotFoundPage() {
  return <PageHeading eyebrow="NOT FOUND" title="This page isn't here" description="The link may be stale, or the requested resource may have been removed." actions={<Link className="button button-primary" to="/workspace">Return to overview</Link>} />;
}

export function RecentDatasetTable({ datasets }: { datasets: DatasetRecord[] }) {
  return <div className="stack-list">{datasets.slice(0, 5).map((dataset) => <DatasetRow key={dataset.id} dataset={dataset} />)}</div>;
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KiB", "MiB", "GiB", "TiB"];
  let value = bytes / 1024;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) { value /= 1024; index += 1; }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[index]}`;
}
