import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, Check, LoaderCircle, Sparkles } from "lucide-react";
import {
  initializePaddle,
  type Environments,
  type Paddle,
  type PricePreviewParams,
  type PricePreviewResponse,
} from "@paddle/paddle-js";
import { useAccount } from "../AccountContext";
import { api, errorMessage, planLabel } from "../api";
import { pricingTiers } from "../pricingTiers";

type PriceTotals = Record<string, string>;

function readFormattedTotals(response: PricePreviewResponse): PriceTotals {
  return response.data.details.lineItems.reduce<PriceTotals>((totals, item) => {
    totals[item.price.id] = item.formattedTotals.total;
    return totals;
  }, {});
}

export function PricingPage() {
  const navigate = useNavigate();
  const { account, loading: accountLoading, refresh } = useAccount();
  const [paddle, setPaddle] = useState<Paddle>();
  const [pricingContext, setPricingContext] = useState<Awaited<ReturnType<typeof api.pricingContext>>>();
  const [formattedTotals, setFormattedTotals] = useState<PriceTotals>({});
  const [loading, setLoading] = useState(true);
  const [opening, setOpening] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const controller = new AbortController();

    async function initialize() {
      try {
        const [context] = await Promise.all([
          api.pricingContext(controller.signal),
          refresh(controller.signal).catch(() => null),
        ]);
        if (context.environment !== "sandbox" && context.environment !== "production") {
          throw new Error("PADDLE_ENVIRONMENT must be set to production or sandbox.");
        }
        const expectedPrefix = context.environment === "production" ? "live_" : "test_";
        if (!context.client_token.startsWith(expectedPrefix)) {
          const label = context.environment === "production" ? "live" : "Sandbox";
          throw new Error(`Paddle ${label} requires a client-side token starting with ${expectedPrefix}.`);
        }
        const missingPrice = pricingTiers.some((tier) =>
          !context.price_ids[tier.id].month,
        );
        if (missingPrice) {
          const label = context.environment === "production" ? "live" : "Sandbox";
          throw new Error(`Set the three monthly Paddle ${label} price IDs in the server environment.`);
        }

        const paddleInstance = await initializePaddle({
          token: context.client_token,
          environment: context.environment as Environments,
        });
        if (!paddleInstance) throw new Error("Paddle.js did not initialize.");
        if (!active) return;
        setPaddle(paddleInstance);
        setPricingContext(context);

        const pricePreviewParams: PricePreviewParams = {
          items: pricingTiers.flatMap((tier) => [
            { priceId: context.price_ids[tier.id].month, quantity: 1 },
          ]),
          ...(context.country ? { address: { countryCode: context.country } } : {}),
        };
        const preview = await paddleInstance.PricePreview(pricePreviewParams);
        if (active) setFormattedTotals(readFormattedTotals(preview));
      } catch (reason) {
        if (active && !controller.signal.aborted) setError(errorMessage(reason));
      } finally {
        if (active) setLoading(false);
      }
    }

    void initialize();
    return () => {
      active = false;
      controller.abort();
    };
  }, [refresh]);

  function subscribe(priceId: string, tierId: "starter" | "pro" | "advanced", tierName: string) {
    if (!account) {
      navigate("/account");
      return;
    }
    if (account.plan_code === tierId) {
      return;
    }
    if (account.is_pro) {
      navigate("/account");
      return;
    }
    if (!paddle) {
      setError("Paddle Checkout is not ready. Refresh the page and try again.");
      return;
    }
    setOpening(tierName);
    setError("");
    try {
      paddle.Checkout.open({
        items: [{ priceId, quantity: 1 }],
        customer: { email: account.email },
        customData: account.paddle.custom_data,
        settings: {
          displayMode: "overlay",
          variant: "one-page",
          successUrl: `${window.location.origin}/welcome`,
        },
      });
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setOpening("");
    }
  }

  const currentPlanCode = account?.plan_code ?? null;
  const isFreeCurrent = account?.plan_code === "free";
  const hasPaidPlan = Boolean(account?.is_pro);
  const freeMaxTracks = account?.free_max_tracks ?? 10;

  return (
    <section className="pricing-page" aria-labelledby="pricing-title">
      <div className="container pricing-container">
        <div className="pricing-heading">
          <span className="pricing-kicker"><Sparkles size={15} /> PlaylistDrop plans</span>
          <h1 id="pricing-title">Pick the room your playlists need.</h1>
          <p>Prices are localized by Paddle for your checkout country.</p>
        </div>

        {account && (
          <div className="pricing-current-banner" role="status">
            <div>
              <span className="pricing-current-label">Current plan</span>
              <strong>
                {planLabel(account.plan_code)}
                <span className="pricing-current-meta">
                  {" "}· Up to {account.max_tracks} songs per playlist
                  {account.is_pro && account.subscription_period_end
                    ? ` · Renews/ends ${new Date(account.subscription_period_end).toLocaleDateString()}`
                    : ""}
                </span>
              </strong>
            </div>
            <Link to="/account" className="pricing-current-action">
              Manage account <ArrowRight size={14} />
            </Link>
          </div>
        )}

        {pricingContext?.country && <p className="pricing-country">Showing prices for {pricingContext.country}</p>}
        {error && <p className="pricing-error" role="alert">{error}</p>}

        <div className="pricing-grid pricing-grid-four">
          <article
            className={`pricing-card ${isFreeCurrent ? "pricing-card-current" : ""}`}
            key="free"
          >
            {isFreeCurrent && <span className="pricing-current-badge">Current plan</span>}
            <h2>Free</h2>
            <p className="pricing-description">Try PlaylistDrop with smaller playlists.</p>
            <p className="pricing-price">
              $0
              <span>/month</span>
            </p>
            <ul>
              <li><Check size={16} aria-hidden="true" /> Up to {freeMaxTracks} songs per playlist</li>
              <li><Check size={16} aria-hidden="true" /> Tagged MP3 downloads</li>
              <li><Check size={16} aria-hidden="true" /> Individual files or ZIP</li>
            </ul>
            {account ? (
              <button
                className="pricing-subscribe pricing-subscribe-muted"
                type="button"
                disabled
              >
                {isFreeCurrent ? "Current plan" : "Included in your plan"}
              </button>
            ) : (
              <Link className="pricing-subscribe pricing-subscribe-muted" to="/account">
                Start free
                <ArrowRight size={16} />
              </Link>
            )}
          </article>

          {pricingTiers.map((tier) => {
            const priceId = pricingContext?.price_ids[tier.id].month ?? "";
            const total = formattedTotals[priceId];
            const isCurrent = currentPlanCode === tier.id;
            const tierMaxTracks = account
              ? tier.id === "starter"
                ? account.starter_max_tracks
                : tier.id === "pro"
                  ? account.pro_max_tracks
                  : account.advanced_max_tracks
              : tier.id === "starter"
                ? 50
                : tier.id === "pro"
                  ? 100
                  : 200;
            const features = [
              `Up to ${tierMaxTracks} songs per playlist`,
              ...tier.features.slice(1),
            ];
            const buttonDisabled =
              isCurrent ||
              accountLoading ||
              (!hasPaidPlan && (loading || !total || opening !== ""));

            return (
              <article
                className={`pricing-card ${tier.name === "Pro" && !isCurrent ? "pricing-card-featured" : ""} ${isCurrent ? "pricing-card-current" : ""}`}
                key={tier.name}
              >
                {isCurrent ? (
                  <span className="pricing-current-badge">Current plan</span>
                ) : tier.name === "Pro" ? (
                  <span className="pricing-popular">Popular</span>
                ) : null}
                <h2>{tier.name}</h2>
                <p className="pricing-description">{tier.description}</p>
                <p className="pricing-price">
                  {loading ? <LoaderCircle className="spin" size={19} aria-label="Loading price" /> : total ?? "Price unavailable"}
                  <span>/month</span>
                </p>
                <ul>
                  {features.map((feature) => (
                    <li key={feature}><Check size={16} aria-hidden="true" /> {feature}</li>
                  ))}
                </ul>
                {isCurrent ? (
                  <button
                    className="pricing-subscribe pricing-subscribe-muted"
                    type="button"
                    disabled
                  >
                    Current plan
                  </button>
                ) : hasPaidPlan ? (
                  <Link className="pricing-subscribe pricing-subscribe-muted" to="/account">
                    Manage in account
                    <ArrowRight size={16} />
                  </Link>
                ) : (
                  <button
                    className="pricing-subscribe"
                    type="button"
                    disabled={buttonDisabled}
                    onClick={() => subscribe(priceId, tier.id, tier.name)}
                  >
                    {opening === tier.name ? <LoaderCircle className="spin" size={16} /> : null}
                    {account ? `Upgrade to ${tier.name}` : "Sign in to subscribe"}
                    {opening !== tier.name && <ArrowRight size={16} />}
                  </button>
                )}
              </article>
            );
          })}
        </div>
        <p className="pricing-footnote">
          Paddle calculates the checkout total, including applicable taxes. Your purchase is
          linked to your PlaylistDrop account.
        </p>
        <p className="pricing-account-link">Already subscribed? <Link to="/account">Manage your account</Link></p>
      </div>
    </section>
  );
}
