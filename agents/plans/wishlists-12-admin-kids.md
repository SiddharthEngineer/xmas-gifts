# Plan: Admin adds kids and chooses their parents
**Status:** ✅ Done 2026-12-07
**Risk:** review (new admin API that changes who can edit a profile)
**Queue:** yes

## Goal
The admin can create a kid, give it one or more parents, and add or remove a kid's parents. Today only a parent can do
this, from Kid settings in their own editor, so the admin can't set up a family's kids before the parents sign in.
A new admin page, **Kids**, lists every kid with its parents. Parents are the kid's managers (`profile_managers`),
added by email, so a parent who hasn't signed in yet is listed as pending and linked on first sign-in. A kid with
several parents was already possible; this plan lets the admin set it up. Owner feedback after the v1.7.9 prod release
(2026-12-07).

## Context
- design.md §4 (`profiles`, `profile_managers`), §5 (a kid's families come from its signed-in managers), §6 (admin
  endpoints never return claims), §10 (API table), §11.4 (admin pages).
- `app/profiles.py:130-139` `create_kid`: the insert pattern for a kid plus its first manager row.
- `app/profiles.py:161-202` `add_manager` / `remove_manager`: email validation, pending managers (`user_id` from
  `users` or NULL), the "last signed-in manager" 409, and `drop_unviewable_kid_claims` (`:84-93`) after a removal.
  Mirror these rules; don't call the routes (they check that the caller manages the kid).
- `app/admin.py:1-60`: router (`require_admin` on every route), `EMAIL_RE`, `normalize_email`, the `_family` 404
  helper. `app/admin.py:220-245` `overview`: how live kids are found (kids with at least one manager row).
- `tests/conftest.py`: `client` and `headers(email, name, admin)`; `tests/test_admin.py`: admin API test patterns,
  including the non-admin 403.
- `web/src/pages/AdminFamily.tsx:273-290`: the family page's read-only Kids section ("Kids belong to a family through
  their parents."). `web/src/pages/AdminFamilies.tsx:44-57`: the admin chips. `web/src/api.ts`: the client and types.
  `web/src/App.tsx:64-66`: admin routes inside `<AdminOnly>`.

## Tasks
### Task 1: admin kid API
**Runs:** unattended
**Files:** app/admin_kids.py (new), app/main.py (modify), tests/test_admin_kids.py (new)
**What:** `router = APIRouter(prefix="/wishlists/api/admin", dependencies=[Depends(require_admin)])`, included in
`create_app` next to the admin router.
- `GET /kids` → `{kids:[{id, name, avatar_url, parents:[{email, name|null, signed_in}], families:[name]}]}` for every
  kid with at least one manager row, sorted by name.
- `POST /kids` `{name, parent_emails:[…]}` (at least one valid email, else 422 `invalid`) → 201 `{kid}`. It creates
  the kid (`created_by` = the admin) and one manager row per email (`added_by` = the admin). The admin is not added as
  a parent unless their email is in the list.
- `POST /kids/{id}/parents` `{email}` → `{kid}`, idempotent. `DELETE /kids/{id}/parents/{email}` → `{kid}`, 409
  `last_parent` if it would leave no manager row at all. After a removal, run `drop_unviewable_kid_claims`. 404
  `not_found` for an unknown or deleted kid, or an email that isn't its parent.
- No response mentions claims. Tests: create with two parents (one signed in, one pending), and the signed-in one sees
  the kid in `GET /me` `kids`. The pending one is linked after their first request. Add and remove parents, the 409 on
  the last one, the 422 for no valid email, a non-admin gets 403 on every route, and no key in any response contains
  "claim".
**Validate:** `uv run --no-project --python 3.12 --with-requirements requirements.txt pytest -q tests/test_admin_kids.py`
→ all pass; `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07 (this commit)

### Task 2: Admin → Kids page
**Runs:** unattended
**Files:** web/src/api.ts (modify), web/src/pages/AdminKids.tsx (new), web/src/App.tsx (modify),
web/src/pages/AdminFamilies.tsx (modify), web/src/pages/AdminFamily.tsx (modify)
**What:** A route `/admin/kids` (inside `AdminOnly`) and a "Kids" chip beside "Overview". The page has a **New kid**
form (name, plus "Parents' emails" in a textarea separated by commas or new lines, using `className="input textarea"`)
and one card per kid. Each card shows the parents as rows (name or email, "not signed in yet" when pending), a Remove
button on each (with a confirm), and an "Add parent" email field. Show errors from the API in the page's error area.
On the family page, the Kids section's hint links to `/admin/kids` ("Manage kids and parents"). If
`wishlists-11-nav-return` has merged, put its `BackToDashboard` at the top of the new page; otherwise match the other
admin pages' header.
**Validate:** `scripts/validate.sh` → PASS (tsc strict and the build).
**Status:** ✅ 2026-12-07 (this commit)

### Task 3: docs
**Runs:** unattended
**Files:** agents/design.md (modify), agents/ROADMAP.md (modify)
**What:** Add the four routes to §10 and the Kids page to §11.4. Note in §4 that the admin can be a kid's creator
without being its manager. Set this plan's ROADMAP row.
**Validate:** `scripts/validate.sh` → PASS.
**Status:** ✅ 2026-12-07 (this commit)

## Validation
- `scripts/validate.sh` passes.
- The pytest command from Task 1 passes.

## Human test steps (preprod)
1. As the admin, open Admin → Kids. Create "QC Kid Admin" with the dev test account's address and
   `qc.parent2@example.com`. The kid lists both parents, the second one as "not signed in yet".
2. Sign in as the dev test account. "QC Kid Admin" is in the "My wishlists" bar and opens in the editor.
3. Back as the admin, add `qc.parent3@example.com`, then remove it. Removing the last parent is refused with a message.
4. At 390 px the page doesn't scroll sideways.

## Decisions
1. Parents are the existing kid managers, so the parent's own Kid settings and the admin page edit the same list.
2. The admin isn't added as a parent automatically: setting up a kid shouldn't put it on the admin's own lists.
3. The admin may remove a parent even when only pending parents would remain, but never the last row; a kid with no
   parent rows counts as deleted elsewhere (`overview`).
