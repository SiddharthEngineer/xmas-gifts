import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage, type AdminOverview as Overview, type AdminOverviewProfile } from "../api";
import { ErrorState, Loading } from "../components/States";
import BackToDashboard from "../components/BackToDashboard";

/** People with no ideas yet first, then by name. */
export function sortOverview(profiles: AdminOverviewProfile[]): AdminOverviewProfile[] {
  return [...profiles].sort(
    (a, b) => Number(a.item_count > 0) - Number(b.item_count > 0) || a.name.localeCompare(b.name) || a.id - b.id,
  );
}

/** §11 item 4: /admin/overview, who has started a list this season. No claims (§6). */
export default function AdminOverview() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setData(await api.get<Overview>("/admin/overview"));
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  if (data === null) return error ? <ErrorState message={error} onRetry={reload} /> : <Loading />;

  return (
    <main className="page admin">
      <BackToDashboard />
      <header className="section-head">
        <h1>Overview {data.season}</h1>
        <nav className="chips">
          <Link className="chip" to="/admin">
            Families
          </Link>
        </nav>
      </header>

      <section className="card stack" aria-label="Profiles">
        {data.profiles.length === 0 ? (
          <p className="muted">Nobody yet.</p>
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Kind</th>
                <th>Families</th>
                <th>Ideas</th>
              </tr>
            </thead>
            <tbody>
              {sortOverview(data.profiles).map((p) => (
                <tr key={p.id} className={p.item_count === 0 ? "empty" : undefined}>
                  <td>{p.name}</td>
                  <td>{p.kind}</td>
                  <td>
                    <span className="tags">
                      {p.families.map((f) => (
                        <span key={f} className="tag">
                          {f}
                        </span>
                      ))}
                    </span>
                  </td>
                  <td>{p.item_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}
