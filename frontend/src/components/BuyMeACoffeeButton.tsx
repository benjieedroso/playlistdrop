import { Coffee } from "lucide-react";
import { BUY_ME_A_COFFEE_URL } from "../config";
import { cx } from "../utils";

export function BuyMeACoffeeButton({ compact = false }: { compact?: boolean }) {
  return (
    <a
      className={cx("bmc-button", compact && "bmc-button-compact")}
      href={BUY_ME_A_COFFEE_URL}
      target="_blank"
      rel="noopener noreferrer"
      aria-label="Support the developer with Buy Me a Coffee"
    >
      <Coffee size={compact ? 14 : 16} aria-hidden="true" />
      <span>Buy me a coffee</span>
    </a>
  );
}
