import { useState } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { api } from "../lib/api";
import { EmptyState, ErrorNotice, Loading } from "./ui";

type RecordValue = Record<string, unknown>;

interface ModelDiagnosticsProps {
  jobId: string;
  available: boolean;
  query: UseQueryResult<unknown, Error>;
}

function record(value: unknown): RecordValue | undefined {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? value as RecordValue
    : undefined;
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function number(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function label(value: unknown): string {
  if (typeof value === "string") return value.replaceAll("_", " ");
  return value == null ? "Not recorded" : String(value);
}

function formatMetric(value: unknown): string {
  const parsed = number(value);
  return parsed === undefined ? "Not recorded" : new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 }).format(parsed);
}

function pct(value: unknown): string {
  const parsed = number(value);
  return parsed === undefined ? "Not recorded" : `${parsed.toFixed(2)}%`;
}

function identity(value: unknown): string {
  return typeof value === "string" ? value : "Not recorded";
}

export function ModelDiagnostics({ jobId, available, query }: ModelDiagnosticsProps) {
  const [matrixPartition, setMatrixPartition] = useState("validation");
  const [normalized, setNormalized] = useState(false);

  if (!jobId) {
    return <EmptyState title="No training run" description="Training diagnostics are attached to the completed training job." />;
  }
  if (!available) {
    return <EmptyState title="Diagnostics not recorded" description="This package predates the versioned training diagnostics report or the run did not produce one. Glassbox does not reconstruct model diagnostics after training." />;
  }
  if (query.error) {
    return <ErrorNotice message={query.error.message || "The verified diagnostics report could not be loaded."} onRetry={() => void query.refetch()} />;
  }
  if (query.isPending && query.fetchStatus === "fetching") {
    return <Loading label="Loading manifest-verified model diagnostics…" />;
  }

  const report = record(query.data);
  if (!report || report.schema_version !== 1) {
    return <ErrorNotice message="The stored model diagnostics report is missing or has an unsupported schema version." onRetry={() => void query.refetch()} />;
  }

  const provenance = record(report.provenance) ?? {};
  const split = record(report.split) ?? {};
  const counts = record(split.counts) ?? {};
  const percentages = record(split.percentages) ?? {};
  const partitions = record(report.partitions) ?? {};
  const learning = record(report.learning_curve) ?? {};
  const generalization = record(report.generalization) ?? {};
  const importance = record(report.feature_importance) ?? {};
  const classDistribution = record(split.class_distribution) ?? {};
  const warnings = list(report.warnings).filter((item): item is string => typeof item === "string");
  const metricDefinitions = record(provenance.metric_definitions) ?? {};

  return (
    <div className="model-diagnostics">
      <header className="diagnostics-heading">
        <div>
          <span className="diagnostics-kicker">MEASURED DURING GENERATED EXECUTION</span>
          <h2>Model diagnostics</h2>
          <p>Partition metrics, estimator outputs, and bounded visual samples from this approved run.</p>
        </div>
        <div className="diagnostics-downloads">
          <a className="button button-secondary" href={api.artifactUrl(jobId, "diagnostics")} download="diagnostics.json">Download report</a>
          {importance.status === "available" && <a className="button button-quiet" href={api.artifactUrl(jobId, "feature-importance")} download="feature-importance.json">Full importance data</a>}
        </div>
      </header>

      <dl className="diagnostics-provenance">
        <DiagnosticMeta label="Task" value={label(provenance.task)} />
        <DiagnosticMeta label="Model" value={label(provenance.model_identity)} />
        <DiagnosticMeta label="Training mode" value={label(provenance.training_mode)} />
        <DiagnosticMeta label="Primary metric" value={label(metricDefinitions.primary_metric)} />
        <DiagnosticMeta label="Dataset identity" value={identity(provenance.dataset_identity)} mono />
        <DiagnosticMeta label="Approved plan" value={identity(provenance.approved_plan_identity)} mono />
      </dl>

      <section className="diagnostics-section" aria-labelledby="diag-split-title">
        <div className="diagnostics-section-heading"><div><span className="diagnostics-kicker">DATA PARTITIONS</span><h3 id="diag-split-title">Split and support</h3></div><span className="diagnostics-quiet">Seed {label(split.seed)} · {label(split.strategy)}</span></div>
        <div className="split-track" role="img" aria-label={splitDescription(counts, percentages)}>
          {(["train", "validation", "test", "omitted"] as const).map((part) => {
            const width = Math.max(0, Math.min(100, number(percentages[part]) ?? percentage(counts[part], counts.eligible)));
            return width > 0 ? <span key={part} className={`split-segment split-${part}`} style={{ width: `${width}%` }} title={`${label(part)}: ${countText(counts[part])} rows`} /> : null;
          })}
        </div>
        <div className="split-legend">
          {(["train", "validation", "test", "omitted"] as const).map((part) => <div key={part}><span className={`split-key split-${part}`} /><span>{label(part)}</span><strong>{countText(counts[part])}</strong><small>{pct(percentages[part] ?? percentage(counts[part], counts.eligible))}</small></div>)}
        </div>
        <div className="diagnostics-note-row">
          <span>Eligible {countText(counts.eligible)} / {countText(counts.original)} rows</span>
          <span>Excluded {countText(counts.excluded)} · diagnostics train sample {countText(record(partitions.train)?.rows)} of {countText(record(partitions.train)?.source_partition_rows)}</span>
        </div>
        <p className="diagnostics-footnote">Train metrics may use the deterministic sample shown above. Validation and test metrics use the persisted partition evaluation. Glassbox reports leakage checks as “not performed” unless an audit was actually recorded.</p>
        {record(split.leakage_checks) && <p className="diagnostics-footnote">Leakage audit: {label(record(split.leakage_checks)?.status)} — {label(record(split.leakage_checks)?.reason)}</p>}
        <ClassDistribution distribution={classDistribution} />
      </section>

      <section className="diagnostics-section" aria-labelledby="diag-metrics-title">
        <div className="diagnostics-section-heading"><div><span className="diagnostics-kicker">EVALUATION</span><h3 id="diag-metrics-title">Recorded partition metrics</h3></div><span className="diagnostics-quiet">{label(metricDefinitions.primary_metric)} · {label(metricDefinitions.metric_direction)}</span></div>
        <MetricTable partitions={partitions} />
        <div className="generalization-readout">
          <strong>{label(generalization.assessment)}</strong>
          <span>{label(generalization.explanation)}</span>
          {number(generalization.generalization_gap) !== undefined && <code>Gap {formatMetric(generalization.generalization_gap)} {label(generalization.metric)}</code>}
          {number(generalization.baseline_validation) !== undefined && <code>Validation baseline {formatMetric(generalization.baseline_validation)}</code>}
        </div>
      </section>

      <section className="diagnostics-section" aria-labelledby="diag-learning-title">
        <div className="diagnostics-section-heading"><div><span className="diagnostics-kicker">ITERATION HISTORY</span><h3 id="diag-learning-title">Learning curve</h3></div><span className="diagnostics-quiet">Native fit history only</span></div>
        {learning.status === "available" ? <LearningCurve value={learning} /> : <p className="diagnostics-unavailable">{label(learning.reason ?? "This estimator did not persist native per-iteration evaluation history. Glassbox did not refit the model to create a curve.")}</p>}
      </section>

      {provenance.task === "regression" ? (
        <RegressionPanels partitions={partitions} />
      ) : (
        <ClassificationPanel partitions={partitions} selected={matrixPartition} onSelect={setMatrixPartition} normalized={normalized} onToggleNormalized={() => setNormalized((value) => !value)} />
      )}

      <section className="diagnostics-section" aria-labelledby="diag-importance-title">
        <div className="diagnostics-section-heading"><div><span className="diagnostics-kicker">MODEL STRUCTURE</span><h3 id="diag-importance-title">Feature importance</h3></div><span className="diagnostics-quiet">{label(importance.method)} · {label(importance.feature_space)}</span></div>
        {importance.status === "available" ? <FeatureImportance value={importance} /> : <p className="diagnostics-unavailable">{label(importance.reason ?? "This estimator does not expose a supported native feature-importance method.")}</p>}
        <p className="diagnostics-footnote">Importance is estimator-specific evidence of model dependence, not causality. Encoded feature names refer to the transformed feature space.</p>
      </section>

      {warnings.length > 0 && <section className="diagnostics-section diagnostics-warnings" aria-label="Training warnings"><h3>Recorded warnings</h3><ul>{warnings.map((warning, index) => <li key={`${warning}-${index}`}>{warning}</li>)}</ul></section>}
    </div>
  );
}

function DiagnosticMeta({ label: title, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return <div><dt>{title}</dt><dd className={mono ? "diagnostics-mono" : ""} title={mono ? value : undefined}>{value}</dd></div>;
}

function countText(value: unknown): string {
  const parsed = number(value);
  return parsed === undefined ? "—" : parsed.toLocaleString();
}

function percentage(value: unknown, total: unknown): number {
  const part = number(value);
  const base = number(total);
  return part === undefined || base === undefined || base === 0 ? 0 : part / base * 100;
}

function splitDescription(counts: RecordValue, percentages: RecordValue): string {
  return ["train", "validation", "test", "omitted"].map((part) => `${part}: ${countText(counts[part])} rows (${pct(percentages[part] ?? percentage(counts[part], counts.eligible))})`).join("; ");
}

function ClassDistribution({ distribution }: { distribution: RecordValue }) {
  const partitions = Object.entries(distribution).filter(([, value]) => record(value));
  if (!partitions.length) return null;
  const labels = [...new Set(partitions.flatMap(([, value]) => Object.keys(record(value) ?? {})))];
  return <div className="diagnostics-data-table-wrap"><table className="diagnostics-data-table"><caption>Class distribution by actual split</caption><thead><tr><th scope="col">Class</th>{partitions.map(([partition]) => <th scope="col" key={partition}>{label(partition)}</th>)}</tr></thead><tbody>{labels.map((classLabel) => <tr key={classLabel}><th scope="row">{classLabel}</th>{partitions.map(([partition, values]) => <td className="diagnostics-mono" key={partition}>{countText(record(values)?.[classLabel])}</td>)}</tr>)}</tbody></table></div>;
}

function MetricTable({ partitions }: { partitions: RecordValue }) {
  const names = ["train", "validation", "test"];
  const metricNames = [...new Set(names.flatMap((name) => Object.keys(record(record(partitions[name])?.metrics) ?? {})))].filter((name) => names.some((partition) => number(record(record(partitions[partition])?.metrics)?.[name]) !== undefined));
  if (!metricNames.length) return <p className="diagnostics-unavailable">No numeric partition metrics were persisted.</p>;
  return <div className="diagnostics-data-table-wrap"><table className="diagnostics-data-table"><thead><tr><th scope="col">Metric</th>{names.map((name) => <th scope="col" key={name}>{name}</th>)}</tr></thead><tbody>{metricNames.map((metric) => <tr key={metric}><th scope="row">{label(metric)}</th>{names.map((partition) => <td className="diagnostics-mono" key={partition}>{formatMetric(record(record(partitions[partition])?.metrics)?.[metric])}</td>)}</tr>)}</tbody></table></div>;
}

function LearningCurve({ value }: { value: RecordValue }) {
  const series = list(value.series).map(record).filter((item): item is RecordValue => Boolean(item));
  const values = series.flatMap((item) => list(item.values).map(number).filter((item): item is number => item !== undefined));
  if (!values.length) return <p className="diagnostics-unavailable">Native evaluation history contained no finite values.</p>;
  const minimum = Math.min(...values);
  const maximum = Math.max(...values);
  const spread = maximum - minimum || Math.max(Math.abs(maximum) * 0.1, 1);
  const points = (item: RecordValue) => list(item.values).map(number).filter((value): value is number => value !== undefined).map((value, index, all) => `${30 + (all.length <= 1 ? 0 : index / (all.length - 1) * 540)},${190 - (value - minimum) / spread * 160}`).join(" ");
  return <div className="diagnostics-chart-wrap"><svg className="diagnostics-chart" viewBox="0 0 600 225" role="img" aria-label={`${label(value.metric)} learning curve across ${values.length} recorded iteration values`}>
    <line x1="30" y1="190" x2="570" y2="190" className="chart-axis" /><line x1="30" y1="30" x2="30" y2="190" className="chart-axis" />
    <text x="30" y="216" className="chart-label">Iteration 1</text><text x="570" y="216" textAnchor="end" className="chart-label">Iteration {Math.max(...series.map((item) => list(item.values).length))}</text>
    <text x="7" y="35" className="chart-label">{formatMetric(maximum)}</text><text x="7" y="190" className="chart-label">{formatMetric(minimum)}</text>
    {series.map((item, index) => <polyline key={`${String(item.partition)}-${index}`} points={points(item)} className={`chart-line chart-line-${index % 3}`} />)}
  </svg><div className="chart-legend">{series.map((item, index) => <span key={`${String(item.partition)}-${index}`}><i className={`chart-key chart-line-${index % 3}`} />{label(item.partition)} · {label(item.metric)}</span>)}</div><p className="diagnostics-footnote">{label(value.scope)}. Best iteration: {label(value.best_iteration)}.</p></div>;
}

function ClassificationPanel({ partitions, selected, onSelect, normalized, onToggleNormalized }: { partitions: RecordValue; selected: string; onSelect: (value: string) => void; normalized: boolean; onToggleNormalized: () => void }) {
  const detailsAvailable = ["validation", "test"].filter((name) => ["available", "matrix_unavailable"].includes(String(record(record(partitions[name])?.classification)?.status)));
  const matrixAvailable = detailsAvailable.filter((name) => record(record(partitions[name])?.classification)?.status === "available");
  const selectedPartition = detailsAvailable.includes(selected) ? selected : detailsAvailable[0] ?? "";
  const classification = record(record(partitions[selectedPartition])?.classification);
  const matrix = list(classification?.matrix).map((row) => list(row).map(number));
  const classes = list(classification?.class_labels).map(String);
  if (!classification || !detailsAvailable.length) return <section className="diagnostics-section"><div className="diagnostics-section-heading"><div><span className="diagnostics-kicker">CLASSIFICATION</span><h3>Confusion matrix</h3></div></div><p className="diagnostics-unavailable">{label(record(record(partitions.validation)?.classification)?.reason ?? "No bounded validation or test confusion matrix was persisted.")}</p></section>;
  return <section className="diagnostics-section" aria-labelledby="diag-confusion-title">
    <div className="diagnostics-section-heading"><div><span className="diagnostics-kicker">CLASSIFICATION</span><h3 id="diag-confusion-title">Confusion matrix</h3></div><div className="diagnostics-controls">{detailsAvailable.map((name) => <button type="button" className={selectedPartition === name ? "diagnostics-toggle selected" : "diagnostics-toggle"} key={name} onClick={() => onSelect(name)}>{label(name)}</button>)}{matrixAvailable.includes(selectedPartition) && <button type="button" className="diagnostics-toggle" aria-pressed={normalized} onClick={onToggleNormalized}>{normalized ? "Row normalized" : "Counts"}</button>}</div></div>
    <p className="diagnostics-footnote">Rows are actual labels; columns are predicted labels. {classification.partition_scope === "sampled_validation_predictions" ? `This matrix uses the persisted diagnostic sample (${countText(classification.rows)} predictions) from ${countText(classification.source_partition_rows)} ${selectedPartition} rows.` : `This matrix uses the exact ${selectedPartition} partition (${countText(classification.rows)} rows).`}</p>
    {classification.status === "matrix_unavailable" ? <p className="diagnostics-unavailable">{label(classification.reason)}</p> : matrix.length ? <div className="confusion-table-wrap"><table className="confusion-table"><caption>{label(selectedPartition)} confusion matrix; rows actual, columns predicted</caption><thead><tr><th scope="col">Actual ↓ / Predicted →</th>{classes.map((className) => <th scope="col" key={className}>{className}</th>)}</tr></thead><tbody>{matrix.map((row, rowIndex) => <tr key={classes[rowIndex] ?? rowIndex}><th scope="row">{classes[rowIndex] ?? `Class ${rowIndex + 1}`}</th>{row.map((cell, columnIndex) => { const count = cell ?? 0; const rowTotal = row.reduce<number>((sum, entry) => sum + (entry ?? 0), 0); const ratio = normalized && rowTotal ? count / rowTotal : count / Math.max(1, ...matrix.flatMap((entries) => entries.map((item) => item ?? 0))); return <td key={`${rowIndex}-${columnIndex}`} style={{ backgroundColor: `color-mix(in srgb, var(--diagnostic-accent) ${Math.round(8 + ratio * 52)}%, var(--diagnostic-surface))` }} aria-label={`${classes[rowIndex]} predicted as ${classes[columnIndex]}: ${normalized ? `${(rowTotal ? count / rowTotal * 100 : 0).toFixed(1)} percent` : count.toLocaleString()}`}>{normalized ? `${(rowTotal ? count / rowTotal * 100 : 0).toFixed(1)}%` : count.toLocaleString()}</td>; })}</tr>)}</tbody></table></div> : <p className="diagnostics-unavailable">{label(classification.reason)}</p>}
    <ClassMetrics value={classification} />
  </section>;
}

function ClassMetrics({ value }: { value: RecordValue }) {
  const items = list(value.per_class).map(record).filter((item): item is RecordValue => Boolean(item));
  if (!items.length) return null;
  return <div className="diagnostics-data-table-wrap"><table className="diagnostics-data-table"><caption>Per-class support and metrics</caption><thead><tr><th scope="col">Class</th><th scope="col">Support</th><th scope="col">Precision</th><th scope="col">Recall</th><th scope="col">F1</th></tr></thead><tbody>{items.map((item, index) => <tr key={`${String(item.label)}-${index}`}><th scope="row">{label(item.label)}</th><td>{countText(item.support)}</td><td>{formatMetric(item.precision)}</td><td>{formatMetric(item.recall)}</td><td>{formatMetric(item.f1)}</td></tr>)}</tbody></table></div>;
}

function RegressionPanels({ partitions }: { partitions: RecordValue }) {
  const names = ["validation", "test"];
  const source = names.map((name) => ({ name, data: record(record(partitions[name])?.regression) })).find((item) => item.data?.status === "available");
  if (!source?.data) return <section className="diagnostics-section"><div className="diagnostics-section-heading"><div><span className="diagnostics-kicker">REGRESSION</span><h3>Prediction residuals</h3></div></div><p className="diagnostics-unavailable">No regression diagnostic sample was persisted.</p></section>;
  const points = list(record(source.data.sample)?.points).map(record).filter((item): item is RecordValue => Boolean(item));
  const visible = points.filter((_, index) => index % Math.max(1, Math.ceil(points.length / 500)) === 0);
  const actuals = visible.map((point) => number(point.actual)).filter((value): value is number => value !== undefined);
  const predicted = visible.map((point) => number(point.predicted)).filter((value): value is number => value !== undefined);
  const domainMin = Math.min(...actuals, ...predicted, 0);
  const domainMax = Math.max(...actuals, ...predicted, 1);
  const span = domainMax - domainMin || 1;
  const positionX = (value: number) => 36 + (value - domainMin) / span * 530;
  const positionY = (value: number) => 190 - (value - domainMin) / span * 160;
  const residuals = points.map((point) => number(point.residual)).filter((value): value is number => value !== undefined);
  const regressionIsSampled = source.data.partition_scope === "sampled_validation_predictions";
  const sourcePartitionRows = record(partitions[source.name])?.source_partition_rows ?? source.data.source_partition_rows;
  const histogram = record(source.data.histogram) ?? {};
  const histCounts = list(histogram.counts).map(number).filter((value): value is number => value !== undefined);
  const histEdges = list(histogram.edges).map(number).filter((value): value is number => value !== undefined);
  const histMax = Math.max(1, ...histCounts);
  return <>
    <section className="diagnostics-section" aria-labelledby="diag-regression-title">
      <div className="diagnostics-section-heading"><div><span className="diagnostics-kicker">REGRESSION</span><h3 id="diag-regression-title">Actual vs predicted</h3></div><span className="diagnostics-quiet">{label(source.name)} · {countText(record(source.data.sample)?.sample_size)} diagnostic rows{regressionIsSampled ? ` of ${countText(sourcePartitionRows)}` : ""}</span></div>
      <div className="diagnostics-chart-wrap"><svg className="diagnostics-chart" viewBox="0 0 600 225" role="img" aria-label={`Actual versus predicted values for a bounded ${source.name} sample`}><line x1="36" y1="190" x2="566" y2="30" className="chart-reference" /><line x1="36" y1="190" x2="566" y2="190" className="chart-axis" /><line x1="36" y1="30" x2="36" y2="190" className="chart-axis" /><text x="36" y="216" className="chart-label">Actual</text><text x="566" y="216" textAnchor="end" className="chart-label">Predicted on vertical axis</text>{visible.map((point, index) => { const actual = number(point.actual); const prediction = number(point.predicted); if (actual === undefined || prediction === undefined) return null; return <circle key={index} cx={positionX(actual)} cy={positionY(prediction)} r="2.5" className="chart-point"><title>{`Actual ${formatMetric(actual)} · predicted ${formatMetric(prediction)} · residual ${formatMetric(point.residual)}`}</title></circle>; })}</svg><p className="diagnostics-footnote">The diagonal is the equality reference. This plot uses the deterministic bounded diagnostic sample. The partition metrics table above shows the persisted evaluation metrics.</p></div>
    </section>
    <section className="diagnostics-section" aria-labelledby="diag-residual-title">
      <div className="diagnostics-section-heading"><div><span className="diagnostics-kicker">ERROR SHAPE</span><h3 id="diag-residual-title">Residual distribution</h3></div><span className="diagnostics-quiet">Residual = actual − predicted</span></div>
      <div className="residual-summary"><span>Mean residual <strong>{formatMetric(source.data.mean_residual)}</strong></span><span>Mean absolute residual <strong>{formatMetric(source.data.mean_absolute_residual)}</strong></span><span>RMSE <strong>{formatMetric(source.data.rmse)}</strong></span></div>
      <div className="diagnostics-chart-wrap"><svg className="diagnostics-chart diagnostics-histogram" viewBox="0 0 600 180" role="img" aria-label={`Residual histogram over ${countText(histogram.sample_size)} sampled rows`}><line x1="30" y1="145" x2="570" y2="145" className="chart-axis" />{histCounts.map((count, index) => { const width = 540 / Math.max(1, histCounts.length); const height = count / histMax * 110; return <rect key={index} x={30 + index * width + 1} y={145 - height} width={Math.max(width - 2, 1)} height={height} className="histogram-bar"><title>{`${count} sampled residuals from ${formatMetric(histEdges[index])} to ${formatMetric(histEdges[index + 1])}`}</title></rect>; })}<text x="30" y="168" className="chart-label">{formatMetric(histEdges[0])}</text><text x="570" y="168" textAnchor="end" className="chart-label">{formatMetric(histEdges[histEdges.length - 1])}</text></svg><p className="diagnostics-footnote">Histogram and quantiles use {countText(histogram.sample_size)} deterministic sampled residuals of {countText(histogram.total_rows)} diagnostic rows. {regressionIsSampled ? `Residual statistics are calculated over the persisted prediction sample of ${countText(sourcePartitionRows)} partition rows.` : "Residual means and RMSE are exact chunked calculations over the full partition; the histogram and quantiles use the bounded sample."}</p></div>
      {residuals.length > 0 && <p className="diagnostics-footnote">Sample residual range: {formatMetric(Math.min(...residuals))} to {formatMetric(Math.max(...residuals))}.</p>}
    </section>
  </>;
}

function FeatureImportance({ value }: { value: RecordValue }) {
  const entries = list(value.entries).map(record).filter((item): item is RecordValue => Boolean(item));
  if (!entries.length) return <p className="diagnostics-unavailable">No importance values were persisted.</p>;
  const shown = entries.slice(0, 14);
  const maxValue = Math.max(0, ...shown.map((item) => number(item.value) ?? 0));
  return <div className="importance-list">{shown.map((item, index) => { const itemValue = number(item.value) ?? 0; return <div className="importance-row" key={`${String(item.feature)}-${index}`}><code title={String(item.feature)}>{String(item.feature)}</code><span className="importance-track"><i style={{ width: `${maxValue > 0 ? itemValue / maxValue * 100 : 0}%` }} /></span><strong>{formatMetric(itemValue)}</strong></div>; })}<p className="diagnostics-footnote">Showing {shown.length} of {countText(value.total_features)} transformed features. {value.truncated_inline === true ? "Download the full importance artifact for all entries." : "Values come from the estimator's native importance method."}</p></div>;
}
