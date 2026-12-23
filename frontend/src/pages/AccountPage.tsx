import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, LoaderCircle, ShieldCheck, Sparkles } from "lucide-react";
import { useAccount } from "../AccountContext";
import { api, errorMessage, planLabel } from "../api";

export function AccountPage() {
  const { account, loading: accountLoading, refresh, setAccount } = useAccount();
  const [loading, setLoading] = useState(true);
  const [registerMode, setRegisterMode] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void api
      .csrf()
      .then(() => refresh(controller.signal))
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(errorMessage(reason));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [refresh]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.csrf();
      const next = registerMode
        ? await api.register(email, password)
        : await api.login(email, password);
      setAccount(next);
      setPassword("");
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  async function handleLogout() {
    setBusy(true);
    try {
      await api.logout();
      setAccount(null);
      setPassword("");
      setEmail("");
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  const currentPlanName = account ? planLabel(account.plan_code) : "Free";
  const isBusyLoading = loading || accountLoading;

  return (
    <section className="account-page" aria-labelledby="account-title">
      <div className="container account-container">
        <Link to="/" className="account-back">← Back to PlaylistDrop</Link>
        <div className="account-card">
          <span className="account-kicker"><ShieldCheck size={15} /> Your PlaylistDrop account</span>
          <h1 id="account-title">{account ? "Your plan" : registerMode ? "Create your account" : "Welcome back"}</h1>
          <p className="account-lede">
            {account
              ? "Your library and downloads belong to your account."
              : "Create a free account to start a playlist download and keep your library private."}
          </p>

          {isBusyLoading ? (
            <div className="account-loading"><LoaderCircle className="spin" size={20} /> Loading account…</div>
          ) : account ? (
            <>
              <div className="account-plan-row">
                <div>
                  <span className="account-label">Signed in as</span>
                  <strong>{account.email}</strong>
                </div>
                <span className={`plan-badge ${account.is_pro ? "plan-badge-pro" : ""}`}>
                  {account.is_pro ? <><Sparkles size={13} /> {currentPlanName}</> : "Free"}
                </span>
              </div>
              {account.is_pro ? (
                <div className="account-benefits">
                  <p>Your <strong>{currentPlanName}</strong> subscription is {account.subscription_status}.</p>
                  <p>
                    Up to {account.max_tracks} songs per playlist. Finished drops are kept for
                    {" "}{Math.round(account.pro_retention_seconds / 86400)} days, up to
                    {" "}{account.pro_keep_recent_jobs} recent drops.
                  </p>
                  {account.subscription_period_end && (
                    <p className="account-muted">
                      Current period ends {new Date(account.subscription_period_end).toLocaleDateString()}.
                    </p>
                  )}
                  <div className="account-plan-links">
                    <Link className="account-primary-link" to="/pricing">
                      View plans <ArrowRight size={15} />
                    </Link>
                    {account.cancel_url && (
                      <a className="account-primary-link" href={account.cancel_url} target="_blank" rel="noreferrer">
                        Manage or cancel subscription <ArrowRight size={15} />
                      </a>
                    )}
                  </div>
                </div>
              ) : (
                <div className="account-benefits">
                  <p>
                    You are currently on the <strong>Free</strong> plan: up to {account.free_max_tracks} songs
                    per playlist, keeping the latest two drops for {Math.round(account.free_retention_seconds / 60)} minutes.
                  </p>
                  <p className="account-pro-copy">Choose Starter, Pro, or Advanced to get a larger playlist limit.</p>
                  <Link className="account-upgrade" to="/pricing">
                    <Sparkles size={16} />
                    Compare plans
                    <ArrowRight size={16} />
                  </Link>
                </div>
              )}
              {error && <p className="account-error" role="alert">{error}</p>}
              <div className="account-actions">
                <Link to="/" className="account-primary-link">Open my library <ArrowRight size={15} /></Link>
                <button className="account-text-button" type="button" onClick={() => void handleLogout()} disabled={busy}>
                  Sign out
                </button>
              </div>
            </>
          ) : (
            <form className="account-form" onSubmit={(event) => void handleSubmit(event)}>
              <label>
                Email address
                <input type="email" value={email} autoComplete="email" required onChange={(event) => setEmail(event.target.value)} />
              </label>
              <label>
                Password
                <input
                  type="password"
                  value={password}
                  autoComplete={registerMode ? "new-password" : "current-password"}
                  minLength={registerMode ? 10 : undefined}
                  required
                  onChange={(event) => setPassword(event.target.value)}
                />
              </label>
              {registerMode && <p className="account-muted">Use at least 10 characters.</p>}
              {error && <p className="account-error" role="alert">{error}</p>}
              <button className="account-upgrade" type="submit" disabled={busy}>
                {busy ? <LoaderCircle className="spin" size={16} /> : null}
                {registerMode ? "Create free account" : "Sign in"}
                {!busy && <ArrowRight size={16} />}
              </button>
              <button
                className="account-text-button account-mode-button"
                type="button"
                onClick={() => {
                  setRegisterMode((value) => !value);
                  setError("");
                }}
              >
                {registerMode ? "Already have an account? Sign in" : "New here? Create a free account"}
              </button>
            </form>
          )}
        </div>
      </div>
    </section>
  );
}
