import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, errorMessage, type Profile } from "../api";
import { useMe } from "../me";

/**
 * §11 item 3: create a kid (`POST /profiles`), optionally share it with a co-parent by email, then open the kid's
 * editor. If the co-parent can't be added, the kid already exists: Save retries only the co-parent.
 */
export function AddKidDialog({ onClose }: { onClose: () => void }) {
  const { reload } = useMe();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const created = useRef<number | null>(null);

  function close() {
    if (created.current !== null) navigate(`/p/${created.current}/edit`, { replace: true });
    else onClose();
  }

  const closeRef = useRef(close);
  closeRef.current = close;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && closeRef.current();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError("Give your kid a name.");
    setSaving(true);
    setError(null);
    try {
      if (created.current === null) {
        const res = await api.post<{ profile: Profile }>("/profiles", { name: name.trim() });
        created.current = res.profile.id;
        // The bar and the switcher list the new kid.
        await reload();
      }
      if (email.trim()) {
        await api.post(`/profiles/${created.current}/managers`, { email: email.trim() });
      }
      navigate(`/p/${created.current}/edit`, { replace: true });
    } catch (err) {
      setError(
        created.current === null
          ? errorMessage(err)
          : `${name.trim()} was added, but not the co-parent: ${errorMessage(err)}`,
      );
      setSaving(false);
    }
  }

  return (
    <div className="sheet-backdrop" onClick={(e) => e.target === e.currentTarget && close()}>
      <form className="sheet stack" role="dialog" aria-modal="true" aria-labelledby="add-kid-title" onSubmit={save}>
        <h2 id="add-kid-title">Add a kid</h2>
        <label>
          Name
          <input
            className="input"
            value={name}
            maxLength={60}
            required
            autoFocus
            disabled={created.current !== null}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          Co-parent's email (optional)
          <input
            className="input"
            type="email"
            inputMode="email"
            placeholder="name@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <span className="muted field-hint">They can edit the list too once they sign in.</span>
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button type="submit" className="button button-primary" disabled={saving}>
            {saving ? "Saving…" : "Add"}
          </button>
          <button type="button" className="button" onClick={close}>
            {created.current !== null ? "Skip" : "Cancel"}
          </button>
        </div>
      </form>
    </div>
  );
}
