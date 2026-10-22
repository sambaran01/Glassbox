import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { api, type JobRecord } from "../lib/api";
import { formatDate } from "../lib/format";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogTitle, Button, Panel, StatusBadge } from "./ui";

const terminalStates = new Set(["SUCCEEDED", "FAILED", "CANCELLED", "TIMED_OUT"]);

export function JobProgress({ job, live = false, compact = false }: { job: JobRecord; live?: boolean; compact?: boolean }) {
  const queryClient = useQueryClient();
  const [cancelOpen, setCancelOpen] = useState(false);
  const cancel = useMutation({
    mutationFn: () => api.cancelJob(job.id),
    onSuccess: (updated) => {
      queryClient.setQueryData(["job", job.id], updated);
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      toast.success("Cancellation requested", { description: "The worker will acknowledge the request and stop its owned process." });
    },
  });
  const mayCancel = ["QUEUED", "RUNNING"].includes(job.status) && !job.cancel_requested;
  const snapshot = job.progress;
  if (compact && job.status === "SUCCEEDED") return null;
  const content = <>
      {!compact && <div className="job-detail-grid">
        <div><span className="field-label">Job ID</span><code>{job.id}</code></div>
        <div><span className="field-label">Operation</span><strong>{job.kind.replaceAll("_", " ")}</strong></div>
        <div><span className="field-label">Attempts</span><strong>{snapshot?.attempt ?? job.attempts}</strong></div>
        <div><span className="field-label">Created</span><strong>{formatDate(job.created_at)}</strong></div>
        <div><span className="field-label">Last updated</span><strong>{formatDate(job.updated_at)}</strong></div>
        <div><span className="field-label">Progress connection</span><strong>{live ? "Live snapshot stream" : "Latest durable snapshot"}</strong></div>
      </div>}
      <div className="progress-stage" aria-live="polite">
        <span className={`stage-icon ${job.status === "SUCCEEDED" ? "stage-done" : ""}`}>{job.status === "SUCCEEDED" ? "✓" : job.status === "FAILED" ? "!" : "·"}</span>
        <div><strong>{snapshot?.stage ? snapshot.stage.replaceAll("_", " ") : job.status === "QUEUED" ? "Waiting in queue" : job.status.toLowerCase()}</strong><p>{snapshot?.message ?? (job.cancel_requested ? "Cancellation requested; the worker is stopping the owned process." : job.status === "SUCCEEDED" ? "Workflow completed. The recorded result is available." : "The queue has not recorded a progress message for this stage.")}</p>
          {snapshot?.completed_units != null && snapshot.total_units != null && <small>{snapshot.completed_units.toLocaleString()} of {snapshot.total_units.toLocaleString()} units reported</small>}
          {snapshot?.completed_units != null && snapshot.total_units == null && <small>{snapshot.completed_units.toLocaleString()} units reported</small>}
        </div>
      </div>
      {job.failure_reason && <div className="failure-box"><strong>Failure reason</strong><p>{job.failure_reason.replaceAll("_", " ")}</p><small>The API exposes the stable failure category for this job. Internal exception details and paths are not returned.</small></div>}
      <div className="job-actions">
        {mayCancel && <><Button variant="danger" disabled={cancel.isPending} onClick={() => setCancelOpen(true)}>{cancel.isPending ? "Requesting…" : "Cancel job"}</Button><AlertDialog open={cancelOpen} onOpenChange={setCancelOpen}><AlertDialogContent aria-describedby="cancel-job-description"><AlertDialogTitle className="dialog-title">Cancel this job?</AlertDialogTitle><AlertDialogDescription id="cancel-job-description" className="dialog-description">Glassbox will record a cancellation request and ask the worker to stop the process it owns. Work already published may remain available.</AlertDialogDescription><div className="dialog-actions"><AlertDialogCancel>Keep running</AlertDialogCancel><AlertDialogAction onClick={() => cancel.mutate()}>Request cancellation</AlertDialogAction></div></AlertDialogContent></AlertDialog></>}
        {job.cancel_requested && !terminalStates.has(job.status) && <span className="muted-text">Cancellation is pending worker acknowledgement.</span>}
        {cancel.error && <span role="alert" className="inline-error">{cancel.error.message}</span>}
      {job.status === "SUCCEEDED" && !compact && <Link className="text-link" to={`/jobs/${job.id}#result`}>View result</Link>}
      </div>
    </>;
  return compact ? <div className="job-progress-inline" aria-label="Execution status">{content}</div> : <Panel title="Execution status" action={<StatusBadge status={job.status} />}>{content}</Panel>;
}
