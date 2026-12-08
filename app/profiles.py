"""Profiles, kids and co-managers (design.md §4, §5, §6, §10 `/profiles*`).

Strangers get 404 everywhere (§5). Someone looking at their own person profile always gets the owner view, whatever
`view` says, so an owner can never see claims on their own list; a kid's managers get the giver view by default and
the owner view with `view=owner`.
"""

from typing import Annotated, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StringConstraints, field_validator
from sqlalchemy.engine import Connection

from .admin import EMAIL_RE
from .auth import User, current_user, normalize_email, require_admin
from .db import claims, items, now_iso, profile_managers, profiles, users
from .items import giver_items, http_url, owner_item, owner_items
from .seasons import current_season, rollover
from .visibility import NOT_FOUND, can_edit, can_view, require_edit, require_view

router = APIRouter(prefix="/wishlists/api")

ProfileName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class ProfileIn(BaseModel):
    name: ProfileName


class ProfilePatch(BaseModel):
    name: ProfileName | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    avatar_url: str | None = None

    @field_validator("avatar_url")
    @classmethod
    def _avatar(cls, v: str | None) -> str | None:
        return http_url(v)


class ManagerIn(BaseModel):
    email: str


class ReviewIn(BaseModel):
    keep: list[int] = []
    remove: list[int] = []


def profile_json(row) -> dict:
    return {"id": row["id"], "name": row["display_name"], "kind": row["kind"], "note": row["note"],
            "avatar_url": row["avatar_url"]}


def _profile(conn: Connection, profile_id: int):
    row = conn.execute(sa.select(profiles).where(profiles.c.id == profile_id)).mappings().first()
    if row is None:
        raise HTTPException(404, detail=NOT_FOUND)
    return row


def _kid_for_manager(conn: Connection, user: User, profile_id: int):
    """The kid profile, if the user manages it; 404 otherwise (person profiles have no managers)."""
    require_edit(conn, user.id, profile_id)
    row = _profile(conn, profile_id)
    if row["kind"] != "kid":
        raise HTTPException(404, detail=NOT_FOUND)
    return row


def _managers(conn: Connection, profile_id: int) -> list[dict]:
    # The name each manager gave their own profile, as everywhere else in the app.
    person = profiles.alias("person")
    rows = conn.execute(
        sa.select(profile_managers.c.email, profile_managers.c.user_id, person.c.display_name)
        .outerjoin(person, person.c.user_id == profile_managers.c.user_id)
        .where(profile_managers.c.profile_id == profile_id)
        .order_by(profile_managers.c.email)
    ).all()
    return [{"email": email, "name": name, "signed_in": user_id is not None} for email, user_id, name in rows]


def drop_unviewable_kid_claims(conn: Connection, profile_id: int) -> None:
    """§6 for a kid whose families shrank (a manager went): delete open, unpurchased claims on it by givers who can no
    longer view it. Purchased claims stay."""
    unpurchased = (claims.c.recipient_profile_id == profile_id, claims.c.closed.is_(False),
                   claims.c.purchased_at.is_(None))
    givers = conn.execute(sa.select(claims.c.giver_id).where(*unpurchased).distinct()).scalars().all()
    for giver_id in givers:
        if not can_view(conn, giver_id, profile_id):
            conn.execute(claims.delete().where(*unpurchased, claims.c.giver_id == giver_id))


@router.get("/profiles/{profile_id}")
def get_profile(profile_id: int, request: Request, view: Literal["owner", "giver"] = "giver",
                user: User = Depends(current_user)) -> dict:
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        require_view(conn, user.id, profile_id)
        row = _profile(conn, profile_id)
        editor = can_edit(conn, user.id, profile_id)
        if view == "owner" and not editor:
            raise HTTPException(404, detail=NOT_FOUND)
        if view == "owner" or row["user_id"] == user.id:
            rollover(conn, profile_id, season)
            listed = owner_items(conn, profile_id, season)
        else:
            listed = giver_items(conn, profile_id, season, user.id)
    return {"profile": profile_json(row), "can_edit": editor, "items": listed}


@router.patch("/profiles/{profile_id}")
def update_profile(profile_id: int, body: ProfilePatch, request: Request,
                   user: User = Depends(current_user)) -> dict:
    changes = body.model_dump(exclude_unset=True)
    if "name" in changes:
        if changes["name"] is None:
            raise HTTPException(422, detail={"error": "invalid", "message": "name: may not be empty"})
        changes["display_name"] = changes.pop("name")
    if "note" in changes:
        changes["note"] = changes["note"] or ""
    with request.app.state.engine.begin() as conn:
        require_edit(conn, user.id, profile_id)
        if changes:
            conn.execute(profiles.update().where(profiles.c.id == profile_id).values(**changes))
        return {"profile": profile_json(_profile(conn, profile_id))}


@router.post("/profiles", status_code=201)
def create_kid(body: ProfileIn, request: Request, user: User = Depends(require_admin)) -> dict:
    """Legacy kid creation, admin only (plan wishlists-18): the admin becomes the kid's first manager. Normal admin work
    goes through `POST /admin/kids` from the household editor."""
    now = now_iso()
    with request.app.state.engine.begin() as conn:
        profile_id = conn.execute(profiles.insert().values(
            display_name=body.name, kind="kid", created_by=user.id, created_at=now)).inserted_primary_key[0]
        conn.execute(profile_managers.insert().values(
            profile_id=profile_id, email=user.email, user_id=user.id, added_by=user.id, added_at=now))
        return {"profile": profile_json(_profile(conn, profile_id))}


@router.delete("/profiles/{profile_id}")
def delete_kid(profile_id: int, request: Request, user: User = Depends(current_user)) -> dict:
    """Soft delete (decision 1): the items become `deleted` so givers' shopping lists can say they went away, and the
    manager rows go (and the kid leaves its nuclear family), so nobody can view or edit the kid any more. The row and its claims stay (§7 lets a giver drop
    a claim whose item was removed)."""
    with request.app.state.engine.begin() as conn:
        _kid_for_manager(conn, user, profile_id)
        soft_delete_kid(conn, profile_id)
    return {"deleted": profile_id}


def soft_delete_kid(conn: Connection, profile_id: int) -> None:
    """Delete a kid (decision 1): its items become `deleted`, its manager rows go and it leaves its nuclear family (or
    its household would still manage, and so revive, it). The row and its claims stay."""
    conn.execute(items.update().where(items.c.profile_id == profile_id, items.c.status != "deleted")
                 .values(status="deleted"))
    conn.execute(profile_managers.delete().where(profile_managers.c.profile_id == profile_id))
    conn.execute(profiles.update().where(profiles.c.id == profile_id).values(nuclear_family_id=None))


@router.get("/profiles/{profile_id}/managers")
def list_managers(profile_id: int, request: Request, user: User = Depends(current_user)) -> dict:
    with request.app.state.engine.connect() as conn:
        _kid_for_manager(conn, user, profile_id)
        return {"managers": _managers(conn, profile_id)}


@router.post("/profiles/{profile_id}/managers")
def add_manager(profile_id: int, body: ManagerIn, request: Request, user: User = Depends(current_user)) -> dict:
    email = normalize_email(body.email)
    if len(email) > 320 or not EMAIL_RE.match(email):
        raise HTTPException(422, detail={"error": "invalid", "message": "email: not an email address"})
    with request.app.state.engine.begin() as conn:
        _kid_for_manager(conn, user, profile_id)
        exists = conn.execute(sa.select(profile_managers.c.email).where(
            profile_managers.c.profile_id == profile_id, profile_managers.c.email == email)).first()
        if exists is None:
            # A co-parent who hasn't signed in yet stays pending (user_id NULL); auth links them on sign-in.
            other = conn.execute(sa.select(users.c.id).where(users.c.email == email)).scalar()
            conn.execute(profile_managers.insert().values(
                profile_id=profile_id, email=email, user_id=other, added_by=user.id, added_at=now_iso()))
        return {"managers": _managers(conn, profile_id)}


@router.delete("/profiles/{profile_id}/managers/{email}")
def remove_manager(profile_id: int, email: str, request: Request, user: User = Depends(current_user)) -> dict:
    email = normalize_email(email)
    with request.app.state.engine.begin() as conn:
        _kid_for_manager(conn, user, profile_id)
        # Lock the kid so two managers removing each other can't both pass the check below (no-op on sqlite, which
        # serializes writers anyway).
        conn.execute(sa.select(profiles.c.id).where(profiles.c.id == profile_id).with_for_update())
        rows = dict(conn.execute(sa.select(profile_managers.c.email, profile_managers.c.user_id)
                                 .where(profile_managers.c.profile_id == profile_id)).all())
        if email not in rows:
            raise HTTPException(404, detail={"error": "not_found", "message": "Not a manager of this profile."})
        # Someone signed in must stay able to edit the kid; a pending invite alone doesn't count.
        if not any(uid is not None for e, uid in rows.items() if e != email):
            raise HTTPException(409, detail={"error": "last_manager",
                                              "message": "Add another parent before removing the last one."})
        conn.execute(profile_managers.delete().where(
            profile_managers.c.profile_id == profile_id, profile_managers.c.email == email))
        drop_unviewable_kid_claims(conn, profile_id)
        return {"managers": _managers(conn, profile_id)}


def _pending_rows(conn: Connection, profile_id: int):
    return conn.execute(
        sa.select(items)
        .where(items.c.profile_id == profile_id, items.c.status == "pending_review")
        .order_by(items.c.season, items.c.position, items.c.id)
    ).mappings().all()


@router.get("/profiles/{profile_id}/review")
def get_review(profile_id: int, request: Request, user: User = Depends(current_user)) -> dict:
    """Last season's leftovers for the editor's keep/remove pop-up (§8). Bought or not, every item is listed the same
    way (decision 1), so the list gives nothing away."""
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        require_edit(conn, user.id, profile_id)
        rollover(conn, profile_id, season)
        return {"season": season, "items": [owner_item(r) for r in _pending_rows(conn, profile_id)]}


@router.post("/profiles/{profile_id}/review")
def post_review(profile_id: int, body: ReviewIn, request: Request, user: User = Depends(current_user)) -> dict:
    """Every pending item exactly once in `keep` or `remove`. Kept items join this season's list at the end, in their
    old order; removed ones are soft deleted. Then the profile counts as reviewed for this season."""
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        require_edit(conn, user.id, profile_id)
        rollover(conn, profile_id, season)
        pending = _pending_rows(conn, profile_id)
        chosen = body.keep + body.remove
        if len(chosen) != len(set(chosen)) or set(chosen) != {r["id"] for r in pending}:
            raise HTTPException(400, detail={"error": "bad_review",
                                             "message": "Choose keep or remove for every item, once each."})
        keep = set(body.keep)
        last = conn.execute(sa.select(sa.func.max(items.c.position)).where(
            items.c.profile_id == profile_id, items.c.season == season, items.c.status == "active")).scalar() or 0
        for r in pending:
            if r["id"] in keep:
                last += 1
                conn.execute(items.update().where(items.c.id == r["id"])
                             .values(season=season, status="active", position=last))
            else:
                conn.execute(items.update().where(items.c.id == r["id"]).values(status="deleted"))
        conn.execute(profiles.update().where(profiles.c.id == profile_id).values(reviewed_season=season))
        return {"season": season, "items": owner_items(conn, profile_id, season)}
