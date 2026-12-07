"""The giver's dashboard and Ignore (design.md §5, §7, §10).

Each row is a profile the user shares a family with; its status comes from the open claims on it this season that are
shared with the user (`visibility.shared_with_me`): their nuclear family's for someone outside it, only their own for
someone inside it. Nothing about anyone else's claims shows.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from .auth import User, current_user
from .db import claims, families, ignores, items, profiles
from .seasons import current_season
from .visibility import require_view, shared_claims_clause, visible_profiles

router = APIRouter(prefix="/wishlists/api")


def status_for(rows: Iterable[Mapping]) -> str:
    """One giver's status for one recipient over their open claims this season (§7). Shipped implies purchased (the
    shopping list cascades), so only purchased_at and delivered_at matter."""
    rows = list(rows)
    if not rows:
        return "not_started"
    if any(c["purchased_at"] is None for c in rows):
        return "claimed"
    if any(c["delivered_at"] is None for c in rows):
        return "purchased"
    return "delivered"


class IgnoreIn(BaseModel):
    ignored: bool


@router.get("/dashboard")
def dashboard(request: Request, user: User = Depends(current_user)) -> dict:
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.connect() as conn:
        shared = dict(visible_profiles(conn, user.id))
        ids = list(shared)
        rows = conn.execute(sa.select(profiles).where(profiles.c.id.in_(ids))).mappings().all()
        family_names = dict(conn.execute(
            sa.select(families.c.id, families.c.name).where(families.c.id.in_(set().union(*shared.values())))).all())
        ideas = dict(conn.execute(
            sa.select(items.c.profile_id, sa.func.count())
            .where(items.c.profile_id.in_(ids), items.c.season == season, items.c.status == "active")
            .group_by(items.c.profile_id)).all())
        mine: dict[int, list] = defaultdict(list)
        for c in conn.execute(sa.select(claims).where(
                shared_claims_clause(conn, user.id, claims.c.giver_id, claims.c.recipient_profile_id),
                claims.c.season == season, claims.c.closed.is_(False),
                claims.c.recipient_profile_id.in_(ids))).mappings():
            mine[c["recipient_profile_id"]].append(c)
        ignored = set(conn.execute(sa.select(ignores.c.recipient_profile_id).where(
            ignores.c.giver_id == user.id, ignores.c.season == season)).scalars())
    people = [{
        "profile_id": r["id"],
        "name": r["display_name"],
        "avatar_url": r["avatar_url"],
        "kind": r["kind"],
        "families": sorted((family_names[f] for f in shared[r["id"]]), key=str.casefold),
        "ideas": ideas.get(r["id"], 0),
        "status": status_for(mine[r["id"]]),
        "ignored": r["id"] in ignored,
    } for r in rows]
    people.sort(key=lambda p: (p["ignored"], p["name"].casefold(), p["profile_id"]))
    counted = [p for p in people if not p["ignored"]]
    return {"season": season, "people": people, "done": sum(p["status"] == "delivered" for p in counted),
            "total": len(counted)}


@router.put("/ignores/{profile_id}")
def set_ignore(profile_id: int, body: IgnoreIn, request: Request, user: User = Depends(current_user)) -> dict:
    season = current_season(settings=request.app.state.settings)
    try:
        with request.app.state.engine.begin() as conn:
            require_view(conn, user.id, profile_id)
            key = (ignores.c.giver_id == user.id, ignores.c.recipient_profile_id == profile_id,
                   ignores.c.season == season)
            exists = conn.execute(sa.select(ignores.c.giver_id).where(*key)).first() is not None
            if body.ignored and not exists:
                conn.execute(ignores.insert().values(giver_id=user.id, recipient_profile_id=profile_id, season=season))
            elif not body.ignored and exists:
                conn.execute(ignores.delete().where(*key))
    except IntegrityError:
        pass  # a concurrent identical request (a double click) inserted the row first; the result is the same
    return {"ignored": body.ignored}
