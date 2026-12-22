import {
  AlertCircle,
  Ban,
  CheckCircle2,
  Clock3,
  Download,
  LoaderCircle,
  RotateCw,
} from "lucide-react";
import type { Track } from "../types";
import { cx, formatBytes, formatClock, isActiveTrack } from "../utils";

interface TrackRowProps {
  track: Track;
  jobActive: boolean;
  retrying: boolean;
  onRetry: (trackId: string) => void;
}

function StateBadge({ status }: { status: Track["status"] }) {
  if (status === "completed") {
    return (
      <span className="track-state state-ready">
        <CheckCircle2 size={15} aria-hidden="true" />
        Ready
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="track-state state-failed">
        <AlertCircle size={15} aria-hidden="true" />
        Failed
      </span>
    );
  }
  if (status === "cancelled") {
    return (
      <span className="track-state state-stopped">
        <Ban size={15} aria-hidden="true" />
        Stopped
      </span>
    );
  }
  if (status === "queued") {
    return (
      <span className="track-state state-queued">
        <Clock3 size={15} aria-hidden="true" />
        Waiting
      </span>
    );
  }
  const label =
    status === "searching" ? "Finding match" : status === "downloading" ? "Downloading" : "Converting";
  return (
    <span className="track-state state-active">
      <LoaderCircle size={15} className="spin" aria-hidden="true" />
      {label}
    </span>
  );
}

export function TrackRow({ track, jobActive, retrying, onRetry }: TrackRowProps) {
  const active = isActiveTrack(track.status);
  const canRetry = !jobActive && (track.status === "failed" || track.status === "cancelled");
  const progressWidth = Math.max(3, Math.min(100, Math.round(track.progress)));
  const subtitle =
    track.status === "queued"
      ? "Waiting in the queue"
      : track.status === "cancelled"
        ? "Stopped before it could finish"
        : active
          ? track.stage || track.status_label
          : "";

  return (
    <li className={cx("track-row", `track-row-${track.status}`)}>
      <span className="track-index" aria-hidden="true">
        {String(track.position).padStart(2, "0")}
      </span>

      <div className="track-main">
        <div className="track-title-line">
          <span className="track-title">{track.title}</span>
          {track.is_explicit && (
            <span className="explicit-badge" title="Explicit">
              E
            </span>
          )}
        </div>
        <span className="track-artist">{track.artist_line}</span>

        {active && (
          <div className="track-progress">
            <div
              className="progress-track progress-xs"
              role="progressbar"
              aria-label={`${track.title} progress`}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={progressWidth}
            >
              <div className="progress-fill" style={{ width: `${progressWidth}%` }} />
            </div>
            <span className="track-stage">{subtitle}</span>
          </div>
        )}

        {!active && subtitle && <span className="track-stage">{subtitle}</span>}

        {track.status === "failed" && track.error && (
          <p className="track-error">
            <AlertCircle size={14} aria-hidden="true" />
            <span>{track.error}</span>
          </p>
        )}
      </div>

      <span className="track-duration">{formatClock(track.duration_ms)}</span>

      <div className="track-status">
        <StateBadge status={track.status} />
        {track.status === "completed" && track.file_size > 0 && (
          <span className="track-size">{formatBytes(track.file_size)}</span>
        )}
      </div>

      <div className="track-action">
        {track.status === "completed" && track.download_url ? (
          <a
            className="track-action-btn track-dl"
            href={track.download_url}
            download
            aria-label={`Download ${track.title} as MP3`}
          >
            <Download size={15} aria-hidden="true" />
            MP3
          </a>
        ) : canRetry ? (
          <button
            type="button"
            className="track-action-btn track-retry"
            onClick={() => onRetry(track.id)}
            disabled={retrying}
            aria-label={`Retry ${track.title}`}
          >
            <RotateCw size={15} className={cx(retrying && "spin")} aria-hidden="true" />
            Retry
          </button>
        ) : null}
      </div>
    </li>
  );
}
