# Plan: Nuclear families, part 1: data, kid management and the admin page
**Status:** ✅ Done (2026-12-07)
**Risk:** review (schema migration, and changes to who can edit a kid)
**Queue:** yes
**Depends on:** wishlists-12-admin-kids

## Goal
There are now two levels of family. The existing **families** stay as the **extended family**: they decide who can see
whose lists. A **nuclear family** is a household that gives gifts together. The admin creates nuclear families, adds
adults to them by email, and puts kids in them. Each person is in at most one. Every adult in a nuclear family can manage
its kids, in addition to any parents set on the kid itself. This part adds the data, the management rule and the admin
page. Sharing claims across a nuclear family is part 2 (`wishlists-14-nuclear-2-shared-claims`). Owner feedback after
the v1.7.9 prod release (2026-12-07).

## Context
- design.md §4 (tables), §5 (visibility), §10, §11.4.
- `app/db.py:25-160`: table definitions and `MIGRATIONS` (`:160`). Append `_m002_nuclear_families`; never edit `_m001`.
  `_m001` runs `metadata.create_all`, so a fresh DB already gets new tables that are defined in `metadata`. `_m002`
  must therefore be idempotent: create only missing tables (`checkfirst=True`), and add `profiles.nuclear_family_id`
  only if it's missing (inspect the columns). Use plain `ALTER TABLE … ADD COLUMN`, which works on sqlite and Postgres.
- `app/auth.py:103-108`: sign-in links waiting rows (`email` set, `user_id` NULL) in `memberships` and
  `profile_managers`. Add `nuclear_members` to that tuple.
- `app/visibility.py` (all of it, 114 lines): `_is_owner_or_manager`, `profile_family_ids`, `visible_profiles`.
- `app/main.py:49-76` `me`: `kids` lists the kids where the user is a manager.
- `app/profiles.py:60-93`: `_kid_for_manager` and `drop_unviewable_kid_claims`. `app/families.py:25-50`:
  `drop_unviewable_claims`.
- `app/admin_kids.py` (from `wishlists-12-admin-kids`): admin router, kid creation and parent rows to reuse.
- `web/src/pages/AdminKids.tsx`, `AdminFamily.tsx`: admin page patterns. `web/src/App.tsx:64-66`: admin routes.

## Tasks
### Task 1: tables, migration, sign-in link
**Runs:** unattended
**Files:** app/db.py (modify), app/auth.py (modify)
**What:**
- `nuclear_families`: id, name String(200), created_at.
- `nuclear_members`: nuclear_family_id FK (CASCADE), email String(320) **PRIMARY KEY** (so at most one nuclear family
  per person), user_id NULL FK users, added_at.
- `profiles.nuclear_family_id` NULL FK `nuclear_families.id` (`ON DELETE SET NULL`), used for kids only.
- Append `_m002_nuclear_families` as described in Context. Link pending `nuclear_members` rows on sign-in.
**Validate:** `uv run --no-project --python 3.12 --with-requirements requirements.txt pytest -q` → all pass. A test
migrates a DB created at version 1 to version 2, and migrating twice is a no-op.
**Status:** ✅ 2026-12-07 (this commit)

### Task 2: kid management and visibility
**Runs:** unattended
**Files:** app/visibility.py (modify), app/main.py (modify), tests/test_nuclear.py (new)
**What:**
- `nuclear_family_of(conn, user_id) -> int | None`.
- `household_user_ids(conn, user_id) -> set[int]`: the signed-in members of the user's nuclear family, the user
  included; just `{user_id}` when they have none.
- `household_profile_ids(conn, user_id) -> set[int]`: the members' person profiles plus the kids whose
  `nuclear_family_id` is the user's.
- `managed_kid_ids(conn, user_id) -> set[int]`: kids with a manager row for the user, plus kids in the user's nuclear
  family. Kids with no manager rows and no nuclear family stay deleted.
- `_is_owner_or_manager` also accepts a kid in the user's nuclear family. A kid's families (`profile_family_ids`) are
  the union over its signed-in managers **and** its nuclear family's signed-in members. `visible_profiles` includes
  kids through either route.
- `/me` `kids` uses `managed_kid_ids`.
- Tests: an adult in a nuclear family edits a kid put in it without a manager row, sees it in `/me`, and loses it once
  they leave the nuclear family. Extended-family members see the kid on the dashboard through either route. A stranger
  still gets 404.
**Validate:** the pytest command above → all pass, including `tests/test_visibility.py` unchanged.
**Status:** ✅ 2026-12-07 (this commit)

### Task 3: admin API and page
**Runs:** unattended
**Files:** app/admin_nuclear.py (new), web/src/api.ts (modify), web/src/pages/AdminNuclear.tsx (new),
web/src/App.tsx (modify)
**What:** Admin-only routes, included in `create_app` (add the include line to `app/main.py`, already in Task 2's
files):
- `GET /admin/nuclear-families` → `[{id, name, members:[{email, name|null, signed_in}], kids:[{id, name}]}]`.
- `POST /admin/nuclear-families` `{name}` → 201. `PATCH /admin/nuclear-families/{id}` renames. `DELETE` removes it:
  its kids keep their own parent rows, and `nuclear_family_id` becomes NULL.
- `POST /admin/nuclear-families/{id}/members` `{emails}` → `{added, skipped, invalid, elsewhere}`. `elsewhere` lists
  emails already in another nuclear family; they aren't moved. `DELETE …/members/{email}`.
- `PUT /admin/nuclear-families/{id}/kids/{profile_id}` puts an existing kid in it (moving it from any other).
  `DELETE …/kids/{profile_id}` takes it out. If that leaves the kid with no manager rows, refuse with 409 `no_parent`.
- After any removal, run `drop_unviewable_claims` for each affected user and `drop_unviewable_kid_claims` for each
  affected kid. No response mentions claims.
- Page `/admin/nuclear` (chip "Nuclear families" beside "Kids"): create, rename and delete (with a confirm), add
  members by email (textarea), remove members, and a kid picker listing every live kid (`GET /admin/kids`) to put in
  or take out.
- Add API tests to `tests/test_nuclear.py`: the one-nuclear-family rule (`elsewhere`), moving a kid, the `no_parent`
  409, and a non-admin 403.
**Validate:** the pytest command → all pass; `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07 (this commit)

### Task 4: docs
**Runs:** unattended
**Files:** agents/design.md (modify), agents/ROADMAP.md (modify)
**What:** §4 adds the two tables and the column. §5 explains extended vs nuclear families and the kid rule. §10 adds the
routes, and §11.4 the page. Set this plan's ROADMAP row.
**Validate:** `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07 (this commit)

## Validation
- `scripts/validate.sh` passes, including the migration test.

## Human test steps (preprod)
1. As the admin, open Admin → Nuclear families. Create "QC Household" and add the owner's account and the dev test
   account. Adding the dev test account to a second nuclear family reports it under "already in another".
2. Put "QC Kid R1" in QC Household. Sign in as the dev test account: QC Kid R1 is in "My wishlists" and editable, even
   if that account isn't one of the kid's parents.
3. As the admin, remove the dev test account from QC Household. Its "My wishlists" bar no longer shows kids it only
   managed through the household.

## Decisions
1. "Family" in the existing UI and API keeps meaning the extended family, so nothing existing is renamed.
2. At most one nuclear family per person, enforced by making `nuclear_members.email` the primary key.
3. Kids keep their own parent rows: a parent in another household (for example after a separation) still manages the
   kid.
4. Being in a nuclear family changes no visibility on its own: extended families still decide who sees whom.
