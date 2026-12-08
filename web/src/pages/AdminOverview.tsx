import { useCallback, useEffect, useState } from "react";
import { api, errorMessage, type AdminOverview as Overview, type AdminOverviewProfile } from "../api";

/** People with no ideas yet first, then by name. */
export function sortOverview(profiles: AdminOverviewProfile[]): AdminOverviewProfile[] {
  return [...profiles].sort(
    (a, b) => Number(a.item_count > 0) - Number(b.item_count > 0) || a.name.localeCompare(b.name) || a.id - b.id,
  );
}

/** §11 item 4: the season overview on /admin, below the families: who has started a list this season. No claims (§6).
 * It loads on its own, so a failure here leaves the families list usable. */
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

  return (
    <section className="card stack" aria-labelledby="overview-title">
      <h2 id="overview-title">Overview{data && ` ${data.season}`}</h2>
      {data === null ? (
        error ? (
          <p className="error" role="alert">
            {error}{" "}
            <button type="button" className="link-button" onClick={() => void reload()}>
              Retry
            </button>
          </p>
        ) : (
          <p className="muted">Loading the overview…</p>
        )
      ) : data.profiles.length === 0 ? (
        <p className="muted">Nobody yet.</p>
      ) : (
        <table className="admin-table" aria-label="Profiles">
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
  );
}
