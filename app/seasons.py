"""Seasons (design.md §8). A season is the Christmas year; it rolls over on January 15."""

from datetime import date

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from .config import Settings, get_settings
from .db import claims, items, profiles

ROLLOVER = (1, 15)  # (month, day): from this day on, the new year's season has started


def today_for(settings: Settings | None = None) -> date:
    """Today, or `WISHLISTS_TODAY` (YYYY-MM-DD) when set."""
    settings = settings or get_settings()
    return date.fromisoformat(settings.today) if settings.today else date.today()


def current_season(today: date | None = None, settings: Settings | None = None) -> int:
    """The year of `today` from January 15 on, else the previous year. `today` defaults to `today_for(settings)`."""
    d = today or today_for(settings)
    return d.year if (d.month, d.day) >= ROLLOVER else d.year - 1


def rollover(conn: Connection, profile_id: int, season: int) -> None:
    """Lazy rollover (§8), run when an editor reads the profile: items still `active` in an older season wait for the
    editor's keep/remove review as `pending_review`, and open claims from older seasons close. Sets nothing else;
    the review sets `reviewed_season`. Idempotent; it only writes when something is left over, so ordinary reads
    don't take the write lock."""
    reviewed = conn.execute(sa.select(profiles.c.reviewed_season).where(profiles.c.id == profile_id)).scalar()
    if reviewed is not None and reviewed >= season:
        return
    old_items = (items.c.profile_id == profile_id, items.c.season < season, items.c.status == "active")
    old_claims = (claims.c.recipient_profile_id == profile_id, claims.c.season < season, claims.c.closed.is_(False))
    if conn.execute(sa.select(items.c.id).where(*old_items).limit(1)).first() is not None:
        conn.execute(items.update().where(*old_items).values(status="pending_review"))
    if conn.execute(sa.select(claims.c.id).where(*old_claims).limit(1)).first() is not None:
        conn.execute(claims.update().where(*old_claims).values(closed=True))


def idea_counts(conn: Connection, profile_ids, season: int) -> dict[int, int]:
    """profile id -> its active items this season (the dashboard's "ideas"). Profiles with none are left out."""
    return dict(conn.execute(
        sa.select(items.c.profile_id, sa.func.count())
        .where(items.c.profile_id.in_(list(profile_ids)), items.c.season == season, items.c.status == "active")
        .group_by(items.c.profile_id)).all())
