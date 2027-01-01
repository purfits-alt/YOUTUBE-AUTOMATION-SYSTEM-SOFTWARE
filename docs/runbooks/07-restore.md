# 7. Get your data back (restore)

**When**
- The database is damaged.
- You deleted something important.
- The PC broke and you are setting up a new one.

**What you need**
- A backup file (`db-daily-<time>.dump`). It is in `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\data\backups`, or on your extra-copy drive.
- Your key file (`.tfkey`, on your USB stick) **and** its passphrase. Without both, the saved sign-ins and keys inside the backup cannot be opened.

**Check first (safe, changes nothing):** **Settings & Integrations › Backups** › **Test restore** on the backup you want. It must say **Restore test passed**.

**Restore on the same PC**
1. In **Settings & Integrations › Backups**, open the backup's **How to restore this backup** and press **Copy**. It copies the exact command with the right path.
2. Open PowerShell and go to the TubeForge folder:
   ```
   cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"
   ```
3. Paste the command and press Enter. It looks like:
   ```
   powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 restore -File "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\data\backups\db-daily-<time>.dump" -KeyFile "E:\tubeforge.tfkey"
   ```
4. Type the passphrase, then `YES`.
5. TubeForge stops, saves the current database first (`db-before-restore-<time>.dump`), restores, and starts again.
6. Open http://127.0.0.1:8765, press Ctrl+F5 and sign in.

**If the restore fails:** nothing was changed and TubeForge stays stopped. Run `start`, then send the message you saw.

**On a new PC:** follow Guides › "TubeForge - Admin PC guide (C1).txt". Its installer `install-admin-pc.ps1` installs TubeForge and restores in one go from the folder that `move-out` filled. If the old PC is broken, put your newest backup file (`db-....dump`) and your key file (`.tfkey`) together in one folder on a USB stick, and give the installer that folder.

**Videos and pictures** (`data\media`) are not in the database backup. Copy that folder back from your external drive.
