import { Link, useNavigate } from "react-router-dom";
import type { DashboardPerson, Status } from "../api";
import { StatusPill } from "./StatusPill";

export type StatusFilter = "all" | "not_started" | "in_progress" | "done";

export const FILTERS: { value: StatusFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "not_started", label: "Not started" },
  { value: "in_progress", label: "In progress" },
  { value: "done", label: "Done" },
];

const MATCHES: Record<StatusFilter, (s: Status) => boolean> = {
  all: () => true,
  not_started: (s) => s === "not_started",
  in_progress: (s) => s === "claimed" || s === "purchased",
  done: (s) => s === "delivered",
};

/** People matching the status filter and family ("" for every family), ignored rows last. */
export function visiblePeople(people: DashboardPerson[], filter: StatusFilter, family: string): DashboardPerson[] {
  return people
    .filter((p) => MATCHES[filter](p.status) && (family === "" || p.families.includes(family)))
    .sort((a, b) => Number(a.ignored) - Number(b.ignored));
}

export function Avatar({ name, url }: { name: string; url: string | null }) {
  if (url) return <img className="avatar" src={url} alt="" loading="lazy" />;
  return (
    <span className="avatar avatar-initial" aria-hidden="true">
      {name.trim().charAt(0).toUpperCase() || "?"}
    </span>
  );
}

/** §11 item 1: everyone you share a family with. A row opens that person's wishlist. */
export function PeopleTable({
  people,
  onIgnore,
}: {
  people: DashboardPerson[];
  onIgnore: (person: DashboardPerson, ignored: boolean) => void;
}) {
  const navigate = useNavigate();

  if (people.length === 0) return <p className="muted">Nobody here.</p>;

  return (
    <table className="people">
      <thead>
        <tr>
          <th scope="col">Name</th>
          <th scope="col">Ideas</th>
          <th scope="col">Status</th>
          <th scope="col">Ignore</th>
        </tr>
      </thead>
      <tbody>
        {people.map((p) => (
          <tr
            key={p.profile_id}
            className={p.ignored ? "person ignored" : "person"}
            onClick={() => navigate(`/p/${p.profile_id}`)}
          >
            <td className="person-name">
              <Avatar name={p.name} url={p.avatar_url} />
              <span className="person-text">
                <Link to={`/p/${p.profile_id}`} onClick={(e) => e.stopPropagation()}>
                  {p.name}
                </Link>
                <span className="tags">
                  {p.kind === "kid" && <span className="tag tag-kid">kid</span>}
                  {p.families.map((f) => (
                    <span key={f} className="tag">
                      {f}
                    </span>
                  ))}
                </span>
              </span>
            </td>
            <td className="person-ideas">
              {p.ideas} <span className="person-ideas-word">{p.ideas === 1 ? "idea" : "ideas"}</span>
            </td>
            <td className="person-status">
              <StatusPill status={p.status} />
            </td>
            <td className="person-ignore" onClick={(e) => e.stopPropagation()}>
              <label className="check">
                <input
                  type="checkbox"
                  checked={p.ignored}
                  onChange={(e) => onIgnore(p, e.target.checked)}
                  aria-label={`Ignore ${p.name}`}
                />
                <span className="check-word">Ignore</span>
              </label>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
