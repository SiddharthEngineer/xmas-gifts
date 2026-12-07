"""Wishlist items and their two serializations (design.md §6, §10).

The owner view goes to editors and carries no claim information of any kind, ordered by position only. The giver view
adds `claimed` / `claimed_by_me` and sorts unclaimed first. `claimed_by_me` means the claim is shared with the viewer
(their own, or their nuclear family's for someone outside it, `visibility.shared_with_me`), and `claimed_by` names the
claimer only then and only when it isn't the viewer. Only `active` items of the current season are ever listed.
"""

from typing import Annotated
from urllib.parse import urlsplit

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy.engine import Connection

from .auth import User, current_user
from .db import claims, items, now_iso, users
from .seasons import current_season
from .visibility import can_edit, require_edit, shared_giver_filter

router = APIRouter(prefix="/wishlists/api")

MAX_PRICE_CENTS = 100_000_000  # $1M; well inside the 32-bit column
ITEM_NOT_FOUND = {"error": "not_found", "message": "No such item."}
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Currency = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{3}$")]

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


def giver_item(row, claim_state: tuple[bool, bool], claimed_by: str | None = None) -> dict:
    """`claim_state` is (claimed, claimed_by_me); `claimed_by` is the claimer's name on a claim shared by someone else."""
    claimed, claimed_by_me = claim_state
    return {**owner_item(row), "claimed": claimed, "claimed_by_me": claimed_by_me,
            "claimed_by": claimed_by if claimed_by_me else None}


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
    open_claims = {c.item_id: c for c in conn.execute(
        sa.select(claims.c.item_id, claims.c.giver_id, users.c.display_name)
        .join(users, users.c.id == claims.c.giver_id)
        .where(claims.c.item_id.in_([r["id"] for r in rows]), claims.c.closed.is_(False)))}
    givers, excluded = shared_giver_filter(conn, user_id)
    shared = profile_id not in excluded

    def state(item_id: int) -> tuple[tuple[bool, bool], str | None]:
        c = open_claims.get(item_id)
        if c is None:
            return (False, False), None
        if c.giver_id == user_id:
            return (True, True), None
        if shared and c.giver_id in givers:
            return (True, True), c.display_name
        return (True, False), None

    out = [giver_item(r, *state(r["id"])) for r in rows]
    # Rows are already in position order and sort() is stable.
    out.sort(key=lambda i: i["claimed"])
    return out


class ItemIn(BaseModel):
    title: Title
    description: Description = ""
    url: str | None = None
    price_cents: Annotated[int, Field(ge=0, le=MAX_PRICE_CENTS)] | None = None
    currency: Currency = "USD"
    image_url: str | None = None
    quantity: Annotated[int, Field(ge=1, le=99)] = 1
    most_wanted: bool = False

    @field_validator("url", "image_url")
    @classmethod
    def _urls(cls, v: str | None) -> str | None:
        return http_url(v)


class ItemPatch(ItemIn):
    """Same rules; only the fields sent change."""

    title: Title | None = None
    description: Description | None = None
    currency: Currency | None = None
    quantity: Annotated[int, Field(ge=1, le=99)] | None = None
    most_wanted: bool | None = None


class OrderIn(BaseModel):
    ids: list[int]


def _editable_item(conn: Connection, user: User, item_id: int, season: int):
    """The item, if it is listed (active, this season) and the user can edit its profile; the same 404 otherwise, so a
    stranger can't tell which ids exist. Pending items go through the season review instead (§8)."""
    row = conn.execute(sa.select(items).where(
        items.c.id == item_id, items.c.status == "active", items.c.season == season)).mappings().first()
    if row is None or not can_edit(conn, user.id, row["profile_id"]):
        raise HTTPException(404, detail=ITEM_NOT_FOUND)
    return row


def _item(conn: Connection, item_id: int):
    return conn.execute(sa.select(items).where(items.c.id == item_id)).mappings().one()


@router.post("/profiles/{profile_id}/items", status_code=201)
def create_item(profile_id: int, body: ItemIn, request: Request, user: User = Depends(current_user)) -> dict:
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        require_edit(conn, user.id, profile_id)
        last = conn.execute(sa.select(sa.func.max(items.c.position)).where(
            items.c.profile_id == profile_id, items.c.season == season, items.c.status == "active")).scalar()
        item_id = conn.execute(items.insert().values(
            profile_id=profile_id, season=season, position=(last or 0) + 1, status="active", created_at=now_iso(),
            **body.model_dump())).inserted_primary_key[0]
        return owner_item(_item(conn, item_id))


@router.patch("/items/{item_id}")
def update_item(item_id: int, body: ItemPatch, request: Request, user: User = Depends(current_user)) -> dict:
    changes = body.model_dump(exclude_unset=True)
    for required in ("title", "description", "currency", "quantity", "most_wanted"):
        if required in changes and changes[required] is None:
            raise HTTPException(422, detail={"error": "invalid", "message": f"{required}: may not be empty"})
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        row = _editable_item(conn, user, item_id, season)
        changes = {k: v for k, v in changes.items() if row[k] != v}
        if changes:
            # Never looks at claims (§6); the giver's shopping list compares edited_at with claimed_at, so only a
            # real change moves it.
            conn.execute(items.update().where(items.c.id == item_id).values(**changes, edited_at=now_iso()))
        return owner_item(_item(conn, item_id))


@router.delete("/items/{item_id}")
def delete_item(item_id: int, request: Request, user: User = Depends(current_user)) -> dict:
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        _editable_item(conn, user, item_id, season)
        # Soft delete, and never looks at claims (§6): the claim stays and shows item_removed to its giver.
        conn.execute(items.update().where(items.c.id == item_id).values(status="deleted"))
    return {"deleted": item_id}


@router.put("/profiles/{profile_id}/items/order")
def reorder_items(profile_id: int, body: OrderIn, request: Request, user: User = Depends(current_user)) -> dict:
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        require_edit(conn, user.id, profile_id)
        active = [r["id"] for r in _active_rows(conn, profile_id, season)]
        if len(body.ids) != len(set(body.ids)) or set(body.ids) != set(active):
            raise HTTPException(409, detail={"error": "stale_order",
                                             "message": "The list changed; reload it and try again."})
        for position, item_id in enumerate(body.ids, start=1):
            conn.execute(items.update().where(items.c.id == item_id).values(position=position))
        return {"items": owner_items(conn, profile_id, season)}
