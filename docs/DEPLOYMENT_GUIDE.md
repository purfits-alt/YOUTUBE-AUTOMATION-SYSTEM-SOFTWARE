# Deployment Guide (Windows, native install)

**Version:** 1.0 (approved at C6, 2026-11-08) · **Date:** 2026-11-08
**Status:** Plan. The exact commands are finalised and **verified on a clean machine in Phase 15**. Steps marked 🛠 are created during the build phases.
**Target:** Windows 10 (22H2) / 11, 8 GB RAM, no GPU · **Install root:** `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE` (changeable) · **Cost:** €0

## 1. Before you start (owner checklist)
| # | Item | Why | Cost |
|---|---|---|---|
| 1 | Windows 10 **22H2** + enrol in **Windows 10 Consumer ESU** (free option) or upgrade to Windows 11 | Security updates (ESU reportedly to Oct 2027) | Free |
| 2 | ≥ 60 GB free on **D:** | Models, renders, database | — |
| 3 | A Google account for a **test channel** and one for the real channel | Safe testing | Free |
| 4 | A Google Cloud project **without billing** (YouTube) and one for Gemini (also **no billing**) | API access, zero cost | Free |
| 5 | A Telegram account (for notifications) | Alerts | Free |
| 6 | A USB stick or second drive | Backup of the key file | — |

## 2. Install (🛠 `tubeforge.ps1 setup` automates most steps)
> **Owner's step-by-step version:** `docs/NEW_PC_SETUP_GUIDE.md` (plain language, with moving to a new PC from a backup). `setup` and `update` copy it to `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides\TubeForge - New PC setup guide.txt` (owner request 2026-12-26).

1. **Download** the release zip (or `git clone`) into `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\`.
2. Open **PowerShell as your user** (not admin, unless a step asks) and run:
   ```powershell
   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   & "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows\tubeforge.ps1" doctor
   ```
   `doctor` checks: Windows build, RAM, D: free space, time sync, PowerShell version, existing installs.
3. **PostgreSQL 16:** the installer from postgresql.org (EDB). Program files go on C: (~300 MB). **Data directory:** `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\pgdata`, port 5432, listen on localhost only. Choose a strong postgres password (`setup` stores it encrypted). 🛠 `setup` can run the installer silently with these options.
4. **Python & tools:** `setup` installs **uv** (user-level), which installs Python 3.12 into `app\.python\` and creates the venv. All caches are redirected to `D:\…\app\.cache`.
5. **FFmpeg:** `setup` downloads a pinned, hash-verified Windows build into `tools\` (LGPL/GPL build, used as an external program).
6. **Models** (prompted downloads, hash-checked) into `models\`: Kokoro-82M (Apache-2.0), Piper voices you choose (licences shown), faster-whisper small (int8), OpenVoice V2 (optional), Chatterbox (optional, large). Ollama is optional (`OLLAMA_MODELS` set to `models\ollama`).
7. **Database:** `setup` creates DB `tubeforge` and its login role `tubeforge` (password kept in `%APPDATA%\postgresql\pgpass.conf`), then runs migrations (all tables, roles/permissions seed). It also creates the auditors' role `tf_auditor` (no login, granted to `tubeforge`), the only role that may write audit reports (Phase 11 step D, migration 0030; migration 0032 repairs a database that ran 0030's first version, owner report 2026-12-19); on an install from before Phase 11, `setup` offers to create it with the PostgreSQL "postgres" password; pressing Enter skips, and TubeForge works without it (ADR-0040). Append-only tables are protected by triggers. A read-only role (`tf_readonly`) is not needed yet and is not created.
8. **Master key:** `setup` creates the master key in **Windows Credential Manager** (`TubeForge / master-key-v1`).
9. **Owner account:** `setup` asks for e-mail, display name and password (≥ 12 chars, hard to guess; typed twice, hidden). Enable 2FA later in Settings (recommended). If you forget it, run `tubeforge.ps1 reset-password` on this PC (it signs out every session).
10. **Desktop shortcut:** `TubeForge.lnk` → `tubeforge.ps1 start` + opens `http://127.0.0.1:8765`.

## 3. First-run configuration (in the dashboard)
1. Settings › General: timezone Asia/Karachi (default), quiet hours, night render window (01:00–07:00), disk budget.
2. Channels › Add channel → **Onboarding** (11 steps): create the test channel, verify by phone, put the logo, banner and description on it, Google Cloud project (**no billing**), enable YouTube Data API v3 + Analytics API, OAuth consent screen (External, add yourself as test user), OAuth **Desktop** client, privacy policy on GitHub Pages, Connect, test private upload. Click-by-click: `docs/OWNER_GUIDE_YOUTUBE_CONNECTION.md`.
3. Cost & Usage › providers: paste your **Gemini API key** (from a no-billing project) and enter the free limits shown in AI Studio. Add **Groq** (optional) the same way. Leave Tier P providers disabled.
4. Notifications › Telegram: create a bot with @BotFather, paste the token, send `/start` to your bot, confirm the code.
5. Settings › Storage & backups: run the first backup and **export the key file** to a USB stick (passphrase ≥ 12 chars).

## 4. Daily use
- Start: double-click **TubeForge** on the desktop. Stop: `tubeforge.ps1 stop` (or the tray/menu option 🛠).
- Leave the PC on overnight when long renders are queued (night window).
- If a Testing-mode OAuth token is about to expire (7 days), click **Re-authorise** in the banner.

## 5. Moving the OAuth app to "In production" (optional, recommended after Phase 4)
Removes the 7-day token expiry. In Google Cloud Console › OAuth consent screen › Publish app. Because the YouTube scopes are sensitive, Google may show your own account an "unverified app" screen, which you can accept for your personal use. Full verification is only needed if other people would use the app (Phase 4: a single-owner personal app can stay unverified; see `docs/OWNER_GUIDE_YOUTUBE_CONNECTION.md`).

## 6. Updates
`tubeforge.ps1 update`: stop → backup → pull release → `uv sync` → migrate → start. It rolls back automatically if migrations fail (restores the pre-update DB dump).

**The web pages are checked too (owner report 2026-12-08):**
- Setup checks that installing and building the web pages worked.
- It stamps the build with its commit in `apps\web\dist\tubeforge-version.txt`.
- When the build fails, a red `FAIL` line says that the browser still shows the OLD pages.
- `status` shows a **Web pages** line: built from the installed version, or OLD.
- Without `pnpm`, the build uses Node.js's `corepack`.
- The API sends `index.html` with `Cache-Control: no-cache` (assets with a hash in their name: one year, immutable), so a normal reload shows the new version.

## 7. Backup & restore (built in Phase 15 step A, ADR-0054)
- **Automatic daily backup at 03:00 PKT:** the whole database (`pg_dump -Fc`) into the main backup folder (`data\backups` unless you choose another), as `db-daily-<time>.dump`. The sign-ins and keys inside are encrypted.
- **Where backups go:** Settings › Backups › *Where backups are saved*:
  - **Main folder** (internal, this PC's disk is best). Leave it blank for `data\backups`.
  - **Extra copy folder** (external drive or USB stick, for example `E:\TubeForge backups`). Every backup is copied there and checked. If the drive is not plugged in, the backup is still made and you get a **Backup made, extra copy missing** alert.
  - Backups found in those folders that are not in the list (from another PC or before a reinstall) are shown; **Add and test** adds one and tests it.
- **Keep the external drive safe:** backup files hold your channel names, scripts and settings in readable form. Every password and sign-in in them stays encrypted, and only your key file plus its passphrase opens those (OAUTH_SECURITY §11, B-4).
- **Old backups:** Settings › Backups › *Old backups* › **Keep: only the newest 5 / 7 / 10 / 15 / 20**.
  - Older backups and their extra copies are then deleted automatically. The newest one and the newest one whose restore test passed always stay.
  - Every backup also has **Delete** (asks for your password; your last backup cannot be deleted).
  - The page's sections fold open and closed.
  - TubeForge keeps the newest 14 daily backups plus one per week for 8 weeks. Backups you make yourself, and the copies made before an update or a restore, are never removed.
  - A failed backup sends a **Backup failed** alert.
  - Videos and pictures (`data\media`) are not in it: copy that folder to an external disk yourself.
- **Back up now:** Settings › Backups › **Back up now**, or `tubeforge.ps1 backup`.
- **Key file (do this once, and again after a new PC):** Settings › Backups › type a passphrase twice (12+ characters) › **Download key file**. Then copy the `.tfkey` file to a USB stick and delete it from Downloads.
  - Or run `tubeforge.ps1 export-key -Out "E:\tubeforge.tfkey"`.
  - Keep the passphrase somewhere safe, not on this PC. You need the key file **and** the passphrase to open a backup on another PC.
- **Restore test (monthly; the security report reminds you):**
  - Settings › Backups › **Test restore** on a backup.
  - To check that the USB key file works, run `tubeforge.ps1 restore-test -KeyFile "E:\tubeforge.tfkey"` (newest backup; add `-File "<dump>"` for another one).
  - The test restores into a separate test database, opens the saved secrets and removes the test database. Your real data is not touched.
  - A backup with an extra copy also has **Test external copy**.
  - First time only: TubeForge needs permission to create that test database. `setup` asks once for the PostgreSQL "postgres" password (Enter skips). If it was skipped, the test says so; then run `tubeforge.ps1 allow-restore-test` once and type that password.
- **Restore** (same PC, or a new PC after `get-tubeforge.ps1` + `setup`). Each backup in Settings › Backups › *How to restore this backup* shows this command with its own path (main folder or extra copy) and a **Copy** button:
  ```
  powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 restore -File "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\data\backups\db-daily-<time>.dump" -KeyFile "E:\tubeforge.tfkey"
  ```
  - It asks for the passphrase and for `YES`.
  - It stops TubeForge, saves the current database first (`db-before-restore-<time>.dump`), restores, puts the key file's key into Credential Manager, upgrades the database and starts TubeForge.
  - If a different key was already there, it is saved first as `key-before-restore-<time>.tfkey`.
  - If the restore fails, nothing is changed and TubeForge stays stopped.

## 8. Linux / developer setup
`infra/compose/docker-compose.dev.yml` (Postgres 16 + API + workers + Vite dev server), `uv sync`, `pnpm install`, `pre-commit install`. Used by CI and contributors, not on the owner's PC.

## 9. Uninstall
`tubeforge.ps1 uninstall`: revokes OAuth tokens (optional), deletes the API data per DP-4, removes the master key from Credential Manager, and leaves `data\` in place unless `--purge` is given.

## 10. Troubleshooting (runbooks in Phase 16)
| Symptom | Fix |
|---|---|
| Wikipedia research is refused or slow (HTTP 403/429) | Wikimedia asks API users for contact details. Add a line `research_contact = "https://your-site-or-e-mail"` to `config\tubeforge.toml`, then `stop` and `start` |
| Dashboard won't open | `tubeforge.ps1 status`; check the PostgreSQL service; `doctor` |
| `setup` says "failed to remove file … tubeforge-api.exe … being used by another process" | TubeForge was running. Since Phase 5, `setup` stops it first and starts it again afterwards; on an older copy run `tubeforge.ps1 stop`, then `setup` |
| "Needs re-authorisation" | Click Re-authorise; if it repeats every 7 days, consider §5 |
| Quota wait | Wait for the reset (shown in PKT) or reduce research searches |
| Provider limit reached | The fallback provider runs or the task waits; adjust limits in Cost & Usage |
| Render very slow | Use LONG_720, the night window, close other apps; check RAM in System health |
| Disk low on D: | Asset Library › cleanup intermediates; move old masters to another drive |
