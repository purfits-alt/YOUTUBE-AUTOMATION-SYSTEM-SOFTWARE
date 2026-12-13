"""Write an audit report as the auditors (AUDIT_AND_POLICY_SPEC §5.2, migration 0030, ADR-0040).

``audit_reports`` accepts rows only through the auditors' switch. The switch is as narrow as
possible: everything else in the transaction is flushed first, the report is inserted, and the
switch is undone at once. Only this package calls it.

- Normally the switch is ``SET LOCAL ROLE tf_auditor`` (the auditors' own database role).
- Where that role could not be created (no PostgreSQL superuser password on the owner's PC),
  ``tf_auditor_ready()`` is false and the switch is the transaction setting
  ``tubeforge.writer = auditor``; the database accepts it only in that case.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from tubeforge.db.models import AuditReport

ROLE = "tf_auditor"


def role_ready(db: Session) -> bool:
    """True when the app's login may switch to ``tf_auditor`` and the role may insert reports."""
    return bool(db.scalar(text("SELECT tf_auditor_ready()")))


def save_report(db: Session, report: AuditReport) -> AuditReport:
    """Insert ``report`` through the auditors' switch; nothing else is written under it."""
    db.flush()  # other pending rows are written as the application role, before the switch
    if role_ready(db):
        db.execute(text(f"SET LOCAL ROLE {ROLE}"))
        db.add(report)
        db.flush()
        db.execute(text("RESET ROLE"))
    else:
        db.execute(text("SELECT set_config('tubeforge.writer', 'auditor', true)"))
        db.add(report)
        db.flush()
        db.execute(text("SELECT set_config('tubeforge.writer', '', true)"))
    # On an error above the transaction is aborted and the rollback ends both switches by itself.
    return report
