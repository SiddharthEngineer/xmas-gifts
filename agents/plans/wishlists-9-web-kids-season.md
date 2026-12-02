# Plan: Wishlists 9/10: kid profiles, list switcher, kid settings, new-season pop-up
**Status:** ✅ Done 2026-12-02 (PR open)
**Risk:** low (frontend on the reviewed API)
**Depends on:** wishlists-8-web-wishlist
**Queue:** yes after wishlists-8-web-wishlist

## Goal
Parents add a kid, share the kid's list with a co-parent by email, and move between their own list and their kids' lists
in one tap; and at the start of a new season every list asks which of last year's ideas to keep.

## Context
- `agents/design.md` §4 (`profiles`, `profile_managers`), §8 (review), §10 rows `/profiles` (POST, DELETE),
  `/profiles/{id}/managers*`, `/profiles/{id}/review`, §11 item 3 (switcher, Kid settings, pop-up).
- `web/src/pages/Editor.tsx`, `web/src/components/MyListsBar.tsx` (its "+ Add a kid" links to `/me?addKid=1`),
  `web/src/main.tsx` (`MeProvider`, refetch after changes) from plans 6–8.
- Gotchas: after creating or deleting a kid, refetch `/me` so the bar and switcher update. A kid's list is edited at
  `/p/:id/edit`. A manager can't remove the last manager (409): show the message.

## Tasks
### Task 1: Add a kid and the switcher
**Runs:** unattended
**Files:** web/src/components/AddKidDialog.tsx (new), web/src/components/ListSwitcher.tsx (new), web/src/pages/Editor.tsx (modify)
**What:** `AddKidDialog` (name, optional co-parent email) → `POST /profiles`, then `POST /profiles/{id}/managers` if an
email was given, then go to `/p/:id/edit`; opened by `?addKid=1`. `ListSwitcher` at the top of the editor: "Editing: Me ▾"
with Me and each kid, plus "+ Add a kid".
**Validate:** `npm run --prefix web build` → exit 0
**Status:** ✅ 2026-12-02 (this commit; the dialog opens over whichever list `?addKid=1` lands on)

### Task 2: Kid settings
**Runs:** unattended
**Files:** web/src/components/KidSettings.tsx (new)
**What:** in the kid's editor: rename, photo URL, co-managers list (email, "signed in" or "invited") with Add and Remove,
Delete kid (confirm, then go to `/`).
**Validate:** `npm run --prefix web build` → exit 0
**Status:** ✅ 2026-12-02 (this commit; also rendered from `Editor.tsx` with its styles in `styles.css`)

### Task 3: New-season pop-up
**Runs:** unattended
**Files:** web/src/components/SeasonReview.tsx (new), web/src/components/SeasonReview.test.tsx (new), web/src/styles.css (modify)
**What:** the editor calls `GET /profiles/{id}/review` after loading; if it has items, a modal "Keep last year's ideas?"
lists them (title, price, small image) each with a Keep / Remove toggle (default Keep), Keep all, Remove all and Done →
`POST /profiles/{id}/review`, then reload the list. Tests: toggles, Keep all / Remove all, the payload sent.
**Validate:** `npm run --prefix web test` → passes
**Status:** ✅ 2026-12-02 (this commit; the editor spoiler test in `Wishlist.test.tsx` now matches the profile path exactly, so the owner-safe `/review` call passes it, and asserts `/review` is called)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
Covered by the final engineerfamily plan.

## Decisions
1. The pop-up defaults every row to Keep; the user can flip any or all.
