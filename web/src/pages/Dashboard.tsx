import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, type Dashboard as DashboardData, type DashboardPerson } from "../api";
import { useMe } from "../me";
import { FamiliesMenu } from "../components/FamiliesMenu";
import { MyListsBar } from "../components/MyListsBar";
import { FILTERS, PeopleTable, visiblePeople, type StatusFilter } from "../components/PeopleTable";
import { ShoppingList } from "../components/ShoppingList";
import { ErrorState, Loading } from "../components/States";
import { Toast, useToast } from "../components/Toast";

function message(e: unknown): string {
  return e instanceof ApiError ? e.message : "Something went wrong. Please try again.";
}

/** §11 item 1: the landing page. */
export default function Dashboard() {
  const { me, reload: reloadMe } = useMe();
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [family, setFamily] = useState("");
  const [toast, showToast] = useToast();
  // Bumped to refetch the shopping list from scratch (leaving a family drops claims, §6).
  const [listKey, setListKey] = useState(0);
  // Only the newest /dashboard may update state, so a slow earlier one can't overwrite a later one.
  const latest = useRef(0);

  const reload = useCallback(async () => {
    const seq = ++latest.current;
    try {
      const fresh = await api.get<DashboardData>("/dashboard");
      if (seq === latest.current) {
        setData(fresh);
        setError(null);
      }
    } catch (e) {
      if (seq === latest.current) setError(message(e));
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  async function setIgnored(person: DashboardPerson, ignored: boolean) {
    const update = (value: boolean) =>
      setData((d) =>
        d && { ...d, people: d.people.map((p) => (p.profile_id === person.profile_id ? { ...p, ignored: value } : p)) },
      );
    latest.current++; // an in-flight /dashboard predates this change
    update(ignored);
    try {
      await api.put(`/ignores/${person.profile_id}`, { ignored });
    } catch (e) {
      update(!ignored);
      showToast(`Couldn't update ${person.name}: ${message(e)}`);
    }
    await reload(); // "done" and "total" leave ignored people out
  }

  async function afterLeave() {
    await Promise.all([reloadMe(), reload()]);
    setListKey((k) => k + 1);
  }

  if (me === null) return null;
  if (data === null) return error ? <ErrorState message={error} onRetry={reload} /> : <Loading />;

  const familyNames = me.families.map((f) => f.name);
  const people = visiblePeople(data.people, filter, family);

  return (
    <main className="page dashboard">
      <header className="dashboard-head">
        <div>
          <h1>Christmas {data.season}</h1>
          <p className="muted">
            {data.done} of {data.total} done
          </p>
        </div>
        <FamiliesMenu families={me.families} onLeft={afterLeave} />
      </header>

      <MyListsBar me={me} />

      <section className="card stack" aria-labelledby="people-title">
        <div className="section-head">
          <h2 id="people-title">People</h2>
          <div className="filters">
            <div className="segmented" role="group" aria-label="Filter by status">
              {FILTERS.map((f) => (
                <button
                  key={f.value}
                  type="button"
                  className={filter === f.value ? "segment active" : "segment"}
                  aria-pressed={filter === f.value}
                  onClick={() => setFilter(f.value)}
                >
                  {f.label}
                </button>
              ))}
            </div>
            {familyNames.length > 1 && (
              <select
                className="select"
                aria-label="Family"
                value={family}
                onChange={(e) => setFamily(e.target.value)}
              >
                <option value="">All families</option>
                {familyNames.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>
        <PeopleTable people={people} onIgnore={setIgnored} />
      </section>

      <ShoppingList key={listKey} people={data.people} onChange={() => void reload()} onError={showToast} />

      <Toast message={toast} />
    </main>
  );
}
