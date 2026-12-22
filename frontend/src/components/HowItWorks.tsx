import { AudioLines, FolderDown, Link2 } from "lucide-react";

const STEPS = [
  {
    number: "01",
    title: "Paste the link",
    body: "Open a public playlist in Spotify, hit Share → Copy link, then drop it into the box above. We read the title, cover, and every track in seconds.",
    icon: Link2,
    accent: "lime",
  },
  {
    number: "02",
    title: "We find the right audio",
    body: "Each song is matched to the best original recording on YouTube — not a cover or karaoke edit — then encoded to a 320 kbps MP3 and tagged with title, artist, track number, and cover art.",
    icon: AudioLines,
    accent: "coral",
  },
  {
    number: "03",
    title: "Take it offline",
    body: "Watch progress live, then download the whole playlist as one tidy ZIP or pick out individual MP3s. Your files stay on this machine.",
    icon: FolderDown,
    accent: "amber",
  },
];

export function HowItWorks() {
  return (
    <section className="how-section" id="how-it-works" aria-labelledby="how-title">
      <div className="section-head">
        <div>
          <p className="eyebrow">
            <span className="eyebrow-dot" aria-hidden="true" />
            How it works
          </p>
          <h2 className="section-title" id="how-title">
            From link to library in three beats.
          </h2>
        </div>
        <p className="section-sub">
          No account, no browser extension, no sketchy pop-ups. Just a clean pipeline from a
          Spotify link to files you can play anywhere.
        </p>
      </div>

      <div className="steps-grid">
        {STEPS.map((step) => {
          const Icon = step.icon;
          return (
            <article key={step.number} className={`step-card step-${step.accent}`}>
              <div className="step-top">
                <span className="step-number">{step.number}</span>
                <span className="step-icon">
                  <Icon size={22} aria-hidden="true" />
                </span>
              </div>
              <h3>{step.title}</h3>
              <p>{step.body}</p>
              <div className="step-decoration" aria-hidden="true">
                <i />
                <i />
                <i />
                <i />
                <i />
                <i />
                <i />
                <i />
                <i />
                <i />
                <i />
                <i />
              </div>
            </article>
          );
        })}
      </div>

      <div className="spec-strip" aria-label="Output quality and privacy">
        <div className="spec-item">
          <strong>320 kbps</strong>
          <span>MP3 audio quality</span>
        </div>
        <div className="spec-item">
          <strong>ID3 tags</strong>
          <span>Title, artist, album, artwork</span>
        </div>
        <div className="spec-item">
          <strong>1 ZIP or many</strong>
          <span>Download it your way</span>
        </div>
        <div className="spec-item">
          <strong>Local &amp; private</strong>
          <span>Files stay on your machine</span>
        </div>
      </div>
    </section>
  );
}
