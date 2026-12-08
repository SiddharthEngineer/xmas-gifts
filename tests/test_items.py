from datetime import date

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import claims, families, items, memberships, users
from app.seasons import current_season

API = "/wishlists/api"
SEASON = 2026


@pytest.fixture
def app(make_app):
    return make_app(today="2026-12-01")


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


def sign_in(client, headers, email) -> dict:
    return client.get(f"{API}/me", headers=headers(email)).json()


def user_id(app, email) -> int:
    with app.state.engine.connect() as conn:
        return conn.execute(sa.select(users.c.id).where(users.c.email == email)).scalar_one()


def share_family(app, *emails) -> None:
    with app.state.engine.begin() as conn:
        fam = conn.execute(families.insert().values(name="Smiths", slug="smiths", invite_token="tok")) \
            .inserted_primary_key[0]
        for email in emails:
            conn.execute(memberships.insert().values(
                family_id=fam, email=email, user_id=sa.select(users.c.id).where(users.c.email == email)
                .scalar_subquery(), source="admin"))


def claim(app, item_id, recipient, giver_email, closed=False) -> None:
    with app.state.engine.begin() as conn:
        conn.execute(claims.insert().values(item_id=item_id, recipient_profile_id=recipient,
                                            giver_id=user_id(app, giver_email), season=SEASON, closed=closed))


def add(client, headers, profile_id, email="ann@example.com", **body) -> dict:
    r = client.post(f"{API}/profiles/{profile_id}/items", json={"title": "Thing", **body}, headers=headers(email))
    assert r.status_code == 201, r.text
    return r.json()


def keys(value) -> set[str]:
    """Every dict key anywhere in a JSON value."""
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


def test_current_season():
    assert current_season(date(2026, 12, 1)) == 2026
    assert current_season(date(2027, 1, 10)) == 2026
    assert current_season(date(2027, 1, 14)) == 2026
    assert current_season(date(2027, 1, 15)) == 2027
    assert current_season(settings=Settings(today="2027-01-10")) == 2026
    assert current_season(settings=Settings(today="2027-01-15")) == 2027


@pytest.fixture
def world(app, client, headers):
    """Ann (owner) with a kid Tim; Bob and Cat share a family with Ann; Zed is a stranger."""
    for email in ("ann@example.com", "bob@example.com", "cat@example.com", "zed@example.com"):
        sign_in(client, headers, email)
    share_family(app, "ann@example.com", "bob@example.com", "cat@example.com")
    ann = sign_in(client, headers, "ann@example.com")["profile"]["id"]
    tim = client.post(f"{API}/profiles", json={"name": "Tim"}, headers=headers("ann@example.com", admin=True)).json()[
        "profile"]["id"]
    return {"ann": ann, "tim": tim}


def test_create_edit_delete(app, client, headers, world):
    ann = headers("ann@example.com")
    a = add(client, headers, world["ann"], title=" Lego ", description="Big", url="https://shop.example.com/lego",
            price_cents=4999, currency="eur", image_url="http://img.example.com/l.png", quantity=2, most_wanted=True)
    assert a == {"id": a["id"], "title": "Lego", "description": "Big", "url": "https://shop.example.com/lego",
                 "price_cents": 4999, "currency": "EUR", "image_url": "http://img.example.com/l.png", "quantity": 2,
                 "most_wanted": True, "position": 1, "edited_at": None}
    b = add(client, headers, world["ann"])
    assert b["position"] == 2 and b["quantity"] == 1 and b["url"] is None and b["most_wanted"] is False
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(items.c.season).where(items.c.id == b["id"])).scalar() == SEASON

    # A save that changes nothing doesn't count as an edit (givers would see "item edited").
    assert client.patch(f"{API}/items/{b['id']}", json={}, headers=ann).json()["edited_at"] is None
    assert client.patch(f"{API}/items/{b['id']}", json={"title": "Thing", "most_wanted": False},
                        headers=ann).json()["edited_at"] is None
    r = client.patch(f"{API}/items/{b['id']}", json={"title": "Book", "price_cents": None}, headers=ann)
    assert r.status_code == 200
    assert r.json()["title"] == "Book" and r.json()["edited_at"] is not None and r.json()["position"] == 2

    # Deleting never looks at claims, and keeps the row.
    claim(app, b["id"], world["ann"], "bob@example.com")
    assert client.delete(f"{API}/items/{b['id']}", headers=ann).json() == {"deleted": b["id"]}
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(items.c.status).where(items.c.id == b["id"])).scalar() == "deleted"
    listed = client.get(f"{API}/profiles/{world['ann']}", headers=headers("bob@example.com")).json()["items"]
    assert [i["id"] for i in listed] == [a["id"]]
    assert client.patch(f"{API}/items/{b['id']}", json={"title": "X"}, headers=ann).status_code == 404
    assert client.delete(f"{API}/items/{b['id']}", headers=ann).status_code == 404
    # New items go after the remaining active ones.
    assert add(client, headers, world["ann"])["position"] == 2


@pytest.mark.parametrize("body", [
    {"title": ""}, {"title": "x" * 121}, {"description": "x" * 2001}, {"url": "ftp://example.com"},
    {"url": "https://example.com/" + "x" * 2000}, {"url": "example.com"}, {"price_cents": -1}, {"quantity": 0},
    {"quantity": 100}, {"price_cents": 100_000_001}, {"currency": "EURO"}, {"image_url": "data:image/png;base64,AAAA"},
])
def test_validation_errors(client, headers, world, body):
    r = client.post(f"{API}/profiles/{world['ann']}/items", json={"title": "T", **body},
                    headers=headers("ann@example.com"))
    assert r.status_code == 422 and r.json()["error"] == "invalid"


def test_patch_rejects_null_required_fields(client, headers, world):
    item = add(client, headers, world["ann"])
    for field in ("title", "quantity", "most_wanted"):
        r = client.patch(f"{API}/items/{item['id']}", json={field: None}, headers=headers("ann@example.com"))
        assert r.status_code == 422, field
    r = client.patch(f"{API}/items/{item['id']}", json={"quantity": 100}, headers=headers("ann@example.com"))
    assert r.status_code == 422


def test_reorder(client, headers, world):
    ann = headers("ann@example.com")
    ids = [add(client, headers, world["ann"], title=t)["id"] for t in "ABC"]
    gone = add(client, headers, world["ann"], title="D")["id"]
    client.delete(f"{API}/items/{gone}", headers=ann)
    url = f"{API}/profiles/{world['ann']}/items/order"
    r = client.put(url, json={"ids": [ids[2], ids[0], ids[1]]}, headers=ann)
    assert r.status_code == 200
    assert [(i["title"], i["position"]) for i in r.json()["items"]] == [("C", 1), ("A", 2), ("B", 3)]
    for bad in ([ids[0], ids[1]], [*ids, gone], [ids[0], ids[0], ids[1]], [*ids, 9999]):
        r = client.put(url, json={"ids": bad}, headers=ann)
        assert r.status_code == 409 and r.json()["error"] == "stale_order", bad
    owner = client.get(f"{API}/profiles/{world['ann']}?view=owner", headers=ann).json()["items"]
    assert [i["title"] for i in owner] == ["C", "A", "B"]


def test_stranger_and_viewer_get_404_on_item_routes(client, headers, world):
    item = add(client, headers, world["ann"])
    kid_item = add(client, headers, world["tim"])
    for email in ("zed@example.com", "bob@example.com"):
        h = headers(email)
        for pid, iid in ((world["ann"], item["id"]), (world["tim"], kid_item["id"])):
            assert client.post(f"{API}/profiles/{pid}/items", json={"title": "X"}, headers=h).status_code == 404
            assert client.patch(f"{API}/items/{iid}", json={"title": "X"}, headers=h).status_code == 404
            assert client.delete(f"{API}/items/{iid}", headers=h).status_code == 404
            assert client.put(f"{API}/profiles/{pid}/items/order", json={"ids": [iid]},
                              headers=h).status_code == 404
    assert client.get(f"{API}/profiles/{world['ann']}", headers=headers("zed@example.com")).status_code == 404
    # An existing item and a missing one look the same to a stranger.
    zed = headers("zed@example.com")
    assert client.patch(f"{API}/items/{item['id']}", json={"title": "X"}, headers=zed).json() \
        == client.patch(f"{API}/items/9999", json={"title": "X"}, headers=zed).json()


def test_only_active_items_of_the_current_season_are_listed(app, client, headers, world):
    live = add(client, headers, world["ann"])
    with app.state.engine.begin() as conn:
        for status, season in (("pending_review", SEASON), ("deleted", SEASON), ("active", SEASON - 1)):
            conn.execute(items.insert().values(profile_id=world["ann"], season=season, title=status, position=5,
                                               status=status))
        hidden = conn.execute(sa.select(items.c.id).where(items.c.id != live["id"])).scalars().all()
    for email, view in (("ann@example.com", "owner"), ("bob@example.com", "giver")):
        listed = client.get(f"{API}/profiles/{world['ann']}?view={view}", headers=headers(email)).json()["items"]
        assert [i["id"] for i in listed] == [live["id"]]
    # Unlisted items can't be edited or deleted either (pending ones go through the season review).
    for item_id in hidden:
        assert client.patch(f"{API}/items/{item_id}", json={"title": "X"},
                            headers=headers("ann@example.com")).status_code == 404
        assert client.delete(f"{API}/items/{item_id}", headers=headers("ann@example.com")).status_code == 404


def test_owner_view_has_no_claim_information(app, client, headers, world):
    ann = headers("ann@example.com")
    ids = [add(client, headers, world["ann"], title=t)["id"] for t in "ABC"]
    claim(app, ids[0], world["ann"], "bob@example.com")
    claim(app, ids[2], world["ann"], "cat@example.com", closed=True)

    for url in (f"{API}/profiles/{world['ann']}", f"{API}/profiles/{world['ann']}?view=owner",
                f"{API}/profiles/{world['ann']}?view=giver"):
        r = client.get(url, headers=ann)
        assert r.status_code == 200
        body = r.json()
        assert not [k for k in keys(body) if "claim" in k.lower()], url
        assert "bob" not in r.text and "cat@" not in r.text
        # Position order only: the claimed item is not moved.
        assert [i["id"] for i in body["items"]] == ids
    # Item writes answer with the owner view too.
    for r in (client.patch(f"{API}/items/{ids[0]}", json={"title": "A2"}, headers=ann),
              client.put(f"{API}/profiles/{world['ann']}/items/order", json={"ids": ids}, headers=ann),
              client.post(f"{API}/profiles/{world['ann']}/items", json={"title": "D"}, headers=ann)):
        assert not [k for k in keys(r.json()) if "claim" in k.lower()]


def test_giver_view_shows_claimed_flags_without_identity(app, client, headers, world):
    ids = [add(client, headers, world["ann"], title=t)["id"] for t in "ABCD"]
    claim(app, ids[0], world["ann"], "bob@example.com")
    claim(app, ids[1], world["ann"], "cat@example.com")
    claim(app, ids[3], world["ann"], "cat@example.com", closed=True)  # closed claims don't count

    r = client.get(f"{API}/profiles/{world['ann']}", headers=headers("bob@example.com"))
    body = r.json()
    assert body["can_edit"] is False
    assert [(i["title"], i["claimed"], i["claimed_by_me"]) for i in body["items"]] == [
        ("C", False, False), ("D", False, False), ("A", True, True), ("B", True, False)]
    assert all(set(i) == {"id", "title", "description", "url", "price_cents", "currency", "image_url", "quantity",
                          "most_wanted", "position", "edited_at", "claimed", "claimed_by_me", "claimed_by"}
               and i["claimed_by"] is None for i in body["items"])
    assert "cat" not in r.text and "giver" not in r.text


def test_kid_manager_gets_giver_view_by_default_and_owner_view_on_request(app, client, headers, world):
    ann = headers("ann@example.com")
    ids = [add(client, headers, world["tim"], title=t)["id"] for t in "AB"]
    claim(app, ids[0], world["tim"], "bob@example.com")

    giver = client.get(f"{API}/profiles/{world['tim']}", headers=ann).json()
    assert giver["can_edit"] is True
    assert [(i["title"], i["claimed"], i["claimed_by_me"]) for i in giver["items"]] == [
        ("B", False, False), ("A", True, False)]

    owner = client.get(f"{API}/profiles/{world['tim']}?view=owner", headers=ann).json()
    assert not [k for k in keys(owner) if "claim" in k.lower()]
    assert [i["title"] for i in owner["items"]] == ["A", "B"]


def test_me_counts_own_ideas_this_season(client, headers):
    me = client.get(f"{API}/me", headers=headers("ann@example.com")).json()
    assert me["profile"]["ideas"] == 0
    add(client, headers, me["profile"]["id"])
    add(client, headers, me["profile"]["id"])
    assert client.get(f"{API}/me", headers=headers("ann@example.com")).json()["profile"]["ideas"] == 2
