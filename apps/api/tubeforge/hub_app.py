"""The Team hub: a small, separate server on the Admin PC for team member PCs (T4, ADR-0055).

It is **not** the dashboard. It answers five routes and nothing else, and only:

- on this PC's **Tailscale address** (``tubeforge-hub`` refuses to listen anywhere else), and
- to callers whose own address is inside Tailscale (100.64.0.0/10 or fd7a:115c:a1e0::/48).

Every message must be signed by the sending PC (see ``team/hub.py``). Bodies are at most 64 KB and
each caller gets at most 60 requests a minute. The dashboard itself stays on 127.0.0.1 only.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from tubeforge.config import Settings
from tubeforge.db.models import SystemSettings
from tubeforge.db.session import get_engine
from tubeforge.secrets import SecretBox, default_store
from tubeforge.team import hub, hub_server
from tubeforge.team import licence as lic

PER_MINUTE = 60


def _problem(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse({"code": code, "detail": detail}, status_code=status)


def create_hub_app(
    settings: Settings,
    *,
    box: SecretBox | None = None,
    sessions: Callable[[], Iterator[Session]] | None = None,
    any_caller: bool = False,
) -> FastAPI:
    """``any_caller`` is only for tests (the test client's address is not inside Tailscale)."""
    app = FastAPI(title="TubeForge hub", docs_url=None, redoc_url=None, openapi_url=None)
    secrets = box or SecretBox(default_store(settings.env))
    seen: dict[str, deque[float]] = defaultdict(deque)

    def session() -> Iterator[Session]:
        if sessions is not None:
            yield from sessions()
            return
        with Session(get_engine(settings.database_url), expire_on_commit=False) as db:
            yield db

    def guard(request: Request) -> JSONResponse | None:
        caller = request.client.host if request.client else ""
        if not any_caller and not hub.is_tailscale_ip(caller):
            return _problem(403, "NOT_TAILSCALE", "The hub answers only PCs inside your Tailscale network.")
        stamps, now = seen[caller], time.monotonic()
        while stamps and now - stamps[0] > 60:
            stamps.popleft()
        if len(stamps) >= PER_MINUTE:
            return _problem(429, "SLOW_DOWN", "Too many requests; try again in a minute.")
        stamps.append(now)
        return None

    async def read(request: Request) -> dict[str, Any] | JSONResponse:
        raw = await request.body()
        if len(raw) > hub.MAX_BODY:
            return _problem(413, "TOO_BIG", "The message is too large.")
        try:
            body = json.loads(raw)
        except ValueError:
            return _problem(422, "BAD_JSON", "The message is not readable.")
        return body if isinstance(body, dict) else _problem(422, "BAD_JSON", "The message is not readable.")

    def handle(kind: str) -> Callable[[Request], Any]:
        async def route(request: Request) -> JSONResponse:
            if (stop := guard(request)) is not None:
                return stop
            body = await read(request)
            if isinstance(body, JSONResponse):
                return body
            for db in session():
                system = db.get(SystemSettings, 1)
                if system is None or not system.hub_enabled:
                    return _problem(503, "HUB_OFF", "Your Admin has turned the hub off.")
                now = datetime.now(UTC)
                try:
                    if kind == "ping":
                        out: dict[str, Any] = {
                            "ok": True,
                            "admin_key": lic.fingerprint(lic.admin_public_key(db) or b""),
                        }
                    elif kind == "reply":
                        out = hub_server.reply(db, body, now)
                    elif kind == "licence":
                        out = hub_server.licence(db, secrets, body, now)
                    elif kind == "channel":
                        out = hub_server.channel_request(db, secrets, body, now)
                    else:
                        out = hub_server.checkin(db, secrets, body, now)
                except hub_server.RefusedError as exc:
                    db.rollback()
                    return _problem(exc.status, exc.code, exc.message)
                db.commit()
                return JSONResponse(out)
            return _problem(503, "NO_DB", "The hub has no database.")  # pragma: no cover

        return route

    for kind in ("ping", "reply", "licence", "checkin", "channel"):
        app.add_api_route(f"/hub/v1/{kind}", handle(kind), methods=["POST"], include_in_schema=False)
    return app
