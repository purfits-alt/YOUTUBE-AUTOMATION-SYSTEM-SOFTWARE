"""Only the auditors write audit reports (Phase 11 step D, AUDIT_AND_POLICY_SPEC §5.2, ADR-0040).

The database role ``tf_auditor`` (no login) is the only role meant to insert into
``audit_reports``. The application's login role is a member, and the auditor package switches to
it (``SET LOCAL ROLE tf_auditor``) only for the insert itself; a trigger refuses every other
insert, superusers included, so production code cannot write a verdict.

Creating the role needs CREATEROLE. CI and the Linux dev container run the migrations as a
superuser, so the role is created here; on the owner's PC ``tubeforge.ps1 setup`` creates it with
the PostgreSQL "postgres" password. If nobody can create it (owner report 2026-12-13: that
password is lost), the migration still succeeds and ``tf_auditor_ready()`` is false: the auditor
package then marks its insert with the transaction setting ``tubeforge.writer = auditor``, which
the trigger accepts only while the role is not usable. Either way the database refuses a report
written without the auditors' switch. The role is used as soon as it exists (setup again).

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
  GRANT SELECT, INSERT ON audit_reports TO tf_auditor;
EXCEPTION WHEN insufficient_privilege THEN
  RAISE NOTICE 'The role tf_auditor could not be created or granted to %; audit reports use the '
    'transaction marker until "tubeforge.ps1 setup" creates it (ADR-0040).', current_user;
END $$;
"""

GUARD = """
CREATE OR REPLACE FUNCTION tf_auditor_ready() RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT EXISTS (
    SELECT 1 FROM pg_roles r
    WHERE r.rolname = 'tf_auditor'
      AND pg_has_role(session_user, r.oid, 'MEMBER')
      AND has_table_privilege(r.oid, 'audit_reports', 'INSERT')
  )
$$;
CREATE OR REPLACE FUNCTION tf_auditor_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF current_user = 'tf_auditor' THEN
    RETURN NEW;
  END IF;
  IF current_setting('tubeforge.writer', true) = 'auditor' AND NOT tf_auditor_ready() THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'audit reports are written only by the auditors (role tf_auditor), not by %', current_user
    USING ERRCODE = 'insufficient_privilege';
END $$;
DROP TRIGGER IF EXISTS audit_reports_auditor_only ON audit_reports;
CREATE TRIGGER audit_reports_auditor_only BEFORE INSERT ON audit_reports
  FOR EACH ROW EXECUTE FUNCTION tf_auditor_only();
"""


def upgrade() -> None:
    op.execute(ROLE)
    op.execute(GUARD)


def downgrade() -> None:
    # The role is shared by every database on the server (tubeforge, tubeforge_test), so it stays.
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'tf_auditor') THEN "
        "REVOKE ALL ON audit_reports FROM tf_auditor; END IF; END $$"
    )
    op.execute("DROP TRIGGER IF EXISTS audit_reports_auditor_only ON audit_reports")
    op.execute("DROP FUNCTION IF EXISTS tf_auditor_only()")
    op.execute("DROP FUNCTION IF EXISTS tf_auditor_ready()")
