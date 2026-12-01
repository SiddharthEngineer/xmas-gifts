"""Who can see which profile (design.md §5). Plain functions over a connection; every router uses them.

A user's families are the non-archived families with a membership row for their user id. A person profile's families
are its user's; a kid's are the union over its managers that have signed in (user_id set). Archived families count for
nobody.
"""

from collections import defaultdict

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.engine import Connection

from .db import families, memberships, profile_managers, profiles


def _active_memberships():
    """(family_id, user_id) for every signed-in member of a non-archived family."""
    return (
        sa.select(memberships.c.family_id, memberships.c.user_id)
        .join(families, families.c.id == memberships.c.family_id)
        .where(families.c.archived_at.is_(None), memberships.c.user_id.is_not(None))
    )


def user_family_ids(conn: Connection, user_id: int) -> set[int]:
    m = _active_memberships().subquery()
    return set(conn.execute(sa.select(m.c.family_id).where(m.c.user_id == user_id)).scalars())


def profile_family_ids(conn: Connection, profile_id: int) -> set[int]:
    row = conn.execute(sa.select(profiles.c.kind, profiles.c.user_id).where(profiles.c.id == profile_id)).first()
    if row is None:
        return set()
    if row.kind == "person":
        return user_family_ids(conn, row.user_id) if row.user_id is not None else set()
    m = _active_memberships().subquery()
    return set(
        conn.execute(
            sa.select(m.c.family_id)
            .join(profile_managers, profile_managers.c.user_id == m.c.user_id)
            .where(profile_managers.c.profile_id == profile_id)
        ).scalars()
    )


def _is_owner_or_manager(conn: Connection, user_id: int, profile_id: int) -> bool:
    own = conn.execute(
        sa.select(profiles.c.id).where(profiles.c.id == profile_id, profiles.c.user_id == user_id)
    ).first()
    if own is not None:
        return True
    managed = conn.execute(
        sa.select(profile_managers.c.profile_id)
        .join(profiles, profiles.c.id == profile_managers.c.profile_id)
        .where(
            profile_managers.c.profile_id == profile_id,
            profile_managers.c.user_id == user_id,
            profiles.c.kind == "kid",
        )
    ).first()
    return managed is not None


def can_edit(conn: Connection, user_id: int, profile_id: int) -> bool:
    """Own person profile, or a manager of the kid profile."""
    return _is_owner_or_manager(conn, user_id, profile_id)


def can_view(conn: Connection, user_id: int, profile_id: int) -> bool:
    """Own profile, a managed kid, or a profile sharing a family with the user. Callers answer False with a 404."""
    if _is_owner_or_manager(conn, user_id, profile_id):
        return True
    mine = user_family_ids(conn, user_id)
    return bool(mine) and bool(mine & profile_family_ids(conn, profile_id))


def visible_profiles(conn: Connection, user_id: int) -> list[tuple[int, set[int]]]:
    """Every profile the user can view through a shared family, except their own person profile, each once, with the
    shared family ids (the user's families ∩ the profile's families). Ordered by profile id."""
    mine = user_family_ids(conn, user_id)
    if not mine:
        return []
    m = _active_memberships().where(memberships.c.family_id.in_(mine)).subquery()
    shared: dict[int, set[int]] = defaultdict(set)
    people = conn.execute(
        sa.select(profiles.c.id, m.c.family_id)
        .join(m, m.c.user_id == profiles.c.user_id)
        .where(profiles.c.kind == "person", profiles.c.user_id != user_id)
    )
    kids = conn.execute(
        sa.select(profile_managers.c.profile_id, m.c.family_id)
        .join(m, m.c.user_id == profile_managers.c.user_id)
        .join(profiles, profiles.c.id == profile_managers.c.profile_id)
        .where(profiles.c.kind == "kid")
    )
    for profile_id, family_id in [*people, *kids]:
        shared[profile_id].add(family_id)
    return sorted(shared.items())


NOT_FOUND = {"error": "not_found", "message": "No such profile."}


def require_view(conn: Connection, user_id: int, profile_id: int) -> None:
    """404 unless `can_view`; routers call this first so a stranger learns nothing."""
    if not can_view(conn, user_id, profile_id):
        raise HTTPException(404, detail=NOT_FOUND)


def require_edit(conn: Connection, user_id: int, profile_id: int) -> None:
    """404 unless `can_edit` (also for viewers who can't edit, so every write looks the same to outsiders)."""
    if not can_edit(conn, user_id, profile_id):
        raise HTTPException(404, detail=NOT_FOUND)
