"""``tubeforge-admin``: one-time setup commands run by tubeforge.ps1 (OAUTH_SECURITY §2, §5).

  tubeforge-admin init-keys                       create the master key in Credential Manager
  tubeforge-admin init-admin-key                  the Admin key that signs PC licences (owner's PC only)
  tubeforge-admin pc-code                         this PC's code, for a licence from the Admin (ADR-0055)
  tubeforge-admin create-owner --email E --name N prompts for the password (twice, hidden)
  tubeforge-admin has-owner                       exit code 0 if an owner exists, 1 otherwise
  tubeforge-admin check-password --email E [--name N]   TUBEFORGE_OWNER_PASSWORD acceptable? (setup)
  tubeforge-admin reset-password --email E         new password (prompted); unlocks; signs out everywhere
  tubeforge-admin import-brand-kit [--name semrs]  add a brand kit's pictures to the library (ADR-0044)
  tubeforge-admin backup                          database backup into <data>/backups (ADR-0054)
  tubeforge-admin export-key [--out F]            key file for a USB stick (passphrase prompted twice)
  tubeforge-admin restore-test [--file D] [--key-file K]   restore into a test database and open the secrets
  tubeforge-admin restore --file D --key-file K   replace the database (backs up the current one first)
  tubeforge-admin move-out --out DIR              backup + restore test + key file + media into DIR (new PC)

Non-interactive (CI): the password can come from TUBEFORGE_OWNER_PASSWORD.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from tubeforge.audit import SYSTEM, record
from tubeforge.auth import passwords
from tubeforge.config import get_settings
from tubeforge.db.ids import uuid7
from tubeforge.db.models import Role, User, UserRole
from tubeforge.db.session import get_engine
from tubeforge.secrets import SecretBox, default_store

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _owner_exists(db: Session) -> bool:
    return (
        db.scalar(
            select(User.id)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(Role.name == "OWNER", User.deleted_at.is_(None))
            .limit(1)
        )
        is not None
    )


def init_keys() -> int:
    box = SecretBox(default_store(get_settings().env))
    created = box.ensure_master_key()
    print("Master key created in Windows Credential Manager." if created else "Master key already present.")
    return 0


def _read_password(email: str, name: str) -> str:
    env = os.environ.get("TUBEFORGE_OWNER_PASSWORD")
    if env:
        problems = passwords.password_problems(env, user_inputs=[email, name])
        if problems:
            raise SystemExit("TUBEFORGE_OWNER_PASSWORD rejected: " + " ".join(problems))
        return env
    print("Choose the owner password: at least 12 characters, hard to guess. Typing is hidden.")
    while True:
        first = getpass.getpass("Password: ")
        problems = passwords.password_problems(first, user_inputs=[email, name])
        if problems:
            print("Not accepted: " + " ".join(problems))
            continue
        if getpass.getpass("Repeat password: ") != first:
            print("The two passwords differ. Try again.")
            continue
        return first


def check_password(email: str, name: str) -> int:
    """Gap G5: setup asks for the password in PowerShell (stars while typing, paste works) and checks it
    here before creating the account: 0 = acceptable, 1 = the reasons are printed."""
    problems = passwords.password_problems(
        os.environ.get("TUBEFORGE_OWNER_PASSWORD", ""), user_inputs=[email, name]
    )
    for problem in problems:
        print(problem)
    return 1 if problems else 0


def _team_edition() -> bool:
    if get_settings().edition == "team":
        print(
            "This is a Team-edition PC (a worker PC). The Admin account lives only on the owner's PC.",
            file=sys.stderr,
        )
        return True
    return False


def init_admin_key() -> int:
    """The Admin key that signs PC licences (ADR-0055, T2); made once, sealed with the master key."""
    if _team_edition():
        return 2
    from tubeforge.db.models import InstalledAdminLicence
    from tubeforge.team import admin_pin, licence

    settings = get_settings()
    box = SecretBox(default_store(settings.env))
    with Session(get_engine(settings.database_url)) as db:
        present = licence.admin_public_key(db)
        if db.get(InstalledAdminLicence, 1) is not None and present is not None:
            # A new Admin PC (C3, D-18): its own key, opened by the owner's Admin licence.
            print(f"Admin key present: {licence.fingerprint(present)} (an Admin PC opened by Admin licence)")
            return 0
        if admin_pin.pinned():  # only the owner's PC is an Admin PC (owner, 2026-12-27)
            if present is None and os.environ.get("TUBEFORGE_RESTORE_PENDING") == "1":
                print("Admin key: comes back with your backup and key file (the restore runs next).")
                return 0
            if present is None and os.environ.get("TUBEFORGE_NEW_ADMIN") == "1":
                print(
                    "Admin key: made when you paste the Admin licence from the owner "
                    "(open the dashboard after setup; it shows this PC's code)."
                )
                return 0
            if (locked := admin_pin.problem(present)) is not None:
                print(locked[1], file=sys.stderr)
                return 3
        made = present is None
        row = licence.ensure_admin_key(db, box)
        db.commit()
        print(f"Admin key {'created' if made else 'present'}: {licence.fingerprint(row.public_key)}")
    return 0


def pc_code() -> int:
    """This PC's code, for a licence from the Admin (ADR-0055, T2)."""
    from tubeforge.team import machine

    try:
        print(machine.this_pc(get_settings().env))
    except machine.MachineIdError as exc:
        print(f"This PC's code could not be read: {exc}", file=sys.stderr)
        return 1
    return 0


def create_owner(email: str, name: str) -> int:
    if _team_edition():
        return 2
    if not EMAIL_RE.match(email):
        print("That e-mail address does not look valid.", file=sys.stderr)
        return 2
    engine = get_engine(get_settings().database_url)
    with Session(engine) as db:
        if _owner_exists(db):
            print("An owner account already exists. Nothing changed.")
            return 0
        password = _read_password(email, name)
        owner_role = db.scalar(select(Role).where(Role.name == "OWNER"))
        if owner_role is None:
            print("Roles are missing: run 'tubeforge-db upgrade' first.", file=sys.stderr)
            return 2
        user = User(
            id=uuid7(),
            email=email,
            display_name=name.strip() or "Owner",
            password_hash=passwords.hash_password(password),
        )
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role_id=owner_role.id, channel_id=None))
        record(
            db,
            actor=SYSTEM,
            action="user.create_owner",
            entity_type="user",
            entity_id=str(user.id),
            details={"email": email},
        )
        db.commit()
    print(f"Owner account created for {email}. Sign in at http://127.0.0.1:{get_settings().port}")
    return 0


def reset_password(email: str) -> int:
    from datetime import UTC, datetime

    from sqlalchemy import update

    from tubeforge.audit import security_event
    from tubeforge.db.models import Session as SessionRow

    with Session(get_engine(get_settings().database_url)) as db:
        user = db.scalar(select(User).where(User.email == email, User.deleted_at.is_(None)))
        if user is None:
            print("No account with that e-mail address.", file=sys.stderr)
            return 2
        password = _read_password(email, user.display_name)
        now = datetime.now(UTC)
        user.password_hash = passwords.hash_password(password)
        user.failed_login_count = 0
        user.locked_until = None
        db.execute(
            update(SessionRow)
            .where(SessionRow.user_id == user.id, SessionRow.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        security_event(db, "PASSWORD_RESET_LOCAL", "WARNING", user_id=user.id)
        record(db, actor=SYSTEM, action="user.password_reset", entity_type="user", entity_id=str(user.id))
        db.commit()
    print("Password changed. All sessions were signed out; sign in again with the new password.")
    return 0


def has_owner() -> int:
    with Session(get_engine(get_settings().database_url)) as db:
        return 0 if _owner_exists(db) else 1


def fetch_models() -> int:
    """One-time download of the local similarity model (ADR-0029). Safe to re-run."""
    from tubeforge.content import similarity

    try:
        path = similarity.fetch_model()
    except Exception as exc:
        print(f"Could not download the similarity model: {exc}")
        print("TubeForge still works: it uses a simpler similarity check until the model is installed.")
        return 1
    print(f"Similarity model installed in {path}")
    return 0


def fetch_voices(only: str = "", clone: bool = False) -> int:
    """One-time install of the free TTS engines and voices (ADR-0033). Safe to re-run."""
    from tubeforge_media.tts.install import fetch_voices as fetch

    try:
        got = fetch(get_settings().resolved_data_dir, only=only.split(","), clone=clone)
    except Exception as exc:
        print(f"Could not install the voices: {exc}")
        print("TubeForge still works: record the narration yourself, or run setup again later.")
        return 1
    print(f"Voices installed ({len(got)} files downloaded, the rest were already there).")
    return 0


def fetch_ffmpeg() -> int:
    """One-time install of FFmpeg for rendering (ADR-0038). Safe to re-run."""
    from tubeforge_media.render.install import fetch_ffmpeg as fetch

    try:
        where = fetch(get_settings().resolved_data_dir)
    except Exception as exc:
        print(f"Could not install FFmpeg: {exc}")
        print("Videos cannot be rendered until FFmpeg is installed; run setup again later.")
        return 1
    print(f"FFmpeg ready: {where}")
    return 0


def benchmark(minutes: float, short: bool, voice: bool) -> int:
    """Phase 9 step F: time a sample render, quality check and voice on this PC (§11)."""
    from tubeforge_media.render import benchmark as bench
    from tubeforge_media.render.tools import RenderError

    try:
        report, path = bench.run(
            get_settings().resolved_data_dir, minutes=minutes, fmt="SHORT" if short else "LONG", tts=voice
        )
    except RenderError as exc:
        print(f"The benchmark could not render: {exc}")
        return 1
    print()
    print(bench.table(report))
    print()
    print(f"Saved: {path}")
    print("Send this file (or the table above) to update the timings in the docs.")
    return 0


def import_brand_kit(name: str) -> int:
    """Add a brand kit's pictures (``brand-kits/<name>``) to the asset library. Safe to re-run."""
    from tubeforge.assets.brand_kit import import_kit

    settings = get_settings()
    with Session(get_engine(settings.database_url)) as db:
        try:
            got = import_kit(db, settings.resolved_data_dir, name)
        except FileNotFoundError as exc:
            print(f"Could not add the brand kit: {exc}")
            return 1
        db.commit()
    print(f"Brand kit '{name}': {got.added} pictures added to the library, {got.skipped} already there.")
    return 0


def similarity_check() -> int:
    """Print how the installed similarity method scores fixed example pairs."""
    from tubeforge.content import similarity

    method = similarity.get_similarity()
    lim = similarity.limits_for(method)
    warn = f", paraphrase warning ≥ {lim.paraphrase_warning}" if lim.paraphrase_warning else ""
    limits = f"duplicate ≥ {lim.duplicate}{warn}, variation < {lim.variation_max}"
    print(f"Method: {method.method}  ({limits})")
    for label, score in similarity.self_test(method):
        print(f"  {score:5.2f}  {label}")
    return 0


#: The Windows console may not show these (cp437/cp1252 pipes): "├ù" for "×" (owner 2027-01-02).
CONSOLE_ASCII = str.maketrans({"›": ">", "×": "x", "“": '"', "”": '"', "‘": "'", "’": "'", "·": "-",
                               "—": "-", "–": "-", "…": "..."})  # fmt: skip


def _console(line: str) -> str:
    """Plain ASCII: any other letter (a title with "→", an emoji) becomes "?" so printing to a Windows
    pipe can never fail (owner 2027-01-02: status stopped after "What needs you")."""
    plain = line.replace(" › ", " > ").translate(CONSOLE_ASCII)
    return plain.encode("ascii", "replace").decode("ascii")


def next_steps() -> int:
    """What needs the owner now (tubeforge.ps1 status). Read-only; 0 = nothing, 1 = something to do."""
    from tubeforge import next_steps as ns

    settings = get_settings()
    with Session(get_engine(settings.database_url)) as db:
        steps = ns.gather(db, settings.resolved_data_dir)
    if not steps:
        print("OK\tNothing needs you right now.")
        return 0
    for step in steps:
        print(f"{step.level}\t{_console(step.text)}")
    return 1


def video_report(title: str) -> int:
    """One video's stage, moves, renders and jobs (tubeforge.ps1 video-report). Read-only."""
    from tubeforge import next_steps as ns

    settings = get_settings()
    with Session(get_engine(settings.database_url)) as db:
        for line in ns.video_report(db, title):
            print(_console(line))
    return 0


def agent_report() -> int:
    """Per AI agent: on/off, last run, results in the last 7 days (tubeforge.ps1 agent-report)."""
    from tubeforge import next_steps as ns

    settings = get_settings()
    with Session(get_engine(settings.database_url)) as db:
        for line in ns.agent_report(db):
            print(_console(line))
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="tubeforge-admin")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-keys")
    sub.add_parser("init-admin-key")
    sub.add_parser("pc-code")
    owner = sub.add_parser("create-owner")
    owner.add_argument("--email", required=True)
    owner.add_argument("--name", default="Owner")
    sub.add_parser("has-owner")
    sub.add_parser("next-steps", help="what needs you now (read-only)")
    report = sub.add_parser("video-report", help="one video's stage, renders and jobs (read-only)")
    report.add_argument("--title", default="")
    sub.add_parser("agent-report", help="each AI agent's recent runs and errors (read-only)")
    check = sub.add_parser("check-password")
    check.add_argument("--email", required=True)
    check.add_argument("--name", default="Owner")
    reset = sub.add_parser("reset-password")
    reset.add_argument("--email", required=True)
    sub.add_parser("fetch-models")
    sub.add_parser("similarity-check")
    sub.add_parser("fetch-ffmpeg")
    bench = sub.add_parser("benchmark")
    bench.add_argument("--minutes", type=float, default=2.0, help="length of the sample video (default 2)")
    bench.add_argument("--short", action="store_true", help="a vertical Short instead of a long video")
    bench.add_argument("--skip-voice", action="store_true", help="do not time the narration voice")
    voices = sub.add_parser("fetch-voices")
    voices.add_argument("--only", default="", help="voice ids or languages, comma-separated (default: all)")
    voices.add_argument("--clone", action="store_true", help="also install your own-voice clone (~1.5 GB)")
    kit = sub.add_parser("import-brand-kit")
    kit.add_argument("--name", default="semrs", help="the folder under brand-kits/ (default semrs)")
    sub.add_parser("backup")
    export = sub.add_parser("export-key")
    export.add_argument("--out", default="", help="where to save the key file (default <data>/backups)")
    rtest = sub.add_parser("restore-test")
    rtest.add_argument("--file", default="", help="the .dump file (default: the newest backup)")
    rtest.add_argument("--key-file", default="", help="test with this key file instead of this PC's key")
    move = sub.add_parser("move-out")
    move.add_argument("--out", required=True, help="the folder to fill (a USB stick or external drive)")
    rest = sub.add_parser("restore")
    rest.add_argument("--file", required=True, help="the .dump file to restore")
    rest.add_argument("--key-file", default="", help="the key file (needed on a new PC)")
    rest.add_argument("--yes", action="store_true", help="do not ask to type YES")
    args = parser.parse_args(argv)
    if args.cmd in ("backup", "export-key", "restore-test", "restore", "move-out"):
        from tubeforge import backup_cli

        if args.cmd == "move-out":
            sys.exit(backup_cli.move_out(args.out))
        if args.cmd == "backup":
            sys.exit(backup_cli.run_backup("MANUAL"))
        if args.cmd == "export-key":
            sys.exit(backup_cli.export_key(args.out))
        if args.cmd == "restore-test":
            sys.exit(backup_cli.restore_test(args.file, args.key_file))
        sys.exit(backup_cli.restore(args.file, args.key_file, args.yes))
    if args.cmd == "import-brand-kit":
        sys.exit(import_brand_kit(args.name))
    if args.cmd == "fetch-models":
        sys.exit(fetch_models())
    if args.cmd == "fetch-voices":
        sys.exit(fetch_voices(args.only, args.clone))
    if args.cmd == "benchmark":
        sys.exit(benchmark(max(0.5, min(args.minutes, 30.0)), args.short, not args.skip_voice))
    if args.cmd == "fetch-ffmpeg":
        sys.exit(fetch_ffmpeg())
    if args.cmd == "similarity-check":
        sys.exit(similarity_check())
    if args.cmd == "init-keys":
        sys.exit(init_keys())
    if args.cmd == "init-admin-key":
        sys.exit(init_admin_key())
    if args.cmd == "pc-code":
        sys.exit(pc_code())
    if args.cmd == "create-owner":
        sys.exit(create_owner(args.email, args.name))
    if args.cmd == "reset-password":
        sys.exit(reset_password(args.email))
    if args.cmd == "next-steps":
        sys.exit(next_steps())
    if args.cmd == "video-report":
        sys.exit(video_report(args.title))
    if args.cmd == "agent-report":
        sys.exit(agent_report())
    if args.cmd == "check-password":
        sys.exit(check_password(args.email, args.name))
    sys.exit(has_owner())
