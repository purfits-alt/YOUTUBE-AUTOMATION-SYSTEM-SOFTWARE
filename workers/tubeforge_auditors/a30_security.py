"""A30 — Security Auditor (AUDIT_AND_POLICY_SPEC §3, AI_AGENT_ARCHITECTURE A30). Phase 11 step E.

Deterministic, read-only. Job ``a30.posture``, daily at 07:00 PKT (and on the owner's request from
the Audit & Security Center). Each check gives OK / WARN / FAIL / INFO with what to do:

- two-step sign-in (TOTP) on for every owner;
- sign-in trouble in the last 24 h (failed sign-ins, lock-outs, failed codes or re-authentication);
- the master key in Windows Credential Manager can be read;
- the YouTube connections: needs re-authorisation, revoked, or a refresh token about to expire;
- paid (Tier P) providers switched on;
- requests to the internet refused by the allowlists in the last 24 h;
- the newest database backup (< 48 h) and the last restore test (< 30 days) (Phase 15 step A);
- the database answers only this PC (PostgreSQL ``listen_addresses``, OAUTH_SECURITY §6; Phase 15 step B);
- dependency and secret scans — run by CI on every change, not on this PC;
- Windows 10 without security updates (support ended 14 October 2025).

The report is stored as this agent's run (``agent_runs.output``); a WARN or FAIL also writes one
``SECURITY_POSTURE`` security event and one notification a day. It changes no settings.
"""

from __future__ import annotations

import hashlib
import platform
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from tubeforge.audit import security_event
from tubeforge.db.ids import uuid7
from tubeforge.db.models import (
    AgentRun,
    OAuthConnection,
    ProviderRegistry,
    Role,
    SecurityEvent,
    SystemSettings,
    User,
    UserRole,
)
from tubeforge.notifications import notify_owners

CODE = "A30_SECURITY_AUDITOR"
Status = Literal["OK", "WARN", "FAIL", "INFO"]
SIGN_IN_TROUBLE = ("LOGIN_FAILED", "LOGIN_LOCKED", "LOCKOUT", "MFA_FAILED", "REAUTH_FAILED")
OUTBOUND_BLOCKED = ("FETCH_BLOCKED", "SOURCE_BLOCKED", "STOCK_BLOCKED", "PERMISSION_DENIED")
FAILED_SIGN_INS_WARN = 5
OUTBOUND_BLOCKS_WARN = 20
BACKUP_MAX_AGE = timedelta(hours=48)
RESTORE_TEST_MAX_AGE = timedelta(days=30)
TOKEN_EXPIRY_WARN = timedelta(days=2)
DAY = timedelta(hours=24)


@dataclass
class Check:
    code: str
    status: Status
    title: str
    detail: str
    fix: str = ""


@dataclass
class PostureReport:
    generated_at: str
    checks: list[Check] = field(default_factory=list)

    @property
    def worst(self) -> Status:
        for level in ("FAIL", "WARN"):
            if any(c.status == level for c in self.checks):
                return level
        return "OK"


def _owners(db: Session) -> list[User]:
    stmt = (
        select(User)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name == "OWNER")
    )
    return list(db.scalars(stmt).unique())


def _count(db: Session, kinds: tuple[str, ...], since: datetime) -> dict[str, int]:
    rows = db.execute(
        select(SecurityEvent.kind, func.count())
        .where(SecurityEvent.kind.in_(kinds), SecurityEvent.occurred_at >= since)
        .group_by(SecurityEvent.kind)
    )
    return {kind: int(n) for kind, n in rows}


def check_totp(db: Session, _now: datetime) -> Check:
    owners = _owners(db)
    off = [u.email for u in owners if not u.totp_enabled]
    if not owners:
        return Check("TOTP", "INFO", "Two-step sign-in", "No owner account yet.")
    if off:
        return Check(
            "TOTP",
            "WARN",
            "Two-step sign-in",
            f"Off for {len(off)} owner account(s).",
            "Settings › Security: turn on two-step sign-in with an authenticator app.",
        )
    return Check("TOTP", "OK", "Two-step sign-in", "On for every owner account.")


def check_sign_ins(db: Session, now: datetime) -> Check:
    counts = _count(db, SIGN_IN_TROUBLE, now - DAY)
    failed = sum(counts.values())
    locked = counts.get("LOCKOUT", 0) + counts.get("LOGIN_LOCKED", 0)
    detail = f"{failed} failed sign-in step(s) in 24 h" + (f", {locked} lock-out(s)" if locked else "") + "."
    if locked or failed >= FAILED_SIGN_INS_WARN:
        return Check(
            "SIGN_INS",
            "WARN",
            "Sign-in attempts",
            detail,
            "If these were not you, change your password and turn on two-step sign-in.",
        )
    return Check("SIGN_INS", "OK", "Sign-in attempts", detail)


def check_keyring(keystore_ok: Callable[[], bool]) -> Check:
    try:
        ok = keystore_ok()
    except Exception:  # any keyring failure is the finding itself
        ok = False
    if ok:
        return Check("KEYRING", "OK", "Master key", "Readable in Windows Credential Manager.")
    return Check(
        "KEYRING",
        "FAIL",
        "Master key",
        "The master key cannot be read, so saved keys and tokens cannot be opened.",
        "Run tubeforge.ps1 setup (it runs 'tubeforge-admin init-keys'); "
        "restore the key from your backup if it was lost.",
    )


def check_tokens(db: Session, now: datetime) -> Check:
    conns = list(db.scalars(select(OAuthConnection).where(OAuthConnection.revoked_at.is_(None))))
    if not conns:
        return Check("YOUTUBE_TOKENS", "INFO", "YouTube connections", "No channel is connected yet.")
    broken = [c for c in conns if c.status != "ACTIVE"]
    expiring = [
        c
        for c in conns
        if c.status == "ACTIVE"
        and c.refresh_expected_expiry is not None
        and c.refresh_expected_expiry - now < TOKEN_EXPIRY_WARN
    ]
    if broken:
        return Check(
            "YOUTUBE_TOKENS",
            "FAIL",
            "YouTube connections",
            f"{len(broken)} of {len(conns)} need to be connected again.",
            "Channels: open the channel and press Reconnect.",
        )
    if expiring:
        return Check(
            "YOUTUBE_TOKENS",
            "WARN",
            "YouTube connections",
            f"{len(expiring)} sign-in(s) to Google expire within 2 days (Testing mode keeps them 7 days).",
            "Channels: press Reconnect before it expires.",
        )
    return Check("YOUTUBE_TOKENS", "OK", "YouTube connections", f"All {len(conns)} healthy.")


def check_paid(db: Session, _now: datetime) -> Check:
    on = [p.code for p in db.scalars(select(ProviderRegistry)) if p.tier == "P" and p.enabled]
    if on:
        return Check(
            "PAID_PROVIDERS",
            "WARN",
            "Paid providers",
            "Switched on: " + ", ".join(sorted(on)) + ".",
            "Usage & Budgets: switch them off unless you chose to pay.",
        )
    return Check("PAID_PROVIDERS", "OK", "Paid providers", "None switched on; TubeForge costs nothing.")


def check_outbound(db: Session, now: datetime) -> Check:
    blocked = sum(_count(db, OUTBOUND_BLOCKED, now - DAY).values())
    detail = f"{blocked} request(s) refused by the allowlists in 24 h."
    if blocked >= OUTBOUND_BLOCKS_WARN:
        return Check(
            "OUTBOUND",
            "WARN",
            "Internet allowlist",
            detail,
            "Audit & Security Center › Security events: look at what was refused.",
        )
    return Check("OUTBOUND", "OK", "Internet allowlist", detail)


def _newest(folder: Path, pattern: str) -> datetime | None:
    try:
        if not folder.is_dir():
            return None
        times = [p.stat().st_mtime for p in folder.glob(pattern) if p.is_file()]
    except OSError:  # a folder on a drive that is not connected
        return None
    return datetime.fromtimestamp(max(times), UTC) if times else None


def check_backups(data_dir: Path, now: datetime, chosen: Path | None = None) -> list[Check]:
    """``chosen``: the main folder picked in Settings › Backups (reports stay in <data>/backups)."""
    folder = data_dir / "backups"
    found = [t for t in (_newest(folder, "db-*.dump"), _newest(chosen, "db-*.dump") if chosen else None) if t]
    newest = max(found) if found else None
    if newest is None:
        return [
            Check(
                "BACKUPS",
                "WARN",
                "Backups",
                "No database backup yet.",
                "Settings › Backups › Back up now (or tubeforge.ps1 backup).",
            ),
        ]
    age = now - newest
    checks = [
        Check("BACKUPS", "OK", "Backups", f"Newest backup {age.days} day(s) old.")
        if age <= BACKUP_MAX_AGE
        else Check(
            "BACKUPS",
            "WARN",
            "Backups",
            f"Newest backup is {age.days} day(s) old (keep one under 48 h).",
            "Settings › Backups › Back up now (or tubeforge.ps1 backup).",
        )
    ]
    tested = _newest(folder, "restore-test*")
    if tested is None or now - tested > RESTORE_TEST_MAX_AGE:
        checks.append(
            Check(
                "RESTORE_TEST",
                "WARN",
                "Restore test",
                "No restore test in the last 30 days.",
                "Settings › Backups › Test restore (or tubeforge.ps1 restore-test), once a month.",
            )
        )
    else:
        checks.append(Check("RESTORE_TEST", "OK", "Restore test", "Tested in the last 30 days."))
    return checks


def _chosen_backup_folder(db: Session) -> Path | None:
    row = db.get(SystemSettings, 1)
    chosen = ((row.settings if row else None) or {}).get("backup_folder")
    return Path(chosen) if chosen else None


LOCAL_ONLY = {"localhost", "127.0.0.1", "::1"}


def check_database_reach(db: Session) -> Check:
    """PostgreSQL must listen on this PC only (OAUTH_SECURITY §6). The EDB installer's default is '*'."""
    try:
        value = str(db.execute(text("SHOW listen_addresses")).scalar_one())
    except Exception:
        db.rollback()
        return Check("DATABASE_REACH", "INFO", "Database reach", "Could not read the database setting.")
    parts = {p.strip() for p in value.split(",") if p.strip()}
    if parts and parts <= LOCAL_ONLY:
        return Check("DATABASE_REACH", "OK", "Database reach", "The database answers only this PC.")
    return Check(
        "DATABASE_REACH",
        "WARN",
        "Database reach",
        f"The database listens on '{value}', so other devices could try to reach it "
        "(its login rules still refuse them).",
        "In PowerShell, in the infra\\windows folder: powershell -ExecutionPolicy Bypass -File "
        '.\\tubeforge.ps1 db-local-only (asks for the "postgres" password once), then restart the PC.',
    )


def check_scans() -> Check:
    return Check(
        "DEPENDENCY_SCANS",
        "INFO",
        "Dependency and secret scans",
        "pip-audit, pnpm audit and gitleaks run on every change in CI, before it reaches your PC.",
    )


def check_windows(system: str, release: str) -> Check:
    if system != "Windows":
        return Check("WINDOWS", "INFO", "Windows updates", f"Not Windows ({system}).")
    if release == "10":
        return Check(
            "WINDOWS",
            "WARN",
            "Windows updates",
            "Windows 10 gets no security updates since 14 October 2025 unless it is enrolled in "
            "Extended Security Updates (ESU).",
            "Enrol in ESU (Settings › Windows Update) or move to Windows 11.",
        )
    return Check("WINDOWS", "OK", "Windows updates", f"Windows {release}: keep Windows Update on.")


def posture(
    db: Session,
    *,
    keystore_ok: Callable[[], bool],
    data_dir: Path,
    now: datetime | None = None,
    system: str | None = None,
    release: str | None = None,
) -> PostureReport:
    """Run every check, store the report, raise one event and notification a day when not OK."""
    now = now or datetime.now(UTC)
    report = PostureReport(generated_at=now.isoformat())
    report.checks = [
        check_totp(db, now),
        check_sign_ins(db, now),
        check_keyring(keystore_ok),
        check_tokens(db, now),
        check_paid(db, now),
        check_outbound(db, now),
        *check_backups(data_dir, now, _chosen_backup_folder(db)),
        check_database_reach(db),
        check_scans(),
        check_windows(system or platform.system(), release or platform.release()),
    ]
    worst = report.worst
    if worst != "OK":
        problems = [c for c in report.checks if c.status in ("WARN", "FAIL")]
        severity = "CRITICAL" if worst == "FAIL" else "WARNING"
        security_event(
            db,
            "SECURITY_POSTURE",
            severity,
            details={"codes": [c.code for c in problems], "statuses": [c.status for c in problems]},
        )
        notify_owners(
            db,
            event_type="security.report",
            severity=severity,
            title=f"Security check: {len(problems)} thing(s) to look at",
            body="; ".join(f"{c.title}: {c.detail}" for c in problems)[:900],
            dedup_key=f"security.report:{now.date().isoformat()}",
            dedup_window=DAY,
            link="/security",
            now=now,
        )
    log_run(db, CODE, asdict(report) | {"worst": worst}, now)
    db.commit()
    return report


def log_run(db: Session, code: str, output: dict[str, Any], now: datetime) -> None:
    db.add(
        AgentRun(
            id=uuid7(),
            agent_code=code,
            input_sha256=hashlib.sha256(f"{code}:{now.isoformat()}".encode()).hexdigest(),
            input={"trigger": "periodic", "at": now.isoformat()},
            output=output,
            status="SUCCEEDED",
            duration_ms=0,
            started_at=now,
            finished_at=now,
        )
    )
