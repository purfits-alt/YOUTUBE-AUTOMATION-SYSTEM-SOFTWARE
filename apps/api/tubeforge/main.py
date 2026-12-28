"""FastAPI application factory.

Phase 1 scope: health/readiness endpoints, Host-header guard (DNS-rebinding defence,
OAUTH_SECURITY §2), and serving the built web app. Auth, RBAC, CSRF and the v1 API
arrive in Phase 3.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.types import Scope

from tubeforge.api.errors import STANDARD_RESPONSES, install_error_handlers, problem_response
from tubeforge.api.v1 import agents as agents_v1
from tubeforge.api.v1 import ambience as ambience_v1
from tubeforge.api.v1 import analytics as analytics_v1
from tubeforge.api.v1 import approvals as approvals_v1
from tubeforge.api.v1 import assets as assets_v1
from tubeforge.api.v1 import audits as audits_v1
from tubeforge.api.v1 import auth as auth_v1
from tubeforge.api.v1 import backups as backups_v1
from tubeforge.api.v1 import captions as captions_v1
from tubeforge.api.v1 import channels as channels_v1
from tubeforge.api.v1 import comments as comments_v1
from tubeforge.api.v1 import events as events_v1
from tubeforge.api.v1 import external_edits as external_edits_v1
from tubeforge.api.v1 import growth as growth_v1
from tubeforge.api.v1 import ideas as ideas_v1
from tubeforge.api.v1 import invitations as invitations_v1
from tubeforge.api.v1 import lookups as lookups_v1
from tubeforge.api.v1 import music as music_v1
from tubeforge.api.v1 import niches as niches_v1
from tubeforge.api.v1 import notifications as notifications_v1
from tubeforge.api.v1 import notify_settings as notify_settings_v1
from tubeforge.api.v1 import oauth as oauth_v1
from tubeforge.api.v1 import packaging as packaging_v1
from tubeforge.api.v1 import pipeline as pipeline_v1
from tubeforge.api.v1 import portal as portal_v1
from tubeforge.api.v1 import projects as projects_v1
from tubeforge.api.v1 import providers as providers_v1
from tubeforge.api.v1 import renders as renders_v1
from tubeforge.api.v1 import research as research_v1
from tubeforge.api.v1 import security as security_v1
from tubeforge.api.v1 import seo as seo_v1
from tubeforge.api.v1 import stock as stock_v1
from tubeforge.api.v1 import storyboards as storyboards_v1
from tubeforge.api.v1 import system as system_v1
from tubeforge.api.v1 import team as team_v1
from tubeforge.api.v1 import thumbnails as thumbnails_v1
from tubeforge.api.v1 import timeline as timeline_v1
from tubeforge.api.v1 import trends as trends_v1
from tubeforge.api.v1 import uploads as uploads_v1
from tubeforge.api.v1 import users as users_v1
from tubeforge.api.v1 import voice as voice_v1
from tubeforge.api.v1 import voice_profiles as voice_profiles_v1
from tubeforge.config import Settings, get_settings
from tubeforge.db.session import check_database, get_engine, table_exists
from tubeforge.events import EventBus
from tubeforge.logging import configure_logging, get_logger
from tubeforge.secrets import MasterKeyMissingError, SecretBox, SecretsError, default_store
from tubeforge.youtube.client import SafeYouTubeClient
from tubeforge.youtube.oauth import GoogleOAuth

PLACEHOLDER_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>TubeForge</title></head>
<body style="font-family:system-ui;margin:2rem"><h1>TubeForge is running</h1>
<p>The web app has not been built yet. Run <code>pnpm -C apps/web build</code>.</p>
<p><a href="/readyz">Readiness checks</a></p></body></html>"""


def app_version() -> str:
    try:
        return version("tubeforge")
    except PackageNotFoundError:
        return "0.0.0+local"


def problem(status: int, title: str, detail: str, code: str, **extra: Any) -> JSONResponse:
    """RFC 9457 problem+json (BACKEND_SPECIFICATION §1)."""
    body = {"type": "about:blank", "title": title, "status": status, "detail": detail, "code": code, **extra}
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Request id (echoed as X-Request-ID) and Origin check (OAUTH_SECURITY §2: blocks other sites)."""

    def __init__(self, app: Any, allowed_origins: frozenset[str]) -> None:
        super().__init__(app)
        self._origins = allowed_origins

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request.state.request_id = uuid.uuid4()
        origin = request.headers.get("origin")
        if origin is not None and origin not in self._origins:
            response: Response = problem_response(
                request,
                403,
                "ORIGIN_REJECTED",
                "Request blocked",
                "Requests must come from TubeForge itself.",
            )
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = str(request.state.request_id)
        return response


# Phase 15 step B (OAUTH_SECURITY §1): standard browser protections on every response. The page may
# not be framed by another site, files are not type-guessed, and no address leaks to other sites.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), geolocation=(), payment=(), usb=(), microphone=(self)",
}
# Only for TubeForge's own pages: scripts, styles, fonts and pictures from this PC; the page can talk
# only to this PC. 'unsafe-inline' styles are needed by the chart and animation libraries.
PAGE_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' data: blob:; font-src 'self' data:; "
    "connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        # /api/docs (development only) loads its viewer from a CDN, so it keeps the browser default.
        is_page = response.headers.get("content-type", "").startswith("text/html")
        if is_page and not request.url.path.startswith("/api/docs"):
            response.headers.setdefault("Content-Security-Policy", PAGE_CSP)
        return response


class HostGuardMiddleware(BaseHTTPMiddleware):
    """Reject requests whose Host header is not a loopback name (blocks DNS rebinding)."""

    def __init__(self, app: Any, allowed_hosts: frozenset[str]) -> None:
        super().__init__(app)
        self._allowed = allowed_hosts

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        host = request.headers.get("host", "")
        if host not in self._allowed:
            return problem(400, "Bad host", "Requests must target this computer (127.0.0.1).", "BAD_HOST")
        return await call_next(request)


# Paths that must never fall back to the SPA's index.html (they belong to the API).
API_PREFIXES = ("/api/", "/healthz", "/readyz")


class SPAStaticFiles(StaticFiles):
    """Serve the built web app; unknown non-file paths (client-side routes) get index.html.

    Owner report 2026-12-08 ("build again and again, it shows the old version"): the page itself
    (index.html) is never kept by the browser without asking again, so a plain reload after an
    update loads the new pages. The files in assets/ have a content hash in their name, so they
    can be kept for a year: a new build gives them new names.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            request_path: str = scope.get("path", "")
            last_segment = request_path.rsplit("/", 1)[-1]
            if exc.status_code != 404 or request_path.startswith(API_PREFIXES) or "." in last_segment:
                raise
            response = await super().get_response("index.html", scope)
        if path.replace("\\", "/").startswith("assets/") and response.status_code in (200, 304):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


def data_dir_writable(path: Path) -> tuple[bool, str]:
    try:
        path.mkdir(parents=True, exist_ok=True)
        fd, probe = tempfile.mkstemp(prefix=".tf-probe-", dir=path)
        os.close(fd)
        Path(probe).unlink()
    except OSError as exc:
        return False, type(exc).__name__
    return True, "ok"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    log = get_logger("tubeforge.api")

    app = FastAPI(
        title="TubeForge",
        version=app_version(),
        docs_url="/api/docs" if settings.env != "prod" else None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        responses=STANDARD_RESPONSES,
    )
    origins = frozenset(f"http://{host}" for host in settings.allowed_hosts) | (
        frozenset({"http://127.0.0.1:5173", "http://localhost:5173"})
        if settings.env == "dev"
        else frozenset()
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware, allowed_origins=origins)
    app.add_middleware(HostGuardMiddleware, allowed_hosts=settings.allowed_hosts)
    install_error_handlers(app)

    app.state.settings = settings
    app.state.session_factory = sessionmaker(bind=get_engine(settings.database_url), expire_on_commit=False)
    box = SecretBox(default_store(settings.env))
    app.state.secret_box = box
    from tubeforge.team.hub import detect_tailscale_ip

    app.state.tailscale_ip = detect_tailscale_ip  # T4: tests replace it
    try:
        app.state.cookie_key = box.derive_key("session-cookie")
    except (MasterKeyMissingError, SecretsError) as exc:
        # Health endpoints still work; auth answers 503 until 'tubeforge-admin init-keys' has run.
        app.state.cookie_key = None
        log.warning("secrets.master_key_unavailable", error=type(exc).__name__)

    app.include_router(auth_v1.router, prefix="/api/v1")
    app.include_router(security_v1.router, prefix="/api/v1")
    app.include_router(system_v1.router, prefix="/api/v1")
    app.include_router(backups_v1.router, prefix="/api/v1")
    app.include_router(users_v1.router, prefix="/api/v1")
    app.include_router(team_v1.router, prefix="/api/v1")
    app.include_router(invitations_v1.router, prefix="/api/v1")
    app.include_router(portal_v1.router, prefix="/api/v1")
    app.include_router(events_v1.router, prefix="/api/v1")
    app.include_router(channels_v1.router, prefix="/api/v1")
    app.include_router(oauth_v1.router, prefix="/api/v1")
    app.include_router(uploads_v1.router, prefix="/api/v1")
    app.include_router(notifications_v1.router, prefix="/api/v1")
    app.include_router(notify_settings_v1.router, prefix="/api/v1")
    app.include_router(agents_v1.router, prefix="/api/v1")
    app.include_router(providers_v1.router, prefix="/api/v1")
    app.include_router(research_v1.router, prefix="/api/v1")
    app.include_router(niches_v1.router, prefix="/api/v1")
    app.include_router(lookups_v1.router, prefix="/api/v1")
    app.include_router(trends_v1.router, prefix="/api/v1")
    app.include_router(ideas_v1.router, prefix="/api/v1")
    app.include_router(projects_v1.router, prefix="/api/v1")
    app.include_router(pipeline_v1.router, prefix="/api/v1")
    app.include_router(analytics_v1.router, prefix="/api/v1")
    app.include_router(growth_v1.router, prefix="/api/v1")
    app.include_router(comments_v1.router, prefix="/api/v1")
    app.include_router(assets_v1.router, prefix="/api/v1")
    app.include_router(storyboards_v1.router, prefix="/api/v1")
    app.include_router(voice_v1.router, prefix="/api/v1")
    app.include_router(voice_profiles_v1.router, prefix="/api/v1")
    app.include_router(music_v1.router, prefix="/api/v1")
    app.include_router(ambience_v1.router, prefix="/api/v1")
    app.include_router(stock_v1.router, prefix="/api/v1")
    app.include_router(timeline_v1.router, prefix="/api/v1")
    app.include_router(renders_v1.router, prefix="/api/v1")
    app.include_router(external_edits_v1.router, prefix="/api/v1")
    app.include_router(thumbnails_v1.router, prefix="/api/v1")
    app.include_router(seo_v1.router, prefix="/api/v1")
    app.include_router(captions_v1.router, prefix="/api/v1")
    app.include_router(packaging_v1.router, prefix="/api/v1")
    app.include_router(audits_v1.router, prefix="/api/v1")
    app.include_router(approvals_v1.router, prefix="/api/v1")
    app.include_router(oauth_v1.callback_router)
    # Google clients (tests replace these with mocked transports).
    app.state.google_oauth = GoogleOAuth()
    app.state.youtube = SafeYouTubeClient()
    app.state.events = EventBus()
    app.state.sse_idle_limit_s = None

    @app.get("/healthz", tags=["system"])
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": app_version()}

    @app.get("/readyz", tags=["system"], response_model=None)
    def readyz() -> JSONResponse:
        db_ok, db_detail = check_database(settings.database_url)
        queue_ok = db_ok and table_exists(settings.database_url, "procrastinate_jobs")
        data_ok, data_detail = data_dir_writable(settings.resolved_data_dir)
        key_ok = box.keystore_ok()
        checks: dict[str, dict[str, Any]] = {
            "keyring": {"ok": key_ok, "detail": "ok" if key_ok else "run 'tubeforge-admin init-keys'"},
            "database": {"ok": db_ok, "detail": db_detail},
            "queue_schema": {"ok": queue_ok, "detail": "ok" if queue_ok else "run 'tubeforge-db upgrade'"},
            "data_dir": {"ok": data_ok, "detail": data_detail},
        }
        if all(c["ok"] for c in checks.values()):
            return JSONResponse({"status": "ready", "checks": checks})
        log.warning("readyz.not_ready", checks=checks)
        return problem(
            503, "Not ready", "One or more dependencies are unavailable.", "NOT_READY", checks=checks
        )

    index = settings.web_dist_dir / "index.html"
    if index.is_file():
        app.mount("/", SPAStaticFiles(directory=settings.web_dist_dir, html=True), name="web")
    else:

        @app.get("/", include_in_schema=False)
        def placeholder() -> HTMLResponse:
            return HTMLResponse(PLACEHOLDER_HTML)

    log.info("api.created", env=settings.env, host=settings.host, port=settings.port)
    return app


def app_factory() -> FastAPI:
    """Entry point for ``uvicorn --factory``."""
    return create_app()
