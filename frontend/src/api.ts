import type { ChatReply, History, Member, Report, ResultInput, TestInfo } from "./types";

// Fetch JSON from the API and turn error responses into readable Error messages.
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      /* keep the default message */
    }
    throw new Error(message);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const api = {
  config: () => request<{ ai_available: boolean }>("/config"),
  tests: () => request<TestInfo[]>("/tests"),
  members: () => request<Member[]>("/members"),
  addMember: (m: { name: string; relation: string | null; sex: string | null; dob: string | null }) =>
    request<{ id: number }>("/members", { method: "POST", ...json(m) }),
  deleteMember: (id: number) => request<void>(`/members/${id}`, { method: "DELETE" }),
  reports: (memberId: number) => request<Report[]>(`/members/${memberId}/reports`),
  addReport: (
    memberId: number,
    body: { report_date: string; lab_name: string | null; results: ResultInput[]; allow_implausible: boolean },
  ) => request<{ id: number }>(`/members/${memberId}/reports`, { method: "POST", ...json(body) }),
  deleteReport: (id: number) => request<void>(`/reports/${id}`, { method: "DELETE" }),
  history: (memberId: number) => request<History>(`/members/${memberId}/history`),
  chat: (
    memberId: number,
    body: { question: string; use_ai: boolean; prior_intents: string[]; prior_tests: string[] },
  ) => request<ChatReply>(`/members/${memberId}/chat`, { method: "POST", ...json(body) }),
};
