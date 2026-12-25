import type {
  Health,
  JobDetail,
  JobSummary,
  PlaylistPreview,
} from "./types";

const API_BASE = "/api";

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  let response: Response;
  try {
    const method = options.method ?? "GET";
    response = await fetch(`${API_BASE}${path}`, {
      method,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(
      "Can't reach the PlaylistDrop server. Make sure it's running and try again.",
      0,
      "network_error",
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let payload: unknown = null;
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  } else {
    try {
      const text = await response.text();
      payload = text ? { detail: text.slice(0, 300) } : null;
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const data = (payload ?? {}) as { detail?: unknown; code?: unknown };
    const detail =
      typeof data.detail === "string" && data.detail.trim()
        ? data.detail
        : `The request failed (HTTP ${response.status}).`;
    const code = typeof data.code === "string" ? data.code : "api_error";
    throw new ApiError(detail, response.status, code);
  }

  return payload as T;
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong. Please try again.";
}

export const api = {
  health: (signal?: AbortSignal) => request<Health>("/health/", { signal }),

  resolvePlaylist: (url: string, signal?: AbortSignal) =>
    request<PlaylistPreview>("/resolve/", {
      method: "POST",
      body: { url },
      signal,
    }),

  listJobs: (signal?: AbortSignal) => request<JobSummary[]>("/jobs/", { signal }),

  createJob: (url: string) =>
    request<JobDetail>("/jobs/", { method: "POST", body: { url } }),

  getJob: (jobId: string, signal?: AbortSignal) =>
    request<JobDetail>(`/jobs/${jobId}/`, { signal }),

  cancelJob: (jobId: string) =>
    request<JobDetail>(`/jobs/${jobId}/cancel/`, { method: "POST" }),

  retryJob: (jobId: string) =>
    request<JobDetail>(`/jobs/${jobId}/retry/`, { method: "POST" }),

  retryTrack: (trackId: string) =>
    request<JobDetail>(`/tracks/${trackId}/retry/`, { method: "POST" }),

  deleteJob: (jobId: string) =>
    request<void>(`/jobs/${jobId}/`, { method: "DELETE" }),
};

export { errorMessage };
