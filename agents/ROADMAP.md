# xmas-gifts Roadmap

The single tracker. Each row links to a plan in `agents/plans/`; the agent-runner builds them in order (intake queues each
plan from `main` through its `**Queue:**` line). Spec: [design.md](design.md).

Status: ⏳ queued · 🔄 in progress · 🟡 code done, user steps pending · ⏸ blocked · ✅ done

## Active

| ID | Initiative | Plan | Risk | Status | Depends on |
|---|---|---|---|---|---|
| W1 | FastAPI core: schema, header auth, /health, /me, Docker image | [wishlists-1-api-core](plans/wishlists-1-api-core.md) | review | 🔄 | - |
| W2 | Families, invite links, join/leave, admin API, visibility | [wishlists-2-families](plans/wishlists-2-families.md) | review | 🔄 | W1 |
| W3 | Profiles, kids and co-managers, items, owner vs giver view | [wishlists-3-items](plans/wishlists-3-items.md) | low | 🔄 | W2 |
| W4 | Claims, shopping list, status, Ignore, dashboard API | [wishlists-4-claims](plans/wishlists-4-claims.md) | review | 🔄 | W3 |
| W5 | Season rollover review, SSRF-safe link preview | [wishlists-5-season-preview](plans/wishlists-5-season-preview.md) | review | 🔄 | W4 |
| W6 | React shell in the image: routing, API client, sign-in, no-family, join | [wishlists-6-web-shell](plans/wishlists-6-web-shell.md) | review | 🔄 | W5 |
| W7 | Dashboard: status colors, My wishlists bar, shopping list | [wishlists-7-web-dashboard](plans/wishlists-7-web-dashboard.md) | low | 🔄 | W6 |
| W8 | giftful-style wishlist page and editor | [wishlists-8-web-wishlist](plans/wishlists-8-web-wishlist.md) | low | 🔄 PR open | W7 |
| W9 | Kid profiles, list switcher, kid settings, new-season pop-up | [wishlists-9-web-kids-season](plans/wishlists-9-web-kids-season.md) | low | 🔄 PR open | W8 |
| W10 | Admin pages and the preprod demo seed | [wishlists-10-web-admin](plans/wishlists-10-web-admin.md) | low | 🔄 PR open | W9 |
| QC1 | Serve the app shell with `Cache-Control: no-cache` (browser QC of v1.7.8, finding 1) | [wishlists-qc-1-shell-no-cache](plans/wishlists-qc-1-shell-no-cache.md) | review | 🔄 PR open | W10 |
| QC2 | Show "No access" when the site refuses `/me` with 403 (browser QC of v1.7.8, finding 2) | [wishlists-qc-2-no-access-state](plans/wishlists-qc-2-no-access-state.md) | review | 🔄 PR open | W10 |
| QC3 | Keep the dashboard status filter on one row at 390 px (browser QC, finding 3) | [wishlists-qc-3-filter-pills-390](plans/wishlists-qc-3-filter-pills-390.md) | review | 🔄 PR open | W10 |
| QC4 | Admin members table without mid-word breaks at 390 px (browser QC, finding 4) | [wishlists-qc-4-admin-table-390](plans/wishlists-qc-4-admin-table-390.md) | review | 🔄 PR open | W10 |
| QC5 | Keyboard reorder in list order, announcements that name the gifts (browser QC, finding 5) | [wishlists-qc-5-keyboard-reorder](plans/wishlists-qc-5-keyboard-reorder.md) | review | 🔄 PR open | W10 |
| QC6 | Keyboard reorder that moves the right way when the page is scrolled (browser QC round 2, finding 1) | [wishlists-qc-6-keyboard-reorder-scroll](plans/wishlists-qc-6-keyboard-reorder-scroll.md) | review | 🔄 PR open | QC5 |
| QC7 | Full-width "Add by email" box on the admin family page (browser QC round 2, finding 2) | [wishlists-qc-7-add-by-email-field](plans/wishlists-qc-7-add-by-email-field.md) | review | 🔄 PR open | W10 |
| W11 | "← Return to Dashboard" on every inner page; drop "View as giver" | [wishlists-11-nav-return](plans/wishlists-11-nav-return.md) | review | 🔄 PR open | - |
| W12 | Admin adds kids and chooses their parents (Admin → Kids) | [wishlists-12-admin-kids](plans/wishlists-12-admin-kids.md) | review | 🔄 PR open | - |
| W13 | Nuclear families 1/2: data, kid management, admin page | [wishlists-13-nuclear-1-admin](plans/wishlists-13-nuclear-1-admin.md) | review | 🔄 PR open | W12 |
| W14 | Nuclear families 2/2: shared claims, shopping list and status | [wishlists-14-nuclear-2-shared-claims](plans/wishlists-14-nuclear-2-shared-claims.md) | review | 🔄 PR open | W13 |
| W15 | Consolidate wishlist admin around family dashboards | [wishlists-15-admin-family-dashboard](plans/wishlists-15-admin-family-dashboard.md) | review | 🔄 PR open | W14 |
| W16 | Inline add rows and return navigation | [wishlists-16-admin-add-rows](plans/wishlists-16-admin-add-rows.md) | review | 🔄 PR open | W15 |
| W17 | Compact nuclear family editor and kid creation | [wishlists-17-admin-household-editor](plans/wishlists-17-admin-household-editor.md) | review | 🔄 PR open | W16 |
| W18 | Restrict kid creation to admins | [wishlists-18-admin-only-kid-creation](plans/wishlists-18-admin-only-kid-creation.md) | review | 🔄 PR open | W17 |

Then engineerfamily's `wishlists-1-service` and `wishlists-2-route` deploy it to preprod (tracked in engineerfamily's ROADMAP).

## Manual steps (the user)

| ID | Step | Done |
|---|---|---|
| X1 | Runner setup: `repos/xmas-gifts.env`, intake, tag `v0.1.0` promoted, `/srv/xmas-gifts-{preprod,prod}`, preprod DB password (done by Claude with the user's OK, 2026-12-01) | ☑ |
| X2 | GitHub: Settings → General → "Allow auto-merge" on this repo (the runner's token can't change repo settings) | ☐ |
| X3 | Review on preprod; then prod: `WISHLISTS_DB_PASSWORD` in prod's `.env`, `make wishlists-db-init`, `make prod-release` | ☐ |

## Decisions
- 2026-12-01 (user): claims anonymous to everyone; owners and a kid's managers (in edit mode) see no claim state; tracking
  per claimed item on the shopping list; the dashboard shows a color status per person; owners may always delete; invite
  links join instantly; no group gifts; unbought items come back only through the new-season keep/remove pop-up.
