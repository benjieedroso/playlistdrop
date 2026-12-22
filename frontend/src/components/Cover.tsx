import { useEffect, useState } from "react";
import { cx, initialsFor } from "../utils";

interface CoverProps {
  src?: string | null;
  alt: string;
  fallbackText?: string;
  className?: string;
  loading?: "eager" | "lazy";
}

/** Album art with a graceful gradient fallback if Spotify's CDN is unreachable. */
export function Cover({ src, alt, fallbackText, className, loading = "lazy" }: CoverProps) {
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [src]);

  if (!src || failed) {
    return (
      <div
        className={cx("cover", "cover-fallback", className)}
        role="img"
        aria-label={alt}
      >
        <span aria-hidden="true">{initialsFor(fallbackText ?? alt)}</span>
      </div>
    );
  }

  return (
    <img
      className={cx("cover", className)}
      src={src}
      alt={alt}
      loading={loading}
      referrerPolicy="no-referrer"
      draggable={false}
      onError={() => setFailed(true)}
    />
  );
}
