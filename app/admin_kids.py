"""Admin API for kids and their parents (design.md §10 `/admin/kids*`). Every route needs the admin; none returns
claims (§6).

A kid's parents are its managers (`profile_managers`), the same list a parent edits in Kid settings. The admin is
not added as a parent unless their email is in the list, and may leave a kid with only pending parents, but never
with no manager row at all: a kid with none counts as deleted (`app.admin.overview`).
"""

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.engine import Connection

from .admin import EMAIL_RE
from .auth import User, normalize_email, require_admin
from .db import families, now_iso, profile_managers, profiles, users
from .profiles import ProfileName, _managers, drop_unviewable_kid_claims
from .visibility import profile_family_ids

router = APIRouter(prefix="/wishlists/api/admin", dependencies=[Depends(require_admin)])

KID_NOT_FOUND = {"error": "not_found", "message": "No such kid."}


class KidIn(BaseModel):
    name: ProfileName
    parent_emails: list[str]


class ParentIn(BaseModel):
    email: str


def _valid_email(raw: str) -> str:
    email = normalize_email(raw)
    if len(email) > 320 or not EMAIL_RE.match(email):
        raise HTTPException(422, detail={"error": "invalid", "message": f"Not an email address: {raw.strip()}"})
    return email


def _live_kid(conn: Connection, kid_id: int):
    """The kid row, if it exists and isn't deleted (still has a manager row); 404 otherwise."""
    row = conn.execute(
        sa.select(profiles).where(
            profiles.c.id == kid_id, profiles.c.kind == "kid",
            profiles.c.id.in_(sa.select(profile_managers.c.profile_id)))
    ).mappings().first()
    if row is None:
        raise HTTPException(404, detail=KID_NOT_FOUND)
    return row


def _kid_json(conn: Connection, row, names: dict[int, str] | None = None) -> dict:
    if names is None:
        names = dict(conn.execute(sa.select(families.c.id, families.c.name)).all())
    return {"id": row["id"], "name": row["display_name"], "avatar_url": row["avatar_url"],
            "parents": _managers(conn, row["id"]),
            "families": sorted(names[f] for f in profile_family_ids(conn, row["id"]))}


def _add_parent(conn: Connection, kid_id: int, email: str, admin: User) -> None:
    exists = conn.execute(sa.select(profile_managers.c.email).where(
        profile_managers.c.profile_id == kid_id, profile_managers.c.email == email)).first()
    if exists is None:
        # A parent who hasn't signed in yet stays pending (user_id NULL); auth links them on sign-in.
        user_id = conn.execute(sa.select(users.c.id).where(users.c.email == email)).scalar()
        conn.execute(profile_managers.insert().values(
            profile_id=kid_id, email=email, user_id=user_id, added_by=admin.id, added_at=now_iso()))


@router.get("/kids")
def list_kids(request: Request) -> dict:
    with request.app.state.engine.connect() as conn:
        rows = conn.execute(
            sa.select(profiles)
            .where(profiles.c.kind == "kid", profiles.c.id.in_(sa.select(profile_managers.c.profile_id)))
            .order_by(profiles.c.display_name, profiles.c.id)
        ).mappings().all()
        names = dict(conn.execute(sa.select(families.c.id, families.c.name)).all())
        return {"kids": [_kid_json(conn, row, names) for row in rows]}


@router.post("/kids", status_code=201)
def create_kid(body: KidIn, request: Request, admin: User = Depends(require_admin)) -> dict:
    # Blank entries are ignored; any other entry that isn't an email is refused, so a typo can't silently drop a parent.
    emails = list(dict.fromkeys(_valid_email(raw) for raw in body.parent_emails if raw.strip()))
    if not emails:
        raise HTTPException(422, detail={"error": "invalid", "message": "Give at least one parent's email."})
    now = now_iso()
    with request.app.state.engine.begin() as conn:
        kid_id = conn.execute(profiles.insert().values(
            display_name=body.name, kind="kid", created_by=admin.id, created_at=now)).inserted_primary_key[0]
        for email in emails:
            _add_parent(conn, kid_id, email, admin)
        return {"kid": _kid_json(conn, _live_kid(conn, kid_id))}


@router.post("/kids/{kid_id}/parents")
def add_parent(kid_id: int, body: ParentIn, request: Request, admin: User = Depends(require_admin)) -> dict:
    email = _valid_email(body.email)
    with request.app.state.engine.begin() as conn:
        _live_kid(conn, kid_id)
        _add_parent(conn, kid_id, email, admin)
        return {"kid": _kid_json(conn, _live_kid(conn, kid_id))}


@router.delete("/kids/{kid_id}/parents/{email}")
def remove_parent(kid_id: int, email: str, request: Request) -> dict:
    email = normalize_email(email)
    with request.app.state.engine.begin() as conn:
        _live_kid(conn, kid_id)
        # Lock the kid so two concurrent removals can't both pass the check below (no-op on sqlite).
        conn.execute(sa.select(profiles.c.id).where(profiles.c.id == kid_id).with_for_update())
        emails = set(conn.execute(sa.select(profile_managers.c.email)
                                  .where(profile_managers.c.profile_id == kid_id)).scalars())
        if email not in emails:
            raise HTTPException(404, detail={"error": "not_found", "message": "Not a parent of this kid."})
        if emails == {email}:
            raise HTTPException(409, detail={"error": "last_parent",
                                              "message": "Add another parent before removing the last one."})
        conn.execute(profile_managers.delete().where(
            profile_managers.c.profile_id == kid_id, profile_managers.c.email == email))
        drop_unviewable_kid_claims(conn, kid_id)
        return {"kid": _kid_json(conn, _live_kid(conn, kid_id))}
