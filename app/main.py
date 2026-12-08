"""App factory: the API under /wishlists/api and the built SPA under /wishlists/ (design.md §2, §3, §10)."""

from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

import sqlalchemy as sa
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .auth import User, optional_user
from .config import Settings, get_settings
from . import admin as admin_api
from . import admin_kids as admin_kids_api
from . import admin_nuclear as admin_nuclear_api
from . import claims as claims_api
from . import dashboard as dashboard_api
from . import families as families_api
from . import items as items_api
from . import preview as preview_api
from . import profiles as profiles_api
from .db import families, make_engine, memberships, migrate, profiles
from .seasons import current_season, idea_counts
from .visibility import managed_kid_ids

WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

COMING_SOON = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Xmas Wishlists</title></head>
<body><h1>Xmas Wishlists is coming soon</h1></body></html>
"""

ERROR_CODES = {400: "bad_request", 401: "signed_out", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
               409: "conflict", 422: "invalid"}

router = APIRouter(prefix="/wishlists/api")


def _login_url(settings: Settings) -> str:
    return f"{settings.site_login_url}?next={quote('/wishlists/', safe='')}"


@router.get("/health")
def health() -> dict:
    return {"ok": True}


@router.get("/me")
def me(request: Request, user: User | None = Depends(optional_user)) -> dict:
    settings: Settings = request.app.state.settings
    if user is None:
        return {"signed_in": False, "email": None, "name": None, "admin": False, "profile": None, "kids": [],
                "families": [], "login_url": _login_url(settings)}
    with request.app.state.engine.connect() as conn:
        profile = conn.execute(sa.select(profiles).where(profiles.c.id == user.profile_id)).mappings().one()
        kids = conn.execute(
            sa.select(profiles)
            .where(profiles.c.id.in_(managed_kid_ids(conn, user.id)))
            .order_by(profiles.c.display_name, profiles.c.id)
        ).mappings().all()
        fams = conn.execute(
            sa.select(families.c.id, families.c.name)
            .join(memberships, memberships.c.family_id == families.c.id)
            .where(memberships.c.user_id == user.id, families.c.archived_at.is_(None))
            .order_by(families.c.name, families.c.id)
        ).mappings().all()
        # Own and managed lists only: counts of items, never anything about claims.
        ideas = idea_counts(conn, [profile["id"], *(k["id"] for k in kids)], current_season(settings=settings))
    return {
        "signed_in": True,
        "email": user.email,
        "name": user.name,
        "admin": user.admin,
        "profile": {**profiles_api.profile_json(profile), "ideas": ideas.get(profile["id"], 0)},
        "kids": [{**profiles_api.profile_json(k), "ideas": ideas.get(k["id"], 0)} for k in kids],
        "families": [{"id": f["id"], "name": f["name"]} for f in fams],
        "login_url": _login_url(settings),
    }


def _error(status: int, error: str, message: str) -> JSONResponse:
    return JSONResponse({"error": error, "message": message}, status_code=status)


def _same_origin(request: Request) -> bool:
    """§3: writes carry an Origin equal to our own scheme+host, or no Origin and Sec-Fetch-Site: same-origin."""
    origin = request.headers.get("origin")
    if origin is None:
        return request.headers.get("sec-fetch-site") == "same-origin"
    host = request.headers.get("host", "")
    # nginx terminates TLS, so the browser's scheme arrives as X-Forwarded-Proto.
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    parts = urlsplit(origin)
    return bool(host) and parts.scheme == scheme and parts.netloc.lower() == host.lower()


def _mount_web(app: FastAPI, web_dist: Path) -> None:
    """Serve the SPA from the router's fallback, so it only sees requests no route matched (routers included later
    still win) and unknown API paths get a JSON 404 whatever the method."""
    index = web_dist / "index.html"
    built = index.is_file()
    root = web_dist.resolve()
    if built and (web_dist / "assets").is_dir():
        app.mount("/wishlists/assets", StaticFiles(directory=web_dist / "assets"), name="assets")

    def page(path: str):
        if not built:
            return HTMLResponse(COMING_SOON) if path == "" else None
        # The shell and root files revalidate every time: a cached shell hides nginx's "No access" page and outlives a
        # deploy's assets. Hashed files under /assets keep their default caching.
        no_cache = {"Cache-Control": "no-cache"}
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate, headers=no_cache)
        return FileResponse(index, headers=no_cache)

    async def fallback(scope, receive, send):
        if scope["type"] != "http":
            return
        path = scope["path"]
        response = RedirectResponse("/wishlists/") if path == "/wishlists" else None
        is_api = path == "/wishlists/api" or path.startswith("/wishlists/api/")
        if response is None and scope["method"] in ("GET", "HEAD") and path.startswith("/wishlists/") and not is_api:
            response = page(path.removeprefix("/wishlists/"))
        if response is None:
            response = _error(404, "not_found", "No such API endpoint." if is_api else "Not found.")
        await response(scope, receive, send)

    app.router.default = fallback


def create_app(settings: Settings | None = None, web_dist: Path | None = None) -> FastAPI:
    settings = settings or get_settings()
    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        migrate(engine)
        yield
        engine.dispose()

    app = FastAPI(title="Xmas Wishlists", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.engine = engine
    app.state.join_limiter = families_api.RateLimiter(families_api.JOIN_LIMIT, families_api.JOIN_WINDOW_S)
    app.state.preview_limiter = families_api.RateLimiter(preview_api.PREVIEW_LIMIT, preview_api.PREVIEW_WINDOW_S)
    # The link preview's network: None means the real one; tests swap in an httpx.MockTransport and a fake resolver.
    app.state.preview_transport = None
    app.state.preview_resolver = None

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):
        if request.method in WRITE_METHODS and not _same_origin(request):
            return _error(403, "bad_origin", "Cross-site requests are not allowed.")
        return await call_next(request)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException):
        if isinstance(exc.detail, dict):
            body = {"error": exc.detail.get("error", ERROR_CODES.get(exc.status_code, "error")),
                    "message": str(exc.detail.get("message", ""))}
        else:
            body = {"error": ERROR_CODES.get(exc.status_code, "error"), "message": str(exc.detail)}
        return JSONResponse(body, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        message = f"{where}: {first.get('msg', 'invalid input')}" if where else first.get("msg", "Invalid input.")
        return _error(422, "invalid", message)

    app.include_router(router)
    app.include_router(families_api.router)
    app.include_router(admin_api.router)
    app.include_router(admin_kids_api.router)
    app.include_router(admin_nuclear_api.router)
    app.include_router(profiles_api.router)
    app.include_router(preview_api.router)
    app.include_router(items_api.router)
    app.include_router(claims_api.router)
    app.include_router(dashboard_api.router)
    _mount_web(app, web_dist or WEB_DIST)
    return app


app = create_app()
