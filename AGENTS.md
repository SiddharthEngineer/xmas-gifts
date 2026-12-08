# AGENTS.md (auto-loaded through CLAUDE.md; keep it short)

xmas-gifts: **Xmas Wishlists**, a family wishlist app served by engineerfamily at `engineerfamily.net/wishlists/`.
People sign in with the site's Google sign-in, belong to families the admin creates, keep a giftful-style wishlist
(and their kids'), claim items on each other's lists and track their gifts on a private shopping list. Owners never
see what has been claimed. The Streamlit version (2023) is tag `v0.1.0`.

## Map
- `agents/design.md`: the approved spec. Every plan cites its sections; read those before coding.
- `agents/plans/wishlists-*.md`: the build, one plan per runner run; `agents/ROADMAP.md`: status.
- `app/`: FastAPI. `main.py` (`create_app`, `/health`, `/me`, same-origin write check, JSON errors, SPA serving),
  `config.py` (env, §2), `db.py` (every table of §4, `migrate()`: append to `MIGRATIONS`, never edit one), `auth.py`
  (nginx header auth: `optional_user`, `current_user`, `require_admin`). `tests/`: pytest (`conftest.py` fixtures `app`,
  `client`, `headers(email, name, admin)`). `web/`: React + Vite (`src/api.ts` client, `src/me.tsx` `/me` context, `src/App.tsx` routes and gate). `Dockerfile`: python:3.12-slim, uid 10001.
- `agents/runner.toml`: how the shared agent-runner sees this repo (validate, risk gate, `[release]` tags every merge
  `vX.Y.Z`, `[intake]` queues plans pushed to `main` with `**Queue:** yes`).
- `data/`: 2023 snapshots of the old Google Sheet; history only.

## Run
`WISHLISTS_DEV_EMAIL=you@example.com uv run --no-project --python 3.12 --with-requirements requirements.txt uvicorn
app.main:app --reload`, then `http://127.0.0.1:8000/wishlists/api/me` (sqlite `./wishlists.db`; dev email stands in for
the sign-in headers). Image: `docker build -t wishlists . && docker run -p 8000:8000 wishlists`.

Demo data: `python -m scripts.seed_demo --member you@example.com` (repeat `--member`; in the container:
`docker compose exec wishlists python -m scripts.seed_demo --member …`) creates or tops up "Demo Family" (three
`demo.*@example.com` people with items and claims, "Demo Kid") in `WISHLISTS_DATABASE_URL`. Idempotent; it never touches
other families.

## Validate
`scripts/validate.sh`: one PASS line per step (`bash -n`, py_compile, pytest via `uv`, web build and tests via npm).
Each step runs once its part exists. CI runs it, then builds the Docker image and polls `/wishlists/api/health`.

## Rules
- Public repo: never commit secrets, `.env` files or real people's data (the seed uses example.com addresses).
- A merge deploys nothing: engineerfamily's preprod picks up
  the newest tag; prod moves only through engineerfamily's `make prod-release` (the user's).
- Never push tags, edit releases, deploy prod or touch `/srv` checkouts.
- Spoilers are bugs: no response an owner (or a kid's manager in edit mode) receives may reveal claims. Claims are shared
  only within the giver's nuclear family, never with anyone inside it who receives the gift.

## Landing changes

Use the configured base branch. Push narrowly scoped docs, plans, and roadmap edits directly after validation with a normal fast-forward push. Use two substantive files and 25 changed lines as the ceiling, excluding plan bookkeeping. Changes to auth, permissions, data, CI, deploys, release controls, or runner behavior require a PR regardless of size. Once the installed release tooling supports direct code commits, small reversible runtime fixes can also go direct if they pass the same limits and risk gate. Merge reviewed PRs after independent review and green CI. Run any browser acceptance checks against the tagged release batch.
