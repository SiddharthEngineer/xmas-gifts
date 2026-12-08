import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  api,
  errorMessage,
  type AddNuclearMembersResult,
  type AdminKid,
  type FamilyNuclearView,
  type NuclearFamily,
} from "../api";
import ConfirmSheet from "../components/ConfirmSheet";
import { KidParents, ParentPicker, type Run } from "./AdminKids";
import { familyKids, personLabel, type SectionProps } from "./adminRoster";

const PATH = "/admin/nuclear-families";

type Confirm =
  | { kind: "delete"; nf: NuclearFamily }
  | { kind: "member"; nf: NuclearFamily; email: string; label: string }
  | { kind: "kid"; nf: NuclearFamily; kid: { id: number; name: string } }
  | { kind: "move"; nf: NuclearFamily; kid: { id: number; name: string }; from: string }
  | { kind: "parent"; kid: AdminKid; email: string; label: string };

interface Data {
  view: FamilyNuclearView;
  /** Every household, to tell where an adult or a kid already is even when that household isn't on this dashboard. */
  all: NuclearFamily[];
  kids: AdminKid[];
}

/** §11 item 4: the Nuclear families section of a family dashboard. Households (§5) anchored here or linked to this
 * family; create, rename, delete, adults and kids chosen from this family's roster, and recovery of unlinked legacy
 * households. */
export default function FamilyNuclear({ family, version, onChanged }: SectionProps) {
  const [data, setData] = useState<Data | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [newName, setNewName] = useState("");
  // Kids whose parent list is open, kept across reloads (the section stays mounted; a new family remounts it).
  const [openParents, setOpenParents] = useState<Set<number>>(new Set());
  const [recover, setRecover] = useState("");
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const archived = family.archived_at !== null;

  const reload = useCallback(async () => {
    try {
      const [view, all, kids] = await Promise.all([
        api.get<FamilyNuclearView>(`${PATH}?family_id=${family.id}`),
        api.get<NuclearFamily[]>(PATH),
        api.get<{ kids: AdminKid[] }>("/admin/kids"),
      ]);
      setData({ view, all, kids: kids.kids });
      setLoadError(null);
    } catch (e) {
      setLoadError(errorMessage(e));
    }
  }, [family.id]);

  useEffect(() => {
    void reload();
  }, [reload, version]);

  const run: Run = async (action) => {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      onChanged();
      return true;
    } catch (e) {
      setActionError(errorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  function toggleParents(kidId: number) {
    setOpenParents((open) => {
      const next = new Set(open);
      if (!next.delete(kidId)) next.add(kidId);
      return next;
    });
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!newName.trim()) return;
    const ok = await run(async () => {
      await api.post<NuclearFamily>(PATH, { name: newName.trim(), family_id: family.id });
    });
    if (ok) setNewName("");
  }

  function putKid(nf: NuclearFamily, kidId: number): Promise<boolean> {
    return run(async () => {
      await api.put<NuclearFamily>(`${PATH}/${nf.id}/kids/${kidId}`);
    });
  }

  function attach(e: FormEvent) {
    e.preventDefault();
    if (!recover) return;
    void run(async () => {
      await api.post<NuclearFamily>(`${PATH}/${recover}/attach`, { family_id: family.id });
      setRecover("");
    });
  }

  async function confirmed() {
    if (!confirm) return;
    const c = confirm;
    setConfirm(null);
    if (c.kind === "move") return void (await putKid(c.nf, c.kid.id));
    await run(async () => {
      if (c.kind === "parent") await api.del(`/admin/kids/${c.kid.id}/parents/${encodeURIComponent(c.email)}`);
      else if (c.kind === "delete") await api.del(`${PATH}/${c.nf.id}`);
      else if (c.kind === "member") await api.del(`${PATH}/${c.nf.id}/members/${encodeURIComponent(c.email)}`);
      else await api.del(`${PATH}/${c.nf.id}/kids/${c.kid.id}`);
    });
  }

  const head = (
    <>
      <h2 id="nuclear-title">Nuclear families</h2>
      <p className="field-hint">
        A nuclear family is a household. Its adults manage its kids, as well as each kid's own parents. Families still
        decide who sees whose list. A person can be in only one nuclear family. A parent who hasn't signed in yet gets
        the kid on first sign-in.
      </p>
    </>
  );

  if (data === null)
    return (
      <section className="card stack" aria-labelledby="nuclear-title">
        {head}
        {loadError ? (
          <p className="error" role="alert">
            {loadError}{" "}
            <button type="button" className="link-button" onClick={() => void reload()}>
              Retry
            </button>
          </p>
        ) : (
          <p className="muted">Loading nuclear families…</p>
        )}
      </section>
    );

  const { view } = data;
  // Where every adult and kid is now, across all households.
  const adultIn = new Map<string, NuclearFamily>();
  const kidIn = new Map<number, NuclearFamily>();
  for (const nf of data.all) {
    for (const m of nf.members) adultIn.set(m.email, nf);
    for (const k of nf.kids) kidIn.set(k.id, nf);
  }
  const kidsById = new Map(data.kids.map((k) => [k.id, k]));
  const kids = familyKids(data.kids, family);
  const shown = new Set(view.nuclear_families.flatMap((nf) => nf.kids.map((k) => k.id)));
  const loose = kids.filter((k) => !shown.has(k.id));

  /** Put a family kid in a household, asking first when it moves out of another one. */
  function place(nf: NuclearFamily, kid: { id: number; name: string }): Promise<boolean> {
    const from = kidIn.get(kid.id);
    if (from && from.id !== nf.id) {
      setConfirm({ kind: "move", nf, kid, from: from.name });
      return Promise.resolve(true);
    }
    return putKid(nf, kid.id);
  }

  const shared = { family, busy, run, adultIn, kidIn, kidsById, kids, openParents, toggleParents, setConfirm, place };

  return (
    <section className="card stack" aria-labelledby="nuclear-title">
      {head}
      {archived && (
        <p className="muted">This family is archived: its households are shown as they are, without changes here.</p>
      )}
      {actionError && (
        <p className="error" role="alert">
          {actionError}
        </p>
      )}

      {view.nuclear_families.length === 0 && <p className="muted">No nuclear families yet.</p>}

      {view.nuclear_families.length > 0 && (
        <div className="households">
          {view.nuclear_families.map((nf) => (
            <Household key={nf.id} nf={nf} {...shared} />
          ))}
        </div>
      )}

      {loose.length > 0 && (
        <div className="stack" role="group" aria-labelledby="loose-title">
          <h3 id="loose-title">Kids without a household here</h3>
          <ul className="managers household-kids" aria-label="Kids without a household here">
            {loose.map((kid) => (
              <LooseKid key={kid.id} kid={kid} households={view.nuclear_families} {...shared} />
            ))}
          </ul>
        </div>
      )}

      {!archived && (
        <form className="manager-add" onSubmit={(e) => void create(e)} aria-label="New nuclear family">
          <input
            className="input"
            aria-label="New nuclear family name"
            placeholder="New nuclear family"
            maxLength={200}
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
          />
          <button type="submit" className="button button-primary button-small" disabled={busy || !newName.trim()}>
            Create
          </button>
        </form>
      )}

      {!archived && view.unlinked.length > 0 && (
        <form className="stack" onSubmit={attach} aria-labelledby="recover-title">
          <h3 id="recover-title">Unlinked households</h3>
          <p className="field-hint">
            Older households that show on no family's dashboard. Attaching one shows it here; it changes none of its
            adults, kids or claims.
          </p>
          <div className="manager-add">
            <select
              className="input"
              aria-label="Unlinked household to attach"
              value={recover}
              onChange={(e) => setRecover(e.target.value)}
            >
              <option value="">Choose a household…</option>
              {view.unlinked.map((nf) => (
                <option key={nf.id} value={nf.id}>
                  {nf.name}
                  {nf.members.length ? ` (${nf.members.map((m) => m.name ?? m.email).join(", ")})` : ""}
                </option>
              ))}
            </select>
            <button type="submit" className="button button-small" disabled={busy || !recover}>
              Attach here
            </button>
          </div>
        </form>
      )}

      {confirm && (
        <ConfirmSheet
          title={
            confirm.kind === "parent"
              ? `Remove ${confirm.label} from ${confirm.kid.name}?`
              : confirm.kind === "delete"
              ? `Delete ${confirm.nf.name}?`
              : confirm.kind === "member"
                ? `Remove ${confirm.label} from ${confirm.nf.name}?`
                : confirm.kind === "kid"
                  ? `Take ${confirm.kid.name} out of ${confirm.nf.name}?`
                  : `Move ${confirm.kid.name} to ${confirm.nf.name}?`
          }
          body={
            confirm.kind === "parent"
              ? `They stop seeing and editing ${confirm.kid.name}'s list.`
              : confirm.kind === "delete"
              ? "Its kids keep their own parents; its adults stop managing kids through it."
              : confirm.kind === "member"
                ? `They stop managing ${confirm.nf.name}'s kids, unless they are a kid's own parent.`
                : confirm.kind === "kid"
                  ? `Only ${confirm.kid.name}'s own parents manage the list afterwards.`
                  : `${confirm.kid.name} leaves ${confirm.from}; its adults stop managing ${confirm.kid.name} unless they are a parent.`
          }
          action={
            confirm.kind === "parent"
              ? "Remove"
              : confirm.kind === "delete"
              ? "Delete"
              : confirm.kind === "member"
                ? "Remove"
                : confirm.kind === "kid"
                  ? "Take out"
                  : "Move"
          }
          danger={confirm.kind !== "move"}
          onConfirm={() => void confirmed()}
          onCancel={() => setConfirm(null)}
        />
      )}
    </section>
  );
}

/** What the section hands each household panel and loose-kid row. */
interface Shared {
  family: SectionProps["family"];
  busy: boolean;
  run: Run;
  adultIn: Map<string, NuclearFamily>;
  kidIn: Map<number, NuclearFamily>;
  kidsById: Map<number, AdminKid>;
  /** The family's kids (seen through a parent, or with a pending parent on its roster). */
  kids: AdminKid[];
  openParents: Set<number>;
  toggleParents: (kidId: number) => void;
  setConfirm: (c: Confirm) => void;
  place: (nf: NuclearFamily, kid: { id: number; name: string }) => Promise<boolean>;
}

/** A kid's Parents toggle and, when open, its parent list (§5 managers). */
function ParentsToggle({ kid, shared }: { kid: AdminKid | undefined; shared: Shared }) {
  if (!kid) return null;
  const open = shared.openParents.has(kid.id);
  return (
    <button
      type="button"
      className="link-button"
      aria-expanded={open}
      aria-controls={`kid-parents-${kid.id}`}
      onClick={() => shared.toggleParents(kid.id)}
    >
      Parents ({kid.parents.length})
    </button>
  );
}

function ParentsPanel({ kid, shared }: { kid: AdminKid | undefined; shared: Shared }) {
  if (!kid || !shared.openParents.has(kid.id)) return null;
  return (
    <div id={`kid-parents-${kid.id}`} className="kid-parents-panel">
      <KidParents
        kid={kid}
        family={shared.family}
        busy={shared.busy}
        run={shared.run}
        onRemove={(k, email, label) => shared.setConfirm({ kind: "parent", kid: k, email, label })}
      />
    </div>
  );
}

/** One household as a disclosure (plan wishlists-17): collapsed, only its name; open, Edit (inline rename), Adults
 * with the roster picker below them, Kids with parents, Put in, Add kid (created straight into it), and Delete. */
function Household({ nf, ...shared }: Shared & { nf: NuclearFamily & { anchored: boolean } }) {
  const { family, busy, run, adultIn, kidIn, kidsById, kids, setConfirm, place } = shared;
  const archived = family.archived_at !== null;
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(nf.name);
  const [adult, setAdult] = useState("");
  const [result, setResult] = useState<AddNuclearMembersResult | null>(null);
  const [pick, setPick] = useState("");
  const [kidName, setKidName] = useState("");
  const [kidParents, setKidParents] = useState<string[] | null>(null);
  const editButton = useRef<HTMLButtonElement>(null);
  const kidField = useRef<HTMLInputElement>(null);
  const returnFocus = useRef(false);
  const panelId = `nf-panel-${nf.id}`;

  useEffect(() => {
    if (!editing && returnFocus.current) {
      returnFocus.current = false;
      editButton.current?.focus();
    }
  }, [editing]);

  function startEdit() {
    setDraft(nf.name);
    setEditing(true);
  }

  function stopEdit() {
    returnFocus.current = true;
    setEditing(false);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    const name = draft.trim();
    if (!name) return;
    if (name === nf.name) return stopEdit();
    if (await run(async () => void (await api.patch<NuclearFamily>(`${PATH}/${nf.id}`, { name })))) stopEdit();
  }

  async function addAdult(e: FormEvent) {
    e.preventDefault();
    if (!adult) return;
    const email = adult;
    const ok = await run(async () => {
      setResult(await api.post<AddNuclearMembersResult>(`${PATH}/${nf.id}/members`, { emails: [email] }));
    });
    if (ok) setAdult("");
  }

  async function putIn(e: FormEvent) {
    e.preventDefault();
    const kid = kids.find((k) => k.id === Number(pick));
    if (kid && (await place(nf, kid))) setPick("");
  }

  const roster = new Set(family.members.map((m) => m.email));
  // New kids start with this household's adults from the roster ticked as parents; ticking changes that.
  const defaultParents = nf.members.filter((m) => roster.has(m.email)).map((m) => m.email);
  const parents = kidParents ?? defaultParents;

  function toggleKidParent(email: string) {
    setKidParents((list) => {
      const current = list ?? defaultParents;
      return current.includes(email) ? current.filter((x) => x !== email) : [...current, email];
    });
  }

  async function addKid(e: FormEvent) {
    e.preventDefault();
    const name = kidName.trim();
    if (!name || parents.length === 0) return;
    const ok = await run(async () => {
      await api.post<{ kid: AdminKid; nuclear_family: NuclearFamily }>("/admin/kids", {
        name,
        parent_emails: parents,
        family_id: family.id,
        nuclear_family_id: nf.id,
      });
    });
    if (ok) {
      setKidName("");
      setKidParents(null);
      kidField.current?.focus();
    }
  }

  const adultChoices = family.members.filter((m) => !nf.members.some((n) => n.email === m.email));
  const conflict = adult ? adultIn.get(adult) : undefined;
  const kidChoices = kids.filter((k) => !nf.kids.some((n) => n.id === k.id));

  return (
    <div className={open ? "household open" : "household"} role="group" aria-label={nf.name}>
      <div className="household-head">
        {editing ? (
          <form className="manager-add household-rename" onSubmit={(e) => void save(e)}>
            <input
              className="input"
              aria-label={`Name of ${nf.name}`}
              maxLength={200}
              autoFocus
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => e.key === "Escape" && stopEdit()}
            />
            <button type="submit" className="button button-primary button-small" disabled={busy || !draft.trim()}>
              Save
            </button>
            <button type="button" className="button button-small" onClick={stopEdit}>
              Cancel
            </button>
          </form>
        ) : (
          <>
            <h3 className="household-title">
              <button
                type="button"
                className="disclosure"
                aria-expanded={open}
                aria-controls={panelId}
                onClick={() => setOpen((o) => !o)}
              >
                <span className="disclosure-icon" aria-hidden="true">
                  ▸
                </span>
                {nf.name}
              </button>
            </h3>
            {open && !archived && (
              <button
                ref={editButton}
                type="button"
                className="link-button"
                aria-label={`Edit ${nf.name}`}
                onClick={startEdit}
              >
                Edit
              </button>
            )}
          </>
        )}
      </div>

      {open && (
        <div id={panelId} className="household-body">
          {!nf.anchored && <p className="field-hint">Shared: anchored to another family's dashboard.</p>}

          <h4>Adults</h4>
          {nf.members.length > 0 && (
            <ul className="managers" aria-label={`${nf.name} adults`}>
              {nf.members.map((m) => (
                <li key={m.email}>
                  <span className="manager-text">
                    {m.name ?? m.email}
                    {m.name && <span className="muted"> · {m.email}</span>}
                    {!m.signed_in && <span className="muted"> · not signed in yet</span>}
                    {!roster.has(m.email) && <span className="muted"> · not in {family.name}</span>}
                  </span>
                  {!archived && (
                    <button
                      type="button"
                      className="link-button"
                      disabled={busy}
                      onClick={() => setConfirm({ kind: "member", nf, email: m.email, label: m.name ?? m.email })}
                    >
                      Remove
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {!archived && adultChoices.length > 0 && (
            <form className="manager-add" onSubmit={(e) => void addAdult(e)}>
              <select
                className="input"
                aria-label={`Adult to add to ${nf.name}`}
                value={adult}
                onChange={(e) => setAdult(e.target.value)}
              >
                <option value="">Add an adult from the family…</option>
                {adultChoices.map((m) => {
                  const elsewhere = adultIn.get(m.email);
                  return (
                    <option key={m.email} value={m.email}>
                      {personLabel(m)}
                      {elsewhere ? ` (in ${elsewhere.name})` : ""}
                    </option>
                  );
                })}
              </select>
              <button type="submit" className="button button-small" disabled={busy || !adult || !!conflict}>
                Add
              </button>
            </form>
          )}
          {conflict && (
            <p className="error" role="alert">
              {adult} is already in {conflict.name}. A person can be in only one nuclear family: remove them there first.
            </p>
          )}
          {result && (
            <ul className="add-result" aria-live="polite">
              <li>Added: {result.added.length ? result.added.join(", ") : "none"}</li>
              {result.skipped.length > 0 && <li>Skipped (already in it): {result.skipped.join(", ")}</li>}
              {result.elsewhere.length > 0 && (
                <li className="error">Already in another nuclear family: {result.elsewhere.join(", ")}</li>
              )}
              {result.invalid.length > 0 && <li className="error">Invalid: {result.invalid.join(", ")}</li>}
            </ul>
          )}

          <h4>Kids</h4>
          {nf.kids.length > 0 && (
            <ul className="managers household-kids" aria-label={`${nf.name} kids`}>
              {nf.kids.map((k) => (
                <li key={k.id}>
                  <div className="kid-row">
                    <span className="manager-text">{k.name}</span>
                    <span className="kid-actions">
                      <ParentsToggle kid={kidsById.get(k.id)} shared={shared} />
                      {!archived && (
                        <button
                          type="button"
                          className="link-button"
                          disabled={busy}
                          onClick={() => setConfirm({ kind: "kid", nf, kid: k })}
                        >
                          Take out
                        </button>
                      )}
                    </span>
                  </div>
                  <ParentsPanel kid={kidsById.get(k.id)} shared={shared} />
                </li>
              ))}
            </ul>
          )}
          {!archived && (
            <form className="stack" onSubmit={(e) => void addKid(e)} aria-label={`New kid in ${nf.name}`}>
              <div className="manager-add">
                <input
                  ref={kidField}
                  className="input"
                  aria-label={`New kid in ${nf.name}`}
                  placeholder="Kid's name"
                  maxLength={60}
                  value={kidName}
                  onChange={(e) => setKidName(e.target.value)}
                />
                <button
                  type="submit"
                  className="button button-primary button-small"
                  disabled={busy || !kidName.trim() || parents.length === 0}
                >
                  Add kid
                </button>
              </div>
              {kidName.trim() && <ParentPicker family={family} chosen={parents} onToggle={toggleKidParent} />}
            </form>
          )}
          {!archived && kidChoices.length > 0 && (
            <form className="manager-add" onSubmit={(e) => void putIn(e)}>
              <select
                className="input"
                aria-label={`Kid to put in ${nf.name}`}
                value={pick}
                onChange={(e) => setPick(e.target.value)}
              >
                <option value="">Put in an existing kid…</option>
                {kidChoices.map((k) => {
                  const from = kidIn.get(k.id);
                  return (
                    <option key={k.id} value={k.id}>
                      {k.name}
                      {from ? ` (moves from ${from.name})` : ""}
                    </option>
                  );
                })}
              </select>
              <button type="submit" className="button button-small" disabled={busy || !pick}>
                Put in
              </button>
            </form>
          )}

          {!archived && (
            <div>
              <button
                type="button"
                className="button button-danger button-small"
                disabled={busy}
                onClick={() => setConfirm({ kind: "delete", nf })}
              >
                Delete nuclear family
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** A family kid not in any household on this dashboard: its parents, and a household to put it in. */
function LooseKid({ kid, households, ...shared }: Shared & { kid: AdminKid; households: NuclearFamily[] }) {
  const [target, setTarget] = useState("");
  const archived = shared.family.archived_at !== null;
  const elsewhere = shared.kidIn.get(kid.id);

  async function putIn(e: FormEvent) {
    e.preventDefault();
    const nf = households.find((n) => n.id === Number(target));
    if (nf && (await shared.place(nf, kid))) setTarget("");
  }

  return (
    <li>
      <div className="kid-row">
        <span className="manager-text">
          {kid.name}
          {elsewhere && <span className="muted"> · in {elsewhere.name}</span>}
        </span>
        <span className="kid-actions">
          <ParentsToggle kid={kid} shared={shared} />
        </span>
      </div>
      <ParentsPanel kid={kid} shared={shared} />
      {!archived && households.length > 0 && (
        <form className="manager-add" onSubmit={(e) => void putIn(e)}>
          <select
            className="input"
            aria-label={`Household for ${kid.name}`}
            value={target}
            onChange={(e) => setTarget(e.target.value)}
          >
            <option value="">Choose a household…</option>
            {households.map((nf) => (
              <option key={nf.id} value={nf.id}>
                {nf.name}
              </option>
            ))}
          </select>
          <button type="submit" className="button button-small" disabled={shared.busy || !target}>
            Put in
          </button>
        </form>
      )}
    </li>
  );
}
