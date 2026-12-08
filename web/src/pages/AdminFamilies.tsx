import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage, type AdminFamily, type AdminFamilySummary } from "../api";
import AddRow from "../components/AddRow";
import BackToDashboard from "../components/BackToDashboard";
import NuclearFamilies from "./AdminNuclear";
import AdminOverview from "./AdminOverview";

/** §11 item 4: /admin, the Families table (its last row adds a family), the site-wide nuclear families and the season
 * overview. */
export default function AdminFamilies() {
  const [families, setFamilies] = useState<AdminFamilySummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setFamilies((await api.get<{ families: AdminFamilySummary[] }>("/admin/families")).families);
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  async function create(name: string): Promise<null> {
    await api.post<AdminFamily>("/admin/families", { name });
    await reload();
    return null;
  }

  return (
    <main className="page admin">
      <BackToDashboard />

      <section className="card stack" aria-labelledby="families-title">
        <h1 id="families-title">Families</h1>
        {families === null ? (
          error ? (
            <p className="error" role="alert">
              {error}{" "}
              <button type="button" className="link-button" onClick={() => void reload()}>
                Retry
              </button>
            </p>
          ) : (
            <p className="muted">Loading families…</p>
          )
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Members</th>
                <th>Invite link</th>
              </tr>
            </thead>
            <tbody>
              {families.length === 0 && (
                <tr>
                  <td colSpan={3} className="muted">
                    No families yet.
                  </td>
                </tr>
              )}
              {families.map((f) => (
                <tr key={f.id} className={f.archived_at ? "archived" : undefined}>
                  <td>
                    <Link to={`/admin/families/${f.id}`}>{f.name}</Link>
                    {f.archived_at && <span className="tag">archived</span>}
                  </td>
                  <td>{f.member_count}</td>
                  <td>{f.invite_enabled ? "on" : "off"}</td>
                </tr>
              ))}
              <AddRow colSpan={3} action="Add family" label="Family name" placeholder="The Smiths" maxLength={200} onAdd={create} />
            </tbody>
          </table>
        )}
      </section>

      <NuclearFamilies />

      <AdminOverview />
    </main>
  );
}
