"""Nuclear families (plan wishlists-13): migration, kid management through a household, and the admin API."""

import pytest
import sqlalchemy as sa

from app.db import (make_engine, metadata, migrate, now_iso, nuclear_families, nuclear_members, profiles,
                    schema_version, users)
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
    assert migrate(engine) == 2
    assert migrate(engine) == 2
    inspector = sa.inspect(engine)
    assert NUCLEAR_TABLES <= set(inspector.get_table_names())
    assert "nuclear_family_id" in {c["name"] for c in inspector.get_columns("profiles")}
    with engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(schema_version)).scalar() == 2


def test_fresh_database_migrates_to_version_2(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    assert migrate(engine) == 2
    assert migrate(engine) == 2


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
