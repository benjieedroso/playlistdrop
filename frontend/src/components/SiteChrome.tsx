import { Link, useLocation } from "react-router-dom";
import { Plus } from "lucide-react";
import { cx } from "../utils";
import { BuyMeACoffeeButton } from "./BuyMeACoffeeButton";
import { GcashDonateButton } from "./GcashDonateButton";

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <Link to="/" className={cx("brand", compact && "brand-compact")} aria-label="PlaylistDrop home">
      <span className="brand-mark" aria-hidden="true">
        <i />
        <i />
        <i />
        <i />
        <b />
      </span>
      <span className="brand-name">
        playlist<span>drop</span>
      </span>
    </Link>
  );
}

export function SiteHeader() {
  const location = useLocation();
  const onHome = location.pathname === "/";

  return (
    <header className="site-header">
      <div className="container header-inner">
        <Brand />
        <nav className="site-nav" aria-label="Primary">
          <Link to="/#how-it-works">How it works</Link>
          <Link to="/#library">Library</Link>
        </nav>
        <div className="header-right">
          <span className="header-spec">
            <span className="header-spec-dot" aria-hidden="true" />
            MP3 · 320 kbps
          </span>
          <BuyMeACoffeeButton />
          <GcashDonateButton compact short />
          <Link to="/" className={cx("header-new", onHome && "header-new-home")}>
            <Plus size={16} aria-hidden="true" />
            New playlist
          </Link>
        </div>
      </div>
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="site-footer">
      <div className="container footer-inner">
        <div className="footer-brand">
          <Brand compact />
          <p>Your playlist, offline in a click.</p>
        </div>
        <p className="footer-note">
          Use PlaylistDrop only with content you have the right to access and use.
        </p>
        <nav className="footer-legal" aria-label="Legal">
          <Link to="/terms">Terms</Link>
          <Link to="/privacy">Privacy</Link>
        </nav>
        <p className="footer-copy">© {new Date().getFullYear()} PlaylistDrop</p>
      </div>
      <div className="container footer-support">
        <span>Enjoying PlaylistDrop? Support the developer.</span>
        <BuyMeACoffeeButton compact />
        <GcashDonateButton compact />
      </div>
    </footer>
  );
}
