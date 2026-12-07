import sqlalchemy as sa
from fastapi.testclient import TestClient

from app.db import families, memberships, migrate, now_iso, profile_managers, profiles, schema_version, users


def count(app, table, *where) -> int:
    with app.state.engine.connect() as conn:
        return conn.execute(sa.select(sa.func.count()).select_from(table).where(*where)).scalar()


def test_health(client):
    r = client.get("/wishlists/api/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_me_signed_out(client):
    body = client.get("/wishlists/api/me").json()
    assert body["signed_in"] is False
    assert body["login_url"] == "/auth/login?next=%2Fwishlists%2F"


def test_me_signed_out_with_empty_email_header(client):
    body = client.get("/wishlists/api/me", headers={"X-Auth-Request-Email": ""}).json()
    assert body["signed_in"] is False


def test_me_signed_in_creates_one_user_and_profile(app, client, headers):
    for _ in range(2):
        r = client.get("/wishlists/api/me", headers=headers(" Ann@Example.com ", name="Ann"))
        assert r.status_code == 200
    body = r.json()
    assert body["signed_in"] is True
    assert body["email"] == "ann@example.com"
    assert body["name"] == "Ann"
    assert body["profile"]["kind"] == "person"
    assert body["profile"]["name"] == "Ann"
    assert body["kids"] == [] and body["families"] == []
    assert count(app, users) == 1
    assert count(app, profiles) == 1


def test_percent_encoded_name_is_decoded(client, headers):
    body = client.get("/wishlists/api/me", headers=headers("zoe@example.com", name="Zoë O'Brien")).json()
    assert body["name"] == "Zoë O'Brien"


def test_admin_header(client, headers):
    assert client.get("/wishlists/api/me", headers=headers("a@example.com", admin=True)).json()["admin"] is True
    assert client.get("/wishlists/api/me", headers=headers("b@example.com", admin=False)).json()["admin"] is False


def test_waiting_rows_are_linked_on_first_sign_in(app, client, headers):
    now = now_iso()
    with app.state.engine.begin() as conn:
        creator = conn.execute(
            users.insert().values(email="mom@example.com", display_name="Mom")
        ).inserted_primary_key[0]
        fam = conn.execute(
            families.insert().values(name="Smiths", slug="smiths", invite_token="t" * 22)
        ).inserted_primary_key[0]
        conn.execute(memberships.insert().values(family_id=fam, email="kid@example.com", source="admin", joined_at=now))
        kid = conn.execute(
            profiles.insert().values(display_name="Baby", kind="kid", created_by=creator)
        ).inserted_primary_key[0]
        conn.execute(profile_managers.insert().values(profile_id=kid, email="kid@example.com", added_by=creator))

    body = client.get("/wishlists/api/me", headers=headers("Kid@example.com")).json()
    assert count(app, users) == 2
    assert body["families"] == [{"id": fam, "name": "Smiths"}]
    assert [k["name"] for k in body["kids"]] == ["Baby"]
    assert count(app, memberships, memberships.c.user_id.is_(None)) == 0
    assert count(app, profile_managers, profile_managers.c.user_id.is_(None)) == 0


def test_archived_family_not_listed(app, client, headers):
    client.get("/wishlists/api/me", headers=headers("ann@example.com"))
    with app.state.engine.begin() as conn:
        fam = conn.execute(
            families.insert().values(name="Old", slug="old", invite_token="o" * 22, archived_at=now_iso())
        ).inserted_primary_key[0]
        conn.execute(memberships.insert().values(family_id=fam, email="ann@example.com", source="admin"))
    assert client.get("/wishlists/api/me", headers=headers("ann@example.com")).json()["families"] == []


def test_write_without_same_origin_is_forbidden(client, headers):
    h = headers("ann@example.com")
    del h["Origin"]
    r = client.post("/wishlists/api/health", headers=h)
    assert r.status_code == 403
    assert r.json()["error"] == "bad_origin"

    r = client.post("/wishlists/api/health", headers={**h, "Origin": "https://evil.example"})
    assert r.status_code == 403

    r = client.post("/wishlists/api/health", headers={**h, "Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403

    # Same origin gets through the middleware (and then 405, since /health is GET only).
    assert client.post("/wishlists/api/health", headers=headers("ann@example.com")).status_code == 405
    assert client.post("/wishlists/api/health", headers={**h, "Sec-Fetch-Site": "same-origin"}).status_code == 405


def test_forwarded_proto_is_the_origin_scheme(client):
    h = {"Origin": "https://testserver", "X-Forwarded-Proto": "https"}
    assert client.post("/wishlists/api/health", headers=h).status_code == 405
    assert client.post("/wishlists/api/health", headers={"Origin": "https://testserver"}).status_code == 403


def test_errors_are_json(client):
    r = client.get("/wishlists/api/no-such-thing")
    assert r.status_code == 404
    assert r.json()["error"] == "not_found"
    r = client.delete("/wishlists/api/no-such-thing", headers={"Origin": "http://testserver"})
    assert r.status_code == 404


def test_dev_mode_only_when_set(make_app, headers):
    with TestClient(make_app()) as c:
        assert c.get("/wishlists/api/me").json()["signed_in"] is False

    with TestClient(make_app(dev_email="dev@example.com", dev_admin=True)) as c:
        body = c.get("/wishlists/api/me").json()
        assert body["signed_in"] is True
        assert body["email"] == "dev@example.com"
        assert body["admin"] is True
        # An empty email header means signed out, even in dev mode.
        assert c.get("/wishlists/api/me", headers={"X-Auth-Request-Email": ""}).json()["signed_in"] is False
        # A real header still wins over dev mode.
        assert c.get("/wishlists/api/me", headers=headers("ann@example.com")).json()["email"] == "ann@example.com"


def test_current_user_and_require_admin(make_app, headers):
    from fastapi import APIRouter, Depends

    from app.auth import User, current_user, require_admin

    app = make_app()
    extra = APIRouter(prefix="/wishlists/api")

    @extra.get("/whoami")
    def whoami(user: User = Depends(current_user)):
        return {"email": user.email}

    @extra.get("/admin-only")
    def admin_only(user: User = Depends(require_admin)):
        return {"ok": True}

    app.include_router(extra)
    with TestClient(app) as c:
        r = c.get("/wishlists/api/whoami")
        assert r.status_code == 401
        assert r.json()["error"] == "signed_out"
        assert c.get("/wishlists/api/whoami", headers=headers("ann@example.com")).json() == {"email": "ann@example.com"}
        assert c.get("/wishlists/api/admin-only", headers=headers("ann@example.com")).status_code == 403
        assert c.get("/wishlists/api/admin-only", headers=headers("ann@example.com", admin=True)).status_code == 200


def test_coming_soon_page(client):
    r = client.get("/wishlists/")
    assert r.status_code == 200
    assert "Xmas Wishlists is coming soon" in r.text
    r = client.get("/wishlists", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/wishlists/"


def test_spa_served_when_built(tmp_path):
    from app.config import Settings
    from app.main import create_app

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id=root></div>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'spa.db'}"), web_dist=dist)
    with TestClient(app) as c:
        assert c.get("/wishlists/assets/app.js").text == "console.log(1)"
        assert c.get("/wishlists/").text == "<div id=root></div>"
        assert c.get("/wishlists/family/smiths").text == "<div id=root></div>"
        assert c.get("/wishlists/api/nope").status_code == 404
        assert c.post("/wishlists/api/nope", headers={"Origin": "http://testserver"}).status_code == 404
        assert c.get("/wishlists/api/health").json() == {"ok": True}


def test_spa_shell_is_not_cached(tmp_path):
    """The shell must revalidate: a cached copy hides nginx's "No access" page and outlives a deploy's assets."""
    from app.config import Settings
    from app.main import create_app

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id=root></div>")
    (dist / "favicon.svg").write_text("<svg/>")
    (dist / "assets" / "app-abc123.js").write_text("console.log(1)")
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path / 'spa.db'}"), web_dist=dist)
    with TestClient(app) as c:
        for path in ("/wishlists/", "/wishlists/p/1", "/wishlists/favicon.svg"):
            r = c.get(path)
            assert r.status_code == 200 and r.headers.get("cache-control") == "no-cache", path
        r = c.get("/wishlists/assets/app-abc123.js")
        assert r.status_code == 200 and "no-cache" not in r.headers.get("cache-control", "")


def test_long_header_name_is_trimmed(client, headers):
    body = client.get("/wishlists/api/me", headers=headers("long@example.com", name="x" * 500)).json()
    assert len(body["profile"]["name"]) == 200


def test_migrate_twice_is_a_no_op(app, client):
    engine = app.state.engine  # the client already ran migrate at startup
    assert migrate(engine) == 2
    assert migrate(engine) == 2
    assert count(app, schema_version) == 2
