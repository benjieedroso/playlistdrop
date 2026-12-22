import { Link } from "react-router-dom";
import { ArrowLeft, Disc3, SearchX } from "lucide-react";

export function NotFoundPage() {
  return (
    <div className="notfound-page">
      <div className="container">
        <div className="notfound-card">
          <span className="notfound-icon" aria-hidden="true">
            <SearchX size={30} />
          </span>
          <p className="eyebrow">
            <span className="eyebrow-dot" aria-hidden="true" />
            404 · Off the tracklist
          </p>
          <h1>This page skipped the playlist.</h1>
          <p>
            The link you followed doesn&apos;t lead anywhere in PlaylistDrop. Head back home and
            paste a Spotify playlist to get started.
          </p>
          <div className="notfound-actions">
            <Link to="/" className="btn btn-primary btn-lg">
              <ArrowLeft size={18} aria-hidden="true" />
              Back to PlaylistDrop
            </Link>
            <span className="notfound-art" aria-hidden="true">
              <Disc3 size={22} />
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
