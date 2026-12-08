import pytest
import sqlalchemy as sa

from app.db import claims, items, memberships, now_iso, profile_managers, profiles, users

API = "/wishlists/api"
ADMIN = "/wishlists/api/admin"


@pytest.fixture
def admin(headers):
    return headers("boss@example.com", name="Boss", admin=True)


def create(client, admin, name="Smiths") -> dict:
    r = client.post(f"{ADMIN}/families", json={"name": name}, headers=admin)
    assert r.status_code == 201, r.text
    return r.json()


def token_of(family: dict) -> str:
    return family["invite_url"].removeprefix("/wishlists/join/")


ROUTES = [
    ("get", "/families", None),
    ("post", "/families", {"name": "X"}),
    ("get", "/families/1", None),
    ("patch", "/families/1", {"name": "Y"}),
    ("delete", "/families/1", None),
    ("post", "/families/1/members", {"emails": ["a@example.com"]}),
    ("delete", "/families/1/members/a@example.com", None),
    ("post", "/families/1/invite", {"rotate": True}),
    ("get", "/overview", None),
    ("get", "/people", None),
]


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_non_admin_gets_403(client, admin, headers, method, path, body):
    create(client, admin)
    kwargs = {"json": body} if body is not None else {}
    r = client.request(method.upper(), f"{ADMIN}{path}", headers=headers("ann@example.com"), **kwargs)
    assert r.status_code == 403
    assert r.json()["error"] == "forbidden"


@pytest.mark.parametrize("method, path, body", ROUTES)
def test_signed_out_gets_401(client, method, path, body):
    kwargs = {"json": body} if body is not None else {}
    r = client.request(method.upper(), f"{ADMIN}{path}", headers={"Origin": "http://testserver"}, **kwargs)
    assert r.status_code == 401


def test_create_list_rename_archive(client, admin):
    a = create(client, admin, "The Smiths!")
    b = create(client, admin, "the smiths")
    assert a["slug"] == "the-smiths" and b["slug"] == "the-smiths-2"
    assert len(token_of(a)) == 22 and token_of(a) != token_of(b)
    assert a["invite_enabled"] is True and a["members"] == [] and a["member_count"] == 0

    assert client.post(f"{ADMIN}/families", json={"name": "  "}, headers=admin).status_code == 422

    r = client.patch(f"{ADMIN}/families/{a['id']}", json={"name": "Smith clan"}, headers=admin)
    assert r.status_code == 200 and r.json()["name"] == "Smith clan"

    r = client.delete(f"{ADMIN}/families/{b['id']}", headers=admin)
    assert r.status_code == 200 and r.json()["archived_at"]

    listed = client.get(f"{ADMIN}/families", headers=admin).json()["families"]
    assert [f["name"] for f in listed] == ["Smith clan", "the smiths"]  # archived last
    assert listed[0]["invite_url"] == f"/wishlists/join/{token_of(a)}"
    # An archived family's link stops working.
    assert client.get(f"{API}/join/{token_of(b)}").status_code == 404

    for method in ("get", "patch", "delete"):
        kwargs = {"json": {"name": "Z"}} if method == "patch" else {}
        assert client.request(method.upper(), f"{ADMIN}/families/999", headers=admin, **kwargs).status_code == 404


def test_add_members(app, client, admin, headers):
    fam = create(client, admin)
    client.get(f"{API}/me", headers=headers("ann@example.com", name="Ann"))  # Ann has signed in before
    r = client.post(
        f"{ADMIN}/families/{fam['id']}/members",
        json={"emails": [" Ann@Example.com ", "bob@example.com", "BOB@example.com", "not-an-email", "a b@x.com", ""]},
        headers=admin,
    )
    assert r.status_code == 200
    assert r.json() == {
        "added": ["ann@example.com", "bob@example.com"],
        "skipped": ["bob@example.com"],
        "invalid": ["not-an-email", "a b@x.com"],
    }
    r = client.post(f"{ADMIN}/families/{fam['id']}/members", json={"emails": ["ann@example.com"]}, headers=admin)
    assert r.json() == {"added": [], "skipped": ["ann@example.com"], "invalid": []}

    detail = client.get(f"{ADMIN}/families/{fam['id']}", headers=admin).json()
    assert detail["member_count"] == 2
    ann, bob = detail["members"]
    assert ann["email"] == "ann@example.com" and ann["name"] == "Ann" and ann["signed_in"] is True
    assert ann["source"] == "admin" and ann["joined_at"]
    assert bob["signed_in"] is False and bob["name"] is None
    # Ann sees the family straight away; Bob does on his first visit.
    assert client.get(f"{API}/me", headers=headers("ann@example.com")).json()["families"][0]["id"] == fam["id"]
    assert client.get(f"{API}/me", headers=headers("bob@example.com")).json()["families"][0]["id"] == fam["id"]
    assert client.get(f"{ADMIN}/families/{fam['id']}", headers=admin).json()["members"][1]["signed_in"] is True


def test_people_lists_active_rosters_once(client, admin, headers):
    smiths, jones, gone = create(client, admin), create(client, admin, "Joneses"), create(client, admin, "Gone")
    client.get(f"{API}/me", headers=headers("ann@example.com", name="Ann"))
    for fam, emails in ((smiths, ["ann@example.com", "bob@example.com"]), (jones, ["ann@example.com"]),
                        (gone, ["zed@example.com"])):
        client.post(f"{ADMIN}/families/{fam['id']}/members", json={"emails": emails}, headers=admin)
    client.delete(f"{ADMIN}/families/{gone['id']}", headers=admin)
    assert client.get(f"{ADMIN}/people", headers=admin).json() == {"people": [
        {"email": "ann@example.com", "name": "Ann", "signed_in": True},
        {"email": "bob@example.com", "name": None, "signed_in": False},
    ]}


def test_detail_shows_kids_through_parents(app, client, admin, headers):
    fam = create(client, admin)
    client.post(f"{ADMIN}/families/{fam['id']}/members", json={"emails": ["ann@example.com"]}, headers=admin)
    client.get(f"{API}/me", headers=headers("ann@example.com"))
    client.get(f"{API}/me", headers=headers("zed@example.com"))
    with app.state.engine.begin() as conn:
        ann = conn.execute(sa.select(users.c.id).where(users.c.email == "ann@example.com")).scalar()
        zed = conn.execute(sa.select(users.c.id).where(users.c.email == "zed@example.com")).scalar()
        for name, manager, uid in (("Kip", "ann@example.com", ann), ("Other", "zed@example.com", zed)):
            kid = conn.execute(profiles.insert().values(display_name=name, kind="kid", created_by=uid)
                               ).inserted_primary_key[0]
            conn.execute(profile_managers.insert().values(profile_id=kid, email=manager, user_id=uid, added_by=uid))
    detail = client.get(f"{ADMIN}/families/{fam['id']}", headers=admin).json()
    assert [(k["name"], k["parents"]) for k in detail["kids"]] == [("Kip", ["ann@example.com"])]


def test_invite_toggle_and_rotate(client, admin, headers):
    fam = create(client, admin)
    old = token_of(fam)
    url = f"{ADMIN}/families/{fam['id']}/invite"

    r = client.post(url, json={"enabled": False}, headers=admin)
    assert r.json() == {"invite_url": fam["invite_url"], "invite_enabled": False}
    assert client.get(f"{API}/join/{old}").status_code == 404

    client.post(url, json={"enabled": True}, headers=admin)
    assert client.get(f"{API}/join/{old}").status_code == 200

    new = token_of(client.post(url, json={"rotate": True}, headers=admin).json())
    assert new != old and len(new) == 22
    assert client.get(f"{API}/join/{old}").status_code == 404
    assert client.post(f"{API}/join/{new}", headers=headers("bob@example.com")).status_code == 200
    assert client.post(url, json={}, headers=admin).json()["invite_url"] == f"/wishlists/join/{new}"


def test_remove_member_cleans_up_claims(app, client, admin, headers):
    fam = create(client, admin)
    client.post(f"{ADMIN}/families/{fam['id']}/members",
                json={"emails": ["ann@example.com", "bob@example.com", "new@example.com"]}, headers=admin)
    for email in ("ann@example.com", "bob@example.com"):
        client.get(f"{API}/me", headers=headers(email))
    with app.state.engine.begin() as conn:
        ann_p = conn.execute(sa.select(profiles.c.id).join(users, users.c.id == profiles.c.user_id)
                             .where(users.c.email == "ann@example.com")).scalar()
        bob = conn.execute(sa.select(users.c.id).where(users.c.email == "bob@example.com")).scalar()
        ids = []
        for purchased in (False, True):
            item = conn.execute(items.insert().values(profile_id=ann_p, season=2026, title="X", position=0)
                                ).inserted_primary_key[0]
            ids.append(conn.execute(claims.insert().values(
                item_id=item, recipient_profile_id=ann_p, giver_id=bob, season=2026,
                purchased_at=now_iso() if purchased else None)).inserted_primary_key[0])

    r = client.delete(f"{ADMIN}/families/{fam['id']}/members/BOB@example.com", headers=admin)
    assert r.status_code == 200
    assert "claim" not in r.text
    with app.state.engine.connect() as conn:
        assert set(conn.execute(sa.select(claims.c.id)).scalars()) == {ids[1]}
        assert sorted(conn.execute(sa.select(memberships.c.email)).scalars()) == ["ann@example.com", "new@example.com"]
    # Never-signed-in members can be removed too.
    assert client.delete(f"{ADMIN}/families/{fam['id']}/members/new@example.com", headers=admin).status_code == 200
    assert client.delete(f"{ADMIN}/families/{fam['id']}/members/new@example.com", headers=admin).status_code == 404


def test_admin_responses_never_mention_claims(app, client, admin, headers):
    fam = create(client, admin)
    client.post(f"{ADMIN}/families/{fam['id']}/members", json={"emails": ["ann@example.com"]}, headers=admin)
    client.get(f"{API}/me", headers=headers("ann@example.com"))
    bodies = [
        client.get(f"{ADMIN}/families", headers=admin).text,
        client.get(f"{ADMIN}/families/{fam['id']}", headers=admin).text,
        client.patch(f"{ADMIN}/families/{fam['id']}", json={"name": "S"}, headers=admin).text,
        client.post(f"{ADMIN}/families/{fam['id']}/invite", json={}, headers=admin).text,
        client.delete(f"{ADMIN}/families/{fam['id']}", headers=admin).text,
    ]
    for body in bodies:
        assert "claim" not in body.lower()
