import { Disc3, FileArchive, Music2, Sparkles } from "lucide-react";
import type { PlaylistPreview } from "../types";
import { formatLongDuration, pluralize } from "../utils";
import { Cover } from "./Cover";

const WAVE_BARS = [
  34, 58, 42, 76, 52, 88, 64, 44, 72, 96, 62, 40, 80, 54, 70, 46, 84, 60, 38, 68, 50, 90,
  56, 42, 74, 48, 64, 36,
];

export function HeroArt({ preview }: { preview: PlaylistPreview | null }) {
  const hasPreview = Boolean(preview);
  const name = preview?.name ?? "Late night drive";
  const owner = preview
    ? `${preview.owner} · ${formatLongDuration(preview.total_duration_ms)}`
    : "12 tracks · 41 min";
  const pill = preview
    ? `${preview.track_count} ${pluralize(preview.track_count, "track")}`
    : "Spotify → MP3";

  return (
    <div
      className={`hero-art${hasPreview ? " has-preview" : ""}`}
      role="img"
      aria-label={
        preview
          ? `Playlist preview: ${preview.name} by ${preview.owner}`
          : "Illustration of a playlist card being converted to MP3"
      }
    >
      <div className="hero-art-blob blob-one" aria-hidden="true" />
      <div className="hero-art-blob blob-two" aria-hidden="true" />

      <div className="deck-card deck-back deck-back-a" aria-hidden="true">
        <span className="deck-back-kicker">SIDE A</span>
        <span className="deck-back-ring" />
        <span className="deck-back-year">VOL. 01</span>
      </div>
      <div className="deck-card deck-back deck-back-b" aria-hidden="true">
        <span className="deck-back-lines" />
      </div>

      <div className="deck-card deck-front">
        <div className="deck-cover">
          <Cover
            src={preview?.cover_url}
            alt={preview ? `${preview.name} cover art` : "Abstract album artwork"}
            fallbackText={name}
            className="deck-cover-media"
            loading="eager"
          />
          <span className="deck-cover-sheen" aria-hidden="true" />
          <span className="deck-pill">
            <Music2 size={13} aria-hidden="true" />
            {pill}
          </span>
          <span className="deck-side-tag" aria-hidden="true">
            {hasPreview ? "ON DECK" : "SIDE A"}
          </span>
        </div>
        <div className="deck-body">
          <div className="deck-meta">
            <p className="deck-kicker">
              {hasPreview ? "Ready when you are" : "Your next offline favorite"}
            </p>
            <h2 className="deck-title">{name}</h2>
            <p className="deck-owner">{owner}</p>
          </div>
          <div className="deck-wave" aria-hidden="true">
            {WAVE_BARS.map((height, index) => (
              <i
                key={index}
                style={{ height: `${height}%`, animationDelay: `${(index % 9) * 0.11}s` }}
              />
            ))}
          </div>
        </div>
      </div>

      <div className="float-chip chip-a" aria-hidden="true">
        <span className="chip-icon">
          <Disc3 size={17} />
        </span>
        <div>
          <strong>MP3 · 320 kbps</strong>
          <small>Tagged &amp; ready</small>
        </div>
      </div>

      <div className="float-chip chip-b" aria-hidden="true">
        <span className="chip-icon chip-icon-coral">
          <FileArchive size={17} />
        </span>
        <div>
          <strong>One-click ZIP</strong>
          <small>Or pick single tracks</small>
        </div>
      </div>

      {!hasPreview && (
        <div className="hero-art-spark" aria-hidden="true">
          <Sparkles size={21} />
        </div>
      )}
    </div>
  );
}
