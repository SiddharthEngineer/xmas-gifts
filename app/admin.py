"""Admin API for families (design.md §10 `/admin/families*`). Every route needs the admin; none returns claims (§6)."""

import re
import secrets
from typing import Annotated

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy.engine import Connection

from .auth import normalize_email, require_admin
from .db import families, items, memberships, now_iso, profile_managers, profiles, users
from .families import drop_unviewable_claims
from .seasons import current_season
from .visibility import profile_family_ids

router = APIRouter(prefix="/wishlists/api/admin", dependencies=[Depends(require_admin)])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class FamilyIn(BaseModel):
    name: Name


class MembersIn(BaseModel):
    emails: list[str]


class InviteIn(BaseModel):
    enabled: bool | None = None
    rotate: bool = False


def _new_token() -> str:
    return secrets.token_urlsafe(16)


def _invite_url(token: str) -> str:
    return f"/wishlists/join/{token}"


def _unique_slug(conn: Connection, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:180] or "family"
    taken = set(conn.execute(sa.select(families.c.slug).where(families.c.slug.like(f"{base}%"))).scalars())
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    return slug


def _family(conn: Connection, family_id: int):
    row = conn.execute(sa.select(families).where(families.c.id == family_id)).mappings().first()
    if row is None:
        raise HTTPException(404, detail={"error": "not_found", "message": "No such family."})
    return row


def _summary(row, member_count: int) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "slug": row["slug"],
        "created_at": row["created_at"],
        "archived_at": row["archived_at"],
        "member_count": member_count,
        "invite_url": _invite_url(row["invite_token"]),
        "invite_enabled": bool(row["invite_enabled"]),
    }


def _detail(conn: Connection, family_id: int) -> dict:
    fam = _family(conn, family_id)
    members = conn.execute(
        sa.select(memberships, users.c.display_name, profiles.c.display_name.label("profile_name"))
        .outerjoin(users, users.c.id == memberships.c.user_id)
        .outerjoin(profiles, profiles.c.user_id == memberships.c.user_id)
        .where(memberships.c.family_id == family_id)
        .order_by(memberships.c.email)
    ).mappings().all()
    # Kids reach a family only through their signed-in managers, so list them with the members who manage them.
    kid_rows = conn.execute(
        sa.select(profiles.c.id, profiles.c.display_name, memberships.c.email)
        .join(profile_managers, profile_managers.c.profile_id == profiles.c.id)
        .join(memberships, memberships.c.user_id == profile_managers.c.user_id)
        .where(memberships.c.family_id == family_id, profiles.c.kind == "kid")
        .order_by(profiles.c.display_name, profiles.c.id, memberships.c.email)
    ).all()
    kids: dict[int, dict] = {}
    for kid_id, name, parent in kid_rows:
        kids.setdefault(kid_id, {"id": kid_id, "name": name, "parents": []})["parents"].append(parent)
    return {
        **_summary(fam, len(members)),
        "members": [
            {
                "email": m["email"],
                "name": m["profile_name"] or m["display_name"],
                "source": m["source"],
                "joined_at": m["joined_at"],
                "signed_in": m["user_id"] is not None,
            }
            for m in members
        ],
        "kids": list(kids.values()),
    }


@router.get("/families")
def list_families(request: Request) -> dict:
    counts = (
        sa.select(memberships.c.family_id, sa.func.count().label("n")).group_by(memberships.c.family_id).subquery()
    )
    with request.app.state.engine.connect() as conn:
        rows = conn.execute(
            sa.select(families, sa.func.coalesce(counts.c.n, 0).label("member_count"))
            .outerjoin(counts, counts.c.family_id == families.c.id)
            .order_by(families.c.archived_at.is_not(None), families.c.name, families.c.id)
        ).mappings().all()
    return {"families": [_summary(r, r["member_count"]) for r in rows]}


@router.get("/people")
def list_people(request: Request) -> dict:
    """Every adult on an active family's roster (pending or signed in), once each: who the households pick from."""
    with request.app.state.engine.connect() as conn:
        rows = conn.execute(
            sa.select(memberships.c.email, memberships.c.user_id, users.c.display_name,
                      profiles.c.display_name.label("profile_name"))
            .join(families, families.c.id == memberships.c.family_id)
            .outerjoin(users, users.c.id == memberships.c.user_id)
            .outerjoin(profiles, profiles.c.user_id == memberships.c.user_id)
            .where(families.c.archived_at.is_(None))
            .order_by(memberships.c.email)
        ).mappings().all()
    people: dict[str, dict] = {}
    for r in rows:
        people.setdefault(r["email"], {
            "email": r["email"],
            "name": r["profile_name"] or r["display_name"],
            "signed_in": r["user_id"] is not None,
        })
    return {"people": list(people.values())}


@router.post("/families", status_code=201)
def create_family(body: FamilyIn, request: Request) -> dict:
    with request.app.state.engine.begin() as conn:
        family_id = conn.execute(families.insert().values(
            name=body.name, slug=_unique_slug(conn, body.name), invite_token=_new_token(), created_at=now_iso()
        )).inserted_primary_key[0]
        return _detail(conn, family_id)


@router.get("/families/{family_id}")
def family_detail(family_id: int, request: Request) -> dict:
    with request.app.state.engine.connect() as conn:
        return _detail(conn, family_id)


@router.patch("/families/{family_id}")
def rename_family(family_id: int, body: FamilyIn, request: Request) -> dict:
    with request.app.state.engine.begin() as conn:
        _family(conn, family_id)
        conn.execute(families.update().where(families.c.id == family_id).values(name=body.name))
        return _detail(conn, family_id)


@router.delete("/families/{family_id}")
def archive_family(family_id: int, request: Request) -> dict:
    with request.app.state.engine.begin() as conn:
        fam = _family(conn, family_id)
        if fam["archived_at"] is None:
            conn.execute(families.update().where(families.c.id == family_id).values(archived_at=now_iso()))
            # Everyone loses this family at once; apply §6 cleanup to each signed-in member.
            for user_id in conn.execute(
                sa.select(memberships.c.user_id)
                .where(memberships.c.family_id == family_id, memberships.c.user_id.is_not(None))
            ).scalars().all():
                drop_unviewable_claims(conn, user_id)
        return _detail(conn, family_id)


@router.post("/families/{family_id}/members")
def add_members(family_id: int, body: MembersIn, request: Request) -> dict:
    added: list[str] = []
    skipped: list[str] = []
    invalid: list[str] = []
    with request.app.state.engine.begin() as conn:
        _family(conn, family_id)
        existing = set(conn.execute(
            sa.select(memberships.c.email).where(memberships.c.family_id == family_id)).scalars())
        for raw in body.emails:
            email = normalize_email(raw)
            if not email:
                continue
            if len(email) > 320 or not EMAIL_RE.match(email):
                invalid.append(raw.strip())
                continue
            if email in existing:
                skipped.append(email)
                continue
            user_id = conn.execute(sa.select(users.c.id).where(users.c.email == email)).scalar()
            conn.execute(memberships.insert().values(
                family_id=family_id, email=email, user_id=user_id, source="admin", joined_at=now_iso()))
            existing.add(email)
            added.append(email)
    return {"added": added, "skipped": skipped, "invalid": invalid}


@router.delete("/families/{family_id}/members/{email}")
def remove_member(family_id: int, email: str, request: Request) -> dict:
    email = normalize_email(email)
    with request.app.state.engine.begin() as conn:
        _family(conn, family_id)
        user_id = conn.execute(
            sa.select(memberships.c.user_id).where(memberships.c.family_id == family_id, memberships.c.email == email)
        ).first()
        if user_id is None:
            raise HTTPException(404, detail={"error": "not_found", "message": "Not a member of this family."})
        conn.execute(memberships.delete().where(memberships.c.family_id == family_id, memberships.c.email == email))
        if user_id[0] is not None:
            drop_unviewable_claims(conn, user_id[0])
    return {"removed": email}


@router.post("/families/{family_id}/invite")
def update_invite(family_id: int, body: InviteIn, request: Request) -> dict:
    with request.app.state.engine.begin() as conn:
        _family(conn, family_id)
        changes: dict = {}
        if body.enabled is not None:
            changes["invite_enabled"] = body.enabled
        if body.rotate:
            changes["invite_token"] = _new_token()
        if changes:
            conn.execute(families.update().where(families.c.id == family_id).values(**changes))
        fam = _family(conn, family_id)
    return {"invite_url": _invite_url(fam["invite_token"]), "invite_enabled": bool(fam["invite_enabled"])}


@router.get("/overview")
def overview(request: Request) -> dict:
    """Every live profile with its families and active item count this season. Deleted kids (no managers left) are
    skipped. No claim data (§6)."""
    season = current_season(settings=request.app.state.settings)
    counts = (
        sa.select(items.c.profile_id, sa.func.count().label("n"))
        .where(items.c.season == season, items.c.status == "active")
        .group_by(items.c.profile_id)
        .subquery()
    )
    managed = sa.select(profile_managers.c.profile_id)
    with request.app.state.engine.connect() as conn:
        rows = conn.execute(
            sa.select(profiles.c.id, profiles.c.display_name, profiles.c.kind,
                      sa.func.coalesce(counts.c.n, 0).label("item_count"))
            .outerjoin(counts, counts.c.profile_id == profiles.c.id)
            .where(sa.or_(profiles.c.kind == "person", profiles.c.id.in_(managed)))
            .order_by(profiles.c.display_name, profiles.c.id)
        ).all()
        names = dict(conn.execute(sa.select(families.c.id, families.c.name)).all())
        return {"season": season, "profiles": [
            {"id": pid, "name": name, "kind": kind,
             "families": sorted(names[f] for f in profile_family_ids(conn, pid)), "item_count": n}
            for pid, name, kind, n in rows
        ]}
