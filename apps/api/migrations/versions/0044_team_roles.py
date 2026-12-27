"""Team roles on one PC (Phase 15T step T1, ADR-0055, TEAM_ROLES_PLAN §2).

- Roles AUTHOR and SUBSCRIBER are added and EDITOR gets the grants of the plan's table (it approves
  and publishes on its channels). OWNER is the Admin and keeps every permission.
- ``user_channels``: the channels a user other than the Admin works on. Every database read of such a
  user is limited to these channels (``tubeforge.auth.scope``).

The lists below are a frozen copy of tubeforge.auth.permissions for these roles at this revision
(tests/unit/test_schema_and_seeds.py compares them).

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-27
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAMESPACE = uuid.UUID("6f0e3b1e-7a51-4c1e-9a3b-2f6d1c0b5e11")  # as 0003

_VIEW = [
    "agents.view",
    "analytics.view",
    "approval.view",
    "asset.view",
    "audit.view",
    "channel.view",
    "content.view",
    "dashboard.view",
    "providers.view",
    "research.view",
    "strategy.view",
    "upload.view",
    "voice.view",
]
_MAKE = [
    "asset.edit",
    "content.approve",
    "content.edit",
    "emergency.activate",
    "render.run",
    "research.lookup",
    "research.run",
    "stock.import",
    "stock.search",
]

ROLE_DESCRIPTIONS: dict[str, str] = {
    "OWNER": "Admin: all permissions and every channel",
    "EDITOR": "Makes videos, approves and publishes them on the channels given to them",
    "AUTHOR": "Makes videos and adds channels; an Editor or the Admin decides on publishing",
    "SUBSCRIBER": "Makes videos on the channels given to them",
}

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "EDITOR": [
        *_VIEW,
        *_MAKE,
        "channel.manage",
        "comments.moderate",
        "oauth.manage",
        "project.cancel",
        "publish.decide",
        "strategy.manage",
        "upload.execute",
    ],
    "AUTHOR": [*_VIEW, *_MAKE, "channel.manage", "oauth.manage", "project.cancel", "strategy.manage"],
    "SUBSCRIBER": [*_VIEW, *_MAKE],
}

_EDITOR_BEFORE = [
    *_VIEW,
    "asset.edit",
    "content.edit",
    "emergency.activate",
    "render.run",
    "research.lookup",
    "research.run",
    "stock.import",
    "stock.search",
]


def seed_id(kind: str, code: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"{kind}:{code}")


def _grant(bind: sa.engine.Connection, role: str, codes: list[str]) -> None:
    bind.execute(sa.text("DELETE FROM role_permissions WHERE role_id = :r"), {"r": seed_id("role", role)})
    for code in codes:
        bind.execute(
            sa.text("INSERT INTO role_permissions (role_id, permission_id) VALUES (:r, :p)"),
            {"r": seed_id("role", role), "p": seed_id("permission", code)},
        )


def upgrade() -> None:
    op.execute(
        "CREATE TABLE IF NOT EXISTS user_channels ("
        " user_id uuid NOT NULL REFERENCES users, channel_id uuid NOT NULL REFERENCES channels,"
        " granted_by uuid NULL REFERENCES users, created_at timestamptz NOT NULL DEFAULT now(),"
        " PRIMARY KEY (user_id, channel_id))"
    )
    op.execute("CREATE INDEX IF NOT EXISTS user_channels_channel_id_idx ON user_channels (channel_id)")
    op.execute("ALTER TABLE roles DROP CONSTRAINT IF EXISTS roles_name_check")
    op.execute(
        "ALTER TABLE roles ADD CONSTRAINT roles_name_check"
        " CHECK (name IN ('OWNER','EDITOR','AUTHOR','SUBSCRIBER','REVIEWER','VIEWER'))"
    )
    bind = op.get_bind()
    for role, description in ROLE_DESCRIPTIONS.items():
        bind.execute(
            sa.text(
                "INSERT INTO roles (id, name, description) VALUES (:id, :name, :d)"
                " ON CONFLICT (name) DO UPDATE SET description = EXCLUDED.description"
            ),
            {"id": seed_id("role", role), "name": role, "d": description},
        )
    for role, codes in ROLE_PERMISSIONS.items():
        _grant(bind, role, codes)


def downgrade() -> None:
    bind = op.get_bind()
    for role in ("AUTHOR", "SUBSCRIBER"):
        r = {"r": seed_id("role", role)}
        bind.execute(sa.text("DELETE FROM role_permissions WHERE role_id = :r"), r)
        bind.execute(sa.text("DELETE FROM user_roles WHERE role_id = :r"), r)
        bind.execute(sa.text("DELETE FROM roles WHERE id = :r"), r)
    _grant(bind, "EDITOR", _EDITOR_BEFORE)
    bind.execute(
        sa.text("UPDATE roles SET description = :d WHERE name = 'EDITOR'"),
        {"d": "Edits content; cannot approve or publish"},
    )
    bind.execute(sa.text("UPDATE roles SET description = 'Owner: all permissions' WHERE name = 'OWNER'"))
    op.execute("ALTER TABLE roles DROP CONSTRAINT IF EXISTS roles_name_check")
    op.execute(
        "ALTER TABLE roles ADD CONSTRAINT roles_name_check"
        " CHECK (name IN ('OWNER','EDITOR','REVIEWER','VIEWER'))"
    )
    op.execute("DROP TABLE IF EXISTS user_channels")
