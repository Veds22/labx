import { useState } from "react";
import { api } from "../api";
import type { Family, Member } from "../types";

const RELATIONS = ["Self", "Spouse", "Parent", "Child", "Sibling", "Other"];
const SEX = ["", "Female", "Male", "Other"];
const input = "w-full rounded-md border border-line bg-white px-2.5 py-1.5 text-sm outline-none focus:border-brand";

interface Props {
  families: Family[];
  selectedFamilyId: number | null;
  onFamilySelect: (id: number) => void;
  onChanged: (message: string, familyId?: number | null, memberId?: number) => void;
  members: Member[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  onError: (message: string) => void;
}

// Sidebar to select a family, then add, pick and delete its members.
export default function Sidebar({
  families,
  selectedFamilyId,
  onFamilySelect,
  members,
  selectedId,
  onSelect,
  onChanged,
  onError,
}: Props) {
  const [familyName, setFamilyName] = useState("");
  const [name, setName] = useState("");
  const [relation, setRelation] = useState(RELATIONS[0]);
  const [sex, setSex] = useState("");
  const [dob, setDob] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmDeleteFamily, setConfirmDeleteFamily] = useState(false);
  const selectedFamily = families.find((family) => family.id === selectedFamilyId);
  const selected = members.find((m) => m.id === selectedId);

  async function addFamily(e: React.FormEvent) {
    e.preventDefault();
    if (!familyName.trim()) return onError("Family name is required.");
    try {
      const { id } = await api.addFamily(familyName);
      onChanged(`Created family ${familyName.trim()}.`, id);
      setFamilyName("");
    } catch (err) {
      onError((err as Error).message);
    }
  }

  async function removeFamily() {
    if (!selectedFamily) return;
    try {
      await api.deleteFamily(selectedFamily.id);
      setConfirmDeleteFamily(false);
      onChanged(`Deleted ${selectedFamily.name} and its members, reports and chats.`, null);
    } catch (err) {
      onError((err as Error).message);
    }
  }

  // Validate and create a new family member.
  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (selectedFamilyId === null) return onError("Choose a family first.");
    if (!name.trim()) return onError("Name is required.");
    try {
      const { id } = await api.addFamilyMember(selectedFamilyId, {
        name,
        relation,
        sex: sex || null,
        dob: dob || null,
      });
      setName("");
      setDob("");
      onChanged(`Added ${name.trim()}.`, undefined, id);
    } catch (err) {
      onError((err as Error).message);
    }
  }

  // Delete the selected member after the confirm checkbox is ticked.
  async function remove() {
    if (!selected || selectedFamilyId === null) return;
    try {
      await api.deleteMember(selectedFamilyId, selected.id);
      setConfirmDelete(false);
      onChanged("Person, reports and chats deleted.");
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
        <select
          className={input}
          value={selectedFamilyId ?? ""}
          aria-label="Select family"
          onChange={(e) => {
            const id = Number(e.target.value);
            if (id) onFamilySelect(id);
            setConfirmDeleteFamily(false);
            setConfirmDelete(false);
          }}
        >
          <option value="" disabled>Select family</option>
          {families.map((family) => (
            <option key={family.id} value={family.id}>{family.name}</option>
          ))}
        </select>
      </section>

      <form onSubmit={addFamily} className="space-y-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">Add family</h2>
        <input
          className={input}
          placeholder="Family name"
          value={familyName}
          onChange={(e) => setFamilyName(e.target.value)}
        />
        <button className="w-full rounded-md border border-line px-3 py-2 text-sm hover:border-brand">
          Add family
        </button>
      </form>

      {selectedFamily && (
        <section>
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">
            Family member
          </h2>
          <select
            className={input}
            value={selectedId ?? ""}
            aria-label="Select family member"
            onChange={(e) => {
              const id = Number(e.target.value);
              if (id) onSelect(id);
              setConfirmDelete(false);
            }}
          >
            <option value="" disabled>Select a member</option>
            {members.map((member) => (
              <option key={member.id} value={member.id}>
                {member.name}{member.relation ? ` · ${member.relation}` : ""}
              </option>
            ))}
          </select>
          {members.length === 0 && (
            <p className="mt-1 text-xs text-muted">Add a member to this family to continue.</p>
          )}
        </section>
      )}

      <form onSubmit={add} className="space-y-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">Add family member</h2>
        <input
          className={input}
          placeholder="Name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          disabled={!selectedFamily}
        />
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
          disabled={!selectedFamily}
        />
        <button
          disabled={!selectedFamily}
          className="w-full rounded-md bg-brand px-3 py-2 text-sm font-medium text-white hover:bg-brand-dark disabled:opacity-40"
        >
          Add family member
        </button>
      </form>

      {selectedFamily && (
        <details className="rounded-md border border-line p-3 text-sm">
          <summary className="cursor-pointer text-muted">Delete this family</summary>
          <p className="mt-2 text-xs text-muted">
            Deletes {selectedFamily.name}, its members, reports and chats.
          </p>
          <label className="mt-2 flex items-center gap-2 text-xs">
            <input
              type="checkbox"
              checked={confirmDeleteFamily}
              onChange={(e) => setConfirmDeleteFamily(e.target.checked)}
            />
            I understand
          </label>
          <button
            disabled={!confirmDeleteFamily}
            onClick={removeFamily}
            className="mt-2 w-full rounded-md bg-red-600 px-3 py-1.5 text-white disabled:opacity-40"
          >
            Delete family
          </button>
        </details>
      )}

      {selected && (
        <details className="rounded-md border border-line p-3 text-sm">
          <summary className="cursor-pointer text-muted">Delete this person</summary>
          <p className="mt-2 text-xs text-muted">
            Deletes {selected.name}, their reports and chats.
          </p>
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
