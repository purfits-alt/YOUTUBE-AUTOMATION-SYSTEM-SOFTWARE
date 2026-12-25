"""Backups, the key file and restore tests (Phase 15 step A, DEPLOYMENT_GUIDE §7, ADR-0054).

- **Database backup:** ``pg_dump -Fc`` into ``<data>/backups/db-<label>-<time>.dump``. The secrets in it
  are ciphertext only (OAUTH_SECURITY §5); the dump records the master-key fingerprint. Daily at
  03:00 PKT; only DAILY files are pruned (the newest 14, plus the newest of each of 8 older weeks).
  Backups made before an update or a restore and manual ones are never deleted.
- **Key file:** the master key sealed with a passphrase (scrypt + AES-256-GCM), for a USB stick.
  Without the key file and its passphrase no backup can be opened on another PC.
- **Restore test:** the dump is restored into a scratch database ``tubeforge_restore_test``, then
  every sealed secret found there is opened with the key (from the key file, or this PC's), and the
  scratch database is dropped. The report has no secret material.
- **Restore:** the current database is backed up first, then the dump replaces it, and the key file's
  key is put into Credential Manager (a different key already there is saved to a key file first).

pg_dump / pg_restore / psql are run as argv lists (the install path has spaces). The database
password is never put on a command line: it goes in ``PGPASSWORD`` for the child process only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session

from tubeforge.config import Settings
from tubeforge.db.models import Backup
from tubeforge.secrets import CURRENT_KEY_ID, MemoryStore, SecretBox, aad

KEY_FILE_FORMAT = "tubeforge-key-v1"
KEY_FILE_SUFFIX = ".tfkey"
MIN_PASSPHRASE = 12
SCRYPT_N = 2**17  # about 128 MiB and a second or two: slow to guess, fine once
SCRYPT_R = 8
SCRYPT_P = 1
DAILY_KEEP = 14
WEEKLY_KEEP = 8
SCRATCH_DB = "tubeforge_restore_test"
LABELS = ("DAILY", "MANUAL", "BEFORE_RESTORE", "KEY_EXPORT")
PG_TIMEOUT_S = 3 * 3600
LINUX_PG_ROOT = Path("/usr/lib/postgresql")  # Debian/Ubuntu keep each version's tools here
WINDOWS_PG_ROOT = Path("C:/Program Files/PostgreSQL")  # the EDB installer's folder, one per version

WRONG_PASSPHRASE = "The passphrase is wrong, or the key file was changed."  # noqa: S105 - a message
NOT_A_KEY_FILE = "This is not a TubeForge key file."


class BackupError(Exception):
    """A backup, key-file or restore problem. Messages never include secret material."""


# ---------------------------------------------------------------- key file


def fingerprint(master: bytes) -> str:
    """A short, non-reversible name for a master key (shown to match a key file to a backup)."""
    return hashlib.sha256(b"tubeforge-master-key-fingerprint:" + master).hexdigest()[:16]


def passphrase_problem(passphrase: str) -> str | None:
    if len(passphrase) < MIN_PASSPHRASE:
        return f"Use a passphrase of at least {MIN_PASSPHRASE} characters."
    if len(set(passphrase)) < 4:
        return "Use a passphrase with more different characters."
    return None


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _header_aad(header: dict[str, Any]) -> bytes:
    return json.dumps(header, sort_keys=True, separators=(",", ":")).encode()


def _kek(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(passphrase.encode("utf-8"))


def export_key(
    master: bytes,
    passphrase: str,
    *,
    key_id: str = CURRENT_KEY_ID,
    now: datetime | None = None,
    n: int = SCRYPT_N,
) -> bytes:
    """The key file: the master key sealed with the passphrase. The header is authenticated too."""
    problem = passphrase_problem(passphrase)
    if problem:
        raise BackupError(problem)
    if len(master) != 32:
        raise BackupError("The master key has the wrong length.")
    salt, nonce = os.urandom(16), os.urandom(12)
    header: dict[str, Any] = {
        "format": KEY_FILE_FORMAT,
        "key_id": key_id,
        "fingerprint": fingerprint(master),
        "created_at": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
        "kdf": {"name": "scrypt", "n": n, "r": SCRYPT_R, "p": SCRYPT_P, "salt": _b64(salt)},
        "cipher": {"name": "AES-256-GCM", "nonce": _b64(nonce)},
        "note": "TubeForge master key, locked with your passphrase. Keep it on a USB stick, not on this PC.",
    }
    sealed = AESGCM(_kek(passphrase, salt, n, SCRYPT_R, SCRYPT_P)).encrypt(nonce, master, _header_aad(header))
    return (json.dumps({**header, "ciphertext": _b64(sealed)}, indent=2) + "\n").encode()


def read_key_file(blob: bytes, passphrase: str) -> tuple[str, bytes]:
    """``(key_id, master key)`` from a key file; raises BackupError on a wrong passphrase."""
    try:
        doc = json.loads(blob.decode("utf-8"))
        if not isinstance(doc, dict) or doc.get("format") != KEY_FILE_FORMAT:
            raise BackupError(NOT_A_KEY_FILE)
        sealed = base64.b64decode(doc.pop("ciphertext"))
        kdf, cipher = doc["kdf"], doc["cipher"]
        if kdf.get("name") != "scrypt" or cipher.get("name") != "AES-256-GCM":
            raise BackupError(NOT_A_KEY_FILE)
        salt, nonce = base64.b64decode(kdf["salt"]), base64.b64decode(cipher["nonce"])
        n, r, p = int(kdf["n"]), int(kdf["r"]), int(kdf["p"])
    except BackupError:
        raise
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise BackupError(NOT_A_KEY_FILE) from exc
    if not (2**14 <= n <= 2**20 and 1 <= r <= 16 and 1 <= p <= 4):
        raise BackupError(NOT_A_KEY_FILE)
    try:
        master = AESGCM(_kek(passphrase, salt, n, r, p)).decrypt(nonce, sealed, _header_aad(doc))
    except InvalidTag as exc:
        raise BackupError(WRONG_PASSPHRASE) from exc
    if len(master) != 32 or fingerprint(master) != doc.get("fingerprint"):
        raise BackupError(WRONG_PASSPHRASE)
    return str(doc.get("key_id") or CURRENT_KEY_ID), master


def key_file_fingerprint(blob: bytes) -> str | None:
    """The fingerprint written in a key file's header (readable without the passphrase)."""
    try:
        doc = json.loads(blob.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    value = doc.get("fingerprint") if isinstance(doc, dict) else None
    return value if isinstance(value, str) else None


# ---------------------------------------------------------------- PostgreSQL tools


def backups_dir(settings: Settings) -> Path:
    folder = settings.resolved_data_dir / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _tool_major(path: str) -> int | None:
    try:
        out = subprocess.run(  # noqa: S603 - argv list, no shell
            [path, "--version"], capture_output=True, text=True, timeout=30, check=False
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.search(r"(\d+)(?:\.\d+)?", out)
    return int(found.group(1)) if found else None


def pg_tool(name: str, major: int | None = None) -> str:
    """pg_dump / pg_restore: TUBEFORGE_PG_BIN, then the server's version folder, PATH, PostgreSQL's folder.

    A tool newer than the server is refused: PostgreSQL 17's pg_dump writes settings (for example
    ``transaction_timeout``) that a PostgreSQL 16 server rejects during a restore.
    """
    exe = f"{name}.exe" if sys.platform == "win32" else name
    candidates: list[Path] = []
    folder = os.environ.get("TUBEFORGE_PG_BIN")
    if folder:
        candidates.append(Path(folder) / exe)
    if major is not None:
        candidates.append(
            WINDOWS_PG_ROOT / str(major) / "bin" / exe
            if sys.platform == "win32"
            else LINUX_PG_ROOT / str(major) / "bin" / exe
        )
    found = shutil.which(name)
    if found:
        candidates.append(Path(found))
    if sys.platform == "win32":
        candidates += sorted(WINDOWS_PG_ROOT.glob(f"*/bin/{exe}"), reverse=True)
    for path in candidates:
        if not path.is_file():
            continue
        if major is not None:
            tool = _tool_major(str(path))
            if tool is not None and tool > major:
                continue
        return str(path)
    if major is not None and any(p.is_file() for p in candidates):
        raise BackupError(
            f"{name} on this PC is newer than the database (PostgreSQL {major}). "
            f"Install the PostgreSQL {major} tools, or set TUBEFORGE_PG_BIN to their bin folder."
        )
    raise BackupError(f"{name} was not found. Install PostgreSQL 16 (its bin folder must be on PATH).")


def server_major(settings: Settings) -> int | None:
    """The database server's major version (16 for 16.x), or None if it cannot be reached."""
    try:
        engine = create_engine(PgTarget.from_settings(settings).sqlalchemy_url())
        try:
            with engine.connect() as conn:
                num = conn.execute(text("SHOW server_version_num")).scalar()
        finally:
            engine.dispose()
        return int(str(num)) // 10000
    except Exception:
        return None


def _pgpass_file() -> Path:
    if os.environ.get("PGPASSFILE"):
        return Path(os.environ["PGPASSFILE"])
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", "")) / "postgresql" / "pgpass.conf"
    return Path.home() / ".pgpass"


def _pgpass_fields(line: str) -> list[str]:
    fields, cur, escape = [], [], False
    for ch in line:
        if escape:
            cur.append(ch)
            escape = False
        elif ch == "\\":
            escape = True
        elif ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append("".join(cur))
    return fields


def pgpass_password(url: URL, pgpass: Path | None = None) -> str | None:
    """The password libpq would use for the main database (setup keeps it in pgpass.conf)."""
    path = pgpass or _pgpass_file()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    want = [url.host or "localhost", str(url.port or 5432), url.database or "", url.username or ""]
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = _pgpass_fields(line.strip())
        if len(fields) == 5 and all(f in ("*", w) for f, w in zip(fields[:4], want, strict=True)):
            return fields[4]
    return None


@dataclass(frozen=True)
class PgTarget:
    """How to reach one database with the command-line tools."""

    url: URL
    password: str | None

    @classmethod
    def from_settings(cls, settings: Settings, database: str | None = None) -> PgTarget:
        url = make_url(settings.database_url)
        password = url.password or pgpass_password(url)
        if database:
            url = url.set(database=database)
        return cls(url=url, password=password)

    def args(self) -> list[str]:
        u = self.url
        return ["-w", "-h", u.host or "127.0.0.1", "-p", str(u.port or 5432), "-U", u.username or "tubeforge"]

    def env(self) -> dict[str, str]:
        env = {**os.environ, "PGCONNECT_TIMEOUT": "15"}
        if self.password:
            env["PGPASSWORD"] = self.password
        return env

    def sqlalchemy_url(self) -> URL:
        return self.url.set(password=self.password) if self.password else self.url


Runner = Callable[[list[str], dict[str, str]], subprocess.CompletedProcess[str]]


def _run(argv: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - argv list, no shell
        argv, env=env, capture_output=True, text=True, timeout=PG_TIMEOUT_S, check=False
    )


def _tail(stderr: str) -> str:
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    return (lines[-1] if lines else "no error text")[:300]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ---------------------------------------------------------------- database backup


def run_backup(
    db: Session,
    box: SecretBox,
    settings: Settings,
    *,
    label: str = "MANUAL",
    now: datetime | None = None,
    runner: Runner = _run,
) -> Backup:
    """Dump the database. The row is committed with status OK or FAILED; it never raises for pg_dump."""
    if label not in LABELS or label == "KEY_EXPORT":
        raise ValueError(f"unknown backup label {label!r}")
    now = now or datetime.now(UTC)
    folder = backups_dir(settings)
    path = folder / f"db-{label.lower().replace('_', '-')}-{now:%Y%m%d-%H%M%S}.dump"
    try:
        key_print: str | None = fingerprint(box.master_key())
    except Exception:
        key_print = None
    row = Backup(
        id=uuid.uuid4(),
        kind="DB",
        path=str(path),
        started_at=now,
        status="RUNNING",
        label=label,
        key_fingerprint=key_print,
    )
    db.add(row)
    db.commit()
    target = PgTarget.from_settings(settings)
    try:
        argv = [
            pg_tool("pg_dump", server_major(settings)),
            *target.args(),
            "-d",
            target.url.database or "tubeforge",
            "-Fc",
            "-f",
            str(path),
        ]
        done = runner(argv, target.env())
        ok, problem = done.returncode == 0 and path.is_file(), _tail(done.stderr)
    except BackupError as exc:
        ok, problem = False, str(exc)
    except (OSError, subprocess.TimeoutExpired) as exc:
        ok, problem = False, type(exc).__name__
    row.finished_at = datetime.now(UTC)
    if ok:
        row.status, row.size_bytes, row.sha256 = "OK", path.stat().st_size, sha256_file(path)
    else:
        row.status, row.error = "FAILED", f"pg_dump failed: {problem}"
    db.commit()
    if ok and label == "DAILY":
        prune(db, now=now)
    return row


def to_keep(rows: Iterable[Backup]) -> set[uuid.UUID]:
    """DAILY dumps to keep: the newest 14, plus the newest of each of the 8 weeks before them."""
    daily = sorted(
        (r for r in rows if r.label == "DAILY" and r.status == "OK" and r.started_at),
        key=lambda r: r.started_at or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    keep = {r.id for r in daily[:DAILY_KEEP]}
    weeks: set[tuple[int, int]] = set()
    for r in daily[DAILY_KEEP:]:
        assert r.started_at is not None
        week = tuple(r.started_at.isocalendar()[:2])
        if week not in weeks and len(weeks) < WEEKLY_KEEP:
            weeks.add((week[0], week[1]))
            keep.add(r.id)
    return keep


def prune(db: Session, *, now: datetime) -> int:
    """Remove DAILY dump files no longer kept; their rows stay (status PRUNED). Others are never touched."""
    rows = list(db.scalars(select(Backup).where(Backup.kind == "DB", Backup.label == "DAILY")))
    keep = to_keep(rows)
    removed = 0
    for r in rows:
        if r.status != "OK" or r.id in keep:
            continue
        Path(r.path).unlink(missing_ok=True)
        r.status, r.error = (
            "PRUNED",
            f"Removed on {now:%Y-%m-%d} (keeps {DAILY_KEEP} daily + {WEEKLY_KEEP} weekly).",
        )
        removed += 1
    db.commit()
    return removed


def record_key_export(db: Session, box: SecretBox, path: str, *, now: datetime | None = None) -> Backup:
    now = now or datetime.now(UTC)
    row = Backup(
        id=uuid.uuid4(),
        kind="SECRETS",
        path=path,
        started_at=now,
        finished_at=now,
        status="OK",
        label="KEY_EXPORT",
        key_fingerprint=fingerprint(box.master_key()),
    )
    db.add(row)
    db.commit()
    return row


# ---------------------------------------------------------------- restore test


@dataclass
class Check:
    code: str
    ok: bool
    detail: str


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks)

    def add(self, code: str, ok: bool, detail: str) -> bool:
        self.checks.append(Check(code, ok, detail))
        return ok

    def as_json(self) -> list[dict[str, Any]]:
        return [asdict(c) for c in self.checks]


#: Every sealed column: (table, ciphertext column, key-id column, purpose, AAD from the row).
SEALED: tuple[tuple[str, str, str, str, Callable[[Any], bytes]], ...] = (
    ("users", "totp_secret_enc", "totp_key_id", "totp", lambda r: aad("users", "totp_secret_enc", r.id)),
    (
        "oauth_clients",
        "client_secret_enc",
        "key_id",
        "oauth-client",
        lambda r: aad("oauth_clients", "client_secret_enc", r.id),
    ),
    (
        "oauth_connections",
        "refresh_token_enc",
        "key_id",
        "oauth-token",
        lambda r: aad("oauth_connections", "refresh_token_enc", r.id),
    ),
    (
        "gmail_clients",
        "client_secret_enc",
        "key_id",
        "oauth-client",
        lambda r: aad("gmail_clients", "client_secret_enc", r.id),
    ),
    (
        "gmail_accounts",
        "refresh_token_enc",
        "key_id",
        "oauth-token",
        lambda r: aad("gmail_accounts", "refresh_token_enc", r.id),
    ),
    (
        "notification_targets",
        "target_enc",
        "key_id",
        "notify-target",
        lambda r: aad("notification_targets", "target_enc", f"{r.user_id}:{r.channel}"),
    ),
    (
        "provider_credentials",
        "secret_enc",
        "key_id",
        "provider-key",
        lambda r: aad("provider_credentials", "secret_enc", r.provider_code),
    ),
)
SAMPLE = 50


def check_secrets(db: Session, box: SecretBox, report: Report) -> None:
    """Open every sealed secret (up to 50 per table) with the given key; nothing is kept or shown."""
    opened = failed = 0
    failed_tables: list[str] = []
    for table, column, key_col, purpose, make_aad in SEALED:
        rows = db.execute(
            text(f"SELECT * FROM {table} WHERE {column} IS NOT NULL LIMIT {SAMPLE}")  # noqa: S608 - fixed names
        ).all()
        bad = 0
        for r in rows:
            try:
                box.open(
                    getattr(r, column),
                    key_id=getattr(r, key_col) or CURRENT_KEY_ID,
                    purpose=purpose,
                    associated=make_aad(r),
                )
                opened += 1
            except Exception:
                bad += 1
        if bad:
            failed += bad
            failed_tables.append(table)
    if failed:
        report.add(
            "SECRETS",
            False,
            f"{failed} secret(s) could not be opened with this key ({', '.join(failed_tables)}).",
        )
    else:
        report.add(
            "SECRETS",
            True,
            f"{opened} secret(s) opened with this key." if opened else "No secrets saved yet.",
        )


def check_database(db: Session, report: Report) -> None:
    version = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    report.add(
        "SCHEMA", version is not None, f"Database version {version}." if version else "No database version."
    )
    owners = db.execute(text("SELECT count(*) FROM users")).scalar() or 0
    report.add(
        "OWNER", owners > 0, f"{owners} user account(s)." if owners else "No user account in the backup."
    )
    channels = db.execute(text("SELECT count(*) FROM channels")).scalar() or 0
    report.add("DATA", True, f"{channels} channel(s).")


def _admin_exec(settings: Settings, sql: str) -> None:
    """CREATE / DROP DATABASE on the server, through the main database's login."""
    engine = create_engine(PgTarget.from_settings(settings).sqlalchemy_url(), isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            conn.execute(text(sql))
    finally:
        engine.dispose()


def restore_test(
    settings: Settings,
    dump: Path,
    master: bytes,
    *,
    key_id: str = CURRENT_KEY_ID,
    expected_sha256: str | None = None,
    runner: Runner = _run,
) -> Report:
    """Restore ``dump`` into a scratch database, open its secrets with ``master``, then drop it."""
    report = Report()
    if not report.add(
        "FILE", dump.is_file(), f"{dump.name} found." if dump.is_file() else f"{dump} is missing."
    ):
        return report
    if expected_sha256 is not None:
        same = sha256_file(dump) == expected_sha256
        if not report.add(
            "CHECKSUM", same, "The file is unchanged." if same else "The file changed since the backup."
        ):
            return report
    target = PgTarget.from_settings(settings, SCRATCH_DB)
    major = server_major(settings)
    try:
        restore_tool = pg_tool("pg_restore", major)
    except BackupError as exc:
        report.add("TOOLS", False, str(exc))
        return report
    listed = runner([restore_tool, "--list", str(dump)], target.env())
    if not report.add(
        "READABLE",
        listed.returncode == 0,
        "pg_restore can read it."
        if listed.returncode == 0
        else f"pg_restore cannot read it: {_tail(listed.stderr)}",
    ):
        return report
    try:
        _admin_exec(settings, f'DROP DATABASE IF EXISTS "{SCRATCH_DB}"')
        _admin_exec(settings, f'CREATE DATABASE "{SCRATCH_DB}"')
    except Exception as exc:
        report.add(
            "SCRATCH_DB",
            False,
            f"Could not make the test database ({type(exc).__name__}). "
            "Run tubeforge.ps1 setup once (it allows TubeForge to create it).",
        )
        return report
    try:
        argv = [
            restore_tool,
            *target.args(),
            "-d",
            SCRATCH_DB,
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            str(dump),
        ]
        done = runner(argv, target.env())
        if not report.add(
            "RESTORE",
            done.returncode == 0,
            "Restored into a test database."
            if done.returncode == 0
            else f"pg_restore failed: {_tail(done.stderr)}",
        ):
            return report
        store = MemoryStore()
        store.put(key_id, master)
        engine = create_engine(target.sqlalchemy_url())
        try:
            with Session(engine) as scratch:
                check_database(scratch, report)
                check_secrets(scratch, SecretBox(store, key_id), report)
        finally:
            engine.dispose()
    finally:
        try:
            _admin_exec(settings, f'DROP DATABASE IF EXISTS "{SCRATCH_DB}"')
        except Exception:
            report.add("CLEANUP", True, "The test database will be removed by the next test.")
    return report


def write_report(settings: Settings, dump: Path, report: Report, *, now: datetime | None = None) -> Path:
    """``restore-test-<time>.json`` next to the backups (A30 reads its date)."""
    now = now or datetime.now(UTC)
    path = backups_dir(settings) / f"restore-test-{now:%Y%m%d-%H%M%S}.json"
    body = {
        "dump": dump.name,
        "tested_at": now.isoformat(timespec="seconds"),
        "ok": report.ok,
        "checks": report.as_json(),
    }
    path.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    return path


def remember_test(db: Session, row: Backup, report: Report, *, now: datetime | None = None) -> None:
    row.restore_tested_at = now or datetime.now(UTC)
    row.restore_test = report.as_json()
    db.commit()


# ---------------------------------------------------------------- restore


def restore(
    settings: Settings,
    dump: Path,
    *,
    runner: Runner = _run,
) -> Report:
    """Replace the main database with ``dump`` (stop TubeForge and back up first: backup_cli.restore)."""
    report = Report()
    if not report.add(
        "FILE", dump.is_file(), f"{dump.name} found." if dump.is_file() else f"{dump} is missing."
    ):
        return report
    target = PgTarget.from_settings(settings)
    try:
        tool = pg_tool("pg_restore", server_major(settings))
    except BackupError as exc:
        report.add("TOOLS", False, f"{exc} Nothing was changed.")
        return report
    argv = [
        tool,
        *target.args(),
        "-d",
        target.url.database or "tubeforge",
        "--clean",
        "--if-exists",
        "--no-owner",
        "--exit-on-error",
        "--single-transaction",
        str(dump),
    ]
    done = runner(argv, target.env())
    report.add(
        "RESTORE",
        done.returncode == 0,
        "The database was restored."
        if done.returncode == 0
        else f"pg_restore failed, nothing was changed: {_tail(done.stderr)}",
    )
    return report


def install_key(box: SecretBox, key_id: str, master: bytes, passphrase: str, settings: Settings) -> str:
    """Put the key file's key into the key store. A different key already there is saved first."""
    if key_id != box.key_id:
        raise BackupError(f"The key file is for {key_id!r}; this version uses {box.key_id!r}.")
    try:
        current: bytes | None = box.master_key()
    except Exception:
        current = None
    if current == master:
        return "The key in Credential Manager already matches the key file."
    saved = ""
    if current is not None:
        old = backups_dir(settings) / f"key-before-restore-{datetime.now(UTC):%Y%m%d-%H%M%S}{KEY_FILE_SUFFIX}"
        old.write_bytes(export_key(current, passphrase, key_id=box.key_id))
        saved = f" The previous key was saved to {old.name} (same passphrase)."
    box.install_master_key(master)
    return "The key file's key is now in Credential Manager." + saved


def newest_ok(db: Session, *, since: timedelta | None = None, now: datetime | None = None) -> Backup | None:
    query = (
        select(Backup).where(Backup.kind == "DB", Backup.status == "OK").order_by(Backup.started_at.desc())
    )
    if since is not None:
        query = query.where(Backup.started_at >= (now or datetime.now(UTC)) - since)
    return db.scalars(query.limit(1)).first()
