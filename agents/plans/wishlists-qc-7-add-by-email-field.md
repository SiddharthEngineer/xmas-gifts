# Plan: Full-width "Add by email" box on the admin family page
**Status:** ✅ Done (2026-12-07)
**Risk:** review (UI change)
**Queue:** yes

## Goal
On `/admin/families/:id`, the "Add by email" textarea looks like the other text fields: a full-width box under its label.
Found by browser QC round 2: https://github.com/SiddharthEngineer/agent-runner/issues/233#issuecomment-7483352148 (finding 2).

## Context
- `web/src/pages/AdminFamily.tsx:249-250`: `<textarea className="textarea" …>` inside `<label className="field">`. Every
  other textarea (`Editor.tsx:42`, `components/ItemSheet.tsx:139`) uses `className="input textarea"`. `.input`
  (`web/src/styles.css`) provides the block display, the width and the border.
- On preprod at 390 px, the label text sits inline beside a narrow, unstyled box.

## Tasks
### Task 1: use the shared field class
**Runs:** unattended
**Files:** web/src/pages/AdminFamily.tsx (modify)
**What:** Change the textarea's class to `"input textarea"`. Check the other form fields in `AdminFamily.tsx`,
`AdminFamilies.tsx` and `components/KidSettings.tsx` for the same omission and fix any you find.
**Validate:** `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07 (3d6b60b; the other AdminFamily, AdminFamilies and KidSettings fields already use `input`)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
1. At 390 px and at 1280 px, open Admin, then a family. "Add by email" is a full-width bordered box under its label, the
   same as the Me editor's fields, and `document.documentElement.scrollWidth` equals the width.

## Decisions
1. Reuse `.input` rather than add new CSS.
