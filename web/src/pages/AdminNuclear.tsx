import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage, type AddNuclearMembersResult, type AdminKid, type NuclearFamily } from "../api";
import { ErrorState, Loading } from "../components/States";
import BackToDashboard from "../components/BackToDashboard";
import { splitEmails } from "./AdminFamily";

const PATH = "/admin/nuclear-families";

type Confirm =
  | { kind: "delete"; nf: NuclearFamily }
  | { kind: "member"; nf: NuclearFamily; email: string; label: string }
  | { kind: "kid"; nf: NuclearFamily; kid: { id: number; name: string } };

/** §11 item 4: /admin/nuclear, households whose adults manage their kids (§5). Create, rename, delete, members by
 * email, and put kids in or take them out. */
export default function AdminNuclear() {
  const [list, setList] = useState<NuclearFamily[] | null>(null);
  const [kids, setKids] = useState<AdminKid[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [newName, setNewName] = useState("");
  const [names, setNames] = useState<Record<number, string>>({});
  const [emails, setEmails] = useState<Record<number, string>>({});
  const [results, setResults] = useState<Record<number, AddNuclearMembersResult>>({});
  const [picks, setPicks] = useState<Record<number, string>>({});
  const [confirm, setConfirm] = useState<Confirm | null>(null);

  const reload = useCallback(async () => {
    try {
      const [nfs, all] = await Promise.all([
        api.get<NuclearFamily[]>(PATH),
        api.get<{ kids: AdminKid[] }>("/admin/kids"),
      ]);
      setList(nfs);
      setKids(all.kids);
      setNames(Object.fromEntries(nfs.map((n) => [n.id, n.name])));
      setLoadError(null);
    } catch (e) {
      setLoadError(errorMessage(e));
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  async function run(action: () => Promise<void>): Promise<boolean> {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      return true;
    } catch (e) {
      setActionError(errorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!newName.trim()) return;
    const ok = await run(async () => {
      await api.post<NuclearFamily>(PATH, { name: newName.trim() });
      await reload();
    });
    if (ok) setNewName("");
  }

  function rename(e: FormEvent, nf: NuclearFamily) {
    e.preventDefault();
    const name = (names[nf.id] ?? "").trim();
    if (!name || name === nf.name) return;
    void run(async () => {
      await api.patch<NuclearFamily>(`${PATH}/${nf.id}`, { name });
      await reload();
    });
  }

  function addMembers(e: FormEvent, nf: NuclearFamily) {
    e.preventDefault();
    const listed = splitEmails(emails[nf.id] ?? "");
    if (listed.length === 0) return;
    void run(async () => {
      const res = await api.post<AddNuclearMembersResult>(`${PATH}/${nf.id}/members`, { emails: listed });
      setResults((r) => ({ ...r, [nf.id]: res }));
      setEmails((m) => ({ ...m, [nf.id]: "" }));
      await reload();
    });
  }

  function putKid(e: FormEvent, nf: NuclearFamily) {
    e.preventDefault();
    const kidId = picks[nf.id];
    if (!kidId) return;
    void run(async () => {
      await api.put<NuclearFamily>(`${PATH}/${nf.id}/kids/${kidId}`);
      setPicks((p) => ({ ...p, [nf.id]: "" }));
      await reload();
    });
  }

  async function confirmed() {
    if (!confirm) return;
    const c = confirm;
    setConfirm(null);
    await run(async () => {
      if (c.kind === "delete") await api.del(`${PATH}/${c.nf.id}`);
      else if (c.kind === "member") await api.del(`${PATH}/${c.nf.id}/members/${encodeURIComponent(c.email)}`);
      else await api.del(`${PATH}/${c.nf.id}/kids/${c.kid.id}`);
      await reload();
    });
  }

  if (list === null) return loadError ? <ErrorState message={loadError} onRetry={reload} /> : <Loading />;

  // Which household each kid is in now, so the picker can say a kid will move.
  const householdOf = new Map<number, string>();
  for (const nf of list) for (const k of nf.kids) householdOf.set(k.id, nf.name);

  return (
    <main className="page admin">
      <BackToDashboard />
      <header className="section-head">
        <h1>Nuclear families</h1>
        <nav className="chips">
          <Link className="chip" to="/admin">
            Families
          </Link>
          <Link className="chip" to="/admin/overview">
            Overview
          </Link>
          <Link className="chip" to="/admin/kids">
            Kids
          </Link>
        </nav>
      </header>

      <p className="field-hint">
        A nuclear family is a household. Its adults manage its kids, as well as each kid's own parents. Families still
        decide who sees whose list. A person can be in only one nuclear family.
      </p>

      {actionError && (
        <p className="error" role="alert">
          {actionError}
        </p>
      )}

      <form className="card manager-add" onSubmit={create} aria-label="New nuclear family">
        <input
          className="input"
          aria-label="New nuclear family name"
          placeholder="New nuclear family"
          maxLength={200}
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
        />
        <button type="submit" className="button button-primary button-small" disabled={busy || !newName.trim()}>
          Create
        </button>
      </form>

      {list.length === 0 ? (
        <section className="card">
          <p className="muted">No nuclear families yet.</p>
        </section>
      ) : (
        list.map((nf) => {
          const result = results[nf.id];
          const name = names[nf.id] ?? nf.name;
          const pickable = kids.filter((k) => !nf.kids.some((n) => n.id === k.id));
          return (
            <section key={nf.id} className="card stack" aria-labelledby={`nf-${nf.id}`}>
              <h2 id={`nf-${nf.id}`}>{nf.name}</h2>
              <form className="manager-add" onSubmit={(e) => rename(e, nf)}>
                <input
                  className="input"
                  aria-label={`Rename ${nf.name}`}
                  maxLength={200}
                  value={name}
                  onChange={(e) => setNames((n) => ({ ...n, [nf.id]: e.target.value }))}
                />
                <button
                  type="submit"
                  className="button button-small"
                  disabled={busy || !name.trim() || name.trim() === nf.name}
                >
                  Rename
                </button>
              </form>

              <h3>Adults</h3>
              {nf.members.length === 0 ? (
                <p className="muted">No adults yet.</p>
              ) : (
                <ul className="managers" aria-label={`${nf.name} adults`}>
                  {nf.members.map((m) => (
                    <li key={m.email}>
                      <span className="manager-text">
                        {m.name ?? m.email}
                        {m.name && <span className="muted"> · {m.email}</span>}
                        {!m.signed_in && <span className="muted"> · not signed in yet</span>}
                      </span>
                      <button
                        type="button"
                        className="link-button"
                        disabled={busy}
                        onClick={() => setConfirm({ kind: "member", nf, email: m.email, label: m.name ?? m.email })}
                      >
                        Remove
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <form className="stack" onSubmit={(e) => addMembers(e, nf)}>
                <label className="field">
                  Add adults by email
                  <textarea
                    className="input textarea"
                    rows={2}
                    placeholder={"ana@example.com, ben@example.com"}
                    value={emails[nf.id] ?? ""}
                    onChange={(e) => setEmails((m) => ({ ...m, [nf.id]: e.target.value }))}
                  />
                </label>
                <p className="field-hint">Separate addresses with commas or new lines.</p>
                <div className="form-actions">
                  <button
                    type="submit"
                    className="button button-primary button-small"
                    disabled={busy || !(emails[nf.id] ?? "").trim()}
                  >
                    Add
                  </button>
                </div>
              </form>
              {result && (
                <ul className="add-result" aria-live="polite">
                  <li>Added: {result.added.length ? result.added.join(", ") : "none"}</li>
                  {result.skipped.length > 0 && <li>Skipped (already in it): {result.skipped.join(", ")}</li>}
                  {result.elsewhere.length > 0 && (
                    <li className="error">Already in another nuclear family: {result.elsewhere.join(", ")}</li>
                  )}
                  {result.invalid.length > 0 && <li className="error">Invalid: {result.invalid.join(", ")}</li>}
                </ul>
              )}

              <h3>Kids</h3>
              {nf.kids.length === 0 ? (
                <p className="muted">No kids yet.</p>
              ) : (
                <ul className="managers" aria-label={`${nf.name} kids`}>
                  {nf.kids.map((k) => (
                    <li key={k.id}>
                      <span className="manager-text">{k.name}</span>
                      <button
                        type="button"
                        className="link-button"
                        disabled={busy}
                        onClick={() => setConfirm({ kind: "kid", nf, kid: k })}
                      >
                        Take out
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <form className="manager-add" onSubmit={(e) => putKid(e, nf)}>
                <select
                  className="input"
                  aria-label={`Kid to put in ${nf.name}`}
                  value={picks[nf.id] ?? ""}
                  onChange={(e) => setPicks((p) => ({ ...p, [nf.id]: e.target.value }))}
                >
                  <option value="">Choose a kid…</option>
                  {pickable.map((k) => (
                    <option key={k.id} value={k.id}>
                      {k.name}
                      {householdOf.has(k.id) ? ` (moves from ${householdOf.get(k.id)})` : ""}
                    </option>
                  ))}
                </select>
                <button type="submit" className="button button-small" disabled={busy || !picks[nf.id]}>
                  Put in
                </button>
              </form>

              <div>
                <button
                  type="button"
                  className="button button-danger button-small"
                  disabled={busy}
                  onClick={() => setConfirm({ kind: "delete", nf })}
                >
                  Delete nuclear family
                </button>
              </div>
            </section>
          );
        })
      )}

      {confirm && (
        <div className="sheet-backdrop" onClick={(e) => e.target === e.currentTarget && setConfirm(null)}>
          <div className="sheet stack" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title">
            <h2 id="confirm-title">
              {confirm.kind === "delete"
                ? `Delete ${confirm.nf.name}?`
                : confirm.kind === "member"
                  ? `Remove ${confirm.label} from ${confirm.nf.name}?`
                  : `Take ${confirm.kid.name} out of ${confirm.nf.name}?`}
            </h2>
            <p className="muted">
              {confirm.kind === "delete"
                ? "Its kids keep their own parents; its adults stop managing kids through it."
                : confirm.kind === "member"
                  ? `They stop managing ${confirm.nf.name}'s kids, unless they are a kid's own parent.`
                  : `Only ${confirm.kid.name}'s own parents manage the list afterwards.`}
            </p>
            <div className="form-actions">
              <button type="button" className="button button-danger" onClick={() => void confirmed()}>
                {confirm.kind === "delete" ? "Delete" : confirm.kind === "member" ? "Remove" : "Take out"}
              </button>
              <button type="button" className="button" onClick={() => setConfirm(null)} autoFocus>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
