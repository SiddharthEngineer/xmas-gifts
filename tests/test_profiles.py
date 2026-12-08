import sqlalchemy as sa

from app.db import claims, families, items, memberships, profile_managers, profiles, users

API = "/wishlists/api"


def sign_in(client, headers, email, name="Test") -> dict:
    return client.get(f"{API}/me", headers=headers(email, name=name)).json()


def family_of(app, *emails, name="Smiths") -> int:
    """A family whose members are these (already signed-in) users."""
    with app.state.engine.begin() as conn:
        fam = conn.execute(families.insert().values(
            name=name, slug=name.lower(), invite_token=f"tok-{name}")).inserted_primary_key[0]
        for email in emails:
            uid = conn.execute(sa.select(users.c.id).where(users.c.email == email)).scalar_one()
            conn.execute(memberships.insert().values(family_id=fam, email=email, user_id=uid, source="admin"))
    return fam


def make_kid(client, headers, email="ann@example.com", name="Tim") -> int:
    r = client.post(f"{API}/profiles", json={"name": name}, headers=headers(email, admin=True))
    assert r.status_code == 201, r.text
    return r.json()["profile"]["id"]


def test_kid_create_rename_delete(app, client, headers):
    ann = headers("ann@example.com")
    sign_in(client, headers, "ann@example.com", "Ann")
    kid = make_kid(client, headers)
    me = client.get(f"{API}/me", headers=ann).json()
    assert [(k["id"], k["name"]) for k in me["kids"]] == [(kid, "Tim")]

    r = client.patch(f"{API}/profiles/{kid}", json={"name": " Timmy ", "note": "Size 8",
                                                     "avatar_url": "https://x.example.com/a.png"}, headers=ann)
    assert r.status_code == 200
    assert r.json()["profile"] == {"id": kid, "name": "Timmy", "kind": "kid", "note": "Size 8",
                                   "avatar_url": "https://x.example.com/a.png"}
    assert client.patch(f"{API}/profiles/{kid}", json={"avatar_url": ""}, headers=ann).json()["profile"][
        "avatar_url"] is None
    for bad in ({"name": ""}, {"name": "x" * 61}, {"note": "x" * 1001}, {"avatar_url": "javascript:alert(1)"},
                {"name": None}):
        r = client.patch(f"{API}/profiles/{kid}", json=bad, headers=ann)
        assert r.status_code == 422, bad
        assert r.json()["error"] == "invalid"
    assert client.post(f"{API}/profiles", json={"name": " "},
                       headers=headers("ann@example.com", admin=True)).status_code == 422

    item = client.post(f"{API}/profiles/{kid}/items", json={"title": "Bike"}, headers=ann).json()["id"]
    with app.state.engine.begin() as conn:
        conn.execute(claims.insert().values(item_id=item, recipient_profile_id=kid, giver_id=1, season=2026))
    assert client.delete(f"{API}/profiles/{kid}", headers=ann).json() == {"deleted": kid}
    # Soft delete: the claim stays so its giver can be told the item went away; the item isn't marked edited.
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(claims)).scalar() == 1
        assert conn.execute(sa.select(items.c.edited_at).where(items.c.id == item)).scalar() is None
    assert client.get(f"{API}/profiles/{kid}", headers=ann).status_code == 404
    assert client.get(f"{API}/me", headers=ann).json()["kids"] == []
    with app.state.engine.connect() as conn:
        assert set(conn.execute(sa.select(items.c.status).where(items.c.profile_id == kid)).scalars()) == {"deleted"}


def test_non_admin_cannot_create_a_kid(app, client, headers):
    """Plan wishlists-18: kids are created only by the admin; a signed-in parent's direct call is refused."""
    sign_in(client, headers, "ann@example.com", "Ann")
    r = client.post(f"{API}/profiles", json={"name": "Tim"}, headers=headers("ann@example.com"))
    assert r.status_code == 403
    assert r.json()["error"] == "forbidden"
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(profiles).where(profiles.c.kind == "kid")).scalar() == 0
        assert conn.execute(sa.select(sa.func.count()).select_from(profile_managers)).scalar() == 0
    assert client.get(f"{API}/me", headers=headers("ann@example.com")).json()["kids"] == []
    # The admin still can, becoming the kid's first manager.
    kid = make_kid(client, headers)
    assert [k["id"] for k in client.get(f"{API}/me", headers=headers("ann@example.com")).json()["kids"]] == [kid]


def test_person_profile_cannot_be_deleted_or_managed(client, headers):
    ann = headers("ann@example.com")
    me = sign_in(client, headers, "ann@example.com")
    pid = me["profile"]["id"]
    assert client.delete(f"{API}/profiles/{pid}", headers=ann).status_code == 404
    assert client.get(f"{API}/profiles/{pid}/managers", headers=ann).status_code == 404
    assert client.patch(f"{API}/profiles/{pid}", json={"name": "Annie"}, headers=ann).json()["profile"]["name"] \
        == "Annie"


def test_co_manager_pending_then_linked_and_removed(app, client, headers):
    ann, bob = headers("ann@example.com"), headers("bob@example.com")
    sign_in(client, headers, "ann@example.com", "Ann")
    kid = make_kid(client, headers)
    # Bob hasn't signed in yet: pending, and he can't see the kid.
    r = client.post(f"{API}/profiles/{kid}/managers", json={"email": " Bob@Example.com "}, headers=ann)
    assert r.status_code == 200
    assert r.json()["managers"] == [
        {"email": "ann@example.com", "name": "Ann", "signed_in": True},
        {"email": "bob@example.com", "name": None, "signed_in": False},
    ]
    assert client.post(f"{API}/profiles/{kid}/managers", json={"email": "nope"}, headers=ann).status_code == 422
    # Adding twice is a no-op.
    assert len(client.post(f"{API}/profiles/{kid}/managers", json={"email": "bob@example.com"},
                           headers=ann).json()["managers"]) == 2

    # A pending manager doesn't count: Ann is still the last one.
    r = client.delete(f"{API}/profiles/{kid}/managers/ann@example.com", headers=ann)
    assert r.status_code == 409 and r.json()["error"] == "last_manager"

    # Bob signs in and is linked: now he can edit the kid.
    sign_in(client, headers, "bob@example.com", "Bob")
    assert [k["id"] for k in client.get(f"{API}/me", headers=bob).json()["kids"]] == [kid]
    assert client.get(f"{API}/profiles/{kid}?view=owner", headers=bob).json()["can_edit"] is True

    r = client.delete(f"{API}/profiles/{kid}/managers/ANN@example.com", headers=bob)
    assert r.status_code == 200
    assert [m["email"] for m in r.json()["managers"]] == ["bob@example.com"]
    assert client.get(f"{API}/profiles/{kid}", headers=ann).status_code == 404
    r = client.delete(f"{API}/profiles/{kid}/managers/bob@example.com", headers=bob)
    assert r.status_code == 409
    assert client.delete(f"{API}/profiles/{kid}/managers/zed@example.com", headers=bob).status_code == 404


def test_removing_a_manager_drops_unpurchased_claims_of_givers_who_lose_the_kid(app, client, headers):
    for email in ("ann@example.com", "bob@example.com", "gran@example.com"):
        sign_in(client, headers, email)
    kid = make_kid(client, headers)
    client.post(f"{API}/profiles/{kid}/managers", json={"email": "bob@example.com"}, headers=headers("ann@example.com"))
    family_of(app, "bob@example.com", "gran@example.com")  # Gran sees the kid only through Bob
    item = client.post(f"{API}/profiles/{kid}/items", json={"title": "Kite"},
                       headers=headers("ann@example.com")).json()["id"]
    with app.state.engine.begin() as conn:
        gran = conn.execute(sa.select(users.c.id).where(users.c.email == "gran@example.com")).scalar_one()
        conn.execute(claims.insert().values(item_id=item, recipient_profile_id=kid, giver_id=gran, season=2026))
    client.delete(f"{API}/profiles/{kid}/managers/bob@example.com", headers=headers("ann@example.com"))
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(claims)).scalar() == 0
        assert conn.execute(sa.select(sa.func.count()).select_from(profile_managers)).scalar() == 1


def test_stranger_and_viewer_get_404(app, client, headers):
    sign_in(client, headers, "ann@example.com")
    sign_in(client, headers, "cat@example.com")
    zed = headers("zed@example.com")
    sign_in(client, headers, "zed@example.com")
    kid = make_kid(client, headers)
    family_of(app, "ann@example.com", "cat@example.com")
    cat = headers("cat@example.com")
    ann_pid = client.get(f"{API}/me", headers=headers("ann@example.com")).json()["profile"]["id"]

    for pid in (kid, ann_pid, 9999):
        for method, path, body in [
            ("GET", f"/profiles/{pid}", None),
            ("GET", f"/profiles/{pid}?view=owner", None),
            ("PATCH", f"/profiles/{pid}", {"name": "X"}),
            ("DELETE", f"/profiles/{pid}", None),
            ("GET", f"/profiles/{pid}/managers", None),
            ("POST", f"/profiles/{pid}/managers", {"email": "zed@example.com"}),
            ("DELETE", f"/profiles/{pid}/managers/ann@example.com", None),
        ]:
            kwargs = {"json": body} if body is not None else {}
            r = client.request(method, f"{API}{path}", headers=zed, **kwargs)
            assert r.status_code == 404, (method, path)
            assert r.json()["error"] == "not_found"
    # Cat shares a family: she can view, but not edit or see the owner view.
    assert client.get(f"{API}/profiles/{kid}", headers=cat).json()["can_edit"] is False
    assert client.get(f"{API}/profiles/{kid}?view=owner", headers=cat).status_code == 404
    assert client.patch(f"{API}/profiles/{kid}", json={"name": "X"}, headers=cat).status_code == 404
    assert client.get(f"{API}/profiles/{kid}/managers", headers=cat).status_code == 404
    assert client.get(f"{API}/profiles/{kid}?view=bogus", headers=cat).status_code == 422


def test_signed_out_gets_401(client):
    assert client.get(f"{API}/profiles/1").status_code == 401
    assert client.post(f"{API}/profiles", json={"name": "Tim"},
                       headers={"Origin": "http://testserver"}).status_code == 401


def test_admin_overview(app, client, headers):
    sign_in(client, headers, "ann@example.com", "Ann")
    sign_in(client, headers, "bob@example.com", "Bob")
    kid = make_kid(client, headers, name="Aaron")
    gone = make_kid(client, headers, name="Gone")
    family_of(app, "ann@example.com", name="Smiths")
    family_of(app, "ann@example.com", "bob@example.com", name="Joneses")
    ann = headers("ann@example.com")
    for title in ("A", "B", "C"):
        client.post(f"{API}/profiles/{kid}/items", json={"title": title}, headers=ann)
    doomed = client.post(f"{API}/profiles/{kid}/items", json={"title": "D"}, headers=ann).json()["id"]
    client.delete(f"{API}/items/{doomed}", headers=ann)
    client.delete(f"{API}/profiles/{gone}", headers=ann)
    with app.state.engine.begin() as conn:
        conn.execute(items.insert().values(profile_id=kid, season=2019, title="Old", position=9))
        conn.execute(claims.insert().values(item_id=1, recipient_profile_id=kid, giver_id=2, season=2026))

    r = client.get(f"{API}/admin/overview", headers=headers("boss@example.com", name="Boss", admin=True))
    assert r.status_code == 200
    body = r.json()
    assert "claim" not in r.text
    assert [(p["name"], p["kind"], p["families"], p["item_count"]) for p in body["profiles"]] == [
        ("Aaron", "kid", ["Joneses", "Smiths"], 3),
        ("Ann", "person", ["Joneses", "Smiths"], 0),
        ("Bob", "person", ["Joneses"], 0),
        ("Boss", "person", [], 0),
    ]
