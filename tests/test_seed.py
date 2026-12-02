import sqlalchemy as sa

from app.config import Settings
from app.db import claims, families, items, make_engine, memberships, profile_managers, profiles, users
from scripts.seed_demo import main

TABLES = (users, profiles, profile_managers, families, memberships, items, claims)


def _counts(url: str) -> dict[str, int]:
    engine = make_engine(url)
    with engine.connect() as conn:
        counts = {t.name: conn.execute(sa.select(sa.func.count()).select_from(t)).scalar() for t in TABLES}
    engine.dispose()
    return counts


def test_seed_is_idempotent_and_only_touches_demo_family(tmp_path, client, headers, capsys):
    # An existing family with a member, created through the app, must come through untouched.
    admin = headers("admin@example.com", "Admin", admin=True)
    fam = client.post("/wishlists/api/admin/families", json={"name": "Smiths"}, headers=admin).json()
    client.post(f"/wishlists/api/admin/families/{fam['id']}/members", json={"emails": ["sam@example.com"]},
                headers=admin)
    url = client.app.state.settings.database_url
    before = client.get(f"/wishlists/api/admin/families/{fam['id']}", headers=admin).json()

    settings = Settings(database_url=url)
    assert main(["--member", "Me@Example.com"], settings=settings) == 0
    first = _counts(url)
    out = capsys.readouterr().out
    assert "created family Demo Family" in out and "created kid Demo Kid" in out

    assert main(["--member", "me@example.com"], settings=settings) == 0
    assert _counts(url) == first
    assert "Nothing to do" in capsys.readouterr().out

    assert client.get(f"/wishlists/api/admin/families/{fam['id']}", headers=admin).json() == before
    engine = make_engine(url)
    with engine.connect() as conn:
        demo = conn.execute(sa.select(families.c.id).where(families.c.name == "Demo Family")).scalar_one()
        emails = set(conn.execute(sa.select(memberships.c.email).where(memberships.c.family_id == demo)).scalars())
        stages = conn.execute(sa.select(claims.c.purchased_at.is_not(None), claims.c.delivered_at.is_not(None))).all()
        per_profile = conn.execute(
            sa.select(sa.func.count()).select_from(items).group_by(items.c.profile_id)).scalars().all()
    engine.dispose()
    assert emails == {"me@example.com", "demo.ana@example.com", "demo.ben@example.com", "demo.cara@example.com"}
    assert (True, True) in stages and (True, False) in stages
    assert len(per_profile) == 4 and all(3 <= n <= 5 for n in per_profile)

    # The signed-in member sees the demo people on their dashboard.
    names = {p["name"] for p in client.get("/wishlists/api/dashboard", headers=headers("me@example.com")).json()["people"]}
    assert {"Ana Demo", "Ben Demo", "Cara Demo", "Demo Kid"} <= names
