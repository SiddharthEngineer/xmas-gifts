# Xmas Wishlists: implementation spec

The agent-facing copy of the design doc the user approved on 2026-12-01. Plans cite its sections by heading. If a plan and
this file disagree, the plan wins for its own scope; if this file is ambiguous, ask through the inbox (`/implement` §3).

## 1. What it is

A tab on engineerfamily.net at `/wishlists/` ("Xmas Wishlists") that replaces the 2023 Streamlit app (`streamlit_app.py`,
a Google Sheet with Name, Item, Description, Link, Claimed By). People sign in with the site's Google sign-in, belong to
one or more **families** (created only by the admin), keep one wishlist each, keep their **kids'** wishlists (kids are created by the admin), and
**claim** items on the lists of everyone they share a family with. Each giver tracks their claims on a private
**shopping list** (Purchased, Shipped, Delivered). Owners never learn what has been claimed.

## 2. Stack and layout

- Python 3.12, FastAPI, SQLAlchemy 2 **Core** (no ORM), psycopg 3 for Postgres, sqlite for tests and local dev,
  uvicorn (2 workers) on port 8000. Pinned runtime deps in `requirements.txt`.
- Frontend: React 18 + TypeScript + Vite in `web/`, React Router with `basename="/wishlists"`, plain CSS (CSS modules or
  one stylesheet; no UI framework), `@dnd-kit/sortable` for drag reorder. Vitest + Testing Library for component tests.
- One Docker image: a node stage builds `web/dist`; the python stage serves the API under `/wishlists/api/` and the built
  SPA under `/wishlists/` (static assets plus an `index.html` fallback for client routes). Non-root user, `HEALTHCHECK`
  on `/wishlists/api/health`, like Wordle's `Dockerfile`.
- Everything the app serves lives under `/wishlists/` (nginx passes the URI through unchanged).

```
app/            FastAPI package: main.py (create_app), config.py, db.py (tables + migrate), auth.py,
                one module per area: families.py, admin.py, profiles.py, items.py, claims.py, dashboard.py,
                seasons.py, preview.py, visibility.py
web/            Vite app (package.json, src/, index.html)
tests/          pytest (FastAPI TestClient on a temp sqlite DB)
scripts/        validate.sh, seed_demo.py
Dockerfile, .dockerignore, requirements.txt
```

Config (env, read once in `app/config.py`):

| Variable | Default | Meaning |
|---|---|---|
| `WISHLISTS_DATABASE_URL` | `sqlite:///./wishlists.db` | SQLAlchemy URL; prod/preprod `postgresql+psycopg://wishlists:…@postgres-db:5432/wishlists[_preprod]` |
| `WISHLISTS_DEV_EMAIL` | unset | Local dev only: act as this signed-in user when no auth header is present |
| `WISHLISTS_DEV_ADMIN` | `0` | Local dev only: `1` makes the dev user admin |
| `WISHLISTS_SITE_LOGIN_URL` | `/auth/login` | Sign-in link (`?next=<path>` appended) |
| `WISHLISTS_TODAY` | unset | Tests only: an ISO date that overrides "today" for season logic |

Schema changes go through `app/db.py:migrate()`: a `schema_version` table and an ordered list of migration functions,
each idempotent, run at startup inside one transaction (Postgres advisory lock so two workers don't race). Never edit a
released migration; append a new one.

## 3. Identity (header auth)

nginx runs `auth_request` against the site's Flask app and forwards these headers. The app trusts them because the
container publishes no port and only nginx can reach it. nginx always overwrites them, so a client can't forge them.

| Header | Value |
|---|---|
| `X-Auth-Request-Email` | the signed-in Google email; **absent or empty when signed out** |
| `X-Auth-Request-User` | Google `sub` |
| `X-Auth-Request-Preferred-Username` | display name, **percent-encoded** (`urllib.parse.unquote`) |
| `X-Auth-Request-Admin` | `"1"` for a site admin, else `"0"` |

`app/auth.py` exposes `current_user` (signed in or 401 `{"error":"signed_out"}`) and `optional_user` dependencies. On every
signed-in request it upserts `users` (email lowercased and stripped, name, sub, `last_seen_at` at most once a minute),
ensures the user has a person profile, and links any `memberships` / `profile_managers` rows waiting on that email
(`user_id` null). `require_admin` gives 403 unless the header says `1`. When `WISHLISTS_DEV_EMAIL` is set and the email
header is missing, act as that email (never set in compose files).

Writes (POST/PUT/PATCH/DELETE) must carry an `Origin` header equal to the request's own scheme+host, or no `Origin` and
`Sec-Fetch-Site: same-origin`; otherwise 403. Tests send `Origin: http://testserver`.

## 4. Data model

All ids are integers; timestamps are ISO-8601 UTC text (works on sqlite and Postgres). `season` is the Christmas year
(int). Lowercase every email on write.

| Table | Columns | Notes |
|---|---|---|
| `users` | id, email UNIQUE, google_sub, display_name, created_at, last_seen_at | |
| `profiles` | id, user_id UNIQUE NULL, display_name, avatar_url NULL, note TEXT default '', kind (`person`/`kid`), created_by (user id), created_at, reviewed_season INT NULL, nuclear_family_id NULL (ON DELETE SET NULL) | One `person` per user; `kid` rows have user_id NULL; only kids use nuclear_family_id |
| `profile_managers` | profile_id, email, user_id NULL, added_by, added_at; PK (profile_id, email) | Only for kid profiles; a kid's managers are its parents. The admin can create a kid (`created_by`) and add its managers (`added_by`) without being a manager |
| `families` | id, name, slug UNIQUE, invite_token UNIQUE, invite_enabled BOOL default true, created_at, archived_at NULL | |
| `memberships` | family_id, email, user_id NULL, source (`admin`/`link`), joined_at; PK (family_id, email) | |
| `nuclear_families` | id, name, created_at, admin_family_id NULL (families, ON DELETE SET NULL) | A household (§5); `families` stay the extended families. `admin_family_id` is the family dashboard it was created in or attached to: placement only, no visibility or claims |
| `nuclear_members` | nuclear_family_id (CASCADE), email PK, user_id NULL, added_at | The household's adults. Email is the key, so a person is in at most one nuclear family; pending until sign-in, like `memberships` |
| `items` | id, profile_id, season, title, description default '', url NULL, price_cents NULL, currency default 'USD', image_url NULL, quantity default 1, most_wanted BOOL default false, position INT, status (`active`/`pending_review`/`deleted`), created_at, edited_at | |
| `claims` | id, item_id NULL, recipient_profile_id, giver_id (user), season, custom_title NULL, custom_url NULL, price_cents NULL, claimed_at, purchased_at NULL, shipped_at NULL, delivered_at NULL, closed BOOL default false | One open claim per item: UNIQUE (item_id) where item_id is not null and not closed (enforce in a transaction; a partial index on Postgres is fine) |
| `ignores` | giver_id, recipient_profile_id, season; PK (all three) | |

Invite tokens: `secrets.token_urlsafe(16)` (22 chars); compare with `secrets.compare_digest`. Slugs from names, made unique.

## 5. Visibility (the core rule)

- A user's **families** = families with a membership row for their user id (not archived).
- A kid profile's **families** = union of the families of its managers (managers that have signed in) and of the
  signed-in members of its nuclear family.
- A person profile's families = its user's families.
- `can_view(user, profile)`: the profile is the user's own, or the user manages it, or the user's families intersect the
  profile's families. Anything else is 404 (never 403, so existence doesn't leak).
- `can_edit(user, profile)`: own person profile, or a manager of the kid profile.
- **Extended vs nuclear families.** `families` are extended families: they alone decide who sees whom. A **nuclear
  family** is a household that gives gifts together; the admin creates it, adds adults by email (one nuclear family per
  person) and puts kids in it. A user **manages** a kid if they have a manager row for it (its own parents) **or** the kid
  is in their nuclear family (`managed_kid_ids`). Kids keep their parent rows, so a parent in another household still
  manages the kid, and a kid always keeps at least one: deleting a kid removes its manager rows and takes it out of its
  nuclear family. Being in a nuclear family changes no visibility on its own beyond reaching the kid's families above.
- The **dashboard** lists every profile the user can view through a shared family, excluding the user's own person
  profile, each once, with the names of the shared families (the user's families ∩ the profile's families).
- `visibility.py` holds these as plain functions over a connection; every router uses them. Test them hard.

## 6. Owner view, giver view, spoilers

Two serializations of a list's items:

- **Owner view** (`view=owner`): only for `can_edit`. Fields: id, title, description, url, price_cents, currency,
  image_url, quantity, most_wanted, position, edited_at. **No claim information of any kind**: no `claimed` field, no
  counts, and ordering only by `position`. A test must assert the JSON contains no key with "claim" in it.
- **Giver view** (default): for viewers who can view. Adds `claimed: bool`, `claimed_by_me: bool` and
  `claimed_by: str | null`. `claimed_by_me` means the claim is **shared with** the viewer (below); `claimed_by` is the
  claimer's name only on a shared claim someone else made, else null. Otherwise never the claimer's identity. Sort:
  unclaimed first, then by position (the client can re-sort).
- **Shared claims** (`visibility.shared_with_me`, plan wishlists-14): a nuclear family gives as one. A claim is shared
  with its giver, and with the other signed-in adults of the giver's nuclear family **when the recipient is outside that
  household**. A claim for someone inside it (a spouse, a household kid: `household_profile_ids`) stays private to its
  giver; the rest of the household sees only an anonymous `claimed`. Sharing is worked out on read: a claim keeps its
  giver, so moving someone between nuclear families needs no data change. People without a nuclear family see no
  change. A household member's claim is shared only on a recipient the viewer can view themselves.
- A kid's managers get the giver view when they open the kid from the dashboard and the owner view in the editor: they
  may claim on their own kid's list. A person can never claim on their own list (409).
- Deleting or editing an item never looks at claims. Delete = `status='deleted'`. A claim whose item is deleted shows
  `item_removed: true` on the giver's shopping list; one whose item's `edited_at` is after `claimed_at` shows
  `item_edited: true`.
- Leaving or being removed from a family: the user's **unpurchased** open claims on profiles they can no longer view are
  deleted; purchased claims stay (closed=false) but their item details stay visible on the shopping list only.
- The admin endpoints never return claims.

## 7. Claims, shopping list, status

- `POST /items/{id}/claim`: viewer must `can_view` the item's profile, must not own it (a kid's manager may), item must be
  `active` in the current season and have no open claim (409 `already_claimed`). Creates a claim with `price_cents` copied.
- `DELETE /items/{id}/claim`: only an open claim shared with you (§6); 409 `purchased` once `purchased_at` is set.
- `GET /shopping-list`: the open claims shared with you (§6) for the current season, so a household's shopping lists
  match except for each member's private gifts to the household. Grouped by recipient profile, with item details
  (title, url, price, image) or the custom fields, the three timestamps, `item_removed`, `item_edited`, `giver_name`,
  `mine` (you made it), and a total over them all.
- `POST /shopping-list` `{recipient_profile_id, title, url?, price_cents?}`: a custom gift (item_id NULL) for a profile
  you can view.
- `PATCH /claims/{id}` `{purchased?: bool, shipped?: bool, delivered?: bool}`: any claim shared with you (one 404
  otherwise); ticking a later stage sets the earlier
  ones; unticking an earlier stage clears the later ones.
- `DELETE /claims/{id}`: a shared custom claim, or a claim whose item was removed, or an unpurchased claim.
- **Status** of a recipient for a giver (dashboard): over the open claims for that recipient this season shared with the
  giver (their household's for a recipient outside it, only their own for one inside it):
  none → `not_started` (grey); any claim not purchased → `claimed` (yellow); all purchased, any not delivered →
  `purchased` (green; shipped counts as purchased); all delivered → `delivered` (dark green).
- `PUT /ignores/{profile_id}` `{ignored: bool}`. Ignored rows sort last and don't count toward "done". Ignores stay per
  person, even in a nuclear family.

## 8. Seasons

- `current_season(today)`: the year of `today` if `today >= Jan 15` of that year, else the previous year. (On
  2026-12-01 it is 2026; on 2027-01-10 still 2026; from 2027-01-15 it is 2027.) `WISHLISTS_TODAY` overrides today.
- Rollover is lazy, per profile: when a profile with `reviewed_season < current` (or NULL with items from an older
  season) is read by an editor, its items from older seasons that are `active` become `pending_review`, and open claims
  from older seasons get `closed = true`.
- `GET /profiles/{id}/review` (editor): the pending items. `POST /profiles/{id}/review` `{keep: [ids], remove: [ids]}`:
  kept items move to the current season as `active` (keep position order), removed ones become `deleted`; then set
  `reviewed_season`. Givers never see `pending_review` items. The editor UI shows the pop-up while pending items exist.

## 9. Link preview

`POST /items/preview {url}` → `{title?, image_url?, price_cents?, currency?, site_name}`. Only http/https; resolve the
host and refuse private, loopback, link-local, multicast and reserved addresses (check every redirect hop, at most 3);
5 s total timeout; read at most 1 MB; a browser-like User-Agent. Parse `og:title`, `og:image`, `og:site_name`,
`product:price:amount`/`og:price:amount`, `product:price:currency`, then JSON-LD `Product.offers.price`, then `<title>`.
Any failure → 200 with only `site_name` (the host without `www.`). Rate limit: 20 per user per minute (in memory).
Tests mock the network (no real HTTP in tests).

## 10. API

All JSON under `/wishlists/api`. Errors: `{"error": "<code>", "message": "<human text>"}` with a fitting status.

| Method + path | Who | Returns / does |
|---|---|---|
| `GET /health` | anyone | `{"ok": true}` |
| `GET /me` | anyone | `{signed_in, email, name, admin, profile, kids:[profile], families:[{id,name}], login_url}` (signed out: `signed_in:false`, `login_url`) |
| `GET /dashboard` | signed in | `{season, people:[{profile_id, name, avatar_url, kind, families:[name], ideas, status, ignored}], done, total}` |
| `PUT /ignores/{profile_id}` | viewer | `{ignored}` |
| `GET /profiles/{id}?view=owner\|giver` | viewer / editor | `{profile:{id,name,kind,note,avatar_url}, can_edit, items:[…]}`; giver items add `claimed, claimed_by_me, claimed_by` (§6) |
| `PATCH /profiles/{id}` | editor | name, note, avatar_url |
| `POST /profiles` | admin | legacy: create a kid `{name}`; the admin becomes its first manager. 403 `forbidden` for anyone else (plan wishlists-18); admins normally use `POST /admin/kids` |
| `DELETE /profiles/{id}` | kid manager | delete a kid (and its items) |
| `GET/POST /profiles/{id}/managers`, `DELETE /profiles/{id}/managers/{email}` | kid manager | list / add `{email}` / remove (not the last one) |
| `POST /profiles/{id}/items`, `PATCH /items/{id}`, `DELETE /items/{id}` | editor | create (position = end) / edit (sets edited_at) / soft delete |
| `PUT /profiles/{id}/items/order` | editor | `{ids:[…]}` full order of active items |
| `GET/POST /profiles/{id}/review` | editor | §8 |
| `POST /items/preview` | signed in | §9 |
| `POST/DELETE /items/{id}/claim` | giver | §7 |
| `GET/POST /shopping-list`, `PATCH/DELETE /claims/{id}` | giver | §7; each line carries `giver_name` and `mine` |
| `GET /join/{token}` | anyone | `{family:{name, members}, member: bool}`; 404 if unknown, disabled or archived |
| `POST /join/{token}` | signed in | join (source `link`); idempotent |
| `DELETE /families/{id}/membership` | member | leave (§6 claim cleanup) |
| `GET/POST /admin/families`, `PATCH/DELETE /admin/families/{id}` | admin | list with member counts / create `{name}` / rename / archive |
| `GET /admin/families/{id}` | admin | members (email, name, source, joined_at, signed_in), kids shown through parents, invite URL and state |
| `POST /admin/families/{id}/members` `{emails:[…]}`, `DELETE /admin/families/{id}/members/{email}` | admin | add (source `admin`) / remove |
| `POST /admin/families/{id}/invite` `{enabled?: bool, rotate?: bool}` | admin | toggle / new token |
| `GET /admin/overview` | admin | per profile: name, kind, families, item count. No claims |
| `GET /admin/kids` | admin | every live kid (has a manager row), by name: `{kids:[{id, name, avatar_url, parents:[{email, name, signed_in}], families:[name]}]}`. No claims |
| `POST /admin/kids` `{name, parent_emails:[…], family_id?, nuclear_family_id?}` | admin | create a kid with these parents (at least one valid email, else 422 `invalid`); the admin is a parent only if listed. 201 `{kid}`. With both ids (plan wishlists-17; one alone is 422 `invalid`) the kid is created in that household in the same transaction, adding `nuclear_family`: the family must exist (404) and be active (409 `archived`), the household exist (404) and show on its dashboard (409 `unrelated`), and every parent be on its roster, pending too (422 `not_member`); any refusal leaves no kid |
| `POST /admin/kids/{id}/parents` `{email}` | admin | add a parent (pending until they sign in); idempotent. `{kid}` |
| `DELETE /admin/kids/{id}/parents/{email}` | admin | remove a parent (§6 claim cleanup); 409 `last_parent` if no manager row would be left. `{kid}` |
| `GET /admin/nuclear-families` | admin | `[{id, name, members:[{email, name, signed_in}], kids:[{id, name}]}]` by name. No claims |
| `GET /admin/nuclear-families?family_id=` | admin | a family dashboard: `{family_id, archived, nuclear_families:[… + anchored], unlinked:[…]}`. Households anchored to the family, or linked to it by an adult on its roster (by email, pending too) or by a live kid it can see (§5); one household can show on several dashboards. An archived family shows its anchored and roster-linked households. `unlinked`: households anchored nowhere and linked to no active family (empty when archived). 404 if no such family |
| `POST /admin/nuclear-families/{id}/attach` `{family_id}` | admin | anchor an `unlinked` household to an active family; changes no members, kids or claims. 409 `linked` if it isn't unlinked, 409 `archived`, 404 |
| `POST /admin/nuclear-families` `{name, family_id?}`, `PATCH/DELETE /admin/nuclear-families/{id}` | admin | create (201; anchored to `family_id`, 404 if missing, 409 `archived`) / rename / delete (its kids keep their parents and leave it; §6 claim cleanup) |
| `POST /admin/nuclear-families/{id}/members` `{emails:[…]}` | admin | `{added, skipped, invalid, elsewhere}`; `elsewhere` = already in another nuclear family, not moved |
| `DELETE /admin/nuclear-families/{id}/members/{email}` | admin | remove an adult (§6 claim cleanup) |
| `PUT/DELETE /admin/nuclear-families/{id}/kids/{profile_id}` | admin | put a live kid in (moving it from any other) / take it out; 409 `no_parent` if it has no manager row of its own |

## 11. Pages (web/)

Every page loads the site header: `<script src="/shared/site-header.js" defer></script>` and
`<ef-site-header active="wishlists"></ef-site-header>` at the top (engineerfamily adds the tab). Mobile-first; check
390 px and 1280 px.
Every page but the dashboard starts with a "← Return to Dashboard" link at the top left, above its heading (one shared
component); a family's admin dashboard instead starts with "← Return to Admin" (to `/admin`). The editor has no giver preview: you can't claim on your own list, so a giver's view of it adds nothing.

1. **Dashboard `/`**: "Christmas {season}" header with "{done} of {total} done"; **My wishlists** bar (chips: "Me" and
   each kid, each linking to its editor; no kid creation: the admin adds kids in the household editor); **people table** (Name with avatar, family tags and a "kid" tag;
   Ideas; Status pill with its word; Ignore checkbox). Row click → `/p/:id`. Filters: All / Not started / In progress /
   Done; family picker when in more than one family. Ignored rows greyed and last. **Families** menu with Leave (confirm).
   **Shopping list** below: grouped by person; item (linked), price, Purchased / Shipped / Delivered checkboxes,
   Unclaim (until purchased), "Removed from their list" / "Edited since you claimed" tags, "+ Gift not on their list"
   per person, total at the bottom.
2. **Wishlist `/p/:id`** (giver view): name, avatar, note, grid of gift cards (1 column < 640 px, 2 < 960 px, else 3–4).
   Card: 4:3 image or gift-box placeholder, title, price, store (host of the url), description clamped to 3 lines, star
   for most wanted, quantity badge if > 1, **Visit store**, **Claim** / "Claimed" badge (dimmed) / "Claimed by you" +
   **Unclaim**. Sort menu: most wanted, price, newest. If the viewer can edit, an "Edit list" button.
3. **Editor `/me` and `/p/:id/edit`** (owner view): switcher "Editing: Me ▾ / kid…" (no "+ Add a kid"; an old `?addKid=1` link is ignored); **Add a gift** card first opening
   a sheet (URL field that calls preview on paste and pre-fills; title, description, price, quantity, most wanted);
   cards edit in place, drag to reorder, delete with a confirm; note editor. Kid lists: **Kid settings** (rename, photo
   URL, co-managers add/remove, delete kid). **New-season pop-up** when `/review` has items: rows with Keep/Remove,
   Keep all, Remove all, Done.
4. **Admin `/admin`** (admin only, else 404 page): one **Families** table whose last row adds a family, and the season
   **overview** table below it (loads on its own). Admin tables add through an **expandable last row**: a full-width
   "+ Add …" button (there even when the table is empty) that opens one field with Add and Cancel in the row; the
   field takes focus, Enter adds, Escape cancels, focus returns to the button on cancel or success, the value stays
   on an error, and a second submit waits for the first. Each family opens its **dashboard** `/admin/families/:id`
   (plan wishlists-16: "← Return to Admin" is its only way back): rename, archive, members table with Remove and a
   "+ Add member" row (one email per add, sent as a one-element list; the only way to add people to the family; an
   existing member or an invalid address is reported in the row), invite link
   Copy / Turn off-on / Rotate; **Nuclear families** (plan wishlists-17; no separate Kids section): the dashboard's
   households (plan wishlists-15, §10), each a keyboard disclosure whose collapsed row shows only its name. Open, it
   shows the name with Edit (a field with Save and Cancel; Escape cancels, focus returns to Edit), **Adults** (Remove
   with a confirm; the roster picker right below, an adult already in a household shown as a conflict and not sent),
   **Kids** (each with Parents: the parent list, "not signed in yet" when pending, Remove with a confirm except on
   the last parent, Add parent from the roster; Take out with a confirm), a kid-name field with **Add kid** whose
   roster parent checklist appears while typing (the household's roster adults start ticked; at least one) and
   creates the kid in the household in one request, a picker to put in one of the family's kids (seen through a
   parent, or with a pending parent on the roster; confirming first when it moves from another household), and Delete
   (confirm). Empty Adults and Kids show no message. Panels stay open across writes and start closed on another
   family. Family kids in no household shown here are listed under **Kids without a household here** with their
   parents and a household to put them in. Create (anchored here) and, when there are any, **Unlinked households** to
   attach. Pickers label people "Name (email)" or "email · not signed in yet". An
   archived family's dashboard shows its households without changes. The old `/admin/overview`, `/admin/kids` and
   `/admin/nuclear` redirect to `/admin`.
5. **Join `/join/:token`**: signed out → "Sign in with Google to join {family}" linking to
   `{login_url}?next=/wishlists/join/{token}`; signed in → "Join {family}?" + member count + Join → dashboard; already a
   member → redirect to dashboard; dead link → "This invite link isn't active. Ask Siddharth for a new one."
6. **States**: signed out anywhere → card with "Sign in with Google" (`?next=` the current path). Signed in with no
   family and no kids → "You're not in a wishlist family yet. Ask Siddharth to add you, or use the invite link he sends
   you." Errors show a friendly message with Retry.

## 12. Look and feel

Off-white page `#faf7f2`; white cards, 12 px radius, soft shadow; accent deep green `#1f5f4a` (primary buttons, links);
cranberry `#b3263b` for badges (most wanted, Claimed). Status pills: not started `#e5e7eb`/dark text, claimed `#fde68a`,
purchased `#86efac`, delivered `#166534` with white text; the word is always shown. System font stack, card title 16 px
semibold, price 18 px bold, store 13 px grey. 44 px minimum tap targets. Calm and festive; no snowflakes or clip art.
Optimistic UI for checkboxes and claims, rolled back with a toast on error.

## 13. Testing

- pytest with FastAPI `TestClient`; a fixture builds the app on a fresh temp sqlite DB and helpers that send the auth
  headers (`as_user(email, admin=False)`). Postgres-only SQL is not allowed: keep to the common subset.
- Required spoiler tests: the owner view and every owner-facing response contain no claim data; the dashboard never
  lists your own person profile; a non-member gets 404 for a profile, an item and a claim.
- Frontend: vitest for the status pill, the cascade logic of the shopping-list checkboxes and the API client; the build
  (`npm run build`) must pass with `tsc --noEmit` strict.
