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

export type PlanCode = "free" | "starter" | "pro" | "advanced";

export interface AccountInfo {
  id: number;
  email: string;
  is_pro: boolean;
  plan_code: PlanCode;
  max_tracks: number;
  subscription_status: string;
  subscription_period_end: string | null;
  cancel_url: string;
  free_max_tracks: number;
  starter_max_tracks: number;
  pro_max_tracks: number;
  advanced_max_tracks: number;
  free_retention_seconds: number;
  pro_retention_seconds: number;
  pro_keep_recent_jobs: number;
  paddle: {
    enabled: boolean;
    environment: "sandbox" | "production";
    client_token: string;
    price_id: string;
    custom_data: Record<string, string>;
  };
}

export function planLabel(code: PlanCode): string {
  switch (code) {
    case "starter":
      return "Starter";
    case "pro":
      return "Pro";
    case "advanced":
      return "Advanced";
    default:
      return "Free";
  }
}

export interface PricingContext {
  country?: string;
  environment: "sandbox" | "production";
  client_token: string;
  price_ids: Record<"starter" | "pro" | "advanced", { month: string }>;
}

function csrfCookie(): string {
  const match = document.cookie.match(/(?:^|; )csrftoken=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  let response: Response;
  try {
    const method = options.method ?? "GET";
    const unsafe = !["GET", "HEAD", "OPTIONS", "TRACE"].includes(method.toUpperCase());
    const csrf = unsafe ? csrfCookie() : "";
    response = await fetch(`${API_BASE}${path}`, {
      method,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(csrf ? { "X-CSRFToken": csrf } : {}),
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
  csrf: () => request<{ detail: string }>("/csrf/"),
  account: (signal?: AbortSignal) => request<AccountInfo>("/account/", { signal }),
  pricingContext: (signal?: AbortSignal) =>
    request<PricingContext>("/billing/pricing-context/", { signal }),
  register: (email: string, password: string) =>
    request<AccountInfo>("/account/register/", {
      method: "POST",
      body: { email, password },
    }),
  login: (email: string, password: string) =>
    request<AccountInfo>("/account/login/", {
      method: "POST",
      body: { email, password },
    }),
  logout: () => request<void>("/account/logout/", { method: "POST" }),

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
