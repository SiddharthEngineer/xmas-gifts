import { useState, type ReactNode } from "react";
import type { GiverItem, OwnerItem } from "../api";
import { formatPrice, storeName } from "../format";

interface Props {
  item: OwnerItem | GiverItem;
  mode: "giver" | "owner";
  onClaim?: () => void;
  onUnclaim?: () => void;
  onEdit?: () => void;
  onDelete?: () => void;
  busy?: boolean;
  /** Extra controls, e.g. a drag handle in the editor. */
  handle?: ReactNode;
}

function GiftBox() {
  return (
    <svg viewBox="0 0 48 48" width="56" height="56" aria-hidden="true">
      <rect x="8" y="20" width="32" height="22" rx="2" fill="currentColor" opacity="0.18" />
      <rect x="6" y="14" width="36" height="8" rx="2" fill="currentColor" opacity="0.3" />
      <rect x="22" y="14" width="4" height="28" fill="currentColor" opacity="0.5" />
      <path d="M24 14c-4-6-10-6-10-2s6 2 10 2c4 0 10 2 10-2s-6-4-10 2z" fill="currentColor" opacity="0.5" />
    </svg>
  );
}

function GiftImage({ src }: { src: string | null }) {
  const [failed, setFailed] = useState<string | null>(null);
  const show = src && failed !== src;
  return (
    <div className="gift-image">
      {show ? <img src={src} alt="" loading="lazy" onError={() => setFailed(src)} /> : <GiftBox />}
    </div>
  );
}

/** §11 item 2 and §12: one gift. Owner mode never looks at claim fields, even if the object carries them (§6). */
export function GiftCard({ item, mode, onClaim, onUnclaim, onEdit, onDelete, busy, handle }: Props) {
  const price = formatPrice(item.price_cents, item.currency);
  const store = storeName(item.url);
  const giver = mode === "giver" ? (item as GiverItem) : null;
  const claimed = giver?.claimed ?? false;
  const mine = giver?.claimed_by_me ?? false;
  const claimedBy = mine ? giver?.claimed_by : null;

  return (
    <article className={claimed && !mine ? "card gift dimmed" : "card gift"} aria-label={item.title}>
      <GiftImage src={item.image_url} />
      <div className="gift-body">
        <div className="gift-badges">
          {item.most_wanted && (
            <span className="badge" title="Most wanted">
              ★ Most wanted
            </span>
          )}
          {item.quantity > 1 && <span className="badge badge-quiet">×{item.quantity}</span>}
          {giver && claimed && <span className="badge">{mine ? `Claimed by ${claimedBy || "you"}` : "Claimed"}</span>}
          {handle}
        </div>
        <h3 className="card-title">{item.title}</h3>
        {(price || store) && (
          <div className="gift-meta">
            {price && <span className="price">{price}</span>}
            {store && <span className="store">{store}</span>}
          </div>
        )}
        {item.description && <p className="gift-description">{item.description}</p>}
      </div>
      <div className="gift-actions">
        {item.url && (
          <a className="button" href={item.url} target="_blank" rel="noopener noreferrer">
            Visit store
          </a>
        )}
        {giver && !claimed && onClaim && (
          <button type="button" className="button button-primary" onClick={onClaim} disabled={busy}>
            Claim
          </button>
        )}
        {giver && mine && onUnclaim && (
          <button type="button" className="button" onClick={onUnclaim} disabled={busy}>
            Unclaim
          </button>
        )}
        {mode === "owner" && onEdit && (
          <button type="button" className="button" onClick={onEdit}>
            Edit
          </button>
        )}
        {mode === "owner" && onDelete && (
          <button type="button" className="button button-danger" onClick={onDelete}>
            Delete
          </button>
        )}
      </div>
    </article>
  );
}
