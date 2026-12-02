import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, ApiError, errorMessage, type OwnerItem, type Profile, type ProfileView } from "../api";
import { AddKidDialog } from "../components/AddKidDialog";
import { GiftCard } from "../components/GiftCard";
import { ItemSheet } from "../components/ItemSheet";
import { KidSettings } from "../components/KidSettings";
import { ListSwitcher } from "../components/ListSwitcher";
import { SeasonReview } from "../components/SeasonReview";
import { SortableGrid } from "../components/SortableGrid";
import { Card, ErrorState, Loading } from "../components/States";
import { Toast, useToast } from "../components/Toast";
import { useMe } from "../me";

function NoteEditor({ profile, onSaved }: { profile: Profile; onSaved: (p: Profile) => void }) {
  const [note, setNote] = useState(profile.note ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dirty = note.trim() !== (profile.note ?? "").trim();

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const res = await api.patch<{ profile: Profile }>(`/profiles/${profile.id}`, { note: note.trim() });
      onSaved(res.profile);
      setNote(res.profile.note ?? "");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="card stack note-editor" aria-labelledby="note-title">
      <label id="note-title" htmlFor="note">
        <strong>Sizes and favourites</strong>
      </label>
      <textarea
        id="note"
        className="input textarea"
        rows={2}
        maxLength={1000}
        placeholder="Shirt M, shoes 9, loves dark chocolate…"
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {dirty && (
        <div className="form-actions">
          <button type="button" className="button button-primary button-small" onClick={save} disabled={saving}>
            {saving ? "Saving…" : "Save note"}
          </button>
        </div>
      )}
    </section>
  );
}

/** §11 item 3: your own list (`/me`) or a kid's (`/p/:id/edit`), in the owner view: never anything about claims. */
export default function Editor() {
  const { me } = useMe();
  const params = useParams();
  const [search, setSearch] = useSearchParams();
  const profileId = params.id !== undefined ? Number(params.id) : me?.profile?.id;
  const [data, setData] = useState<ProfileView<OwnerItem> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  // undefined: closed; null: adding; an item: editing it.
  const [sheet, setSheet] = useState<OwnerItem | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<OwnerItem | null>(null);
  const [toast, showToast] = useToast();
  const latest = useRef(0);

  const load = useCallback(async () => {
    if (profileId === undefined || Number.isNaN(profileId)) return;
    const seq = ++latest.current;
    try {
      const fresh = await api.get<ProfileView<OwnerItem>>(`/profiles/${profileId}?view=owner`);
      if (seq !== latest.current) return;
      setData(fresh);
      setError(null);
      setNotFound(false);
    } catch (e) {
      if (seq !== latest.current) return;
      if (e instanceof ApiError && (e.status === 404 || e.status === 422)) setNotFound(true);
      else setError(errorMessage(e));
    }
  }, [profileId]);

  useEffect(() => {
    setData(null);
    setError(null);
    setNotFound(false);
    void load();
  }, [load]);

  if (me === null) return null;
  // `?addKid=1` (the "+ Add a kid" chip and switcher entry) opens the dialog over whichever list is showing.
  const closeAddKid = () => {
    const next = new URLSearchParams(search);
    next.delete("addKid");
    setSearch(next, { replace: true });
  };
  const addKid = search.get("addKid") === "1" && <AddKidDialog onClose={closeAddKid} />;
  if (profileId === undefined || Number.isNaN(profileId) || notFound) {
    return (
      <Card>
        <h1>List not found</h1>
        <p className="muted">You can't edit this list.</p>
        <Link className="button" to="/">
          Back to the dashboard
        </Link>
        {addKid}
      </Card>
    );
  }
  if (data === null) {
    return (
      <>
        {error ? <ErrorState message={error} onRetry={load} /> : <Loading />}
        {addKid}
      </>
    );
  }

  const { profile, items } = data;
  const setItems = (next: (items: OwnerItem[]) => OwnerItem[]) => setData((d) => d && { ...d, items: next(d.items) });

  function saved(item: OwnerItem) {
    latest.current++;
    setItems((list) => (list.some((i) => i.id === item.id) ? list.map((i) => (i.id === item.id ? item : i))
      : [...list, item]));
    setSheet(undefined);
  }

  async function reorder(ids: number[]) {
    const before = items;
    latest.current++;
    setItems((list) => ids.map((id) => list.find((i) => i.id === id)!).filter(Boolean));
    try {
      const res = await api.put<{ items: OwnerItem[] }>(`/profiles/${profile.id}/items/order`, { ids });
      setItems(() => res.items);
    } catch (e) {
      setItems(() => before);
      showToast(`Couldn't save the order: ${errorMessage(e)}`);
      if (e instanceof ApiError && e.code === "stale_order") void load();
    }
  }

  async function remove(item: OwnerItem) {
    setDeleting(null);
    latest.current++;
    setItems((list) => list.filter((i) => i.id !== item.id));
    try {
      await api.del(`/items/${item.id}`);
    } catch (e) {
      showToast(`Couldn't delete ${item.title}: ${errorMessage(e)}`);
      void load();
    }
  }

  return (
    <main className="page editor">
      <header className="wishlist-head">
        <div className="wishlist-title">
          <h1>{profile.kind === "kid" ? `${profile.name}'s wishlist` : "My wishlist"}</h1>
          <ListSwitcher me={me} current={profile} />
        </div>
        <Link className="button" to={`/p/${profile.id}`}>
          View as giver
        </Link>
      </header>

      <NoteEditor key={profile.id} profile={profile} onSaved={(p) => setData((d) => d && { ...d, profile: p })} />

      {profile.kind === "kid" && (
        <KidSettings key={profile.id} profile={profile} onSaved={(p) => setData((d) => d && { ...d, profile: p })} />
      )}

      <SortableGrid
        items={items}
        before={
          <button type="button" className="card gift gift-add" onClick={() => setSheet(null)}>
            <span className="gift-add-plus" aria-hidden="true">
              +
            </span>
            Add a gift
          </button>
        }
        onReorder={(ids) => void reorder(ids)}
        render={(item, handle) => (
          <GiftCard item={item} mode="owner" handle={handle} onEdit={() => setSheet(item)}
            onDelete={() => setDeleting(item)} />
        )}
      />

      {sheet !== undefined && (
        <ItemSheet profileId={profile.id} item={sheet} onSaved={saved} onClose={() => setSheet(undefined)} />
      )}

      {deleting && (
        <div className="sheet-backdrop" onClick={(e) => e.target === e.currentTarget && setDeleting(null)}>
          <div className="sheet stack" role="alertdialog" aria-modal="true" aria-labelledby="delete-title">
            <h2 id="delete-title">Delete “{deleting.title}”?</h2>
            <p className="muted">It comes off your list straight away.</p>
            <div className="form-actions">
              <button type="button" className="button button-danger" onClick={() => void remove(deleting)}>
                Delete
              </button>
              <button type="button" className="button" onClick={() => setDeleting(null)} autoFocus>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      <SeasonReview key={profile.id} profileId={profile.id} onDone={() => void load()} />
      {addKid}
      <Toast message={toast} />
    </main>
  );
}
