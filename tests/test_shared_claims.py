"""Shared claims within a nuclear family (plan wishlists-14): who sees, ticks and unclaims a household's claims."""

import pytest

from tests.test_claims import (  # noqa: F401 (fixtures)
    API, app, claim, client, family_of, make_kid, sign_in,
)
from tests.test_claims import add_item as _add_item
from tests.test_nuclear import household
from tests.test_spoilers import keys

A, B, C, D = "ana@example.com", "ben@example.com", "cy@example.com", "dee@example.com"
NAMES = {A: "Ana", B: "Ben", C: "Cy", D: "Dee"}


@pytest.fixture
def headers(headers):
    """Every request carries the person's own name (sign-in headers refresh the display name)."""
    return lambda email, **kw: headers(email, **{"name": NAMES.get(email, "Test"), **kw})


@pytest.fixture
def people(app, client, headers):
    """A, B and D share a nuclear family with kid Kip (made by A); C is outside it. Everyone shares one family."""
    ids = {e: sign_in(client, headers, e) for e in (A, B, C, D)}
    kid = make_kid(client, headers, A, name="Kip")
    family_of(app, A, B, C, D)
    household(app, A, B, D, kids=[kid])
    return {"a": ids[A], "b": ids[B], "c": ids[C], "d": ids[D], "kid": kid}


def add_item(client, headers, profile_id, email, title="Thing") -> int:
    return _add_item(client, headers, profile_id, email, title=title)


def giver_json(client, headers, profile_id, email) -> dict:
    r = client.get(f"{API}/profiles/{profile_id}", headers=headers(email))
    assert r.status_code == 200, r.text
    return r.json()


def giver_view(client, headers, profile_id, email) -> dict[int, dict]:
    return {i["id"]: i for i in giver_json(client, headers, profile_id, email)["items"]}


def owner_view(client, headers, profile_id, email) -> dict:
    r = client.get(f"{API}/profiles/{profile_id}?view=owner", headers=headers(email))
    assert r.status_code == 200, r.text
    return r.json()


def claim_ok(client, headers, item_id, email) -> int:
    r = claim(client, headers, item_id, email)
    assert r.status_code == 201, r.text
    return r.json()["claim_id"]


# --- Task 1: who shares a claim ------------------------------------------------------------------------------------

def test_household_sees_its_claims_for_someone_outside(client, headers, people):
    item = add_item(client, headers, people["c"], C)
    r = claim(client, headers, item, A)
    assert r.json()["item"]["claimed_by"] is None
    seen = giver_view(client, headers, people["c"], B)[item]
    assert (seen["claimed"], seen["claimed_by_me"], seen["claimed_by"]) == (True, True, "Ana")
    own = giver_view(client, headers, people["c"], A)[item]
    assert (own["claimed"], own["claimed_by_me"], own["claimed_by"]) == (True, True, None)


def test_claims_for_a_household_adult_stay_private(client, headers, people):
    item = add_item(client, headers, people["b"], B)
    claim_ok(client, headers, item, A)
    assert not [k for k in keys(owner_view(client, headers, people["b"], B)) if "claim" in k.lower()]
    assert not [k for k in keys(giver_json(client, headers, people["b"], B)) if "claim" in k.lower()]
    # Another adult in the household sees only the anonymous claim.
    seen = giver_view(client, headers, people["b"], D)[item]
    assert (seen["claimed"], seen["claimed_by_me"], seen["claimed_by"]) == (True, False, None)


def test_claims_for_a_household_kid_stay_private(client, headers, people):
    item = add_item(client, headers, people["kid"], A)
    claim_ok(client, headers, item, A)
    for email in (B, D):
        seen = giver_view(client, headers, people["kid"], email)[item]
        assert (seen["claimed"], seen["claimed_by_me"], seen["claimed_by"]) == (True, False, None)
    for email in (A, B):
        assert not [k for k in keys(owner_view(client, headers, people["kid"], email)["items"])
                    if "claim" in k.lower()]


def test_outsider_sees_only_claimed(client, headers, people):
    on_a = add_item(client, headers, people["a"], A)
    on_c = add_item(client, headers, people["c"], C)
    claim_ok(client, headers, on_a, B)
    claim_ok(client, headers, on_c, A)
    seen = giver_view(client, headers, people["a"], C)[on_a]
    assert (seen["claimed"], seen["claimed_by_me"], seen["claimed_by"]) == (True, False, None)
    assert not [k for k in keys(giver_json(client, headers, people["c"], C)) if "claim" in k.lower()]
    assert not [k for k in keys(owner_view(client, headers, people["c"], C)) if "claim" in k.lower()]


# --- Task 2: claim, shopping list, status --------------------------------------------------------------------------

def shopping(client, headers, email) -> dict:
    r = client.get(f"{API}/shopping-list", headers=headers(email))
    assert r.status_code == 200, r.text
    return r.json()


def lines(body) -> list[dict]:
    return [c for g in body["recipients"] for c in g["claims"]]


def status(client, headers, email, profile_id) -> str:
    people = client.get(f"{API}/dashboard", headers=headers(email)).json()["people"]
    return next(p["status"] for p in people if p["profile_id"] == profile_id)


def test_household_ticks_each_others_claims(client, headers, people):
    item = add_item(client, headers, people["c"], C)
    claim_id = claim_ok(client, headers, item, A)
    r = client.patch(f"{API}/claims/{claim_id}", json={"purchased": True}, headers=headers(B))
    assert r.status_code == 200, r.text
    assert (r.json()["purchased"], r.json()["mine"], r.json()["giver_name"]) == (True, False, "Ana")
    [line] = lines(shopping(client, headers, A))
    assert (line["id"], line["purchased"], line["mine"], line["giver_name"]) == (claim_id, True, True, "Ana")


def test_household_unclaims_each_others_claims(client, headers, people):
    item = add_item(client, headers, people["c"], C)
    claim_ok(client, headers, item, A)
    r = client.delete(f"{API}/items/{item}/claim", headers=headers(B))
    assert r.status_code == 200, r.text
    assert lines(shopping(client, headers, A)) == []
    claim_id = claim_ok(client, headers, item, A)
    assert client.delete(f"{API}/claims/{claim_id}", headers=headers(D)).status_code == 200
    assert lines(shopping(client, headers, A)) == []


def test_claims_for_the_household_stay_private_to_their_giver(client, headers, people):
    """A's claims for the household's kid and for B: nobody else in the household can unclaim, tick or see them."""
    for profile, owner, others in ((people["kid"], A, (B, D)), (people["b"], B, (D,))):
        item = add_item(client, headers, profile, owner)
        claim_id = claim_ok(client, headers, item, A)
        for email in others:
            assert client.delete(f"{API}/items/{item}/claim", headers=headers(email)).status_code == 404
            assert client.patch(f"{API}/claims/{claim_id}", json={"purchased": True},
                                headers=headers(email)).status_code == 404
            assert client.delete(f"{API}/claims/{claim_id}", headers=headers(email)).status_code == 404
            assert claim_id not in {c["id"] for c in lines(shopping(client, headers, email))}
            assert status(client, headers, email, profile) == "not_started"
        assert claim_id in {c["id"] for c in lines(shopping(client, headers, A))}
        assert status(client, headers, A, profile) == "claimed"


def test_household_shopping_lists_match(client, headers, people):
    claim_ok(client, headers, add_item(client, headers, people["c"], C, title="Kite"), A)
    claim_ok(client, headers, add_item(client, headers, people["c"], C, title="Yoyo"), B)
    r = client.post(f"{API}/shopping-list", json={"recipient_profile_id": people["c"], "title": "Socks",
                                                  "price_cents": 300}, headers=headers(D))
    assert r.status_code == 201, r.text
    assert (r.json()["mine"], r.json()["giver_name"]) == (True, "Dee")
    # A private gift for someone inside the household appears only on its giver's list.
    claim_ok(client, headers, add_item(client, headers, people["kid"], A, title="Bear"), B)
    lists = {e: shopping(client, headers, e) for e in (A, B, D)}
    shared = {e: [(c["id"], c["title"], c["giver_name"]) for c in lines(lists[e]) if c["title"] != "Bear"]
              for e in lists}
    assert shared[A] == shared[B] == shared[D]
    assert [t for _, t, _ in shared[A]] == ["Kite", "Yoyo", "Socks"]
    assert {e: [c["title"] for c in lines(lists[e]) if c["title"] == "Bear"] for e in lists} == \
        {A: [], B: ["Bear"], D: []}
    assert [(c["title"], c["mine"]) for c in lines(lists[B])] == \
        [("Kite", False), ("Yoyo", True), ("Socks", False), ("Bear", True)]
    # C's own shopping list and views stay empty of them.
    assert lines(shopping(client, headers, C)) == []


def test_household_status_reflects_shared_claims(client, headers, people):
    item = add_item(client, headers, people["c"], C)
    claim_id = claim_ok(client, headers, item, A)
    for email in (A, B, D):
        assert status(client, headers, email, people["c"]) == "claimed"
    client.patch(f"{API}/claims/{claim_id}", json={"delivered": True}, headers=headers(B))
    for email in (A, B, D):
        assert status(client, headers, email, people["c"]) == "delivered"
    # C sees nothing of it, and ignores stay per person.
    assert status(client, headers, C, people["a"]) == "not_started"
    assert client.put(f"{API}/ignores/{people['c']}", json={"ignored": True}, headers=headers(A)).status_code == 200
    ignored = {e: next(p["ignored"] for p in client.get(f"{API}/dashboard", headers=headers(e)).json()["people"]
                       if p["profile_id"] == people["c"]) for e in (A, B)}
    assert ignored == {A: True, B: False}


def test_a_household_claim_never_names_a_profile_the_user_cannot_view(app, client, headers, people):
    sign_in(client, headers, "eve@example.com")
    eve = client.get(f"{API}/me", headers=headers("eve@example.com")).json()["profile"]["id"]
    family_of(app, A, "eve@example.com", name="Work")
    claim_id = claim_ok(client, headers, add_item(client, headers, eve, "eve@example.com"), A)
    assert claim_id in {c["id"] for c in lines(shopping(client, headers, A))}
    assert lines(shopping(client, headers, B)) == []
    assert client.patch(f"{API}/claims/{claim_id}", json={"purchased": True}, headers=headers(B)).status_code == 404
