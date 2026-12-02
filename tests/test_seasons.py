"""Seasons, lazy rollover and the keep/remove review (design.md §8)."""

import dataclasses
from datetime import date

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app.db import claims, items, profiles
from app.seasons import current_season
from tests.test_claims import ANN, BOB, add_item, claim, family_of, make_kid, sign_in

API = "/wishlists/api"


@pytest.mark.parametrize("today, season", [
    (date(2026, 12, 1), 2026),
    (date(2027, 1, 10), 2026),
    (date(2027, 1, 14), 2026),
    (date(2027, 1, 15), 2027),
])
def test_current_season(today, season):
    assert current_season(today) == season


@pytest.fixture
def app(make_app):
    return make_app(today="2026-12-01")


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


def next_season(app):
    app.state.settings = dataclasses.replace(app.state.settings, today="2027-01-20")


@pytest.fixture
def last_year(client, headers, app):
    """Ann's 2026 list (A, B claimed by Bob, C) and a deleted item; then the clock moves to 2027.
    Returns (ann_profile, [a, b, c], claim_id)."""
    ann = sign_in(client, headers, ANN)
    sign_in(client, headers, BOB)
    family_of(app, ANN, BOB)
    ids = [add_item(client, headers, ann, title=t) for t in "ABC"]
    gone = add_item(client, headers, ann, title="Gone")
    assert client.delete(f"{API}/items/{gone}", headers=headers(ANN)).status_code == 200
    r = claim(client, headers, ids[1])
    assert r.status_code == 201, r.text
    next_season(app)
    return ann, ids, r.json()["claim_id"]


def statuses(app, ids) -> list[str]:
    with app.state.engine.connect() as conn:
        rows = dict(conn.execute(sa.select(items.c.id, items.c.status).where(items.c.id.in_(ids))).all())
    return [rows[i] for i in ids]


def owner_view(client, headers, profile_id, email=ANN) -> dict:
    r = client.get(f"{API}/profiles/{profile_id}", params={"view": "owner"}, headers=headers(email))
    assert r.status_code == 200, r.text
    return r.json()


def review(client, headers, profile_id, email=ANN, **body):
    return client.post(f"{API}/profiles/{profile_id}/review", json=body, headers=headers(email))


def test_rollover_marks_items_pending_and_closes_claims(client, headers, app, last_year):
    ann, ids, claim_id = last_year
    # Nothing happens until an editor reads the profile: a giver's read changes nothing.
    assert client.get(f"{API}/profiles/{ann}", headers=headers(BOB)).json()["items"] == []
    assert statuses(app, ids) == ["active"] * 3
    assert owner_view(client, headers, ann)["items"] == []
    assert statuses(app, ids) == ["pending_review"] * 3
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(claims.c.closed).where(claims.c.id == claim_id)).scalar() is True
        assert conn.execute(sa.select(profiles.c.reviewed_season).where(profiles.c.id == ann)).scalar() is None
    # The giver's dashboard counts no ideas and their shopping list for the new season is empty.
    person = next(p for p in client.get(f"{API}/dashboard", headers=headers(BOB)).json()["people"]
                  if p["profile_id"] == ann)
    assert (person["ideas"], person["status"]) == (0, "not_started")
    assert client.get(f"{API}/shopping-list", headers=headers(BOB)).json()["recipients"] == []


def test_review_lists_every_pending_item_without_claims(client, headers, last_year):
    ann, ids, _ = last_year
    r = client.get(f"{API}/profiles/{ann}/review", headers=headers(ANN))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["season"] == 2027
    assert [i["id"] for i in body["items"]] == ids  # the claimed B is listed like the others (decision 1)
    assert "claim" not in r.text


def test_review_keep_and_remove(client, headers, app, last_year):
    ann, (a, b, c), _ = last_year
    owner_view(client, headers, ann)
    new = add_item(client, headers, ann, title="New")  # added this season before reviewing
    r = review(client, headers, ann, keep=[c, a], remove=[b])
    assert r.status_code == 200, r.text
    # Kept items go to the end in their old order, whatever order `keep` was sent in.
    assert [i["title"] for i in r.json()["items"]] == ["New", "A", "C"]
    assert statuses(app, [a, b, c, new]) == ["active", "deleted", "active", "active"]
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(items.c.season).where(items.c.id == a)).scalar() == 2027
        assert conn.execute(sa.select(profiles.c.reviewed_season).where(profiles.c.id == ann)).scalar() == 2027
    assert [i["title"] for i in owner_view(client, headers, ann)["items"]] == ["New", "A", "C"]
    assert client.get(f"{API}/profiles/{ann}/review", headers=headers(ANN)).json()["items"] == []
    # Kept items are claimable again in the new season.
    giver = client.get(f"{API}/profiles/{ann}", headers=headers(BOB)).json()["items"]
    assert [(i["title"], i["claimed"]) for i in giver] == [("New", False), ("A", False), ("C", False)]
    assert claim(client, headers, a).status_code == 201


@pytest.mark.parametrize("keep, remove", [
    ("ab", ""),           # c missing
    ("abc", "c"),         # c twice
    ("aab", "c"),         # a twice in keep
    ("abc", "x"),         # an id that isn't pending
])
def test_review_needs_every_pending_id_exactly_once(client, headers, app, last_year, keep, remove):
    ann, (a, b, c), _ = last_year
    owner_view(client, headers, ann)
    other = add_item(client, headers, ann, title="This season")
    names = {"a": a, "b": b, "c": c, "x": other}
    r = review(client, headers, ann, keep=[names[k] for k in keep], remove=[names[k] for k in remove])
    assert r.status_code == 400, r.text
    assert r.json()["error"] == "bad_review"
    assert statuses(app, [a, b, c]) == ["pending_review"] * 3


def test_review_is_for_editors_only(client, headers, last_year):
    ann, (a, b, c), _ = last_year
    assert client.get(f"{API}/profiles/{ann}/review", headers=headers(BOB)).status_code == 404
    assert review(client, headers, ann, email=BOB, keep=[a, b, c]).status_code == 404


def test_givers_never_see_pending_items(client, headers, app, last_year):
    ann, (a, b, c), _ = last_year
    owner_view(client, headers, ann)
    assert client.get(f"{API}/profiles/{ann}", headers=headers(BOB)).json()["items"] == []
    assert claim(client, headers, a).status_code == 404
    assert client.patch(f"{API}/items/{a}", json={"title": "x"}, headers=headers(ANN)).status_code == 404


def test_kid_rolls_over_when_a_manager_edits(client, headers, app):
    sign_in(client, headers, ANN)
    kid = make_kid(client, headers)
    old = add_item(client, headers, kid, title="Lego")
    next_season(app)
    # The manager's giver view (from the dashboard) doesn't roll over; the editor does.
    assert client.get(f"{API}/profiles/{kid}", headers=headers(ANN)).json()["items"] == []
    assert statuses(app, [old]) == ["active"]
    owner_view(client, headers, kid)
    assert statuses(app, [old]) == ["pending_review"]
    assert review(client, headers, kid, keep=[old]).status_code == 200
    assert [i["title"] for i in owner_view(client, headers, kid)["items"]] == ["Lego"]


def test_no_old_items_means_nothing_to_review(client, headers):
    ann = sign_in(client, headers, ANN)
    add_item(client, headers, ann, title="Now")
    r = review(client, headers, ann, keep=[], remove=[])
    assert r.status_code == 200, r.text
    assert [i["title"] for i in r.json()["items"]] == ["Now"]
