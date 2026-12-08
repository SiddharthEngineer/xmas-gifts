# Plan: Compact nuclear family editor and kid creation
**Status:** ✅ 2026-12-07 (all tasks done; preprod walk-through in Human test steps)
**Risk:** review (admin flows and validation)
**Queue:** yes after wishlists-16-admin-add-rows
**Depends on:** wishlists-16-admin-add-rows

## Goal
Make each nuclear family a compact expandable panel. Create and manage kids within Nuclear families on the family dashboard.

## Context
- `agents/design.md` §§4–7, 10–11. `web/src/pages/AdminNuclear.tsx:31-185` holds household mutations. Its rendered controls are below that block.
- `web/src/pages/AdminKids.tsx:9-95` contains parent management to reuse. `app/admin_kids.py:62-105` creates kids and their direct parent rows. `app/admin_nuclear.py` owns household lookups and kid assignment. A kid needs a direct parent even if the household changes.

## Tasks
### Task 1: Create a kid and household assignment in one write
**Runs:** unattended
**Files:** app/admin_kids.py (modify), tests/test_admin_kids.py (modify)
**What:** Extend the admin create-kid request with optional family_id and nuclear_family_id as a required pair when either is supplied. Validate the active family, the household association under the same scope rules as the dashboard, and parent emails against the current family roster. Reuse existing lookup and eligibility logic where practical. Carry out kid creation, parent inserts and the household assignment in the same transaction so errors never leave a stray kid. Preserve at least one directly selected parent, pending roster adults, legacy admin calls without the new fields, existing edit access, and claim privacy. Reject unauthorized, missing, archived and unrelated targets. Preserve existing household adult and kid move semantics.
**Validate:** `scripts/validate.sh` passes. Cover both request shapes, pending parents, forbidden or unrelated targets, missing IDs and rollback on invalid input.
**Status:** ✅ 2026-12-07

### Task 2: Consolidate household and kid controls
**Runs:** unattended
**Files:** web/src/pages/AdminFamily.tsx (modify), web/src/pages/AdminNuclear.tsx (modify), web/src/pages/AdminKids.tsx (modify), web/src/styles.css (modify), web/src/App.test.tsx (modify), agents/design.md (modify), agents/ROADMAP.md (modify)
**What:** Remove the standalone Kids section. Make each household a keyboard-operable disclosure whose collapsed row shows only its name and disclosure affordance. Expanded panels show the name with an Edit button. Replace the static name with a field plus Save and Cancel only during editing. Keep focus predictable, preserve expansion on successful inline writes, and reset it when switching families. Tighten Adults and Kids spacing and omit both empty messages. Place the existing adult picker directly below Adults. Under Kids, put a text input and Add kid action with a compact roster-parent picker that appears during entry. Create the kid directly in that household using the new atomic request. Keep existing kid and parent management accessible here, preserving last-parent protection. From the Nuclear families section retain a way to assign existing family kids without a household and preserve confirmed moves between households, legacy household recovery, and archived read-only behavior. Use text and accessible labels consistent with the current app.
**Validate:** `scripts/validate.sh` passes. App tests cover disclosures, inline rename, scoped pickers, direct kid creation request and display, and existing-kid assignment.
**Status:** ✅ 2026-12-07 (this commit)

## Validation
- Run `scripts/validate.sh`, green CI and independent review. After merge and runner tagging, include the resulting wishlist version in the Engineer Family preprod QC batch. Confirm the exact deployed commits from the runner handoff before browser verification.

## Human test steps (preprod)
1. Open a disposable family with two households. Verify collapsed name-only rows, independent expansion, rename Save and Cancel, compact empty layout, and no standalone Kids section at 390 px and desktop.
2. Add an adult from the roster. Enter a kid name, select a parent and add the kid. Reload and verify the kid appears in that household. Verify existing unassigned kids can be placed and moving an assigned kid requires confirmation. Check that a failed create leaves no extra kid.

## Decisions
1. Keep direct parent selection so kids retain a manager if they later leave a household.
2. Make creation and assignment atomic to prevent partial saves.
