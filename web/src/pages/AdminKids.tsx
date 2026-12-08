import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, errorMessage, type AdminKid, type AdminKidParent } from "../api";
import ConfirmSheet from "../components/ConfirmSheet";
import { familyKids, personLabel, type SectionProps } from "./adminRoster";

/** §11 item 4: the Kids section of a family dashboard. The family's kids with their parents (the kids' managers),
 * New kid (name and parents chosen from the roster), and add/remove parents. Parents outside the roster stay listed and
 * removable; new parents come from the roster only (the Members form adds people to the family). */
export default function FamilyKids({ family, version, onChanged }: SectionProps) {
  const [all, setAll] = useState<AdminKid[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [parents, setParents] = useState<string[]>([]);
  const [adding, setAdding] = useState<Record<number, string>>({});
  const [confirm, setConfirm] = useState<{ kid: AdminKid; parent: AdminKidParent } | null>(null);
  const archived = family.archived_at !== null;

  const reload = useCallback(async () => {
    try {
      setAll((await api.get<{ kids: AdminKid[] }>("/admin/kids")).kids);
      setLoadError(null);
    } catch (e) {
      setLoadError(errorMessage(e));
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload, version]);

  async function run(action: () => Promise<void>): Promise<boolean> {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      onChanged();
      return true;
    } catch (e) {
      setActionError(errorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  function toggleParent(email: string) {
    setParents((list) => (list.includes(email) ? list.filter((e) => e !== email) : [...list, email]));
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || parents.length === 0) return;
    const ok = await run(async () => {
      await api.post<{ kid: AdminKid }>("/admin/kids", { name: name.trim(), parent_emails: parents });
    });
    if (ok) {
      setName("");
      setParents([]);
    }
  }

  async function addParent(e: FormEvent, kid: AdminKid) {
    e.preventDefault();
    const email = adding[kid.id] ?? "";
    if (!email) return;
    const ok = await run(async () => {
      await api.post<{ kid: AdminKid }>(`/admin/kids/${kid.id}/parents`, { email });
    });
    if (ok) setAdding((a) => ({ ...a, [kid.id]: "" }));
  }

  async function confirmed() {
    if (!confirm) return;
    const { kid, parent } = confirm;
    setConfirm(null);
    await run(async () => {
      await api.del(`/admin/kids/${kid.id}/parents/${encodeURIComponent(parent.email)}`);
    });
  }

  const kids = all ? familyKids(all, family) : [];

  return (
    <section className="card stack" aria-labelledby="kids-title">
      <h2 id="kids-title">Kids{all && ` (${kids.length})`}</h2>
      <p className="field-hint">
        Kids belong to a family through their parents. A parent who hasn't signed in yet gets the kid on first sign-in.
      </p>
      {actionError && (
        <p className="error" role="alert">
          {actionError}
        </p>
      )}
      {all === null ? (
        loadError ? (
          <p className="error" role="alert">
            {loadError}{" "}
            <button type="button" className="link-button" onClick={() => void reload()}>
              Retry
            </button>
          </p>
        ) : (
          <p className="muted">Loading kids…</p>
        )
      ) : kids.length === 0 ? (
        <p className="muted">No kids.</p>
      ) : (
        kids.map((kid) => {
          const choices = family.members.filter((m) => !kid.parents.some((p) => p.email === m.email));
          return (
            <div key={kid.id} className="stack" role="group" aria-labelledby={`kid-${kid.id}`}>
              <h3 id={`kid-${kid.id}`}>{kid.name}</h3>
              <p className="field-hint">
                {kid.families.length ? `Families: ${kid.families.join(", ")}` : "In no family yet."}
              </p>
              <ul className="managers" aria-label={`${kid.name}'s parents`}>
                {kid.parents.map((p) => (
                  <li key={p.email}>
                    <span className="manager-text">
                      {p.name ?? p.email}
                      {p.name && <span className="muted"> · {p.email}</span>}
                      {!p.signed_in && <span className="muted"> · not signed in yet</span>}
                    </span>
                    <button
                      type="button"
                      className="link-button"
                      disabled={busy}
                      onClick={() => setConfirm({ kid, parent: p })}
                    >
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
              {!archived && choices.length > 0 && (
                <form className="manager-add" onSubmit={(e) => void addParent(e, kid)}>
                  <select
                    className="input"
                    aria-label={`Add parent to ${kid.name}`}
                    value={adding[kid.id] ?? ""}
                    onChange={(e) => setAdding((a) => ({ ...a, [kid.id]: e.target.value }))}
                  >
                    <option value="">Add a parent from the family…</option>
                    {choices.map((m) => (
                      <option key={m.email} value={m.email}>
                        {personLabel(m)}
                      </option>
                    ))}
                  </select>
                  <button type="submit" className="button button-small" disabled={busy || !adding[kid.id]}>
                    Add parent
                  </button>
                </form>
              )}
            </div>
          );
        })
      )}

      {!archived && (
        <form className="stack" onSubmit={create} aria-labelledby="new-kid-title">
          <h3 id="new-kid-title">New kid</h3>
          <label className="field">
            Name
            <input
              className="input"
              placeholder="Tim"
              maxLength={60}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          {family.members.length === 0 ? (
            <p className="muted">Add the parents to the family first, under Members.</p>
          ) : (
            <fieldset className="field check-list">
              <legend>Parents</legend>
              {family.members.map((m) => (
                <label key={m.email} className="check">
                  <input type="checkbox" checked={parents.includes(m.email)} onChange={() => toggleParent(m.email)} />{" "}
                  {personLabel(m)}
                </label>
              ))}
            </fieldset>
          )}
          <div className="form-actions">
            <button
              type="submit"
              className="button button-primary button-small"
              disabled={busy || !name.trim() || parents.length === 0}
            >
              Create kid
            </button>
          </div>
        </form>
      )}

      {confirm && (
        <ConfirmSheet
          title={`Remove ${confirm.parent.name ?? confirm.parent.email} from ${confirm.kid.name}?`}
          body={`They stop seeing and editing ${confirm.kid.name}'s list.`}
          action="Remove"
          onConfirm={() => void confirmed()}
          onCancel={() => setConfirm(null)}
        />
      )}
    </section>
  );
}
