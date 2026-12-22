import { useState, type FormEvent, type RefObject } from "react";
import {
  ArrowDownToLine,
  CheckCircle2,
  ClipboardPaste,
  Link2,
  ListMusic,
  LoaderCircle,
  Sparkles,
  X,
} from "lucide-react";
import { cx, extractPlaylistId, looksLikePlaylistInput } from "../utils";
import { useToast } from "./Toast";

interface UrlFormProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onSample: () => void;
  loading: boolean;
  error: string | null;
  inputRef: RefObject<HTMLInputElement | null>;
}

export function UrlForm({
  value,
  onChange,
  onSubmit,
  onSample,
  loading,
  error,
  inputRef,
}: UrlFormProps) {
  const { pushToast } = useToast();
  const [pasting, setPasting] = useState(false);
  const trimmed = value.trim();
  const valid = looksLikePlaylistInput(trimmed);
  const canSubmit = valid && !loading;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (canSubmit) onSubmit();
  };

  const handlePaste = async () => {
    setPasting(true);
    try {
      if (!navigator.clipboard?.readText) {
        throw new Error("Clipboard API unavailable");
      }
      const text = await navigator.clipboard.readText();
      if (!text.trim()) {
        pushToast("Your clipboard is empty. Copy a Spotify playlist link first.", "info");
        inputRef.current?.focus();
        return;
      }
      const id = extractPlaylistId(text);
      onChange(id ? `https://open.spotify.com/playlist/${id}` : text.trim());
      pushToast(
        id ? "Playlist link pasted. Hit “Get tracks”." : "Pasted — but that doesn't look like a Spotify playlist link.",
        id ? "success" : "info",
      );
      inputRef.current?.focus();
    } catch {
      pushToast("Clipboard access was blocked. Click the box and paste with Ctrl+V (or ⌘V).", "info");
      inputRef.current?.focus();
    } finally {
      setPasting(false);
    }
  };

  let helper: { text: string; tone: "neutral" | "ok" | "warn" };
  if (!trimmed) {
    helper = { text: "Public playlists only · No login · Nothing leaves this machine", tone: "neutral" };
  } else if (valid) {
    helper = { text: "Playlist link detected — ready when you are.", tone: "ok" };
  } else {
    helper = {
      text: "That doesn't look like a playlist link yet. It should contain open.spotify.com/playlist/…",
      tone: "warn",
    };
  }

  return (
    <div className="url-block">
      <form className={cx("url-form", error && "has-error")} onSubmit={handleSubmit} noValidate>
        <div className={cx("url-field", trimmed && !valid && "is-warn")}>
          <ListMusic className="url-field-icon" size={20} aria-hidden="true" />
          <input
            ref={inputRef}
            id="playlist-url"
            name="playlist-url"
            type="text"
            inputMode="url"
            autoComplete="off"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
            placeholder="Paste a Spotify playlist link…"
            aria-label="Spotify playlist link"
            aria-describedby="url-helper"
            aria-invalid={Boolean(trimmed && !valid)}
            value={value}
            onChange={(event) => onChange(event.target.value)}
            disabled={loading}
          />
          {value && !loading && (
            <button
              type="button"
              className="url-clear"
              onClick={() => {
                onChange("");
                inputRef.current?.focus();
              }}
              aria-label="Clear link"
            >
              <X size={16} />
            </button>
          )}
          <button
            type="button"
            className="url-paste"
            onClick={handlePaste}
            disabled={loading || pasting}
          >
            <ClipboardPaste size={15} aria-hidden="true" />
            Paste
          </button>
        </div>
        <button type="submit" className="btn btn-primary url-submit" disabled={!canSubmit}>
          {loading ? (
            <LoaderCircle size={19} className="spin" aria-hidden="true" />
          ) : (
            <ArrowDownToLine size={19} aria-hidden="true" />
          )}
          {loading ? "Reading playlist…" : "Get tracks"}
        </button>
      </form>

      <div className="url-feedback" aria-live="polite">
        {error ? (
          <p className="url-error" role="alert">
            <X size={15} aria-hidden="true" />
            <span>{error}</span>
          </p>
        ) : (
          <p id="url-helper" className={cx("url-helper", `url-helper-${helper.tone}`)}>
            {helper.tone === "ok" && <CheckCircle2 size={15} aria-hidden="true" />}
            {helper.tone === "warn" && <Link2 size={15} aria-hidden="true" />}
            {helper.text}
          </p>
        )}
      </div>

      <div className="url-extras">
        <button type="button" className="sample-link" onClick={onSample} disabled={loading}>
          <Sparkles size={15} aria-hidden="true" />
          No link handy? Try a 3-song sample
        </button>
        <span className="url-extras-sep" aria-hidden="true" />
        <span className="url-extras-note">ZIP or individual MP3s</span>
      </div>
    </div>
  );
}
