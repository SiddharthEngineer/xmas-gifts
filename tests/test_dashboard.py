import pytest

from app.dashboard import status_for
from tests.test_claims import (  # noqa: F401 (fixtures)
    ANN, API, BOB, CAT, SEASON, ZED, add_item, app, claim, client, family_of, make_kid, sign_in, tick,
)


def c(purchased=False, delivered=False) -> dict:
    return {"purchased_at": "t" if purchased else None, "delivered_at": "t" if delivered else None}


@pytest.mark.parametrize("claims, expected", [
    ([], "not_started"),
    ([c()], "claimed"),
    ([c(purchased=True), c()], "claimed"),
    ([c(purchased=True, delivered=True), c()], "claimed"),
    ([c(purchased=True)], "purchased"),
    ([c(purchased=True), c(purchased=True, delivered=True)], "purchased"),
    ([c(purchased=True, delivered=True)], "delivered"),
    ([c(purchased=True, delivered=True), c(purchased=True, delivered=True)], "delivered"),
])
def test_status_for(claims, expected):
    assert status_for(claims) == expected


def dashboard(client, headers, email=BOB) -> dict:
    r = client.get(f"{API}/dashboard", headers=headers(email))
    assert r.status_code == 200, r.text
    return r.json()


def ignore(client, headers, profile_id, ignored=True, email=BOB):
    return client.put(f"{API}/ignores/{profile_id}", json={"ignored": ignored}, headers=headers(email))


@pytest.fixture
def world(app, client, headers):
    """Bob shares Smiths with Ann and Joneses with Ann and Cat; Ann manages kid Tim; Zed is alone."""
    ids = {e: sign_in(client, headers, e) for e in (ANN, BOB, CAT, ZED)}
    family_of(app, ANN, BOB, name="Smiths")
    family_of(app, ANN, BOB, CAT, name="Joneses")
    ids["tim"] = make_kid(client, headers, ANN, name="Tim")
    return ids


def test_rows_dedupe_kids_and_no_own_profile(client, headers, world):
    add_item(client, headers, world[ANN])
    add_item(client, headers, world[ANN])
    add_item(client, headers, world["tim"])
    body = dashboard(client, headers)
    assert body["season"] == SEASON
    assert body["people"] == [
        {"profile_id": world[ANN], "name": "Ann", "avatar_url": None, "kind": "person",
         "families": ["Joneses", "Smiths"], "ideas": 2, "status": "not_started", "ignored": False},
        {"profile_id": world[CAT], "name": "Cat", "avatar_url": None, "kind": "person", "families": ["Joneses"],
         "ideas": 0, "status": "not_started", "ignored": False},
        {"profile_id": world["tim"], "name": "Tim", "avatar_url": None, "kind": "kid",
         "families": ["Joneses", "Smiths"], "ideas": 1, "status": "not_started", "ignored": False},
    ]
    assert (body["done"], body["total"]) == (0, 3)
    assert world[BOB] not in [p["profile_id"] for p in body["people"]]
    assert dashboard(client, headers, ZED) == {"season": SEASON, "people": [], "done": 0, "total": 0}


def test_status_follows_my_own_claims(client, headers, world):
    first = add_item(client, headers, world[ANN])
    second = add_item(client, headers, world[ANN])
    status = lambda email=BOB: {p["profile_id"]: p["status"] for p in dashboard(client, headers, email)["people"]}  # noqa: E731
    one = claim(client, headers, first).json()["claim_id"]
    assert status()[world[ANN]] == "claimed"
    tick(client, headers, one, delivered=True)
    assert status()[world[ANN]] == "delivered"
    assert dashboard(client, headers)["done"] == 1
    two = claim(client, headers, second).json()["claim_id"]
    assert status()[world[ANN]] == "claimed"
    tick(client, headers, two, shipped=True)
    assert status()[world[ANN]] == "purchased"
    # Cat's view of Ann knows nothing of Bob's claims.
    assert status(CAT)[world[ANN]] == "not_started"


def test_ignore_sorts_last_and_leaves_the_counts(client, headers, world):
    item = add_item(client, headers, world[CAT], email=CAT)
    claim_id = claim(client, headers, item).json()["claim_id"]
    tick(client, headers, claim_id, delivered=True)
    assert (dashboard(client, headers)["done"], dashboard(client, headers)["total"]) == (1, 3)
    for profile_id in (world[ANN], world[CAT]):
        r = ignore(client, headers, profile_id)
        assert r.status_code == 200 and r.json() == {"ignored": True}
    assert ignore(client, headers, world[ANN]).status_code == 200  # idempotent
    body = dashboard(client, headers)
    assert [(p["name"], p["ignored"]) for p in body["people"]] == [("Tim", False), ("Ann", True), ("Cat", True)]
    assert (body["done"], body["total"]) == (0, 1)
    # Ignores are per giver.
    assert not any(p["ignored"] for p in dashboard(client, headers, CAT)["people"])
    assert ignore(client, headers, world[CAT], ignored=False).json() == {"ignored": False}
    body = dashboard(client, headers)
    assert [p["name"] for p in body["people"]] == ["Cat", "Tim", "Ann"]
    assert (body["done"], body["total"]) == (1, 2)


def test_ignore_needs_view(client, headers, world):
    assert ignore(client, headers, world[ZED]).status_code == 404
    assert ignore(client, headers, 9999).status_code == 404
    r = client.put(f"{API}/ignores/{world[ANN]}", json={"ignored": True}, headers={"Origin": "http://testserver"})
    assert r.status_code == 401
