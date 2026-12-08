import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  api,
  errorMessage,
  type AddNuclearMembersResult,
  type AdminKid,
  type FamilyNuclearView,
  type NuclearFamily,
} from "../api";
import ConfirmSheet from "../components/ConfirmSheet";
import { familyKids, personLabel, type SectionProps } from "./adminRoster";

const PATH = "/admin/nuclear-families";

type Confirm =
  | { kind: "delete"; nf: NuclearFamily }
  | { kind: "member"; nf: NuclearFamily; email: string; label: string }
  | { kind: "kid"; nf: NuclearFamily; kid: { id: number; name: string } }
  | { kind: "move"; nf: NuclearFamily; kid: { id: number; name: string }; from: string };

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
  const [names, setNames] = useState<Record<number, string>>({});
  const [adults, setAdults] = useState<Record<number, string>>({});
  const [results, setResults] = useState<Record<number, AddNuclearMembersResult>>({});
  const [picks, setPicks] = useState<Record<number, string>>({});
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
      setNames(Object.fromEntries(view.nuclear_families.map((n) => [n.id, n.name])));
      setLoadError(null);
    } catch (e) {
      setLoadError(errorMessage(e));
    }
  }, [family.id]);

  useEffect(() => {
    void reload();
  }, [reload, version]);

  async function run(action: () => Promise<void>): Promise<boolean> {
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
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!newName.trim()) return;
    const ok = await run(async () => {
      await api.post<NuclearFamily>(PATH, { name: newName.trim(), family_id: family.id });
    });
    if (ok) setNewName("");
  }

  function rename(e: FormEvent, nf: NuclearFamily) {
    e.preventDefault();
    const name = (names[nf.id] ?? "").trim();
    if (!name || name === nf.name) return;
    void run(async () => {
      await api.patch<NuclearFamily>(`${PATH}/${nf.id}`, { name });
    });
  }

  async function addAdult(e: FormEvent, nf: NuclearFamily) {
    e.preventDefault();
    const email = adults[nf.id] ?? "";
    if (!email) return;
    const ok = await run(async () => {
      const res = await api.post<AddNuclearMembersResult>(`${PATH}/${nf.id}/members`, { emails: [email] });
      setResults((r) => ({ ...r, [nf.id]: res }));
    });
    if (ok) setAdults((a) => ({ ...a, [nf.id]: "" }));
  }

  async function putKid(nf: NuclearFamily, kidId: number) {
    const ok = await run(async () => {
      await api.put<NuclearFamily>(`${PATH}/${nf.id}/kids/${kidId}`);
    });
    if (ok) setPicks((p) => ({ ...p, [nf.id]: "" }));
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
    if (c.kind === "move") return putKid(c.nf, c.kid.id);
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
        A nuclear family is a household. Its adults manage its kids, as well as each kid's own parents. Families still
        decide who sees whose list. A person can be in only one nuclear family.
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
  const roster = new Set(family.members.map((m) => m.email));
  const kids = familyKids(data.kids, family);

  function startPut(e: FormEvent, nf: NuclearFamily) {
    e.preventDefault();
    const kidId = Number(picks[nf.id]);
    const kid = kids.find((k) => k.id === kidId);
    if (!kid) return;
    const from = kidIn.get(kid.id);
    // A kid in another household moves out of it: say so and ask first.
    if (from && from.id !== nf.id) setConfirm({ kind: "move", nf, kid, from: from.name });
    else void putKid(nf, kid.id);
  }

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

      {view.nuclear_families.map((nf) => {
        const result = results[nf.id];
        const name = names[nf.id] ?? nf.name;
        const adultChoices = family.members.filter((m) => !nf.members.some((n) => n.email === m.email));
        const chosen = adults[nf.id] ?? "";
        const conflict = chosen ? adultIn.get(chosen) : undefined;
        const kidChoices = kids.filter((k) => !nf.kids.some((n) => n.id === k.id));
        return (
          <div key={nf.id} className="stack" role="group" aria-labelledby={`nf-${nf.id}`}>
            <h3 id={`nf-${nf.id}`}>
              {nf.name} {!nf.anchored && <span className="tag">shared</span>}
            </h3>
            {!archived && (
              <form className="manager-add" onSubmit={(e) => rename(e, nf)}>
                <input
                  className="input"
                  aria-label={`Rename ${nf.name}`}
                  maxLength={200}
                  value={name}
                  onChange={(e) => setNames((n) => ({ ...n, [nf.id]: e.target.value }))}
                />
                <button
                  type="submit"
                  className="button button-small"
                  disabled={busy || !name.trim() || name.trim() === nf.name}
                >
                  Rename
                </button>
              </form>
            )}

            <h4>Adults</h4>
            {nf.members.length === 0 ? (
              <p className="muted">No adults yet.</p>
            ) : (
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
              <form className="manager-add" onSubmit={(e) => void addAdult(e, nf)}>
                <select
                  className="input"
                  aria-label={`Adult to add to ${nf.name}`}
                  value={chosen}
                  onChange={(e) => setAdults((a) => ({ ...a, [nf.id]: e.target.value }))}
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
                <button type="submit" className="button button-small" disabled={busy || !chosen || !!conflict}>
                  Add
                </button>
              </form>
            )}
            {conflict && (
              <p className="error" role="alert">
                {chosen} is already in {conflict.name}. A person can be in only one nuclear family: remove them there
                first.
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
            {nf.kids.length === 0 ? (
              <p className="muted">No kids yet.</p>
            ) : (
              <ul className="managers" aria-label={`${nf.name} kids`}>
                {nf.kids.map((k) => (
                  <li key={k.id}>
                    <span className="manager-text">{k.name}</span>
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
                  </li>
                ))}
              </ul>
            )}
            {!archived && kidChoices.length > 0 && (
              <form className="manager-add" onSubmit={(e) => startPut(e, nf)}>
                <select
                  className="input"
                  aria-label={`Kid to put in ${nf.name}`}
                  value={picks[nf.id] ?? ""}
                  onChange={(e) => setPicks((p) => ({ ...p, [nf.id]: e.target.value }))}
                >
                  <option value="">Choose a kid…</option>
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
                <button type="submit" className="button button-small" disabled={busy || !picks[nf.id]}>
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
        );
      })}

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
                  ? `Take ${confirm.kid.name} out of ${confirm.nf.name}?`
                  : `Move ${confirm.kid.name} to ${confirm.nf.name}?`
          }
          body={
            confirm.kind === "delete"
              ? "Its kids keep their own parents; its adults stop managing kids through it."
              : confirm.kind === "member"
                ? `They stop managing ${confirm.nf.name}'s kids, unless they are a kid's own parent.`
                : confirm.kind === "kid"
                  ? `Only ${confirm.kid.name}'s own parents manage the list afterwards.`
                  : `${confirm.kid.name} leaves ${confirm.from}; its adults stop managing ${confirm.kid.name} unless they are a parent.`
          }
          action={
            confirm.kind === "delete"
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
