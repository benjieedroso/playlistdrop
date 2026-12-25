import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { QrCode, X } from "lucide-react";
import { cx } from "../utils";

interface GcashDonateButtonProps {
  compact?: boolean;
  short?: boolean;
}

const GCASH_QR_IMAGE = "/gcash-qr.jpg";

export function GcashDonateButton({ compact = false, short = false }: GcashDonateButtonProps) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const focusTimer = window.setTimeout(() => closeRef.current?.focus(), 30);
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      window.clearTimeout(focusTimer);
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;
      triggerRef.current?.focus();
    };
  }, [open]);

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={cx("gcash-button", compact && "gcash-button-compact")}
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        aria-label="Donate via GCash"
      >
        <QrCode size={compact ? 14 : 16} aria-hidden="true" />
        <span>{short ? "GCash" : "Donate via GCash"}</span>
      </button>

      {open &&
        createPortal(
          <div
            className="dialog-backdrop"
            onMouseDown={(event) => {
              if (event.target === event.currentTarget) setOpen(false);
            }}
          >
            <div
              className="gcash-dialog"
              role="dialog"
              aria-modal="true"
              aria-labelledby="gcash-dialog-title"
            >
              <div className="gcash-dialog-head">
                <div>
                  <p className="gcash-kicker">Support the developer</p>
                  <h2 id="gcash-dialog-title">Donate via GCash</h2>
                </div>
                <button
                  ref={closeRef}
                  type="button"
                  className="icon-btn gcash-close"
                  onClick={() => setOpen(false)}
                  aria-label="Close GCash donation modal"
                >
                  <X size={18} aria-hidden="true" />
                </button>
              </div>
              <p className="gcash-note">
                Scan this QR code with your GCash app to send a donation. Transfer fees may apply.
              </p>
              <div className="gcash-qr-frame">
                <a
                  href={GCASH_QR_IMAGE}
                  target="_blank"
                  rel="noopener noreferrer"
                  title="Open the GCash QR image in a new tab"
                >
                  <img
                    src={GCASH_QR_IMAGE}
                    alt="GCash QR code for sending a donation to the developer"
                    width={1170}
                    height={2259}
                  />
                </a>
              </div>
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}
