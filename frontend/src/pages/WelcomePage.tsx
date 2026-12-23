import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Check, LoaderCircle, Sparkles } from "lucide-react";
import { useAccount } from "../AccountContext";
import { planLabel } from "../api";

export function WelcomePage() {
  const { account, refresh } = useAccount();
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();

    async function syncAccount() {
      for (let attempt = 0; attempt < 5; attempt += 1) {
        try {
          const next = await refresh(controller.signal);
          if (!active || controller.signal.aborted) return;
          if (!next || next.is_pro) {
            setChecking(false);
            return;
          }
        } catch {
          if (!active || controller.signal.aborted) return;
          setChecking(false);
          return;
        }
        await new Promise((resolve) => window.setTimeout(resolve, 2000));
      }
      if (active) setChecking(false);
    }

    void syncAccount();
    return () => {
      active = false;
      controller.abort();
    };
  }, [refresh]);

  return (
    <section className="pricing-page" aria-labelledby="welcome-title">
      <div className="container welcome-card">
        <span className="pricing-kicker"><Check size={15} /> Checkout complete</span>
        <h1 id="welcome-title">Welcome to PlaylistDrop.</h1>
        {account?.is_pro ? (
          <p className="welcome-plan-status">
            <Sparkles size={15} /> Your <strong>{planLabel(account.plan_code)}</strong> plan is now active
            (up to {account.max_tracks} songs per playlist).
          </p>
        ) : checking ? (
          <p className="welcome-plan-status">
            <LoaderCircle className="spin" size={15} /> Confirming your subscription status…
          </p>
        ) : (
          <p>Your purchase is complete. Subscription access will appear on your account shortly.</p>
        )}
        <Link className="pricing-subscribe welcome-link" to="/account">
          View my account <ArrowRight size={16} />
        </Link>
      </div>
    </section>
  );
}
