import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError, errorMessage, type GiverItem, type OwnerItem, type ProfileView } from "../api";
import { GiftCard } from "../components/GiftCard";
import { Avatar } from "../components/PeopleTable";
import { Card, ErrorState, Loading } from "../components/States";
import { Toast, useToast } from "../components/Toast";
import BackToDashboard from "../components/BackToDashboard";

export type SortKey = "most_wanted" | "price" | "newest";

const SORTS: { value: SortKey; label: string }[] = [
  { value: "most_wanted", label: "Most wanted" },
  { value: "price", label: "Price: low to high" },
  { value: "newest", label: "Newest" },
];

/** The shown order: unclaimed before claimed, then the chosen sort, then the owner's order. */
export function sortItems(items: GiverItem[], sort: SortKey): GiverItem[] {
  const byKey = (a: GiverItem, b: GiverItem): number => {
    if (sort === "most_wanted") return Number(b.most_wanted) - Number(a.most_wanted);
    if (sort === "price") return (a.price_cents ?? Infinity) - (b.price_cents ?? Infinity);
    return b.id - a.id; // ids grow, so the newest has the highest
  };
  return [...items].sort(
    (a, b) => Number(a.claimed) - Number(b.claimed) || byKey(a, b) || a.position - b.position || a.id - b.id,
  );
}

/** A person's own list arrives in the owner view (no claim fields) even on this page. */
function isGiverView(items: (OwnerItem | GiverItem)[]): items is GiverItem[] {
  return items.every((i) => "claimed" in i);
}

/** §11 item 2: someone's wishlist, as a giver sees it. */
export default function Wishlist() {
  const { id } = useParams();
  const [data, setData] = useState<ProfileView<GiverItem | OwnerItem> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [sort, setSort] = useState<SortKey>("most_wanted");
  const [busy, setBusy] = useState<Set<number>>(new Set());
  const [toast, showToast] = useToast();
  const latest = useRef(0);

  const load = useCallback(async () => {
    const seq = ++latest.current;
    try {
      const fresh = await api.get<ProfileView<GiverItem | OwnerItem>>(`/profiles/${id}`);
      if (seq !== latest.current) return;
      setData(fresh);
      setError(null);
      setNotFound(false);
    } catch (e) {
      if (seq !== latest.current) return;
      if (e instanceof ApiError && (e.status === 404 || e.status === 422)) setNotFound(true);
      else setError(errorMessage(e));
    }
  }, [id]);

  useEffect(() => {
    setData(null);
    setError(null);
    setNotFound(false);
    void load();
  }, [load]);

  function patchItem(itemId: number, change: Partial<GiverItem>) {
    setData((d) => d && { ...d, items: d.items.map((i) => (i.id === itemId ? { ...i, ...change } : i)) });
  }

  async function toggleClaim(item: GiverItem, claim: boolean) {
    latest.current++; // an in-flight reload predates this change
    setBusy((b) => new Set(b).add(item.id));
    patchItem(item.id, { claimed: claim, claimed_by_me: claim, claimed_by: null });
    try {
      const res = claim
        ? await api.post<{ item: GiverItem }>(`/items/${item.id}/claim`)
        : await api.del<{ item: GiverItem }>(`/items/${item.id}/claim`);
      patchItem(item.id, { claimed: res.item.claimed, claimed_by_me: res.item.claimed_by_me,
        claimed_by: res.item.claimed_by });
    } catch (e) {
      if (claim && e instanceof ApiError && e.code === "already_claimed") {
        patchItem(item.id, { claimed: true, claimed_by_me: false, claimed_by: null });
        showToast("Someone just claimed this");
      } else {
        patchItem(item.id, { claimed: item.claimed, claimed_by_me: item.claimed_by_me, claimed_by: item.claimed_by });
        showToast(errorMessage(e));
      }
    } finally {
      setBusy((b) => {
        const next = new Set(b);
        next.delete(item.id);
        return next;
      });
    }
  }

  if (notFound) {
    return (
      <Card>
        <h1>List not found</h1>
        <p className="muted">This wishlist doesn't exist or isn't shared with you.</p>
        <Link className="button" to="/">
          Back to the dashboard
        </Link>
      </Card>
    );
  }
  if (data === null) return error ? <ErrorState message={error} onRetry={load} /> : <Loading />;

  const { profile, items } = data;
  const giverView = isGiverView(items);
  const shown = giverView ? sortItems(items, sort) : sortItems(items.map((i) => ({ ...i, claimed: false,
    claimed_by_me: false, claimed_by: null })), sort);

  return (
    <main className="page wishlist">
      <BackToDashboard />
      <header className="wishlist-head">
        <Avatar name={profile.name} url={profile.avatar_url} />
        <div className="wishlist-title">
          <h1>{profile.name}</h1>
          {profile.note && <p className="wishlist-note">{profile.note}</p>}
        </div>
        {data.can_edit && (
          <Link className="button" to={profile.kind === "kid" ? `/p/${profile.id}/edit` : "/me"}>
            Edit list
          </Link>
        )}
      </header>

      <div className="section-head">
        <p className="muted">
          {items.length === 1 ? "1 gift" : `${items.length} gifts`}
        </p>
        <label className="sort">
          <span className="muted">Sort</span>{" "}
          <select className="select" value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
            {SORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {items.length === 0 ? (
        <div className="card">
          <p className="muted">Nothing on this list yet.</p>
        </div>
      ) : (
        <div className="gift-grid">
          {shown.map((item) =>
            giverView ? (
              <GiftCard
                key={item.id}
                item={item}
                mode="giver"
                busy={busy.has(item.id)}
                onClaim={() => void toggleClaim(item, true)}
                onUnclaim={() => void toggleClaim(item, false)}
              />
            ) : (
              <GiftCard key={item.id} item={item} mode="owner" />
            ),
          )}
        </div>
      )}

      <Toast message={toast} />
    </main>
  );
}
