import { useState } from "react";
import { api, ApiError, type Family } from "../api";

/** §11 item 1: your families, each with Leave behind a confirm. */
export function FamiliesMenu({ families, onLeft }: { families: Family[]; onLeft: () => Promise<void> }) {
  const [leaving, setLeaving] = useState<Family | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (families.length === 0) return null;

  async function leave() {
    if (!leaving) return;
    setBusy(true);
    setError(null);
    try {
      await api.del(`/families/${leaving.id}/membership`);
      setLeaving(null);
      await onLeft();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="families-menu">
      <summary className="button">Families</summary>
      <ul className="families-list card">
        {families.map((f) => (
          <li key={f.id}>
            <span>{f.name}</span>
            <button type="button" className="button button-small" onClick={() => setLeaving(f)}>
              Leave
            </button>
          </li>
        ))}
      </ul>
      {leaving && (
        <div className="dialog-backdrop">
          <div className="card card-narrow stack" role="alertdialog" aria-modal="true" aria-labelledby="leave-title">
            <h2 id="leave-title">Leave {leaving.name}?</h2>
            <p className="muted">
              You'll stop seeing their lists, and your claims for people you no longer share a family with are dropped.
            </p>
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <div className="form-actions">
              <button type="button" className="button button-danger" onClick={leave} disabled={busy}>
                {busy ? "Leaving…" : "Leave"}
              </button>
              <button
                type="button"
                className="button"
                onClick={() => {
                  setLeaving(null);
                  setError(null);
                }}
                disabled={busy}
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </details>
  );
}
