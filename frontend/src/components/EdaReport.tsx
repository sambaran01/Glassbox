import { useState } from "react";
import { humanize } from "../lib/format";

type ObjectValue = Record<string, unknown>;

function objectValue(value: unknown): ObjectValue | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as ObjectValue)
    : null;
}

function numberValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function displayNumber(value: unknown, digits = 3): string {
  const number = numberValue(value);
  return number === null
    ? "Not recorded"
    : new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }).format(number);
}

function displayPercent(value: unknown): string {
  const number = numberValue(value);
  return number === null ? "Not recorded" : `${(number * 100).toFixed(1)}%`;
}

function listOfStrings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

function analyzerMap(results: unknown[]): Map<string, ObjectValue> {
  return new Map(
    results
      .map(objectValue)
      .filter((item): item is ObjectValue => item !== null && typeof item.analyzer === "string")
      .map((item) => [item.analyzer as string, item]),
  );
}

function columnsOf(analyzer: ObjectValue | undefined): ObjectValue {
  return objectValue(analyzer?.columns) ?? {};
}

function EdaMetric({ label, value }: { label: string; value: string }) {
  return <div className="eda-metric"><span>{label}</span><strong>{value}</strong></div>;
}

function AnalyzerStatus({ analyzer }: { analyzer: ObjectValue }) {
  const name = typeof analyzer.analyzer === "string" ? analyzer.analyzer : "analysis";
  const status = typeof analyzer.status === "string" ? analyzer.status : "not recorded";
  const mode = typeof analyzer.mode === "string" ? analyzer.mode : "mode unavailable";
  return <span className={`eda-analyzer-status eda-status-${status.toLowerCase()}`} title={`${humanize(name)} · ${mode}`}>
    <span className="eda-status-dot" />{humanize(name)} <small>{mode}</small>
  </span>;
}

export function LedgerRecords({ value, limit = 100, prioritizeTarget, humanizeDecisions = false }: { value: unknown; limit?: number; prioritizeTarget?: string | null; humanizeDecisions?: boolean }) {
  const records = Array.isArray(value)
    ? value.map(objectValue).filter((item): item is ObjectValue => item !== null)
    : [];
  if (!records.length) return <p className="eda-empty-copy">No Decision Ledger records were included in this report.</p>;
  const visibleRecords = prioritizeTarget
    ? records.map((record, index) => ({ record, index })).sort((first, second) => {
      const priority = (record: ObjectValue) => {
        const stage = String(record.stage ?? "").toLowerCase();
        const subject = String(record.subject ?? "");
        const decision = String(record.decision ?? "").toLowerCase();
        if (stage === "problem_detection" && subject === prioritizeTarget) return 0;
        if (stage === "column_classification" && subject === prioritizeTarget) return 1;
        if (decision.includes("target_arithmetic_identity")) return 2;
        const evidence = objectValue(record.evidence);
        if (evidence?.requires_user_approval === true) return 3;
        return 4;
      };
      return priority(first.record) - priority(second.record) || first.index - second.index;
    }).map(({ record }) => record)
    : records;

  return <div className="eda-ledger-list">
    {visibleRecords.slice(0, limit).map((record, index) => {
      const subject = typeof record.subject === "string" ? record.subject : "Decision";
      const stage = typeof record.stage === "string" ? record.stage : "stage not recorded";
      const decision = typeof record.decision === "string" ? record.decision : "Decision value not recorded";
      const reasons = listOfStrings(record.reasons);
      const alternatives = listOfStrings(record.alternatives);
      const confidence = numberValue(record.confidence);
      const evidence = objectValue(record.evidence);
      const overrides = objectValue(record.overrides);
      const sequence = numberValue(record.seq);
      const displaySubject = humanizeDecisions ? readableLedgerSubject(subject) : humanize(subject);
      const displayDecision = humanizeDecisions ? readableLedgerDecision(decision) : decision;
      return <details className="eda-ledger-record" key={`${String(record.run_id ?? "run")}-${sequence ?? index}`}>
        <summary>
          <span className="eda-ledger-stage">{humanize(stage).replace(/\bEda\b/g, "EDA")}</span>
          <strong className="eda-ledger-subject" title={subject}>{displaySubject}</strong>
          {humanizeDecisions ? <span className="eda-ledger-decision" title={displayDecision}>{displayDecision}</span> : <code className="eda-ledger-decision" title={decision}>{decision}</code>}
          {confidence !== null && (humanizeDecisions
            ? <span className={`eda-confidence ${confidence >= 0.8 ? "is-high" : confidence >= 0.5 ? "is-medium" : "is-low"}`} aria-label={`${Math.round(confidence * 100)} percent confidence`}><i aria-hidden="true"><b style={{ width: `${Math.max(0, Math.min(1, confidence)) * 100}%` }} /></i><span>{Math.round(confidence * 100)}%</span></span>
            : <span className="eda-confidence">{Math.round(confidence * 100)}% confidence</span>)}
        </summary>
        <div className="eda-ledger-body">
          <section><h4>Recorded decision</h4>{humanizeDecisions ? <><p>{displayDecision}</p><details className="eda-ledger-raw"><summary>Raw decision key</summary><code className="eda-ledger-full-decision">{decision}</code></details></> : <code className="eda-ledger-full-decision">{decision}</code>}</section>
          {reasons.length > 0 && <section><h4>Rationale</h4><ul>{reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></section>}
          {evidence && <section><h4>Recorded evidence</h4><EvidenceFields value={evidence} /> </section>}
          {alternatives.length > 0 && <section><h4>Alternatives</h4><ul>{alternatives.map((alternative) => <li key={alternative}>{alternative}</li>)}</ul></section>}
          {overrides && <section><h4>Override</h4><EvidenceFields value={overrides} />{typeof record.reason_for_override === "string" && <p>{record.reason_for_override}</p>}</section>}
          {typeof record.timestamp === "string" && <time dateTime={record.timestamp}>{new Date(record.timestamp).toLocaleString()}</time>}
        </div>
      </details>;
    })}
    {records.length > limit && <p className="small-note">Showing {Math.min(limit, records.length)} of {records.length} recorded decisions. Open the full record to review the complete ledger.</p>}
  </div>;
}

function readableLedgerSubject(value: string): string {
  const normalized = value.toLowerCase().replaceAll(" ", "_");
  if (normalized.includes("cnt") && normalized.includes("registered") && normalized.includes("casual")) return "Leakage risk: cnt = registered + casual";
  return humanize(value).replace(/\bEda\b/g, "EDA");
}

function readableLedgerDecision(value: string): string {
  const normalized = value.toLowerCase();
  if (normalized.includes("target_arithmetic_identity")) return "Target arithmetic relationship needs review";
  if (normalized.includes("requires_review")) return "Requires review";
  const role = value.match(/(?:^|,\s*)role=([A-Z_]+)(?:,\s*recommend_exclude=(true|false))?/i);
  const roleValue = role?.[1];
  const exclusion = role?.[2];
  if (roleValue) {
    const roleLabels: Record<string, string> = { NUMERICAL: "Numeric column", CATEGORICAL: "Categorical column", TARGET: "Selected as the target", IDENTIFIER: "Identifier column", DATETIME: "Date/time column", TEXT: "Text column" };
    const label = roleLabels[roleValue.toUpperCase()] ?? `${humanize(roleValue)} column`;
    if (!exclusion) return label;
    return `${label} · ${exclusion.toLowerCase() === "true" ? "exclusion recommended for review" : "no exclusion recommended"}`;
  }
  const keyValue = value.match(/^([a-z][a-z0-9_]*)=(.*)$/i);
  if (keyValue?.[1]) return `${humanize(keyValue[1]).replace(/\bEda\b/g, "EDA")}: ${keyValue[2] ?? ""}`;
  return value.replaceAll("_", " ").replace(/\bEda\b/g, "EDA");
}

function EvidenceFields({ value }: { value: ObjectValue }) {
  const entries = Object.entries(value);
  if (!entries.length) return <span className="eda-empty-copy">No evidence values were recorded.</span>;
  return <dl className="eda-evidence-grid">
    {entries.slice(0, 30).map(([key, item]) => <div key={key}>
      <dt>{humanize(key)}</dt>
      <dd>{Array.isArray(item) && item.every((entry) => entry === null || ["string", "number", "boolean"].includes(typeof entry)) ? item.map((entry) => entry === null ? "Not recorded" : String(entry)).join(", ") : typeof item === "object" && item !== null ? <details className="eda-nested-evidence"><summary>Show recorded details</summary><pre>{JSON.stringify(item, null, 2)}</pre></details> : item === null ? "Not recorded" : String(item)}</dd>
    </div>)}
    {entries.length > 30 && <div><dt>More</dt><dd>{entries.length - 30} additional evidence fields</dd></div>}
  </dl>;
}

function NumericDetails({ column }: { column: ObjectValue }) {
  const quantiles = objectValue(column.quantiles);
  const histogram = objectValue(column.histogram);
  const edges = Array.isArray(histogram?.edges) ? histogram.edges.map(numberValue).filter((value): value is number => value !== null) : [];
  const lowerBound = edges[0] ?? numberValue(quantiles?.["0.01"]);
  const upperBound = edges.at(-1) ?? numberValue(quantiles?.["0.99"]);
  const counts = Array.isArray(histogram?.counts) ? histogram.counts.map(numberValue).filter((value): value is number => value !== null) : [];
  const max = Math.max(1, ...counts);
  const outliers = objectValue(column.outliers_1_5_iqr);
  return <>
    <div className="eda-stat-list">
      <EdaMetric label="Mean" value={displayNumber(column.mean)} />
      <EdaMetric label="Median" value={displayNumber(quantiles?.["0.5"])} />
      <EdaMetric label="Std. deviation" value={displayNumber(column.std)} />
      <EdaMetric label="Skewness" value={displayNumber(column.skewness)} />
      {outliers && <EdaMetric label="IQR outliers" value={`${displayNumber(outliers.below, 0)} below · ${displayNumber(outliers.above, 0)} above`} />}
      <EdaMetric label="Zero share" value={displayPercent(column.zero_share)} />
    </div>
    {quantiles && <section className="eda-detail-section"><h4>Quantiles {column.quantiles_approximate === true && <span className="eda-method-note">approximate</span>}</h4>
      <div className="eda-quantiles">{Object.entries(quantiles).map(([quantile, value]) => <div key={quantile}><span>{quantile}</span><strong>{displayNumber(value)}</strong></div>)}</div>
    </section>}
    {counts.length > 0 && <section className="eda-detail-section"><h4>Distribution <span className="eda-method-note">50 recorded bins</span></h4>
      <div className="eda-histogram" role="img" aria-label={`Recorded histogram for ${String(column.dtype ?? "numeric")} column`}>
        {counts.map((count, index) => <span key={index} title={`Bin ${index + 1}: ${count}`} style={{ height: `${Math.max(3, (count / max) * 100)}%` }} />)}
      </div>
      <p className="small-note">Bars use persisted counts. The plotted range is the recorded 1st–99th percentile: {lowerBound === null ? "lower bound unavailable" : displayNumber(lowerBound)} to {upperBound === null ? "upper bound unavailable" : displayNumber(upperBound)}. Values outside the range are counted separately when available.</p>
    </section>}
  </>;
}

function CategoricalDetails({ column }: { column: ObjectValue }) {
  const topValues = Array.isArray(column.top_values)
    ? column.top_values.map(objectValue).filter((item): item is ObjectValue => item !== null)
    : [];
  return <>
    <div className="eda-stat-list">
      <EdaMetric label="Distinct values" value={displayNumber(column.distinct_count, 0)} />
      <EdaMetric label="Normalized entropy" value={displayNumber(column.normalized_entropy)} />
      <EdaMetric label="Rare levels" value={displayNumber(column.rare_level_count, 0)} />
      <EdaMetric label="Rare rows" value={displayNumber(column.rare_rows, 0)} />
    </div>
    {topValues.length > 0 && <section className="eda-detail-section"><h4>Most frequent values</h4>
      <div className="eda-frequency-list">{topValues.slice(0, 12).map((item, index) => {
        const label = item.value === null ? "Not recorded" : String(item.value);
        const count = numberValue(item.count) ?? 0;
        const max = Math.max(1, ...topValues.map((value) => numberValue(value.count) ?? 0));
        return <div className="eda-frequency-row" key={`${label}-${index}`}>
          <span className="eda-frequency-label" title={label}>{label}</span>
          <span className="eda-frequency-track" aria-hidden="true"><i style={{ width: `${(count / max) * 100}%` }} /></span>
          <strong>{displayNumber(count, 0)}</strong>
        </div>;
      })}</div>
    </section>}
  </>;
}

export function EdaReport({ value, showLedger = true }: { value: unknown; showLedger?: boolean }) {
  const artifact = objectValue(value);
  const results = Array.isArray(artifact?.results) ? artifact.results : [];
  const analyzers = analyzerMap(results);
  const numerical = columnsOf(analyzers.get("numerical"));
  const categorical = columnsOf(analyzers.get("categorical"));
  const quality = columnsOf(analyzers.get("quality"));
  const classifications = objectValue(artifact?.classifications) ?? {};
  const targetColumns = columnsOf(analyzers.get("target"));
  const names = Array.from(new Set([...Object.keys(classifications), ...Object.keys(quality), ...Object.keys(numerical), ...Object.keys(categorical)]))
    .filter((name) => name !== "__dataset__");
  const [selectedColumn, setSelectedColumn] = useState("");
  const activeColumn = names.includes(selectedColumn) ? selectedColumn : names[0];
  const classification = objectValue(classifications[activeColumn ?? ""]);
  const columnQuality = objectValue(quality[activeColumn ?? ""]);
  const numeric = objectValue(numerical[activeColumn ?? ""]);
  const category = objectValue(categorical[activeColumn ?? ""]);
  const findingRecords: ObjectValue[] = results.flatMap((result) => {
    const analyzer = objectValue(result);
    return Array.isArray(analyzer?.findings) ? analyzer.findings.map(objectValue).filter((item): item is ObjectValue => item !== null).map((item) => ({ ...item, analyzer: analyzer?.analyzer } as ObjectValue)) : [];
  });
  const rowCount = numberValue(objectValue(artifact?.dataset_profile)?.rows);
  const columnCount = numberValue(objectValue(artifact?.dataset_profile)?.columns);
  const roleCounts: Record<string, number> = {};
  Object.values(classifications).forEach((item) => {
    const role = objectValue(item)?.role;
    if (typeof role === "string") roleCounts[role] = (roleCounts[role] ?? 0) + 1;
  });
  const missingCells = Object.values(quality).reduce<number>((total, item) => total + (numberValue(objectValue(item)?.null_count) ?? 0), 0);
  const datasetQuality = objectValue(quality.__dataset__);
  const ledger = artifact?.ledger;
  const hasKnownData = rowCount !== null || names.length > 0 || results.length > 0;

  if (!artifact || !hasKnownData) {
    return <div className="eda-report"><p className="eda-empty-copy">This job did not return a structured EDA report. No profile values are available to display.</p>{artifact && <div className="eda-fallback"><EvidenceFields value={artifact} /></div>}</div>;
  }

  return <div className="eda-report" data-testid="eda-report">
    <section aria-labelledby="eda-overview-title" className="eda-section">
      <div className="eda-section-heading"><div><span className="eyebrow">RECORDED PROFILE</span><h4 id="eda-overview-title">Dataset overview</h4></div>{typeof artifact.target === "string" && artifact.target && <span className="eda-target-tag">Target · {artifact.target}</span>}</div>
      <div className="eda-overview-metrics">
        {rowCount !== null && <EdaMetric label="Rows" value={displayNumber(rowCount, 0)} />}
        {columnCount !== null && <EdaMetric label="Columns" value={displayNumber(columnCount, 0)} />}
        {typeof roleCounts.NUMERICAL === "number" && <EdaMetric label="Numeric" value={displayNumber(roleCounts.NUMERICAL, 0)} />}
        {typeof roleCounts.CATEGORICAL === "number" && <EdaMetric label="Categorical" value={displayNumber(roleCounts.CATEGORICAL, 0)} />}
        {Object.keys(quality).length > 0 && <EdaMetric label="Missing cells" value={displayNumber(missingCells, 0)} />}
        {numberValue(datasetQuality?.duplicate_rows) !== null && <EdaMetric label="Duplicate rows" value={displayNumber(datasetQuality?.duplicate_rows, 0)} />}
        <EdaMetric label="Review findings" value={String(findingRecords.length)} />
      </div>
      {results.length > 0 && <div className="eda-analyzer-strip" aria-label="Analyzer status">{Array.from(analyzers.values()).map((analyzer) => <AnalyzerStatus analyzer={analyzer} key={String(analyzer.analyzer)} />)}</div>}
    </section>

    {names.length > 0 && <section className="eda-section" aria-labelledby="eda-columns-title">
      <div className="eda-section-heading"><div><span className="eyebrow">SCHEMA & QUALITY</span><h4 id="eda-columns-title">Column profile</h4></div><span className="small-note">Select a column for recorded details</span></div>
      <div className="table-wrap eda-table-wrap"><table className="eda-table" aria-label="EDA column profile"><thead><tr><th scope="col">Column</th><th scope="col">Type</th><th scope="col">Missing</th><th scope="col">Distinct</th><th scope="col">Role</th><th scope="col">Findings</th></tr></thead><tbody>
        {names.map((name) => {
          const kind = objectValue(classifications[name]);
          const dataQuality = objectValue(quality[name]);
          const columnFindings = findingRecords.filter((finding) => listOfStrings(finding.columns).includes(name));
          const dtype = dataQuality?.dtype ?? objectValue(numerical[name])?.dtype ?? "Not recorded";
          const role = typeof kind?.role === "string" ? humanize(kind.role) : "Not classified";
          return <tr className={activeColumn === name ? "eda-selected-row" : ""} key={name}>
            <td><button className="eda-column-select" type="button" aria-pressed={activeColumn === name} onClick={() => setSelectedColumn(name)} title={name}>{name}</button></td>
            <td>{String(dtype)}</td>
            <td>{dataQuality ? `${displayPercent(dataQuality.null_pct)} · ${displayNumber(dataQuality.null_count, 0)}` : "Not analyzed"}</td>
            <td>{displayNumber(kind?.evidence && objectValue(kind.evidence)?.distinct_count !== undefined ? objectValue(kind.evidence)?.distinct_count : dataQuality?.distinct_count, 0)}</td>
            <td>{role}</td>
            <td>{columnFindings.length ? <span className="eda-finding-count">{columnFindings.length} review</span> : "—"}</td>
          </tr>;
        })}
      </tbody></table></div>
      {activeColumn && <div className="eda-column-detail">
        <div className="eda-column-title"><div><span className="eyebrow">SELECTED COLUMN</span><h4 title={activeColumn}>{activeColumn}</h4></div><div className="eda-column-tags">{classification && <span>{classification.role ? humanize(String(classification.role)) : "Classified"}</span>}{classification && numberValue(classification.confidence) !== null && <span>{displayPercent(classification.confidence)} confidence</span>}</div></div>
        {classification && <div className="eda-recommendation"><strong>Recommendation record</strong><span>{listOfStrings(classification.reasons).join(" · ") || "No rationale text recorded"}</span>{classification.recommend_exclude === true && <span className="eda-finding-count">Exclusion recommended · review required</span>}{classification.overridden === true && <span>Override recorded{typeof classification.override_reason === "string" ? `: ${classification.override_reason}` : ""}</span>}</div>}
        <div className="eda-stat-list">
          {columnQuality && <><EdaMetric label="Logical type" value={String(columnQuality.dtype ?? "Not recorded")} /><EdaMetric label="Unique ratio" value={displayNumber(columnQuality.unique_ratio)} /><EdaMetric label="Constant" value={columnQuality.constant === true ? "Yes" : columnQuality.constant === false ? "No" : "Not recorded"} /><EdaMetric label="Identifier-like" value={columnQuality.identifier_like === true ? "Yes" : columnQuality.identifier_like === false ? "No" : "Not recorded"} /></>}
          {classification && <EdaMetric label="Role confidence" value={displayPercent(classification.confidence)} />}
        </div>
        {numeric && <div className="eda-analysis-block"><h5>Numeric profile</h5><NumericDetails column={numeric} /></div>}
        {category && <div className="eda-analysis-block"><h5>Categorical profile</h5><CategoricalDetails column={category} /></div>}
        {activeColumn && targetColumns[activeColumn] !== undefined && <div className="eda-analysis-block"><h5>Target analysis</h5><EvidenceFields value={objectValue(targetColumns[activeColumn]) ?? { value: targetColumns[activeColumn] }} /></div>}
        {columnFindingsFor(findingRecords, activeColumn).length > 0 && <div className="eda-column-findings"><h5>Review findings</h5>{columnFindingsFor(findingRecords, activeColumn).map((finding, index) => <article key={`${String(finding.code ?? "finding")}-${index}`}><strong>{humanize(String(finding.severity ?? "finding"))} · {humanize(String(finding.analyzer ?? "analysis"))}</strong><p>{String(finding.message ?? "No explanatory message was recorded.")}</p>{typeof finding.recommendation === "string" && <small>{finding.recommendation}</small>}</article>)}</div>}
      </div>}
    </section>}

    {Object.keys(categorical).length > 0 && <section className="eda-section" aria-labelledby="eda-categorical-title"><div className="eda-section-heading"><div><span className="eyebrow">FREQUENCY</span><h4 id="eda-categorical-title">Categorical distributions</h4></div></div><div className="eda-category-grid">
      {Object.entries(categorical).slice(0, 24).map(([name, value]) => {
        const column = objectValue(value) ?? {};
        const topValues = Array.isArray(column.top_values) ? column.top_values.map(objectValue).filter((item): item is ObjectValue => item !== null) : [];
        return <article className="eda-category-card" key={name}><div><h5 title={name}>{name}</h5><span>{displayNumber(column.distinct_count, 0)} distinct · {displayPercent(column.null_pct)} missing</span></div>{topValues.slice(0, 6).map((item, index) => <div className="eda-frequency-row" key={`${String(item.value)}-${index}`}><span className="eda-frequency-label" title={String(item.value)}>{String(item.value)}</span><span className="eda-frequency-track" aria-hidden="true"><i style={{ width: `${Math.min(100, (numberValue(item.count) ?? 0) / Math.max(1, ...topValues.map((entry) => numberValue(entry.count) ?? 0)) * 100)}%` }} /></span><strong>{displayNumber(item.count, 0)}</strong></div>)}</article>;
      })}
    </div></section>}

    {analyzers.has("correlation") && <CorrelationSection analyzer={analyzers.get("correlation")!} />}
    {analyzers.has("target") && <TargetSection analyzer={analyzers.get("target")!} target={artifact.target} />}
    <section className="eda-section" aria-labelledby="eda-findings-title"><div className="eda-section-heading"><div><span className="eyebrow">QUALITY & LEAKAGE</span><h4 id="eda-findings-title">Review findings</h4></div></div>
      {findingRecords.length ? <div className="eda-findings">{findingRecords.slice(0, 40).map((finding, index) => <article className="eda-finding" key={`${String(finding.code ?? "finding")}-${index}`}><span className={`eda-severity eda-severity-${String(finding.severity ?? "info").toLowerCase()}`}>{humanize(String(finding.severity ?? "info"))}</span><div><strong>{String(finding.message ?? "Finding without a message")}</strong>{listOfStrings(finding.columns).length > 0 && <p>Columns · {listOfStrings(finding.columns).join(", ")}</p>}{typeof finding.recommendation === "string" && <p>{finding.recommendation}</p>}</div></article>)}</div> : <p className="eda-empty-copy">No analyzer findings were recorded for this run.</p>}
    </section>

    {showLedger && ledger !== undefined && <section className="eda-section" aria-labelledby="eda-ledger-title"><div className="eda-section-heading"><div><span className="eyebrow">PROVENANCE</span><h4 id="eda-ledger-title">Decision Ledger</h4></div><span className="small-note">Recorded EDA decisions · recommendations are not executed transformations</span></div><LedgerRecords value={ledger} /></section>}
    {!names.length && !results.length && <section className="eda-section"><h4>Recorded report values</h4><EvidenceFields value={artifact} /></section>}
  </div>;
}

function columnFindingsFor(findings: ObjectValue[], column: string): ObjectValue[] {
  return findings.filter((finding) => listOfStrings(finding.columns).includes(column));
}

function CorrelationSection({ analyzer }: { analyzer: ObjectValue }) {
  const associations = objectValue(columnsOf(analyzer).associations);
  const items = Array.isArray(associations?.items)
    ? associations.items.map(objectValue).filter((item): item is ObjectValue => item !== null)
    : [];
  return <section className="eda-section" aria-labelledby="eda-association-title"><div className="eda-section-heading"><div><span className="eyebrow">RELATIONSHIPS</span><h4 id="eda-association-title">Recorded associations</h4></div><span className="small-note">{String(analyzer.mode ?? "Analysis mode not recorded")}</span></div>
    {items.length ? <div className="table-wrap eda-table-wrap"><table className="eda-table"><thead><tr><th scope="col">Left</th><th scope="col">Measure</th><th scope="col">Right</th><th scope="col">Value</th><th scope="col">Rows</th><th scope="col">Mode</th></tr></thead><tbody>{items.slice(0, 40).map((item, index) => <tr key={`${String(item.left)}-${String(item.measure)}-${String(item.right)}-${index}`}><td>{String(item.left ?? "—")}</td><td>{humanize(String(item.measure ?? "Unknown"))}</td><td>{String(item.right ?? "—")}</td><td className="eda-number-cell">{displayNumber(item.value)}</td><td>{displayNumber(item.pairwise_rows, 0)}</td><td>{String(item.mode ?? "Not recorded")}</td></tr>)}</tbody></table></div> : <p className="eda-empty-copy">The correlation analyzer did not record pair associations.</p>}
    {items.length > 40 && <p className="small-note">Showing 40 of {items.length} recorded associations.</p>}
  </section>;
}

function TargetSection({ analyzer, target }: { analyzer: ObjectValue; target: unknown }) {
  const columns = columnsOf(analyzer);
  const targetName = typeof target === "string" && target in columns ? target : Object.keys(columns)[0];
  const summary = objectValue(columns[targetName ?? ""]);
  return <section className="eda-section" aria-labelledby="eda-target-title"><div className="eda-section-heading"><div><span className="eyebrow">SUPERVISED TARGET</span><h4 id="eda-target-title">Target analysis</h4></div><span className="eda-target-tag">{targetName ? `${targetName} · ${String(summary?.task ?? "task not recorded")}` : "Target not recorded"}</span></div>
    {summary ? <><div className="eda-stat-list">{Object.entries(summary).filter(([, value]) => typeof value !== "object" || value === null).slice(0, 8).map(([key, value]) => <EdaMetric key={key} label={humanize(key)} value={value === null ? "Not recorded" : typeof value === "number" ? displayNumber(value) : String(value)} />)}</div><details className="eda-target-evidence"><summary>View full target evidence</summary><EvidenceFields value={summary} /></details></> : <p className="eda-empty-copy">No target-level summary was recorded.</p>}
  </section>;
}
