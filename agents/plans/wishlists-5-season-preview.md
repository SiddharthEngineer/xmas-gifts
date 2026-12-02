# Plan: Wishlists 5/10: season rollover with keep/remove review, SSRF-safe link preview
**Status:** ✅ Done 2026-12-01
**Risk:** review (the preview fetches arbitrary URLs from the server)
**Depends on:** wishlists-4-claims
**Queue:** yes after wishlists-4-claims

## Goal
Last year's items never come back silently: in a new season an editor is asked which to keep. And pasting a product
link pre-fills the title, image and price, without letting anyone use the server to reach internal addresses.

## Context
- `agents/design.md` §8 (seasons), §9 (preview), §10 rows `/profiles/{id}/review`, `/items/preview`.
- `app/seasons.py` (`current_season`), `app/profiles.py`, `app/items.py` from plan 3; `httpx` is already in
  `requirements.txt`.
- Gotchas: rollover is lazy (done when an editor reads the profile), never a cron. Tests set `WISHLISTS_TODAY`. For the
  preview, resolve with `socket.getaddrinfo`, refuse if **any** resolved address is not global
  (`ipaddress.ip_address(a).is_global` false), connect only to a checked address, and repeat for every redirect.
  Tests must not touch the network: monkeypatch the resolver and use `httpx.MockTransport`.

## Tasks
### Task 1: Rollover and review
**Runs:** unattended
**Files:** app/seasons.py (modify), app/profiles.py (modify)
**What:** `rollover(conn, profile_id, season)` per §8 (old `active` → `pending_review`, old open claims → `closed`, sets
nothing else); call it when an editor reads `/profiles/{id}?view=owner`. `GET /profiles/{id}/review` →
`{season, items:[owner_item…]}`; `POST /profiles/{id}/review` `{keep, remove}` (every pending id exactly once; else 400),
kept items move to the current season as `active` at the end in their old order, removed → `deleted`, then
`reviewed_season = season`. The giver view and dashboard ideas count ignore `pending_review` items.
**Validate:** `scripts/validate.sh` → PASS lines
**Status:** ✅ 2026-12-01 (this commit)

### Task 2: Link preview
**Runs:** unattended
**Files:** app/preview.py (new), app/main.py (modify)
**What:** `POST /items/preview {url}` per §9: `fetch_preview(url, transport=None, resolver=None) -> dict` with the address
checks, ≤ 3 redirects (each re-checked), 5 s timeout, 1 MB cap (stream and stop), a parser built on `html.parser`
(`og:*`, `product:price:*`, JSON-LD `Product`/`Offer` price, `<title>`), price parsed to cents, and a per-user limit of
20 per minute (429). Failures return `{site_name}` only.
**Validate:** `scripts/validate.sh` → PASS lines
**Status:** ✅ 2026-12-01 (this commit)

### Task 3: Tests
**Runs:** unattended
**Files:** tests/test_seasons.py (new), tests/test_preview.py (new)
**What:** `current_season` on 2026-12-01, 2027-01-10, 2027-01-15; rollover marks items pending and closes claims; review
keep/remove, bad id sets 400, givers never see pending items, the owner view after review shows only kept items.
Preview: OG page → title/image/price; JSON-LD price; `<title>` fallback; refused `http://127.0.0.1`, `http://10.0.0.5`,
`http://169.254.169.254`, `file:///etc/passwd`, a public host resolving to a private address, a redirect to a private
address; oversize body stops at 1 MB; timeout → `{site_name}`; rate limit 429.
**Validate:** `scripts/validate.sh` → `PASS pytest`
**Status:** ✅ 2026-12-01 (this commit)

## Validation
- `scripts/validate.sh` passes.

## Human test steps (preprod)
None yet (no UI).

## Decisions
1. The review pop-up lists every old item, bought or not, so it gives nothing away.
2. Lazy rollover on read: no scheduler to run or forget.
