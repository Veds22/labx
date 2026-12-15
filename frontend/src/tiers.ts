import type { Tier } from "./types";

// Display label, chart color and badge classes for each triage tier.
export const TIER: Record<Tier, { label: string; color: string; badge: string }> = {
  normal: { label: "Normal", color: "#2a9d8f", badge: "bg-emerald-50 text-emerald-800 ring-emerald-200" },
  mild: { label: "Mild", color: "#e9c46a", badge: "bg-yellow-50 text-yellow-800 ring-yellow-200" },
  marked: { label: "Marked", color: "#f4a261", badge: "bg-orange-50 text-orange-800 ring-orange-200" },
  see_doctor_promptly: {
    label: "See doctor promptly",
    color: "#d62828",
    badge: "bg-red-50 text-red-800 ring-red-200",
  },
  unknown_range: { label: "Unknown range", color: "#8d99ae", badge: "bg-slate-100 text-slate-700 ring-slate-200" },
};

// Format an optional number compactly, using "?" when missing.
export const fmt = (n: number | null | undefined): string => (n == null ? "?" : String(Number(n.toPrecision(6))));
