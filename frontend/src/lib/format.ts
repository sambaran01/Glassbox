export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

export function humanize(value: string): string {
  const words = value.replaceAll("_", " ");
  const normalized = words === words.toUpperCase() ? words.toLowerCase() : words;
  return normalized.replace(/\b\w/g, (letter) => letter.toUpperCase());
}
