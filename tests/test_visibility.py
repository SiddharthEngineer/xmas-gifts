from types import SimpleNamespace

import pytest

from app.db import families, make_engine, memberships, migrate, now_iso, profile_managers, profiles, users
from app.visibility import can_edit, can_view, profile_family_ids, user_family_ids, visible_profiles


@pytest.fixture
def world(tmp_path):
    """Smiths: ann, bob. Joneses: ann, cat. Old (archived): bob, eve. Dan is in no family.
    Kip is a kid managed by bob and cat (different families) plus a manager who never signed in.
    Lone is a kid managed only by dan."""
    engine = make_engine(f"sqlite:///{tmp_path / 'v.db'}")
    migrate(engine)
    w = SimpleNamespace(engine=engine)
    with engine.begin() as conn:
        for name in ("ann", "bob", "cat", "dan", "eve"):
            uid = conn.execute(
                users.insert().values(email=f"{name}@example.com", display_name=name.title())
            ).inserted_primary_key[0]
            pid = conn.execute(
                profiles.insert().values(user_id=uid, display_name=name.title(), kind="person", created_by=uid)
            ).inserted_primary_key[0]
            setattr(w, name, uid)
            setattr(w, f"{name}_p", pid)

        def family(name, archived=False):
            return conn.execute(
                families.insert().values(
                    name=name, slug=name.lower(), invite_token=name.lower().ljust(22, "x"),
                    archived_at=now_iso() if archived else None,
                )
            ).inserted_primary_key[0]

        w.smiths, w.joneses, w.old = family("Smiths"), family("Joneses"), family("Old", archived=True)
        for fam, who in ((w.smiths, "ann"), (w.smiths, "bob"), (w.joneses, "ann"), (w.joneses, "cat"),
                         (w.old, "bob"), (w.old, "eve")):
            conn.execute(memberships.insert().values(
                family_id=fam, email=f"{who}@example.com", user_id=getattr(w, who), source="admin"))
        # Waiting membership: no user yet, so it changes nothing.
        conn.execute(memberships.insert().values(family_id=w.smiths, email="new@example.com", source="admin"))

        def kid(name, managers):
            pid = conn.execute(
                profiles.insert().values(display_name=name, kind="kid", created_by=getattr(w, managers[0]))
            ).inserted_primary_key[0]
            for m in managers:
                conn.execute(profile_managers.insert().values(
                    profile_id=pid, email=f"{m}@example.com", user_id=getattr(w, m, None),
                    added_by=getattr(w, managers[0])))
            return pid

        w.kip = kid("Kip", ["bob", "cat", "new"])
        w.lone = kid("Lone", ["dan"])
    yield w
    engine.dispose()


def test_user_family_ids(world):
    with world.engine.connect() as conn:
        assert user_family_ids(conn, world.ann) == {world.smiths, world.joneses}
        assert user_family_ids(conn, world.bob) == {world.smiths}  # Old is archived
        assert user_family_ids(conn, world.eve) == set()
        assert user_family_ids(conn, world.dan) == set()


def test_profile_family_ids(world):
    with world.engine.connect() as conn:
        assert profile_family_ids(conn, world.ann_p) == {world.smiths, world.joneses}
        assert profile_family_ids(conn, world.kip) == {world.smiths, world.joneses}
        assert profile_family_ids(conn, world.lone) == set()
        assert profile_family_ids(conn, world.eve_p) == set()
        assert profile_family_ids(conn, 9999) == set()


@pytest.mark.parametrize(
    "viewer, profile, expected",
    [
        ("ann", "ann_p", True),   # own
        ("ann", "bob_p", True),   # Smiths
        ("ann", "cat_p", True),   # Joneses
        ("bob", "cat_p", False),  # no shared family
        ("cat", "bob_p", False),
        ("ann", "kip", True),     # through bob and cat
        ("bob", "kip", True),     # manager
        ("cat", "kip", True),
        ("bob", "eve_p", False),  # only share an archived family
        ("eve", "bob_p", False),
        ("eve", "kip", False),
        ("eve", "eve_p", True),
        ("dan", "ann_p", False),  # stranger
        ("dan", "lone", True),    # manages it with no family at all
        ("ann", "lone", False),
        ("dan", "dan_p", True),
    ],
)
def test_can_view(world, viewer, profile, expected):
    with world.engine.connect() as conn:
        assert can_view(conn, getattr(world, viewer), getattr(world, profile)) is expected


def test_can_view_unknown_profile(world):
    with world.engine.connect() as conn:
        assert can_view(conn, world.ann, 9999) is False


@pytest.mark.parametrize(
    "editor, profile, expected",
    [
        ("ann", "ann_p", True),
        ("ann", "bob_p", False),
        ("bob", "kip", True),
        ("cat", "kip", True),
        ("ann", "kip", False),  # can view, can't edit
        ("dan", "lone", True),
        ("bob", "lone", False),
    ],
)
def test_can_edit(world, editor, profile, expected):
    with world.engine.connect() as conn:
        assert can_edit(conn, getattr(world, editor), getattr(world, profile)) is expected


def test_visible_profiles(world):
    w = world
    with w.engine.connect() as conn:
        assert visible_profiles(conn, w.ann) == [
            (w.bob_p, {w.smiths}), (w.cat_p, {w.joneses}), (w.kip, {w.smiths, w.joneses}),
        ]
        # bob's own kid shows (through Smiths); his own person profile and eve (archived family) don't.
        assert visible_profiles(conn, w.bob) == [(w.ann_p, {w.smiths}), (w.kip, {w.smiths})]
        assert visible_profiles(conn, w.cat) == [(w.ann_p, {w.joneses}), (w.kip, {w.joneses})]
        assert visible_profiles(conn, w.eve) == []
        assert visible_profiles(conn, w.dan) == []


def test_visible_profiles_lists_each_profile_once(world):
    with world.engine.connect() as conn:
        ids = [pid for pid, _ in visible_profiles(conn, world.ann)]
    assert len(ids) == len(set(ids))
