# Plan: Keyboard reorder that moves in every direction and names the gifts
**Status:** ✅ Code done 2026-12-07 (human test steps pending on preprod)
**Risk:** review (changes drag-and-drop behaviour)
**Queue:** yes

## Goal
In the list editor (`/me`, `/p/:id/edit`), a keyboard user can move a gift earlier or later from any position. The
screen-reader announcements name the gifts ("Picked up QC Gift D. Moved over QC Gift C. Dropped at position 1 of 3.")
instead of reading internal ids ("Draggable item 19 was moved over droppable area 1"). Found by browser QC:
https://github.com/SiddharthEngineer/agent-runner/issues/227#issuecomment-7480679158 (finding 5).

## Context
- `web/src/components/SortableGrid.tsx:50-85`: `DndContext` with `closestCenter`, `KeyboardSensor` with
  `sortableKeyboardCoordinates`, and `rectSortingStrategy`. The non-sortable "Add a gift" card is rendered first, through `before`.
- On preprod at 1024 px (3 columns: Add card, gift, gift / gift…): Space, ArrowRight, Space works. Space, ArrowUp or
  ArrowLeft, Space on a gift in the first cell of row 2 stays put, because `sortableKeyboardCoordinates` looks for a droppable
  in that direction and the cell above it is the Add card.
- dnd-kit's `DndContext` takes `accessibility={{ announcements, screenReaderInstructions }}`. Announcement callbacks get
  `{active, over}` with ids, so map ids to titles through `items`.
- `web/src/pages/Wishlist.test.tsx` already covers reordering. Add keyboard tests next to it, or in a new
  `SortableGrid.test.tsx`.

## Tasks
### Task 1: list-order keyboard moves
**Runs:** unattended
**Files:** web/src/components/SortableGrid.tsx (modify), web/src/components/SortableGrid.test.tsx (new)
**What:** Replace `sortableKeyboardCoordinates` with a small coordinate getter that treats the grid as a list. ArrowLeft and
ArrowUp target the previous item in `items` order, ArrowRight and ArrowDown the next one, and the getter returns that item's
rect centre (look the rect up through `args.context.droppableRects`). At either end it returns `undefined`. Test first: render 4 items,
focus the 3rd handle, then Space, ArrowUp, Space. `onReorder` is called with the 3rd id moved to index 1.
**Validate:** `npm --prefix web test -- SortableGrid` → passes. `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07 (this commit)

### Task 2: announcements with titles
**Runs:** unattended
**Files:** web/src/components/SortableGrid.tsx (modify), web/src/components/SortableGrid.test.tsx (modify)
**What:** Pass `accessibility.announcements` that use item titles and 1-based positions (`onDragStart`: "Picked up
{title}. Use the arrow keys to move it, Space to drop, Escape to cancel."; `onDragOver`: "Moved over {title}, position
{n} of {total}."; `onDragEnd`: "Dropped {title} at position {n} of {total}."; `onDragCancel`: "Cancelled. {title} is back
at position {n}."). Test: after Space on a handle, the live region contains "Picked up" and the item's title.
**Validate:** `npm --prefix web test -- SortableGrid` → passes.
**Status:** ✅ 2026-12-07 (this commit)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
1. On `https://preprod.engineerfamily.net/wishlists/me` with at least four gifts at 1024 px wide, Tab to the drag
   handle of a gift at the start of the second row, press Space, ArrowUp, then Space: it moves one place earlier, and
   the order stays after a reload.
2. During the move, the page's live region (devtools: `[role=status]`) names the gift, never "Draggable item <number>".

## Decisions
1. List order rather than spatial moves: the Add card breaks the grid's geometry, and a list order is predictable for
   keyboard users.
