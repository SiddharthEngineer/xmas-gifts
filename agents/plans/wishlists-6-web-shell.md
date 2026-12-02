# Plan: Wishlists 6/10: React app shell in the image (routing, API client, sign-in, no-family, join)
**Status:** ✅ Done 2026-12-01
**Risk:** review (Dockerfile gains a node build stage)
**Depends on:** wishlists-5-season-preview
**Queue:** yes after wishlists-5-season-preview

## Goal
`/wishlists/` serves a React app with the site's shared header, a typed API client, and the screens every visitor can
reach before the main pages exist: signed out, signed in with no family, and the join page.

## Context
- `agents/design.md` §2 (frontend stack, one image), §10 (`/me`, `/join`), §11 items 5–6 and the header lines at the top of
  §11, §12 (look and feel), §13 (frontend tests).
- `app/main.py` already serves `web/dist` (assets under `/wishlists/assets/`, `index.html` fallback) when it exists.
- `scripts/validate.sh` runs `npm ci`, `npm run build` and `npm run test` in `web/` once `web/package.json` exists.
- Gotchas: Vite `base: "/wishlists/"`; React Router `basename="/wishlists"`; in dev, proxy `/wishlists/api` and
  `/shared` to `http://localhost:8000`. Writes must send `Origin` (browsers do for fetch POST). The site header is a
  custom element from `/shared/site-header.js`, served by engineerfamily's nginx, so in local dev it is simply missing.

## Tasks
### Task 1: Vite project
**Runs:** unattended
**Files:** web/package.json (new), web/package-lock.json (new), web/tsconfig.json (new), web/vite.config.ts (new), web/index.html (new)
**What:** React 18 + TypeScript strict + Vite + react-router-dom 6 + vitest + @testing-library/react + jsdom. Scripts:
`build` = `tsc --noEmit && vite build`, `test` = `vitest run`, `dev`. `index.html` loads `/shared/site-header.js`
(defer) and has `<ef-site-header active="wishlists"></ef-site-header>` above `#root`; title "Xmas Wishlists".
Generate the lockfile with `npm install --prefix web`.
**Validate:** `npm ci --prefix web && npm run --prefix web build` → exit 0
**Status:** ✅ 2026-12-01 (this commit)

### Task 2: API client and app frame
**Runs:** unattended
**Files:** web/src/api.ts (new), web/src/api.test.ts (new), web/src/main.tsx (new), web/src/styles.css (new)
**What:** `api.ts`: typed `get/post/put/patch/del` on `/wishlists/api` with JSON, `credentials: "same-origin"`, throwing
`ApiError {status, code, message}`; types for `/me`, `/dashboard`, profiles, items, shopping list, join. `main.tsx`:
router with routes `/`, `/p/:id`, `/p/:id/edit`, `/me`, `/admin/*`, `/join/:token` (pages not built yet render a simple
"Coming soon" placeholder), a `MeProvider` that loads `/me` once, and a gate: signed out → `SignedOut`; signed in with
no families and no kids (except on `/join/*` and `/admin/*` for admins) → `NoFamily`. `styles.css`: the §12 palette as
CSS variables, card, button, pill and layout basics, mobile-first. `api.test.ts`: error mapping and JSON handling with
a mocked `fetch`.
**Validate:** `npm run --prefix web test` → passes
**Status:** ✅ 2026-12-01 (this commit)

### Task 3: Signed-out, no-family and join screens
**Runs:** unattended
**Files:** web/src/components/States.tsx (new), web/src/pages/Join.tsx (new)
**What:** `SignedOut` (card, "Sign in with Google" → `login_url?next=<current /wishlists path>`), `NoFamily` (§11 item 6
text), `ErrorState` (message + Retry). `Join` per §11 item 5, using `GET/POST /join/{token}`; after joining, reload `/me`
and go to `/`.
**Validate:** `npm run --prefix web build` → exit 0
**Status:** ✅ 2026-12-01 (this commit; `States.tsx` landed with Task 2, whose gate uses it)

### Task 4: Node stage in the image
**Runs:** unattended
**Files:** Dockerfile (modify)
**What:** add a `node:22-slim` stage (plan said 20, which is past end of life) that runs `npm ci` and `npm run build` in `web/`, and copy its `web/dist` into the
python stage at the path `app/main.py` serves. Keep the non-root user and health check.
**Validate:** `docker build -t wishlists-check . && docker run -d --name wishlists-check -p 18080:8000 wishlists-check && sleep 5 && curl -s localhost:18080/wishlists/ | grep -c 'id="root"'; docker rm -f wishlists-check` → `1`
**Status:** ✅ 2026-12-01 (this commit)

## Validation
- `scripts/validate.sh` passes (PASS web build, PASS web test); CI green.

## Human test steps (preprod)
None yet (engineerfamily deploys later).

## Decisions
1. One image serves API and SPA, so engineerfamily needs one location and one service.
