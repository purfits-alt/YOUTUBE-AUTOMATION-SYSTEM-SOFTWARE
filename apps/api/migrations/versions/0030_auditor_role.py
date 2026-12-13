"""Only the auditors write audit reports (Phase 11 step D, AUDIT_AND_POLICY_SPEC §5.2).

The database role ``tf_auditor`` (no login) is the only role allowed to insert into
``audit_reports``. The application's login role is a member, and the auditor package switches to
it (``SET LOCAL ROLE tf_auditor``) only for the insert itself; a trigger refuses every other
insert, superusers included, so production code cannot write a verdict.

Creating the role needs CREATEROLE. ``tubeforge.ps1 setup`` creates it with the PostgreSQL
superuser before the migrations run (asking for that password once); CI and the Linux dev
container run the migrations as a superuser, so the role is created here.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-13
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = """
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'tf_auditor') THEN
    CREATE ROLE tf_auditor NOLOGIN;
  END IF;
  IF NOT pg_has_role(current_user, 'tf_auditor', 'MEMBER') THEN
    EXECUTE format('GRANT tf_auditor TO %I', current_user);
  END IF;
EXCEPTION WHEN insufficient_privilege THEN
  RAISE EXCEPTION 'The database role tf_auditor is missing or not granted to %. Run "tubeforge.ps1 setup": %',
    current_user, 'it creates the role (it asks for the PostgreSQL "postgres" password once).';
END $$;
"""

GUARD = """
CREATE OR REPLACE FUNCTION tf_auditor_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF current_user <> 'tf_auditor' THEN
    RAISE EXCEPTION 'audit reports are written only by the auditors (role tf_auditor), not by %', current_user
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS audit_reports_auditor_only ON audit_reports;
CREATE TRIGGER audit_reports_auditor_only BEFORE INSERT ON audit_reports
  FOR EACH ROW EXECUTE FUNCTION tf_auditor_only();
GRANT SELECT, INSERT ON audit_reports TO tf_auditor;
"""


def upgrade() -> None:
    op.execute(ROLE)
    op.execute(GUARD)


def downgrade() -> None:
    # The role is shared by every database on the server (tubeforge, tubeforge_test), so it stays.
    op.execute("REVOKE ALL ON audit_reports FROM tf_auditor")
    op.execute("DROP TRIGGER IF EXISTS audit_reports_auditor_only ON audit_reports")
    op.execute("DROP FUNCTION IF EXISTS tf_auditor_only()")
