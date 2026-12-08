import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  api,
  errorMessage,
  type AddNuclearMembersResult,
  type AdminKid,
  type FamilyNuclearView,
  type NuclearFamily,
} from "../api";
import AddRow from "../components/AddRow";
import ConfirmSheet from "../components/ConfirmSheet";
import { type Run } from "./AdminKids";
import { personLabel, type SectionProps } from "./adminRoster";

const PATH = "/admin/nuclear-families";

type Confirm =
  | { kind: "delete"; nf: NuclearFamily }
  | { kind: "member"; nf: NuclearFamily; email: string; label: string }
  | { kind: "kid"; nf: NuclearFamily; kid: NuclearKid }
  | { kind: "move"; nf: NuclearFamily; kid: { id: number; name: string }; from: string };

type NuclearKid = NuclearFamily["kids"][number];

function ideasText(n: number): string {
  return `${n} ${n === 1 ? "idea" : "ideas"}`;
}

/** What the confirm sheet says when a kid is taken out: a kid lives only in a household, so it is deleted. */
function kidDeleteBody(kid: NuclearKid): string {
  return kid.ideas > 0
    ? `Warning: a kid must be in a nuclear family, so ${kid.name} will be deleted, with their wishlist of ${ideasText(kid.ideas)}. This can't be undone.`
    : `A kid must be in a nuclear family, so ${kid.name} will be deleted.`;
}

/** The same for deleting a household: its kids go with it. */
function householdDeleteBody(nf: NuclearFamily): string {
  if (nf.kids.length === 0) return "Its adults are free to join another nuclear family.";
  const withLists = nf.kids.filter((k) => k.ideas > 0);
  const names = nf.kids.map((k) => k.name).join(", ");
  return withLists.length > 0
    ? `Warning: its kids (${names}) will be deleted too, including the wishlists of ${withLists
        .map((k) => `${k.name} (${ideasText(k.ideas)})`)
        .join(", ")}. This can't be undone.`
    : `Its kids (${names}) will be deleted too.`;
}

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
      if (c.kind === "delete") await api.del(`${PATH}/${c.nf.id}`);
      else if (c.kind === "member") await api.del(`${PATH}/${c.nf.id}/members/${encodeURIComponent(c.email)}`);
      else await api.del(`${PATH}/${c.nf.id}/kids/${c.kid.id}`);
    });
  }

  const head = (
    <>
      <h2 id="nuclear-title">Nuclear families</h2>
      <p className="field-hint">
        A nuclear family is a household: its adults manage its kids. Families still decide who sees whose list. An adult
        can be in only one nuclear family, and a kid must be in one: taking a kid out deletes them.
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

  /** Put a kid in a household, asking first when it moves out of another one. */
  function place(nf: NuclearFamily, kid: { id: number; name: string }): Promise<boolean> {
    const from = kidIn.get(kid.id);
    if (from && from.id !== nf.id) {
      setConfirm({ kind: "move", nf, kid, from: from.name });
      return Promise.resolve(true);
    }
    return putKid(nf, kid.id);
  }

  const shared = { family, busy, run, adultIn, kidIn, allKids: data.kids, setConfirm, place };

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
            confirm.kind === "delete"
              ? `Delete ${confirm.nf.name}?`
              : confirm.kind === "member"
                ? `Remove ${confirm.label} from ${confirm.nf.name}?`
                : confirm.kind === "kid"
                  ? `Remove ${confirm.kid.name} from ${confirm.nf.name}?`
                  : `Move ${confirm.kid.name} to ${confirm.nf.name}?`
          }
          body={
            confirm.kind === "delete"
              ? householdDeleteBody(confirm.nf)
              : confirm.kind === "member"
                ? `They stop managing ${confirm.nf.name}'s kids, unless they are a kid's own parent.`
                : confirm.kind === "kid"
                  ? kidDeleteBody(confirm.kid)
                  : `${confirm.kid.name} leaves ${confirm.from}; its adults stop managing ${confirm.kid.name} unless they are a parent.`
          }
          action={
            confirm.kind === "delete"
              ? "Delete"
              : confirm.kind === "member"
                ? "Remove"
                : confirm.kind === "kid"
                  ? confirm.kid.ideas > 0
                    ? "Delete kid and wishlist"
                    : "Remove"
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

/** What the section hands each household panel. */
interface Shared {
  family: SectionProps["family"];
  busy: boolean;
  run: Run;
  adultIn: Map<string, NuclearFamily>;
  kidIn: Map<number, NuclearFamily>;
  /** Every live kid: a kid's name is how the admin finds it. */
  allKids: AdminKid[];
  setConfirm: (c: Confirm) => void;
  place: (nf: NuclearFamily, kid: { id: number; name: string }) => Promise<boolean>;
}

/** One household as a disclosure: collapsed, only its name; open, Edit (inline rename), one table of its adults and
 * kids, "+ Add adult" (from the family's roster) and "+ Add kid" (an existing kid by name, or a new one), and Delete. */
function Household({ nf, ...shared }: Shared & { nf: NuclearFamily & { anchored: boolean } }) {
  const { family, busy, run, adultIn, kidIn, allKids, setConfirm, place } = shared;
  const archived = family.archived_at !== null;
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(nf.name);
  const editButton = useRef<HTMLButtonElement>(null);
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

  /** AddRow's contract: null when added (then the page reloads), else a message shown in the row. */
  async function attempt(action: () => Promise<string | null>): Promise<string | null> {
    let problem: string | null;
    try {
      problem = await action();
    } catch (e) {
      return errorMessage(e);
    }
    if (!problem) await run(async () => {});
    return problem;
  }

  function addAdult(email: string): Promise<string | null> {
    const elsewhere = adultIn.get(email);
    if (elsewhere && elsewhere.id !== nf.id)
      return Promise.resolve(`Already in ${elsewhere.name}: remove them there first.`);
    return attempt(async () => {
      const r = await api.post<AddNuclearMembersResult>(`${PATH}/${nf.id}/members`, { emails: [email] });
      if (r.elsewhere.length) return "Already in another nuclear family: remove them there first.";
      if (r.invalid.length) return "That isn't an email address.";
      return null;
    });
  }

  async function addKid(raw: string): Promise<string | null> {
    const name = raw.trim();
    const known = allKids.find((k) => k.name.toLocaleLowerCase() === name.toLocaleLowerCase());
    if (known) {
      if (nf.kids.some((k) => k.id === known.id)) return `${known.name} is already in ${nf.name}.`;
      return (await place(nf, known)) ? null : "Couldn't add that kid.";
    }
    if (nf.members.length === 0) return "Add an adult first: a new kid's parents are this household's adults.";
    return attempt(async () => {
      await api.post<NuclearFamily>(`${PATH}/${nf.id}/kids`, { name });
      return null;
    });
  }

  const roster = new Set(family.members.map((m) => m.email));
  const adultChoices = family.members
    .filter((m) => !nf.members.some((n) => n.email === m.email))
    .map((m) => {
      const elsewhere = adultIn.get(m.email);
      return {
        value: m.email,
        label: `${personLabel(m)}${elsewhere ? ` (in ${elsewhere.name})` : ""}`,
        disabled: !!elsewhere,
      };
    });
  const kidChoices = allKids
    .filter((k) => !nf.kids.some((n) => n.id === k.id))
    .map((k) => {
      const from = kidIn.get(k.id);
      return { value: k.name, label: from ? `in ${from.name}` : undefined };
    });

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

          <table className="admin-table" aria-label={`${nf.name} members`}>
            <thead>
              <tr>
                <th>Name</th>
                <th>Type</th>
                <th>Details</th>
                <th>
                  <span className="visually-hidden">Remove</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {nf.members.length + nf.kids.length === 0 && (
                <tr>
                  <td colSpan={4} className="muted">
                    Nobody yet.
                  </td>
                </tr>
              )}
              {nf.members.map((m) => (
                <tr key={m.email}>
                  <td>{m.name ?? <span className="muted">not signed in yet</span>}</td>
                  <td className="cell-nowrap">Adult</td>
                  <td className="cell-email">
                    {m.email}
                    {!roster.has(m.email) && <span className="muted"> · not in {family.name}</span>}
                  </td>
                  <td className="cell-nowrap">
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
                  </td>
                </tr>
              ))}
              {nf.kids.map((k) => (
                <tr key={`kid-${k.id}`}>
                  <td>{k.name}</td>
                  <td className="cell-nowrap">Kid</td>
                  <td className="muted">{ideasText(k.ideas)}</td>
                  <td className="cell-nowrap">
                    {!archived && (
                      <button
                        type="button"
                        className="link-button"
                        disabled={busy}
                        onClick={() => setConfirm({ kind: "kid", nf, kid: k })}
                      >
                        Remove
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {!archived && (
                <AddRow
                  colSpan={4}
                  action="Add adult"
                  label={`Adult to add to ${nf.name}`}
                  placeholder="Choose an adult from the family…"
                  options={adultChoices}
                  onAdd={addAdult}
                />
              )}
              {!archived && (
                <AddRow
                  colSpan={4}
                  action="Add kid"
                  label={`Kid to add to ${nf.name}`}
                  placeholder="Kid's name"
                  maxLength={60}
                  options={kidChoices}
                  freeText
                  hint="Pick an existing kid or type a new name. A kid's name is unique; a new kid's parents are this household's adults."
                  onAdd={addKid}
                />
              )}
            </tbody>
          </table>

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
