import json

import pytest
import sqlalchemy as sa

from app.db import claims, profile_managers, profiles, users
from tests.test_profiles import family_of, sign_in

API = "/wishlists/api"
ADMIN = "/wishlists/api/admin"


@pytest.fixture
def admin(headers):
    return headers("boss@example.com", name="Boss", admin=True)


def create_kid(client, admin, name="Tim", emails=("ann@example.com",)) -> dict:
    r = client.post(f"{ADMIN}/kids", json={"name": name, "parent_emails": list(emails)}, headers=admin)
    assert r.status_code == 201, r.text
    return r.json()["kid"]


def keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


ROUTES = [
    ("get", "/kids", None),
    ("post", "/kids", {"name": "X", "parent_emails": ["a@example.com"]}),
    ("post", "/kids/1/parents", {"email": "a@example.com"}),
    ("delete", "/kids/1/parents/a@example.com", None),
]


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_non_admin_gets_403(client, admin, headers, method, path, body):
    create_kid(client, admin, emails=["a@example.com", "b@example.com"])
    kwargs = {"json": body} if body is not None else {}
    r = client.request(method.upper(), f"{ADMIN}{path}", headers=headers("ann@example.com"), **kwargs)
    assert r.status_code == 403
    assert r.json()["error"] == "forbidden"


def test_create_with_signed_in_and_pending_parents(app, client, admin, headers):
    sign_in(client, headers, "ann@example.com", name="Ann")
    kid = create_kid(client, admin, emails=["Ann@Example.com", "bob@example.com", "ann@example.com", " "])
    assert kid["name"] == "Tim"
    assert kid["parents"] == [
        {"email": "ann@example.com", "name": "Ann", "signed_in": True},
        {"email": "bob@example.com", "name": None, "signed_in": False},
    ]
    with app.state.engine.connect() as conn:
        boss = conn.execute(sa.select(users.c.id).where(users.c.email == "boss@example.com")).scalar_one()
        assert conn.execute(sa.select(profiles.c.created_by).where(profiles.c.id == kid["id"])).scalar() == boss
        assert set(conn.execute(sa.select(profile_managers.c.added_by)
                                .where(profile_managers.c.profile_id == kid["id"])).scalars()) == {boss}

    # The admin isn't a parent.
    assert client.get(f"{API}/me", headers=admin).json()["kids"] == []
    assert [k["id"] for k in client.get(f"{API}/me", headers=headers("ann@example.com")).json()["kids"]] == [kid["id"]]
    # Bob is linked on his first request and can edit the kid.
    assert [k["id"] for k in sign_in(client, headers, "bob@example.com", name="Bob")["kids"]] == [kid["id"]]
    assert client.get(f"{API}/profiles/{kid['id']}?view=owner", headers=headers("bob@example.com")).status_code == 200
    listed = client.get(f"{ADMIN}/kids", headers=admin).json()["kids"]
    assert listed[0]["parents"][1] == {"email": "bob@example.com", "name": "Bob", "signed_in": True}


def test_list_sorted_with_families_and_skips_deleted_kids(app, client, admin, headers):
    sign_in(client, headers, "ann@example.com")
    family_of(app, "ann@example.com", name="Smiths")
    create_kid(client, admin, name="Zoe")
    create_kid(client, admin, name="Amy")
    gone = create_kid(client, admin, name="Gone")
    assert client.delete(f"{API}/profiles/{gone['id']}", headers=headers("ann@example.com")).status_code == 200
    kids = client.get(f"{ADMIN}/kids", headers=admin).json()["kids"]
    assert [k["name"] for k in kids] == ["Amy", "Zoe"]
    assert kids[0]["families"] == ["Smiths"]
    assert set(kids[0]) == {"id", "name", "avatar_url", "parents", "families"}
    assert client.post(f"{ADMIN}/kids/{gone['id']}/parents", json={"email": "x@example.com"},
                       headers=admin).status_code == 404
    assert client.post(f"{ADMIN}/kids/9999/parents", json={"email": "x@example.com"},
                       headers=admin).status_code == 404
    person = sign_in(client, headers, "ann@example.com")["profile"]["id"]
    assert client.post(f"{ADMIN}/kids/{person}/parents", json={"email": "x@example.com"},
                       headers=admin).status_code == 404


def test_add_and_remove_parents(app, client, admin, headers):
    kid = create_kid(client, admin)
    url = f"{ADMIN}/kids/{kid['id']}/parents"
    for _ in range(2):  # idempotent
        r = client.post(url, json={"email": "Bob@example.com"}, headers=admin)
        assert r.status_code == 200, r.text
        assert [p["email"] for p in r.json()["kid"]["parents"]] == ["ann@example.com", "bob@example.com"]
    assert client.post(url, json={"email": "nope"}, headers=admin).json()["error"] == "invalid"
    assert client.delete(f"{url}/zed@example.com", headers=admin).status_code == 404

    # Removing Ann leaves only pending Bob: allowed for the admin (decision 3).
    r = client.delete(f"{url}/ANN@example.com", headers=admin)
    assert r.status_code == 200, r.text
    assert [p["email"] for p in r.json()["kid"]["parents"]] == ["bob@example.com"]
    r = client.delete(f"{url}/bob@example.com", headers=admin)
    assert r.status_code == 409
    assert r.json()["error"] == "last_parent"


def test_remove_parent_drops_claims_of_givers_who_lose_the_kid(app, client, admin, headers):
    for email in ("ann@example.com", "bob@example.com", "gran@example.com"):
        sign_in(client, headers, email)
    kid = create_kid(client, admin, emails=["ann@example.com", "bob@example.com"])["id"]
    family_of(app, "bob@example.com", "gran@example.com")  # Gran sees the kid only through Bob
    item = client.post(f"{API}/profiles/{kid}/items", json={"title": "Kite"},
                       headers=headers("ann@example.com")).json()["id"]
    with app.state.engine.begin() as conn:
        gran = conn.execute(sa.select(users.c.id).where(users.c.email == "gran@example.com")).scalar_one()
        conn.execute(claims.insert().values(item_id=item, recipient_profile_id=kid, giver_id=gran, season=2026))
    r = client.delete(f"{ADMIN}/kids/{kid}/parents/bob@example.com", headers=admin)
    assert r.status_code == 200
    assert "claim" not in r.text.lower()
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(claims)).scalar() == 0


def test_create_needs_a_valid_email(client, admin):
    for emails in ([], [" ", ""], ["not-an-email"], ["ann@example.com", "typo"]):
        r = client.post(f"{ADMIN}/kids", json={"name": "Tim", "parent_emails": emails}, headers=admin)
        assert r.status_code == 422, emails
        assert r.json()["error"] == "invalid"
    assert client.get(f"{ADMIN}/kids", headers=admin).json()["kids"] == []


def test_responses_never_mention_claims(app, client, admin, headers):
    sign_in(client, headers, "ann@example.com")
    sign_in(client, headers, "gran@example.com")
    family_of(app, "ann@example.com", "gran@example.com")
    kid = create_kid(client, admin, emails=["ann@example.com", "bob@example.com"])
    item = client.post(f"{API}/profiles/{kid['id']}/items", json={"title": "Kite"},
                       headers=headers("ann@example.com")).json()["id"]
    assert client.post(f"{API}/items/{item}/claim", headers=headers("gran@example.com")).status_code in (200, 201)
    bodies = [
        client.get(f"{ADMIN}/kids", headers=admin).json(),
        client.post(f"{ADMIN}/kids/{kid['id']}/parents", json={"email": "cat@example.com"}, headers=admin).json(),
        client.delete(f"{ADMIN}/kids/{kid['id']}/parents/cat@example.com", headers=admin).json(),
    ]
    for body in bodies:
        assert not any("claim" in k.lower() for k in keys(body))
        assert "claim" not in json.dumps(body).lower()


# Plan wishlists-17: create a kid straight into a household on a family's dashboard, in one write.

def household_setup(client, admin, members=("ann@example.com", "bob@example.com")) -> tuple[int, int]:
    fam = client.post(f"{ADMIN}/families", json={"name": "Smiths"}, headers=admin).json()["id"]
    assert client.post(f"{ADMIN}/families/{fam}/members", json={"emails": list(members)},
                       headers=admin).status_code == 200
    nf = client.post(f"{ADMIN}/nuclear-families", json={"name": "Ann's house", "family_id": fam}, headers=admin)
    assert nf.status_code == 201, nf.text
    return fam, nf.json()["id"]


def kid_count(app) -> int:
    with app.state.engine.connect() as conn:
        return conn.execute(sa.select(sa.func.count()).select_from(profiles).where(profiles.c.kind == "kid")).scalar()


def test_create_into_household_with_pending_parent(app, client, admin, headers):
    sign_in(client, headers, "ann@example.com", name="Ann")
    fam, nf = household_setup(client, admin)
    r = client.post(f"{ADMIN}/kids", json={"name": "Tim", "parent_emails": ["bob@example.com", "Ann@example.com"],
                                           "family_id": fam, "nuclear_family_id": nf}, headers=admin)
    assert r.status_code == 201, r.text
    body = r.json()
    assert [p["email"] for p in body["kid"]["parents"]] == ["ann@example.com", "bob@example.com"]
    assert body["nuclear_family"]["id"] == nf
    assert body["nuclear_family"]["kids"] == [{"id": body["kid"]["id"], "name": "Tim", "ideas": 0}]
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(profiles.c.nuclear_family_id)
                            .where(profiles.c.id == body["kid"]["id"])).scalar() == nf
    view = client.get(f"{ADMIN}/nuclear-families", params={"family_id": fam}, headers=admin).json()
    assert view["nuclear_families"][0]["kids"] == [{"id": body["kid"]["id"], "name": "Tim", "ideas": 0}]
    assert "claim" not in json.dumps(body).lower()


def test_legacy_shape_still_leaves_kid_without_household(app, client, admin):
    kid = create_kid(client, admin)
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(profiles.c.nuclear_family_id).where(profiles.c.id == kid["id"])).scalar() is None


def test_household_target_refusals_roll_back(app, client, admin, headers):
    fam, nf = household_setup(client, admin)
    other = client.post(f"{ADMIN}/families", json={"name": "Joneses"}, headers=admin).json()["id"]
    stray = client.post(f"{ADMIN}/nuclear-families", json={"name": "Elsewhere", "family_id": other},
                        headers=admin).json()["id"]
    archived = client.post(f"{ADMIN}/families", json={"name": "Old"}, headers=admin).json()["id"]
    client.post(f"{ADMIN}/families/{archived}/members", json={"emails": ["ann@example.com"]}, headers=admin)
    client.delete(f"{ADMIN}/families/{archived}", headers=admin)
    base = {"name": "Tim", "parent_emails": ["ann@example.com"]}
    cases = [
        ({"family_id": fam}, 422, "invalid"),
        ({"nuclear_family_id": nf}, 422, "invalid"),
        ({"family_id": 9999, "nuclear_family_id": nf}, 404, "not_found"),
        ({"family_id": fam, "nuclear_family_id": 9999}, 404, "not_found"),
        ({"family_id": archived, "nuclear_family_id": nf}, 409, "archived"),
        ({"family_id": fam, "nuclear_family_id": stray}, 409, "unrelated"),
        ({"family_id": fam, "nuclear_family_id": nf, "parent_emails": ["cat@example.com"]}, 422, "not_member"),
        ({"family_id": fam, "nuclear_family_id": nf, "parent_emails": ["ann@example.com", "cat@example.com"]},
         422, "not_member"),
        ({"family_id": fam, "nuclear_family_id": nf, "parent_emails": [" "]}, 422, "invalid"),
    ]
    for extra, status, error in cases:
        r = client.post(f"{ADMIN}/kids", json={**base, **extra}, headers=admin)
        assert r.status_code == status, (extra, r.text)
        assert r.json()["error"] == error, extra
    assert kid_count(app) == 0
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(profile_managers)).scalar() == 0
    r = client.post(f"{ADMIN}/kids", json={**base, "family_id": fam, "nuclear_family_id": nf},
                    headers=headers("ann@example.com"))
    assert r.status_code == 403
    assert kid_count(app) == 0


def test_create_into_roster_linked_household(app, client, admin):
    """A household not anchored here still counts when one of its adults is on this family's roster."""
    fam, _ = household_setup(client, admin)
    loose = client.post(f"{ADMIN}/nuclear-families", json={"name": "Loose"}, headers=admin).json()["id"]
    client.post(f"{ADMIN}/nuclear-families/{loose}/members", json={"emails": ["bob@example.com"]}, headers=admin)
    r = client.post(f"{ADMIN}/kids", json={"name": "Sue", "parent_emails": ["bob@example.com"],
                                           "family_id": fam, "nuclear_family_id": loose}, headers=admin)
    assert r.status_code == 201, r.text
    assert r.json()["nuclear_family"]["kids"][0]["name"] == "Sue"
