"""Integration tests against a throwaway PostgreSQL (TUBEFORGE_TEST_DATABASE_URL)."""

from __future__ import annotations

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tubeforge.cli import alembic_config
from tubeforge.config import Settings
from tubeforge.db.session import table_exists
from tubeforge.main import create_app
from tubeforge.queue import ProcrastinateQueue, build_app, task_name
from tubeforge_workers.cli import run as run_worker

pytestmark = pytest.mark.integration


@pytest.fixture
def migrated(db_url: str, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("TUBEFORGE_DATABASE_URL", db_url)
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    return db_url


def test_migrations_up_down_up(migrated: str) -> None:
    cfg = alembic_config()
    assert table_exists(migrated, "procrastinate_jobs")
    command.downgrade(cfg, "base")
    assert not table_exists(migrated, "procrastinate_jobs")
    engine = create_engine(migrated)
    with engine.connect() as conn:
        leftovers = conn.execute(
            text("SELECT count(*) FROM pg_proc WHERE proname LIKE 'procrastinate%'")
        ).scalar_one()
    engine.dispose()
    assert leftovers == 0
    command.upgrade(cfg, "head")
    assert table_exists(migrated, "procrastinate_jobs")


def _state_checks(dsn: str) -> set[str]:
    engine = create_engine(dsn)
    with engine.connect() as conn:
        names = set(
            conn.execute(
                text(
                    "SELECT conname FROM pg_constraint WHERE conrelid IN "
                    "('voice_profiles'::regclass, 'notification_deliveries'::regclass) AND contype = 'c'"
                )
            ).scalars()
        )
    engine.dispose()
    return names


def test_migration_0005_moves_enum_checks_to_state(migrated: str) -> None:
    """Databases built before the generator fix had the checks on label/channel; 0005 repairs them."""
    right = {"voice_profiles_state_check", "notification_deliveries_state_check"}
    assert right <= _state_checks(migrated)
    engine = create_engine(migrated)
    with engine.begin() as conn:  # recreate the old, wrong placement
        for table, col in (("voice_profiles", "label"), ("notification_deliveries", "channel")):
            conn.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT {table}_state_check"))
            conn.execute(
                text(f"ALTER TABLE {table} ADD CONSTRAINT {table}_{col}_check CHECK ({col} IN ('X'))")
            )
    engine.dispose()
    cfg = alembic_config()
    command.downgrade(cfg, "0004")
    command.upgrade(cfg, "head")
    names = _state_checks(migrated)
    assert right <= names
    assert not names & {"voice_profiles_label_check", "notification_deliveries_channel_check"}


def test_database_columns_match_the_generated_schema(migrated: str) -> None:
    """Every table in the database has exactly the columns of schema_v1.sql (catches generator or
    migration drift, e.g. a table cut short by a comment)."""
    from tools.gen_schema_sql import build

    schema, _ = build()
    constraint_words = {"PRIMARY", "UNIQUE", "CHECK", "FOREIGN", "CONSTRAINT", "EXCLUDE"}

    def is_column(item: str) -> bool:
        return item.split()[0].split("(")[0].upper() not in constraint_words

    expected = {t.name: {i.split()[0] for i in t.items if is_column(i)} for t in schema.tables}
    engine = create_engine(migrated)
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name NOT LIKE 'procrastinate%' "
                "AND table_name <> 'alembic_version'"
            )
        ).all()
    engine.dispose()
    actual: dict[str, set[str]] = {}
    for table, column in rows:
        actual.setdefault(table, set()).add(column)
    assert all(cols for cols in expected.values()), "a generated table has no columns"
    assert actual == expected


def test_migration_0006_rebuilds_truncated_tables(migrated: str) -> None:
    """A database built before the generator fix (at 0005) gets both tables rebuilt by 0006."""
    cfg = alembic_config()
    command.downgrade(cfg, "0005")
    engine = create_engine(migrated)
    with engine.begin() as conn:  # the broken shapes older databases have
        conn.execute(text("DROP TABLE provider_credentials CASCADE"))
        conn.execute(text("CREATE TABLE provider_credentials ()"))
        conn.execute(text("ALTER TABLE seo_packages DROP COLUMN content_sha256, DROP COLUMN tags"))
    engine.dispose()
    command.upgrade(cfg, "head")
    test_database_columns_match_the_generated_schema(migrated)


def test_migration_0011_adds_a_second_gemini_model_but_keeps_owner_chains(migrated: str) -> None:
    cfg = alembic_config()
    command.downgrade(cfg, "0010")
    engine = create_engine(migrated)
    with engine.begin() as conn:  # the owner edited one chain before updating
        conn.execute(
            text(
                "UPDATE agent_configurations SET provider_chain = '[\"ollama:qwen2.5:1.5b\"]'::jsonb"
                " WHERE agent_code = 'A06_CHANNEL_STRATEGY'"
            )
        )
    command.upgrade(cfg, "head")

    def chain(code: str) -> list[str]:
        with engine.connect() as conn:
            value = conn.scalar(
                text("SELECT provider_chain FROM agent_configurations WHERE agent_code = :c"), {"c": code}
            )
        return list(value)

    assert chain("A02_NICHE_DISCOVERY")[:2] == ["gemini:gemini-3.8-flash", "gemini:gemini-3.6-flash"]
    assert chain("A03_TREND_INTELLIGENCE")[:2] == [
        "gemini:gemini-3.5-flash-lite",
        "gemini:gemini-3.1-flash-lite",
    ]
    assert chain("A06_CHANNEL_STRATEGY") == ["ollama:qwen2.5:1.5b"]
    command.downgrade(cfg, "0010")
    assert chain("A02_NICHE_DISCOVERY") == [
        "gemini:gemini-3.8-flash",
        "groq:openai/gpt-oss-120b",
        "ollama:qwen2.5:1.5b",
    ]
    command.upgrade(cfg, "head")
    engine.dispose()


def test_migration_0032_repairs_a_database_that_ran_the_first_0030(migrated: str) -> None:
    """Owner report 2026-12-19: the PC ran 0030 before it was changed, so it had the old trigger and
    no tf_auditor_ready(); every audit report failed to save. 0032 puts the current guard in place."""
    cfg = alembic_config()
    command.downgrade(cfg, "0031")
    engine = create_engine(migrated)
    with engine.begin() as conn:  # the first version of 0030: no function, a role-only trigger
        conn.execute(text("DROP TRIGGER audit_reports_auditor_only ON audit_reports"))
        conn.execute(text("DROP FUNCTION tf_auditor_ready()"))
        conn.execute(
            text(
                "CREATE OR REPLACE FUNCTION tf_auditor_only() RETURNS trigger LANGUAGE plpgsql AS $$"
                " BEGIN IF current_user <> 'tf_auditor' THEN RAISE EXCEPTION 'old guard'; END IF;"
                " RETURN NEW; END $$"
            )
        )
        conn.execute(
            text(
                "CREATE TRIGGER audit_reports_auditor_only BEFORE INSERT ON audit_reports"
                " FOR EACH ROW EXECUTE FUNCTION tf_auditor_only()"
            )
        )
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT tf_auditor_ready()")) is True
        body = conn.scalar(text("SELECT prosrc FROM pg_proc WHERE proname = 'tf_auditor_only'"))
        assert "tubeforge.writer" in str(body) and "old guard" not in str(body)
    command.downgrade(cfg, "0031")  # safe both ways; 0030 still owns the guard
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT tf_auditor_ready()")) is True
    command.upgrade(cfg, "head")
    engine.dispose()


def test_readyz_ok_with_real_database(
    migrated: str, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64
    import os

    monkeypatch.setenv("TUBEFORGE_MASTER_KEY", base64.b64encode(os.urandom(32)).decode())
    app = create_app(settings.model_copy(update={"database_url": migrated}))
    r = TestClient(app, base_url="http://127.0.0.1:8765").get("/readyz")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ready"


async def _job_status(dsn: str, job_id: int) -> str:
    app = build_app(dsn)
    async with app.open_async():
        job = await app.job_manager.get_job_status_async(job_id)
    return str(job.value)


@pytest.mark.parametrize(
    ("name", "queue", "profile"), [("mnt.ping", "maintenance", "light"), ("heavy.ping", "heavy", "heavy")]
)
async def test_queue_roundtrip(
    migrated: str, monkeypatch: pytest.MonkeyPatch, name: str, queue: str, profile: str
) -> None:
    dsn = "postgresql://" + migrated.removeprefix("postgresql+psycopg://")
    app = build_app(dsn)
    async with app.open_async():
        job_id = await ProcrastinateQueue(app).enqueue(
            name, queue=queue, idempotency_key=f"t-{name}", message="hi"
        )
    assert await _job_status(dsn, job_id) == "todo"

    monkeypatch.setenv("TUBEFORGE_DATABASE_URL", migrated)
    from tubeforge.config import get_settings

    get_settings.cache_clear()
    await run_worker(profile, once=True)
    assert await _job_status(dsn, job_id) == "succeeded"


async def test_idempotency_key_blocks_duplicate_waiting_job(migrated: str) -> None:
    from procrastinate.exceptions import AlreadyEnqueued

    dsn = "postgresql://" + migrated.removeprefix("postgresql+psycopg://")
    app = build_app(dsn)
    async with app.open_async():
        q = ProcrastinateQueue(app)
        await q.enqueue(task_name("mnt.ping"), queue="maintenance", idempotency_key="same", message="a")
        with pytest.raises(AlreadyEnqueued):
            await q.enqueue(task_name("mnt.ping"), queue="maintenance", idempotency_key="same", message="b")


def test_schema_v1_tables_constraints_and_seeds(migrated: str) -> None:
    engine = create_engine(migrated)
    with engine.connect() as conn:
        tables = set(
            conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname='public' AND tablename NOT LIKE 'procrastinate%'"
                )
            ).scalars()
        )
        roles = dict(
            conn.execute(
                text(
                    "SELECT r.name, count(rp.*) FROM roles r "
                    "LEFT JOIN role_permissions rp ON rp.role_id = r.id GROUP BY r.name"
                )
            ).all()
        )
        settings_rows = conn.execute(text("SELECT count(*) FROM system_settings")).scalar_one()
    engine.dispose()
    assert {"users", "sessions", "audit_log", "channels", "upload_jobs", "provider_registry"} <= tables
    assert (
        len(tables - {"alembic_version"}) == 90
    )  # + job_progress, channel_art, recording_tokens, video_retention, user_channels, T2 licence tables
    assert roles["OWNER"] > roles["EDITOR"] > roles["REVIEWER"] > roles["VIEWER"] > 0
    assert settings_rows == 1


def test_append_only_and_enum_checks_are_enforced(migrated: str) -> None:
    from sqlalchemy.exc import DBAPIError, IntegrityError

    engine = create_engine(migrated)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO security_events (kind, severity) VALUES ('TEST', 'INFO')"))
    with pytest.raises(DBAPIError, match="append-only"), engine.begin() as conn:
        conn.execute(text("UPDATE security_events SET kind = 'X'"))
    with pytest.raises(DBAPIError, match="append-only"), engine.begin() as conn:
        conn.execute(text("DELETE FROM security_events"))
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO channels (id, name, state, content_language) "
                "VALUES (gen_random_uuid(), 'x', 'NOT_A_STATE', 'en')"
            )
        )
    engine.dispose()
