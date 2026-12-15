import type {
  ChatReply,
  ChatStreamEvent,
  History,
  Member,
  PdfExtraction,
  Report,
  ResultInput,
  TestInfo,
} from "./types";

async function errorMessage(res: Response): Promise<string> {
  let message = `Request failed (${res.status})`;
  try {
    const body = await res.json();
    if (typeof body.detail === "string") message = body.detail;
  } catch {
    /* keep the default message */
  }
  return message;
}

// Fetch JSON from the API and turn error responses into readable Error messages.
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    throw new Error(await errorMessage(res));
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const api = {
  config: () => request<{ ai_available: boolean; upload_max_mb: number }>("/config"),
  tests: () => request<TestInfo[]>("/tests"),
  members: () => request<Member[]>("/members"),
  addMember: (m: { name: string; relation: string | null; sex: string | null; dob: string | null }) =>
    request<{ id: number }>("/members", { method: "POST", ...json(m) }),
  deleteMember: (id: number) => request<void>(`/members/${id}`, { method: "DELETE" }),
  reports: (memberId: number) => request<Report[]>(`/members/${memberId}/reports`),
  addReport: (
    memberId: number,
    body: {
      report_date: string;
      lab_name: string | null;
      results: ResultInput[];
      allow_implausible: boolean;
      source?: "manual" | "pdf";
    },
  ) => request<{ id: number }>(`/members/${memberId}/reports`, { method: "POST", ...json(body) }),
  extractPdf: async (memberId: number, file: File, consent: boolean): Promise<PdfExtraction> => {
    const form = new FormData();
    form.append("file", file);
    form.append("consent", String(consent));
    const res = await fetch(`/api/members/${memberId}/reports/extract`, {
      method: "POST",
      body: form,
    });
    if (!res.ok) throw new Error(await errorMessage(res));
    return (await res.json()) as PdfExtraction;
  },
  deleteReport: (id: number) => request<void>(`/reports/${id}`, { method: "DELETE" }),
  history: (memberId: number) => request<History>(`/members/${memberId}/history`),
  chat: (
    memberId: number,
    body: { question: string; use_ai: boolean; prior_intents: string[]; prior_tests: string[] },
  ) => request<ChatReply>(`/members/${memberId}/chat`, { method: "POST", ...json(body) }),
  streamChat: async (
    memberId: number,
    body: { question: string; use_ai: boolean; prior_intents: string[]; prior_tests: string[] },
    onEvent: (event: ChatStreamEvent) => void,
  ): Promise<ChatReply> => {
    const res = await fetch(`/api/members/${memberId}/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(await errorMessage(res));
    if (!res.body) throw new Error("The browser cannot read the chat response stream.");

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let reply: ChatReply | null = null;
    const consume = (line: string) => {
      if (!line.trim()) return;
      const event = JSON.parse(line) as ChatStreamEvent;
      onEvent(event);
      if (event.type === "error") throw new Error(event.message);
      if (event.type === "done") reply = event.reply;
    };

    try {
      while (true) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const lines = buffer.split(/\r?\n/);
        buffer = lines.pop() ?? "";
        lines.forEach(consume);
        if (done) break;
      }
      if (buffer.trim()) consume(buffer);
    } finally {
      reader.releaseLock();
    }
    if (!reply) throw new Error("The chat response stream ended before it was complete.");
    return reply;
  },
};
