"""Admin API for nuclear families (design.md §5, §10 `/admin/nuclear-families*`). Every route needs the admin; none
returns claims (§6).

A nuclear family is a household: its adults (`nuclear_members`, one nuclear family per email) manage its kids
(`profiles.nuclear_family_id`) alongside each kid's own parents (`profile_managers`). A kid lives only in a household:
the admin adds kids here (a new name creates the kid, with the household's adults as its parents), and taking a kid out
of its household, or deleting the household, deletes the kid (`profiles.soft_delete_kid`).

Family dashboards (plan wishlists-15): a household may be anchored to the family dashboard it was created in
(`admin_family_id`). That is placement only; membership, visibility and claim sharing ignore it. A family's dashboard
lists its anchored households plus every household linked to it by an adult on its roster (by email, pending or not) or
by a live kid the family can see (§5). Households anchored nowhere and linked to no active family are offered for
recovery so an admin can attach one to a dashboard.
"""

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.engine import Connection

from .admin import EMAIL_RE, MembersIn, Name, _family
from .admin_kids import _add_parent, _live_kid
from .auth import User, normalize_email, require_admin
from .db import (families, items, memberships, nuclear_families, nuclear_members, now_iso, profile_managers, profiles,
                 users)
from .families import drop_unviewable_claims
from .profiles import ProfileName, drop_unviewable_kid_claims, soft_delete_kid
from .visibility import profile_family_ids

router = APIRouter(prefix="/wishlists/api/admin", dependencies=[Depends(require_admin)])

NOT_FOUND = {"error": "not_found", "message": "No such nuclear family."}


class NuclearIn(BaseModel):
    name: Name


class NuclearCreateIn(NuclearIn):
    family_id: int | None = None


class KidNameIn(BaseModel):
    name: ProfileName


class AttachIn(BaseModel):
    family_id: int


ARCHIVED = {"error": "archived", "message": "That family is archived."}


def _nuclear(conn: Connection, nf_id: int):
    row = conn.execute(sa.select(nuclear_families).where(nuclear_families.c.id == nf_id)).mappings().first()
    if row is None:
        raise HTTPException(404, detail=NOT_FOUND)
    return row


def _kid_ids(conn: Connection, nf_id: int) -> list[int]:
    return list(conn.execute(sa.select(profiles.c.id).where(
        profiles.c.kind == "kid", profiles.c.nuclear_family_id == nf_id)).scalars())


def _member_user_ids(conn: Connection, nf_id: int) -> list[int]:
    return list(conn.execute(sa.select(nuclear_members.c.user_id).where(
        nuclear_members.c.nuclear_family_id == nf_id, nuclear_members.c.user_id.is_not(None))).scalars())


def _cleanup(conn: Connection, user_ids, kid_ids) -> None:
    """§6 after a household shrank: drop the open, unpurchased claims whose giver can no longer view the recipient."""
    for user_id in user_ids:
        drop_unviewable_claims(conn, user_id)
    for kid_id in kid_ids:
        drop_unviewable_kid_claims(conn, kid_id)


def _json(conn: Connection, row) -> dict:
    members = conn.execute(
        sa.select(nuclear_members.c.email, nuclear_members.c.user_id, users.c.display_name,
                  profiles.c.display_name.label("profile_name"))
        .outerjoin(users, users.c.id == nuclear_members.c.user_id)
        .outerjoin(profiles, profiles.c.user_id == nuclear_members.c.user_id)
        .where(nuclear_members.c.nuclear_family_id == row["id"])
        .order_by(nuclear_members.c.email)
    ).mappings().all()
    # A kid's ideas: its items not deleted, any season (removing the kid deletes them, so the UI warns first).
    ideas = sa.select(sa.func.count()).where(items.c.profile_id == profiles.c.id, items.c.status != "deleted") \
        .scalar_subquery()
    kids = conn.execute(
        sa.select(profiles.c.id, profiles.c.display_name, ideas.label("ideas"))
        .where(profiles.c.kind == "kid", profiles.c.nuclear_family_id == row["id"])
        .order_by(profiles.c.display_name, profiles.c.id)
    ).all()
    return {
        "id": row["id"],
        "name": row["name"],
        "members": [{"email": m["email"], "name": m["profile_name"] or m["display_name"],
                     "signed_in": m["user_id"] is not None} for m in members],
        "kids": [{"id": kid_id, "name": name, "ideas": n} for kid_id, name, n in kids],
    }


def _roster_linked_ids(conn: Connection, family_id: int | None = None) -> set[int]:
    """Households with an adult on the roster of this family (or, with None, of any active family), by email."""
    query = (
        sa.select(nuclear_members.c.nuclear_family_id)
        .join(memberships, sa.func.lower(memberships.c.email) == sa.func.lower(nuclear_members.c.email))
    )
    if family_id is None:
        query = query.join(families, families.c.id == memberships.c.family_id).where(families.c.archived_at.is_(None))
    else:
        query = query.where(memberships.c.family_id == family_id)
    return set(conn.execute(query).scalars())


def _household_kid_families(conn: Connection) -> dict[int, set[int]]:
    """For every live kid in a household: household id -> the active families that can see one of its kids (§5)."""
    rows = conn.execute(
        sa.select(profiles.c.id, profiles.c.nuclear_family_id).where(
            profiles.c.kind == "kid", profiles.c.nuclear_family_id.is_not(None),
            profiles.c.id.in_(sa.select(profile_managers.c.profile_id)))
    ).all()
    linked: dict[int, set[int]] = {}
    for kid_id, nf_id in rows:
        linked.setdefault(nf_id, set()).update(profile_family_ids(conn, kid_id))
    return linked


def _unlinked_ids(conn: Connection) -> set[int]:
    """Legacy households: anchored to no dashboard and linked to no active family."""
    unanchored = set(conn.execute(
        sa.select(nuclear_families.c.id).where(nuclear_families.c.admin_family_id.is_(None))).scalars())
    linked = _roster_linked_ids(conn) | {nf for nf, fams in _household_kid_families(conn).items() if fams}
    return unanchored - linked


def _rows(conn: Connection, ids) -> list:
    return conn.execute(
        sa.select(nuclear_families).where(nuclear_families.c.id.in_(ids))
        .order_by(nuclear_families.c.name, nuclear_families.c.id)).mappings().all()


def _dashboard_ids(conn: Connection, family_id: int, archived: bool) -> set[int]:
    """The households a family dashboard shows: anchored, roster-linked and (unless archived) kid-linked."""
    ids = set(conn.execute(
        sa.select(nuclear_families.c.id).where(nuclear_families.c.admin_family_id == family_id)).scalars())
    ids |= _roster_linked_ids(conn, family_id)
    if not archived:
        ids |= {nf for nf, fams in _household_kid_families(conn).items() if family_id in fams}
    return ids


def _family_view(conn: Connection, family_id: int) -> dict:
    """A family dashboard's households. An archived family keeps its stored associations (anchors and roster)."""
    fam = _family(conn, family_id)
    archived = fam["archived_at"] is not None
    ids = _dashboard_ids(conn, family_id, archived)
    return {
        "family_id": family_id,
        "archived": archived,
        "nuclear_families": [{**_json(conn, row), "anchored": row["admin_family_id"] == family_id}
                             for row in _rows(conn, ids)],
        "unlinked": [] if archived else [_json(conn, row) for row in _rows(conn, _unlinked_ids(conn))],
    }


def _active_family(conn: Connection, family_id: int):
    fam = _family(conn, family_id)
    if fam["archived_at"] is not None:
        raise HTTPException(409, detail=ARCHIVED)
    return fam


@router.get("/nuclear-families")
def list_nuclear(request: Request, family_id: int | None = None) -> list[dict] | dict:
    """Every household (a list), or with `family_id` that family's dashboard view
    `{family_id, archived, nuclear_families:[… + anchored], unlinked:[…]}`."""
    with request.app.state.engine.connect() as conn:
        if family_id is not None:
            return _family_view(conn, family_id)
        rows = conn.execute(
            sa.select(nuclear_families).order_by(nuclear_families.c.name, nuclear_families.c.id)).mappings().all()
        return [_json(conn, row) for row in rows]


@router.post("/nuclear-families", status_code=201)
def create_nuclear(body: NuclearCreateIn, request: Request) -> dict:
    """Create a household; with `family_id` it is anchored to that (active) family's dashboard."""
    with request.app.state.engine.begin() as conn:
        if body.family_id is not None:
            _active_family(conn, body.family_id)
        nf_id = conn.execute(nuclear_families.insert().values(
            name=body.name, created_at=now_iso(), admin_family_id=body.family_id)).inserted_primary_key[0]
        return _json(conn, _nuclear(conn, nf_id))


@router.post("/nuclear-families/{nf_id}/attach")
def attach_nuclear(nf_id: int, body: AttachIn, request: Request) -> dict:
    """Anchor a legacy (unlinked) household to a family dashboard. Changes no members, kids or claims."""
    with request.app.state.engine.begin() as conn:
        _nuclear(conn, nf_id)
        _active_family(conn, body.family_id)
        if nf_id not in _unlinked_ids(conn):
            raise HTTPException(409, detail={"error": "linked",
                                              "message": "That household already shows on a family dashboard."})
        conn.execute(nuclear_families.update().where(nuclear_families.c.id == nf_id)
                     .values(admin_family_id=body.family_id))
        return _json(conn, _nuclear(conn, nf_id))


@router.patch("/nuclear-families/{nf_id}")
def rename_nuclear(nf_id: int, body: NuclearIn, request: Request) -> dict:
    with request.app.state.engine.begin() as conn:
        _nuclear(conn, nf_id)
        conn.execute(nuclear_families.update().where(nuclear_families.c.id == nf_id).values(name=body.name))
        return _json(conn, _nuclear(conn, nf_id))


@router.delete("/nuclear-families/{nf_id}")
def delete_nuclear(nf_id: int, request: Request) -> dict:
    """Its kids are deleted with it (a kid lives only in a household); its members are free to join another."""
    with request.app.state.engine.begin() as conn:
        _nuclear(conn, nf_id)
        kid_ids, user_ids = _kid_ids(conn, nf_id), _member_user_ids(conn, nf_id)
        for kid_id in kid_ids:
            soft_delete_kid(conn, kid_id)
        conn.execute(nuclear_members.delete().where(nuclear_members.c.nuclear_family_id == nf_id))
        conn.execute(nuclear_families.delete().where(nuclear_families.c.id == nf_id))
        _cleanup(conn, user_ids, [])
    return {"deleted": nf_id}


@router.post("/nuclear-families/{nf_id}/members")
def add_members(nf_id: int, body: MembersIn, request: Request) -> dict:
    """Add adults by email (pending until they sign in). An email already in another nuclear family is reported under
    `elsewhere` and not moved: the admin removes it there first."""
    added: list[str] = []
    skipped: list[str] = []
    invalid: list[str] = []
    elsewhere: list[str] = []
    with request.app.state.engine.begin() as conn:
        _nuclear(conn, nf_id)
        for raw in body.emails:
            email = normalize_email(raw)
            if not email:
                continue
            if len(email) > 320 or not EMAIL_RE.match(email):
                invalid.append(raw.strip())
                continue
            current = conn.execute(sa.select(nuclear_members.c.nuclear_family_id)
                                   .where(nuclear_members.c.email == email)).first()
            if current is not None:
                (skipped if current[0] == nf_id else elsewhere).append(email)
                continue
            user_id = conn.execute(sa.select(users.c.id).where(users.c.email == email)).scalar()
            conn.execute(nuclear_members.insert().values(
                nuclear_family_id=nf_id, email=email, user_id=user_id, added_at=now_iso()))
            added.append(email)
    return {"added": added, "skipped": skipped, "invalid": invalid, "elsewhere": elsewhere}


@router.delete("/nuclear-families/{nf_id}/members/{email}")
def remove_member(nf_id: int, email: str, request: Request) -> dict:
    email = normalize_email(email)
    with request.app.state.engine.begin() as conn:
        _nuclear(conn, nf_id)
        row = conn.execute(sa.select(nuclear_members.c.user_id).where(
            nuclear_members.c.nuclear_family_id == nf_id, nuclear_members.c.email == email)).first()
        if row is None:
            raise HTTPException(404, detail={"error": "not_found", "message": "Not in this nuclear family."})
        conn.execute(nuclear_members.delete().where(nuclear_members.c.email == email))
        _cleanup(conn, [row[0]] if row[0] is not None else [], _kid_ids(conn, nf_id))
        return _json(conn, _nuclear(conn, nf_id))


@router.put("/nuclear-families/{nf_id}/kids/{kid_id}")
def put_kid(nf_id: int, kid_id: int, request: Request) -> dict:
    """Put a live kid in this nuclear family, moving it out of any other."""
    with request.app.state.engine.begin() as conn:
        _nuclear(conn, nf_id)
        previous = _live_kid(conn, kid_id)["nuclear_family_id"]
        conn.execute(profiles.update().where(profiles.c.id == kid_id).values(nuclear_family_id=nf_id))
        if previous is not None and previous != nf_id:
            drop_unviewable_kid_claims(conn, kid_id)
        return _json(conn, _nuclear(conn, nf_id))


@router.post("/nuclear-families/{nf_id}/kids", status_code=201)
def create_kid(nf_id: int, body: KidNameIn, request: Request, admin: User = Depends(require_admin)) -> dict:
    """Create a kid in this household, its adults as the kid's parents. A kid's name is its identifier, so a name a
    live kid already has (ignoring case) is refused (409 `exists`): put that kid in instead."""
    with request.app.state.engine.begin() as conn:
        _nuclear(conn, nf_id)
        emails = list(conn.execute(sa.select(nuclear_members.c.email).where(
            nuclear_members.c.nuclear_family_id == nf_id).order_by(nuclear_members.c.email)).scalars())
        if not emails:
            raise HTTPException(409, detail={"error": "no_adults", "message": "Add an adult before adding a kid."})
        taken = conn.execute(sa.select(profiles.c.id).where(
            profiles.c.kind == "kid", sa.func.lower(profiles.c.display_name) == body.name.lower(),
            profiles.c.id.in_(sa.select(profile_managers.c.profile_id))).limit(1)).first()
        if taken is not None:
            raise HTTPException(409, detail={"error": "exists", "message": f"There is already a kid named {body.name}."})
        kid_id = conn.execute(profiles.insert().values(
            display_name=body.name, kind="kid", created_by=admin.id, created_at=now_iso(),
            nuclear_family_id=nf_id)).inserted_primary_key[0]
        for email in emails:
            _add_parent(conn, kid_id, email, admin)
        return _json(conn, _nuclear(conn, nf_id))


@router.delete("/nuclear-families/{nf_id}/kids/{kid_id}")
def remove_kid(nf_id: int, kid_id: int, request: Request) -> dict:
    """Take a kid out, which deletes it (a kid lives only in a household): its items go, and nobody sees it again."""
    with request.app.state.engine.begin() as conn:
        _nuclear(conn, nf_id)
        found = conn.execute(sa.select(profiles.c.id).where(
            profiles.c.id == kid_id, profiles.c.kind == "kid", profiles.c.nuclear_family_id == nf_id)).first()
        if found is None:
            raise HTTPException(404, detail={"error": "not_found", "message": "That kid isn't in this nuclear family."})
        soft_delete_kid(conn, kid_id)
        return _json(conn, _nuclear(conn, nf_id))
