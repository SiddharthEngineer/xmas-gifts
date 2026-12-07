# Plan: "← Return to Dashboard" on every inner page; drop "View as giver"
**Status:** ✅ Done 2026-12-07 (human test steps on preprod pending)
**Risk:** review (UI change on every page but the dashboard)
**Queue:** yes

## Goal
Every page except the dashboard has one obvious way back: a "← Return to Dashboard" link at the top left, above the
page's heading. This covers someone's wishlist, your own and your kids' editors, and the three admin pages. The admin
pages lose their "Dashboard" chip on the top right, and the editor loses its "View as giver" button. That button opened
your own list as a giver would see it, which has no Claim buttons, so it showed nothing useful. Owner feedback after the
v1.7.9 prod release (2026-12-07).

## Context
- `web/src/pages/Wishlist.tsx:116-128`: the `wishlist-head` header (avatar, name, note, "Edit list"). It has no way
  back today; only the error state at `:100-105` has a "Back to the dashboard" button.
- `web/src/pages/Editor.tsx:169-178`: the header with `ListSwitcher` and the `View as giver` link at `:175-177`
  (remove it). `:114-118` is the error state's back button (leave it).
- `web/src/pages/AdminFamilies.tsx:44-57`: the `section-head` with the `Overview` and `Dashboard` chips. Remove
  `Dashboard`; keep `Overview`.
- `web/src/pages/AdminFamily.tsx:122-135` (the "All families" chip stays) and `web/src/pages/AdminOverview.tsx:34-40`.
- `web/src/styles.css`: the page and header styles (`.page`, `.section-head`, `.wishlist-head`, `.chip`). Accent
  `#1f5f4a`, 44 px minimum tap target (design.md §12).
- `web/src/pages/Wishlist.test.tsx` and `Dashboard.test.tsx`: how the pages are rendered in tests (a `MemoryRouter` and
  a stubbed fetch).
- Gotcha: the router's `basename` is `/wishlists`, so link to `"/"` with React Router's `Link`, never to an `href`.

## Tasks
### Task 1: a shared back link on every inner page
**Runs:** unattended
**Files:** web/src/components/BackToDashboard.tsx (new), web/src/pages/Wishlist.tsx (modify),
web/src/pages/Editor.tsx (modify), web/src/pages/AdminFamilies.tsx (modify), web/src/pages/AdminFamily.tsx (modify),
web/src/pages/AdminOverview.tsx (modify), web/src/styles.css (modify)
**What:** `export default function BackToDashboard()` renders
`<Link className="back-link" to="/">← Return to Dashboard</Link>`. Put it as the first child of `<main>` on all five
pages, before each page's header, so it sits top left on its own line at 390 px and at 1280 px. Style `.back-link` as a
quiet text link in the accent colour (no pill), with a 44 px tall tap area and no underline until hover or focus. Remove
the `Dashboard` chip from `AdminFamilies.tsx` and the `View as giver` link from `Editor.tsx`. Leave the error states'
"Back to the dashboard" buttons alone.
**Validate:** `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07, this commit

### Task 2: tests
**Runs:** unattended
**Files:** web/src/pages/Wishlist.test.tsx (modify), web/src/components/BackToDashboard.test.tsx (new)
**What:** On a rendered wishlist page, a link named "← Return to Dashboard" points to the dashboard and comes before
the `h1` in document order. A component test checks the link's text and target. If an editor test exists or is cheap to
add next to these, assert that "View as giver" is gone; otherwise state that in the PR.
**Validate:** `cd web && npm test` → the new tests pass; `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07, this commit

### Task 3: docs
**Runs:** unattended
**Files:** agents/design.md (modify), agents/ROADMAP.md (modify)
**What:** In design.md §11, say that every page but the dashboard starts with "← Return to Dashboard" at the top
left, and drop any mention of a giver preview from the editor. Set this plan's ROADMAP row.
**Validate:** `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07, this commit

## Validation
- `scripts/validate.sh` passes.
- `grep -rn "View as giver" web/src` → no matches.

## Human test steps (preprod)
1. At 390 px and at 1280 px, open someone's wishlist from the dashboard. "← Return to Dashboard" sits at the top left
   above their name, and it takes you back to the dashboard.
2. Open Me, then a kid's list from the "Editing" switcher. Each has the same link at the top left, and there is no
   "View as giver" button.
3. As the admin, open Admin, a family and Overview. Each has the link at the top left, and the families page has no
   "Dashboard" chip. `document.documentElement.scrollWidth` equals the width on every page.

## Decisions
1. One shared component, so the wording and placement can't drift.
2. Keep the admin's own chips ("Overview", "All families"): they move around inside Admin, and the back link leaves it.
3. Remove the giver preview outright instead of adding Claim buttons to it: you can't claim on your own list, so it
   adds nothing.
