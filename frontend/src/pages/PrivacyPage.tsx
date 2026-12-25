import { Link } from "react-router-dom";

export function PrivacyPage() {
  return (
    <article className="legal-page">
      <p className="eyebrow">PlaylistDrop</p>
      <h1>Privacy Policy</h1>
      <p className="legal-updated">Last updated December 25, 2026</p>

      <p>
        Benjie Edroso operates PlaylistDrop. This policy explains what information the
        service uses and how it is handled.
      </p>

      <h2>Information we use</h2>
      <p>
        PlaylistDrop has no user accounts and does not collect your email address. We store
        the playlist links and related job information you submit, and basic technical logs
        such as IP address to operate, troubleshoot, and secure the service. PlaylistDrop
        stores generated audio files temporarily so you can download them.
      </p>

      <h2>Payments and service providers</h2>
      <p>
        PlaylistDrop does not process payments. If you choose to donate through the Buy Me
        a Coffee button, you are taken to Buy Me a Coffee, which handles the payment and its
        own privacy practices; we do not receive your card or wallet details. If you choose
        to donate via GCash, you send the payment through your own GCash app using the QR
        code shown on the site; we do not receive or store your GCash account details. Our
        hosting provider is Fly.io. Spotify and YouTube may receive requests needed to
        retrieve playlist information and locate matched audio.
      </p>

      <h2>Retention</h2>
      <p>
        Generated files are automatically deleted after a short retention window, and we
        keep at most the most recent drops while they remain within that window. We do not
        keep account information because there are no accounts. We do not sell your
        personal information.
      </p>

      <h2>Your choices</h2>
      <p>
        You may ask to access, correct, or delete your personal information. You may also
        complain to your privacy regulator. Contact us at{" "}
        <a href="mailto:benjie.edroso@gmail.com">benjie.edroso@gmail.com</a>.
      </p>
      <Link className="legal-back" to="/">Back to PlaylistDrop</Link>
    </article>
  );
}
