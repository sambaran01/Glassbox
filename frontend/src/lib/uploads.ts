import type { UploadResult } from "./api";

export interface RecentUpload {
  uploadId: string;
  filename: string;
  sha256: string;
  sizeBytes: number;
  ingestionJobId: string;
  savedAt: string;
}

const STORAGE_KEY = "glassbox.recent-uploads.v1";

export function rememberUpload(fileName: string, result: UploadResult): RecentUpload {
  const upload: RecentUpload = {
    uploadId: result.upload_id,
    filename: fileName,
    sha256: result.sha256,
    sizeBytes: result.size_bytes,
    ingestionJobId: result.ingestion_job.id,
    savedAt: new Date().toISOString(),
  };
  const previous = getRecentUploads().filter((item) => item.uploadId !== upload.uploadId);
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify([upload, ...previous].slice(0, 10)));
  } catch {
    // The API response still contains the upload identity for this page session.
  }
  return upload;
}

export function getRecentUploads(): RecentUpload[] {
  try {
    const parsed: unknown = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "[]");
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(isRecentUpload).slice(0, 10);
  } catch {
    return [];
  }
}

function isRecentUpload(value: unknown): value is RecentUpload {
  if (typeof value !== "object" || value === null) return false;
  const item = value as Record<string, unknown>;
  return ["uploadId", "filename", "sha256", "ingestionJobId", "savedAt"].every(
    (key) => typeof item[key] === "string",
  ) && typeof item.sizeBytes === "number";
}
