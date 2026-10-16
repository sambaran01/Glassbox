import type { ReactNode } from "react";
import { NavLink, Link, Outlet } from "react-router-dom";
import type { JobRecord, JobStatus } from "../lib/api";
import { formatDate, humanize } from "../lib/format";

const navigation = [
  { to: "/", label: "Overview", end: true },
  { to: "/datasets", label: "Datasets" },
  { to: "/experiments", label: "Experiments" },
  { to: "/jobs", label: "Jobs" },
  { to: "/predictions", label: "Predictions" },
];

export function AppShell() {
  return (
    <div className="app-frame">
      <aside className="sidebar">
        <Link className="brand" to="/" aria-label="Glassbox home">
          <span className="brand-mark" aria-hidden="true">G</span>
          <span><strong>glassbox</strong><small>ML workspace</small></span>
        </Link>
        <div className="nav-caption">WORKSPACE</div>
        <nav aria-label="Main navigation" className="main-nav">
          {navigation.map((item) => (
            <NavLink key={item.to} end={item.end} to={item.to}>
              <span className={`nav-symbol nav-${item.label.toLowerCase()}`} aria-hidden="true" />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="local-note"><span className="online-dot" />Local service</div>
          <p>Explainable work.<br />Reproducible results.</p>
          <span className="version-label">M6 · service preview</span>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <span className="breadcrumb">Glassbox <span>/</span> Workspace</span>
          <div className="topbar-right"><span className="secure-label">LOCAL WORKSPACE</span><span className="user-mark" aria-label="Local user">G</span></div>
        </header>
        <main id="main-content" className="main-content"><Outlet /></main>
      </div>
    </div>
  );
}

export function PageHeading({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="page-heading">
      <div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h1>{title}</h1>{description && <p>{description}</p>}</div>
      {actions && <div className="heading-actions">{actions}</div>}
    </div>
  );
}

export function Button({
  children,
  variant = "primary",
  className = "",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "quiet" | "danger" }) {
  return <button className={`button button-${variant} ${className}`} {...props}>{children}</button>;
}

export function Panel({ title, action, children, className = "" }: { title?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={`panel ${className}`}>{(title || action) && <div className="panel-header">{title && <h2>{title}</h2>}{action}</div>}{children}</section>;
}

export function Loading({ label = "Loading workspace data…" }: { label?: string }) {
  return <div role="status" className="loading-state"><span className="spinner" />{label}</div>;
}

export function EmptyState({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="empty-state"><span className="empty-glyph" aria-hidden="true">◇</span><h3>{title}</h3><p>{description}</p>{action}</div>;
}

export function ErrorNotice({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return <div role="alert" className="error-notice"><strong>Something needs attention</strong><p>{message}</p>{onRetry && <Button variant="secondary" onClick={onRetry}>Try again</Button>}</div>;
}

const statusClass: Record<JobStatus, string> = {
  QUEUED: "queued",
  RUNNING: "running",
  SUCCEEDED: "succeeded",
  FAILED: "failed",
  CANCELLED: "cancelled",
  TIMED_OUT: "timed-out",
};

export function StatusBadge({ status }: { status: JobStatus | string }) {
  const normalized = status.toUpperCase() as JobStatus;
  return <span className={`status-badge status-${statusClass[normalized] ?? "unknown"}`}><span className="status-dot" />{status.replaceAll("_", " ")}</span>;
}

export function JobSummary({ job, compact = false }: { job: JobRecord; compact?: boolean }) {
  const progress = job.progress;
  const terminal = ["SUCCEEDED", "FAILED", "CANCELLED", "TIMED_OUT"].includes(job.status);
  return (
    <div className={`job-summary ${compact ? "job-summary-compact" : ""}`}>
      <div className="job-summary-top"><div><div className="job-type">{job.kind.replaceAll("_", " ")}</div><Link className="mono-link" to={`/jobs/${job.id}`}>{job.id.slice(0, 12)}…</Link></div><StatusBadge status={job.status} /></div>
      {!compact && <div className="job-summary-progress">{progress?.stage ? <><strong>{progress.stage.replaceAll("_", " ")}</strong><span>{progress.message || (terminal ? "Latest recorded stage" : "Working through the current stage")}</span></> : <span>{job.status === "QUEUED" ? "Waiting for an available worker" : "No progress snapshot has been reported yet"}</span>}</div>}
      <div className="job-summary-foot"><span>Updated {formatDate(job.updated_at)}</span>{job.failure_reason && <span className="failure-label">{job.failure_reason}</span>}</div>
    </div>
  );
}

export function JsonTree({ value, depth = 0 }: { value: unknown; depth?: number }) {
  if (value === null || value === undefined) return <span className="json-null">Not available</span>;
  if (typeof value !== "object") return <span className={`json-scalar json-${typeof value}`}>{String(value)}</span>;
  if (depth >= 4) return <span className="json-muted">Nested details</span>;
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="json-muted">None</span>;
    return <ul className="json-list">{value.slice(0, 30).map((item, index) => <li key={index}><JsonTree value={item} depth={depth + 1} /></li>)}{value.length > 30 && <li className="json-muted">{value.length - 30} more items</li>}</ul>;
  }
  const entries = Object.entries(value as Record<string, unknown>);
  if (!entries.length) return <span className="json-muted">None</span>;
  return <dl className="json-grid">{entries.slice(0, 50).map(([key, child]) => <div className="json-field" key={key}><dt>{humanize(key)}</dt><dd><JsonTree value={child} depth={depth + 1} /></dd></div>)}{entries.length > 50 && <div className="json-muted">{entries.length - 50} additional fields</div>}</dl>;
}

export function DataTable<T>({ headers, rows, renderRow, empty }: { headers: string[]; rows: T[]; renderRow: (row: T) => ReactNode; empty: ReactNode }) {
  if (!rows.length) return <>{empty}</>;
  return <div className="table-wrap"><table><thead><tr>{headers.map((header) => <th key={header}>{header}</th>)}</tr></thead><tbody>{rows.map(renderRow)}</tbody></table></div>;
}
