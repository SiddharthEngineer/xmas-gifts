"""Wishlist items and their two serializations (design.md §6, §10).

The owner view goes to editors and carries no claim information of any kind, ordered by position only. The giver view
adds `claimed` / `claimed_by_me` (never who claimed) and sorts unclaimed first. Only `active` items of the current
season are ever listed.
"""

from urllib.parse import urlsplit

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from .db import claims, items

OWNER_FIELDS = ("id", "title", "description", "url", "price_cents", "currency", "image_url", "quantity",
                "most_wanted", "position", "edited_at")


def http_url(value: str | None, max_length: int = 2000) -> str | None:
    """Pydantic validator body: an http(s) URL with a host, or None for empty."""
    if value is None or not value.strip():
        return None
    value = value.strip()
    if len(value) > max_length:
        raise ValueError(f"at most {max_length} characters")
    parts = urlsplit(value)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise ValueError("must be an http(s) URL")
    return value


def owner_item(row) -> dict:
    out = {f: row[f] for f in OWNER_FIELDS}
    out["most_wanted"] = bool(out["most_wanted"])
    return out


def giver_item(row, claim_state: tuple[bool, bool]) -> dict:
    """`claim_state` is (claimed, claimed_by_me)."""
    claimed, claimed_by_me = claim_state
    return {**owner_item(row), "claimed": claimed, "claimed_by_me": claimed_by_me}


def _active_rows(conn: Connection, profile_id: int, season: int):
    return conn.execute(
        sa.select(items)
        .where(items.c.profile_id == profile_id, items.c.season == season, items.c.status == "active")
        .order_by(items.c.position, items.c.id)
    ).mappings().all()


def owner_items(conn: Connection, profile_id: int, season: int) -> list[dict]:
    return [owner_item(r) for r in _active_rows(conn, profile_id, season)]


def giver_items(conn: Connection, profile_id: int, season: int, user_id: int) -> list[dict]:
    rows = _active_rows(conn, profile_id, season)
    open_claims = dict(conn.execute(
        sa.select(claims.c.item_id, claims.c.giver_id)
        .where(claims.c.item_id.in_([r["id"] for r in rows]), claims.c.closed.is_(False))
    ).all())
    out = [giver_item(r, (r["id"] in open_claims, open_claims.get(r["id"]) == user_id)) for r in rows]
    # Rows are already in position order and sort() is stable.
    out.sort(key=lambda i: i["claimed"])
    return out
