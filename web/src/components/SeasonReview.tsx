import { useEffect, useState } from "react";
import { api, errorMessage, type OwnerItem } from "../api";
import { formatPrice } from "../format";

/**
 * §8 / §11 item 3: at the start of a new season, ask which of last year's ideas stay on the list. Every row starts on
 * Keep (decision 1). Shows nothing when there is nothing to review (or the check itself fails).
 */
export function SeasonReview({ profileId, onDone }: { profileId: number; onDone: () => void }) {
  const [items, setItems] = useState<OwnerItem[] | null>(null);
  const [removed, setRemoved] = useState<Set<number>>(new Set());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [brokenImages, setBrokenImages] = useState<Set<number>>(new Set());

  useEffect(() => {
    let live = true;
    api.get<{ season: number; items: OwnerItem[] }>(`/profiles/${profileId}/review`)
      .then((res) => live && setItems(res.items))
      .catch(() => {
        // The pop-up is a convenience: the list still works, and the next visit asks again.
      });
    return () => {
      live = false;
    };
  }, [profileId]);

  if (items === null || items.length === 0) return null;

  function set(id: number, keep: boolean) {
    setRemoved((prev) => {
      const next = new Set(prev);
      if (keep) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function done() {
    const list = items ?? [];
    setSaving(true);
    setError(null);
    try {
      await api.post(`/profiles/${profileId}/review`, {
        keep: list.filter((i) => !removed.has(i.id)).map((i) => i.id),
        remove: list.filter((i) => removed.has(i.id)).map((i) => i.id),
      });
      setItems([]);
      onDone();
    } catch (e) {
      setError(errorMessage(e));
      setSaving(false);
    }
  }

  return (
    <div className="sheet-backdrop">
      <div className="sheet stack" role="dialog" aria-modal="true" aria-labelledby="review-title">
        <h2 id="review-title">Keep last year's ideas?</h2>
        <p className="muted">Kept ideas go back on this year's list. Removed ones are gone for good.</p>
        <div className="form-actions">
          <button type="button" className="button button-small" onClick={() => setRemoved(new Set())}>
            Keep all
          </button>
          <button
            type="button"
            className="button button-small"
            onClick={() => setRemoved(new Set(items.map((i) => i.id)))}
          >
            Remove all
          </button>
        </div>
        <ul className="review-list">
          {items.map((item) => {
            const keep = !removed.has(item.id);
            const price = formatPrice(item.price_cents, item.currency);
            return (
              <li key={item.id} className={keep ? "review-row" : "review-row review-removed"}>
                <div className="review-image">
                  {item.image_url && !brokenImages.has(item.id) && (
                    <img
                      src={item.image_url}
                      alt=""
                      onError={() => setBrokenImages((s) => new Set(s).add(item.id))}
                    />
                  )}
                </div>
                <div className="review-text">
                  <span className="card-title">{item.title}</span>
                  {price && <span className="price">{price}</span>}
                </div>
                <div className="segmented" role="group" aria-label={item.title}>
                  <button
                    type="button"
                    className={keep ? "segment active" : "segment"}
                    aria-pressed={keep}
                    onClick={() => set(item.id, true)}
                  >
                    Keep
                  </button>
                  <button
                    type="button"
                    className={keep ? "segment" : "segment active"}
                    aria-pressed={!keep}
                    onClick={() => set(item.id, false)}
                  >
                    Remove
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button type="button" className="button button-primary" disabled={saving} onClick={() => void done()}>
            {saving ? "Saving…" : "Done"}
          </button>
        </div>
      </div>
    </div>
  );
}
