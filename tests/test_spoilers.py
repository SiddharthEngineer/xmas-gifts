"""Spoilers are bugs (design.md §6, §13): nothing an owner, or a kid's manager in edit mode, receives may change or
mention claim data when someone else claims and buys their things."""

from tests.test_claims import (  # noqa: F401 (fixtures)
    ANN, API, BOB, CAT, add_item, app, claim, client, family_of, make_kid, sign_in, tick,
)


def keys(value) -> set[str]:
    """Every dict key anywhere in a JSON value."""
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


def owner_responses(client, headers, ann, kid) -> dict[str, dict]:
    """Every GET Ann can call about herself and her kid, as Ann (an admin too, for the overview)."""
    h = headers(ANN, name="Ann", admin=True)
    paths = ["/me", f"/profiles/{ann}", f"/profiles/{ann}?view=owner", f"/profiles/{kid}?view=owner", "/dashboard",
             "/shopping-list", "/admin/overview"]
    out = {}
    for path in paths:
        r = client.get(f"{API}{path}", headers=h)
        assert r.status_code == 200, (path, r.text)
        out[path] = r.json()
    return out


def test_owner_sees_nothing_of_claims(app, client, headers):
    ann = sign_in(client, headers, ANN)
    sign_in(client, headers, BOB)
    sign_in(client, headers, CAT)
    family_of(app, ANN, BOB, CAT)
    kid = make_kid(client, headers, ANN, name="Tim")
    mine = [add_item(client, headers, ann, title=t, price_cents=100) for t in ("A", "B", "C")]
    kids = [add_item(client, headers, kid, title=t) for t in ("K1", "K2")]
    before = owner_responses(client, headers, ann, kid)

    # Bob claims and buys from both lists, adds a custom gift for each; Cat claims one too.
    for item in (mine[1], kids[0]):
        claim_id = claim(client, headers, item).json()["claim_id"]
        assert tick(client, headers, claim_id, delivered=True).status_code == 200
    claim(client, headers, mine[2], CAT)
    for recipient in (ann, kid):
        assert client.post(f"{API}/shopping-list", json={"recipient_profile_id": recipient, "title": "Surprise"},
                           headers=headers(BOB)).status_code == 201

    after = owner_responses(client, headers, ann, kid)
    assert after == before
    for path in ("/me", f"/profiles/{ann}", f"/profiles/{ann}?view=owner", f"/profiles/{kid}?view=owner",
                 "/admin/overview"):
        assert not [k for k in keys(after[path]) if "claim" in k.lower()], path
    # Ann's own list keeps position order: claimed items don't move.
    assert [i["title"] for i in after[f"/profiles/{ann}"]["items"]] == ["A", "B", "C"]
    # Her dashboard and shopping list speak only of her own claims, of which there are none.
    assert {p["status"] for p in after["/dashboard"]["people"]} == {"not_started"}
    assert after["/shopping-list"]["recipients"] == [] and after["/shopping-list"]["total_cents"] == 0
