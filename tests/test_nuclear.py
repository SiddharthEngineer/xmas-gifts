"""Nuclear families (plan wishlists-13): migration, kid management through a household, and the admin API."""

import sqlalchemy as sa

from app.db import make_engine, metadata, migrate, now_iso, schema_version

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
