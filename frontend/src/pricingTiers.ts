export interface Tier {
  id: "starter" | "pro" | "advanced";
  name: "Starter" | "Pro" | "Advanced";
  description: string;
  features: string[];
}

export const pricingTiers: Tier[] = [
  {
    id: "starter",
    name: "Starter",
    description: "For shorter playlists and a simple start.",
    features: ["Up to 50 songs per playlist", "Tagged MP3 downloads", "Individual files or ZIP"],
  },
  {
    id: "pro",
    name: "Pro",
    description: "More room for the playlists you love.",
    features: ["Up to 100 songs per playlist", "Tagged MP3 downloads", "Individual files or ZIP"],
  },
  {
    id: "advanced",
    name: "Advanced",
    description: "The full PlaylistDrop playlist limit.",
    features: ["Up to 200 songs per playlist", "Tagged MP3 downloads", "Individual files or ZIP"],
  },
];
