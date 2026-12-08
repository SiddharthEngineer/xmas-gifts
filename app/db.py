"""Tables, engine and migrations (design.md §2 and §4). SQLAlchemy Core only.

Timestamps are ISO-8601 UTC text so sqlite and Postgres behave the same. Schema changes are appended to MIGRATIONS;
never edit one that has been released. Migration 1 is `metadata.create_all`, so a fresh database already has every
column `metadata` describes: later migrations that alter a table must check first (e.g. `sa.inspect(conn)`) and
skip what already exists.
"""

import time
from collections.abc import Callable
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError, OperationalError

metadata = sa.MetaData()


def now_iso() -> str:
    """The current UTC time as ISO-8601 text, to the second."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


users = sa.Table(
    "users",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("email", sa.String(320), nullable=False, unique=True),
    sa.Column("google_sub", sa.String(255)),
    sa.Column("display_name", sa.String(200), nullable=False, server_default=""),
    sa.Column("created_at", sa.Text, nullable=False, default=now_iso),
    sa.Column("last_seen_at", sa.Text, nullable=False, default=now_iso),
)

profiles = sa.Table(
    "profiles",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), unique=True),
    sa.Column("display_name", sa.String(200), nullable=False),
    sa.Column("avatar_url", sa.Text),
    sa.Column("note", sa.Text, nullable=False, server_default=""),
    sa.Column("kind", sa.String(16), nullable=False),
    sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("created_at", sa.Text, nullable=False, default=now_iso),
    sa.Column("reviewed_season", sa.Integer),
    # Kids only: the household (nuclear family) the kid belongs to; its adults manage the kid too (§5).
    sa.Column("nuclear_family_id", sa.Integer, sa.ForeignKey("nuclear_families.id", ondelete="SET NULL")),
    sa.CheckConstraint("kind IN ('person', 'kid')", name="ck_profiles_kind"),
)

profile_managers = sa.Table(
    "profile_managers",
    metadata,
    sa.Column("profile_id", sa.Integer, sa.ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("email", sa.String(320), primary_key=True),
    sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
    sa.Column("added_by", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("added_at", sa.Text, nullable=False, default=now_iso),
    sa.Index("ix_profile_managers_user_id", "user_id"),
)

families = sa.Table(
    "families",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("name", sa.String(200), nullable=False),
    sa.Column("slug", sa.String(200), nullable=False, unique=True),
    sa.Column("invite_token", sa.String(64), nullable=False, unique=True),
    sa.Column("invite_enabled", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.Column("created_at", sa.Text, nullable=False, default=now_iso),
    sa.Column("archived_at", sa.Text),
)

memberships = sa.Table(
    "memberships",
    metadata,
    sa.Column("family_id", sa.Integer, sa.ForeignKey("families.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("email", sa.String(320), primary_key=True),
    sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
    sa.Column("source", sa.String(16), nullable=False),
    sa.Column("joined_at", sa.Text, nullable=False, default=now_iso),
    sa.CheckConstraint("source IN ('admin', 'link')", name="ck_memberships_source"),
    sa.Index("ix_memberships_user_id", "user_id"),
)

# A nuclear family is a household that gives gifts together (§5); `families` above stay the extended families that
# decide visibility. The email primary key keeps each person in at most one nuclear family.
nuclear_families = sa.Table(
    "nuclear_families",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("name", sa.String(200), nullable=False),
    sa.Column("created_at", sa.Text, nullable=False, default=now_iso),
    # The family dashboard the household was created in or attached to (plan wishlists-15). Placement only: it changes
    # no membership, visibility or claim sharing.
    sa.Column("admin_family_id", sa.Integer, sa.ForeignKey("families.id", ondelete="SET NULL")),
)

nuclear_members = sa.Table(
    "nuclear_members",
    metadata,
    sa.Column(
        "nuclear_family_id", sa.Integer, sa.ForeignKey("nuclear_families.id", ondelete="CASCADE"), nullable=False
    ),
    sa.Column("email", sa.String(320), primary_key=True),
    sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
    sa.Column("added_at", sa.Text, nullable=False, default=now_iso),
    sa.Index("ix_nuclear_members_family_id", "nuclear_family_id"),
    sa.Index("ix_nuclear_members_user_id", "user_id"),
)

items = sa.Table(
    "items",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("profile_id", sa.Integer, sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False),
    sa.Column("season", sa.Integer, nullable=False),
    sa.Column("title", sa.String(300), nullable=False),
    sa.Column("description", sa.Text, nullable=False, server_default=""),
    sa.Column("url", sa.Text),
    sa.Column("price_cents", sa.Integer),
    sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
    sa.Column("image_url", sa.Text),
    sa.Column("quantity", sa.Integer, nullable=False, server_default="1"),
    sa.Column("most_wanted", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column("position", sa.Integer, nullable=False),
    sa.Column("status", sa.String(16), nullable=False, server_default="active"),
    sa.Column("created_at", sa.Text, nullable=False, default=now_iso),
    sa.Column("edited_at", sa.Text),
    sa.CheckConstraint("status IN ('active', 'pending_review', 'deleted')", name="ck_items_status"),
    sa.Index("ix_items_profile_id", "profile_id"),
)

claims = sa.Table(
    "claims",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("item_id", sa.Integer, sa.ForeignKey("items.id", ondelete="SET NULL")),
    sa.Column(
        "recipient_profile_id", sa.Integer, sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    ),
    sa.Column("giver_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    sa.Column("season", sa.Integer, nullable=False),
    sa.Column("custom_title", sa.String(300)),
    sa.Column("custom_url", sa.Text),
    sa.Column("price_cents", sa.Integer),
    sa.Column("claimed_at", sa.Text, nullable=False, default=now_iso),
    sa.Column("purchased_at", sa.Text),
    sa.Column("shipped_at", sa.Text),
    sa.Column("delivered_at", sa.Text),
    sa.Column("closed", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Index("ix_claims_item_id", "item_id"),
    sa.Index("ix_claims_giver_id", "giver_id"),
    # One open claim per item. Both sqlite and Postgres support partial indexes.
    sa.Index(
        "uq_claims_open_item",
        "item_id",
        unique=True,
        sqlite_where=sa.text("item_id IS NOT NULL AND NOT closed"),
        postgresql_where=sa.text("item_id IS NOT NULL AND NOT closed"),
    ),
)

ignores = sa.Table(
    "ignores",
    metadata,
    sa.Column("giver_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    sa.Column(
        "recipient_profile_id", sa.Integer, sa.ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    ),
    sa.Column("season", sa.Integer, primary_key=True),
)

schema_version = sa.Table(
    "schema_version",
    metadata,
    sa.Column("version", sa.Integer, primary_key=True),
    sa.Column("applied_at", sa.Text, nullable=False),
)


def _m001_initial(conn: Connection) -> None:
    metadata.create_all(conn)


def _m002_nuclear_families(conn: Connection) -> None:
    # A database created after this change already has all of it (from _m001's create_all), so add only what's missing.
    nuclear_families.create(conn, checkfirst=True)
    nuclear_members.create(conn, checkfirst=True)
    columns = {c["name"] for c in sa.inspect(conn).get_columns("profiles")}
    if "nuclear_family_id" not in columns:
        conn.execute(sa.text(
            "ALTER TABLE profiles ADD COLUMN nuclear_family_id INTEGER "
            "REFERENCES nuclear_families(id) ON DELETE SET NULL"
        ))


def _m003_nuclear_admin_family(conn: Connection) -> None:
    columns = {c["name"] for c in sa.inspect(conn).get_columns("nuclear_families")}
    if "admin_family_id" not in columns:
        conn.execute(sa.text(
            "ALTER TABLE nuclear_families ADD COLUMN admin_family_id INTEGER "
            "REFERENCES families(id) ON DELETE SET NULL"
        ))


MIGRATIONS: list[Callable[[Connection], None]] = [
    _m001_initial,
    _m002_nuclear_families,
    _m003_nuclear_admin_family,
]

# Arbitrary constant key for pg_advisory_xact_lock, so two workers starting together don't race.
_MIGRATE_LOCK_KEY = 0x57495348  # "WISH"


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        engine = sa.create_engine(url, connect_args={"check_same_thread": False})

        @sa.event.listens_for(engine, "connect")
        def _sqlite_connect(dbapi_conn, _record):
            # Let SQLAlchemy emit BEGIN itself (below) so DDL is transactional too, and keep sqlite as strict as
            # Postgres about foreign keys.
            dbapi_conn.isolation_level = None
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        @sa.event.listens_for(engine, "begin")
        def _sqlite_begin(conn):
            conn.exec_driver_sql("BEGIN")

        return engine
    return sa.create_engine(url, pool_pre_ping=True)


def migrate(engine: Engine) -> int:
    """Apply pending migrations in one transaction; return the schema version afterwards."""
    for attempt in range(3):
        try:
            return _migrate_once(engine)
        except (IntegrityError, OperationalError):
            # sqlite has no advisory lock: two workers starting together can collide; the loser retries and finds the
            # winner's version. Postgres serializes on the lock, so an error there is real.
            if engine.dialect.name != "sqlite" or attempt == 2:
                raise
            time.sleep(0.5)
    raise AssertionError("unreachable")


def _migrate_once(engine: Engine) -> int:
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(sa.text("SELECT pg_advisory_xact_lock(:k)"), {"k": _MIGRATE_LOCK_KEY})
        schema_version.create(conn, checkfirst=True)
        current = conn.execute(sa.select(sa.func.max(schema_version.c.version))).scalar() or 0
        for version, migration in enumerate(MIGRATIONS, start=1):
            if version <= current:
                continue
            migration(conn)
            conn.execute(schema_version.insert().values(version=version, applied_at=now_iso()))
            current = version
        return current
