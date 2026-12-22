import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  FolderArchive,
  Info,
  LoaderCircle,
  RotateCw,
  SearchX,
  Square,
  Trash2,
} from "lucide-react";
import { ApiError, api, errorMessage } from "../api";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Cover } from "../components/Cover";
import { useToast } from "../components/Toast";
import { TrackRow } from "../components/TrackRow";
import type { JobDetail, Track } from "../types";
import {
  cx,
  errorName,
  estimateRemainingSeconds,
  formatBitrate,
  formatEta,
  formatLongDuration,
  isActiveJob,
  isPendingTrack,
  jobTitle,
  pluralize,
  triggerDownload,
} from "../utils";

type TrackFilter = "all" | "pending" | "ready" | "issues";
type ConfirmAction = "cancel" | "delete" | null;
type JobAction = "cancel" | "retry" | "delete" | null;

const FILTER_LABELS: Record<TrackFilter, string> = {
  all: "All",
  pending: "Pending",
  ready: "Ready",
  issues: "Issues",
};

function isAbortError(error: unknown): boolean {
  return errorName(error) === "AbortError";
}

function filterTracks(tracks: Track[], filter: TrackFilter): Track[] {
  if (filter === "pending") return tracks.filter((track) => isPendingTrack(track.status));
  if (filter === "ready") return tracks.filter((track) => track.status === "completed");
  if (filter === "issues") {
    return tracks.filter(
      (track) => track.status === "failed" || track.status === "cancelled",
    );
  }
  return tracks;
}

function progressHeadline(job: JobDetail): string {
  if (job.status === "queued") {
    return job.cancel_requested ? "Stopping…" : "Queued and waiting for a worker";
  }
  if (job.status === "processing") {
    if (job.cancel_requested) return "Stopping after the current step…";
    const counts = job.status_counts;
    if (counts.downloading > 0) {
      return `Pulling audio for ${counts.downloading} ${pluralize(counts.downloading, "track")}…`;
    }
    if (counts.converting > 0) {
      return `Polishing ${counts.converting} ${pluralize(counts.converting, "track")} into MP3…`;
    }
    if (counts.searching > 0) {
      return `Hunting down ${counts.searching === 1 ? "a track" : `${counts.searching} tracks`} on YouTube…`;
    }
    return "Getting things ready…";
  }
  if (job.status === "completed") {
    return "All done — your playlist is ready to take with you.";
  }
  if (job.status === "partial") {
    return "Mostly there — a few tracks need another try.";
  }
  if (job.status === "failed") {
    return "None of the tracks made it through.";
  }
  if (job.status === "cancelled") {
    return job.completed_tracks > 0
      ? "Stopped — the tracks that finished are still yours to download."
      : "Stopped before any tracks finished.";
  }
  return "";
}

function etaLabel(job: JobDetail, nowMs: number): string {
  if (job.status === "queued") {
    return job.cancel_requested ? "Stopping…" : "Waiting to start";
  }
  if (job.status === "processing") {
    if (job.cancel_requested) return "Stopping…";
    const eta = estimateRemainingSeconds(job, nowMs);
    return eta === null ? "Estimating time…" : `${formatEta(eta)} left`;
  }
  if (job.status === "completed" && job.started_at && job.finished_at) {
    const started = new Date(job.started_at).getTime();
    const finished = new Date(job.finished_at).getTime();
    if (Number.isFinite(started) && Number.isFinite(finished)) {
      const seconds = Math.max(1, (finished - started) / 1000);
      return `Finished in ${formatEta(seconds).replace(/^about /, "")}`;
    }
  }
  return "";
}

function retryLabel(status: JobDetail["status"]): string {
  if (status === "cancelled" || status === "partial") return "Retry unfinished";
  return "Retry failed";
}

function JobSkeleton() {
  return (
    <div className="job-page" aria-label="Loading job" aria-busy="true">
      <div className="container">
        <div className="job-topline">
          <div className="skeleton skeleton-line" style={{ width: "130px" }} />
        </div>
        <div className="job-hero job-hero-skeleton">
          <div className="skeleton skeleton-job-cover" />
          <div className="job-headline">
            <div className="skeleton skeleton-line" style={{ width: "160px" }} />
            <div className="skeleton skeleton-job-title" />
            <div className="skeleton skeleton-line" style={{ width: "280px" }} />
            <div className="skeleton skeleton-progress" />
            <div className="skeleton-row">
              <div className="skeleton skeleton-btn" />
              <div className="skeleton skeleton-btn skeleton-btn-ghost" />
            </div>
          </div>
        </div>
        <div className="tracks-panel">
          <div className="tracks-head">
            <div className="skeleton-lines">
              <div className="skeleton skeleton-line" style={{ width: "110px" }} />
              <div className="skeleton skeleton-title" style={{ width: "220px", height: "30px" }} />
            </div>
          </div>
          {[0, 1, 2, 3, 4].map((row) => (
            <div key={row} className="skeleton-track">
              <div className="skeleton skeleton-dot" />
              <div className="skeleton-lines">
                <div className="skeleton skeleton-line" style={{ width: `${34 + row * 8}%` }} />
                <div className="skeleton skeleton-line skeleton-line-sm" style={{ width: "20%" }} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function JobPage() {
  const { jobId = "" } = useParams<{ jobId: string }>();
  const navigate = useNavigate();
  const { pushToast } = useToast();

  const [job, setJob] = useState<JobDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [filter, setFilter] = useState<TrackFilter>("all");
  const [confirm, setConfirm] = useState<ConfirmAction>(null);
  const [action, setAction] = useState<JobAction>(null);
  const [retryingTrackId, setRetryingTrackId] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const hasLoadedRef = useRef(false);

  // Reset view state only when navigating to a different job. Keeping the
  // current job visible while reloading avoids flashing a skeleton on retry.
  useEffect(() => {
    hasLoadedRef.current = false;
    setLoading(true);
    setJob(null);
    setLoadError(null);
    setFilter("all");
    setConfirm(null);
    setAction(null);
    setRetryingTrackId(null);
  }, [jobId]);

  // Fetch initially and poll while the job is active.
  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    let timer: number | undefined;
    let controller: AbortController | null = null;

    const load = async () => {
      controller = new AbortController();
      try {
        const data = await api.getJob(jobId, controller.signal);
        if (cancelled) return;
        hasLoadedRef.current = true;
        setJob(data);
        setLoading(false);
        setLoadError(null);
        if (isActiveJob(data.status)) {
          timer = window.setTimeout(() => {
            void load();
          }, 1000);
        }
      } catch (error) {
        if (cancelled || isAbortError(error)) return;
        if (error instanceof ApiError && (error.status === 404 || error.status === 400)) {
          hasLoadedRef.current = false;
          setJob(null);
          setLoading(false);
          setLoadError(error.message);
          return;
        }
        if (!hasLoadedRef.current) {
          setLoading(false);
          setLoadError(errorMessage(error));
          return;
        }
        // A transient network hiccup while polling: keep the last good state
        // on screen and try again shortly.
        timer = window.setTimeout(() => {
          void load();
        }, 2200);
      }
    };

    void load();
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
      controller?.abort();
    };
  }, [jobId, reloadKey]);

  const status = job?.status;
  const jobName = job?.playlist_name;
  const progressRounded = job ? Math.round(job.progress_percent) : 0;

  useEffect(() => {
    if (status && jobName) {
      document.title = jobTitle(status, jobName, progressRounded);
    } else {
      document.title = loadError ? "Job not found — PlaylistDrop" : "Loading… — PlaylistDrop";
    }
  }, [status, jobName, progressRounded, loadError]);

  useEffect(() => {
    if (!job || !isActiveJob(job.status)) return;
    setNowMs(Date.now());
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [job]);

  const active = job ? isActiveJob(job.status) : false;
  const busy = action !== null || retryingTrackId !== null;
  const tracks = job?.tracks ?? [];

  const counts = useMemo(() => {
    let pending = 0;
    let ready = 0;
    let issues = 0;
    for (const track of tracks) {
      if (track.status === "completed") ready += 1;
      else if (track.status === "failed" || track.status === "cancelled") issues += 1;
      else pending += 1;
    }
    return { all: tracks.length, pending, ready, issues };
  }, [tracks]);

  const visibleTracks = useMemo(() => filterTracks(tracks, filter), [tracks, filter]);

  const handleCancelConfirm = useCallback(async () => {
    if (!job || action !== null) return;
    setAction("cancel");
    try {
      const updated = await api.cancelJob(job.id);
      setJob(updated);
      setConfirm(null);
      pushToast(
        updated.status === "cancelled"
          ? "Job stopped. Finished tracks are still available."
          : "Stopping after the current step…",
        "info",
      );
    } catch (error) {
      pushToast(errorMessage(error), "error");
    } finally {
      setAction(null);
    }
  }, [action, job, pushToast]);

  const handleRetryJob = useCallback(async () => {
    if (!job || action !== null) return;
    setAction("retry");
    try {
      const updated = await api.retryJob(job.id);
      setJob(updated);
      setFilter("all");
      setReloadKey((key) => key + 1);
      pushToast("Retrying the unfinished tracks…", "info");
    } catch (error) {
      pushToast(errorMessage(error), "error");
    } finally {
      setAction(null);
    }
  }, [action, job, pushToast]);

  const handleRetryTrack = useCallback(
    async (trackId: string) => {
      if (action !== null || retryingTrackId !== null) return;
      setRetryingTrackId(trackId);
      try {
        const updated = await api.retryTrack(trackId);
        setJob(updated);
        setFilter("all");
        setReloadKey((key) => key + 1);
        pushToast("Giving that track another go…", "info");
      } catch (error) {
        pushToast(errorMessage(error), "error");
      } finally {
        setRetryingTrackId(null);
      }
    },
    [action, pushToast, retryingTrackId],
  );

  const handleDeleteConfirm = useCallback(async () => {
    if (!job || action !== null) return;
    setAction("delete");
    try {
      await api.deleteJob(job.id);
      pushToast("Job deleted and its files were removed.", "success");
      navigate("/", { replace: true });
    } catch (error) {
      pushToast(errorMessage(error), "error");
      setAction(null);
    }
  }, [action, job, navigate, pushToast]);

  const handleZipDownload = useCallback(() => {
    if (!job?.zip_url) return;
    triggerDownload(job.zip_url);
    pushToast("Your ZIP is on its way. Keep this tab open until the download finishes.", "info");
  }, [job, pushToast]);

  const retryLoad = useCallback(() => {
    hasLoadedRef.current = false;
    setLoading(true);
    setLoadError(null);
    setReloadKey((key) => key + 1);
  }, []);

  if (loading) {
    return <JobSkeleton />;
  }

  if (loadError || !job) {
    return (
      <div className="job-page">
        <div className="container job-error-wrap">
          <div className="job-error-state">
            <span className="job-error-icon" aria-hidden="true">
              <SearchX size={28} />
            </span>
            <p className="eyebrow">Job unavailable</p>
            <h1>We couldn&apos;t open that drop.</h1>
            <p>{loadError ?? "This job may have been deleted or the link is incomplete."}</p>
            <div className="job-error-actions">
              <button type="button" className="btn btn-primary" onClick={retryLoad}>
                <RotateCw size={17} aria-hidden="true" />
                Try again
              </button>
              <Link to="/" className="btn btn-ghost">
                <ArrowLeft size={17} aria-hidden="true" />
                Back to PlaylistDrop
              </Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const filters: TrackFilter[] = ["all", "pending", "ready", "issues"];
  const percent = Math.min(100, Math.max(0, job.progress_percent));
  const total = job.total_tracks || tracks.length;
  const completed = job.completed_tracks;
  const failed = job.failed_tracks;
  const actionLabel = etaLabel(job, nowMs);
  const terminal = !active;
  const showErrorNote = terminal && Boolean(job.error) && job.status !== "completed";
  const heroStyle = job.cover_url
    ? { backgroundImage: `url("${job.cover_url.replace(/"/g, "%22")}")` }
    : undefined;

  return (
    <div className="job-page">
      <div className="container">
        <div className="job-topline">
          <Link to="/" className="back-link">
            <ArrowLeft size={16} aria-hidden="true" />
            New playlist
          </Link>
          <span className="job-id">JOB #{job.id.slice(0, 8).toUpperCase()}</span>
        </div>

        <section className="job-hero" aria-labelledby="job-title">
          <div className="job-hero-bg" style={heroStyle} aria-hidden="true" />
          <div className="job-hero-inner">
            <div className="job-cover-wrap">
              <Cover
                src={job.cover_url}
                alt={`${job.playlist_name} cover art`}
                fallbackText={job.playlist_name}
                className="job-cover"
                loading="eager"
              />
            </div>

            <div className="job-headline">
              <p className="eyebrow job-eyebrow">
                <span className="eyebrow-dot" aria-hidden="true" />
                {job.playlist_owner ? `Playlist by ${job.playlist_owner}` : "Spotify playlist"}
              </p>
              <h1 id="job-title">{job.playlist_name}</h1>
              <p className="job-sub">
                {total} {pluralize(total, "track")} · {formatLongDuration(job.total_duration_ms)} ·
                MP3 {formatBitrate(job.mp3_bitrate)}
              </p>

              <div className="job-progress-block">
                <div className="job-progress-top">
                  <span className="job-progress-headline">{progressHeadline(job)}</span>
                  <span
                    className={cx(
                      "job-progress-pct",
                      job.status === "completed" && "is-complete",
                    )}
                  >
                    {Math.round(percent)}%
                  </span>
                </div>
                <div
                  className={cx("progress-track progress-lg", `progress-${job.status}`)}
                  role="progressbar"
                  aria-label="Download progress"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={Math.round(percent)}
                >
                  <div
                    className={cx(
                      "progress-fill",
                      `progress-fill-${job.status}`,
                      active && "progress-fill-active",
                    )}
                    style={{ width: `${percent > 0 ? Math.max(2, percent) : 0}%` }}
                  />
                </div>
                <div className="job-progress-meta" aria-live="polite">
                  <span>
                    {completed + failed} of {total} finished
                    {failed > 0 ? ` · ${failed} failed` : ""}
                    {job.status_counts.cancelled > 0
                      ? ` · ${job.status_counts.cancelled} stopped`
                      : ""}
                  </span>
                  <span>{actionLabel}</span>
                </div>
              </div>

              {showErrorNote && (
                <div className={cx("job-note", `job-note-${job.status}`)} role="status">
                  <AlertCircle size={17} aria-hidden="true" />
                  <p>{job.error}</p>
                </div>
              )}

              <div className="job-actions">
                {job.zip_url && (
                  <button
                    type="button"
                    className="btn btn-primary btn-lg"
                    onClick={handleZipDownload}
                  >
                    <FolderArchive size={19} aria-hidden="true" />
                    Download ZIP
                    <span className="btn-count">
                      {completed} {pluralize(completed, "track")}
                    </span>
                  </button>
                )}
                {active && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => setConfirm("cancel")}
                    disabled={job.cancel_requested || busy}
                  >
                    {job.cancel_requested ? (
                      <LoaderCircle size={16} className="spin" aria-hidden="true" />
                    ) : (
                      <Square size={14} fill="currentColor" aria-hidden="true" />
                    )}
                    {job.cancel_requested ? "Stopping…" : "Stop"}
                  </button>
                )}
                {terminal && job.can_retry && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => void handleRetryJob()}
                    disabled={busy}
                  >
                    <RotateCw
                      size={16}
                      className={cx(action === "retry" && "spin")}
                      aria-hidden="true"
                    />
                    {retryLabel(job.status)}
                  </button>
                )}
                {terminal && (
                  <button
                    type="button"
                    className="icon-btn icon-btn-danger job-delete-btn"
                    onClick={() => setConfirm("delete")}
                    disabled={busy}
                    aria-label="Delete job and its files"
                    title="Delete job"
                  >
                    <Trash2 size={18} />
                  </button>
                )}
              </div>
            </div>
          </div>
        </section>

        <section className="tracks-panel" aria-labelledby="tracklist-title">
          <div className="tracks-head">
            <div>
              <p className="eyebrow">
                <span className="eyebrow-dot" aria-hidden="true" />
                Tracklist
              </p>
              <h2 id="tracklist-title">
                {total} {pluralize(total, "track")}
              </h2>
            </div>
            <div className="filter-tabs" role="tablist" aria-label="Filter tracks">
              {filters.map((key) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={filter === key}
                  className={cx("filter-tab", filter === key && "is-active")}
                  onClick={() => setFilter(key)}
                  disabled={counts[key] === 0 && filter !== key}
                >
                  {FILTER_LABELS[key]}
                  <span className="filter-count">{counts[key]}</span>
                </button>
              ))}
            </div>
          </div>

          {visibleTracks.length === 0 ? (
            <div className="tracks-empty">
              <p>
                {filter === "pending" && "Nothing pending — every track has been processed."}
                {filter === "ready" && "No finished tracks yet. They'll appear here as they land."}
                {filter === "issues" &&
                  "No failed or stopped tracks. Everything that's here is ready to download."}
                {filter === "all" && "This job doesn't have any tracks."}
              </p>
              {filter !== "all" && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setFilter("all")}
                >
                  Show all tracks
                </button>
              )}
            </div>
          ) : (
            <ol className="track-list" aria-label="Playlist tracks">
              {visibleTracks.map((track) => (
                <TrackRow
                  key={track.id}
                  track={track}
                  jobActive={active}
                  retrying={retryingTrackId === track.id}
                  onRetry={(trackId) => void handleRetryTrack(trackId)}
                />
              ))}
            </ol>
          )}

          <p className="tracks-footnote">
            <Info size={14} aria-hidden="true" />
            Finished tracks are 320 kbps MP3s with title, artist, track number, and cover art
            embedded. Downloads stay available until you delete the job.
          </p>
        </section>
      </div>

      <ConfirmDialog
        open={confirm === "cancel"}
        title="Stop this download?"
        description={
          completed > 0
            ? `${completed} finished ${pluralize(completed, "track")} will stay available to download. Tracks still in progress won't be included.`
            : "No tracks have finished yet. You can resume the job later, but nothing will be ready to download right now."
        }
        confirmLabel="Stop job"
        cancelLabel="Keep going"
        danger
        loading={action === "cancel"}
        onConfirm={() => void handleCancelConfirm()}
        onCancel={() => {
          if (action !== "cancel") setConfirm(null);
        }}
      />

      <ConfirmDialog
        open={confirm === "delete"}
        title={`Delete “${job.playlist_name}”?`}
        description={
          completed > 0
            ? `This removes the job and its ${completed} downloaded ${pluralize(completed, "MP3")} from disk. This can't be undone.`
            : "This removes the job from your library. This can't be undone."
        }
        confirmLabel="Delete job"
        cancelLabel="Keep it"
        danger
        loading={action === "delete"}
        onConfirm={() => void handleDeleteConfirm()}
        onCancel={() => {
          if (action !== "delete") setConfirm(null);
        }}
      />
    </div>
  );
}
