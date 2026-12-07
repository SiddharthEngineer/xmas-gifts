import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage, type Dashboard as DashboardData, type DashboardPerson } from "../api";
import { useMe } from "../me";
import { FamiliesMenu } from "../components/FamiliesMenu";
import { MyListsBar } from "../components/MyListsBar";
import { FILTERS, PeopleTable, visiblePeople, type StatusFilter } from "../components/PeopleTable";
import { ShoppingList } from "../components/ShoppingList";
import { ErrorState, Loading } from "../components/States";
import { Toast, useToast } from "../components/Toast";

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
  const loaded = useRef(false);

  const reload = useCallback(async () => {
    const seq = ++latest.current;
    try {
      const fresh = await api.get<DashboardData>("/dashboard");
      if (seq === latest.current) {
        setData(fresh);
        setError(null);
        loaded.current = true;
      }
    } catch (e) {
      if (seq !== latest.current) return;
      if (loaded.current) showToast(`Couldn't refresh the dashboard: ${errorMessage(e)}`);
      else setError(errorMessage(e));
    }
  }, [showToast]);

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
      showToast(`Couldn't update ${person.name}: ${errorMessage(e)}`);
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
  // After leaving the chosen family, show everyone again.
  const shownFamily = familyNames.includes(family) ? family : "";
  const people = visiblePeople(data.people, filter, shownFamily);

  return (
    <main className="page dashboard">
      <header className="dashboard-head">
        <div>
          <h1>Christmas {data.season}</h1>
          <p className="muted">
            {data.done} of {data.total} done
          </p>
        </div>
        <div className="head-actions">
          {me.admin && (
            <Link className="button" to="/admin">
              Admin
            </Link>
          )}
          <FamiliesMenu families={me.families} onLeft={afterLeave} />
        </div>
      </header>

      <MyListsBar me={me} />

      <section className="card stack" aria-labelledby="people-title">
        <div className="section-head">
          <h2 id="people-title">People</h2>
          <div className="filters">
            <div className="segmented status-filter" role="group" aria-label="Filter by status">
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
                value={shownFamily}
                onChange={(e) => setFamily(e.target.value)}
              >
                <option value="">All families</option>
                {me.families.map((f) => (
                  <option key={f.id} value={f.name}>
                    {f.name}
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
