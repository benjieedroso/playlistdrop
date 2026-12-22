import type { JobDetail, JobStatus, TrackStatus } from "./types";

export const SAMPLE_PLAYLIST_URL =
  "https://open.spotify.com/playlist/2fmN4rtpoFpmpvYMnq9v9g";

const PLAYLIST_PATH_RE = /\/playlist\/([A-Za-z0-9]{22})(?:[/?#]|$)/;
const PLAYLIST_URI_RE = /spotify:(?:user:[^:]+:)?playlist:([A-Za-z0-9]{22})/;
const BARE_ID_RE = /^[A-Za-z0-9]{22}$/;

export function extractPlaylistId(value: string): string | null {
  const text = value.trim();
  if (!text) return null;
  if (BARE_ID_RE.test(text)) return text;
  const uri = text.match(PLAYLIST_URI_RE);
  if (uri) return uri[1];
  const path = text.match(PLAYLIST_PATH_RE);
  if (path) return path[1];
  return null;
}

export function looksLikePlaylistInput(value: string): boolean {
  return extractPlaylistId(value) !== null;
}

export function cx(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(" ");
}

export function errorName(error: unknown): string | undefined {
  if (typeof error === "object" && error !== null && "name" in error) {
    const name = (error as { name?: unknown }).name;
    return typeof name === "string" ? name : undefined;
  }
  return undefined;
}

export function pluralize(count: number, singular: string, plural?: string): string {
  return count === 1 ? singular : (plural ?? `${singular}s`);
}

export function formatClock(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "0:00";
  const totalSeconds = Math.round(ms / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

export function formatLongDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "0 min";
  const totalMinutes = Math.max(1, Math.round(ms / 60000));
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  if (hours === 0) return `${minutes} min`;
  if (minutes === 0) return `${hours} hr`;
  return `${hours} hr ${minutes} min`;
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 MB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  const mb = bytes / (1024 * 1024);
  return `${mb >= 100 ? Math.round(mb) : mb.toFixed(1)} MB`;
}

export function formatBitrate(bitrate: string): string {
  const match = /^(\d+)k$/i.exec(bitrate || "");
  if (match) return `${match[1]} kbps`;
  return bitrate || "320 kbps";
}

export function formatRelativeTime(iso: string | null, nowMs = Date.now()): string {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const seconds = Math.max(0, Math.floor((nowMs - then) / 1000));
  if (seconds < 45) return "just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${Math.max(1, minutes)} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} hr ago`;
  const days = Math.floor(hours / 24);
  if (days === 1) return "yesterday";
  if (days < 7) return `${days} days ago`;
  return new Date(then).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: new Date(then).getFullYear() === new Date(nowMs).getFullYear() ? undefined : "numeric",
  });
}

export function isActiveJob(status: JobStatus | string): boolean {
  return status === "queued" || status === "processing";
}

export function isTerminalJob(status: JobStatus | string): boolean {
  return !isActiveJob(status);
}

export function isActiveTrack(status: TrackStatus | string): boolean {
  return status === "searching" || status === "downloading" || status === "converting";
}

export function isPendingTrack(status: TrackStatus | string): boolean {
  return status === "queued" || isActiveTrack(status);
}

export function formatEta(seconds: number): string {
  if (seconds < 45) return "under a minute";
  const rounded = Math.round(seconds / 30) * 30;
  const minutes = Math.floor(rounded / 60);
  if (minutes < 1) return "under a minute";
  if (minutes < 60) return `about ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  if (hours >= 3) return "a while";
  return remainder >= 10 ? `about ${hours} hr ${remainder} min` : `about ${hours} hr`;
}

/**
 * Rough ETA from overall progress (including partial in-flight progress).
 * Returns null until enough progress exists to make an estimate meaningful.
 */
export function estimateRemainingSeconds(job: JobDetail, nowMs = Date.now()): number | null {
  if (!isActiveJob(job.status) || job.cancel_requested) return null;
  if (!job.started_at || job.progress_percent < 3) return null;
  const started = new Date(job.started_at).getTime();
  if (Number.isNaN(started)) return null;
  const elapsed = Math.max(1, (nowMs - started) / 1000);
  if (elapsed < 4) return null;
  const remaining = elapsed * ((100 - job.progress_percent) / job.progress_percent);
  if (!Number.isFinite(remaining) || remaining < 0) return null;
  return remaining;
}

export function jobTitle(status: JobStatus | string, name: string, percent?: number): string {
  if (status === "processing" || status === "queued") {
    return `${percent !== undefined ? `${Math.round(percent)}% · ` : ""}${name} — PlaylistDrop`;
  }
  if (status === "completed") return `Ready · ${name} — PlaylistDrop`;
  if (status === "cancelled") return `Stopped · ${name} — PlaylistDrop`;
  if (status === "partial" || status === "failed") return `Needs attention · ${name} — PlaylistDrop`;
  return `${name} — PlaylistDrop`;
}

export const APP_TITLE = "PlaylistDrop — Spotify playlists to MP3";

export function initialsFor(value: string): string {
  const words = value
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (words.length === 0) return "♪";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return `${words[0][0]}${words[1][0]}`.toUpperCase();
}

/** Trigger a file download without navigating away from the SPA. */
export function triggerDownload(url: string): void {
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.rel = "noopener";
  anchor.style.display = "none";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}
