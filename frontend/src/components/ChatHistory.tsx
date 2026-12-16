import { useEffect, useState } from "react";
import { api } from "../api";
import type { SavedChat } from "../types";

interface Props {
  memberId: number;
  onContinue: (chatId: number) => void;
}

export default function ChatHistory({ memberId, onContinue }: Props) {
  const [chats, setChats] = useState<SavedChat[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    api.chats(memberId)
      .then((savedChats) => {
        if (active) setChats(savedChats);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [memberId]);

  return (
    <section className="space-y-4">
      <h3 className="text-lg font-semibold">Saved chats</h3>
      {loading && <p role="status" className="text-sm text-muted">Loading chat history...</p>}
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {!loading && !error && chats.length === 0 && (
        <p className="text-sm text-muted">No saved chats yet. Start one from the Ask tab.</p>
      )}
      {!loading && !error && chats.length > 0 && (
        <ul className="space-y-2">
          {chats.map((chat) => (
            <li
              key={chat.id}
              className="flex items-center justify-between gap-4 rounded-lg border border-line bg-white p-4"
            >
              <div className="min-w-0">
                <p className="truncate font-medium">{chat.title || "New chat"}</p>
                <p className="text-xs text-muted">
                  {chat.n_messages} {chat.n_messages === 1 ? "message" : "messages"}
                </p>
              </div>
              <button
                className="shrink-0 rounded-md border border-line px-3 py-1.5 text-sm hover:border-brand"
                onClick={() => onContinue(chat.id)}
              >
                Continue
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
