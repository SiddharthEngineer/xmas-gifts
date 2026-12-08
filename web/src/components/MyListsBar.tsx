import { Link } from "react-router-dom";
import type { Me } from "../api";

/** The colour band for an idea count: none is red, 1-3 yellow, 4-6 black, 7 or more green. */
export function ideasLevel(n: number): "none" | "few" | "some" | "many" {
  if (n <= 0) return "none";
  if (n <= 3) return "few";
  if (n <= 6) return "some";
  return "many";
}

function Tile({ to, title, ideas }: { to: string; title: string; ideas: number }) {
  return (
    <Link className="list-tile" to={to} aria-label={`${title}: ${ideas} ${ideas === 1 ? "idea" : "ideas"} added`}>
      <span className="list-tile-title">{title}</span>
      <span className={`list-tile-count ideas-${ideasLevel(ideas)}`}>{ideas}</span>
      <span className="list-tile-foot">ideas added</span>
    </Link>
  );
}

/** §11 item 1: a tile for your own list and each kid's, each opening its editor, with this season's idea count. */
export function MyListsBar({ me }: { me: Me }) {
  return (
    <nav className="my-lists" aria-label="My wishlists">
      <div className="list-tiles">
        {me.profile && <Tile to="/me" title="My wishlist" ideas={me.profile.ideas ?? 0} />}
        {me.kids.map((kid) => (
          <Tile key={kid.id} to={`/p/${kid.id}/edit`} title={`${kid.name}'s wishlist`} ideas={kid.ideas ?? 0} />
        ))}
      </div>
    </nav>
  );
}
