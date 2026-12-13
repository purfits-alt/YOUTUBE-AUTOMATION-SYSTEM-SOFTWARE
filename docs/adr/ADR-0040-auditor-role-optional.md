# ADR-0040: The auditors' database role is used when it exists; a transaction marker otherwise

**Status:** Accepted · **Date:** 2026-12-13 · **Deciders:** TubeForge, after the owner's report (2026-12-13: the update asked for the PostgreSQL "postgres" password, it was not accepted, and the update stopped half way) · **Relates to:** AUDIT_AND_POLICY_SPEC §5.2, DEPLOYMENT_GUIDE §7, migration 0030

## Context
AUDIT_AND_POLICY_SPEC §5.2 says the role `tf_auditor` is the only one that may insert into `audit_reports`. Creating a role needs a PostgreSQL superuser. On the owner's PC, TubeForge's own login (`tubeforge`) cannot create roles, and the "postgres" password from the PostgreSQL installer was not available.

Step D made the update need that password. When the password failed, setup stopped before the migrations, and TubeForge stayed off.

## Decision
1. **The role is preferred, not required.** Migration 0030 tries to create the role, grant it to the app's login and grant it SELECT/INSERT on `audit_reports`. If it lacks the privilege, it carries on with a notice.
2. **`tf_auditor_ready()`** (SQL) is true when the role exists, the session's login is a member, and the role may insert reports.
3. **The trigger `audit_reports_auditor_only`** accepts an insert in two cases only:
   - it is made as `tf_auditor`;
   - **only while `tf_auditor_ready()` is false**, the transaction carries the marker `tubeforge.writer = auditor`.

   Everything else is refused, superusers included.
4. **One writer.** `tubeforge_auditors.role.save_report` is the only code that switches: it uses the role when it is ready, otherwise the marker, for the insert alone. Import-lint checks that only that file names the role or the marker.
5. **Setup never stops on it.** `Initialize-AuditorRole` runs after the migrations. If the role is not ready, it offers to create it with the "postgres" password:
   - pressing Enter skips;
   - a wrong password only warns;
   - running setup again later finishes it.

   A new install creates the role together with the database, using the password it already asks for.

## Consequences
- The independence the spec wants holds on every install: the database refuses a report not written through the auditors' switch, and the switch lives in one lint-checked file.
- Where the role exists, the switch is a real database role. Where it does not, it is a transaction marker that the login could set, but only `role.py` does. In both cases the guarantee is "no other code path"; a separate *login* for the auditors would be stronger and is not planned.
- Free: PostgreSQL only. Introduces no paid dependency ✔.
