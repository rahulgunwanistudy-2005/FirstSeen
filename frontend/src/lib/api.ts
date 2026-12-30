import type { Analysis, ClosingFile, EvalResults, FileSummary, ReviewItem } from "./types";
import snapshot from "./snapshot.json";

// Server components read API_URL; the browser uses NEXT_PUBLIC_API_URL for officer actions.
const SERVER_BASE = process.env.API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
export const CLIENT_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const TIMEOUT_MS = Number(process.env.API_TIMEOUT_MS ?? 6000);

interface Snapshot {
  files: FileSummary[];
  analyses: Record<string, { file: ClosingFile; analysis: Analysis }>;
  review: ReviewItem[];
  eval: EvalResults | null;
}

const saved = snapshot as unknown as Snapshot;

export interface Loaded<T> {
  data: T;
  live: boolean;
}

async function get<T>(path: string): Promise<T> {
  const response = await fetch(`${SERVER_BASE}${path}`, {
    cache: "no-store",
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!response.ok) {
    throw new Error(`${response.status} ${path}`);
  }
  return (await response.json()) as T;
}

// The live API runs on a free tier that sleeps. When it does not answer in time, pages
// fall back to a saved copy of the demo files so the demo always opens.
async function withFallback<T>(path: string, fallback: () => T | undefined): Promise<Loaded<T>> {
  try {
    return { data: await get<T>(path), live: true };
  } catch (error) {
    const data = fallback();
    if (data === undefined) {
      throw error;
    }
    return { data, live: false };
  }
}

export function loadFiles(): Promise<Loaded<FileSummary[]>> {
  return withFallback("/api/files", () => saved.files);
}

export function loadFile(id: string): Promise<Loaded<{ file: ClosingFile; analysis: Analysis | null }>> {
  return withFallback(`/api/files/${encodeURIComponent(id)}`, () => saved.analyses[id]);
}

export function loadReviewQueue(): Promise<Loaded<ReviewItem[]>> {
  return withFallback("/api/review-queue", () => saved.review);
}

export function loadEval(): Promise<Loaded<EvalResults>> {
  return withFallback("/api/eval", () => saved.eval ?? undefined);
}

export async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${CLIENT_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const payload = (await response.json().catch(() => ({}))) as T & { detail?: string };
  if (!response.ok) {
    throw new ApiError(response.status, payload.detail ?? `Request failed (${response.status})`, payload);
  }
  return payload;
}

export async function upload(path: string, form: FormData): Promise<{ job_id: string; added: number; duplicates: number }> {
  const response = await fetch(`${CLIENT_BASE}${path}`, { method: "POST", body: form });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(response.status, payload.detail ?? `Upload failed (${response.status})`, payload);
  }
  return payload;
}

export async function waitForJob(jobId: string, timeoutMs = 90_000): Promise<"done" | "failed"> {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    const response = await fetch(`${CLIENT_BASE}/api/jobs/${jobId}`, { cache: "no-store" });
    if (response.ok) {
      const job = (await response.json()) as { status: string };
      if (job.status === "done" || job.status === "failed") {
        return job.status;
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 700));
  }
  return "failed";
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public payload: unknown,
  ) {
    super(message);
  }
}
