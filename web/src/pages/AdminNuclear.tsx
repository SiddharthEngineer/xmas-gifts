import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, errorMessage, type AddNuclearMembersResult, type AdminKidParent, type NuclearFamily } from "../api";
import AddRow from "../components/AddRow";
import ConfirmSheet from "../components/ConfirmSheet";
import { type Run } from "./AdminKids";
import { personLabel } from "./adminRoster";

const PATH = "/admin/nuclear-families";

type Confirm =
  | { kind: "delete"; nf: NuclearFamily }
  | { kind: "member"; nf: NuclearFamily; email: string; label: string }
  | { kind: "kid"; nf: NuclearFamily; kid: NuclearKid };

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
  households: NuclearFamily[];
  /** Every adult on an active family's roster: who a household's adults are chosen from. */
  people: AdminKidParent[];
}

/** §11 item 4: the Nuclear families section of /admin. Households (§5) are site-wide: an adult is in at most one, a kid
 * in exactly one. Create, rename, delete, adults chosen from every family's roster, and kids added by name. */
export default function NuclearFamilies() {
  const [data, setData] = useState<Data | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [newName, setNewName] = useState("");
  const [confirm, setConfirm] = useState<Confirm | null>(null);

  const reload = useCallback(async () => {
    try {
      const [households, people] = await Promise.all([
        api.get<NuclearFamily[]>(PATH),
        api.get<{ people: AdminKidParent[] }>("/admin/people"),
      ]);
      setData({ households, people: people.people });
      setLoadError(null);
    } catch (e) {
      setLoadError(errorMessage(e));
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const run: Run = async (action) => {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      await reload();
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
    if (await run(async () => void (await api.post<NuclearFamily>(PATH, { name: newName.trim() })))) setNewName("");
  }

  async function confirmed() {
    if (!confirm) return;
    const c = confirm;
    setConfirm(null);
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
        can be in only one nuclear family and a kid in exactly one, so taking a kid out deletes them.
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

  // Which household every adult is in now.
  const adultIn = new Map<string, NuclearFamily>();
  for (const nf of data.households) for (const m of nf.members) adultIn.set(m.email, nf);

  const shared = { busy, run, adultIn, people: data.people, setConfirm };

  return (
    <section className="card stack" aria-labelledby="nuclear-title">
      {head}
      {actionError && (
        <p className="error" role="alert">
          {actionError}
        </p>
      )}

      {data.households.length === 0 && <p className="muted">No nuclear families yet.</p>}

      {data.households.length > 0 && (
        <div className="households">
          {data.households.map((nf) => (
            <Household key={nf.id} nf={nf} {...shared} />
          ))}
        </div>
      )}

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

      {confirm && (
        <ConfirmSheet
          title={
            confirm.kind === "delete"
              ? `Delete ${confirm.nf.name}?`
              : confirm.kind === "member"
                ? `Remove ${confirm.label} from ${confirm.nf.name}?`
                : `Remove ${confirm.kid.name} from ${confirm.nf.name}?`
          }
          body={
            confirm.kind === "delete"
              ? householdDeleteBody(confirm.nf)
              : confirm.kind === "member"
                ? `They stop managing ${confirm.nf.name}'s kids, unless they are a kid's own parent.`
                : kidDeleteBody(confirm.kid)
          }
          action={
            confirm.kind === "delete"
              ? "Delete"
              : confirm.kind === "member"
                ? "Remove"
                : confirm.kid.ideas > 0
                  ? "Delete kid and wishlist"
                  : "Remove"
          }
          danger
          onConfirm={() => void confirmed()}
          onCancel={() => setConfirm(null)}
        />
      )}
    </section>
  );
}

/** What the section hands each household panel. */
interface Shared {
  busy: boolean;
  run: Run;
  adultIn: Map<string, NuclearFamily>;
  people: AdminKidParent[];
  setConfirm: (c: Confirm) => void;
}

/** One household as a disclosure: collapsed, only its name; open, Edit (inline rename), one table of its adults and
 * kids, "+ Add adult" (from every family's roster) and "+ Add kid" (a new kid by name), and Delete. */
function Household({ nf, ...shared }: Shared & { nf: NuclearFamily }) {
  const { busy, run, adultIn, people, setConfirm } = shared;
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

  function addKid(raw: string): Promise<string | null> {
    if (nf.members.length === 0)
      return Promise.resolve("Add an adult first: a new kid's parents are this household's adults.");
    return attempt(async () => {
      await api.post<NuclearFamily>(`${PATH}/${nf.id}/kids`, { name: raw.trim() });
      return null;
    });
  }

  const adultChoices = people
    .filter((p) => !nf.members.some((n) => n.email === p.email))
    .map((p) => {
      const elsewhere = adultIn.get(p.email);
      return {
        value: p.email,
        label: `${personLabel(p)}${elsewhere ? ` (in ${elsewhere.name})` : ""}`,
        disabled: !!elsewhere,
      };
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
            {open && (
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
                  <td className="cell-email">{m.email}</td>
                  <td className="cell-nowrap">
                    <button
                      type="button"
                      className="link-button"
                      disabled={busy}
                      onClick={() => setConfirm({ kind: "member", nf, email: m.email, label: m.name ?? m.email })}
                    >
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
              {nf.kids.map((k) => (
                <tr key={`kid-${k.id}`}>
                  <td>{k.name}</td>
                  <td className="cell-nowrap">Kid</td>
                  <td className="muted">{ideasText(k.ideas)}</td>
                  <td className="cell-nowrap">
                    <button
                      type="button"
                      className="link-button"
                      disabled={busy}
                      onClick={() => setConfirm({ kind: "kid", nf, kid: k })}
                    >
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
              <AddRow
                colSpan={4}
                action="Add adult"
                label={`Adult to add to ${nf.name}`}
                placeholder="Choose an adult…"
                options={adultChoices}
                onAdd={addAdult}
              />
              <AddRow
                colSpan={4}
                action="Add kid"
                label={`Kid to add to ${nf.name}`}
                placeholder="Kid's name"
                maxLength={60}
                hint="A new kid: their name is unique, and their parents are this household's adults."
                onAdd={addKid}
              />
            </tbody>
          </table>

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
        </div>
      )}
    </div>
  );
}
