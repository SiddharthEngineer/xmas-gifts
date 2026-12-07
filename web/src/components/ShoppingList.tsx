import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, errorMessage, type DashboardPerson, type ShoppingClaim, type ShoppingList as ShoppingListData } from "../api";
import { cascade, STAGES, type Stage } from "../status";
import { ErrorState, Loading } from "./States";

const STAGE_LABEL: Record<Stage, string> = { purchased: "Purchased", shipped: "Shipped", delivered: "Delivered" };

export function formatPrice(cents: number): string {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(cents / 100);
}

/** "12", "12.5", "$1,200.00" → cents; "" → null; anything else → undefined. */
export function parsePrice(text: string): number | null | undefined {
  const t = text.trim().replace(/^\$/, "").replace(/,/g, "");
  if (t === "") return null;
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return undefined;
  return Math.round(parseFloat(t) * 100);
}

type Recipient = ShoppingListData["recipients"][number];

/** §11 item 1: your claims this season, grouped by person, with the three stages. */
export function ShoppingList({
  people,
  onChange,
  onError,
}: {
  /** Everyone on the dashboard, for a gift for someone you haven't claimed anything for yet. */
  people: DashboardPerson[];
  /** Called after any change, so the dashboard refetches its statuses. */
  onChange: () => void;
  onError: (message: string) => void;
}) {
  const [list, setList] = useState<ShoppingListData | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Claims removed optimistically; shown again if the server says no.
  const [hidden, setHidden] = useState<ReadonlySet<number>>(new Set());
  // Only the newest /shopping-list may update state, and only once no change is in flight: the last change to finish
  // reloads, so the list always ends up as the server has it.
  const latest = useRef(0);
  const pending = useRef(0);
  const loaded = useRef(false);

  const reload = useCallback(async () => {
    const seq = ++latest.current;
    try {
      const fresh = await api.get<ShoppingListData>("/shopping-list");
      if (seq === latest.current && pending.current === 0) {
        setList(fresh);
        setHidden(new Set());
        setError(null);
        loaded.current = true;
      }
    } catch (e) {
      if (seq !== latest.current) return;
      if (loaded.current) onError(`Couldn't refresh the shopping list: ${errorMessage(e)}`);
      else setError(errorMessage(e));
    }
  }, [onError]);

  useEffect(() => {
    void reload();
  }, [reload]);

  /** Run `request` after an optimistic update; on error `rollback` and toast. Then reload and tell the dashboard. */
  async function change(request: () => Promise<unknown>, rollback: () => void, failure: string) {
    pending.current++;
    try {
      await request();
    } catch (e) {
      rollback();
      onError(`${failure}: ${errorMessage(e)}`);
    } finally {
      pending.current--;
    }
    if (pending.current === 0) void reload();
    onChange();
  }

  function setStages(id: number, fn: (c: ShoppingClaim) => ShoppingClaim) {
    setList((l) => l && {
      ...l,
      recipients: l.recipients.map((r) => ({ ...r, claims: r.claims.map((c) => (c.id === id ? fn(c) : c)) })),
    });
  }

  function tick(claim: ShoppingClaim, stage: Stage, value: boolean) {
    const { purchased, shipped, delivered } = claim;
    setStages(claim.id, (c) => cascade(c, stage, value));
    void change(
      () => api.patch(`/claims/${claim.id}`, { [stage]: value }),
      () => setStages(claim.id, (c) => ({ ...c, purchased, shipped, delivered })),
      `Couldn't update "${claim.title}"`,
    );
  }

  function remove(claim: ShoppingClaim) {
    const toggle = (on: boolean) =>
      setHidden((h) => {
        const next = new Set(h);
        if (on) next.add(claim.id);
        else next.delete(claim.id);
        return next;
      });
    toggle(true);
    void change(() => api.del(`/claims/${claim.id}`), () => toggle(false), `Couldn't remove "${claim.title}"`);
  }

  async function addGift(recipientId: number, title: string, url: string | null, price_cents: number | null) {
    await api.post<ShoppingClaim>("/shopping-list", { recipient_profile_id: recipientId, title, url, price_cents });
    await reload();
    onChange();
  }

  if (list === null) return error ? <ErrorState message={error} onRetry={reload} /> : <Loading />;

  const recipients: Recipient[] = list.recipients
    .map((r) => ({ ...r, claims: r.claims.filter((c) => !hidden.has(c.id)) }))
    .filter((r) => r.claims.length > 0);
  const total = recipients.reduce((sum, r) => sum + r.claims.reduce((s, c) => s + (c.price_cents ?? 0), 0), 0);
  const listed = new Set(recipients.map((r) => r.recipient.profile_id));
  const others = people.filter((p) => !listed.has(p.profile_id));

  return (
    <section className="card stack shopping" aria-labelledby="shopping-title">
      <h2 id="shopping-title">Shopping list</h2>
      {recipients.length === 0 && (
        <p className="muted">Nothing yet. Claim gifts from people's lists and they'll show up here.</p>
      )}
      {recipients.map((r) => (
        <RecipientGroup key={r.recipient.profile_id} group={r} onTick={tick} onRemove={remove} onAdd={addGift} />
      ))}
      {others.length > 0 && (
        <CustomGiftForm label="+ Gift for someone else" people={others} onAdd={addGift} />
      )}
      <p className="shopping-total">
        Total <span className="price">{formatPrice(total)}</span>
      </p>
    </section>
  );
}

function RecipientGroup({
  group,
  onTick,
  onRemove,
  onAdd,
}: {
  group: Recipient;
  onTick: (claim: ShoppingClaim, stage: Stage, value: boolean) => void;
  onRemove: (claim: ShoppingClaim) => void;
  onAdd: (recipientId: number, title: string, url: string | null, price: number | null) => Promise<void>;
}) {
  const { recipient } = group;
  return (
    <div className="shopping-group">
      <h3>{recipient.name}</h3>
      <ul className="claims">
        {group.claims.map((c) => {
          const removable = c.custom || c.item_removed;
          return (
            <li key={c.id} className="claim">
              <div className="claim-main">
                {c.url ? (
                  <a className="card-title" href={c.url} target="_blank" rel="noopener noreferrer">
                    {c.title}
                  </a>
                ) : (
                  <span className="card-title">{c.title}</span>
                )}
                <span className="tags">
                  {!c.mine && <span className="tag">{c.giver_name}</span>}
                  {c.item_removed && <span className="tag tag-warn">Removed from their list</span>}
                  {c.item_edited && !c.item_removed && <span className="tag tag-warn">Edited since you claimed</span>}
                </span>
              </div>
              <span className="claim-price">{c.price_cents === null ? "" : formatPrice(c.price_cents)}</span>
              <div className="claim-stages">
                {STAGES.map((stage) => (
                  <label key={stage} className="check">
                    <input
                      type="checkbox"
                      checked={c[stage]}
                      onChange={(e) => onTick(c, stage, e.target.checked)}
                    />
                    <span>{STAGE_LABEL[stage]}</span>
                  </label>
                ))}
                {(removable || !c.purchased) && (
                  <button type="button" className="button button-small" onClick={() => onRemove(c)}>
                    {removable ? "Remove" : "Unclaim"}
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      <CustomGiftForm
        label="+ Gift not on their list"
        people={[{ profile_id: recipient.profile_id, name: recipient.name }]}
        onAdd={onAdd}
      />
    </div>
  );
}

/** Inline form for a gift you buy that isn't on their list: title, link, price. */
function CustomGiftForm({
  label,
  people,
  onAdd,
}: {
  label: string;
  people: { profile_id: number; name: string }[];
  onAdd: (recipientId: number, title: string, url: string | null, price: number | null) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [recipient, setRecipient] = useState(people[0].profile_id);
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [price, setPrice] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  if (!open) {
    return (
      <button type="button" className="link-button" onClick={() => setOpen(true)}>
        {label}
      </button>
    );
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const cents = parsePrice(price);
    if (cents === undefined) {
      setError("Enter the price as a number, like 12.50.");
      return;
    }
    // The picker's options can change under us; fall back to the first one.
    const target = people.some((p) => p.profile_id === recipient) ? recipient : people[0].profile_id;
    setSaving(true);
    setError(null);
    try {
      await onAdd(target, title.trim(), url.trim() || null, cents);
      setTitle("");
      setUrl("");
      setPrice("");
      setOpen(false);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="custom-gift" onSubmit={submit}>
      {people.length > 1 && (
        <label>
          For
          <select className="select" value={recipient} onChange={(e) => setRecipient(Number(e.target.value))}>
            {people.map((p) => (
              <option key={p.profile_id} value={p.profile_id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        Title
        <input className="input" required value={title} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <label>
        Link
        <input className="input" type="url" placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} />
      </label>
      <label>
        Price
        <input className="input" inputMode="decimal" placeholder="0.00" value={price} onChange={(e) => setPrice(e.target.value)} />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="form-actions">
        <button type="submit" className="button button-primary" disabled={saving || title.trim() === ""}>
          {saving ? "Adding…" : "Add gift"}
        </button>
        <button type="button" className="button" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </form>
  );
}
