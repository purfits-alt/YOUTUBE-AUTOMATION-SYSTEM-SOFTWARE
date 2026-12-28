"""Command-line entry points: ``tubeforge-api`` and ``tubeforge-db``."""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config

from tubeforge.config import get_settings

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def run_api(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="tubeforge-api")
    parser.add_argument("--reload", action="store_true", help="auto-reload on code changes (dev only)")
    args = parser.parse_args(argv)
    settings = get_settings()
    uvicorn.run(
        "tubeforge.main:app_factory",
        factory=True,
        host=settings.host,  # validated loopback-only
        port=settings.port,
        reload=args.reload,
        log_config=None,
        proxy_headers=False,
        server_header=False,
    )


def alembic_config() -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(ALEMBIC_INI.parent / "migrations"))
    return cfg


def db_main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="tubeforge-db")
    sub = parser.add_subparsers(dest="cmd", required=True)
    up = sub.add_parser("upgrade")
    up.add_argument("revision", nargs="?", default="head")
    down = sub.add_parser("downgrade")
    down.add_argument("revision")
    sub.add_parser("current")
    args = parser.parse_args(argv)
    cfg = alembic_config()
    if args.cmd == "upgrade":
        command.upgrade(cfg, args.revision)
    elif args.cmd == "downgrade":
        command.downgrade(cfg, args.revision)
    else:
        command.current(cfg, verbose=True)


def hub_bind_address(enabled: bool, saved: str | None, detected: str | None) -> tuple[str | None, str]:
    """Where tubeforge-hub may listen: this PC's Tailscale IP only. Returns (ip or None, reason)."""
    from tubeforge.team import hub

    if not enabled:
        return None, "The Team hub is off (Settings › Team hub). Nothing to start."
    if detected is None:
        return (
            None,
            "Tailscale is not running on this PC (tubeforge.ps1 install-tailscale), so the hub stays off.",
        )
    if saved and hub.is_tailscale_ip(hub.host_of(saved)) and hub.host_of(saved) != detected:
        return (
            None,
            f"The saved hub address {saved} is not this PC's Tailscale address ({detected}). Save it again.",
        )
    return detected, f"The Team hub listens on {detected}:{hub.PORT} (Tailscale only)."


def run_hub(argv: list[str] | None = None) -> None:
    """tubeforge-hub: the Team hub for team member PCs (Admin PC only; Tailscale address only)."""
    from sqlalchemy.orm import Session

    from tubeforge.db.models import SystemSettings
    from tubeforge.db.session import get_engine
    from tubeforge.hub_app import create_hub_app
    from tubeforge.team import hub

    parser = argparse.ArgumentParser(prog="tubeforge-hub")
    parser.parse_args(argv)
    settings = get_settings()
    if settings.edition != "admin":
        print("tubeforge-hub runs on the Admin PC only.")
        return
    with Session(get_engine(settings.database_url)) as db:
        system = db.get(SystemSettings, 1)
        enabled, saved = bool(system and system.hub_enabled), system.hub_address if system else None
    ip, reason = hub_bind_address(enabled, saved, hub.detect_tailscale_ip())
    print(reason)
    if ip is None:
        return
    uvicorn.run(
        create_hub_app(settings), host=ip, port=hub.PORT, log_config=None,
        proxy_headers=False, server_header=False, access_log=False,
    )  # fmt: skip
