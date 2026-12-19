"""Repair the auditors' database guard on databases that ran the first version of migration 0030.

Owner report 2026-12-19: ``tubeforge.ps1 update`` printed ``function tf_auditor_ready() does not
exist``. Migration 0030 was changed on 2026-12-13 (the role became optional, ADR-0040) after the
owner's PC had already run its first version, so that database kept the old trigger and never got
``tf_auditor_ready()``; every audit report then failed to save. This migration applies the current
0030 role step and guard again. Both are safe to repeat; it changes no data.

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-19
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _migration_0030() -> object:
    """The SQL lives once, in 0030; load that file (migration folders are not a package)."""
    path = Path(__file__).with_name("0030_auditor_role.py")
    spec = importlib.util.spec_from_file_location("tubeforge_migration_0030", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def upgrade() -> None:
    m0030 = _migration_0030()
    op.execute(m0030.ROLE)  # type: ignore[attr-defined]
    op.execute(m0030.GUARD)  # type: ignore[attr-defined]


def downgrade() -> None:
    # Nothing to undo: 0032 only re-applies what 0030 owns, and 0030's downgrade removes it.
    pass
