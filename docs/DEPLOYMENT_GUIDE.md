# Deployment Guide (Windows, native install)

**Version:** 1.1 · **Date:** 2026-12-26 (Phase 15 step D) · v1.0 approved at C6, 2026-11-08
**Status:** Verified. §2 is run from the first command on a fresh Windows machine by the CI job **Windows — clean install following the deployment guide (timed)**. That job covers download → doctor → setup → start → sign in → backup → key file → restore test → restore → sign in again, in `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE`, against the 60-minute target. The times of each run are in the job's summary. The owner followed the plain-language version on their PC (2026-11-08, `NEW_PC_SETUP_GUIDE.md`).
**Target:** Windows 10 (22H2) / 11, 8 GB RAM, no GPU · **Install root:** `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE` (changeable with `-InstallRoot`) · **Cost:** €0

## 1. Before you start (owner checklist)
| # | Item | Why | Cost |
|---|---|---|---|
| 1 | Windows 10 **22H2** + enrol in **Windows 10 Consumer ESU** (free option) or upgrade to Windows 11 | Security updates (ESU reportedly to Oct 2027) | Free |
| 2 | ≥ 60 GB free on **D:** | Models, renders, database | — |
| 3 | A Google account for a **test channel** and one for the real channel | Safe testing | Free |
| 4 | A Google Cloud project **without billing** (YouTube) and one for Gemini (also **no billing**) | API access, zero cost | Free |
| 5 | A Gmail account for notifications (Telegram also works where its sign-up is available) | Alerts | Free |
| 6 | A USB stick or second drive | Backup of the key file | — |

## 2. Install (verified 2026-12-26)
> **Step-by-step versions (two separate files, owner request 2026-12-27):** `docs/ADMIN_PC_GUIDE.md` (C1, the owner only: back up the old PC, set up a new empty PC from that backup) and `docs/TEAM_MEMBER_PC_GUIDE.md` (C2, every new user). `setup` and `update` copy them to `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides\` (the Admin PC guide on the Admin PC only). `docs/NEW_PC_SETUP_GUIDE.md` is now an index of the two.

**One-click installers (recommended; owner requests 2026-12-26 and 2026-12-27):** separate front doors, `infra/windows/install-admin-pc.ps1` (C1, the owner moving the Admin PC: `-Role admin -Mode move`), `infra/windows/install-team-pc.ps1` (C2, a team member PC: `-Role team`) and `infra/windows/install-new-admin-pc.ps1` (C3, a new, separate Admin PC that opens with the owner's Admin licence: `-Role newadmin`, sets `TUBEFORGE_NEW_ADMIN=1` so setup makes no key and no account; D-18). Each one downloads the newest `install-tubeforge.ps1` and runs it for its one kind of PC. `install-tubeforge.ps1` runs everything below in order, in one PowerShell window:
1. It checks the PC.
2. It asks **team member PC** (a new user: Editor, Author or Subscriber/Worker; installs the Team edition with `setup -Edition team`, NEW_PC_SETUP_GUIDE PART D) or **Admin PC, moving from my old PC** (C1, the folder that `tubeforge.ps1 move-out` filled on the old PC).
3. **Only the owner's PC is an Admin PC** (owner decision 2026-12-27, ADR-0055 amendment, OAUTH_SECURITY §3.1): the Admin edition opens only with the owner's Admin key (fingerprint pinned in `tubeforge/team/admin_pin.py`). A brand-new Admin install (`-Role admin -Mode new`) is not offered; it stops at setup ("this PC cannot become an Admin PC"). CI makes throwaway Admin keys and sets `TUBEFORGE_CI_UNPINNED=1`.
4. It asks before each missing program: Git, uv, Node.js LTS, then PostgreSQL 16.
   - PostgreSQL 16 opens in its own installer window, so the "postgres" password is never on a command line or in a log.
   - Windows shows its own "allow" prompt for each install.
5. It checks the "postgres" password once and passes it to the steps below for that window only.
6. It downloads TubeForge (git), then runs `doctor` and `setup`. When moving it runs `restore` with the key file and copies the media folder back.
7. Then `db-local-only` and `start`.

It can be run again: it skips what is done. The CI clean-install job runs it twice, once as a new PC and once as a move.

**Moving to another PC:** on the old PC, `tubeforge.ps1 move-out -Out "E:\TubeForge move"` fills one folder with:
- a fresh backup that passed its restore test;
- the key file (locked with a passphrase typed twice);
- the `data\media` folder;
- a how-to-restore note.

On the new PC, the installer's "move" choice uses that folder.

**By hand, what you install yourself (once, all free):**
1. **Git, uv and Node.js LTS**: `winget install --id Git.Git -e`, `winget install --id astral-sh.uv -e`, `winget install --id OpenJS.NodeJS.LTS -e`.
2. **PostgreSQL 16**: the EDB installer from postgresql.org.
   - Program files go on C: (~300 MB).
   - **Data directory:** `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\pgdata`, port 5432.
   - Choose a password for the "postgres" user and write it down.
   - After setup, `tubeforge.ps1 db-local-only` makes it answer this PC only (step B of Phase 15).
3. Open a **new** PowerShell window, so it sees the new programs.

**What TubeForge does (`get-tubeforge.ps1`, then `tubeforge.ps1 doctor`, `setup`, `start`):**
1. **Download:** `get-tubeforge.ps1` clones the repository into `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app` with git (or downloads a ZIP without git; then `update` is not possible).
2. **`doctor`:** checks the Windows build, RAM, free space on D:, the program files, uv, PostgreSQL client and service, the database's reach, FFmpeg, pnpm and the time zone. A red **FAIL** says what to install. WARN and INFO do not block.
3. **`setup`:**
   - **Folders and config:** folders under the install root; `config\tubeforge.toml`, which holds no secrets.
   - **Python:** `uv sync` makes the environment in `app\.venv` (uv downloads Python 3.12 itself). uv's cache is in `app\.cache\uv`.
   - **Database:** setup asks once for the "postgres" password. It creates the login role and database `tubeforge` (random password kept only in `%APPDATA%\postgresql\pgpass.conf`) and the auditors' role `tf_auditor` (ADR-0040).
   - **Migrations:** a backup is made first (`data\backups\db-before-update-<time>.dump`), then all migrations run.
   - **Restore test:** setup gives the right to make the restore-test database (ADR-0054).
   - **Master key:** created in **Windows Credential Manager** (`TubeForge / master-key-v1`).
   - **Owner account:** your e-mail, name and password, at least 12 characters and hard to guess (gap G5, 2026-12-26). A star shows for every character, paste works (right-click or Ctrl+V), the reason is shown when a password is not accepted, and it is typed twice. Forgot it? `tubeforge.ps1 reset-password` (it signs out every session).
   - **Downloads, each one checked:**
     - the local similarity model (~512 MB, ADR-0029);
     - FFmpeg 7.1.1 (~92 MB, sha256, ADR-0038);
     - the SEMRS brand kit into the Asset Library (ADR-0044);
     - the free voices, Kokoro and Piper for all 5 languages (~700 MB, sha256, ADR-0033);
     - optional, when you answer y: your own-voice clone tools (~1.5 GB, ADR-0019; later with `install-voice-clone`).
   - **Web pages:** setup builds the dashboard (pnpm, or Node.js's corepack) and stamps it with its version.
   - **Desktop shortcut:** `TubeForge.lnk` runs `tubeforge.ps1 start` and opens `http://127.0.0.1:8765`.
4. **`start`:** starts the API and both workers, waits for `/healthz` and prints `status`. Readiness and **Web pages** must say OK.

**Not automated (decided):**
- TubeForge does not install PostgreSQL, Git, uv or Node.js itself. These are official free installers that you run once; winget or the EDB installer is simpler and safer than a script choosing passwords and data folders for you.
- A packaged one-click installer is a Phase 16 product item (BUILD_TRACKER "Windows installer").

## 3. First-run configuration (in the dashboard)
1. Settings › General: timezone Asia/Karachi (default), quiet hours, night render window (01:00–07:00), disk budget.
2. Channels › Add channel → **Onboarding** (11 steps): create the test channel, verify by phone, put the logo, banner and description on it, Google Cloud project (**no billing**), enable YouTube Data API v3 + Analytics API, OAuth consent screen (External, add yourself as test user), OAuth **Desktop** client, privacy policy on GitHub Pages, Connect, test private upload. Click-by-click: `docs/OWNER_GUIDE_YOUTUBE_CONNECTION.md`.
3. Cost & Usage › providers: paste your **Gemini API key** (from a no-billing project) and enter the free limits shown in AI Studio. Add **Groq** (optional) the same way. Leave Tier P providers disabled.
4. Notifications › Channels › E-mail: connect your Gmail account (or Telegram where its sign-up works: create a bot with @BotFather, paste the token, send `/start`, confirm the code).
5. Settings › Backups: **Back up now**, **Test restore**, and **Download key file** to a USB stick (passphrase ≥ 12 chars).

## 4. Daily use
- Start: double-click **TubeForge** on the desktop. Stop: `tubeforge.ps1 stop`. Check: `tubeforge.ps1 status`.
- Leave the PC on overnight when long renders are queued (night window).
- If a Testing-mode OAuth token is about to expire (7 days), click **Re-authorise** in the banner.

## 5. Moving the OAuth app to "In production" (optional, recommended after Phase 4)
Removes the 7-day token expiry. In Google Cloud Console › OAuth consent screen › Publish app. Because the YouTube scopes are sensitive, Google may show your own account an "unverified app" screen, which you can accept for your personal use. Full verification is only needed if other people would use the app (Phase 4: a single-owner personal app can stay unverified; see `docs/OWNER_GUIDE_YOUTUBE_CONNECTION.md`).

## 6. Updates
`tubeforge.ps1 update`, one step:
1. Download the newest version while TubeForge keeps running (3 tries; nothing changes without a connection).
2. Stop TubeForge. Changed files in the app folder are put aside with `git stash`.
3. Run setup with the new script: `uv sync`, a database backup, then the migrations.
4. Start TubeForge.

If a migration fails, setup stops and TubeForge stays stopped. The database copy made just before is in `data\backups\db-before-update-<time>.dump`; restore it with `tubeforge.ps1 restore -File <that file>` (§7). Nothing is rolled back by itself.

**The web pages are checked too (owner report 2026-12-08):**
- Setup checks that installing and building the web pages worked.
- It stamps the build with its commit in `apps\web\dist\tubeforge-version.txt`.
- When the build fails, a red `FAIL` line says that the browser still shows the OLD pages.
- `status` shows a **Web pages** line: built from the installed version, or OLD.
- `status` ends with **What needs you** (owner request 2027-01-01): a read-only list from TubeForge's own data, most urgent first, each line naming where to act. It covers Emergency Stop or stopped uploads, a channel that needs Google sign-in again, serious weekly-health problems (money spent, a video made public without your choice, a video uploaded twice, an upload after a failed check, free space under 20 GB), approvals waiting, what each stuck video waits for (paused, the cut to approve, Edit in another app, a render waiting for the night window or free memory, rendering with no final running, the voice that cannot be used yet; 2027-01-02), jobs no worker has taken for 15 minutes (→ stop, then start), (for one video in detail: `tubeforge.ps1 video-report -Title RAG` prints its stage, last moves, renders, AI agent runs and background jobs; read-only, paste it to support; `tubeforge.ps1 agent-report` lists each AI agent with its results this week and its last error), videos blocked by a final check, videos with a chosen thumbnail still to send to the final checks, failed videos, a missing or old backup, no restore test in 30 days, and invitation codes that run out soon or have run out. "Nothing needs you right now" when all is well. (`tubeforge-admin next-steps` prints the same list.)
- Without `pnpm`, the build uses Node.js's `corepack`.
- The API sends `index.html` with `Cache-Control: no-cache` (assets with a hash in their name: one year, immutable), so a normal reload shows the new version.

## 7. Backup & restore (built in Phase 15 step A, ADR-0054)
- **Automatic daily backup at 03:00 PKT:** the whole database (`pg_dump -Fc`) into the main backup folder (`data\backups` unless you choose another), as `db-daily-<time>.dump`. The sign-ins and keys inside are encrypted.
- **Where backups go:** Settings › Backups › *Where backups are saved*:
  - **Main folder** (internal, this PC's disk is best). Leave it blank for `data\backups`.
  - **Extra copy folder** (external drive or USB stick, for example `E:\TubeForge backups`). Every backup is copied there and checked. If the drive is not plugged in, the backup is still made and you get a **Backup made, extra copy missing** alert.
  - Backups found in those folders that are not in the list (from another PC or before a reinstall) are shown; **Add and test** adds one and tests it.
- **Keep the external drive safe:** backup files hold your channel names, scripts and settings in readable form. Every password and sign-in in them stays encrypted, and only your key file plus its passphrase opens those (OAUTH_SECURITY §11, B-4).
- **Old backups:** Settings › Backups › *Old backups* › **Keep** › **Only the newest 5 / 7 / 10 / 15 / 20**.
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

## 9. Uninstall (by hand; there is no uninstall command)
1. Optional: in Channels, **Disconnect** each YouTube channel (this revokes its sign-in at Google).
2. `tubeforge.ps1 stop`.
3. Make a last backup and key file if you may want the data again (§7).
4. Delete the folder `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app`. Keep `data\` unless you are sure: it holds your videos and backups.
5. Windows Credential Manager › Windows Credentials › remove **TubeForge / master-key-v1**.
6. Optional: uninstall PostgreSQL 16 (Apps › Installed apps), or drop only the `tubeforge` database.

## 10. Troubleshooting
**Runbooks (Phase 16):** `docs/runbooks/`, also in `Guides\TubeForge - What to do when something goes wrong.txt` on the Admin PC. They cover a channel that needs sign-in, waiting for quota, a failed upload, a provider limit, a full disk, Emergency Stop and restore.

| Symptom | Fix |
|---|---|
| Wikipedia research is refused or slow (HTTP 403/429) | Wikimedia asks API users for contact details. Add a line `research_contact = "https://your-site-or-e-mail"` to `config\tubeforge.toml`, then `stop` and `start` |
| Dashboard won't open, or "backend is not responding" | `tubeforge.ps1 status`, then `repair-db`, then `doctor` |
| `setup` says "failed to remove file … tubeforge-api.exe … being used by another process" | TubeForge was running. Since Phase 5, `setup` stops it first and starts it again afterwards; on an older copy run `tubeforge.ps1 stop`, then `setup` |
| "Needs sign-in" | runbook 1 (`docs/runbooks/01-reauth.md`) |
| "Waiting for quota" | runbook 2 |
| An upload failed or was refused | runbook 3 |
| Provider limit reached | runbook 4 |
| Render very slow | Use LONG_720, the night window, close other apps (VIDEO_PRODUCTION_SPEC §11) |
| Disk low on D: | runbook 5 |
