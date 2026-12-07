"""Who can see which profile (design.md §5). Plain functions over a connection; every router uses them.

A user's families are the non-archived families with a membership row for their user id. A person profile's families
are its user's; a kid's are the union over its managers that have signed in (user_id set) and the signed-in members of
its nuclear family. Archived families count for nobody.

Families (`families`) are extended families and decide who sees whom. A nuclear family (`nuclear_families`) is a
household: its adults manage its kids as if they were the kids' managers, and it changes no visibility on its own.
"""

from collections import defaultdict

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.engine import Connection

from .db import families, memberships, nuclear_members, profile_managers, profiles


def _active_memberships():
    """(family_id, user_id) for every signed-in member of a non-archived family."""
    return (
        sa.select(memberships.c.family_id, memberships.c.user_id)
        .join(families, families.c.id == memberships.c.family_id)
        .where(families.c.archived_at.is_(None), memberships.c.user_id.is_not(None))
    )


def nuclear_family_of(conn: Connection, user_id: int) -> int | None:
    """The user's nuclear family id, or None."""
    return conn.execute(
        sa.select(nuclear_members.c.nuclear_family_id).where(nuclear_members.c.user_id == user_id)
    ).scalar()


def household_user_ids(conn: Connection, user_id: int) -> set[int]:
    """The signed-in members of the user's nuclear family, the user included; just the user when they have none."""
    nf = nuclear_family_of(conn, user_id)
    if nf is None:
        return {user_id}
    members = conn.execute(sa.select(nuclear_members.c.user_id).where(
        nuclear_members.c.nuclear_family_id == nf, nuclear_members.c.user_id.is_not(None))).scalars()
    return {user_id, *members}


def household_profile_ids(conn: Connection, user_id: int) -> set[int]:
    """The person profiles of the user's household (see `household_user_ids`) plus the kids in their nuclear family."""
    people = set(conn.execute(sa.select(profiles.c.id).where(
        profiles.c.kind == "person", profiles.c.user_id.in_(household_user_ids(conn, user_id)))).scalars())
    nf = nuclear_family_of(conn, user_id)
    if nf is None:
        return people
    kids = conn.execute(sa.select(profiles.c.id).where(
        profiles.c.kind == "kid", profiles.c.nuclear_family_id == nf)).scalars()
    return people | set(kids)


def shared_with_me(conn: Connection, user_id: int, giver_id: int, recipient_profile_id: int) -> bool:
    """Whether a claim by `giver_id` for `recipient_profile_id` is the user's to see and work on (design.md §6, §7): their
    own, or their household's for someone outside the household. A claim for someone inside it stays its giver's."""
    if giver_id == user_id:
        return True
    return giver_id in household_user_ids(conn, user_id) and \
        recipient_profile_id not in household_profile_ids(conn, user_id)


def shared_giver_filter(conn: Connection, user_id: int) -> tuple[set[int], set[int]]:
    """`shared_with_me` for lists: (giver ids, excluded recipient ids). A claim is shared when its giver is the user, or
    its giver is in the first set and its recipient isn't in the second."""
    return household_user_ids(conn, user_id), household_profile_ids(conn, user_id)


def shared_claims_clause(conn: Connection, user_id: int, giver_col, recipient_col):
    """`shared_giver_filter` as a SQL condition over a claim's giver and recipient columns."""
    givers, excluded = shared_giver_filter(conn, user_id)
    return sa.or_(giver_col == user_id, sa.and_(giver_col.in_(givers), recipient_col.not_in(excluded)))


def _managed_kids_query(user_id: int):
    """Ids of the kids the user manages: a manager row for them, or the kid is in the user's nuclear family."""
    by_row = sa.select(profile_managers.c.profile_id).where(profile_managers.c.user_id == user_id)
    nf = sa.select(nuclear_members.c.nuclear_family_id).where(nuclear_members.c.user_id == user_id)
    return sa.select(profiles.c.id).where(
        profiles.c.kind == "kid",
        sa.or_(profiles.c.id.in_(by_row), profiles.c.nuclear_family_id.in_(nf)),
    )


def managed_kid_ids(conn: Connection, user_id: int) -> set[int]:
    """Kids with a manager row for the user, plus kids in the user's nuclear family. A deleted kid has neither (deleting
    removes its manager rows and takes it out of its nuclear family)."""
    return set(conn.execute(_managed_kids_query(user_id)).scalars())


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
    managers = sa.select(profile_managers.c.user_id).where(profile_managers.c.profile_id == profile_id)
    household = (
        sa.select(nuclear_members.c.user_id)
        .join(profiles, profiles.c.nuclear_family_id == nuclear_members.c.nuclear_family_id)
        .where(profiles.c.id == profile_id)
    )
    return set(
        conn.execute(
            sa.select(m.c.family_id).where(sa.or_(m.c.user_id.in_(managers), m.c.user_id.in_(household)))
        ).scalars()
    )


def _is_owner_or_manager(conn: Connection, user_id: int, profile_id: int) -> bool:
    own = conn.execute(
        sa.select(profiles.c.id).where(profiles.c.id == profile_id, profiles.c.user_id == user_id)
    ).first()
    if own is not None:
        return True
    managed = conn.execute(_managed_kids_query(user_id).where(profiles.c.id == profile_id)).first()
    return managed is not None


def can_edit(conn: Connection, user_id: int, profile_id: int) -> bool:
    """Own person profile, or a manager of the kid profile (a manager row, or the kid is in the user's nuclear
    family)."""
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
    household_kids = conn.execute(
        sa.select(profiles.c.id, m.c.family_id)
        .join(nuclear_members, nuclear_members.c.nuclear_family_id == profiles.c.nuclear_family_id)
        .join(m, m.c.user_id == nuclear_members.c.user_id)
        .where(profiles.c.kind == "kid")
    )
    for profile_id, family_id in [*people, *kids, *household_kids]:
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
