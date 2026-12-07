import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage, type AdminKid, type AdminKidParent } from "../api";
import { ErrorState, Loading } from "../components/States";
import BackToDashboard from "../components/BackToDashboard";
import { splitEmails } from "./AdminFamily";

/** §11 item 4: /admin/kids, every kid with its parents (the kid's managers), New kid, and add/remove parents. */
export default function AdminKids() {
  const [kids, setKids] = useState<AdminKid[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [emails, setEmails] = useState("");
  const [adding, setAdding] = useState<Record<number, string>>({});
  const [confirm, setConfirm] = useState<{ kid: AdminKid; parent: AdminKidParent } | null>(null);

  const reload = useCallback(async () => {
    try {
      setKids((await api.get<{ kids: AdminKid[] }>("/admin/kids")).kids);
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

  /** Swap in the kid a write returned; the list stays sorted by the server's order until the next load. */
  function replace(kid: AdminKid) {
    setKids((list) => (list ?? []).map((k) => (k.id === kid.id ? kid : k)));
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || !emails.trim()) return;
    const ok = await run(async () => {
      await api.post<{ kid: AdminKid }>("/admin/kids", { name: name.trim(), parent_emails: splitEmails(emails) });
      await reload();
    });
    if (ok) {
      setName("");
      setEmails("");
    }
  }

  async function addParent(e: FormEvent, kid: AdminKid) {
    e.preventDefault();
    const email = (adding[kid.id] ?? "").trim();
    if (!email) return;
    const ok = await run(async () => {
      replace((await api.post<{ kid: AdminKid }>(`/admin/kids/${kid.id}/parents`, { email })).kid);
    });
    if (ok) setAdding((a) => ({ ...a, [kid.id]: "" }));
  }

  async function confirmed() {
    if (!confirm) return;
    const { kid, parent } = confirm;
    setConfirm(null);
    await run(async () => {
      replace(
        (await api.del<{ kid: AdminKid }>(`/admin/kids/${kid.id}/parents/${encodeURIComponent(parent.email)}`)).kid,
      );
    });
  }

  if (kids === null) return loadError ? <ErrorState message={loadError} onRetry={reload} /> : <Loading />;

  return (
    <main className="page admin">
      <BackToDashboard />
      <header className="section-head">
        <h1>Kids</h1>
        <nav className="chips">
          <Link className="chip" to="/admin">
            Families
          </Link>
          <Link className="chip" to="/admin/overview">
            Overview
          </Link>
          <Link className="chip" to="/admin/nuclear">
            Nuclear families
          </Link>
        </nav>
      </header>

      {actionError && (
        <p className="error" role="alert">
          {actionError}
        </p>
      )}

      <form className="card stack" onSubmit={create} aria-labelledby="new-kid-title">
        <h2 id="new-kid-title">New kid</h2>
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
        <label className="field">
          Parents' emails
          <textarea
            className="input textarea"
            rows={3}
            placeholder={"ana@example.com, ben@example.com"}
            value={emails}
            onChange={(e) => setEmails(e.target.value)}
          />
        </label>
        <p className="field-hint">
          Separate addresses with commas or new lines. A parent who hasn't signed in yet gets the kid on first sign-in.
        </p>
        <div className="form-actions">
          <button
            type="submit"
            className="button button-primary button-small"
            disabled={busy || !name.trim() || !emails.trim()}
          >
            Create
          </button>
        </div>
      </form>

      {kids.length === 0 ? (
        <section className="card">
          <p className="muted">No kids yet.</p>
        </section>
      ) : (
        kids.map((kid) => (
          <section key={kid.id} className="card stack" aria-labelledby={`kid-${kid.id}`}>
            <h2 id={`kid-${kid.id}`}>{kid.name}</h2>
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
            <form className="manager-add" onSubmit={(e) => void addParent(e, kid)}>
              <input
                className="input"
                type="email"
                aria-label={`Add parent to ${kid.name}`}
                placeholder="Add parent by email"
                value={adding[kid.id] ?? ""}
                onChange={(e) => setAdding((a) => ({ ...a, [kid.id]: e.target.value }))}
              />
              <button
                type="submit"
                className="button button-small"
                disabled={busy || !(adding[kid.id] ?? "").trim()}
              >
                Add parent
              </button>
            </form>
          </section>
        ))
      )}

      {confirm && (
        <div className="sheet-backdrop" onClick={(e) => e.target === e.currentTarget && setConfirm(null)}>
          <div className="sheet stack" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title">
            <h2 id="confirm-title">
              Remove {confirm.parent.name ?? confirm.parent.email} from {confirm.kid.name}?
            </h2>
            <p className="muted">They stop seeing and editing {confirm.kid.name}'s list.</p>
            <div className="form-actions">
              <button type="button" className="button button-danger" onClick={() => void confirmed()}>
                Remove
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
