import { useState } from "react";
import { api } from "../api";
import type { Member } from "../types";

const RELATIONS = ["Self", "Spouse", "Parent", "Child", "Sibling", "Other"];
const SEX = ["", "Female", "Male", "Other"];
const input = "w-full rounded-md border border-line bg-white px-2.5 py-1.5 text-sm outline-none focus:border-brand";

interface Props {
  members: Member[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  onChanged: (message: string, selectId?: number) => void;
  onError: (message: string) => void;
}

// Sidebar to add, pick and delete family members.
export default function Sidebar({ members, selectedId, onSelect, onChanged, onError }: Props) {
  const [name, setName] = useState("");
  const [relation, setRelation] = useState(RELATIONS[0]);
  const [sex, setSex] = useState("");
  const [dob, setDob] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const selected = members.find((m) => m.id === selectedId);

  // Validate and create a new family member.
  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return onError("Name is required.");
    try {
      const { id } = await api.addMember({ name, relation, sex: sex || null, dob: dob || null });
      setName("");
      setDob("");
      onChanged(`Added ${name.trim()}.`, id);
    } catch (err) {
      onError((err as Error).message);
    }
  }

  // Delete the selected member after the confirm checkbox is ticked.
  async function remove() {
    if (!selected) return;
    try {
      await api.deleteMember(selected.id);
      setConfirmDelete(false);
      onChanged("Person and their reports deleted.");
    } catch (err) {
      onError((err as Error).message);
    }
  }

  return (
    <aside className="flex w-full flex-col gap-6 border-line bg-white p-5 md:w-72 md:border-r">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-brand-dark">labx</h1>
        <p className="text-xs text-muted">Lab report explainer</p>
      </div>

      <section>
        <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Family</h2>
        {members.length === 0 ? (
          <p className="text-sm text-muted">Add a person to begin.</p>
        ) : (
          <ul className="space-y-1">
            {members.map((m) => (
              <li key={m.id}>
                <button
                  onClick={() => {
                    onSelect(m.id);
                    setConfirmDelete(false);
                  }}
                  className={`w-full rounded-md px-3 py-2 text-left text-sm transition ${
                    m.id === selectedId ? "bg-brand text-white" : "hover:bg-paper"
                  }`}
                >
                  <span className="font-medium">{m.name}</span>
                  {m.relation && <span className="ml-1 opacity-70">· {m.relation}</span>}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <form onSubmit={add} className="space-y-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">Add person</h2>
        <input className={input} placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} />
        <select className={input} value={relation} onChange={(e) => setRelation(e.target.value)}>
          {RELATIONS.map((r) => (
            <option key={r}>{r}</option>
          ))}
        </select>
        <select className={input} value={sex} onChange={(e) => setSex(e.target.value)}>
          {SEX.map((s) => (
            <option key={s} value={s}>
              {s || "Sex (optional)"}
            </option>
          ))}
        </select>
        <input
          className={input}
          type="date"
          max={new Date().toISOString().slice(0, 10)}
          value={dob}
          onChange={(e) => setDob(e.target.value)}
          aria-label="Date of birth (optional)"
        />
        <button className="w-full rounded-md bg-brand px-3 py-2 text-sm font-medium text-white hover:bg-brand-dark">
          Add person
        </button>
      </form>

      {selected && (
        <details className="rounded-md border border-line p-3 text-sm">
          <summary className="cursor-pointer text-muted">Delete this person</summary>
          <p className="mt-2 text-xs text-muted">Deletes {selected.name} and all of their reports.</p>
          <label className="mt-2 flex items-center gap-2 text-xs">
            <input type="checkbox" checked={confirmDelete} onChange={(e) => setConfirmDelete(e.target.checked)} />I
            understand
          </label>
          <button
            disabled={!confirmDelete}
            onClick={remove}
            className="mt-2 w-full rounded-md bg-red-600 px-3 py-1.5 text-white disabled:opacity-40"
          >
            Delete person
          </button>
        </details>
      )}
    </aside>
  );
}
