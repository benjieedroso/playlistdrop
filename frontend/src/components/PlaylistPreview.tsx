import { forwardRef } from "react";
import {
  ArrowDownToLine,
  BadgeCheck,
  CheckCircle2,
  Clock3,
  Info,
  ListMusic,
  LoaderCircle,
} from "lucide-react";
import type { PlaylistPreview } from "../types";
import { formatClock, formatLongDuration, pluralize } from "../utils";
import { Cover } from "./Cover";

interface PlaylistPreviewProps {
  preview: PlaylistPreview;
  starting: boolean;
  onDownload: () => void;
}

export const PlaylistPreviewPanel = forwardRef<HTMLElement, PlaylistPreviewProps>(
  function PlaylistPreviewPanel({ preview, starting, onDownload }, ref) {
    const previewTracks = preview.tracks.slice(0, 5);
    const remaining = preview.track_count - previewTracks.length;
    const count = preview.track_count;

    return (
      <section className="preview-panel" ref={ref} aria-labelledby="preview-title">
        <div className="preview-glow" aria-hidden="true" />
        <div className="preview-top">
          <div className="preview-cover-wrap">
            <Cover
              src={preview.cover_url}
              alt={`${preview.name} cover art`}
              fallbackText={preview.name}
              className="preview-cover"
              loading="eager"
            />
            <span className="preview-cover-tag">
              <CheckCircle2 size={14} aria-hidden="true" />
              Found
            </span>
          </div>

          <div className="preview-meta">
            <p className="eyebrow">
              <span className="eyebrow-dot" aria-hidden="true" />
              Playlist found
            </p>
            <h2 id="preview-title">{preview.name}</h2>
            <p className="preview-owner">Curated by {preview.owner}</p>
            {preview.description && <p className="preview-desc">{preview.description}</p>}
            <div className="preview-stats">
              <span>
                <ListMusic size={15} aria-hidden="true" />
                {count} {pluralize(count, "track")}
              </span>
              <span>
                <Clock3 size={15} aria-hidden="true" />
                {formatLongDuration(preview.total_duration_ms)}
              </span>
              <span>
                <BadgeCheck size={15} aria-hidden="true" />
                {preview.source === "spotify_api"
                  ? "Full Spotify metadata"
                  : "Public playlist"}
              </span>
            </div>
          </div>

          <div className="preview-cta">
            <span className="preview-cta-label">Ready to convert</span>
            <button
              type="button"
              className="btn btn-primary btn-lg preview-download"
              onClick={onDownload}
              disabled={starting}
            >
              {starting ? (
                <LoaderCircle size={19} className="spin" aria-hidden="true" />
              ) : (
                <ArrowDownToLine size={19} aria-hidden="true" />
              )}
              {starting
                ? "Starting the drop…"
                : `Download ${count} ${pluralize(count, "track")}`}
            </button>
            <p className="preview-cta-hint">
              MP3 · ID3 tags · cover art · one ZIP or single tracks
            </p>
          </div>
        </div>

        {preview.possibly_truncated && (
          <div className="notice notice-info">
            <Info size={17} aria-hidden="true" />
            <p>
              Spotify&apos;s public widget shares up to 100 tracks. If this playlist is longer,
              only the first 100 were read. Add Spotify API keys in <code>.env</code> to unlock
              full playlists.
            </p>
          </div>
        )}

        <div className="preview-tracks">
          <div className="preview-tracks-head">
            <h3>On the tracklist</h3>
            <span>
              Showing {previewTracks.length} of {count}
            </span>
          </div>
          <ol className="pv-list">
            {previewTracks.map((track) => (
              <li key={`${track.position}-${track.spotify_id || track.title}`} className="pv-track">
                <span className="pv-index">{String(track.position).padStart(2, "0")}</span>
                <div className="pv-track-info">
                  <span className="pv-title">
                    {track.title}
                    {track.is_explicit && (
                      <span className="explicit-badge" title="Explicit">
                        E
                      </span>
                    )}
                  </span>
                  <span className="pv-artist">{track.artists.join(", ")}</span>
                </div>
                <span className="pv-duration">{formatClock(track.duration_ms)}</span>
              </li>
            ))}
          </ol>
          {remaining > 0 && (
            <p className="pv-more">
              <span>+ {remaining} more</span> {pluralize(remaining, "track")} included in your
              download
            </p>
          )}
        </div>
      </section>
    );
  },
);

export function PreviewSkeleton() {
  return (
    <section className="preview-panel preview-skeleton" aria-label="Loading playlist" aria-busy="true">
      <div className="preview-top">
        <div className="skeleton skeleton-cover" />
        <div className="preview-meta">
          <div className="skeleton skeleton-line" style={{ width: "120px" }} />
          <div className="skeleton skeleton-title" />
          <div className="skeleton skeleton-line" style={{ width: "180px" }} />
          <div className="skeleton-stats">
            <div className="skeleton skeleton-chip" />
            <div className="skeleton skeleton-chip" />
            <div className="skeleton skeleton-chip" />
          </div>
        </div>
        <div className="preview-cta skeleton-cta">
          <div className="skeleton skeleton-line" style={{ width: "110px" }} />
          <div className="skeleton skeleton-btn" />
          <div className="skeleton skeleton-line" style={{ width: "200px" }} />
        </div>
      </div>
      <div className="preview-tracks">
        <div className="preview-tracks-head">
          <h3>Reading the tracklist…</h3>
          <span className="skeleton-loading">
            <LoaderCircle size={14} className="spin" aria-hidden="true" />
            Talking to Spotify
          </span>
        </div>
        {[0, 1, 2, 3].map((row) => (
          <div key={row} className="skeleton-track">
            <div className="skeleton skeleton-dot" />
            <div className="skeleton-lines">
              <div className="skeleton skeleton-line" style={{ width: `${38 + row * 9}%` }} />
              <div className="skeleton skeleton-line skeleton-line-sm" style={{ width: "22%" }} />
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
