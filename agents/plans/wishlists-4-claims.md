# Plan: Wishlists 4/10: claims, shopping list, status, Ignore, dashboard API
**Status:** ✅ Done 2026-12-01 (PR pending review)
**Risk:** review (claims are the surprise-keeping core; concurrency on claim)
**Depends on:** wishlists-3-items
**Queue:** yes after wishlists-3-items

## Goal
Givers claim and unclaim items, track each claim through Purchased, Shipped and Delivered on a private shopping list,
add gifts that aren't on anyone's list, ignore people, and get a dashboard of everyone they share a family with, each
with a status worked out from their own claims.

## Context
- `agents/design.md` §6 (deleted/edited flags), §7 (all of it), §10 rows `/dashboard`, `/ignores`, `/items/{id}/claim`,
  `/shopping-list`, `/claims/{id}`, §13 spoiler tests.
- `app/visibility.py` (`can_view`, `visible_profiles`), `app/items.py` serializers, `app/seasons.py` from plans 2–3.
- Gotchas: a claim must not be created twice for one item even with two requests at once: insert inside a transaction
  that re-checks for an open claim (and on Postgres `SELECT … FOR UPDATE` on the item row). A person can't claim on their
  own list, but a kid's manager can claim on the kid's list.

## Tasks
### Task 1: Claim and unclaim
**Runs:** unattended
**Files:** app/claims.py (new), app/main.py (modify)
**What:** `POST /items/{id}/claim` and `DELETE /items/{id}/claim` per §7, with error codes `already_claimed`,
`own_list`, `purchased`, and 404 when the item isn't viewable, isn't active or isn't in the current season.
**Validate:** `scripts/validate.sh` → PASS lines
**Status:** ✅ 2026-12-01 (0d89694)

### Task 2: Shopping list
**Runs:** unattended
**Files:** app/claims.py (modify)
**What:** `GET /shopping-list` (grouped by recipient: `{recipient:{profile_id,name}, claims:[{id, title, url, image_url,
price_cents, custom, purchased, shipped, delivered, item_removed, item_edited}]}` plus `total_cents`),
`POST /shopping-list` (custom gift), `PATCH /claims/{id}` with the cascade rules, `DELETE /claims/{id}` with the rules in
§7. Only your own claims; others' → 404.
**Validate:** `scripts/validate.sh` → PASS lines
**Status:** ✅ 2026-12-01 (dff3357)

### Task 3: Dashboard and Ignore
**Runs:** unattended
**Files:** app/dashboard.py (new)
**What:** `status_for(claims) -> "not_started"|"claimed"|"purchased"|"delivered"` (pure function, §7). `GET /dashboard`:
`visible_profiles` → rows `{profile_id, name, avatar_url, kind, families, ideas, status, ignored}` sorted ignored last,
then by name; `done` = non-ignored rows with status `delivered`; `total` = non-ignored rows. `PUT /ignores/{profile_id}`.
**Validate:** `scripts/validate.sh` → PASS lines
**Status:** ✅ 2026-12-01 (32c418f)

### Task 4: Tests
**Runs:** unattended
**Files:** tests/test_claims.py (new), tests/test_dashboard.py (new), tests/test_spoilers.py (new)
**What:** claim / double claim 409 / own list 409 / kid manager may claim / unclaim / unclaim after purchase 409;
cascade both ways; custom gift; deleted and edited flags; `status_for` table test (each case of §7); dashboard rows,
dedupe across two families, kid rows, own profile absent, ignore sorting and counts. `test_spoilers.py`: for every GET
an owner can call (`/me`, `/profiles/{own}?view=owner`, `/dashboard`, `/shopping-list` of the owner), after another user
claims and purchases the owner's items, walk the JSON: nothing reveals those claims (no "claim" keys under the owner's
own items, no counts changed).
**Validate:** `scripts/validate.sh` → `PASS pytest`
**Status:** ✅ 2026-12-01 (6011f31)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
None yet (no UI).

## Decisions
1. Status follows the giver's least-advanced claim, so a row shows what is still to do.
2. Purchased claims survive the owner deleting the item; the giver sees "Removed from their list".
