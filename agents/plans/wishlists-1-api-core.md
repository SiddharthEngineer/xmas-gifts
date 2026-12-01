# Plan: Wishlists 1/10: FastAPI core (schema, header auth, health, /me, Docker image)
**Status:** ✅ Done 2026-12-01 (PR pending review)
**Risk:** review (new Dockerfile and the auth layer every later plan trusts)
**Queue:** yes

## Goal
The repo becomes a FastAPI app that serves `/wishlists/api/health` and `/wishlists/api/me`, knows who the visitor is from
engineerfamily's nginx headers, creates the whole database schema, and ships as a Docker image. Later plans add one area
each on top of it. The Streamlit app is already gone (tag `v0.1.0` keeps it).

## Context
- `agents/design.md` §2 (stack, layout, config, migrations), §3 (identity), §4 (data model), §10 rows `/health`, `/me`,
  §13 (testing). Read these sections; they are the spec.
- Wordle's image is the pattern for the Dockerfile: `python:3.12-slim`, non-root user, `HEALTHCHECK` with urllib, uvicorn
  on 8000 (https://github.com/SiddharthEngineer/Wordle/blob/main/Dockerfile).
- `scripts/validate.sh` runs py_compile on `app/` and pytest (via uv, with `requirements.txt` + pytest + httpx) once
  `tests/test_*.py` exist. CI runs it and, once a `Dockerfile` exists, builds the image and polls the health URL.
- Gotchas: the name header is percent-encoded; the email header is absent or empty when signed out; Admin is `"1"`/`"0"`.
  Timestamps are ISO text so sqlite and Postgres behave the same. Use SQLAlchemy Core only.

## Tasks
### Task 1: Package, config and schema
**Runs:** unattended
**Files:** app/__init__.py (new), app/config.py (new), app/db.py (new), requirements.txt (modify)
**What:** `requirements.txt`: pinned fastapi, uvicorn[standard], sqlalchemy (2.x), psycopg[binary] (3.x), httpx.
`config.py`: `Settings` dataclass from env per §2, `get_settings()` cached. `db.py`: `metadata` with every table in §4
(exact columns, defaults, PKs, uniques), `make_engine(url)`, `migrate(engine)` with a `schema_version` table and an
ordered `MIGRATIONS` list (migration 1 = `metadata.create_all`), a Postgres advisory lock around it, and
`now_iso()`. Index `claims(item_id)` and `memberships(user_id)`.
**Validate:** `uv run -q --no-project --python 3.12 --with-requirements requirements.txt python -c "from app.db import metadata; print(sorted(metadata.tables))"` → the eight tables of §4 plus `schema_version`
**Status:** ✅ 2026-12-01 (this commit)

### Task 2: Header auth, app factory, /health and /me
**Runs:** unattended
**Files:** app/auth.py (new), app/main.py (new)
**What:** `auth.py` per §3: `optional_user`, `current_user` (401 `signed_out`), `require_admin` (403), the upsert of
`users` + person profile, linking waiting `memberships`/`profile_managers` rows by email, dev mode. `main.py`:
`create_app(settings=None) -> FastAPI`, runs `migrate` on startup, an `APIRouter(prefix="/wishlists/api")` with `GET
/health` → `{"ok": true}` and `GET /me` per §10 (families and kids from the tables, empty lists when none). A middleware
enforcing the same-origin rule for writes (§3). Error handler giving `{"error","message"}`. Static serving: if
`web/dist/index.html` exists, serve `/wishlists/assets/*` from it and return `index.html` for any other non-API
`/wishlists/...` GET; otherwise `/wishlists/` returns a tiny HTML page "Xmas Wishlists is coming soon". `app = create_app()`
at module level for uvicorn.
**Validate:** `scripts/validate.sh` → PASS lines
**Status:** ✅ 2026-12-01 (this commit)

### Task 3: Tests
**Runs:** unattended
**Files:** tests/conftest.py (new), tests/test_core.py (new)
**What:** `conftest.py`: an `app` fixture on a temp-file sqlite DB, a `client` fixture, and `headers(email, name="Test",
admin=False)` returning the four auth headers plus `Origin: http://testserver`. `test_core.py`: health; `/me` signed out
(`signed_in` false, `login_url`); `/me` signed in creates one user and one person profile (twice → still one); a
percent-encoded name is decoded; admin `"1"` vs `"0"`; a membership row with only an email gets its `user_id` on first
sign-in; a POST without a same-origin `Origin` gets 403; dev mode acts as `WISHLISTS_DEV_EMAIL` only when set; migrate
twice is a no-op.
**Validate:** `scripts/validate.sh` → `PASS pytest`
**Status:** ✅ 2026-12-01 (this commit)

### Task 4: Docker image and docs
**Runs:** unattended
**Files:** Dockerfile (new), .dockerignore (new), AGENTS.md (modify)
**What:** `Dockerfile` like Wordle's: `python:3.12-slim`, install requirements, copy `app/` only (plan 6 adds a node stage
that builds `web/dist`), non-root uid 10001, `EXPOSE 8000`,
`HEALTHCHECK` on `http://127.0.0.1:8000/wishlists/api/health`, `CMD uvicorn app.main:app --host 0.0.0.0 --port 8000
--workers 2`. The default DB URL inside the image is sqlite under `/tmp` so the CI health check works with no env.
`.dockerignore`: `.git`, `tests`, `web/node_modules`, `*.db`, `agents`. `AGENTS.md`: update the Map and Run sections.
**Validate:** `docker build -t wishlists-check . && docker run -d --name wishlists-check -p 18080:8000 wishlists-check && sleep 5 && curl -sf localhost:18080/wishlists/api/health; docker rm -f wishlists-check` → `{"ok":true}`
**Status:** ✅ 2026-12-01 (this commit)

## Validation
- `scripts/validate.sh` passes; CI `test` and `docker` jobs are green.

## Human test steps (preprod)
None yet: engineerfamily deploys the app in its own plans.

## Decisions
1. Schema for every later plan is created now, so later plans only add endpoints and migrations stay simple.
2. Header auth with no session of its own: the site's sign-in is the only login.
