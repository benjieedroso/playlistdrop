import { Link } from "react-router-dom";

export function TermsPage() {
  return (
    <article className="legal-page">
      <p className="eyebrow">PlaylistDrop</p>
      <h1>Terms of Service</h1>
      <p className="legal-updated">Last updated December 25, 2026</p>

      <p>
        PlaylistDrop is operated by Benjie Edroso. The service lets you submit a public
        Spotify playlist link, then provides matched audio converted to tagged MP3 files
        for download. No account is required.
      </p>

      <h2>Your use of the service</h2>
      <p>
        You may use PlaylistDrop only for content you own or are licensed and legally
        entitled to access, download, convert, and use. You are responsible for ensuring
        that your use complies with applicable law and the terms of the services you use.
        We may block use of the service if these rules are broken or the service is misused.
      </p>

      <h2>Donations</h2>
      <p>
        PlaylistDrop is free to use. You can optionally support the developer through the
        Buy Me a Coffee button or by sending a GCash donation using the QR code shown on
        the site. Donations are voluntary, do not purchase any goods or services, and are
        handled by Buy Me a Coffee or GCash under their own terms. We do not receive or
        store your payment details.
      </p>

      <h2>Availability and liability</h2>
      <p>
        PlaylistDrop is provided “as is” to the extent permitted by law. We do not promise
        that every playlist track will have a match or that the service will always be
        available. These terms do not limit rights that cannot be limited by law.
      </p>

      <h2>Contact</h2>
      <p>
        Questions about these terms? Email <a href="mailto:benjie.edroso@gmail.com">benjie.edroso@gmail.com</a>.
      </p>
      <Link className="legal-back" to="/">Back to PlaylistDrop</Link>
    </article>
  );
}
