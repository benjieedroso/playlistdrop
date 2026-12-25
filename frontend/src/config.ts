/**
 * Buy Me a Coffee page for the developer.
 *
 * Override at build time with VITE_BUY_ME_A_COFFEE_URL if your handle differs.
 */
export const BUY_ME_A_COFFEE_URL =
  (import.meta.env.VITE_BUY_ME_A_COFFEE_URL as string | undefined)?.trim() ||
  "https://buymeacoffee.com/benjieedroz";
