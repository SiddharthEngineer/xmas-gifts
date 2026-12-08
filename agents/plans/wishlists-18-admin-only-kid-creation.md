# Plan: Restrict kid creation to admins
**Status:** ✅ 2026-12-07
**Risk:** review (admin flows and validation)
**Queue:** yes after wishlists-17-admin-household-editor
**Depends on:** wishlists-17-admin-household-editor

## Goal
Remove self-service kid creation from the wishlist UI and enforce the same rule on the server.

## Context
- `agents/design.md` §§3, 10 and 11. `app/profiles.py:131` still exposes signed-in kid creation. The existing admin create route in `app/admin_kids.py:84` and the household editor are the admin workflow.
- `web/src/components/MyListsBar.tsx`, `web/src/components/ListSwitcher.tsx` and `web/src/pages/Editor.tsx:105-111` expose the old dashboard, list switcher and direct query entry points.

## Tasks
### Task 1: Remove self-service entry points and gate the API
**Runs:** unattended
**Files:** app/profiles.py (modify), web/src/components/MyListsBar.tsx (modify), web/src/components/ListSwitcher.tsx (modify), web/src/components/AddKidDialog.tsx (delete), web/src/pages/Editor.tsx (modify), web/src/pages/Dashboard.test.tsx (modify), tests/test_profiles.py (modify), tests/test_items.py (modify), tests/test_claims.py (modify), agents/design.md (modify), agents/ROADMAP.md (modify)
**What:** Require admin for POST /profiles, keeping its response for authorized legacy callers. Remove the + Add a kid dashboard control and list switcher option, the dead dialog, and handling of ?addKid=1. Existing active kids and list switching remain available to their managers. Update fixtures that create kids through the legacy endpoint to use an admin request or the admin endpoint while keeping the intended real manager identity and permission assertions. Update the spec and statuses. Check existing direct server callers before changing the guard.
**Validate:** `scripts/validate.sh` passes. Assert a signed-in non-admin receives 403 on direct creation without creating a profile, authorized admin creation works, and existing manager editing/claim privacy tests pass. Verify the dashboard no longer offers kid creation.
**Status:** ✅ 2026-12-07 (this commit)

## Validation
- Run `scripts/validate.sh`, green CI and independent review. After merge and runner tagging, include the resulting wishlist version in the Engineer Family preprod QC batch. Confirm the exact deployed commits from the runner handoff before browser verification.

## Human test steps (preprod)
1. As the admin, verify kid creation succeeds inside a household. Verify the regular wishlist dashboard and editor list switcher omit + Add a kid, including with an old ?addKid=1 link.
2. In a separate signed-in non-admin session, verify the family admin route is denied and attempts to create a kid directly receive 403. Confirm existing authorized lists are still accessible and editable. Preserve both site sessions during browser checks.

## Decisions
1. Keep the legacy API admin-gated for compatibility and route normal admin work through the household editor.
