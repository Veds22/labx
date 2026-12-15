import { TIER } from "../tiers";
import type { Tier } from "../types";

// Colored pill showing a result's triage tier.
export default function TierBadge({ tier }: { tier: Tier | null }) {
  if (!tier) return null;
  const t = TIER[tier];
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${t.badge}`}>
      {t.label}
    </span>
  );
}
