# Plan: Admin members table without mid-word breaks at 390 px
**Status:** ✅ Done 2026-12-07 (PR open)
**Risk:** review (visual change; a validator checks it on preprod)
**Queue:** yes

## Goal
On a phone (390 px), the admin family page's members table reads cleanly: the "Remove" button, "admin"/"link" and the
joined date never break mid-word. Only long email addresses may wrap. Today it shows "Re/mov/e", "ad/min" and
"12/7/2/026". Found by browser QC:
https://github.com/SiddharthEngineer/agent-runner/issues/227#issuecomment-7480679158 (finding 4).

## Context
- `web/src/styles.css:1018-1060`: `.admin-table td` has `overflow-wrap: anywhere`, which lets every cell break
  anywhere, including short words.
- `web/src/pages/AdminFamily.tsx:211-240`: the members table has columns Email, Name, Via, Joined and a Remove `link-button`.
  `AdminFamilies.tsx:63` and `AdminOverview.tsx` use the same `.admin-table`. Check that they still look right.
- At 390 px the card's inner width is about 340 px, and the email column is the only long text.

## Tasks
### Task 1: break only what has to break
**Runs:** unattended
**Files:** web/src/styles.css (modify), web/src/pages/AdminFamily.tsx (modify only to add cell classes)
**What:** Drop `overflow-wrap: anywhere` from `.admin-table td`. Give the email cell a class (for example `cell-email`)
with `overflow-wrap: anywhere`, and keep Via, Joined and the Remove cell on one line (`white-space: nowrap`). If the
table is still wider than the card at 390 px, use the same stacked-row pattern as the dashboard's people table on phones
(see `.people-table` rules under the phone media query in `styles.css`), or hide the "Via" column below 480 px.
**Validate:** `scripts/validate.sh` → PASS. In `npm --prefix web run dev` at 390 px on `/admin/families/:id` with two
members, `document.documentElement.scrollWidth === 390`, and the Remove button's `getClientRects().length === 1`.
**Status:** ✅ 2026-12-07 (this commit). Without "Via" the emails broke every 3-4 letters at 390 px, so "Via" is hidden
below 480 px; emails now wrap once at "@".

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
1. Open `https://preprod.engineerfamily.net/wishlists/admin`, pick a family with members, and view it at 390 px wide:
   "Remove", "admin" and dates sit on one line each, emails may wrap, and the page doesn't scroll sideways.
2. Check `/wishlists/admin` and `/wishlists/admin/overview` at 390 px and 1280 px: they look as before or better.

## Decisions
1. Only email addresses may wrap anywhere, since they have no natural break points.
