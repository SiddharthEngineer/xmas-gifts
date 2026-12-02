import { Link } from "react-router-dom";
import type { Me } from "../api";

/** §11 item 1: chips to your own list and each kid's, each opening its editor. */
export function MyListsBar({ me }: { me: Me }) {
  return (
    <nav className="my-lists" aria-label="My wishlists">
      <h2 className="my-lists-title">My wishlists</h2>
      <div className="chips">
        {me.profile && (
          <Link className="chip" to="/me">
            Me
          </Link>
        )}
        {me.kids.map((kid) => (
          <Link key={kid.id} className="chip" to={`/p/${kid.id}/edit`}>
            {kid.name}
          </Link>
        ))}
        <Link className="chip chip-add" to="/me?addKid=1">
          + Add a kid
        </Link>
      </div>
    </nav>
  );
}
