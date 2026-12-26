# ADR-0054: Database backups, a passphrase key file and a restore test

**Status:** Accepted (Phase 15 step A; follows DEPLOYMENT_GUIDE §7 and OAUTH_SECURITY §5) · **Date:** 2026-12-25 · **Deciders:** Owner (Phase 15 started 2026-12-25)

## Context
- Phase 15 asks for daily backups at 03:00 PKT, a key export protected by a passphrase, and a restore test (roadmap Phase 15 tasks 2; acceptance "restore on a clean install works").
- Secrets in the database (YouTube and Gmail sign-ins, client secrets, alert targets, provider keys, the 2FA secret) are AES-256-GCM ciphertext. The master key lives only in Windows Credential Manager. A database dump on its own can therefore not be used on another PC.
- The owner's rule (2026-12-25): back up every database before it is changed, delete no files.

## Decision
- **Database backup:** `pg_dump -Fc` into `data\backups\db-<label>-<time>.dump`, recorded in `backups` (migration 0039 adds `label`, `key_fingerprint`, `restore_test`). Labels: DAILY (worker job `mnt.backup`, 03:00 PKT), MANUAL (Settings › Backups › Back up now, `tubeforge.ps1 backup`), BEFORE_RESTORE (made automatically before a restore). The update's `db-before-update-*.dump` (ADR-0053) stays as it is.
  - **Retention:** only DAILY files are pruned: the newest 14, plus the newest of each of the 8 weeks before them. Their rows stay (status PRUNED). MANUAL, BEFORE_RESTORE and before-update copies are never removed.
  - A failed dump is recorded (status FAILED) and raises the WARNING event `backup.failed`; earlier backups are untouched.
  - Media (`data\media`) is not in the dump; the owner copies that folder (DEPLOYMENT_GUIDE §7).
- **Key file (`.tfkey`):** the 32-byte master key sealed with the owner's passphrase: scrypt (n = 2^17, r = 8, p = 1, 16-byte salt) → AES-256-GCM, the JSON header (format, key id, fingerprint, KDF, nonce) authenticated as associated data. Passphrase ≥ 12 characters, typed twice.
  - Made in the browser (Settings › Backups › Download key file, password re-entry first, `Cache-Control: no-store`, TubeForge keeps no copy) or with `tubeforge.ps1 export-key -Out E:\tubeforge.tfkey`.
  - Only a row is kept (label KEY_EXPORT, fingerprint, time) so the page can say when a key file was last made.
  - The **fingerprint** is the first 16 hex digits of SHA-256("tubeforge-master-key-fingerprint:" + key): it matches a key file to a backup and reveals nothing about the key.
- **Restore test:** the dump is restored with `pg_restore --no-owner --no-privileges` into a scratch database `tubeforge_restore_test`. Then every sealed secret found there (up to 50 per table) is opened with the key, and the scratch database is dropped. Checks: file present, checksum unchanged, readable, restored, schema version, an owner exists, secrets open. The result (no secret material) is stored on the row and written to `restore-test-<time>.json`, whose date A30 reads (< 30 days).
  - In the browser it uses this PC's key (worker job `mnt.backup_restore_test`). `tubeforge.ps1 restore-test -KeyFile E:\tubeforge.tfkey` proves the USB key file itself works.
  - The `tubeforge` database role needs CREATEDB for the scratch database. New installs create the role with it. Older installs grant it once in setup with the "postgres" password, which is optional (Enter skips; backups still run).
- **Restore:** `tubeforge.ps1 restore -File <dump> -KeyFile <key file>`:
  1. Stops TubeForge.
  2. Backs up the current database (BEFORE_RESTORE).
  3. Runs `pg_restore --clean --if-exists --no-owner --single-transaction`. If this fails, nothing changes and TubeForge stays stopped.
  4. Puts the key file's key into Credential Manager. A different key already there is first saved as `key-before-restore-<time>.tfkey` with the same passphrase.
  5. Opens the restored secrets.
  6. Runs the database upgrade and starts TubeForge.
- **Tools and passwords:** pg_dump / pg_restore / psql are run as argv lists (the install path has spaces), found through `TUBEFORGE_PG_BIN` (set by tubeforge.ps1 to psql's folder), the server's own version folder (`C:\Program Files\PostgreSQL\<major>\bin`, `/usr/lib/postgresql/<major>/bin`), PATH or `C:\Program Files\PostgreSQL\*\bin`. A tool newer than the server is skipped (and refused with a clear message if it is the only one): PostgreSQL 17's pg_dump writes `SET transaction_timeout`, which a 16 server rejects during a restore (seen in CI, 2026-12-25). The database password is read from the database URL or pgpass.conf and passed only in the child's `PGPASSWORD`, never on a command line, in a log or in the repository.

## Amendment 2026-12-26: folders, an extra copy and the restore-test permission
Owner report: "Restore test failed: Could not make the test database" (twice, after the update). The owner also asked to choose where backups go (internal or external) and the source for a restore.
- **Main folder:** Settings › Backups › *Where backups are saved*. Blank means TubeForge's own `data\backups`. Stored in `system_settings.settings.backup_folder`. A folder is accepted only if it is a full path on a connected drive and TubeForge can write a test file there. Older backups stay where they are (each row keeps its path). Restore-test reports and safety key files stay in `data\backups`; A30 looks in both folders for the newest backup.
- **Extra copy (recommended: an external drive):** `system_settings.settings.backup_copy_folder`. After every successful backup the file is copied there and its SHA-256 is compared. The row records `copy_path` or `copy_error` (migration 0040). A missing drive never fails the backup: the backup stays OK and the owner gets a **Backup made, extra copy missing** alert. Pruning a DAILY backup removes its copy too; if the drive is not connected, that copy stays.
- **Restore source:** each backup can be tested from its main file or its extra copy (`?source=copy`). Each backup shows the exact `tubeforge.ps1 restore -File "<path>"` command for either copy (a restore stops TubeForge, so it stays in PowerShell).
  - Dumps found in either folder that the list does not know (another PC, a reinstall) are listed. **Add and test** records them as IMPORTED and runs a restore test. Only plain `*.dump` names inside those two folders are accepted.
- **Restore-test permission:** the test now asks PostgreSQL whether TubeForge's login may create databases before trying. If not, it says exactly what to do: run `tubeforge.ps1 allow-restore-test` (a new command that asks plainly for the "postgres" password and checks the result). Any other failure shows PostgreSQL's own message instead of only the error class.
- **Restore of an older backup:** the restored database is upgraded to the current version before TubeForge records anything in it.

**Amendment 2026-12-26 (2): old backups.** The owner asked to "delete old backup files … keep last 5-10 … or place there delete button". This replaces "MANUAL and before-update copies are never removed" whenever the owner chooses one of the following:
- **Keep only the newest N** (5, 7, 10, 15 or 20; `system_settings.settings.backup_keep`; default: keep all, as before).
  - After each backup, and when the choice is saved, older backups of any label are deleted together with their extra copies.
  - The newest backup and the newest one whose restore test passed are always kept.
  - Nothing is deleted right before a restore (the BEFORE_RESTORE backup does not trigger it).
- **Delete** on any backup: password re-entry, a confirmation, and the last good backup can't be deleted (409 `LAST_BACKUP`).
- In both cases the row stays as a record (status DELETED, hidden from the list) and the action is audited.
- **Before-update copies** made by `tubeforge.ps1 update` are listed as backups (label BEFORE_UPDATE) instead of under "found", so they can be tested, deleted and counted.

## Consequences
- The owner needs the key file **and** its passphrase to bring backups to a new PC. Losing both means a new install with new sign-ins (the data in the dump is still readable, the secrets are not).
- A30's backup check is a warning until the first backup exists (it was INFO "comes in Phase 15").
- Introduces no paid dependency ✔ (PostgreSQL's own tools, `cryptography` already in use).
