"""Header auth (design.md §3).

nginx runs auth_request against the site's sign-in and always overwrites the X-Auth-Request-* headers, so they are
trusted as-is. There is no session of our own. Every signed-in request upserts the user, makes sure they have a person
profile, and links membership / manager rows that were waiting on their email.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import unquote

import sqlalchemy as sa
from fastapi import Depends, HTTPException, Request
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from .config import Settings
from .db import memberships, now_iso, nuclear_members, profile_managers, profiles, users

EMAIL_HEADER = "X-Auth-Request-Email"
SUB_HEADER = "X-Auth-Request-User"
NAME_HEADER = "X-Auth-Request-Preferred-Username"
ADMIN_HEADER = "X-Auth-Request-Admin"

LAST_SEEN_EVERY = timedelta(minutes=1)


@dataclass(frozen=True)
class User:
    id: int
    email: str
    name: str
    admin: bool
    profile_id: int


@dataclass(frozen=True)
class _Identity:
    email: str
    name: str
    sub: str | None
    admin: bool


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _identity(request: Request, settings: Settings) -> _Identity | None:
    h = request.headers
    if EMAIL_HEADER in h:
        # Present but empty is how nginx says "signed out"; dev mode never overrides it.
        email = normalize_email(h[EMAIL_HEADER])
        if not email:
            return None
        name = unquote(h.get(NAME_HEADER, "")).strip()[:200]
        return _Identity(
            email=email,
            name=name or email.split("@")[0][:200],
            sub=(h.get(SUB_HEADER) or "")[:255] or None,
            admin=h.get(ADMIN_HEADER, "0") == "1",
        )
    if settings.dev_email:
        return _Identity(
            email=settings.dev_email,
            name=settings.dev_email.split("@")[0],
            sub=None,
            admin=settings.dev_admin,
        )
    return None


def _sync_user(conn: Connection, ident: _Identity) -> tuple[int, int]:
    """Upsert the user row and their person profile; link waiting rows. Returns (user_id, profile_id)."""
    now = now_iso()
    row = conn.execute(sa.select(users).where(users.c.email == ident.email)).mappings().first()
    if row is None:
        user_id = conn.execute(
            users.insert().values(
                email=ident.email, google_sub=ident.sub, display_name=ident.name, created_at=now, last_seen_at=now
            )
        ).inserted_primary_key[0]
    else:
        user_id = row["id"]
        changes: dict = {}
        if ident.name != row["display_name"]:
            changes["display_name"] = ident.name
        if ident.sub and ident.sub != row["google_sub"]:
            changes["google_sub"] = ident.sub
        if datetime.fromisoformat(now) - datetime.fromisoformat(row["last_seen_at"]) >= LAST_SEEN_EVERY:
            changes["last_seen_at"] = now
        if changes:
            conn.execute(users.update().where(users.c.id == user_id).values(**changes))

    profile_id = conn.execute(sa.select(profiles.c.id).where(profiles.c.user_id == user_id)).scalar()
    if profile_id is None:
        profile_id = conn.execute(
            profiles.insert().values(
                user_id=user_id, display_name=ident.name, kind="person", created_by=user_id, created_at=now
            )
        ).inserted_primary_key[0]

    for table in (memberships, profile_managers, nuclear_members):
        waiting = (table.c.email == ident.email, table.c.user_id.is_(None))
        # Check first so the common case (nothing waiting) stays read-only.
        if conn.execute(sa.select(sa.literal(1)).select_from(table).where(*waiting).limit(1)).first():
            conn.execute(table.update().where(*waiting).values(user_id=user_id))
    return user_id, profile_id


def optional_user(request: Request) -> User | None:
    """The signed-in user, or None. Cached on the request so several dependencies share one upsert."""
    if hasattr(request.state, "user"):
        return request.state.user
    ident = _identity(request, request.app.state.settings)
    user = None
    if ident is not None:
        engine = request.app.state.engine
        try:
            with engine.begin() as conn:
                user_id, profile_id = _sync_user(conn, ident)
        except IntegrityError:
            # Another request (or worker) created the same user or profile at the same moment; the retry finds it.
            with engine.begin() as conn:
                user_id, profile_id = _sync_user(conn, ident)
        user = User(id=user_id, email=ident.email, name=ident.name, admin=ident.admin, profile_id=profile_id)
    request.state.user = user
    return user


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise HTTPException(401, detail={"error": "signed_out", "message": "Sign in to continue."})
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if not user.admin:
        raise HTTPException(403, detail={"error": "forbidden", "message": "Only the site admin can do that."})
    return user
