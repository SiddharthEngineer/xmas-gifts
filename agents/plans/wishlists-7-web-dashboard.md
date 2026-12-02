# Plan: Wishlists 7/10: dashboard (people table with status colors, My wishlists bar, shopping list)
**Status:** ✅ Done 2026-12-01
**Risk:** low (frontend on the reviewed API)
**Depends on:** wishlists-6-web-shell
**Queue:** yes after wishlists-6-web-shell

## Goal
The landing page: everyone you share a family with, color-coded by your progress for them, with Ignore and filters; a bar
to reach your own and your kids' lists; and your shopping list with Purchased, Shipped and Delivered for each claim.

## Context
- `agents/design.md` §7 (status rules, cascade, unclaim/delete rules), §10 rows `/dashboard`, `/ignores`,
  `/shopping-list`, `/claims/{id}`, `/items/{id}/claim`, `/families/{id}/membership`, §11 item 1, §12.
- `web/src/api.ts`, `web/src/main.tsx` (routes, `MeProvider`), `web/src/styles.css` from plan 6.
- Gotchas: status is computed by the server; the client only renders it. Checkbox changes are optimistic and roll back
  with a toast on error. The cascade (ticking Delivered ticks the earlier boxes, unticking Purchased clears the later
  ones) is also applied client-side for the optimistic state.

## Tasks
### Task 1: Status pill and cascade helpers
**Runs:** unattended
**Files:** web/src/status.ts (new), web/src/status.test.ts (new), web/src/components/StatusPill.tsx (new)
**What:** `STATUS_LABEL`, `STATUS_CLASS` for the four statuses; `cascade(state, field, value)` for the three boxes;
`StatusPill` showing the color and the word. Tests for every cascade case and label.
**Validate:** `npm run --prefix web test` → passes
**Status:** ✅ 2026-12-01 (this commit)

### Task 2: People table and My wishlists bar
**Runs:** unattended
**Files:** web/src/pages/Dashboard.tsx (new), web/src/components/PeopleTable.tsx (new), web/src/components/MyListsBar.tsx (new)
**What:** header "Christmas {season}" + "{done} of {total} done"; `MyListsBar` (chips "Me" → `/me`, each kid →
`/p/:id/edit`, "+ Add a kid" → `/me?addKid=1`, which plan 9 handles); `PeopleTable` per §11 item 1 (row click →
`/p/:id`; the Ignore checkbox stops propagation; ignored rows greyed and last), filters All / Not started / In progress
(claimed + purchased) / Done, family picker when the user has more than one family. On a phone the table becomes stacked
rows with the same content.
**Validate:** `npm run --prefix web build` → exit 0
**Status:** ✅ 2026-12-01 (this commit)

### Task 3: Shopping list and Families menu
**Runs:** unattended
**Files:** web/src/components/ShoppingList.tsx (new), web/src/components/FamiliesMenu.tsx (new), web/src/main.tsx (modify), web/src/styles.css (modify)
**What:** `ShoppingList` per §11 item 1: groups by person, linked title, price, three checkboxes (`PATCH /claims/{id}`),
Unclaim until purchased, tags "Removed from their list" / "Edited since you claimed", Remove for custom or removed rows,
"+ Gift not on their list" per person (inline form: title, link, price), total. After any change, refetch `/dashboard`
so statuses update. `FamiliesMenu`: your families with Leave and a confirm dialog, then refetch `/me` and `/dashboard`.
Route `/` → `Dashboard`.
**Validate:** `npm run --prefix web build && npm run --prefix web test` → exit 0
**Status:** ✅ 2026-12-01 (this commit). Routes live in `web/src/App.tsx` (not `main.tsx`), so the `/` route changed there.

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
Covered by the final engineerfamily plan (the whole app goes to preprod at once).

## Decisions
1. The pill always shows its word as well as its color.
