# Plan: Keyboard reorder that moves the right way when the page is scrolled
**Status:** ✅ Done 2026-12-07
**Risk:** review (changes drag-and-drop behaviour)
**Queue:** yes

## Goal
In the list editor (`/me`, `/p/:id/edit`), Space, ArrowUp, Space moves a gift one place earlier whatever the scroll
position. Found by browser QC round 2: https://github.com/SiddharthEngineer/agent-runner/issues/233#issuecomment-7483352148 (finding 1).

## Context
- `web/src/components/SortableGrid.tsx` `listKeyboardCoordinates` (added by `wishlists-qc-5-keyboard-reorder.md`)
  returns `{x: rect.left, y: rect.top}` straight from `context.droppableRects`.
- On preprod at 1024×768, scrolled so the moved gift starts row 2, ArrowUp announced "Moved over <a later gift>, position
  4 of 4", and the gift moved later. At 1024×1400 (no scroll), the same keys worked. So the returned coordinates and
  `closestCenter`'s collision rect disagree by the scroll offset.
- dnd-kit's own `sortableKeyboardCoordinates` (`@dnd-kit/sortable`) handles this. Read how it uses
  `context.scrollableAncestors` / scroll offsets and `collisionRect`, and mirror it. Don't guess the sign.
- jsdom has no layout, so test the getter directly with fake rects and a scroll offset.

## Tasks
### Task 1: scroll-aware coordinates
**Runs:** unattended
**Files:** web/src/components/SortableGrid.tsx (modify), web/src/components/SortableGrid.test.tsx (modify)
**What:** Test first. Call the coordinate getter with `droppableRects` for 4 items, the 3rd item as `active`/`over`, and a
non-zero scroll offset in the context (as dnd-kit supplies it). ArrowUp must return coordinates that put the
collision rect on the 2nd item. Then adjust the getter, for example by adding the same scroll offset dnd-kit adds in
`sortableKeyboardCoordinates`, or by centring the target on the current `collisionRect` delta. Keep list order and the
announcements as they are.
**Validate:** `npm --prefix web test -- SortableGrid` → passes. `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07 (this commit)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
1. On `https://preprod.engineerfamily.net/wishlists/me` with at least four gifts, at 1024×768, scroll down so the first gift
   on row 2 sits mid-screen. Tab to its drag handle and press Space, ArrowUp, Space. It moves one place earlier, the live
   region says "Moved over <the previous gift>", and the order stays after a reload.
2. Repeat with ArrowDown on the first gift: it moves one place later.

## Decisions
1. Keep the list-order behaviour from qc-5. Only the coordinate space changes.
2. (Build) The getter's coordinates were already right: dnd-kit's droppable `Rect`s follow scroll live, and
   `sortableKeyboardCoordinates` adds no scroll offset either. The fault was the KeyboardSensor turning the vertical part
   of a diagonal move (row start ↔ end of the previous row) into a *smooth* page scroll, so until it landed the card sat
   beside a later gift, which won `closestCenter`. Fix: `scrollBehavior: "auto"` on the KeyboardSensor. The test drives
   the real sensor on a faked scrolled page (`document.scrollingElement`, `scrollTop`, `scrollBy`) rather than calling
   the getter, because the getter alone can't show the bug.
