import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowUp,
  ArrowUpRight,
  FolderArchive,
  Music4,
  RefreshCw,
  Trash2,
} from "lucide-react";
import type { JobSummary } from "../types";
import {
  cx,
  formatRelativeTime,
  isActiveJob,
  pluralize,
  triggerDownload,
} from "../utils";
import { ConfirmDialog } from "./ConfirmDialog";
import { Cover } from "./Cover";
import { StatusPill } from "./StatusPill";

interface LibrarySectionProps {
  jobs: JobSummary[];
  loading: boolean;
  onRefresh: () => void;
  onDelete: (jobId: string) => Promise<void>;
  onStart: () => void;
}

function jobMeta(job: JobSummary): string {
  const total = job.total_tracks;
  const completed = job.completed_tracks;
  const archived = formatRelativeTime(job.finished_at ?? job.created_at);
  const created = formatRelativeTime(job.created_at);

  if (job.status === "processing" || job.status === "queued") {
    const finished = completed + job.failed_tracks;
    return `${finished} of ${total} finished · ${Math.round(job.progress_percent)}%`;
  }
  if (job.status === "completed") {
    return `${completed} ${pluralize(completed, "track")} ready · ${archived}`;
  }
  if (job.status === "partial") {
    return `${completed} of ${total} ready · ${total - completed} unfinished · ${archived}`;
  }
  if (job.status === "cancelled") {
    return `${completed} of ${total} ready before stopping · ${archived}`;
  }
  if (job.status === "failed") {
    return `No tracks finished · ${archived}`;
  }
  return `${total} ${pluralize(total, "track")} · ${created}`;
}

export function LibrarySection({
  jobs,
  loading,
  onRefresh,
  onDelete,
  onStart,
}: LibrarySectionProps) {
  const [deleteTarget, setDeleteTarget] = useState<JobSummary | null>(null);
  const [deleting, setDeleting] = useState(false);

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await onDelete(deleteTarget.id);
      setDeleteTarget(null);
    } catch {
      // The parent shows a toast; keep the dialog open so the user can retry.
    } finally {
      setDeleting(false);
    }
  };

  return (
    <section className="library-section" id="library" aria-labelledby="library-title">
      <div className="section-head">
        <div>
          <p className="eyebrow">
            <span className="eyebrow-dot" aria-hidden="true" />
            Your library
          </p>
          <h2 className="section-title" id="library-title">
            Recent drops
          </h2>
          <p className="section-sub section-sub-tight">
            Pick up where you left off, grab a ZIP again, or clear out old jobs.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-ghost btn-sm refresh-btn"
          onClick={onRefresh}
          disabled={loading}
        >
          <RefreshCw size={15} className={cx(loading && "spin")} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {loading && jobs.length === 0 && (
        <div className="lib-list" aria-hidden="true">
          {[0, 1].map((row) => (
            <div key={row} className="lib-row lib-row-skeleton">
              <div className="skeleton skeleton-lib-cover" />
              <div className="skeleton-lines">
                <div className="skeleton skeleton-line" style={{ width: "42%" }} />
                <div className="skeleton skeleton-line skeleton-line-sm" style={{ width: "26%" }} />
              </div>
            </div>
          ))}
        </div>
      )}

      {!loading && jobs.length === 0 && (
        <div className="empty-library">
          <div className="empty-art" aria-hidden="true">
            <span className="empty-disc" />
            <span className="empty-note">
              <Music4 size={24} />
            </span>
          </div>
          <div className="empty-copy">
            <h3>Your library is empty — for now.</h3>
            <p>
              Playlists you drop show up here with their progress and download links, so you can
              come back for the ZIP whenever you like.
            </p>
          </div>
          <button type="button" className="btn btn-secondary" onClick={onStart}>
            <ArrowUp size={17} aria-hidden="true" />
            Drop your first playlist
          </button>
        </div>
      )}

      {jobs.length > 0 && (
        <div className="lib-list">
          {jobs.map((job) => {
            const active = isActiveJob(job.status);
            return (
              <article key={job.id} className={cx("lib-row", active && "is-active")}>
                <Link
                  to={`/job/${job.id}`}
                  className="lib-cover-link"
                  aria-label={`Open ${job.playlist_name}`}
                >
                  <Cover
                    src={job.cover_url}
                    alt=""
                    fallbackText={job.playlist_name}
                    className="lib-cover"
                  />
                </Link>
                <div className="lib-main">
                  <div className="lib-title-row">
                    <Link to={`/job/${job.id}`} className="lib-title">
                      {job.playlist_name}
                    </Link>
                    <StatusPill
                      status={job.status}
                      cancelRequested={job.cancel_requested}
                      size="sm"
                    />
                  </div>
                  <p className="lib-meta">{jobMeta(job)}</p>
                  {active && (
                    <div
                      className="progress-track progress-sm lib-progress"
                      role="progressbar"
                      aria-label={`${job.playlist_name} progress`}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={Math.round(job.progress_percent)}
                    >
                      <div
                        className="progress-fill"
                        style={{ width: `${Math.max(2, job.progress_percent)}%` }}
                      />
                    </div>
                  )}
                </div>
                <div className="lib-actions">
                  {job.zip_url && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => job.zip_url && triggerDownload(job.zip_url)}
                    >
                      <FolderArchive size={15} aria-hidden="true" />
                      ZIP
                    </button>
                  )}
                  <Link to={`/job/${job.id}`} className="btn btn-ghost btn-sm lib-open">
                    Open
                    <ArrowUpRight size={15} aria-hidden="true" />
                  </Link>
                  {!active && (
                    <button
                      type="button"
                      className="icon-btn lib-delete"
                      aria-label={`Delete ${job.playlist_name}`}
                      title="Delete job"
                      onClick={() => setDeleteTarget(job)}
                    >
                      <Trash2 size={16} />
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title={deleteTarget ? `Delete “${deleteTarget.playlist_name}”?` : "Delete this job?"}
        description={
          deleteTarget && deleteTarget.completed_tracks > 0
            ? `This removes the job and its ${deleteTarget.completed_tracks} downloaded ${pluralize(deleteTarget.completed_tracks, "MP3")} from disk. This can't be undone.`
            : "This removes the job from your library. This can't be undone."
        }
        confirmLabel="Delete job"
        cancelLabel="Keep it"
        danger
        loading={deleting}
        onConfirm={handleConfirmDelete}
        onCancel={() => {
          if (!deleting) setDeleteTarget(null);
        }}
      />
    </section>
  );
}
