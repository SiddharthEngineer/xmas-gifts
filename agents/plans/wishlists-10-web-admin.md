# Plan: Wishlists 10/10: admin pages and a preprod demo seed
**Status:** ✅ Done 2026-12-02 (PR open)
**Risk:** low (frontend on the reviewed admin API, plus a seed script)
**Depends on:** wishlists-9-web-kids-season
**Queue:** yes after wishlists-9-web-kids-season

## Goal
The admin manages families from the site (create, rename, archive, add or remove people, copy, turn off or rotate the
invite link, see who has started a list), and preprod can be filled with a demo family so the user can review every
screen as soon as it deploys.

## Context
- `agents/design.md` §10 rows `/admin/*`, §11 item 4, §12.
- `web/src/api.ts`, `web/src/main.tsx` (the `/admin/*` route renders a placeholder until now), `app/db.py` (tables,
  `migrate`, `now_iso`) from earlier plans.
- Gotchas: non-admins get a "Page not found" screen on `/admin/*` (the API answers 403; don't show admin links to them).
  Copy uses `navigator.clipboard` with a fallback text field. The seed runs inside the `wishlists` container against its
  own database (`WISHLISTS_DATABASE_URL`), so it uses `app.db` directly, not HTTP.

## Tasks
### Task 1: Families list and family page
**Runs:** unattended
**Files:** web/src/pages/AdminFamilies.tsx (new), web/src/pages/AdminFamily.tsx (new)
**What:** `/admin`: families (name, members, link on/off) + New family. `/admin/families/:id`: rename, archive (confirm),
members table (email, name or "not signed in yet", via admin/link, joined date, Remove with confirm), Add by email
(textarea, comma or newline separated; shows added / skipped / invalid), invite link with Copy, Turn off/on, Rotate
(confirm: "the old link stops working"), and kids shown through their parents.
**Validate:** `npm run --prefix web build` → exit 0
**Status:** ✅ 2026-12-02 (Task 1 commit)

### Task 2: Overview and routes
**Runs:** unattended
**Files:** web/src/pages/AdminOverview.tsx (new), web/src/main.tsx (modify), web/src/styles.css (modify)
**What:** `/admin/overview`: table of profiles (name, kind, families, ideas), sorted with zero-idea people first. Wire
the three admin routes; an "Admin" link on the dashboard only when `/me` says admin.
**Validate:** `npm run --prefix web build && npm run --prefix web test` → exit 0
**Status:** ✅ 2026-12-02 (Task 2 commit; routes live in `web/src/App.tsx`, not `main.tsx`)

### Task 3: Demo seed
**Runs:** unattended
**Files:** scripts/seed_demo.py (new), tests/test_seed.py (new), AGENTS.md (modify)
**What:** `python -m scripts.seed_demo --member <email> [--member <email>…]` (or `python scripts/seed_demo.py`):
idempotent; creates family "Demo Family" (if missing) with the given emails as members, three fake people
(`demo.ana@example.com`, `demo.ben@example.com`, `demo.cara@example.com`) with 3–5 items each (realistic titles, prices,
example.com links, no images), one kid "Demo Kid" managed by Ana, and a few claims between the fake people (one
purchased, one delivered). Prints what it created. Never touches families other than "Demo Family". Test: running it
twice on a temp DB gives the same counts. Document it in `AGENTS.md`.
**Validate:** `scripts/validate.sh` → `PASS pytest`
**Status:** ✅ 2026-12-02 (Task 3 commit; the Dockerfile also copies the script so it runs in the container)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
Covered by the final engineerfamily plan.

## Decisions
1. The seed is opt-in and touches only "Demo Family", so it is safe to run on preprod any time.
