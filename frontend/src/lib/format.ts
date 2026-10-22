export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

export function formatShortDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? value
    : new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", year: "numeric" }).format(date);
}

export function formatProjectRowDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? value
    : new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" }).format(date);
}

export function formatProjectName(value: string): string {
  const withoutRunMarker = value.replace(/^L\d-[A-Z]\s+/i, "");
  const withoutTimestamp = withoutRunMarker.replace(/\s+20\d{2}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?)?$/, "");
  const withoutFreshMarker = withoutTimestamp.replace(/\s+Fresh$/i, "").trim();
  if (/^Browser Acceptance$/i.test(withoutFreshMarker)) return "Browser review";
  if (/^Bike Sharing Leakage Acceptance$/i.test(withoutFreshMarker)) return "Bike Sharing leakage review";
  return withoutFreshMarker || value;
}

export function formatProjectDatasetName(value: string): string {
  const generatedUpload = /^([a-f0-9]{32})\.(csv|parquet)$/i.exec(value);
  const digest = generatedUpload?.[1];
  const extension = generatedUpload?.[2];
  if (!digest || !extension) return value;
  return `${digest.slice(0, 8)} · ${extension.toUpperCase()}`;
}

export function humanize(value: string): string {
  const words = value.replaceAll("_", " ");
  const normalized = words === words.toUpperCase() ? words.toLowerCase() : words;
  return normalized.replace(/\b\w/g, (letter) => letter.toUpperCase());
}
