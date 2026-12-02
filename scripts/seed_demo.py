"""Fill a database with a demo family so every screen has something to show (plan wishlists-10, Task 3).

    python -m scripts.seed_demo --member you@example.com [--member other@example.com ...]

Runs against `WISHLISTS_DATABASE_URL` (inside the `wishlists` container: its own database). Idempotent, and it only
ever touches the family named "Demo Family" and the fake `demo.*@example.com` people it creates.
"""

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):  # `python scripts/seed_demo.py`
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.engine import Connection, Engine  # noqa: E402

from app.admin import EMAIL_RE, _new_token, _unique_slug  # noqa: E402
from app.auth import normalize_email  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import (  # noqa: E402
    claims, families, items, make_engine, memberships, migrate, now_iso, profile_managers, profiles, users,
)
from app.seasons import current_season  # noqa: E402

FAMILY = "Demo Family"
KID = "Demo Kid"

# (email, name, note, items: (title, price in cents, url path, most wanted))
PEOPLE = [
    ("demo.ana@example.com", "Ana Demo", "Anything for the garden or the kitchen.", [
        ("Cast iron skillet, 10 inch", 3499, "skillet", True),
        ("Kneeling garden pad", 1899, "garden-pad", False),
        ("Hardback cookbook: Weeknight Vegetables", 2800, "cookbook", False),
        ("Wool socks, size M", 2200, "socks", False),
    ]),
    ("demo.ben@example.com", "Ben Demo", "Board games and coffee, always.", [
        ("Cooperative board game for 2-4 players", 4499, "board-game", True),
        ("Pour-over coffee kettle", 3995, "kettle", False),
        ("Bag of whole bean coffee, medium roast", 1650, "coffee", False),
    ]),
    ("demo.cara@example.com", "Cara Demo", "", [
        ("Wireless earbuds", 7999, "earbuds", True),
        ("Yoga mat, 6 mm", 3200, "yoga-mat", False),
        ("Paperback mystery novel box set", 2499, "mysteries", False),
        ("Scented candle, cedar", 1800, "candle", False),
        ("Running gloves", 1500, "gloves", False),
    ]),
]
KID_ITEMS = [
    ("Wooden train set", 5999, "train-set", True),
    ("Picture book about dinosaurs", 1299, "dino-book", False),
    ("Crayons, 64 colors", 799, "crayons", False),
]
# (giver email, recipient name, item title, stage)
CLAIMS = [
    ("demo.ben@example.com", "Ana Demo", "Cast iron skillet, 10 inch", "purchased"),
    ("demo.cara@example.com", "Ben Demo", "Pour-over coffee kettle", "delivered"),
    ("demo.ana@example.com", "Cara Demo", "Yoga mat, 6 mm", "claimed"),
    ("demo.cara@example.com", KID, "Wooden train set", "claimed"),
]


def _user(conn: Connection, email: str, name: str, note: str, created: list[str]) -> tuple[int, int]:
    """The demo person's user and person profile, created if missing."""
    now = now_iso()
    user_id = conn.execute(sa.select(users.c.id).where(users.c.email == email)).scalar()
    if user_id is None:
        user_id = conn.execute(users.insert().values(
            email=email, display_name=name, created_at=now, last_seen_at=now)).inserted_primary_key[0]
        created.append(f"user {email}")
    profile_id = conn.execute(sa.select(profiles.c.id).where(profiles.c.user_id == user_id)).scalar()
    if profile_id is None:
        profile_id = conn.execute(profiles.insert().values(
            user_id=user_id, display_name=name, note=note, kind="person", created_by=user_id, created_at=now,
        )).inserted_primary_key[0]
        created.append(f"profile {name}")
    return user_id, profile_id


def _member(conn: Connection, family_id: int, email: str, created: list[str]) -> None:
    exists = conn.execute(sa.select(memberships.c.email).where(
        memberships.c.family_id == family_id, memberships.c.email == email)).first()
    if exists is None:
        user_id = conn.execute(sa.select(users.c.id).where(users.c.email == email)).scalar()
        conn.execute(memberships.insert().values(
            family_id=family_id, email=email, user_id=user_id, source="admin", joined_at=now_iso()))
        created.append(f"member {email}")


def _items(conn: Connection, profile_id: int, name: str, season: int, rows: list, created: list[str]) -> None:
    """Add the demo items this profile doesn't already have this season (matched by title)."""
    have = set(conn.execute(sa.select(items.c.title).where(
        items.c.profile_id == profile_id, items.c.season == season, items.c.status != "deleted")).scalars())
    position = conn.execute(sa.select(sa.func.coalesce(sa.func.max(items.c.position), -1)).where(
        items.c.profile_id == profile_id, items.c.season == season)).scalar()
    for title, price, slug, most_wanted in rows:
        if title in have:
            continue
        position += 1
        conn.execute(items.insert().values(
            profile_id=profile_id, season=season, title=title, url=f"https://shop.example.com/{slug}",
            price_cents=price, currency="USD", most_wanted=most_wanted, position=position, created_at=now_iso()))
        created.append(f"item {name}: {title}")


def seed(engine: Engine, members: list[str], season: int) -> list[str]:
    """Create whatever of the demo is missing; returns a line per thing created."""
    created: list[str] = []
    with engine.begin() as conn:
        family_id = conn.execute(sa.select(families.c.id).where(families.c.name == FAMILY)
                                 .order_by(families.c.id)).scalar()
        if family_id is None:
            family_id = conn.execute(families.insert().values(
                name=FAMILY, slug=_unique_slug(conn, FAMILY), invite_token=_new_token(), created_at=now_iso(),
            )).inserted_primary_key[0]
            created.append(f"family {FAMILY}")

        user_ids: dict[str, int] = {}
        profile_ids: dict[str, int] = {}
        for email, name, note, rows in PEOPLE:
            user_ids[email], profile_ids[name] = _user(conn, email, name, note, created)
            _member(conn, family_id, email, created)
            _items(conn, profile_ids[name], name, season, rows, created)
        for email in members:
            _member(conn, family_id, email, created)

        ana = "demo.ana@example.com"
        kid_id = conn.execute(
            sa.select(profiles.c.id)
            .join(profile_managers, profile_managers.c.profile_id == profiles.c.id)
            .where(profiles.c.kind == "kid", profiles.c.display_name == KID, profile_managers.c.email == ana)
        ).scalar()
        if kid_id is None:
            kid_id = conn.execute(profiles.insert().values(
                display_name=KID, kind="kid", created_by=user_ids[ana], created_at=now_iso())).inserted_primary_key[0]
            conn.execute(profile_managers.insert().values(
                profile_id=kid_id, email=ana, user_id=user_ids[ana], added_by=user_ids[ana], added_at=now_iso()))
            created.append(f"kid {KID} (managed by {ana})")
        profile_ids[KID] = kid_id
        _items(conn, kid_id, KID, season, KID_ITEMS, created)

        for giver, recipient, title, stage in CLAIMS:
            item_id = conn.execute(sa.select(items.c.id).where(
                items.c.profile_id == profile_ids[recipient], items.c.season == season, items.c.title == title,
                items.c.status == "active")).scalar()
            if item_id is None:
                continue
            taken = conn.execute(sa.select(claims.c.id).where(
                claims.c.item_id == item_id, claims.c.closed.is_(False))).first()
            if taken is not None:
                continue
            now = now_iso()
            conn.execute(claims.insert().values(
                item_id=item_id, recipient_profile_id=profile_ids[recipient], giver_id=user_ids[giver],
                season=season, claimed_at=now,
                purchased_at=now if stage in ("purchased", "delivered") else None,
                shipped_at=now if stage == "delivered" else None,
                delivered_at=now if stage == "delivered" else None,
            ))
            created.append(f"claim {giver} -> {recipient}: {title} ({stage})")
    return created


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description=f'Create or top up the "{FAMILY}" demo family.')
    parser.add_argument("--member", action="append", default=[], metavar="EMAIL",
                        help="add this email to the demo family (repeatable)")
    args = parser.parse_args(argv)
    members = [normalize_email(m) for m in args.member]
    bad = [m for m in members if not EMAIL_RE.match(m)]
    if bad:
        parser.error(f"not an email: {', '.join(bad)}")

    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url)
    migrate(engine)
    created = seed(engine, members, current_season(settings=settings))
    engine.dispose()
    print("\n".join(f"created {line}" for line in created) if created else "Nothing to do: the demo is complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
