import sqlalchemy as sa

from app.db import claims, families, items, memberships, now_iso, profiles, users

API = "/wishlists/api"
TOKEN = "smiths-token-xxxxxxxxx"


def make_family(app, name="Smiths", token=TOKEN, **values) -> int:
    with app.state.engine.begin() as conn:
        return conn.execute(
            families.insert().values(name=name, slug=name.lower(), invite_token=token, **values)
        ).inserted_primary_key[0]


def sign_in(client, headers, email, name="Test") -> dict:
    return client.get(f"{API}/me", headers=headers(email, name=name)).json()


def member_emails(app, family_id) -> list[str]:
    with app.state.engine.connect() as conn:
        return sorted(conn.execute(
            sa.select(memberships.c.email).where(memberships.c.family_id == family_id)).scalars())


def test_join_preview_signed_out(app, client, headers):
    fam = make_family(app)
    sign_in(client, headers, "ann@example.com", "Ann")
    with app.state.engine.begin() as conn:
        conn.execute(memberships.insert().values(family_id=fam, email="ann@example.com", source="admin",
                                                 user_id=sa.select(users.c.id).scalar_subquery()))
        conn.execute(memberships.insert().values(family_id=fam, email="waiting@example.com", source="admin"))
    r = client.get(f"{API}/join/{TOKEN}")
    assert r.status_code == 200
    # Only signed-in members' names; never emails.
    assert r.json() == {"family": {"name": "Smiths", "members": ["Ann"]}, "member": False}
    assert "example.com" not in r.text


def test_join_and_rejoin(app, client, headers):
    fam = make_family(app)
    h = headers("bob@example.com", name="Bob")
    assert client.get(f"{API}/join/{TOKEN}", headers=h).json()["member"] is False

    r = client.post(f"{API}/join/{TOKEN}", headers=h)
    assert r.status_code == 200
    assert r.json() == {"family": {"id": fam, "name": "Smiths"}, "member": True, "joined": True}
    assert client.post(f"{API}/join/{TOKEN}", headers=h).json()["joined"] is False
    assert member_emails(app, fam) == ["bob@example.com"]

    with app.state.engine.connect() as conn:
        row = conn.execute(sa.select(memberships)).mappings().one()
    assert row["source"] == "link" and row["user_id"] is not None
    assert client.get(f"{API}/join/{TOKEN}", headers=h).json()["member"] is True
    assert client.get(f"{API}/me", headers=h).json()["families"] == [{"id": fam, "name": "Smiths"}]


def test_join_needs_sign_in(app, client):
    make_family(app)
    r = client.post(f"{API}/join/{TOKEN}", headers={"Origin": "http://testserver"})
    assert r.status_code == 401


def test_bad_links_are_the_same_404(app, client, headers):
    make_family(app, "Off", token="disabled-token-xxxxxxx", invite_enabled=False)
    make_family(app, "Gone", token="archived-token-xxxxxxx", archived_at=now_iso())
    h = headers("bob@example.com")
    bodies = set()
    for token in ("unknown-token-xxxxxxxx", "disabled-token-xxxxxxx", "archived-token-xxxxxxx"):
        for method in ("get", "post"):
            r = getattr(client, method)(f"{API}/join/{token}", headers=h)
            assert r.status_code == 404, (token, method)
            bodies.add(r.text)
    assert len(bodies) == 1
    with app.state.engine.connect() as conn:
        assert conn.execute(sa.select(sa.func.count()).select_from(memberships)).scalar() == 0


def test_rotated_link_404(app, client, headers):
    fam = make_family(app)
    with app.state.engine.begin() as conn:
        conn.execute(families.update().where(families.c.id == fam).values(invite_token="new-token-xxxxxxxxxxxx"))
    assert client.post(f"{API}/join/{TOKEN}", headers=headers("bob@example.com")).status_code == 404
    assert client.post(f"{API}/join/new-token-xxxxxxxxxxxx", headers=headers("bob@example.com")).status_code == 200


def test_join_is_rate_limited(app, client, headers):
    make_family(app)
    h = headers("bob@example.com")
    for _ in range(10):
        assert client.post(f"{API}/join/unknown-token-xxxxxxxx", headers=h).status_code == 404
    r = client.post(f"{API}/join/{TOKEN}", headers=h)
    assert r.status_code == 429
    assert r.json()["error"] == "too_many_attempts"
    # Per user: someone else is unaffected.
    assert client.post(f"{API}/join/{TOKEN}", headers=headers("cat@example.com")).status_code == 200


def test_leave(app, client, headers):
    fam = make_family(app)
    h = headers("bob@example.com")
    client.post(f"{API}/join/{TOKEN}", headers=h)
    r = client.delete(f"{API}/families/{fam}/membership", headers=h)
    assert r.status_code == 200
    assert r.json()["left"] is True
    assert member_emails(app, fam) == []
    assert client.delete(f"{API}/families/{fam}/membership", headers=h).status_code == 404
    assert client.delete(f"{API}/families/999/membership", headers=h).status_code == 404


def test_leave_cleanup_keeps_purchased_claims(app, client, headers):
    """Bob shares Smiths with Ann and Joneses with Cat. Leaving Smiths drops his unpurchased claim on Ann and keeps
    the purchased one; his claim on Cat (still visible) stays."""
    smiths = make_family(app)
    joneses = make_family(app, "Joneses", token="joneses-token-xxxxxxxx")
    hb = headers("bob@example.com")
    for email, token in (("ann@example.com", TOKEN), ("bob@example.com", TOKEN),
                         ("bob@example.com", "joneses-token-xxxxxxxx"), ("cat@example.com", "joneses-token-xxxxxxxx")):
        assert client.post(f"{API}/join/{token}", headers=headers(email)).status_code == 200
    with app.state.engine.begin() as conn:
        uid = {e: conn.execute(sa.select(users.c.id).where(users.c.email == f"{e}@example.com")).scalar()
               for e in ("ann", "bob", "cat")}
        pid = {e: conn.execute(sa.select(profiles.c.id).where(profiles.c.user_id == uid[e])).scalar()
               for e in ("ann", "cat")}

        def claim(recipient, title, purchased=False):
            item = conn.execute(items.insert().values(
                profile_id=pid[recipient], season=2026, title=title, position=0)).inserted_primary_key[0]
            return conn.execute(claims.insert().values(
                item_id=item, recipient_profile_id=pid[recipient], giver_id=uid["bob"], season=2026,
                purchased_at=now_iso() if purchased else None)).inserted_primary_key[0]

        dropped = claim("ann", "Socks")
        kept_purchased = claim("ann", "Book", purchased=True)
        kept_visible = claim("cat", "Mug")

    r = client.delete(f"{API}/families/{smiths}/membership", headers=hb)
    assert r.status_code == 200
    assert r.json() == {"left": True}
    with app.state.engine.connect() as conn:
        left = set(conn.execute(sa.select(claims.c.id)).scalars())
    assert left == {kept_purchased, kept_visible}
    assert dropped not in left
    assert member_emails(app, joneses) == ["bob@example.com", "cat@example.com"]


def _claim_on(app, giver_email, recipient_email, purchased=False) -> int:
    with app.state.engine.begin() as conn:
        giver = conn.execute(sa.select(users.c.id).where(users.c.email == giver_email)).scalar()
        recipient = conn.execute(sa.select(profiles.c.id).join(users, users.c.id == profiles.c.user_id)
                                 .where(users.c.email == recipient_email)).scalar()
        item = conn.execute(items.insert().values(profile_id=recipient, season=2026, title="X", position=0)
                            ).inserted_primary_key[0]
        return conn.execute(claims.insert().values(
            item_id=item, recipient_profile_id=recipient, giver_id=giver, season=2026,
            purchased_at=now_iso() if purchased else None)).inserted_primary_key[0]


def _claim_ids(app) -> set[int]:
    with app.state.engine.connect() as conn:
        return set(conn.execute(sa.select(claims.c.id)).scalars())


def test_leave_also_drops_others_stranded_claims_on_your_list(app, client, headers):
    """When Ann leaves, Bob's unpurchased claim on Ann's list goes (he can't reach it any more) and the response
    says nothing about it."""
    fam = make_family(app)
    for email in ("ann@example.com", "bob@example.com"):
        client.post(f"{API}/join/{TOKEN}", headers=headers(email))
    dropped = _claim_on(app, "bob@example.com", "ann@example.com")
    kept = _claim_on(app, "bob@example.com", "ann@example.com", purchased=True)
    r = client.delete(f"{API}/families/{fam}/membership", headers=headers("ann@example.com"))
    assert r.json() == {"left": True}
    assert _claim_ids(app) == {kept}
    assert dropped not in _claim_ids(app)


def test_archiving_a_family_cleans_up_claims(app, client, headers):
    fam = make_family(app)
    for email in ("ann@example.com", "bob@example.com"):
        client.post(f"{API}/join/{TOKEN}", headers=headers(email))
    _claim_on(app, "bob@example.com", "ann@example.com")
    kept = _claim_on(app, "ann@example.com", "bob@example.com", purchased=True)
    r = client.delete(f"/wishlists/api/admin/families/{fam}", headers=headers("boss@example.com", admin=True))
    assert r.status_code == 200
    assert _claim_ids(app) == {kept}
