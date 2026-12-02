import { useNavigate } from "react-router-dom";
import type { Me, Profile } from "../api";

const ADD_KID = "?addKid=1";

/** §11 item 3: "Editing: Me ▾" to jump between your own list and each kid's, plus "+ Add a kid". */
export function ListSwitcher({ me, current }: { me: Me; current: Profile }) {
  const navigate = useNavigate();
  const lists = [...(me.profile ? [{ id: me.profile.id, name: "Me", to: "/me" }] : []),
    ...me.kids.map((k) => ({ id: k.id, name: k.name, to: `/p/${k.id}/edit` }))];

  return (
    <label className="switcher">
      <span className="muted">Editing:</span>{" "}
      <select
        className="select"
        value={lists.find((l) => l.id === current.id)?.to ?? ""}
        onChange={(e) => navigate(e.target.value)}
      >
        {!lists.some((l) => l.id === current.id) && <option value="">{current.name}</option>}
        {lists.map((l) => (
          <option key={l.id} value={l.to}>
            {l.name}
          </option>
        ))}
        <option value={ADD_KID}>+ Add a kid</option>
      </select>
    </label>
  );
}
