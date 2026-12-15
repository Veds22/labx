// Shared types mirroring the FastAPI responses.

export type Tier = "normal" | "mild" | "marked" | "see_doctor_promptly" | "unknown_range";

export interface Member {
  id: number;
  name: string;
  relation: string | null;
  sex: string | null;
  dob: string | null;
}

export interface TestInfo {
  id: string;
  name: string;
  unit_variants: string[];
}

export interface ResultRow {
  id: number;
  test_id: string;
  value: number;
  unit: string | null;
  ref_low: number | null;
  ref_high: number | null;
  tier: Tier | null;
}

export interface Report {
  id: number;
  report_date: string;
  lab_name: string | null;
  source: string;
  n_results: number;
  results: ResultRow[];
}

export interface HistoryPoint {
  report_id: number;
  report_date: string;
  lab_name: string | null;
  value: number;
  unit: string | null;
  ref_low: number | null;
  ref_high: number | null;
  tier: Tier;
}

export type History = Record<string, HistoryPoint[]>;

export interface ResultInput {
  test_id: string;
  value: number;
  unit: string | null;
  ref_low: number | null;
  ref_high: number | null;
}

export interface ChatReply {
  kind: "answer" | "ask" | "refuse";
  text: string;
  mode: string;
  steps: string[];
  options: string[];
  intents: string[];
  tests: string[];
  member_id: number | null;
  ai_used: boolean;
  trace: string[];
}
