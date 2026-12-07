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
