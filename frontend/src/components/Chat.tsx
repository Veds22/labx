import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { ChatReply, ChatStreamEvent } from "../types";

const EXAMPLES = [
  "What was my latest ALT?",
  "What does my albumin mean and how has it changed?",
  "Give me an overview",
  "What should I ask my doctor?",
];
const MODE_TEXT: Record<string, string> = {
  direct: "Straightforward question: ran one lookup.",
  decomposed: "Compound question: split into simple steps.",
  ai_planned: "Unusual question: the AI planned the steps, the same safe tools ran them.",
  asked: "More information was needed, so I asked.",
  refused: "Not something I can answer; I gave the standard reply.",
};

type Msg = { role: "user" | "assistant"; text: string; reply?: ChatReply };

interface Props {
  memberId: number;
  chatId: number | null;
  onChatIdChange: (chatId: number | null) => void;
  aiAvailable: boolean;
}

// Chat tab: ask in plain language; the agent answers, splits the question up, or asks back.
export default function Chat({ memberId, chatId, onChatIdChange, aiAvailable }: Props) {
  const [messages, setMessages] = useState<Msg[]>([]);
  const [prior, setPrior] = useState<{ intents: string[]; tests: string[] }>({ intents: [], tests: [] });
  const [draft, setDraft] = useState("");
  const [useAi, setUseAi] = useState(import.meta.env.PROD);
  const [busy, setBusy] = useState(false);
  const [streamStatus, setStreamStatus] = useState("");
  const [loadingHistory, setLoadingHistory] = useState(chatId !== null);
  const [historyError, setHistoryError] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const abortController = useRef<AbortController | null>(null);

  useEffect(() => {
    if (chatId === null) return;
    let active = true;
    api.chatMessages(memberId, chatId)
      .then(({ messages: savedMessages }) => {
        if (!active) return;
        const restored = savedMessages.map((message) => ({
          role: message.role,
          text: message.content,
          reply: message.reply ?? undefined,
        }));
        setMessages(restored);
        const lastAnswered = [...restored].reverse().find(
          (message) => message.reply && message.reply.kind !== "refuse",
        );
        setPrior({
          intents: lastAnswered?.reply?.intents ?? [],
          tests: lastAnswered?.reply?.tests ?? [],
        });
      })
      .catch((err: Error) => {
        if (active) setHistoryError(err.message);
      })
      .finally(() => {
        if (active) setLoadingHistory(false);
      });
    return () => {
      active = false;
    };
  }, [memberId, chatId]);

  useEffect(() => () => abortController.current?.abort(), []);

  // Keep the newest message in view.
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  function updateLastAssistant(update: (message: Msg) => Msg) {
    setMessages((current) => {
      const index = current.length - 1;
      if (index < 0 || current[index].role !== "assistant") return current;
      const next = [...current];
      next[index] = update(current[index]);
      return next;
    });
  }

  // Send a question, then append the user and assistant messages and remember context for follow-ups.
  async function send(question: string) {
    const q = question.trim();
    if (!q || busy) return;
    setDraft("");
    setBusy(true);
    setStreamStatus("Preparing your answer...");
    setMessages((m) => [...m, { role: "user", text: q }, { role: "assistant", text: "" }]);
    const controller = new AbortController();
    abortController.current = controller;
    try {
      const { reply, chatId: savedChatId } = await api.streamChat(
        memberId,
        {
          question: q,
          chat_id: chatId,
          use_ai: useAi && aiAvailable,
          prior_intents: prior.intents,
          prior_tests: prior.tests,
        },
        controller.signal,
        async (event: ChatStreamEvent) => {
          if (event.type === "status") {
            setStreamStatus(event.text);
          } else if (event.type === "chunk" || event.type === "final_chunk") {
            if (event.type === "final_chunk") {
              await new Promise((resolve) => window.setTimeout(resolve, 20));
              if (controller.signal.aborted) return;
            }
            setStreamStatus("Receiving checked answer...");
            updateLastAssistant((message) => ({ ...message, text: message.text + event.text }));
          } else if (event.type === "done") {
            updateLastAssistant((message) => ({ ...message, text: event.reply.text, reply: event.reply }));
            setStreamStatus("");
          }
        },
      );
      if (reply.kind !== "refuse") setPrior({ intents: reply.intents, tests: reply.tests });
      onChatIdChange(savedChatId);
      updateLastAssistant((message) => ({ ...message, text: reply.text, reply }));
    } catch (err) {
      const stopped = controller.signal.aborted || (err instanceof Error && err.name === "AbortError");
      const message = err instanceof Error ? err.message : String(err);
      updateLastAssistant((current) => {
        let text: string;
        if (stopped) text = current.text ? `${current.text}\n\nStopped` : "Stopped";
        else if (current.text) text = `${current.text}\n\nResponse interrupted: ${message}`;
        else text = `Something went wrong: ${message}`;
        return { ...current, text };
      });
    } finally {
      if (abortController.current === controller) abortController.current = null;
      setBusy(false);
      setStreamStatus("");
    }
  }

  const last = messages[messages.length - 1]?.reply;

  return (
    <div className="flex h-[70vh] flex-col rounded-lg border border-line bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2 text-xs text-muted">
        <span>Answers come from your saved results and the sourced KB. Informational only.</span>
        <div className="flex items-center gap-3">
          <label className={`flex items-center gap-1.5 ${aiAvailable ? "" : "opacity-50"}`} title="Sends your question, saved values, and chat context to Groq">
            <input type="checkbox" disabled={!aiAvailable} checked={aiAvailable && useAi} onChange={(e) => setUseAi(e.target.checked)} />
            Use AI planner and wording
          </label>
          <button
            className="underline disabled:opacity-50"
            disabled={busy || chatId === null}
            onClick={() => onChatIdChange(null)}
          >
            New chat
          </button>
        </div>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {loadingHistory && (
          <p role="status" className="text-sm text-muted">Loading saved conversation...</p>
        )}
        {historyError && <p role="alert" className="text-sm text-red-700">{historyError}</p>}
        {messages.length === 0 && !loadingHistory && !historyError && (
          <div>
            <p className="mb-2 text-sm text-muted">Try one of these:</p>
            <div className="flex flex-wrap gap-2">
              {EXAMPLES.map((ex) => (
                <button key={ex} onClick={() => send(ex)} className="rounded-full border border-line px-3 py-1.5 text-sm hover:border-brand">{ex}</button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
            <div className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-sm ${m.role === "user" ? "bg-brand text-white" : "bg-paper"}`}>
              {m.text}
              {m.reply && (
                <details className="mt-2 text-xs text-muted">
                  <summary className="cursor-pointer">How I handled this</summary>
                  <p className="mt-1">{MODE_TEXT[m.reply.mode] ?? m.reply.mode}</p>
                  {m.reply.steps.length > 0 && <p>Steps: {m.reply.steps.join(", ")}</p>}
                  {m.reply.ai_used && <p>The wording was rewritten by AI and passed the safety check.</p>}
                  <p className="mt-1">{m.reply.trace.join(" → ")}</p>
                </details>
              )}
            </div>
          </div>
        ))}
        {last?.kind === "ask" && last.options.length > 0 && (
          <div>
            <p className="mb-2 text-sm text-muted">Pick one:</p>
            <div className="flex flex-wrap gap-2">
              {last.options.map((o) => (
                <button key={o} onClick={() => send(o)} className="rounded-full border border-line px-3 py-1.5 text-sm hover:border-brand">{o}</button>
              ))}
            </div>
          </div>
        )}
        {busy && <p role="status" aria-live="polite" className="text-sm text-muted">{streamStatus || "Working..."}</p>}
        <div ref={end} />
      </div>

      <form onSubmit={(e) => { e.preventDefault(); send(draft); }} className="flex gap-2 border-t border-line p-3">
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Ask about your results"
          className="flex-1 rounded-md border border-line px-3 py-2 text-sm outline-none focus:border-brand"
        />
        {busy ? (
          <button type="button" onClick={() => abortController.current?.abort()} className="rounded-md border border-line px-4 py-2 text-sm font-medium">
            Stop
          </button>
        ) : (
          <button type="submit" disabled={!draft.trim()} className="rounded-md bg-brand px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
            Send
          </button>
        )}
      </form>
    </div>
  );
}
