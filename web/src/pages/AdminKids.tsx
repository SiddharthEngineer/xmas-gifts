import { useState, type FormEvent } from "react";
import { api, type AdminFamily, type AdminKid } from "../api";
import { personLabel } from "./adminRoster";

/** Runs an admin write with the section's busy flag and error line; true when it succeeded. */
export type Run = (action: () => Promise<void>) => Promise<boolean>;

/** A kid's parents (its managers, §5) inside the Nuclear families section (plan wishlists-17): the list with Remove,
 * and Add parent from the family's roster. Parents outside the roster stay listed and removable. The last parent has
 * no Remove (the server refuses it too, 409 `last_parent`). Archived families show the list only. */
export function KidParents({
  kid,
  family,
  busy,
  run,
  onRemove,
}: {
  kid: AdminKid;
  family: AdminFamily;
  busy: boolean;
  run: Run;
  onRemove: (kid: AdminKid, email: string, label: string) => void;
}) {
  const [adding, setAdding] = useState("");
  const archived = family.archived_at !== null;
  const choices = family.members.filter((m) => !kid.parents.some((p) => p.email === m.email));
  const last = kid.parents.length <= 1;

  async function addParent(e: FormEvent) {
    e.preventDefault();
    if (!adding) return;
    const email = adding;
    if (await run(async () => void (await api.post<{ kid: AdminKid }>(`/admin/kids/${kid.id}/parents`, { email }))))
      setAdding("");
  }

  return (
    <div className="kid-parents stack">
      <ul className="managers" aria-label={`${kid.name}'s parents`}>
        {kid.parents.map((p) => (
          <li key={p.email}>
            <span className="manager-text">
              {p.name ?? p.email}
              {p.name && <span className="muted"> · {p.email}</span>}
              {!p.signed_in && <span className="muted"> · not signed in yet</span>}
            </span>
            {!archived && !last && (
              <button
                type="button"
                className="link-button"
                disabled={busy}
                onClick={() => onRemove(kid, p.email, p.name ?? p.email)}
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
      {!archived && choices.length > 0 && (
        <form className="manager-add" onSubmit={(e) => void addParent(e)}>
          <select
            className="input"
            aria-label={`Add parent to ${kid.name}`}
            value={adding}
            onChange={(e) => setAdding(e.target.value)}
          >
            <option value="">Add a parent from the family…</option>
            {choices.map((m) => (
              <option key={m.email} value={m.email}>
                {personLabel(m)}
              </option>
            ))}
          </select>
          <button type="submit" className="button button-small" disabled={busy || !adding}>
            Add parent
          </button>
        </form>
      )}
    </div>
  );
}

/** The compact roster checklist a new kid's parents are ticked from. */
export function ParentPicker({
  family,
  chosen,
  onToggle,
}: {
  family: AdminFamily;
  chosen: string[];
  onToggle: (email: string) => void;
}) {
  if (family.members.length === 0)
    return <p className="field-hint">Add the parents to the family first, under Members.</p>;
  return (
    <fieldset className="check-list compact">
      <legend>Parents</legend>
      {family.members.map((m) => (
        <label key={m.email} className="check">
          <input type="checkbox" checked={chosen.includes(m.email)} onChange={() => onToggle(m.email)} />{" "}
          {personLabel(m)}
        </label>
      ))}
    </fieldset>
  );
}
