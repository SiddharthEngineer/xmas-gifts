# Plan: Wishlists 2/10: families, invite links, join/leave, admin API, visibility
**Status:** ✅ Done 2026-12-01 (PR pending review)
**Risk:** review (the visibility rule decides who sees whose list)
**Depends on:** wishlists-1-api-core
**Queue:** yes after wishlists-1-api-core

## Goal
The admin can create families, add and remove members by email and manage each family's invite link; anyone signed in
can join instantly with a valid link and leave; and one module answers "who can see which profile" for every later plan.

## Context
- `agents/design.md` §5 (visibility), §6 last two bullets (leave cleanup, admin never returns claims), §10 rows
  `/join`, `/families/{id}/membership`, `/admin/families*`, §13.
- `app/auth.py` (`current_user`, `require_admin`), `app/db.py` tables, `app/main.py` router registration,
  `tests/conftest.py` helpers: from plan 1.
- Gotchas: memberships are keyed by email so the admin can add people who never signed in; `user_id` is filled on their
  first visit (plan 1 does the linking). Archived families count for nobody. Unknown, disabled and archived invite tokens
  all give the same 404.

## Tasks
### Task 1: Visibility module
**Runs:** unattended
**Files:** app/visibility.py (new), tests/test_visibility.py (new)
**What:** pure functions over a connection: `user_family_ids(conn, user_id) -> set[int]`,
`profile_family_ids(conn, profile_id) -> set[int]` (person → its user's; kid → union over managers with a user_id),
`can_view(conn, user_id, profile_id) -> bool`, `can_edit(conn, user_id, profile_id) -> bool`,
`visible_profiles(conn, user_id) -> list[(profile_id, shared_family_ids)]` (excludes the user's own person profile;
includes kids; each profile once). Tests build rows directly: two families with one person in both, a kid whose two
managers are in different families, an archived family, a stranger.
**Validate:** `scripts/validate.sh` → `PASS pytest`
**Status:** ✅ 2026-12-01 (this commit)

### Task 2: Join and leave
**Runs:** unattended
**Files:** app/families.py (new), app/main.py (modify), tests/test_families.py (new)
**What:** `GET /join/{token}` (no sign-in needed) → `{family:{name, members}, member}`; `POST /join/{token}` (signed in)
inserts a membership (source `link`), idempotent, limited to 10 attempts per user per minute (in-memory, 429);
`DELETE /families/{id}/membership` removes yours, then deletes your open **unpurchased** claims on profiles you can no
longer view (§6). Tokens compared with `secrets.compare_digest` (look up by token, then compare). Tests: join, re-join,
disabled/rotated/archived link 404, leave, leave cleanup keeps a purchased claim and drops an unpurchased one.
**Validate:** `scripts/validate.sh` → `PASS pytest`
**Status:** ✅ 2026-12-01 (this commit)

### Task 3: Admin API
**Runs:** unattended
**Files:** app/admin.py (new), tests/test_admin.py (new)
**What:** every `/admin/families*` row of §10 behind `require_admin`: list (with member counts and invite URL
`/wishlists/join/<token>`), create `{name}` (slug unique, new token), rename, archive (`DELETE` sets `archived_at`),
detail (members: email, name, source, joined_at, signed_in; kids reachable through members), add `{emails:[…]}` (trim,
lowercase, validate shape, skip duplicates, report `added`/`skipped`/`invalid`), remove member (same claim cleanup as
leave: share one helper with Task 2), invite `{enabled?, rotate?}`. Tests: non-admin 403 on every route, the flows above.
**Validate:** `scripts/validate.sh` → `PASS pytest`
**Status:** ✅ 2026-12-01 (this commit)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
None yet (no UI).

## Decisions
1. 404, not 403, for invisible things, so existence doesn't leak.
2. Claim cleanup on leave/remove lives here, in one helper, because both paths need it.
