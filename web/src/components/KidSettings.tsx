import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorMessage, type Profile } from "../api";
import { useMe } from "../me";

interface Manager {
  email: string;
  name: string | null;
  signed_in: boolean;
}

/** §11 item 3, kid lists only: rename, photo URL, co-managers (add / remove), delete the kid. */
export function KidSettings({ profile, onSaved }: { profile: Profile; onSaved: (p: Profile) => void }) {
  const { me, reload } = useMe();
  const navigate = useNavigate();
  const [name, setName] = useState(profile.name);
  const [photo, setPhoto] = useState(profile.avatar_url ?? "");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [managers, setManagers] = useState<Manager[] | null>(null);
  const [managerError, setManagerError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const dirty = name.trim() !== profile.name || (photo.trim() || null) !== profile.avatar_url;

  useEffect(() => {
    let live = true;
    api.get<{ managers: Manager[] }>(`/profiles/${profile.id}/managers`)
      .then((res) => live && setManagers(res.managers))
      .catch((e) => live && setManagerError(errorMessage(e)));
    return () => {
      live = false;
    };
  }, [profile.id]);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setSaveError("Give your kid a name.");
    setSaving(true);
    setSaveError(null);
    try {
      const res = await api.patch<{ profile: Profile }>(`/profiles/${profile.id}`,
        { name: name.trim(), avatar_url: photo.trim() || null });
      onSaved(res.profile);
      setName(res.profile.name);
      setPhoto(res.profile.avatar_url ?? "");
      // The bar and the switcher show the new name.
      void reload();
    } catch (err) {
      setSaveError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  async function addManager(e: FormEvent) {
    e.preventDefault();
    if (!email.trim()) return;
    setBusy(true);
    setManagerError(null);
    try {
      const res = await api.post<{ managers: Manager[] }>(`/profiles/${profile.id}/managers`, { email: email.trim() });
      setManagers(res.managers);
      setEmail("");
    } catch (err) {
      setManagerError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function removeManager(m: Manager) {
    setBusy(true);
    setManagerError(null);
    try {
      const res = await api.del<{ managers: Manager[] }>(
        `/profiles/${profile.id}/managers/${encodeURIComponent(m.email)}`);
      if (m.email === me?.email?.toLowerCase()) {
        // You can't edit this kid any more.
        await reload();
        navigate("/");
        return;
      }
      setManagers(res.managers);
    } catch (err) {
      // e.g. 409: the last signed-in parent can't be removed.
      setManagerError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function deleteKid() {
    setBusy(true);
    setDeleteError(null);
    try {
      await api.del(`/profiles/${profile.id}`);
      await reload();
      navigate("/");
    } catch (err) {
      setDeleteError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <details className="card kid-settings">
      <summary>
        <strong>Kid settings</strong>
      </summary>
      <div className="stack">
        <form className="stack" onSubmit={save}>
          <label className="field">
            Name
            <input className="input" value={name} maxLength={60} required onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="field">
            Photo URL
            <input
              className="input"
              type="url"
              inputMode="url"
              placeholder="https://"
              value={photo}
              onChange={(e) => setPhoto(e.target.value)}
            />
          </label>
          {saveError && (
            <p className="error" role="alert">
              {saveError}
            </p>
          )}
          {dirty && (
            <div className="form-actions">
              <button type="submit" className="button button-primary button-small" disabled={saving}>
                {saving ? "Saving…" : "Save"}
              </button>
            </div>
          )}
        </form>

        <section className="stack" aria-labelledby="managers-title">
          <h3 id="managers-title">Parents who can edit</h3>
          {managers === null && !managerError && <p className="muted">Loading…</p>}
          {managers && (
            <ul className="managers">
              {managers.map((m) => (
                <li key={m.email}>
                  <span className="manager-text">
                    {m.name ? `${m.name} · ` : ""}
                    {m.email} <span className="tag">{m.signed_in ? "signed in" : "invited"}</span>
                  </span>
                  <button type="button" className="link-button" disabled={busy} onClick={() => void removeManager(m)}>
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}
          {managerError && (
            <p className="error" role="alert">
              {managerError}
            </p>
          )}
          <form className="manager-add" onSubmit={addManager}>
            <input
              className="input"
              type="email"
              inputMode="email"
              placeholder="name@example.com"
              aria-label="Co-parent's email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <button type="submit" className="button button-small" disabled={busy || !email.trim()}>
              Add
            </button>
          </form>
        </section>

        <div>
          <button type="button" className="button button-danger button-small" onClick={() => setConfirmDelete(true)}>
            Delete {profile.name}
          </button>
        </div>
      </div>

      {confirmDelete && (
        <div className="sheet-backdrop" onClick={(e) => e.target === e.currentTarget && setConfirmDelete(false)}>
          <div className="sheet stack" role="alertdialog" aria-modal="true" aria-labelledby="delete-kid-title">
            <h2 id="delete-kid-title">Delete {profile.name}?</h2>
            <p className="muted">Their list goes for everyone, including the other parents.</p>
            {deleteError && (
              <p className="error" role="alert">
                {deleteError}
              </p>
            )}
            <div className="form-actions">
              <button type="button" className="button button-danger" disabled={busy} onClick={() => void deleteKid()}>
                Delete
              </button>
              <button type="button" className="button" onClick={() => setConfirmDelete(false)} autoFocus>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </details>
  );
}
