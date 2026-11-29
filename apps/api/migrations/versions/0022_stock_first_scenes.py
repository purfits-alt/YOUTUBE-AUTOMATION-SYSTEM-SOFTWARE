"""Stock first in scenes (owner request 2026-11-29, ADR-0036).

- ``scenes.treatment`` gains ``STOCK_MEDIA`` (a scene drawn from a free stock video or photo).
- A13 Visual Creative prompt v1.1: 1–3 English stock search phrases for every scene (real footage,
  concrete subject and setting), used to find stock videos first. Only installs still on the seeded
  v1.0 move; a version the owner changed stays.

Revision ID: 0022
Revises: 0021
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "'TEMPLATE','CHART','KINETIC_TEXT','OWNER_MEDIA','STOCK_SUGGESTION'"
NEW = OLD + ",'STOCK_MEDIA'"
#: agent code → (old prompt version, new prompt version)
PROMPTS: dict[str, tuple[str, str]] = {"A13_VISUAL_CREATIVE": ("v1.0", "v1.1")}
_SET = (
    "UPDATE agent_configurations SET prompt_version = :new WHERE agent_code = :code AND prompt_version = :old"
)


def _check(values: str) -> None:
    op.execute("ALTER TABLE scenes DROP CONSTRAINT IF EXISTS scenes_treatment_check")
    op.execute(f"ALTER TABLE scenes ADD CONSTRAINT scenes_treatment_check CHECK (treatment IN ({values}))")


def upgrade() -> None:
    _check(NEW)
    for code, (old, new) in PROMPTS.items():
        op.execute(sa.text(_SET).bindparams(code=code, old=old, new=new))


def downgrade() -> None:
    op.execute("UPDATE scenes SET treatment = 'OWNER_MEDIA' WHERE treatment = 'STOCK_MEDIA'")
    _check(OLD)
    for code, (old, new) in PROMPTS.items():
        op.execute(sa.text(_SET).bindparams(code=code, old=new, new=old))
