import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api, errorMessage, type AddMembersResult, type AdminFamily as Family, type AdminMember } from "../api";
import { ErrorState, Loading } from "../components/States";
import BackToDashboard from "../components/BackToDashboard";
import FamilyKids from "./AdminKids";
import FamilyNuclear from "./AdminNuclear";

type Confirm =
  | { kind: "archive" }
  | { kind: "rotate" }
  | { kind: "remove"; member: AdminMember };

/** "2026-11-30" as a short local date. */
function shortDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString();
}

/** Split the Add by email box on commas, semicolons and whitespace. */
export function splitEmails(text: string): string[] {
  return text.split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean);
}

/** §11 item 4: /admin/families/:id, the family dashboard. Keyed by the id so moving to another family starts afresh
 * (no state from the previous family survives). */
export default function AdminFamily() {
  const { id = "" } = useParams();
  return <FamilyDashboard key={id} id={id} />;
}

function FamilyDashboard({ id }: { id: string }) {
  const [version, setVersion] = useState(0);
  const [family, setFamily] = useState<Family | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [emails, setEmails] = useState("");
  const [added, setAdded] = useState<AddMembersResult | null>(null);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [copied, setCopied] = useState<"copied" | "manual" | null>(null);
  const linkField = useRef<HTMLInputElement>(null);
  const path = `/admin/families/${encodeURIComponent(id)}`;

  const show = useCallback((f: Family) => {
    setFamily(f);
    setName(f.name);
  }, []);

  const reload = useCallback(async () => {
    try {
      show(await api.get<Family>(path));
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    }
  }, [path, show]);

  useEffect(() => {
    void reload();
  }, [reload]);

  /** After a write in any section: reload the family and have every section reload too. */
  const changed = useCallback(() => {
    setVersion((v) => v + 1);
    void reload();
  }, [reload]);

  /** Runs an admin action with one busy flag and one error line for the page. */
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setActionError(null);
    try {
      await action();
    } catch (e) {
      setActionError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  function rename(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || name.trim() === family?.name) return;
    void run(async () => show(await api.patch<Family>(path, { name: name.trim() })));
  }

  function addMembers(e: FormEvent) {
    e.preventDefault();
    const list = splitEmails(emails);
    if (list.length === 0) return;
    void run(async () => {
      const res = await api.post<AddMembersResult>(`${path}/members`, { emails: list });
      setAdded(res);
      setEmails("");
      changed();
    });
  }

  function setInvite(body: { enabled?: boolean; rotate?: boolean }) {
    return run(async () => {
      const res = await api.post<{ invite_url: string; invite_enabled: boolean }>(`${path}/invite`, body);
      setFamily((f) => f && { ...f, ...res });
      setCopied(null);
    });
  }

  async function confirmed() {
    if (!confirm) return;
    const c = confirm;
    setConfirm(null);
    if (c.kind === "archive")
      await run(async () => {
        show(await api.del<Family>(path));
        setVersion((v) => v + 1);
      });
    else if (c.kind === "rotate") await setInvite({ rotate: true });
    else
      await run(async () => {
        await api.del(`${path}/members/${encodeURIComponent(c.member.email)}`);
        changed();
      });
  }

  async function copy(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      setCopied("copied");
    } catch {
      // No clipboard (http, old browser): select the field so the admin can copy it by hand.
      linkField.current?.select();
      setCopied("manual");
    }
  }

  if (family === null) return error ? <ErrorState message={error} onRetry={reload} /> : <Loading />;

  const inviteUrl = window.location.origin + family.invite_url;
  const archived = family.archived_at !== null;

  return (
    <main className="page admin">
      <BackToDashboard />
      <header className="section-head">
        <h1>
          {family.name} {archived && <span className="tag">archived</span>}
        </h1>
        <nav className="chips">
          <Link className="chip" to="/admin">
            All families
          </Link>
        </nav>
      </header>

      {actionError && (
        <p className="error" role="alert">
          {actionError}
        </p>
      )}

      <section className="card stack" aria-labelledby="settings-title">
        <h2 id="settings-title">Family</h2>
        <form className="manager-add" onSubmit={rename}>
          <input
            className="input"
            aria-label="Family name"
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <button
            type="submit"
            className="button button-small"
            disabled={busy || !name.trim() || name.trim() === family.name}
          >
            Rename
          </button>
        </form>
        {!archived && (
          <div>
            <button
              type="button"
              className="button button-danger button-small"
              disabled={busy}
              onClick={() => setConfirm({ kind: "archive" })}
            >
              Archive family
            </button>
          </div>
        )}
      </section>

      <section className="card stack" aria-labelledby="invite-title">
        <h2 id="invite-title">Invite link</h2>
        <p className="muted">{family.invite_enabled ? "On: anyone with the link can join." : "Off: the link doesn't work."}</p>
        <div className="manager-add">
          <input
            ref={linkField}
            className="input"
            readOnly
            aria-label="Invite link"
            value={inviteUrl}
            onFocus={(e) => e.target.select()}
          />
          <button type="button" className="button button-small" onClick={() => void copy(inviteUrl)}>
            {copied === "copied" ? "Copied" : "Copy"}
          </button>
        </div>
        {copied === "manual" && <p className="field-hint">Couldn't copy automatically: the link is selected, copy it by hand.</p>}
        <div className="form-actions">
          <button
            type="button"
            className="button button-small"
            disabled={busy}
            onClick={() => void setInvite({ enabled: !family.invite_enabled })}
          >
            {family.invite_enabled ? "Turn off" : "Turn on"}
          </button>
          <button type="button" className="button button-small" disabled={busy} onClick={() => setConfirm({ kind: "rotate" })}>
            Rotate
          </button>
        </div>
      </section>

      <section className="card stack" aria-labelledby="members-title">
        <h2 id="members-title">Members ({family.members.length})</h2>
        {family.members.length === 0 ? (
          <p className="muted">Nobody yet.</p>
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th>Email</th>
                <th>Name</th>
                <th className="col-via">Via</th>
                <th>Joined</th>
                <th>
                  <span className="visually-hidden">Remove</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {family.members.map((m) => (
                <tr key={m.email}>
                  <td className="cell-email">{m.email}</td>
                  <td>{m.name ?? <span className="muted">not signed in yet</span>}</td>
                  <td className="cell-nowrap col-via">{m.source}</td>
                  <td className="cell-nowrap">{shortDate(m.joined_at)}</td>
                  <td className="cell-nowrap">
                    <button
                      type="button"
                      className="link-button"
                      disabled={busy}
                      onClick={() => setConfirm({ kind: "remove", member: m })}
                    >
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}

        <form className="stack" onSubmit={addMembers}>
          <label className="field">
            Add by email
            <textarea
              className="input textarea"
              rows={3}
              placeholder={"ana@example.com, ben@example.com"}
              value={emails}
              onChange={(e) => setEmails(e.target.value)}
            />
          </label>
          <p className="field-hint">Adds people to this family. Separate addresses with commas or new lines; then choose them below as parents or household adults.</p>
          <div className="form-actions">
            <button type="submit" className="button button-primary button-small" disabled={busy || !emails.trim()}>
              Add
            </button>
          </div>
        </form>
        {added && (
          <ul className="add-result" aria-live="polite">
            <li>Added: {added.added.length ? added.added.join(", ") : "none"}</li>
            {added.skipped.length > 0 && <li>Skipped (already members): {added.skipped.join(", ")}</li>}
            {added.invalid.length > 0 && <li className="error">Invalid: {added.invalid.join(", ")}</li>}
          </ul>
        )}
      </section>

      <FamilyKids family={family} version={version} onChanged={changed} />
      <FamilyNuclear family={family} version={version} onChanged={changed} />

      {confirm && (
        <div className="sheet-backdrop" onClick={(e) => e.target === e.currentTarget && setConfirm(null)}>
          <div className="sheet stack" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title">
            <h2 id="confirm-title">
              {confirm.kind === "archive"
                ? `Archive ${family.name}?`
                : confirm.kind === "rotate"
                  ? "Rotate the invite link?"
                  : `Remove ${confirm.member.email}?`}
            </h2>
            <p className="muted">
              {confirm.kind === "archive"
                ? "Everyone in it loses the family and its invite link stops working."
                : confirm.kind === "rotate"
                  ? "The old link stops working."
                  : `They stop seeing ${family.name}'s lists.`}
            </p>
            <div className="form-actions">
              <button
                type="button"
                className={confirm.kind === "rotate" ? "button button-primary" : "button button-danger"}
                onClick={() => void confirmed()}
              >
                {confirm.kind === "archive" ? "Archive" : confirm.kind === "rotate" ? "Rotate" : "Remove"}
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
