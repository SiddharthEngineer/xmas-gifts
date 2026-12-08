from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlalchemy as sa
from fastapi import Request
from fastapi.testclient import TestClient

from app import auth
from app import claims as claims_api
from app.claims import cascade
from app.db import claims, families, items, memberships, users

API = "/wishlists/api"
SEASON = 2026
ANN, BOB, CAT, ZED = "ann@example.com", "bob@example.com", "cat@example.com", "zed@example.com"


@pytest.fixture
def app(make_app):
    return make_app(today="2026-12-01")


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


def sign_in(client, headers, email, name=None) -> int:
    """Sign in and return the user's person profile id."""
    return client.get(f"{API}/me", headers=headers(email, name=name or email.split("@")[0].title())) \
        .json()["profile"]["id"]


def family_of(app, *emails, name="Smiths") -> int:
    """A family whose members are these (already signed-in) users."""
    with app.state.engine.begin() as conn:
        fam = conn.execute(families.insert().values(
            name=name, slug=name.lower(), invite_token=f"tok-{name}")).inserted_primary_key[0]
        for email in emails:
            uid = conn.execute(sa.select(users.c.id).where(users.c.email == email)).scalar_one()
            conn.execute(memberships.insert().values(family_id=fam, email=email, user_id=uid, source="admin"))
    return fam


def add_item(client, headers, profile_id, email=ANN, **body) -> int:
    r = client.post(f"{API}/profiles/{profile_id}/items", json={"title": "Thing", **body}, headers=headers(email))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def make_kid(client, headers, email=ANN, name="Tim") -> int:
    r = client.post(f"{API}/profiles", json={"name": name}, headers=headers(email, admin=True))
    assert r.status_code == 201, r.text
    return r.json()["profile"]["id"]


def claim(client, headers, item_id, email=BOB):
    return client.post(f"{API}/items/{item_id}/claim", headers=headers(email))


def tick(client, headers, claim_id, email=BOB, **stages):
    return client.patch(f"{API}/claims/{claim_id}", json=stages, headers=headers(email))


def shopping(client, headers, email=BOB) -> dict:
    r = client.get(f"{API}/shopping-list", headers=headers(email))
    assert r.status_code == 200, r.text
    return r.json()


def lines(client, headers, email=BOB) -> list[dict]:
    return [c for group in shopping(client, headers, email)["recipients"] for c in group["claims"]]


@pytest.fixture
def ann_and_bob(client, headers, app):
    """Ann (with one $5 item) and Bob share a family; Cat signs in but shares nothing. Returns (ann_profile, item)."""
    ann = sign_in(client, headers, ANN)
    sign_in(client, headers, BOB)
    sign_in(client, headers, CAT)
    family_of(app, ANN, BOB)
    return ann, add_item(client, headers, ann, price_cents=500)


def test_claim_shows_in_the_giver_view(client, headers, ann_and_bob, app):
    ann, item = ann_and_bob
    r = claim(client, headers, item)
    assert r.status_code == 201, r.text
    assert r.json()["item"]["claimed_by_me"] is True
    with app.state.engine.connect() as conn:
        row = conn.execute(sa.select(claims)).mappings().one()
    assert (row["item_id"], row["recipient_profile_id"], row["season"], row["price_cents"]) == (item, ann, SEASON, 500)
    listed = client.get(f"{API}/profiles/{ann}", headers=headers(BOB)).json()["items"]
    assert [(i["claimed"], i["claimed_by_me"]) for i in listed] == [(True, True)]


def test_double_claim_is_409(client, headers, ann_and_bob, app):
    _, item = ann_and_bob
    sign_in(client, headers, ZED)
    family_of(app, ANN, ZED, name="Zeds")
    assert claim(client, headers, item).status_code == 201
    for email in (BOB, ZED):
        r = claim(client, headers, item, email)
        assert (r.status_code, r.json()["error"]) == (409, "already_claimed")
    # Zed sees it taken, but not by whom.
    listed = client.get(f"{API}/profiles/{ann_and_bob[0]}", headers=headers(ZED)).json()["items"]
    assert [(i["claimed"], i["claimed_by_me"]) for i in listed] == [(True, False)]


def test_racing_claim_hits_the_unique_index(client, headers, ann_and_bob, monkeypatch):
    """If two requests both pass the open-claim check, the partial unique index still refuses the second."""
    _, item = ann_and_bob
    assert claim(client, headers, item).status_code == 201
    monkeypatch.setattr(claims_api, "_open_claim", lambda conn, item_id: None)
    r = claim(client, headers, item)
    assert (r.status_code, r.json()["error"]) == (409, "already_claimed")
    assert len(lines(client, headers)) == 1


class _Req:
    """Just enough of a Request for optional_user."""

    def __init__(self, app, headers):
        self.app, self.headers = app, headers
        self.state = type("State", (), {})()


def test_simultaneous_claims_give_one_201_and_409s(client, headers, ann_and_bob, app):
    _, item = ann_and_bob
    givers = [f"g{n}@example.com" for n in range(6)]
    for email in givers:
        sign_in(client, headers, email)
    family_of(app, ANN, *givers, name="Crowd")
    # Resolve the givers up front: this test is about the claim transaction, not the sign-in upsert.
    signed_in = {email: auth.optional_user(_Req(app, headers(email))) for email in givers}

    def known_user(request: Request):
        return signed_in[request.headers["X-Auth-Request-Email"]]

    app.dependency_overrides[auth.optional_user] = known_user
    with ThreadPoolExecutor(len(givers)) as pool:
        results = list(pool.map(lambda email: claim(client, headers, item, email), givers))
    assert sorted(r.status_code for r in results) == [201] + [409] * (len(givers) - 1)
    assert {r.json()["error"] for r in results if r.status_code == 409} == {"already_claimed"}


def test_own_list_is_409(client, headers, ann_and_bob):
    _, item = ann_and_bob
    r = claim(client, headers, item, ANN)
    assert (r.status_code, r.json()["error"]) == (409, "own_list")


def test_kid_manager_may_claim_on_the_kid(client, headers, ann_and_bob):
    kid = make_kid(client, headers)
    item = add_item(client, headers, kid)
    assert claim(client, headers, item, ANN).status_code == 201
    assert claim(client, headers, item, BOB).status_code == 409


def test_claim_404s(client, headers, ann_and_bob, app):
    ann, item = ann_and_bob
    # Strangers, unknown ids, deleted items and items of another season all look the same.
    assert claim(client, headers, item, CAT).status_code == 404
    assert claim(client, headers, 9999).status_code == 404
    with app.state.engine.begin() as conn:
        old = conn.execute(items.insert().values(profile_id=ann, season=SEASON - 1, title="Old", position=9,
                                                 status="active")).inserted_primary_key[0]
    assert claim(client, headers, old).status_code == 404
    gone = add_item(client, headers, ann)
    client.delete(f"{API}/items/{gone}", headers=headers(ANN))
    assert claim(client, headers, gone).status_code == 404


def test_unclaim(client, headers, ann_and_bob):
    _, item = ann_and_bob
    assert client.delete(f"{API}/items/{item}/claim", headers=headers(BOB)).status_code == 404
    claim(client, headers, item)
    assert client.delete(f"{API}/items/{item}/claim", headers=headers(ANN)).status_code == 404
    r = client.delete(f"{API}/items/{item}/claim", headers=headers(BOB))
    assert r.status_code == 200 and r.json()["item"]["claimed"] is False
    assert lines(client, headers) == []
    assert claim(client, headers, item).status_code == 201


def test_unclaim_after_purchase_is_409(client, headers, ann_and_bob):
    _, item = ann_and_bob
    claim_id = claim(client, headers, item).json()["claim_id"]
    tick(client, headers, claim_id, purchased=True)
    r = client.delete(f"{API}/items/{item}/claim", headers=headers(BOB))
    assert (r.status_code, r.json()["error"]) == (409, "purchased")
    r = client.delete(f"{API}/claims/{claim_id}", headers=headers(BOB))
    assert (r.status_code, r.json()["error"]) == (409, "purchased")


@pytest.mark.parametrize("current, changes, expected", [
    ((0, 0, 0), {"delivered": True}, (1, 1, 1)),
    ((0, 0, 0), {"shipped": True}, (1, 1, 0)),
    ((1, 1, 1), {"purchased": False}, (0, 0, 0)),
    ((1, 1, 1), {"shipped": False}, (1, 0, 0)),
    ((1, 1, 1), {"delivered": False}, (1, 1, 0)),
    ((1, 0, 0), {"purchased": True}, (1, 0, 0)),
    ((0, 0, 0), {"purchased": True, "shipped": True}, (1, 1, 0)),
    ((1, 1, 0), {}, (1, 1, 0)),
])
def test_cascade(current, changes, expected):
    names = ("purchased", "shipped", "delivered")
    state = cascade(dict(zip(names, map(bool, current))), changes)
    assert tuple(state[n] for n in names) == tuple(map(bool, expected))


def test_cascade_refuses_contradictions():
    with pytest.raises(ValueError):
        cascade({"purchased": False, "shipped": False, "delivered": False}, {"purchased": False, "delivered": True})


def test_patch_cascades_both_ways(client, headers, ann_and_bob):
    _, item = ann_and_bob
    claim_id = claim(client, headers, item).json()["claim_id"]
    r = tick(client, headers, claim_id, delivered=True)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["purchased"], body["shipped"], body["delivered"]) == (True, True, True)
    assert body["purchased_at"] and body["delivered_at"]
    body = tick(client, headers, claim_id, shipped=False).json()
    assert (body["purchased"], body["shipped"], body["delivered"]) == (True, False, False)
    assert body["shipped_at"] is None and body["delivered_at"] is None
    body = tick(client, headers, claim_id, purchased=False).json()
    assert (body["purchased"], body["shipped"], body["delivered"]) == (False, False, False)
    r = tick(client, headers, claim_id, purchased=False, delivered=True)
    assert (r.status_code, r.json()["error"]) == (422, "invalid")


def test_others_claims_are_404(client, headers, ann_and_bob):
    _, item = ann_and_bob
    claim_id = claim(client, headers, item).json()["claim_id"]
    for email in (ANN, CAT):
        assert tick(client, headers, claim_id, email, purchased=True).status_code == 404
        assert client.delete(f"{API}/claims/{claim_id}", headers=headers(email)).status_code == 404
        assert lines(client, headers, email) == []
    assert tick(client, headers, 9999, purchased=True).status_code == 404


def test_shopping_list_groups_and_totals(client, headers, ann_and_bob):
    ann, item = ann_and_bob
    kid = make_kid(client, headers, name="Abe")
    kid_item = add_item(client, headers, kid, title="Kite", url="https://shop.example.com/kite", price_cents=250,
                        image_url="https://shop.example.com/kite.png")
    claim(client, headers, item)
    claim(client, headers, kid_item)
    r = client.post(f"{API}/shopping-list", json={"recipient_profile_id": ann, "title": "Socks", "price_cents": 100,
                                                  "url": "https://socks.example.com"}, headers=headers(BOB))
    assert r.status_code == 201, r.text
    assert r.json()["custom"] is True
    body = shopping(client, headers)
    assert body["total_cents"] == 850
    assert [(g["recipient"]["profile_id"], g["recipient"]["name"]) for g in body["recipients"]] == \
        [(kid, "Abe"), (ann, "Ann")]
    kite = body["recipients"][0]["claims"][0]
    assert kite == {"id": kite["id"], "giver_name": "Test", "mine": True, "title": "Kite", "url": "https://shop.example.com/kite",
                    "image_url": "https://shop.example.com/kite.png", "price_cents": 250, "custom": False,
                    "purchased": False, "shipped": False, "delivered": False, "purchased_at": None,
                    "shipped_at": None, "delivered_at": None, "item_removed": False, "item_edited": False}
    assert [(c["title"], c["custom"], c["url"]) for c in body["recipients"][1]["claims"]] == \
        [("Thing", False, None), ("Socks", True, "https://socks.example.com")]


def test_custom_gift_rules(client, headers, ann_and_bob):
    ann, _ = ann_and_bob
    bob = sign_in(client, headers, BOB)
    cat = sign_in(client, headers, CAT)
    gift = {"title": "Socks"}
    assert client.post(f"{API}/shopping-list", json={**gift, "recipient_profile_id": cat},
                       headers=headers(BOB)).status_code == 404
    r = client.post(f"{API}/shopping-list", json={**gift, "recipient_profile_id": bob}, headers=headers(BOB))
    assert (r.status_code, r.json()["error"]) == (409, "own_list")
    assert client.post(f"{API}/shopping-list", json={"recipient_profile_id": ann, "title": " "},
                       headers=headers(BOB)).status_code == 422
    claim_id = client.post(f"{API}/shopping-list", json={**gift, "recipient_profile_id": ann},
                           headers=headers(BOB)).json()["id"]
    tick(client, headers, claim_id, delivered=True)
    # A custom gift can always be dropped, even once bought.
    assert client.delete(f"{API}/claims/{claim_id}", headers=headers(BOB)).status_code == 200
    assert lines(client, headers) == []


def test_deleted_item_flags_and_can_be_dropped(client, headers, ann_and_bob):
    _, item = ann_and_bob
    claim_id = claim(client, headers, item).json()["claim_id"]
    tick(client, headers, claim_id, purchased=True)
    assert client.delete(f"{API}/items/{item}", headers=headers(ANN)).status_code == 200
    [line] = lines(client, headers)
    assert (line["title"], line["item_removed"], line["purchased"]) == ("Thing", True, True)
    assert client.delete(f"{API}/claims/{claim_id}", headers=headers(BOB)).status_code == 200
    assert lines(client, headers) == []


def test_unpurchased_claim_can_be_dropped(client, headers, ann_and_bob):
    _, item = ann_and_bob
    claim_id = claim(client, headers, item).json()["claim_id"]
    assert client.delete(f"{API}/claims/{claim_id}", headers=headers(BOB)).status_code == 200
    assert lines(client, headers) == []


def test_edited_item_flag(client, headers, ann_and_bob, app):
    _, item = ann_and_bob
    claim_id = claim(client, headers, item).json()["claim_id"]
    assert lines(client, headers)[0]["item_edited"] is False
    # Timestamps are to the second, so move the claim back rather than sleeping.
    with app.state.engine.begin() as conn:
        conn.execute(claims.update().where(claims.c.id == claim_id).values(claimed_at="2026-11-30T00:00:00+00:00"))
    client.patch(f"{API}/items/{item}", json={"title": "Better thing"}, headers=headers(ANN))
    [line] = lines(client, headers)
    assert (line["title"], line["item_edited"], line["price_cents"]) == ("Better thing", True, 500)


def test_closed_and_old_claims_are_not_listed(client, headers, ann_and_bob, app):
    ann, item = ann_and_bob
    claim_id = claim(client, headers, item).json()["claim_id"]
    with app.state.engine.begin() as conn:
        conn.execute(claims.update().where(claims.c.id == claim_id).values(closed=True))
        conn.execute(claims.insert().values(recipient_profile_id=ann, giver_id=sa.select(users.c.id).where(
            users.c.email == BOB).scalar_subquery(), season=SEASON - 1, custom_title="Last year"))
    assert lines(client, headers) == []
    assert tick(client, headers, claim_id, purchased=True).status_code == 404
    # A closed claim no longer holds the item.
    assert claim(client, headers, item).status_code == 201
