import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { useNavigate } from "react-router-dom";
import { Check, Sparkles } from "lucide-react";
import { useAccount } from "../AccountContext";
import { api, ApiError, errorMessage, planLabel } from "../api";
import { HeroArt } from "../components/HeroArt";
import { HowItWorks } from "../components/HowItWorks";
import { LibrarySection } from "../components/LibrarySection";
import { PlaylistPreviewPanel, PreviewSkeleton } from "../components/PlaylistPreview";
import { useToast } from "../components/Toast";
import { UrlForm } from "../components/UrlForm";
import type { JobSummary, PlaylistPreview } from "../types";
import {
  APP_TITLE,
  SAMPLE_PLAYLIST_URL,
  errorName,
  isActiveJob,
  looksLikePlaylistInput,
} from "../utils";

const HERO_PERKS = ["320 kbps MP3", "ID3 tags + cover art", "ZIP or single files"];

function isAbortError(error: unknown): boolean {
  return errorName(error) === "AbortError";
}

export function HomePage() {
  const navigate = useNavigate();
  const { pushToast } = useToast();
  const { account } = useAccount();

  const [url, setUrl] = useState("");
  const [preview, setPreview] = useState<PlaylistPreview | null>(null);
  const [resolving, setResolving] = useState(false);
  const [resolveError, setResolveError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [jobsRefreshing, setJobsRefreshing] = useState(false);

  const inputRef = useRef<HTMLInputElement>(null);
  const previewRef = useRef<HTMLElement>(null);
  const resolveAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    document.title = APP_TITLE;
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setJobsLoading(true);
    api
      .listJobs(controller.signal)
      .then((list) => setJobs(list))
      .catch((error) => {
        if (!isAbortError(error)) {
          if (error instanceof ApiError && [401, 403].includes(error.status)) {
            setJobs([]);
          } else {
            pushToast(errorMessage(error), "error");
          }
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setJobsLoading(false);
      });
    return () => controller.abort();
  }, [pushToast]);

  useEffect(
    () => () => {
      resolveAbortRef.current?.abort();
    },
    [],
  );

  const hasActiveJobs = jobs.some((job) => isActiveJob(job.status));

  useEffect(() => {
    if (!hasActiveJobs) return;
    const timer = window.setInterval(() => {
      api
        .listJobs()
        .then((list) => setJobs(list))
        .catch(() => {
          /* keep the last good list; the next tick will retry */
        });
    }, 3000);
    return () => window.clearInterval(timer);
  }, [hasActiveJobs]);

  const refreshJobs = useCallback(
    async (manual: boolean) => {
      if (manual) setJobsRefreshing(true);
      try {
        const list = await api.listJobs();
        setJobs(list);
        if (manual) pushToast("Library refreshed.", "success");
      } catch (error) {
        if (!isAbortError(error)) pushToast(errorMessage(error), "error");
      } finally {
        if (manual) setJobsRefreshing(false);
      }
    },
    [pushToast],
  );

  const handleDeleteJob = useCallback(
    async (jobId: string) => {
      try {
        await api.deleteJob(jobId);
        setJobs((previous) => previous.filter((job) => job.id !== jobId));
        pushToast("Job deleted and its files were removed.", "success");
      } catch (error) {
        pushToast(errorMessage(error), "error");
        throw error;
      }
    },
    [pushToast],
  );

  const handleResolve = useCallback(
    async (rawUrl: string) => {
      const targetUrl = rawUrl.trim();
      if (!targetUrl) {
        setResolveError("Paste a Spotify playlist link first.");
        inputRef.current?.focus();
        return;
      }
      if (!looksLikePlaylistInput(targetUrl)) {
        setResolveError(
          "That doesn't look like a Spotify playlist link. Copy the playlist's Share link and try again.",
        );
        inputRef.current?.focus();
        return;
      }

      resolveAbortRef.current?.abort();
      const controller = new AbortController();
      resolveAbortRef.current = controller;

      setResolving(true);
      setResolveError(null);
      setPreview(null);

      try {
        const data = await api.resolvePlaylist(targetUrl, controller.signal);
        if (controller.signal.aborted) return;
        setPreview(data);
        setUrl(targetUrl);
        window.setTimeout(() => {
          previewRef.current?.scrollIntoView({
            behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
              ? "auto"
              : "smooth",
            block: "start",
          });
        }, 140);
      } catch (error) {
        if (isAbortError(error)) return;
        setPreview(null);
        setResolveError(errorMessage(error));
      } finally {
        if (resolveAbortRef.current === controller) {
          resolveAbortRef.current = null;
          setResolving(false);
        }
      }
    },
    [],
  );

  const handleSample = useCallback(() => {
    setUrl(SAMPLE_PLAYLIST_URL);
    void handleResolve(SAMPLE_PLAYLIST_URL);
  }, [handleResolve]);

  const handleStartDownload = useCallback(async () => {
    if (!preview || starting) return;
    setStarting(true);
    try {
      const job = await api.createJob(preview.url);
      navigate(`/job/${job.id}`);
    } catch (error) {
      if (error instanceof ApiError && [401, 403].includes(error.status)) {
        navigate("/account");
      } else {
        pushToast(errorMessage(error), "error");
      }
      setStarting(false);
    }
  }, [navigate, preview, pushToast, starting]);

  const handleStartFromLibrary = useCallback(() => {
    window.scrollTo({
      top: 0,
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
    });
    window.setTimeout(() => {
      inputRef.current?.focus({ preventScroll: true });
    }, 450);
  }, []);

  const inputRefTyped: RefObject<HTMLInputElement | null> = inputRef;

  return (
    <>
      <section className="hero" aria-labelledby="hero-title">
        <div className="hero-grid-bg" aria-hidden="true" />
        <div className="container hero-grid">
          <div className="hero-copy">
            <div className="hero-eyebrow-row">
              <span className="eyebrow-pill">
                <Sparkles size={13} aria-hidden="true" />
                Spotify playlist → MP3
              </span>
              <span className="hero-eyebrow-note">
                {account
                  ? `${planLabel(account.plan_code)} plan · up to ${account.max_tracks} songs`
                  : "Free account · up to 10 songs"}
              </span>
            </div>

            <h1 id="hero-title" className="hero-title">
              Your playlist,
              <br />
              <span className="hero-accent">offline</span> in a click.
            </h1>

            <p className="hero-lede">
              {account
                ? account.is_pro
                  ? `Paste a public Spotify playlist link. Your ${planLabel(account.plan_code)} plan supports up to ${account.max_tracks} songs per playlist.`
                  : `Paste a public Spotify playlist link. Your Free plan supports up to ${account.max_tracks} songs; upgrade for up to ${account.advanced_max_tracks}.`
                : "Paste a public Spotify playlist link. Free accounts can download up to 10 songs; paid plans support up to 200."}{" "}
              Get tagged MP3s as one tidy ZIP or individual files.
            </p>

            <UrlForm
              value={url}
              onChange={(next) => {
                setUrl(next);
                if (resolveError) setResolveError(null);
              }}
              onSubmit={() => void handleResolve(url)}
              onSample={handleSample}
              loading={resolving}
              error={resolveError}
              inputRef={inputRefTyped}
            />

            <ul className="hero-perks" aria-label="What you get">
              {HERO_PERKS.map((perk) => (
                <li key={perk}>
                  <span className="hero-perk-check" aria-hidden="true">
                    <Check size={13} strokeWidth={3} />
                  </span>
                  {perk}
                </li>
              ))}
            </ul>
          </div>

          <div className="hero-visual">
            <HeroArt preview={preview} />
          </div>
        </div>
      </section>

      {(resolving || preview) && (
        <div className="container preview-container">
          {resolving ? (
            <PreviewSkeleton />
          ) : preview ? (
            <PlaylistPreviewPanel
              ref={previewRef}
              preview={preview}
              starting={starting}
              onDownload={() => void handleStartDownload()}
            />
          ) : null}
        </div>
      )}

      <div className="container">
        <HowItWorks />
        <LibrarySection
          jobs={jobs}
          loading={jobsLoading || jobsRefreshing}
          onRefresh={() => void refreshJobs(true)}
          onDelete={handleDeleteJob}
          onStart={handleStartFromLibrary}
        />
      </div>
    </>
  );
}
