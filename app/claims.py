"""Claims and the giver's shopping list (design.md §6, §7, §10).

Everything here answers only to the givers a claim is shared with (`visibility.shared_with_me`: its giver, and the
giver's nuclear family when the recipient is outside it). An owner never receives a response that mentions a claim on
their own list.
One open claim per item is enforced twice: the claim transaction re-checks for an open claim after locking the item row
(`FOR UPDATE` on Postgres; a no-op write takes sqlite's write lock), and the partial unique index `uq_claims_open_item`
turns any race that slips through into the same 409.
"""

from typing import Annotated

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from .auth import User, current_user
from .db import claims, items, now_iso, profiles, users
from .items import ITEM_NOT_FOUND, MAX_PRICE_CENTS, Title, giver_item, http_url
from .seasons import current_season
from .visibility import can_view, require_view, shared_claims_clause, shared_with_me

router = APIRouter(prefix="/wishlists/api")

ALREADY_CLAIMED = {"error": "already_claimed", "message": "Someone has already claimed this."}
OWN_LIST = {"error": "own_list", "message": "You can't claim things on your own list."}
NOT_CLAIMED = {"error": "not_found", "message": "You haven't claimed this."}
PURCHASED = {"error": "purchased", "message": "You've already bought this; untick Purchased first."}


def _viewable_item(conn: Connection, user: User, item_id: int, season: int, lock: bool = False):
    """The item if it is listed (active, this season) on a profile the user can view; one 404 otherwise."""
    query = sa.select(items).where(items.c.id == item_id, items.c.status == "active", items.c.season == season)
    if lock and conn.dialect.name == "postgresql":
        query = query.with_for_update()
    elif lock:
        # sqlite's deferred BEGIN lets two readers race to upgrade (SQLITE_BUSY, a 500); a no-op write takes the
        # write lock first, so the second claim waits and then sees the first.
        conn.execute(items.update().where(items.c.id == item_id).values(id=items.c.id))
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
        if mine is None or not shared_with_me(conn, user.id, mine["giver_id"], mine["recipient_profile_id"]):
            raise HTTPException(404, detail=NOT_CLAIMED)
        if mine["purchased_at"] is not None:
            raise HTTPException(409, detail=PURCHASED)
        conn.execute(claims.delete().where(claims.c.id == mine["id"]))
    return {"item": giver_item(row, (False, False))}


STAGES = ("purchased", "shipped", "delivered")
CLAIM_NOT_FOUND = {"error": "not_found", "message": "No such claim."}


class CustomGiftIn(BaseModel):
    recipient_profile_id: int
    title: Title
    url: str | None = None
    price_cents: Annotated[int, Field(ge=0, le=MAX_PRICE_CENTS)] | None = None

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return http_url(v)


class ClaimPatch(BaseModel):
    purchased: bool | None = None
    shipped: bool | None = None
    delivered: bool | None = None


def _is_custom(row) -> bool:
    return row["custom_title"] is not None


def _item_removed(row) -> bool:
    """Not a custom gift, and its item was deleted (soft, or gone altogether)."""
    return not _is_custom(row) and row["item_status"] in (None, "deleted")


def claim_json(row, user_id: int) -> dict:
    """One shopping-list line. `row` is a claim joined with its item (`item_*` columns, NULL for custom gifts) and its
    giver's name; `mine` says whether `user_id` made it or someone in their nuclear family did."""
    custom = _is_custom(row)
    return {
        "id": row["id"],
        "giver_name": row["giver_name"],
        "mine": row["giver_id"] == user_id,
        "title": row["custom_title"] if custom else (row["item_title"] or "Removed item"),
        "url": row["custom_url"] if custom else row["item_url"],
        "image_url": None if custom else row["item_image_url"],
        "price_cents": row["price_cents"],
        "custom": custom,
        "purchased": row["purchased_at"] is not None,
        "shipped": row["shipped_at"] is not None,
        "delivered": row["delivered_at"] is not None,
        "purchased_at": row["purchased_at"],
        "shipped_at": row["shipped_at"],
        "delivered_at": row["delivered_at"],
        "item_removed": _item_removed(row),
        "item_edited": not custom and row["item_edited_at"] is not None and row["item_edited_at"] > row["claimed_at"],
    }


def _claims_query():
    return (
        sa.select(claims, items.c.title.label("item_title"), items.c.url.label("item_url"),
                  items.c.image_url.label("item_image_url"), items.c.status.label("item_status"),
                  items.c.edited_at.label("item_edited_at"), profiles.c.display_name.label("recipient_name"),
                  users.c.display_name.label("giver_name"))
        .select_from(claims.outerjoin(items, items.c.id == claims.c.item_id)
                     .join(profiles, profiles.c.id == claims.c.recipient_profile_id)
                     .join(users, users.c.id == claims.c.giver_id))
    )


def _shared_claims(conn: Connection, user: User, season: int, *where):
    """The open claims of this season shared with the user. Someone else's claim also needs a recipient the user can
    view, so a household member's claim never names a profile the user doesn't share a family with."""
    rows = conn.execute(_claims_query().where(
        shared_claims_clause(conn, user.id, claims.c.giver_id, claims.c.recipient_profile_id),
        claims.c.closed.is_(False), claims.c.season == season, *where,
    ).order_by(sa.func.lower(profiles.c.display_name), profiles.c.id, claims.c.claimed_at, claims.c.id)) \
        .mappings().all()
    viewable: dict[int, bool] = {}

    def ok(row) -> bool:
        pid = row["recipient_profile_id"]
        if row["giver_id"] == user.id:
            return True
        if pid not in viewable:
            viewable[pid] = can_view(conn, user.id, pid)
        return viewable[pid]

    return [r for r in rows if ok(r)]


def _shared_claim(conn: Connection, user: User, claim_id: int, season: int):
    """An open claim of this season shared with the user; one 404 for anyone else's or for none."""
    rows = _shared_claims(conn, user, season, claims.c.id == claim_id)
    if not rows:
        raise HTTPException(404, detail=CLAIM_NOT_FOUND)
    return rows[0]


@router.get("/shopping-list")
def shopping_list(request: Request, user: User = Depends(current_user)) -> dict:
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.connect() as conn:
        rows = _shared_claims(conn, user, season)
    groups: dict[int, dict] = {}
    for row in rows:
        group = groups.setdefault(row["recipient_profile_id"], {
            "recipient": {"profile_id": row["recipient_profile_id"], "name": row["recipient_name"]}, "claims": []})
        group["claims"].append(claim_json(row, user.id))
    return {"season": season, "recipients": list(groups.values()),
            "total_cents": sum(r["price_cents"] or 0 for r in rows)}


@router.post("/shopping-list", status_code=201)
def add_custom_gift(body: CustomGiftIn, request: Request, user: User = Depends(current_user)) -> dict:
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        require_view(conn, user.id, body.recipient_profile_id)
        if own_person_profile(conn, user, body.recipient_profile_id):
            raise HTTPException(409, detail=OWN_LIST)
        claim_id = conn.execute(claims.insert().values(
            recipient_profile_id=body.recipient_profile_id, giver_id=user.id, season=season,
            custom_title=body.title, custom_url=body.url, price_cents=body.price_cents, claimed_at=now_iso())
        ).inserted_primary_key[0]
        return claim_json(_shared_claim(conn, user, claim_id, season), user.id)


def cascade(current: dict[str, bool], changes: dict[str, bool]) -> dict[str, bool]:
    """Apply checkbox changes: ticking a stage ticks the earlier ones, unticking one unticks the later ones. A request
    that contradicts itself (e.g. purchased off, delivered on) is a ValueError."""
    state = dict(current)
    for stage, value in changes.items():
        i = STAGES.index(stage)
        for other in STAGES[: i + 1] if value else STAGES[i:]:
            state[other] = value
    if any(state[stage] != value for stage, value in changes.items()):
        raise ValueError("contradictory stages")
    return state


@router.patch("/claims/{claim_id}")
def update_claim(claim_id: int, body: ClaimPatch, request: Request, user: User = Depends(current_user)) -> dict:
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        row = _shared_claim(conn, user, claim_id, season)
        current = {stage: row[f"{stage}_at"] is not None for stage in STAGES}
        try:
            state = cascade(current, changes)
        except ValueError:
            raise HTTPException(422, detail={"error": "invalid",
                                             "message": "Those stages contradict each other."}) from None
        now = now_iso()
        values = {f"{s}_at": (row[f"{s}_at"] or now) if state[s] else None for s in STAGES}
        conn.execute(claims.update().where(claims.c.id == claim_id).values(**values))
        return claim_json(_shared_claim(conn, user, claim_id, season), user.id)


@router.delete("/claims/{claim_id}")
def delete_claim(claim_id: int, request: Request, user: User = Depends(current_user)) -> dict:
    """A shared custom gift, a claim whose item was removed, or an unpurchased claim (§7)."""
    season = current_season(settings=request.app.state.settings)
    with request.app.state.engine.begin() as conn:
        row = _shared_claim(conn, user, claim_id, season)
        if row["purchased_at"] is not None and not _is_custom(row) and not _item_removed(row):
            raise HTTPException(409, detail=PURCHASED)
        conn.execute(claims.delete().where(claims.c.id == claim_id))
    return {"deleted": claim_id}
