# Plan: Consolidate wishlist admin around family dashboards
**Status:** ✅ 2026-12-07 (all tasks done; preprod walk-through in Human test steps)
**Risk:** review (admin workflows, household associations, and existing data)
**Queue:** yes

## Goal
At `/wishlists/admin`, list families and show the season overview table. Open a family at `/wishlists/admin/families/:id` to manage its name, invitation, members, kids, and nuclear families. Create kids and assign adults to nuclear families from the selected family's roster.

## Context
- `agents/design.md` §§4–7, 10 and 11.4 cover household and kid relationships, claim privacy, and admin screens.
- `app/admin.py:74-113` supplies the existing family detail and its membership roster. `app/admin_kids.py:69-124` owns kid creation and parent membership. Reuse those endpoints.
- `app/admin_nuclear.py:58-189` owns household CRUD, membership, kids, and cleanup. The household is global and an adult has one household. Pending emails can resolve to a user at first sign-in.
- `web/src/App.tsx:64-70` contains the admin routes. `web/src/pages/AdminFamily.tsx:24-110` holds the family detail state and mutations. Read the existing Kids and Nuclear components before embedding their forms.

## Tasks

### Task 1: Associate households with their family dashboard
**Runs:** unattended
**Files:** app/db.py (modify), app/admin_nuclear.py (modify), tests/test_nuclear.py (modify)
**What:** Append a migration for a nullable `admin_family_id` foreign key on nuclear families. This is a dashboard association only. A household created in a dashboard keeps appearing there even when it has no members or kids. Extend the admin household list and create calls with optional `family_id` (query parameter for list, request field for create). Keep the existing unfiltered contract. For an active family, include anchored households and households linked by a current adult roster email or a live kid visible in the family under the existing visibility rules. An existing household can appear in multiple relevant dashboards. Match pending roster adults by normalized email. Use the existing admin guard and family lookup, reject new household creation for archived or missing families, and keep the existing mutation and claim cleanup semantics. For older households with neither an anchor nor a link to any active family, expose an explicit recovery list in the filtered response or a separate admin-only query. Support attaching one to the current family from that list without changing any household members, kids or claims. Leave existing associations intact when a family is archived and allow its dashboard to display the stored data.
**Validate:** `uv run --no-project --with-requirements requirements.txt --with pytest pytest -q tests/test_nuclear.py tests/test_shared_claims.py tests/test_admin_kids.py` passes. Cover non-admin denial, missing/archived families, empty new households, pending adults, unrelated families, existing cross-family households, legacy recovery and unchanged claim semantics.
**Status:** ✅ 2026-12-07 (this commit)

### Task 2: Move household and kid controls into family detail
**Runs:** unattended
**Files:** web/src/pages/AdminFamily.tsx (modify), web/src/pages/AdminKids.tsx (modify), web/src/pages/AdminNuclear.tsx (modify)
**What:** Keep the name, invitation, member and kid sections on the current family detail route. Embed kid creation and parent management in its Kids section, keeping the existing kid information and avoiding duplicate lists. Create kids with a name and at least one selected parent. Populate adult and parent selectors from the current family roster, including pending members with a status label. Use member names where available and email to disambiguate. Reserve the existing member email form for adding people to the broader family. In the Nuclear families section, reuse create, rename, remove, adult assignment and kid assignment controls. Filter added adults to current roster members, and eligible kid choices to current family kids. Keep management of existing relationships visible even if outside the current roster. Show an explicit conflict if an adult already has a household, and make an existing kid move explicit before applying it. Surface unlinked legacy households in a separate recovery control only when applicable. Refresh the relevant sections after writes, reset family-specific state on route changes and handle loading, errors, empty/archived states and keyboard navigation. Confirm destructive actions using the established dialog pattern.
**Validate:** From `web/`, `npm run build` succeeds. Walk through the preprod steps below after staging.
**Status:** ✅ 2026-12-07 (this commit; `npm run build` passes, preprod walk-through left for the human steps)

### Task 3: Embed overview and simplify navigation
**Runs:** unattended
**Files:** web/src/App.tsx (modify), web/src/pages/AdminFamilies.tsx (modify), web/src/pages/AdminOverview.tsx (modify), web/src/App.test.tsx (modify), agents/design.md (modify), agents/ROADMAP.md (modify)
**What:** Place the existing season overview below the family list on `/wishlists/admin`, retaining its table columns, sorting and independent loading/error behavior. Remove the Kids, Nuclear families and Overview buttons. Redirect the three old admin UI URLs to the admin landing page under the existing admin gate. Keep API paths intact. Update the design and roadmap as part of implementation. Cover the landing page and redirects in the existing app tests. Exercise the dashboard with two families, a pending adult and an existing household, and verify the right roster options, write payloads and inline refresh.
**Validate:** `scripts/validate.sh` passes, including API tests, web build and web tests.
**Status:** ✅ 2026-12-07 (this commit)

## Validation
- Run `scripts/validate.sh` and require green CI and fresh-context review on the implementation PR.
- Use the normal runner release and engineerfamily browser-QC pipeline. Once the plan's implementation is merged and the runner tags xmas-gifts, stage a pinned engineerfamily preprod batch that includes that exact wishlist version when the QC loop is open. Verify the public preprod origin through Cloudflare and the wishlist health endpoint before browser checks. Record the tested site and wishlist tags and the browser verdict in the runner handoff.

## Human test steps (preprod)
1. With the authorized dev admin account, open `https://preprod.engineerfamily.net/wishlists/admin`. Confirm family links and the season overview table are on this page and the three old buttons are gone.
2. Open a disposable test family and check the name, invite controls, members and kids. Add an example.com test adult using the ordinary family roster form, create a nuclear family, reload, and assign that adult from the roster selector without typing the email.
3. Create a kid from the same dashboard with a selected parent, then assign the kid to the household. Reload and verify both sections. Try assigning the same adult to a second household and verify the conflict leaves the first assignment intact.
4. Open an unrelated test family and confirm its roster and kid choices exclude the first family's data. Test an existing shared household where appropriate. Check the admin landing page and family dashboard at 390 px and verify the old URLs redirect and non-admin access is denied. Use disposable test records for destructive tests.

## Decisions
1. Keep the existing family detail URL as the dashboard so current links continue to work.
2. Use the selected family's member roster for adult and parent pickers, with pending members selectable so admins can set up a family before everyone signs in.
3. Treat the new family association as a dashboard placement. Existing household membership, kid visibility, shared claims and privacy continue to use the existing model.
