"""The generated schema SQL and the seed migration stay in sync with their sources."""

from __future__ import annotations

import importlib.util
import re
import uuid
from pathlib import Path
from types import ModuleType

import pytest

from tools import gen_schema_sql
from tubeforge.auth.permissions import PERMISSIONS, ROLE_DESCRIPTIONS, ROLE_PERMISSIONS, TEAM_ROLES
from tubeforge.db.ids import uuid7

ROOT = Path(__file__).resolve().parents[2]


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_schema_sql_matches_the_document() -> None:
    _, sql = gen_schema_sql.build()
    assert gen_schema_sql.OUT.read_text(encoding="utf-8") == sql, "run: uv run python tools/gen_schema_sql.py"


def test_every_documented_table_is_generated() -> None:
    doc = (ROOT / "docs" / "DATABASE_SCHEMA.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"CREATE TABLE (\w+)", doc))
    schema, _ = gen_schema_sql.build()
    assert set(gen_schema_sql.table_names(schema)) == documented
    assert (
        len(documented) == 93
    )  # + job_progress, channel_art, recording_tokens, video_retention, gmail_clients, gmail_accounts,
    # user_channels, admin_licences, installed_admin_licence


def test_enum_checks_are_per_table() -> None:
    _, sql = gen_schema_sql.build()
    ideas = sql[sql.index("CREATE TABLE video_ideas") : sql.index("CREATE TABLE video_projects")]
    assert "'SUGGESTED'" in ideas and "'RESEARCHING'" not in ideas


def test_seed_migration_matches_permission_module() -> None:
    seed = _load(ROOT / "apps" / "api" / "migrations" / "versions" / "0003_seed_roles_permissions.py")
    assert dict(seed.PERMISSIONS) == PERMISSIONS
    team = _load(ROOT / "apps" / "api" / "migrations" / "versions" / "0044_team_roles.py")
    final = {r: frozenset(p) for r, p in seed.ROLE_PERMISSIONS.items()}
    final.update({r: frozenset(p) for r, p in team.ROLE_PERMISSIONS.items()})
    assert final == ROLE_PERMISSIONS
    assert {**seed.ROLE_DESCRIPTIONS, **team.ROLE_DESCRIPTIONS} == ROLE_DESCRIPTIONS


def test_role_hierarchy() -> None:
    assert ROLE_PERMISSIONS["OWNER"] == frozenset(PERMISSIONS)
    assert ROLE_PERMISSIONS["VIEWER"] < ROLE_PERMISSIONS["REVIEWER"] < ROLE_PERMISSIONS["OWNER"]
    assert ROLE_PERMISSIONS["VIEWER"] < ROLE_PERMISSIONS["EDITOR"] < ROLE_PERMISSIONS["OWNER"]
    # TEAM_ROLES_PLAN §2: Subscriber < Author < Editor < Admin.
    assert ROLE_PERMISSIONS["SUBSCRIBER"] < ROLE_PERMISSIONS["AUTHOR"] < ROLE_PERMISSIONS["EDITOR"]
    admin_only = {
        "emergency.clear",
        "audit.override",
        "channel.mode",
        "providers.manage",
        "providers.paid",
        "security.view",
        "settings.manage",
        "voice.profile",  # ADR-0019: only the owner's own voice
        "stock.purchase",
        "controls.manage",
        "publishing.control",
        "agents.manage",
    }
    for role in ("EDITOR", "AUTHOR", "SUBSCRIBER", "REVIEWER", "VIEWER"):
        assert not admin_only & ROLE_PERMISSIONS[role], role
    # Only an Editor (on their channels) and the Admin decide on publishing and upload.
    for role in ("AUTHOR", "SUBSCRIBER", "REVIEWER", "VIEWER"):
        assert not {"publish.decide", "upload.execute"} & ROLE_PERMISSIONS[role], role
    assert "channel.manage" not in ROLE_PERMISSIONS["SUBSCRIBER"]  # works only on channels given
    assert set(TEAM_ROLES) <= set(ROLE_PERMISSIONS)


def test_uuid7_layout_and_ordering() -> None:
    ids = [uuid7() for _ in range(50)]
    assert all(i.version == 7 and i.variant == uuid.RFC_4122 for i in ids)
    assert len(set(ids)) == 50
    assert [i.int >> 80 for i in ids] == sorted(i.int >> 80 for i in ids)


def test_uuid7_strictly_increases_in_the_same_millisecond_and_when_the_clock_goes_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CI on Windows (coarse clock): rows made one after the other came back in a random order."""
    from tubeforge.db import ids as ids_module

    clock = iter([5_000_000_000_000_000] * 5000 + [4_000_000_000_000_000] * 3)  # stuck, then back
    monkeypatch.setattr(ids_module.time, "time_ns", lambda: next(clock))
    made = [uuid7() for _ in range(5003)]
    assert made == sorted(made) and len(set(made)) == len(made)  # > 4096 in one ms: the ms moves on
    assert all(i.version == 7 and i.variant == uuid.RFC_4122 for i in made)


def test_commas_inside_string_defaults_are_kept_together() -> None:
    assert gen_schema_sql.split_top_level("a text DEFAULT 'x,y', b int") == ["a text DEFAULT 'x,y'", "b int"]
    _, sql = gen_schema_sql.build()
    assert (
        """min_audit_scores jsonb NOT NULL DEFAULT '{"content":70,"policy":80,"quality":75,"thumbnail":70}'"""
        in sql
    )


def test_enum_comment_applies_to_the_last_text_column_on_the_line() -> None:
    from tools.gen_schema_sql import enum_column

    assert enum_column("  label text NOT NULL, state text NOT NULL,  -- enum voice_profile_state") == (
        "state",
        "voice_profile_state",
    )
    assert enum_column("  state text NOT NULL,  -- enum idea_state") == ("state", "idea_state")
    assert enum_column("  id uuid PRIMARY KEY,") is None


def test_comment_with_parenthesis_and_semicolon_does_not_end_a_table() -> None:
    from tools.gen_schema_sql import table_bodies

    block = "CREATE TABLE t (   -- keys (owner's own); never returned\n  a text NOT NULL,\n  b int\n);\n"
    [(name, body, _)] = table_bodies(block)
    assert name == "t" and "a text NOT NULL" in body and "b int" in body
