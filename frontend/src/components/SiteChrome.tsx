import { Link, useLocation } from "react-router-dom";
import { Plus } from "lucide-react";
import { useAccount } from "../AccountContext";
import { planLabel } from "../api";
import { cx } from "../utils";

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
  const { account } = useAccount();
  const onHome = location.pathname === "/";

  return (
    <header className="site-header">
      <div className="container header-inner">
        <Brand />
        <nav className="site-nav" aria-label="Primary">
          <Link to="/#how-it-works">How it works</Link>
          <Link to="/#library">Library</Link>
          <Link to="/pricing">Plans</Link>
          <Link to="/account" className="nav-account-link">
            Account
            {account && (
              <span
                className={cx(
                  "header-plan-badge",
                  account.is_pro && "header-plan-badge-pro",
                )}
              >
                {planLabel(account.plan_code)}
              </span>
            )}
          </Link>
        </nav>
        <div className="header-right">
          <span className="header-spec">
            <span className="header-spec-dot" aria-hidden="true" />
            MP3 · 320 kbps
          </span>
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
          Built for personal use. Download only music you have the right to use, and respect
          the laws that apply where you live.
        </p>
        <p className="footer-copy">© {new Date().getFullYear()} PlaylistDrop</p>
      </div>
    </footer>
  );
}
