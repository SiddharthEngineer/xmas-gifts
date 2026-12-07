import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, errorMessage, type AdminFamily, type AdminFamilySummary } from "../api";
import { ErrorState, Loading } from "../components/States";
import BackToDashboard from "../components/BackToDashboard";

/** §11 item 4: /admin, the families list and New family. */
export default function AdminFamilies() {
  const navigate = useNavigate();
  const [families, setFamilies] = useState<AdminFamilySummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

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

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    setCreateError(null);
    try {
      const family = await api.post<AdminFamily>("/admin/families", { name: name.trim() });
      navigate(`/admin/families/${family.id}`);
    } catch (err) {
      setCreateError(errorMessage(err));
      setCreating(false);
    }
  }

  if (families === null) return error ? <ErrorState message={error} onRetry={reload} /> : <Loading />;

  return (
    <main className="page admin">
      <BackToDashboard />
      <header className="section-head">
        <h1>Families</h1>
        <nav className="chips">
          <Link className="chip" to="/admin/overview">
            Overview
          </Link>
          <Link className="chip" to="/admin/kids">
            Kids
          </Link>
          <Link className="chip" to="/admin/nuclear">
            Nuclear families
          </Link>
        </nav>
      </header>

      <section className="card stack" aria-labelledby="families-title">
        <h2 id="families-title">All families</h2>
        {families.length === 0 ? (
          <p className="muted">No families yet.</p>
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
            </tbody>
          </table>
        )}
      </section>

      <form className="card stack" onSubmit={create} aria-labelledby="new-family-title">
        <h2 id="new-family-title">New family</h2>
        <div className="manager-add">
          <input
            className="input"
            aria-label="Family name"
            placeholder="The Smiths"
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <button type="submit" className="button button-primary button-small" disabled={creating || !name.trim()}>
            {creating ? "Creating…" : "Create"}
          </button>
        </div>
        {createError && (
          <p className="error" role="alert">
            {createError}
          </p>
        )}
      </form>
    </main>
  );
}
