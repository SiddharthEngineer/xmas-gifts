# Plan: Serve the Wishlists app shell with Cache-Control: no-cache
**Status:** ❌ Not started
**Risk:** review (changes how every Wishlists page is served)
**Queue:** yes

## Goal
Browsers always revalidate `/wishlists/` pages (the SPA `index.html`) instead of reusing a cached copy. After switching
to an account the site refuses, the visitor gets nginx's "No access" page instead of an old app shell. After a deploy,
nobody gets a stale shell that points at asset files that no longer exist. Found by browser QC:
https://github.com/SiddharthEngineer/agent-runner/issues/227#issuecomment-7480679158 (finding 1).

## Context
- `app/main.py:96-111` `_mount_web.page()`: returns `FileResponse(index)` for every SPA path, and `FileResponse(candidate)`
  for other files in `web/dist` (for example `favicon.svg`). Neither sets `Cache-Control`, so browsers cache
  heuristically from `Last-Modified`.
- `/wishlists/assets/*` is a `StaticFiles` mount (`app/main.py:102-103`). Vite gives those files content-hashed names, so
  they may stay cacheable. Leave them alone.
- QC evidence: the navigation to `/wishlists/admin` as a refused account had `transferSize` 0 and status 200, while a
  `fetch(..., {cache: "no-store"})` of the same URL returned the 403 "No access" page.
- `tests/conftest.py` `make_app` passes an absent `web_dist`; a test that needs a built shell must create a temporary
  `web_dist` with an `index.html` (see how `test_main.py` tests the SPA fallback, if it does; otherwise build one in `tmp_path`).

## Tasks
### Task 1: no-cache on the shell
**Runs:** unattended
**Files:** app/main.py (modify), tests/test_main.py (modify)
**What:** In `page()`, return `FileResponse(index, headers={"Cache-Control": "no-cache"})` for the SPA fallback. Give
non-asset files at the `web_dist` root the same header. Write the test first: with a temporary `web_dist` holding `index.html`,
`GET /wishlists/` and `GET /wishlists/p/1` both answer 200 with `cache-control: no-cache`. A file under
`/wishlists/assets/` keeps no such header.
**Validate:** `scripts/validate.sh` → PASS; the new test fails before the change and passes after.
**Status:** ✅ 2026-12-07 (Task 1 commit; SPA tests live in tests/test_core.py, there is no test_main.py)

## Validation
- `scripts/validate.sh` passes.
- On preprod: `curl -sI https://preprod.engineerfamily.net/wishlists/` (signed in, through the browser's devtools, since the
  site check needs a session) shows `cache-control: no-cache`.

## Human test steps (preprod)
1. Sign in to `https://preprod.engineerfamily.net/wishlists/admin` as an admin, then sign out of the site and sign in as
   an account preprod gives no pages to, landing on `/wishlists/admin`.
2. You see the site's "No access" page, not the Wishlists app or "Something went wrong".

## Decisions
1. `no-cache` (revalidate) rather than `no-store`: the shell is tiny, and revalidation keeps it fast with `ETag`s.
2. Hashed assets stay cacheable; only the shell and root files change.
