# Plan: Wishlists 3/10: profiles, kids and co-managers, items, owner vs giver view
**Status:** ✅ Done 2026-12-01 (PR pending review)
**Risk:** low (API on top of the reviewed visibility module; strong spoiler tests)
**Depends on:** wishlists-2-families
**Queue:** yes after wishlists-2-families

## Goal
Owners (and a kid's managers) can create, edit, delete and reorder wishlist items; parents can create kid profiles and
add a co-parent by email; viewers get the giver view and editors the owner view, which never carries claim data.

## Context
- `agents/design.md` §4 (`profiles`, `profile_managers`, `items`), §5, §6 (owner vs giver view), §8 first bullet
  (`current_season` only), §10 rows `/profiles*`, `/items/{id}` (PATCH, DELETE), `/admin/overview`, `/me` kids.
- `app/visibility.py` (`can_view`, `can_edit`) and `app/admin.py` from plan 2.
- Gotchas: claims don't have endpoints yet, but the giver view reads the `claims` table (`claimed` = an open claim
  exists; `claimed_by_me` = it's yours), so tests insert claim rows directly. Only `active` items of the current season
  are listed; `deleted` and `pending_review` never are.

## Tasks
### Task 1: Seasons helper and profiles
**Runs:** unattended
**Files:** app/seasons.py (new), app/profiles.py (new), app/main.py (modify)
**What:** `seasons.current_season(today: date | None = None) -> int` per §8 (honours `WISHLISTS_TODAY`). Profile
routes: `GET /profiles/{id}?view=owner|giver` (owner only when `can_edit`, else 404 for `view=owner`; default giver;
404 unless `can_view`), `PATCH /profiles/{id}` (name ≤ 60, note ≤ 1000, avatar_url http(s) or empty), `POST /profiles`
(kid, creator becomes manager), `DELETE /profiles/{id}` (kid only, manager only; soft-delete its items),
`GET/POST /profiles/{id}/managers`, `DELETE /profiles/{id}/managers/{email}` (not the last manager: 409).
**Validate:** `scripts/validate.sh` → PASS lines
**Status:** ✅ 2026-12-01 (2d18382)

### Task 2: Items
**Runs:** unattended
**Files:** app/items.py (new)
**What:** `POST /profiles/{id}/items` (editor; title 1–120 required, description ≤ 2000, url http(s) ≤ 2000, price_cents
≥ 0, quantity 1–99, most_wanted; season = current; position = max + 1), `PATCH /items/{id}` (editor; sets `edited_at`),
`DELETE /items/{id}` (editor; `status='deleted'`; never checks claims), `PUT /profiles/{id}/items/order` (`ids` must be
exactly the active items). Two serializers per §6: `owner_item(row)` and `giver_item(row, claim_state)`.
**Validate:** `scripts/validate.sh` → PASS lines
**Status:** ✅ 2026-12-01 (1f9165d)

### Task 3: /me kids and admin overview
**Runs:** unattended
**Files:** app/auth.py (modify), app/admin.py (modify)
**What:** `/me` lists the kids the user manages (`id`, `name`). `GET /admin/overview`: every profile with name, kind,
family names and active item count for the current season, sorted by name. No claim data.
**Validate:** `scripts/validate.sh` → PASS lines
**Status:** ✅ 2026-12-01 (c21cf16)

### Task 4: Tests
**Runs:** unattended
**Files:** tests/test_profiles.py (new), tests/test_items.py (new)
**What:** kid create/rename/delete, co-manager add (pending email → linked on sign-in) and remove, last-manager 409;
items CRUD, validation errors, reorder; a stranger gets 404 on profile and item routes; **spoiler tests**: with claim rows
inserted on the owner's items, the owner view JSON has no key containing "claim" (walk the JSON), its order is
position only; the giver view shows `claimed` and `claimed_by_me` and no claimer identity; a kid's manager gets the
owner view with `view=owner` and the giver view by default.
**Validate:** `scripts/validate.sh` → `PASS pytest`
**Status:** ✅ 2026-12-01 (this commit)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
None yet (no UI).

## Decisions
1. Soft delete everywhere, so a giver who claimed an item can be told it went away.
2. The giver view sorts unclaimed first; the owner view sorts by position only.
3. Someone opening their own person profile always gets the owner view, even without `view=owner`, so the default
   giver view can never show an owner their own claims.
4. Deleting a kid soft-deletes its items and removes its manager rows (nobody can view or edit it any more); the
   profile row and its claims stay. Removing a manager is refused (409 `last_manager`) when no other signed-in manager
   remains, and drops the unpurchased claims of givers who lose sight of the kid (§6).
5. Non-editors get 404 on every write, and on item routes for items that aren't listed (deleted, pending, or from a
   past season). A reorder whose `ids` don't match the active items gets 409 `stale_order`.
