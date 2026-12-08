"""Nuclear families (plan wishlists-13): migration, kid management through a household, and the admin API."""

import pytest
import sqlalchemy as sa

from app.db import (claims, items, make_engine, metadata, migrate, now_iso, nuclear_families, nuclear_members,
                    profile_managers, profiles, schema_version, users)
from tests.test_profiles import family_of, sign_in

API = "/wishlists/api"
ADMIN = "/wishlists/api/admin"

NUCLEAR_TABLES = {"nuclear_families", "nuclear_members"}


def _version_1_engine(tmp_path):
    """A database as migration 1 left it before this plan: no nuclear tables, no profiles.nuclear_family_id."""
    engine = make_engine(f"sqlite:///{tmp_path / 'v1.db'}")
    old = sa.MetaData()
    for table in metadata.sorted_tables:
        if table.name in NUCLEAR_TABLES:
            continue
        sa.Table(table.name, old, *[c._copy() for c in table.columns if c.name != "nuclear_family_id"])
    with engine.begin() as conn:
        old.create_all(conn)
        conn.execute(schema_version.insert().values(version=1, applied_at=now_iso()))
    return engine


def test_migrates_a_version_1_database_and_again_is_a_no_op(tmp_path):
    engine = _version_1_engine(tmp_path)
    assert "nuclear_family_id" not in {c["name"] for c in sa.inspect(engine).get_columns("profiles")}
    assert migrate(engine) == 3
    assert migrate(engine) == 3
    inspector = sa.inspect(engine)
    assert NUCLEAR_TABLES <= set(inspector.get_table_names())
    assert "nuclear_family_id" in {c["name"] for c in inspector.get_columns("profiles")}
    with engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(schema_version)).scalar() == 3


def test_fresh_database_migrates_to_version_3(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    assert migrate(engine) == 3
    assert migrate(engine) == 3
    assert "admin_family_id" in {c["name"] for c in sa.inspect(engine).get_columns("nuclear_families")}


def test_migrates_a_version_2_database_keeping_households(tmp_path):
    """Migration 3 adds the dashboard anchor to existing households, leaving them unanchored."""
    engine = make_engine(f"sqlite:///{tmp_path / 'v2.db'}")
    old = sa.MetaData()
    for table in metadata.sorted_tables:
        sa.Table(table.name, old, *[c._copy() for c in table.columns if c.name != "admin_family_id"])
    with engine.begin() as conn:
        old.create_all(conn)
        for version in (1, 2):
            conn.execute(schema_version.insert().values(version=version, applied_at=now_iso()))
        conn.execute(sa.text("INSERT INTO nuclear_families (name, created_at) VALUES ('Old', 'x')"))
    assert migrate(engine) == 3
    assert migrate(engine) == 3
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT name, admin_family_id FROM nuclear_families")).all() == [("Old", None)]


# --- Task 2: kid management and visibility -------------------------------------------------------------------------

@pytest.fixture
def admin(headers):
    return headers("boss@example.com", name="Boss", admin=True)


def create_kid(client, admin, name="Tim", emails=("ann@example.com",)) -> int:
    r = client.post(f"{ADMIN}/kids", json={"name": name, "parent_emails": list(emails)}, headers=admin)
    assert r.status_code == 201, r.text
    return r.json()["kid"]["id"]


def household(app, *emails, kids=(), name="Smith household") -> int:
    """A nuclear family with these members (signed in or pending) and kids, straight in the database."""
    with app.state.engine.begin() as conn:
        nf = conn.execute(nuclear_families.insert().values(name=name)).inserted_primary_key[0]
        for email in emails:
            uid = conn.execute(sa.select(users.c.id).where(users.c.email == email)).scalar()
            conn.execute(nuclear_members.insert().values(nuclear_family_id=nf, email=email, user_id=uid))
        for kid in kids:
            conn.execute(profiles.update().where(profiles.c.id == kid).values(nuclear_family_id=nf))
    return nf


def kid_ids(client, headers, email) -> list[int]:
    return [k["id"] for k in client.get(f"{API}/me", headers=headers(email)).json()["kids"]]


def dashboard_ids(client, headers, email) -> set[int]:
    return {p["profile_id"] for p in client.get(f"{API}/dashboard", headers=headers(email)).json()["people"]}


def test_pending_member_is_linked_on_sign_in(app, client, headers):
    household(app, "bob@example.com")
    sign_in(client, headers, "bob@example.com")
    with app.state.engine.connect() as conn:
        linked = conn.execute(sa.select(nuclear_members.c.user_id)
                              .where(nuclear_members.c.email == "bob@example.com")).scalar()
        bob = conn.execute(sa.select(users.c.id).where(users.c.email == "bob@example.com")).scalar()
    assert linked is not None and linked == bob


def test_household_adult_manages_kid_without_a_manager_row(app, client, headers, admin):
    sign_in(client, headers, "ann@example.com")
    sign_in(client, headers, "bob@example.com")
    kid = create_kid(client, admin)
    assert kid_ids(client, headers, "bob@example.com") == []
    assert client.patch(f"{API}/profiles/{kid}", json={"name": "Timmy"},
                        headers=headers("bob@example.com")).status_code == 404

    nf = household(app, "ann@example.com", "bob@example.com", kids=[kid])
    assert kid_ids(client, headers, "bob@example.com") == [kid]
    r = client.patch(f"{API}/profiles/{kid}", json={"name": "Timmy"}, headers=headers("bob@example.com"))
    assert r.status_code == 200, r.text
    r = client.post(f"{API}/profiles/{kid}/items", json={"title": "Kite"}, headers=headers("bob@example.com"))
    assert r.status_code in (200, 201), r.text

    with app.state.engine.begin() as conn:
        conn.execute(nuclear_members.delete().where(nuclear_members.c.email == "bob@example.com",
                                                    nuclear_members.c.nuclear_family_id == nf))
    assert kid_ids(client, headers, "bob@example.com") == []
    assert client.patch(f"{API}/profiles/{kid}", json={"name": "Tim"},
                        headers=headers("bob@example.com")).status_code == 404
    assert client.get(f"{API}/profiles/{kid}", headers=headers("bob@example.com")).status_code == 404
    # The kid's own parent is unaffected.
    assert kid_ids(client, headers, "ann@example.com") == [kid]


def test_extended_family_sees_kid_through_either_route(app, client, headers, admin):
    for email in ("ann@example.com", "bob@example.com", "carol@example.com", "dan@example.com",
                  "eve@example.com"):
        sign_in(client, headers, email)
    kid = create_kid(client, admin)  # ann is the parent
    household(app, "bob@example.com", kids=[kid])  # bob reaches the kid only through the household
    family_of(app, "carol@example.com", "ann@example.com", name="Anns")
    family_of(app, "dan@example.com", "bob@example.com", name="Bobs")

    assert kid in dashboard_ids(client, headers, "carol@example.com")  # through the manager
    assert kid in dashboard_ids(client, headers, "dan@example.com")  # through the household
    r = client.get(f"{API}/dashboard", headers=headers("dan@example.com")).json()
    assert [p["families"] for p in r["people"] if p["profile_id"] == kid] == [["Bobs"]]
    assert client.get(f"{API}/profiles/{kid}", headers=headers("dan@example.com")).status_code == 200

    assert kid not in dashboard_ids(client, headers, "eve@example.com")
    assert client.get(f"{API}/profiles/{kid}", headers=headers("eve@example.com")).status_code == 404
    assert client.patch(f"{API}/profiles/{kid}", json={"name": "X"},
                        headers=headers("eve@example.com")).status_code == 404


def test_deleted_kid_leaves_its_household(app, client, headers, admin):
    sign_in(client, headers, "ann@example.com")
    sign_in(client, headers, "bob@example.com")
    kid = create_kid(client, admin)
    household(app, "ann@example.com", "bob@example.com", kids=[kid])
    assert client.delete(f"{API}/profiles/{kid}", headers=headers("bob@example.com")).status_code == 200
    assert kid_ids(client, headers, "bob@example.com") == []
    assert kid_ids(client, headers, "ann@example.com") == []
    assert client.get(f"{API}/profiles/{kid}", headers=headers("bob@example.com")).status_code == 404


def test_household_helpers(app, client, headers, admin):
    from app.visibility import household_profile_ids, household_user_ids, managed_kid_ids, nuclear_family_of

    ann = sign_in(client, headers, "ann@example.com")
    bob = sign_in(client, headers, "bob@example.com")
    sign_in(client, headers, "eve@example.com")
    kid = create_kid(client, admin)
    other = create_kid(client, admin, name="Sue", emails=["eve@example.com"])
    nf = household(app, "ann@example.com", "bob@example.com", "pending@example.com", kids=[kid])
    with app.state.engine.connect() as conn:
        uid = dict(conn.execute(sa.select(users.c.email, users.c.id)).all())
        assert nuclear_family_of(conn, uid["bob@example.com"]) == nf
        assert nuclear_family_of(conn, uid["eve@example.com"]) is None
        assert household_user_ids(conn, uid["ann@example.com"]) == {uid["ann@example.com"], uid["bob@example.com"]}
        assert household_user_ids(conn, uid["eve@example.com"]) == {uid["eve@example.com"]}
        assert household_profile_ids(conn, uid["bob@example.com"]) == {
            ann["profile"]["id"], bob["profile"]["id"], kid}
        assert managed_kid_ids(conn, uid["bob@example.com"]) == {kid}
        assert managed_kid_ids(conn, uid["eve@example.com"]) == {other}


# --- Task 3: admin API ---------------------------------------------------------------------------------------------

NF = f"{ADMIN}/nuclear-families"


def create_nuclear(client, admin, name="Smith household") -> dict:
    r = client.post(NF, json={"name": name}, headers=admin)
    assert r.status_code == 201, r.text
    return r.json()


def keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


NF_ROUTES = [
    ("get", "", None),
    ("post", "", {"name": "X"}),
    ("patch", "/1", {"name": "Y"}),
    ("delete", "/1", None),
    ("post", "/1/members", {"emails": ["a@example.com"]}),
    ("delete", "/1/members/a@example.com", None),
    ("put", "/1/kids/1", None),
    ("delete", "/1/kids/1", None),
]


@pytest.mark.parametrize("method, path, body", NF_ROUTES)
def test_nuclear_routes_need_the_admin(client, admin, headers, method, path, body):
    create_nuclear(client, admin)
    kwargs = {"json": body} if body is not None else {}
    r = client.request(method.upper(), f"{NF}{path}", headers=headers("ann@example.com"), **kwargs)
    assert r.status_code == 403
    assert r.json()["error"] == "forbidden"


def test_create_rename_list_and_members(client, admin, headers):
    sign_in(client, headers, "ann@example.com", name="Ann")
    nf = create_nuclear(client, admin)
    assert nf["name"] == "Smith household" and nf["members"] == [] and nf["kids"] == []
    r = client.patch(f"{NF}/{nf['id']}", json={"name": "Smiths"}, headers=admin)
    assert r.status_code == 200 and r.json()["name"] == "Smiths"

    r = client.post(f"{NF}/{nf['id']}/members",
                    json={"emails": ["Ann@Example.com", "bob@example.com", "ann@example.com", "nope", " "]},
                    headers=admin)
    assert r.json() == {"added": ["ann@example.com", "bob@example.com"], "skipped": ["ann@example.com"],
                        "invalid": ["nope"], "elsewhere": []}
    listed = client.get(NF, headers=admin).json()
    assert listed == [{"id": nf["id"], "name": "Smiths", "kids": [], "members": [
        {"email": "ann@example.com", "name": "Ann", "signed_in": True},
        {"email": "bob@example.com", "name": None, "signed_in": False},
    ]}]

    r = client.delete(f"{NF}/{nf['id']}/members/BOB@example.com", headers=admin)
    assert r.status_code == 200 and [m["email"] for m in r.json()["members"]] == ["ann@example.com"]
    assert client.delete(f"{NF}/{nf['id']}/members/bob@example.com", headers=admin).status_code == 404
    assert client.patch(f"{NF}/999", json={"name": "X"}, headers=admin).status_code == 404


def test_one_nuclear_family_per_person(client, admin):
    first = create_nuclear(client, admin, name="One")
    second = create_nuclear(client, admin, name="Two")
    client.post(f"{NF}/{first['id']}/members", json={"emails": ["ann@example.com"]}, headers=admin)
    r = client.post(f"{NF}/{second['id']}/members", json={"emails": ["ann@example.com", "bob@example.com"]},
                    headers=admin)
    assert r.json() == {"added": ["bob@example.com"], "skipped": [], "invalid": [], "elsewhere": ["ann@example.com"]}
    by_name = {n["name"]: [m["email"] for m in n["members"]] for n in client.get(NF, headers=admin).json()}
    assert by_name == {"One": ["ann@example.com"], "Two": ["bob@example.com"]}


def test_move_kid_between_households(client, admin, headers):
    sign_in(client, headers, "bob@example.com")
    sign_in(client, headers, "cat@example.com")
    kid = create_kid(client, admin)
    one, two = create_nuclear(client, admin, name="One"), create_nuclear(client, admin, name="Two")
    client.post(f"{NF}/{one['id']}/members", json={"emails": ["bob@example.com"]}, headers=admin)
    client.post(f"{NF}/{two['id']}/members", json={"emails": ["cat@example.com"]}, headers=admin)

    r = client.put(f"{NF}/{one['id']}/kids/{kid}", headers=admin)
    assert r.status_code == 200 and r.json()["kids"] == [{"id": kid, "name": "Tim", "ideas": 0}]
    assert kid_ids(client, headers, "bob@example.com") == [kid]
    r = client.put(f"{NF}/{two['id']}/kids/{kid}", headers=admin)
    assert r.status_code == 200
    by_name = {n["name"]: n["kids"] for n in client.get(NF, headers=admin).json()}
    assert by_name == {"One": [], "Two": [{"id": kid, "name": "Tim", "ideas": 0}]}
    assert kid_ids(client, headers, "bob@example.com") == []
    assert kid_ids(client, headers, "cat@example.com") == [kid]

    r = client.delete(f"{NF}/{two['id']}/kids/{kid}", headers=admin)
    assert r.status_code == 200 and r.json()["kids"] == []
    assert kid_ids(client, headers, "cat@example.com") == []
    assert kid_ids(client, headers, "ann@example.com") == []  # taking a kid out deletes it
    assert client.delete(f"{NF}/{two['id']}/kids/{kid}", headers=admin).status_code == 404
    assert client.put(f"{NF}/{two['id']}/kids/9999", headers=admin).status_code == 404


def test_add_kid_by_name_uses_household_adults_and_refuses_duplicates(app, client, admin, headers):
    sign_in(client, headers, "bob@example.com")
    nf = create_nuclear(client, admin)
    r = client.post(f"{NF}/{nf['id']}/kids", json={"name": "Ana"}, headers=admin)
    assert r.status_code == 409 and r.json()["error"] == "no_adults"
    client.post(f"{NF}/{nf['id']}/members", json={"emails": ["bob@example.com", "cat@example.com"]}, headers=admin)
    r = client.post(f"{NF}/{nf['id']}/kids", json={"name": " Ana "}, headers=admin)
    assert r.status_code == 201, r.text
    [kid] = r.json()["kids"]
    assert kid["name"] == "Ana" and kid["ideas"] == 0
    assert kid_ids(client, headers, "bob@example.com") == [kid["id"]]
    parents = client.get(f"/wishlists/api/admin/kids", headers=admin).json()["kids"][0]["parents"]
    assert [p["email"] for p in parents] == ["bob@example.com", "cat@example.com"]
    r = client.post(f"{NF}/{nf['id']}/kids", json={"name": "ana"}, headers=admin)
    assert r.status_code == 409 and r.json()["error"] == "exists"
    assert client.post(f"{NF}/{nf['id']}/kids", json={"name": "Ana"}).status_code in (401, 403)


def test_taking_out_a_kid_deletes_it_and_its_items(app, client, admin, headers):
    sign_in(client, headers, "bob@example.com")
    nf = create_nuclear(client, admin)
    client.post(f"{NF}/{nf['id']}/members", json={"emails": ["bob@example.com"]}, headers=admin)
    kid = client.post(f"{NF}/{nf['id']}/kids", json={"name": "Ana"}, headers=admin).json()["kids"][0]["id"]
    bob = headers("bob@example.com")
    assert client.post(f"/wishlists/api/profiles/{kid}/items", json={"title": "Kite"}, headers=bob).status_code == 201
    assert client.get(NF, headers=admin).json()[0]["kids"][0]["ideas"] == 1
    assert client.delete(f"{NF}/{nf['id']}/kids/{kid}", headers=admin).json()["kids"] == []
    assert kid_ids(client, headers, "bob@example.com") == []
    assert client.get("/wishlists/api/admin/kids", headers=admin).json()["kids"] == []
    with app.state.engine.connect() as conn:
        assert set(conn.execute(sa.select(items.c.status).where(items.c.profile_id == kid)).scalars()) == {"deleted"}


def test_delete_household_deletes_kids_and_frees_members(client, admin, headers):
    sign_in(client, headers, "bob@example.com")
    kid = create_kid(client, admin)
    nf = create_nuclear(client, admin)
    client.post(f"{NF}/{nf['id']}/members", json={"emails": ["bob@example.com"]}, headers=admin)
    client.put(f"{NF}/{nf['id']}/kids/{kid}", headers=admin)
    assert client.delete(f"{NF}/{nf['id']}", headers=admin).status_code == 200
    assert client.get(NF, headers=admin).json() == []
    assert kid_ids(client, headers, "bob@example.com") == []
    assert kid_ids(client, headers, "ann@example.com") == []
    other = create_nuclear(client, admin, name="Other")
    r = client.post(f"{NF}/{other['id']}/members", json={"emails": ["bob@example.com"]}, headers=admin)
    assert r.json()["added"] == ["bob@example.com"]


def test_removal_drops_claims_givers_can_no_longer_reach(app, client, admin, headers):
    """dan sees the kid only through bob (household); once bob leaves, dan's unpurchased claim goes. No response
    mentions claims."""
    for email in ("ann@example.com", "bob@example.com", "dan@example.com"):
        sign_in(client, headers, email)
    kid = create_kid(client, admin)
    family_of(app, "dan@example.com", "bob@example.com", name="Bobs")
    nf = create_nuclear(client, admin)
    client.post(f"{NF}/{nf['id']}/members", json={"emails": ["bob@example.com"]}, headers=admin)
    client.put(f"{NF}/{nf['id']}/kids/{kid}", headers=admin)
    item = client.post(f"{API}/profiles/{kid}/items", json={"title": "Kite"}, headers=headers("ann@example.com"))
    item_id = item.json()["id"]
    r = client.post(f"{API}/items/{item_id}/claim", headers=headers("dan@example.com"))
    assert r.status_code in (200, 201), r.text

    responses = [client.delete(f"{NF}/{nf['id']}/members/bob@example.com", headers=admin)]
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(claims)).scalar() == 0
    responses.append(client.get(NF, headers=admin))
    for r in responses:
        assert not {k for k in keys(r.json()) if "claim" in k}


# --- wishlists-15: family dashboards ------------------------------------------------------------------------------

def make_family(client, admin, name, emails=()) -> int:
    r = client.post(f"{ADMIN}/families", json={"name": name}, headers=admin)
    assert r.status_code == 201, r.text
    fam = r.json()["id"]
    if emails:
        r = client.post(f"{ADMIN}/families/{fam}/members", json={"emails": list(emails)}, headers=admin)
        assert r.status_code == 200, r.text
    return fam


def dashboard(client, admin, fam) -> dict:
    r = client.get(NF, params={"family_id": fam}, headers=admin)
    assert r.status_code == 200, r.text
    return r.json()


def names(view, key="nuclear_families") -> list[str]:
    return [n["name"] for n in view[key]]


def test_dashboard_routes_need_the_admin(client, admin, headers):
    fam = make_family(client, admin, "Smiths")
    nf = create_nuclear(client, admin)
    ann = headers("ann@example.com")
    assert client.get(NF, params={"family_id": fam}, headers=ann).status_code == 403
    assert client.post(NF, json={"name": "X", "family_id": fam}, headers=ann).status_code == 403
    assert client.post(f"{NF}/{nf['id']}/attach", json={"family_id": fam}, headers=ann).status_code == 403


def test_new_household_is_anchored_and_shows_while_empty(client, admin):
    fam = make_family(client, admin, "Smiths")
    other = make_family(client, admin, "Joneses")
    nf = client.post(NF, json={"name": "Empty", "family_id": fam}, headers=admin)
    assert nf.status_code == 201 and nf.json()["members"] == [] and nf.json()["kids"] == []
    view = dashboard(client, admin, fam)
    assert view["family_id"] == fam and view["archived"] is False
    assert view["nuclear_families"] == [{**nf.json(), "anchored": True}]
    assert view["unlinked"] == []
    assert dashboard(client, admin, other)["nuclear_families"] == []
    # The unfiltered contract is unchanged.
    assert client.get(NF, headers=admin).json() == [nf.json()]


def test_missing_and_archived_families(client, admin):
    fam = make_family(client, admin, "Smiths")
    nf = client.post(NF, json={"name": "Kept", "family_id": fam}, headers=admin).json()
    assert client.get(NF, params={"family_id": 999}, headers=admin).status_code == 404
    r = client.post(NF, json={"name": "X", "family_id": 999}, headers=admin)
    assert r.status_code == 404 and r.json()["error"] == "not_found"

    assert client.delete(f"{ADMIN}/families/{fam}", headers=admin).status_code == 200
    r = client.post(NF, json={"name": "X", "family_id": fam}, headers=admin)
    assert r.status_code == 409 and r.json()["error"] == "archived"
    view = dashboard(client, admin, fam)
    assert view["archived"] is True and names(view) == ["Kept"] and view["unlinked"] == []
    assert [n["name"] for n in client.get(NF, headers=admin).json()] == ["Kept"]
    assert nf["id"] == view["nuclear_families"][0]["id"]


def test_pending_roster_adult_links_household(client, admin):
    fam = make_family(client, admin, "Smiths", emails=["Pat@Example.com"])
    other = make_family(client, admin, "Joneses", emails=["zed@example.com"])
    nf = create_nuclear(client, admin, name="Pats")  # unanchored
    client.post(f"{NF}/{nf['id']}/members", json={"emails": ["pat@example.com"]}, headers=admin)
    view = dashboard(client, admin, fam)
    assert names(view) == ["Pats"] and view["nuclear_families"][0]["anchored"] is False
    assert view["nuclear_families"][0]["members"] == [{"email": "pat@example.com", "name": None, "signed_in": False}]
    assert dashboard(client, admin, other)["nuclear_families"] == []


def test_household_shows_on_every_relevant_dashboard(client, admin, headers):
    """A household spanning two families shows on both; an unrelated family sees none of it."""
    for email in ("ann@example.com", "bob@example.com", "kim@example.com"):
        sign_in(client, headers, email)
    smiths = make_family(client, admin, "Smiths", emails=["ann@example.com"])
    joneses = make_family(client, admin, "Joneses", emails=["bob@example.com"])
    grans = make_family(client, admin, "Grans", emails=["kim@example.com"])
    unrelated = make_family(client, admin, "Others", emails=["zed@example.com"])
    nf = client.post(NF, json={"name": "Shared", "family_id": smiths}, headers=admin).json()
    client.post(f"{NF}/{nf['id']}/members", json={"emails": ["ann@example.com", "bob@example.com"]}, headers=admin)
    # A kid whose parent kim isn't in the household: the Grans see it, so its household shows there too.
    kid = create_kid(client, admin, emails=("kim@example.com",))
    client.put(f"{NF}/{nf['id']}/kids/{kid}", headers=admin)

    assert dashboard(client, admin, smiths)["nuclear_families"][0]["anchored"] is True
    assert dashboard(client, admin, joneses)["nuclear_families"][0]["anchored"] is False
    assert names(dashboard(client, admin, grans)) == ["Shared"]
    assert dashboard(client, admin, unrelated)["nuclear_families"] == []
    assert dashboard(client, admin, unrelated)["unlinked"] == []


def test_legacy_recovery_and_attach(app, client, admin, headers):
    sign_in(client, headers, "ann@example.com")
    sign_in(client, headers, "dan@example.com")
    fam = make_family(client, admin, "Smiths", emails=["ann@example.com"])
    other = make_family(client, admin, "Joneses")
    kid = create_kid(client, admin, emails=("ann@example.com",))
    legacy = create_nuclear(client, admin, name="Legacy")
    client.post(f"{NF}/{legacy['id']}/members", json={"emails": ["dan@example.com"]}, headers=admin)
    linked = create_nuclear(client, admin, name="Linked")
    client.put(f"{NF}/{linked['id']}/kids/{kid}", headers=admin)

    view = dashboard(client, admin, fam)
    assert names(view) == ["Linked"] and names(view, "unlinked") == ["Legacy"]
    assert names(dashboard(client, admin, other), "unlinked") == ["Legacy"]

    r = client.post(f"{NF}/{linked['id']}/attach", json={"family_id": other}, headers=admin)
    assert r.status_code == 409 and r.json()["error"] == "linked"
    assert client.post(f"{NF}/{legacy['id']}/attach", json={"family_id": 999}, headers=admin).status_code == 404
    assert client.post(f"{NF}/999/attach", json={"family_id": fam}, headers=admin).status_code == 404

    with app.state.engine.connect() as conn:
        before = conn.execute(sa.select(nuclear_members)).all(), conn.execute(sa.select(profiles)).all()
    r = client.post(f"{NF}/{legacy['id']}/attach", json={"family_id": fam}, headers=admin)
    assert r.status_code == 200 and r.json() == legacy | {"members": r.json()["members"]}
    with app.state.engine.connect() as conn:
        after = conn.execute(sa.select(nuclear_members)).all(), conn.execute(sa.select(profiles)).all()
    assert before == after
    view = dashboard(client, admin, fam)
    assert names(view) == ["Legacy", "Linked"] and view["unlinked"] == []
    assert dashboard(client, admin, other)["unlinked"] == []

    archived = make_family(client, admin, "Gone")
    client.delete(f"{ADMIN}/families/{archived}", headers=admin)
    lone = create_nuclear(client, admin, name="Lone")
    r = client.post(f"{NF}/{lone['id']}/attach", json={"family_id": archived}, headers=admin)
    assert r.status_code == 409 and r.json()["error"] == "archived"


def test_dashboard_households_keep_claim_semantics(app, client, admin, headers):
    """Anchoring changes nothing about claims; cleanup on removal works as before and no response mentions claims."""
    for email in ("ann@example.com", "bob@example.com", "dan@example.com"):
        sign_in(client, headers, email)
    kid = create_kid(client, admin)
    fam = make_family(client, admin, "Bobs", emails=["dan@example.com", "bob@example.com"])
    nf = client.post(NF, json={"name": "Anchored", "family_id": fam}, headers=admin).json()
    client.post(f"{NF}/{nf['id']}/members", json={"emails": ["bob@example.com"]}, headers=admin)
    client.put(f"{NF}/{nf['id']}/kids/{kid}", headers=admin)
    item = client.post(f"{API}/profiles/{kid}/items", json={"title": "Kite"}, headers=headers("ann@example.com"))
    assert client.post(f"{API}/items/{item.json()['id']}/claim",
                       headers=headers("dan@example.com")).status_code in (200, 201)
    responses = [client.get(NF, params={"family_id": fam}, headers=admin)]
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(claims)).scalar() == 1
    responses.append(client.delete(f"{NF}/{nf['id']}/members/bob@example.com", headers=admin))
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(claims)).scalar() == 0
    responses.append(client.get(NF, params={"family_id": fam}, headers=admin))
    assert names(responses[-1].json()) == ["Anchored"]  # still anchored with no link left
    for r in responses:
        assert not {k for k in keys(r.json()) if "claim" in k}
