"""Invite links, join and leave (design.md §6, §10), plus the claim cleanup leave and admin removal share."""

import secrets
import threading
import time
from collections import deque

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from .auth import User, current_user, optional_user
from .db import claims, families, memberships, now_iso, profile_managers, profiles
from .visibility import can_view

JOIN_LIMIT = 10
JOIN_WINDOW_S = 60.0

router = APIRouter(prefix="/wishlists/api")

NOT_FOUND = {"error": "not_found", "message": "This invite link doesn't work any more. Ask for a new one."}


def drop_unviewable_claims(conn: Connection, user_id: int) -> None:
    """§6: after a user leaves or is removed from a family, delete the open, unpurchased claims whose giver can no
    longer view the recipient, in both directions: the user's claims on others, and others' claims on the user's
    profile and the kids they manage (so no item stays blocked by a claim its giver can't reach). Purchased claims
    stay. Returns nothing: a count would tell the user that their own list had claims."""
    unpurchased = (claims.c.closed.is_(False), claims.c.purchased_at.is_(None))
    own = sa.select(profiles.c.id).where(profiles.c.user_id == user_id)
    managed = sa.select(profile_managers.c.profile_id).where(profile_managers.c.user_id == user_id)
    pairs = conn.execute(
        sa.select(claims.c.giver_id, claims.c.recipient_profile_id)
        .where(
            *unpurchased,
            sa.or_(
                claims.c.giver_id == user_id,
                claims.c.recipient_profile_id.in_(own),
                claims.c.recipient_profile_id.in_(managed),
            ),
        )
        .distinct()
    ).all()
    for giver_id, profile_id in pairs:
        if not can_view(conn, giver_id, profile_id):
            conn.execute(claims.delete().where(
                *unpurchased, claims.c.giver_id == giver_id, claims.c.recipient_profile_id == profile_id))


class RateLimiter:
    """At most `limit` calls per key in a sliding window. In-memory: per worker, reset on restart. Thread-safe, since
    sync endpoints run in a threadpool."""

    def __init__(self, limit: int, window_s: float):
        self.limit, self.window_s = limit, window_s
        self._hits: dict[object, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: object) -> bool:
        now = time.monotonic()
        with self._lock:
            # Forget keys whose window has passed, so the map doesn't grow with every user ever seen.
            for k in [k for k, h in self._hits.items() if now - h[-1] >= self.window_s]:
                del self._hits[k]
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= self.window_s:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


def _family_by_token(conn: Connection, token: str):
    """The live family for an invite token; unknown, disabled and archived all give the same 404."""
    row = conn.execute(sa.select(families).where(families.c.invite_token == token)).mappings().first()
    if (
        row is None
        or not secrets.compare_digest(row["invite_token"].encode(), token.encode())
        or not row["invite_enabled"]
        or row["archived_at"] is not None
    ):
        raise HTTPException(404, detail=NOT_FOUND)
    return row


def _is_member(conn: Connection, family_id: int, email: str) -> bool:
    return conn.execute(
        sa.select(memberships.c.family_id).where(memberships.c.family_id == family_id, memberships.c.email == email)
    ).first() is not None


@router.get("/join/{token}")
def join_preview(token: str, request: Request, user: User | None = Depends(optional_user)) -> dict:
    with request.app.state.engine.connect() as conn:
        fam = _family_by_token(conn, token)
        # Names of members who have signed in (their profile name); emails never leave the admin pages.
        names = conn.execute(
            sa.select(profiles.c.display_name)
            .join(memberships, memberships.c.user_id == profiles.c.user_id)
            .where(memberships.c.family_id == fam["id"], profiles.c.kind == "person")
            .order_by(profiles.c.display_name)
        ).scalars().all()
        member = user is not None and _is_member(conn, fam["id"], user.email)
    return {"family": {"name": fam["name"], "members": list(names)}, "member": member}


@router.post("/join/{token}")
def join(token: str, request: Request, user: User = Depends(current_user)) -> dict:
    if not request.app.state.join_limiter.allow(user.id):
        raise HTTPException(429, detail={"error": "too_many_attempts", "message": "Too many tries. Wait a minute."})
    try:
        with request.app.state.engine.begin() as conn:
            fam = _family_by_token(conn, token)
            joined = not _is_member(conn, fam["id"], user.email)
            if joined:
                conn.execute(memberships.insert().values(
                    family_id=fam["id"], email=user.email, user_id=user.id, source="link", joined_at=now_iso()))
    except IntegrityError:
        joined = False  # joined at the same moment in another request
    return {"family": {"id": fam["id"], "name": fam["name"]}, "member": True, "joined": joined}


@router.delete("/families/{family_id}/membership")
def leave(family_id: int, request: Request, user: User = Depends(current_user)) -> dict:
    with request.app.state.engine.begin() as conn:
        removed = conn.execute(
            memberships.delete().where(memberships.c.family_id == family_id, memberships.c.email == user.email)
        ).rowcount
        if not removed:
            raise HTTPException(404, detail={"error": "not_found", "message": "You're not in that family."})
        drop_unviewable_claims(conn, user.id)
    return {"left": True}
