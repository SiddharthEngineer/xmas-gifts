# Plan: Wishlists 8/10: giftful-style wishlist page and the list editor
**Status:** ✅ Done 2026-12-01 (PR open)
**Risk:** low (frontend on the reviewed API)
**Depends on:** wishlists-7-web-dashboard
**Queue:** yes after wishlists-7-web-dashboard

## Goal
Clicking a person opens a grid of gift cards where you can visit the store and claim; your own list opens the same grid
in edit mode, with no claim information, where you add gifts (pasting a link pre-fills them), edit, delete and drag to
reorder.

## Context
- `agents/design.md` §6 (owner vs giver view), §10 rows `/profiles/{id}`, `/profiles/{id}/items*`, `/items/{id}*`,
  `/items/preview`, §11 items 2–3 (not the kid settings or the season pop-up: plan 9), §12 (card look).
- `web/src/api.ts`, `web/src/main.tsx`, `web/src/styles.css` from plans 6–7.
- Gotchas: the editor must call `GET /profiles/{id}?view=owner` and must never render anything about claims. Store name
  = the url's host without `www.`. Prices are cents; format with `Intl.NumberFormat` in the item's currency. Images may
  fail to load: fall back to the placeholder. Drag reorder with `@dnd-kit/sortable`; save with
  `PUT /profiles/{id}/items/order` on drop.

## Tasks
### Task 1: Gift card
**Runs:** unattended
**Files:** web/src/components/GiftCard.tsx (new), web/src/components/GiftCard.test.tsx (new)
**What:** `GiftCard({item, mode: "giver"|"owner", onClaim?, onUnclaim?, onEdit?, onDelete?})` per §11 item 2 and §12:
4:3 image or gift-box placeholder, title, price, store, description clamped to 3 lines, most-wanted star, quantity badge,
Visit store; giver mode adds Claim / "Claimed" (dimmed) / "Claimed by you" + Unclaim; owner mode adds Edit and Delete and
**never** renders claim fields. Tests: giver states; owner mode renders no "Claimed" text even if the item object carries
claim fields.
**Validate:** `npm run --prefix web test` → passes
**Status:** ✅ 2026-12-01 (this commit)

### Task 2: Wishlist page (giver view)
**Runs:** unattended
**Files:** web/src/pages/Wishlist.tsx (new)
**What:** `/p/:id`: header (avatar, name, note), sort menu (most wanted, price low→high, newest; claimed cards always
after unclaimed), responsive grid (1 / 2 / 3–4 columns), optimistic claim/unclaim with rollback and a toast for 409s
("Someone just claimed this"). "Edit list" button when `can_edit`. 404 → a friendly "List not found" with a link home.
**Validate:** `npm run --prefix web build` → exit 0
**Status:** ✅ 2026-12-01 (this commit)

### Task 3: Editor with add/edit sheet and reorder
**Runs:** unattended
**Files:** web/src/pages/Editor.tsx (new), web/src/components/ItemSheet.tsx (new), web/src/components/SortableGrid.tsx (new), web/package.json (modify), web/package-lock.json (modify)
**What:** `/me` (your person profile) and `/p/:id/edit` (a kid): an "Add a gift" card first, then sortable owner-mode
cards. `ItemSheet` (bottom sheet on a phone, dialog on desktop): URL field that calls `POST /items/preview` on paste or
blur and fills empty fields (title, image, price), then title, description, price (dollars → cents), quantity, most
wanted; Save creates or patches. Delete asks to confirm. Inline note editor ("Sizes and favourites"). Add
`@dnd-kit/core` and `@dnd-kit/sortable`.
**Validate:** `npm run --prefix web build && npm run --prefix web test` → exit 0
**Status:** ✅ 2026-12-01 (this commit; also added `@dnd-kit/utilities`)

### Task 4: Routes
**Runs:** unattended
**Files:** web/src/main.tsx (modify), web/src/styles.css (modify)
**What:** wire `/p/:id`, `/p/:id/edit` and `/me`; styles for the grid, cards and sheet at 390 px and 1280 px.
**Validate:** `scripts/validate.sh` → PASS lines
**Status:** ✅ 2026-12-01 (this commit; routes live in `web/src/App.tsx`, plus page tests in `web/src/pages/Wishlist.test.tsx`)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
Covered by the final engineerfamily plan.

## Decisions
1. The editor uses a separate API view, so a UI bug can't leak claims that the server never sent.
