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
- **Folders:** the main folder is ``<data>/backups`` unless the owner picks another one, and an
  optional extra-copy folder (for example on an external drive) gets a checked copy of every backup.
  A restore test or a restore can use either copy, and dumps found in those folders that the list
  does not know (for example after moving to a new PC) can be added and tested.
- **Restore:** the current database is backed up first, then the dump replaces it, and the key file's
  key is put into Credential Manager (a different key already there is saved to a key file first).

pg_dump / pg_restore / psql are run as argv lists (the install path has spaces). The database
password is never put on a command line: it goes in ``PGPASSWORD`` for the child process only.
"""

from __future__ import annotations

import base64
import contextlib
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
from tubeforge.db.models import Backup, SystemSettings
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
LABELS = ("DAILY", "MANUAL", "BEFORE_RESTORE", "KEY_EXPORT", "IMPORTED", "BEFORE_UPDATE")
KEEP_KEY = "backup_keep"  # system_settings.settings: keep only the newest N backups (absent = keep all)
KEEP_CHOICES = (5, 7, 10, 15, 20)
BEFORE_UPDATE = re.compile(r"^db-before-update-\d{8}-\d{6}\.dump$")  # made by tubeforge.ps1 update
FOLDER_KEY = "backup_folder"  # system_settings.settings: the main folder (absent = <data>/backups)
COPY_KEY = "backup_copy_folder"  # system_settings.settings: the extra-copy folder (absent = none)
DUMP_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,200}\.dump$")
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


def default_dir(settings: Settings) -> Path:
    """TubeForge's own backups folder; restore-test reports and safety key files always go here."""
    return settings.resolved_data_dir / "backups"


def backups_dir(settings: Settings) -> Path:
    folder = default_dir(settings)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@dataclass(frozen=True)
class Folders:
    main: Path
    copy: Path | None
    main_is_default: bool


def folders(db: Session, settings: Settings) -> Folders:
    """The main folder and the optional extra-copy folder the owner chose (Settings › Backups)."""
    row = db.get(SystemSettings, 1)
    stored = (row.settings if row else None) or {}
    chosen, copy = stored.get(FOLDER_KEY), stored.get(COPY_KEY)
    return Folders(
        main=Path(chosen) if chosen else default_dir(settings),
        copy=Path(copy) if copy else None,
        main_is_default=not chosen,
    )


def folder_problem(folder: Path) -> str | None:
    """None if TubeForge can write backups into ``folder`` now, else a plain reason."""
    if not folder.is_absolute():
        return f"{folder} is not a full folder path (start with a drive, for example E:\\TubeForge backups)."
    if not Path(folder.anchor).exists():
        return f"Drive {folder.anchor} is not connected."
    probe = folder / ".tubeforge-write-test"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as exc:
        return f"TubeForge cannot write to {folder} ({exc.strerror or type(exc).__name__})."
    return None


def save_folders(db: Session, *, main: str | None, copy: str | None, settings: Settings) -> Folders:
    """Check and store both folders (blank = the standard folder / no extra copy). Raises BackupError."""
    main_path = Path(main.strip()) if main and main.strip() else None
    copy_path = Path(copy.strip()) if copy and copy.strip() else None
    for path in (main_path, copy_path):
        if path is not None:
            problem = folder_problem(path)
            if problem:
                raise BackupError(problem)
    if copy_path is not None and _same(copy_path, main_path or default_dir(settings)):
        raise BackupError("The extra copy must go to a different folder than the backups themselves.")
    row = db.get_one(SystemSettings, 1)
    stored = dict(row.settings or {})
    for key, path in ((FOLDER_KEY, main_path), (COPY_KEY, copy_path)):
        if path is None:
            stored.pop(key, None)
        else:
            stored[key] = str(path)
    row.settings = stored
    db.flush()
    return folders(db, settings)


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def copy_out(dump: Path, folder: Path, sha256: str) -> tuple[str | None, str | None]:
    """Copy ``dump`` into the extra-copy folder and check it: (copy path, None) or (None, reason)."""
    problem = folder_problem(folder)
    if problem:
        return None, f"Extra copy not made: {problem}"
    dest = folder / dump.name
    try:
        shutil.copyfile(dump, dest)
        if sha256_file(dest) != sha256:
            dest.unlink(missing_ok=True)
            return None, "Extra copy not made: the copied file did not match (drive problem?)."
    except OSError as exc:
        return None, f"Extra copy not made: {exc.strerror or type(exc).__name__}."
    return str(dest), None


@dataclass(frozen=True)
class Found:
    source: str  # "main" | "copy"
    file_name: str
    path: Path
    size_bytes: int
    modified_at: datetime


def found_dumps(db: Session, settings: Settings) -> list[Found]:
    """Dumps in the main or extra-copy folder that the list does not know (another PC, a reinstall)."""
    known: set[str] = set()
    for main_file, copy_file in db.execute(select(Backup.path, Backup.copy_path).where(Backup.kind == "DB")):
        known.add(os.path.normcase(os.path.normpath(main_file)))
        if copy_file:
            known.add(os.path.normcase(os.path.normpath(copy_file)))
    where = folders(db, settings)
    found: list[Found] = []
    for source, folder in (("main", where.main), ("copy", where.copy)):
        if folder is None:
            continue
        try:
            if not folder.is_dir():
                continue
            files = sorted(folder.glob("*.dump"))
        except OSError:
            continue
        for path in files:
            if not DUMP_NAME.match(path.name) or os.path.normcase(os.path.normpath(path)) in known:
                continue
            try:
                info = path.stat()
            except OSError:
                continue
            found.append(
                Found(source, path.name, path, info.st_size, datetime.fromtimestamp(info.st_mtime, UTC))
            )
    return sorted(found, key=lambda f: f.modified_at, reverse=True)[:50]


def add_found(db: Session, settings: Settings, *, source: str, file_name: str) -> Backup:
    """Add a found dump to the list (label IMPORTED) so it can be tested and restored."""
    match = next(
        (f for f in found_dumps(db, settings) if f.source == source and f.file_name == file_name), None
    )
    if match is None:
        raise BackupError(f"{file_name} is not in that folder (or is already in the list).")
    row = Backup(
        id=uuid.uuid4(),
        kind="DB",
        path=str(match.path),
        size_bytes=match.size_bytes,
        started_at=match.modified_at,
        finished_at=match.modified_at,
        status="OK",
        label="IMPORTED",
    )
    db.add(row)
    db.flush()
    return row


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
    where = folders(db, settings)
    folder = where.main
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
        problem = folder_problem(folder)
        if problem:
            raise BackupError(f"{problem} Choose another folder in Settings › Backups.")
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
    if ok and where.copy is not None and row.sha256:
        row.copy_path, row.copy_error = copy_out(path, where.copy, row.sha256)
        db.commit()
    if ok and label == "DAILY":
        prune(db, now=now)
    if ok and label != "BEFORE_RESTORE":  # never while a restore is about to read an older file
        keep_newest(db, settings, now=now)
    return row


def register_own(db: Session, settings: Settings) -> int:
    """List the before-update dumps that ``tubeforge.ps1 update`` made (label BEFORE_UPDATE)."""
    folder = default_dir(settings)
    try:
        files = sorted(folder.glob("db-before-update-*.dump")) if folder.is_dir() else []
    except OSError:
        return 0
    known = {
        os.path.normcase(os.path.normpath(p))
        for p in db.scalars(select(Backup.path).where(Backup.kind == "DB"))
    }
    added = 0
    for path in files:
        if not BEFORE_UPDATE.match(path.name) or os.path.normcase(os.path.normpath(path)) in known:
            continue
        try:
            info = path.stat()
        except OSError:
            continue
        made = datetime.fromtimestamp(info.st_mtime, UTC)
        db.add(
            Backup(
                id=uuid.uuid4(),
                kind="DB",
                path=str(path),
                size_bytes=info.st_size,
                started_at=made,
                finished_at=made,
                status="OK",
                label="BEFORE_UPDATE",
            )
        )
        added += 1
    if added:
        db.flush()
    return added


def keep_count(db: Session) -> int | None:
    """The owner's "keep only the newest N backups" choice (None = keep all; only daily ones thin out)."""
    row = db.get(SystemSettings, 1)
    value = ((row.settings if row else None) or {}).get(KEEP_KEY)
    return value if isinstance(value, int) and value in KEEP_CHOICES else None


def save_keep(db: Session, keep: int | None) -> None:
    if keep is not None and keep not in KEEP_CHOICES:
        raise BackupError(f"Choose one of {', '.join(map(str, KEEP_CHOICES))}, or keep all.")
    row = db.get_one(SystemSettings, 1)
    stored = dict(row.settings or {})
    if keep is None:
        stored.pop(KEEP_KEY, None)
    else:
        stored[KEEP_KEY] = keep
    row.settings = stored
    db.flush()


def remove(row: Backup, reason: str) -> None:
    """Delete a backup's file and its extra copy; the row stays (status DELETED) as a record."""
    with contextlib.suppress(OSError):
        Path(row.path).unlink(missing_ok=True)
    if row.copy_path:
        with contextlib.suppress(OSError):  # the external drive is not connected: that copy stays
            Path(row.copy_path).unlink(missing_ok=True)
    row.status, row.error = "DELETED", reason


def keep_newest(db: Session, settings: Settings, *, now: datetime | None = None) -> int:
    """With "keep the newest N" on: remove older backups. The newest one, and the newest one whose
    restore test passed, are always kept."""
    keep = keep_count(db)
    if keep is None:
        return 0
    register_own(db, settings)
    now = now or datetime.now(UTC)
    rows = list(
        db.scalars(
            select(Backup)
            .where(Backup.kind == "DB", Backup.status == "OK")
            .order_by(Backup.started_at.desc().nulls_last())
        )
    )
    protect = {rows[0].id} if rows else set()
    tested = next((r for r in rows if r.restore_test and all(c.get("ok") for c in r.restore_test)), None)
    if tested is not None:
        protect.add(tested.id)
    removed = 0
    for r in rows[keep:]:
        if r.id in protect:
            continue
        remove(r, f"Removed on {now:%Y-%m-%d}: you keep the newest {keep} backups.")
        removed += 1
    db.commit()
    return removed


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
        if r.copy_path:
            with contextlib.suppress(OSError):  # the external drive is not connected: that copy stays
                Path(r.copy_path).unlink(missing_ok=True)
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


NO_CREATEDB = (
    "TubeForge is not yet allowed to make its test database. Once, in PowerShell (in the "
    "infra\\windows folder): powershell -ExecutionPolicy Bypass -File .\\tubeforge.ps1 allow-restore-test "
    '- then type the PostgreSQL "postgres" password. Your backups are fine; only the test needs this.'
)


def may_create_databases(settings: Settings) -> bool | None:
    """Whether TubeForge's database login may create databases (None if it cannot be asked)."""
    try:
        engine = create_engine(PgTarget.from_settings(settings).sqlalchemy_url())
        try:
            with engine.connect() as conn:
                row = conn.execute(
                    text("SELECT rolcreatedb OR rolsuper FROM pg_roles WHERE rolname = current_user")
                ).first()
        finally:
            engine.dispose()
    except Exception:
        return None
    return bool(row[0]) if row else None


def _db_message(exc: Exception) -> str:
    """The database's own first line (never holds a password), without SQLAlchemy's extra text."""
    orig = getattr(exc, "orig", None) or exc
    line = str(orig).strip().splitlines()[0] if str(orig).strip() else type(exc).__name__
    return line[:300]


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
        "FILE",
        dump.is_file(),
        f"{dump} found." if dump.is_file() else f"{dump} is missing (drive not connected?).",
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
    if may_create_databases(settings) is False:
        report.add("SCRATCH_DB", False, NO_CREATEDB)
        return report
    try:
        _admin_exec(settings, f'DROP DATABASE IF EXISTS "{SCRATCH_DB}"')
        _admin_exec(settings, f'CREATE DATABASE "{SCRATCH_DB}"')
    except Exception as exc:
        report.add("SCRATCH_DB", False, f"Could not make the test database: {_db_message(exc)}")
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
