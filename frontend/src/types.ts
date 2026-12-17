// Shared types mirroring the FastAPI responses.

export type Tier = "normal" | "mild" | "marked" | "see_doctor_promptly" | "unknown_range";

export interface Member {
  id: number;
  name: string;
  relation: string | null;
  sex: string | null;
  dob: string | null;
}

export interface Family {
  id: number;
  name: string;
  n_members: number;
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

export interface ExtractedResult {
  raw_name: string;
  test_id: string | null;
  value: number | null;
  unit: string | null;
  ref_low: number | null;
  ref_high: number | null;
  low_confidence: boolean;
}

export interface ExtractedReport {
  report_date: string | null;
  lab_name: string | null;
  results: ExtractedResult[];
}

export interface PdfExtraction {
  report: ExtractedReport | null;
  error: string | null;
  trace: string[];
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

export interface SavedChat {
  id: number;
  title: string;
  n_messages: number;
}

export interface SavedChatMessage {
  id: number;
  chat_id: number;
  role: "user" | "assistant";
  content: string;
  reply: ChatReply | null;
}

export type ChatStreamEvent =
  | { type: "status"; text: string }
  | { type: "chunk"; text: string }
  | { type: "final_chunk"; text: string }
  | { type: "done"; reply: ChatReply; chat_id: number }
  | { type: "error"; message: string };
