# Plan: Show "No access" when the site refuses the Wishlists API
**Status:** ✅ Done 2026-12-07
**Risk:** review (changes the app's top-level gate)
**Queue:** yes

## Goal
When `GET /wishlists/api/me` comes back 403 `{"error":"forbidden"}` (the engineerfamily site check refusing a signed-in
visitor), the app shows a plain "No access" card that says to ask an admin. It no longer shows "Something went wrong.
Please try again." with a Retry button that can never work. Found by browser QC:
https://github.com/SiddharthEngineer/agent-runner/issues/227#issuecomment-7480679158 (finding 2).

## Context
- `web/src/App.tsx:30-40` `Gate`: `if (me === null) return error ? <ErrorState …/> : <Loading />;` shows the generic error
  for every `/me` failure.
- `web/src/api.ts:34-52` `request`: a non-OK JSON body becomes `ApiError(status, body.error, body.message ?? "Something went wrong…")`.
  The site's refusal (engineerfamily `services/app/auth.py` `denied()`) is `403 {"error":"forbidden"}` with no message,
  and `401 {"error":"sign_in_required"}` when signed out.
- `web/src/components/States.tsx:27-70`: `Card`, `SignedOut`, `ErrorState` to mirror. The SPA may be served from cache
  (see `wishlists-qc-1-shell-no-cache`), so this state is reachable even after that fix if the site's rules change
  while the page is open.
- `web/src/App.test.tsx`: existing gate tests mock `fetch`; add cases there.

## Tasks
### Task 1: NoAccess state
**Runs:** unattended
**Files:** web/src/components/States.tsx (modify), web/src/App.tsx (modify), web/src/App.test.tsx (modify)
**What:** Add `NoAccess()` to `States.tsx`: a `Card` with `<h1>No access</h1>` and "You don't have access to Xmas
Wishlists. Ask an admin.", and no Retry button. In `Gate`, when `error?.status === 403` show `<NoAccess />`. When
`error?.status === 401`, show `SignedOut` with the default login URL the app already uses for signed-out visitors.
Leave every other error on `ErrorState`. Tests (write first): `/me` → 403 `{"error":"forbidden"}` renders "No access" and no
"Retry". `/me` → 500 still renders the Retry button.
**Validate:** `scripts/validate.sh` → PASS (web test includes the new cases).
**Status:** ✅ 2026-12-07 (844dff3)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
1. In the browser's devtools on `https://preprod.engineerfamily.net/wishlists/` (signed in as an account preprod gives no
   pages to, with the app shell already loaded), reload with the cache disabled, then without: in both cases you see
   "No access", never "Something went wrong".

## Decisions
1. The 401 case reuses `SignedOut`, so a session that expires mid-visit gets a sign-in button instead of Retry.
