"""Claims and the giver's private shopping list (design.md §6, §7, §10).

Everything here answers only to the giver: an owner never receives a response that mentions a claim on their own list.
One open claim per item is enforced twice: the claim transaction re-checks for an open claim after locking the item row
(`FOR UPDATE` on Postgres; sqlite serialises writers), and the partial unique index `uq_claims_open_item` turns any race
that slips through into the same 409.
"""

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from .auth import User, current_user
from .db import claims, items, now_iso, profiles
from .items import ITEM_NOT_FOUND, giver_item
from .seasons import current_season
from .visibility import can_view

router = APIRouter(prefix="/wishlists/api")

ALREADY_CLAIMED = {"error": "already_claimed", "message": "Someone has already claimed this."}
OWN_LIST = {"error": "own_list", "message": "You can't claim things on your own list."}
PURCHASED = {"error": "purchased", "message": "You've already bought this; untick Purchased first."}


def _viewable_item(conn: Connection, user: User, item_id: int, season: int, lock: bool = False):
    """The item if it is listed (active, this season) on a profile the user can view; one 404 otherwise."""
    query = sa.select(items).where(items.c.id == item_id, items.c.status == "active", items.c.season == season)
    if lock and conn.dialect.name == "postgresql":
        query = query.with_for_update()
    row = conn.execute(query).mappings().first()
    if row is None or not can_view(conn, user.id, row["profile_id"]):
        raise HTTPException(404, detail=ITEM_NOT_FOUND)
    return row


def own_person_profile(conn: Connection, user: User, profile_id: int) -> bool:
    """A person can't give to themselves; a kid's manager can give to the kid."""
    owner = conn.execute(sa.select(profiles.c.user_id).where(profiles.c.id == profile_id)).scalar()
    return owner is not None and owner == user.id


def _open_claim(conn: Connection, item_id: int):
    return conn.execute(sa.select(claims).where(claims.c.item_id == item_id, claims.c.closed.is_(False))) \
        .mappings().first()


@router.post("/items/{item_id}/claim", status_code=201)
def claim_item(item_id: int, request: Request, user: User = Depends(current_user)) -> dict:
    season = current_season(settings=request.app.state.settings)
    try:
        with request.app.state.engine.begin() as conn:
            row = _viewable_item(conn, user, item_id, season, lock=True)
            if own_person_profile(conn, user, row["profile_id"]):
                raise HTTPException(409, detail=OWN_LIST)
            if _open_claim(conn, item_id) is not None:
                raise HTTPException(409, detail=ALREADY_CLAIMED)
            claim_id = conn.execute(claims.insert().values(
                item_id=item_id, recipient_profile_id=row["profile_id"], giver_id=user.id, season=season,
                price_cents=row["price_cents"], claimed_at=now_iso())).inserted_primary_key[0]
    except IntegrityError:
        # A concurrent claim won the race; the unique index caught it and the transaction rolled back.
        raise HTTPException(409, detail=ALREADY_CLAIMED) from None
    return {"claim_id": claim_id, "item": giver_item(row, (True, True))}


@router.delete("/items/{item_id}/claim")
def unclaim_item(item_id: int, request: Request, user: User = Depends(current_user)) -> dict:
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        row = _viewable_item(conn, user, item_id, season)
        mine = _open_claim(conn, item_id)
        if mine is None or mine["giver_id"] != user.id:
            raise HTTPException(404, detail={"error": "not_found", "message": "You haven't claimed this."})
        if mine["purchased_at"] is not None:
            raise HTTPException(409, detail=PURCHASED)
        conn.execute(claims.delete().where(claims.c.id == mine["id"]))
    return {"item": giver_item(row, (False, False))}
