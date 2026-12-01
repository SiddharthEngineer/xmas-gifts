# AGENTS.md (auto-loaded through CLAUDE.md; keep it short)

xmas-gifts: **Xmas Wishlists**, a family wishlist app served by engineerfamily at `engineerfamily.net/wishlists/`.
People sign in with the site's Google sign-in, belong to families the admin creates, keep a giftful-style wishlist
(and their kids'), claim items on each other's lists and track their gifts on a private shopping list. Owners never
see what has been claimed. The Streamlit version (2023) is tag `v0.1.0`.

## Map
- `agents/design.md`: the approved spec. Every plan cites its sections; read those before coding.
- `agents/plans/wishlists-*.md`: the build, one plan per runner run; `agents/ROADMAP.md`: status.
- `app/` (FastAPI, from plan 1), `web/` (React + Vite, from plan 6), `tests/` (pytest), `scripts/validate.sh`.
- `agents/runner.toml`: how the shared agent-runner sees this repo (validate, risk gate, `[release]` tags every merge
  `vX.Y.Z`, `[intake]` queues plans pushed to `main` with `**Queue:** yes`).
- `data/`: 2023 snapshots of the old Google Sheet; history only.

## Validate
`scripts/validate.sh`: one PASS line per step (`bash -n`, py_compile, pytest via `uv`, web build and tests via npm).
Each step runs once its part exists. CI runs it, then builds the Docker image and polls `/wishlists/api/health`.

## Rules
- Public repo: never commit secrets, `.env` files or real people's data (the seed uses example.com addresses).
- Work on a branch and open a PR to `main` (merge commits). A merge deploys nothing: engineerfamily's preprod picks up
  the newest tag; prod moves only through engineerfamily's `make prod-release` (the user's).
- Never push tags, edit releases, deploy prod or touch `/srv` checkouts.
- Spoilers are bugs: no response an owner (or a kid's manager in edit mode) receives may reveal claims.
