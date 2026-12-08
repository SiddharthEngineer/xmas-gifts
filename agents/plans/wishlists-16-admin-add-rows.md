# Plan: Inline add rows and return navigation
**Status:** ✅ 2026-12-07 (all tasks done; preprod walk-through in Human test steps)
**Risk:** review (admin flows and validation)
**Queue:** yes

## Goal
Use the approved expandable last-row pattern on the Families and Members tables. Keep the rest of the admin layout.

## Context
- `agents/design.md` §11.4, `web/src/pages/AdminFamilies.tsx:8-110`, and `web/src/pages/AdminFamily.tsx:27-115` and the family member table. Existing family and membership APIs already cover both writes.

## Tasks
### Task 1: Add rows and simplify navigation
**Runs:** unattended
**Files:** web/src/pages/AdminFamilies.tsx (modify), web/src/pages/AdminFamily.tsx (modify), web/src/styles.css (modify), web/src/App.test.tsx (modify), agents/design.md (modify), agents/ROADMAP.md (modify)
**What:** Remove the standalone Families heading and New family card. Rename the All families section to Families. Put a full-width last row with a + Add family button in the table, including when no families exist. Clicking opens a family name field with Add and Cancel in that row. Use the same pattern with + Add member and a single email field in the Members table. Submit one address through the existing API as a one-element list, retaining handling for pending, duplicate and invalid emails. Remove the bulk input and any unused email splitting helper. In family detail, replace Return to Dashboard with Return to Admin pointing to /wishlists/admin and remove the top-right All families link. Keep Overview, archived-state restrictions, existing invite/member operations and existing styling. Focus the field on open, support Enter and Escape, restore focus on cancel or success, retain input on error, and prevent duplicate submits. Keep fields and actions usable at 390 px. Reuse the small row pattern where it simplifies code.
**Validate:** `scripts/validate.sh` passes. App tests cover opening, submitting and canceling both rows, including single-email writes, and verify return navigation.
**Status:** ✅ 2026-12-07 (this commit)

## Validation
- Run `scripts/validate.sh`, green CI and independent review. After merge and runner tagging, include the resulting wishlist version in the Engineer Family preprod QC batch. Confirm the exact deployed commits from the runner handoff before browser verification.

## Human test steps (preprod)
1. At /wishlists/admin, verify one Families heading, an embedded Overview, and no New family card. Click + Add family, create a disposable QC family and reopen the row to check Cancel.
2. Open the QC family. Verify Return to Admin is the only return control. Use + Add member to add a pending example.com address, then check duplicate and invalid input feedback and keyboard focus. Repeat the layout check at 390 px.

## Decisions
1. Use the approved expandable last row so forms are visible only during entry.
