# Plan: Nuclear families, part 2: shared claims, shopping list and status
**Status:** ✅ Done 2026-12-07
**Risk:** review (changes who sees claims: the spoiler rules)
**Queue:** yes
**Depends on:** wishlists-13-nuclear-1-admin

## Goal
A nuclear family gives as one. When anyone in it claims, buys, ships or delivers a gift for someone **outside** the
nuclear family, everyone in it sees that claim: as "Claimed by Ana" on the wishlist, on a shared shopping list, and in
the dashboard status. Any of them can tick its stages or unclaim it. Gifts for someone **inside** the nuclear family
(your spouse, your own kid) stay private to the person who claimed them, exactly as today, so nobody's present is
spoiled. People without a nuclear family see no change. Owner decision, 2026-12-07.

## Context
- design.md §6 (spoilers), §7 (claims, shopping list, status), §13 (spoiler tests).
- `app/visibility.py`: `household_user_ids` and `household_profile_ids` from `wishlists-13-nuclear-1-admin`.
- `app/items.py:52-80`: `giver_item` and `giver_items`. `claimed_by_me` is `open_claims[item] == user_id`.
- `app/claims.py:57-90` (claim and unclaim: `mine["giver_id"] != user.id`), `:149-160` `_my_claim`, `:162-177`
  `shopping_list`, `:206-233` PATCH and DELETE `/claims/{id}`.
- `app/dashboard.py:40-75`: status from `claims.c.giver_id == user.id`.
- `tests/test_spoilers.py`, `tests/test_claims.py`, `tests/test_dashboard.py`: patterns, and the "no key contains
  claim" assertion for owner views.
- `web/src/components/GiftCard.tsx` ("Claimed by you" + Unclaim), `web/src/components/ShoppingList.tsx`,
  `web/src/api.ts` (`Item`, `ShoppingClaim` types).

## Tasks
### Task 1: who shares a claim
**Runs:** unattended
**Files:** app/visibility.py (modify), app/items.py (modify), tests/test_shared_claims.py (new)
**What:** Add `shared_with_me(conn, user_id, giver_id, recipient_profile_id) -> bool`. It's true when `giver_id ==
user_id`, or when the giver is in `household_user_ids(user)` and the recipient is not in
`household_profile_ids(user)`. Add a SQL-friendly form for lists: `shared_giver_filter(conn, user_id)` returns the
giver ids and the excluded recipient ids. In `giver_items`, `claimed_by_me` becomes "shared with me". Add
`claimed_by: str | null`: the claimer's display name when shared with the viewer and not the viewer's own claim, else
null. A recipient's own view never changes: owner views carry no claim data. Tests:
- A and B share a nuclear family and C is outside it. A claims on C's list, so B sees `claimed_by_me` true with
  `claimed_by` "A".
- A claims on B's list, so B's owner view shows nothing. Another adult in the household sees plain `claimed` true,
  with `claimed_by_me` false and `claimed_by` null.
- Same for a kid in the household.
- C sees `claimed` only, and no key on C's own list contains "claim".
**Validate:** `uv run --no-project --python 3.12 --with-requirements requirements.txt pytest -q` → all pass.
**Status:** ✅ 2026-12-07 (213f4e9)

### Task 2: claim, shopping list, status
**Runs:** unattended
**Files:** app/claims.py (modify), app/dashboard.py (modify), tests/test_shared_claims.py (modify)
**What:**
- Unclaim, PATCH `/claims/{id}` and DELETE `/claims/{id}` accept any claim shared with the user, replacing
  `_my_claim`'s `giver_id == user.id`. Others still get one 404.
- `GET /shopping-list` returns the open claims shared with the user this season. Each claim gains `giver_name` and
  `mine: bool`, and the total covers them all.
- Dashboard status uses the shared claims for recipients outside the user's nuclear family, and only the user's own
  claims for recipients inside it.
- Ignores stay per person.
- Tests:
  - B ticks Purchased on A's claim, and A's shopping list shows it.
  - B gets 404 trying to unclaim or tick A's claim on a household kid's list (a claim that stays private).
  - The household's shopping lists match.
  - A household member's status for C reflects A's claim.
  - For people without a nuclear family, every existing test passes unchanged.
**Validate:** the pytest command → all pass.
**Status:** ✅ 2026-12-07 (6ae1866)

### Task 3: UI
**Runs:** unattended
**Files:** web/src/api.ts (modify), web/src/components/GiftCard.tsx (modify), web/src/components/ShoppingList.tsx
(modify), web/src/components/GiftCard.test.tsx (modify)
**What:**
- GiftCard: when `claimed_by` is set, show "Claimed by {claimed_by}" with Unclaim, instead of "Claimed by you".
- ShoppingList: on lines where `mine` is false, add a small "{giver_name}" tag next to the title.
- Component tests for both labels.
**Validate:** `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07 (ba294fc)

### Task 4: docs
**Runs:** unattended
**Files:** agents/design.md (modify), agents/ROADMAP.md (modify), AGENTS.md (modify)
**What:**
- design.md §6: the nuclear-family sharing rule and its exception for recipients inside the household.
- design.md §7: shared shopping list, shared status, and who may tick or unclaim.
- design.md §10: the new fields.
- AGENTS.md: the spoiler rule now says "claims are shared only within the giver's nuclear family, never with anyone
  inside it who receives the gift".
- Set this plan's ROADMAP row.
**Validate:** `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07 (c32aece)

## Validation
- `scripts/validate.sh` passes, including `tests/test_spoilers.py` unchanged and the new shared-claim tests.

## Human test steps (preprod)
Needs the "QC Household" from `wishlists-13` holding the owner's account and the dev test account, with a third account
(or a demo person) outside it.
1. As the dev test account, claim a gift on Ana Demo's list. As the owner's account, Ana's list shows "Claimed by"
   followed by the dev test account's name, with Unclaim, and the gift is on the shopping list with that name.
2. As the owner's account, tick Purchased. Back as the dev test account, the tick is there and Ana's status is
   "Purchased" on both dashboards.
3. As the dev test account, claim a gift on QC Kid R1's list (a kid in QC Household). The owner's account sees only an
   anonymous "Claimed" on it, and it isn't on the owner's shopping list.

## Decisions
1. Gifts for someone in your own nuclear family stay private to whoever claimed them (owner's choice, 2026-12-07), so
   spouses and kids can't be spoiled by the shared list.
2. A claim keeps its giver. Sharing is worked out when it's read, so moving someone between nuclear families needs no
   data migration.
3. Ignores stay per person: hiding a row is a personal view choice, not a household gift.
