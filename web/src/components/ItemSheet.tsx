import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, errorMessage, type OwnerItem } from "../api";

interface Preview {
  title?: string | null;
  image_url?: string | null;
  price_cents?: number | null;
  currency?: string | null;
  site_name: string;
}

/** "12.50", "$12" or "1,299.99" → cents; null for blank; undefined if it isn't a price. */
export function parsePrice(text: string): number | null | undefined {
  const cleaned = text.replace(/[\s,$£€]/g, "");
  if (cleaned === "") return null;
  if (!/^\d+(\.\d{0,2})?$/.test(cleaned)) return undefined;
  return Math.round(Number(cleaned) * 100);
}

function priceText(cents: number | null): string {
  return cents === null ? "" : (cents / 100).toFixed(2);
}

/**
 * §11 item 3: add or edit one gift. A bottom sheet on a phone, a dialog on desktop (styles.css). Pasting or leaving the
 * URL field asks /items/preview and fills the fields that are still empty.
 */
export function ItemSheet({
  profileId,
  item,
  onSaved,
  onClose,
}: {
  profileId: number;
  item: OwnerItem | null;
  onSaved: (item: OwnerItem) => void;
  onClose: () => void;
}) {
  const [url, setUrl] = useState(item?.url ?? "");
  const [title, setTitle] = useState(item?.title ?? "");
  const [description, setDescription] = useState(item?.description ?? "");
  const [price, setPrice] = useState(priceText(item?.price_cents ?? null));
  const [currency, setCurrency] = useState(item?.currency ?? "USD");
  const [imageUrl, setImageUrl] = useState(item?.image_url ?? "");
  const [quantity, setQuantity] = useState(String(item?.quantity ?? 1));
  const [mostWanted, setMostWanted] = useState(item?.most_wanted ?? false);
  const [brokenImage, setBrokenImage] = useState<string | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const previewed = useRef(item?.url ?? "");
  // The latest field values, for filling in after the preview returns.
  const fields = useRef({ title, price, imageUrl });
  fields.current = { title, price, imageUrl };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function preview(link: string) {
    link = link.trim();
    if (!/^https?:\/\//i.test(link) || link === previewed.current) return;
    previewed.current = link;
    setPreviewing(true);
    try {
      const p = await api.post<Preview>("/items/preview", { url: link });
      const now = fields.current;
      if (!now.title.trim() && p.title) setTitle(p.title.slice(0, 120));
      if (!now.imageUrl.trim() && p.image_url) setImageUrl(p.image_url);
      if (!now.price.trim() && p.price_cents != null) {
        setPrice(priceText(p.price_cents));
        if (p.currency) setCurrency(p.currency);
      }
    } catch {
      // The preview is a convenience; the form still works without it.
    } finally {
      setPreviewing(false);
    }
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    const cents = parsePrice(price);
    const qty = Number(quantity);
    if (!title.trim()) return setError("Give the gift a title.");
    if (cents === undefined) return setError("The price should be a number, like 12.50.");
    if (!Number.isInteger(qty) || qty < 1 || qty > 99) return setError("Quantity should be between 1 and 99.");
    const body = {
      title: title.trim(),
      description: description.trim(),
      url: url.trim() || null,
      price_cents: cents,
      currency,
      image_url: imageUrl.trim() || null,
      quantity: qty,
      most_wanted: mostWanted,
    };
    setSaving(true);
    setError(null);
    try {
      const saved = item
        ? await api.patch<OwnerItem>(`/items/${item.id}`, body)
        : await api.post<OwnerItem>(`/profiles/${profileId}/items`, body);
      onSaved(saved);
    } catch (err) {
      setError(errorMessage(err));
      setSaving(false);
    }
  }

  return (
    <div className="sheet-backdrop" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <form className="sheet stack" role="dialog" aria-modal="true" aria-labelledby="sheet-title" onSubmit={save}>
        <h2 id="sheet-title">{item ? "Edit gift" : "Add a gift"}</h2>
        <label>
          Link
          <input
            className="input"
            type="url"
            inputMode="url"
            placeholder="https://"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            onPaste={(e) => void preview(e.clipboardData.getData("text"))}
            onBlur={(e) => void preview(e.target.value)}
            autoFocus={!item}
          />
          {previewing && <span className="muted field-hint">Looking up the link…</span>}
        </label>
        <label>
          Title
          <input className="input" value={title} maxLength={120} required onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label>
          Description
          <textarea
            className="input textarea"
            rows={3}
            maxLength={2000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
        <div className="sheet-row">
          <label>
            Price ({currency})
            <input className="input" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
          </label>
          <label>
            Quantity
            <input
              className="input"
              type="number"
              min={1}
              max={99}
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
          </label>
        </div>
        <label className="check">
          <input type="checkbox" checked={mostWanted} onChange={(e) => setMostWanted(e.target.checked)} />
          Most wanted
        </label>
        {imageUrl && (
          <div className="sheet-image">
            {brokenImage !== imageUrl && <img src={imageUrl} alt="" onError={() => setBrokenImage(imageUrl)} />}
            <button type="button" className="link-button" onClick={() => setImageUrl("")}>
              Remove picture
            </button>
          </div>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button type="submit" className="button button-primary" disabled={saving}>
            {saving ? "Saving…" : "Save"}
          </button>
          <button type="button" className="button" onClick={onClose}>
            Cancel
          </button>
        </div>
      </form>
    </div>
  );
}
