# Plan: Keep the dashboard status filter on one row at 390 px
**Status:** ✅ Code done 2026-12-07 (PR open; human test steps on preprod pending)
**Risk:** review (visual change; a validator checks it on preprod)
**Queue:** yes

## Goal
At phone width (390 px) the dashboard's All / Not started / In progress / Done filter sits on one row, and the active
pill isn't clipped. Today "Done" wraps to a second row, and the rounded border cuts the green "All" fill. Found by
browser QC: https://github.com/SiddharthEngineer/agent-runner/issues/227#issuecomment-7480679158 (finding 3; also
known from v1.7.6).

## Context
- `web/src/styles.css:251-271`: `.segmented` is `inline-flex` with `flex-wrap: wrap`, `border-radius: 999px` and
  `overflow: hidden`. `.segment` has `padding: 0 14px` and `min-height: var(--tap)`.
- `web/src/pages/Dashboard.tsx:100`: the filter group (`role="group" aria-label="Filter by status"`), followed by the
  family `select`.
- `.segmented` is also used by `SeasonReview` (`styles.css:962`, `:998`, `.review-row .segmented`). Don't change that one's
  look: scope the fix to the dashboard filter, or check that the review row still fits.
- Measured at 390 px: pills at left 37–298 px on row 1, "Done" at 37–103 px on row 2. The card's inner width is about
  350 px.

## Tasks
### Task 1: one-row filter at 390 px
**Runs:** unattended
**Files:** web/src/styles.css (modify), web/src/pages/Dashboard.tsx (modify only if a class is needed)
**What:** Under `@media (max-width: 480px)`, make the dashboard filter fit one row: `flex-wrap: nowrap`, smaller segment
padding (for example `0 10px`) and font size (for example 14px), and let the group take the full width with segments
sharing it (`flex: 1 1 auto; white-space: nowrap`). Put the family `select` on its own row below. Keep tap targets at
`var(--tap)` high. Don't change the 1280 px look.
**Validate:** `scripts/validate.sh` → PASS. In `npm --prefix web run dev` at 390 px wide, all four segments share one row
(`new Set([...document.querySelectorAll('[aria-label="Filter by status"] button')].map(b => b.getBoundingClientRect().top)).size === 1`),
and `document.documentElement.scrollWidth === 390`.
**Status:** ✅ 2026-12-07 (ee1cb92)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
1. Open `https://preprod.engineerfamily.net/wishlists/` at 390 px wide: the four status pills are on one row, the
   active pill's fill isn't clipped, and the page doesn't scroll sideways.
2. At 1280 px the filter looks as before.

## Decisions
1. Shrink and share the row rather than make it scroll sideways, so all four filters stay visible.
