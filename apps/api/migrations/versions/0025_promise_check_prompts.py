"""A09 Research and A11 Scriptwriting prompts v1.2 (owner request 2026-12-07).

Two videos in a row ("food swaps", "Whisper model sizes compared") were refused at script writing
because their promise asked for facts the research did not have. v1.2 tells the owner earlier and
with wording ready to use:

- A09 checks the packaging promise against its claims (``promise_check``: what is not backed, plus a
  title, thumbnail text, promise and writer's note the claims do back);
- A11 adds the same kind of ``suggestion`` to an INSUFFICIENT_EVIDENCE refusal.

Only installs still on the shipped v1.1 move; a version the owner changed stays.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: agent code → (old prompt version, new prompt version)
PROMPTS: dict[str, tuple[str, str]] = {
    "A09_RESEARCH": ("v1.1", "v1.2"),
    "A11_SCRIPTWRITING": ("v1.1", "v1.2"),
}

_SET = (
    "UPDATE agent_configurations SET prompt_version = :new WHERE agent_code = :code AND prompt_version = :old"
)


def upgrade() -> None:
    for code, (old, new) in PROMPTS.items():
        op.execute(sa.text(_SET).bindparams(code=code, old=old, new=new))


def downgrade() -> None:
    for code, (old, new) in PROMPTS.items():
        op.execute(sa.text(_SET).bindparams(code=code, old=new, new=old))
