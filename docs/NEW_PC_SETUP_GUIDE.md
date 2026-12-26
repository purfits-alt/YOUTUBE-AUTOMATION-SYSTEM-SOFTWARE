TUBEFORGE - NEW PC SETUP GUIDE (step by step)
=============================================

TubeForge copies this guide to D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides every time
setup or update runs, so the copy on your PC is always the newest one.
Source: docs/NEW_PC_SETUP_GUIDE.md in the TubeForge repository.

Everything here is free. Nothing asks for a credit card.
Time: about 45-60 minutes (most of it is downloads).

THE EASY WAY: the one-click installer (recommended)
  1. Moving from an old PC? First do "ON THE OLD PC" below (one command).
  2. On the new PC do "ON THE NEW PC" below: one download, one command. The installer
     then does PART A, PART B and PART C1 or C2 for you, in order, and asks you before
     every program it installs.
  The step-by-step parts further down (PART A, B, C1, C2) are the same steps by hand:
  use them only if the installer stops and tells you to.


---------------------------------------------------------------------------
ON THE OLD PC (only when moving): put everything on a USB stick in one step
---------------------------------------------------------------------------
1. Plug in a USB stick or external drive (for example it becomes E:).
2. Open PowerShell and paste these one at a time:

     cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"
     powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 move-out -Out "E:\TubeForge move"

3. It asks for a passphrase for your key file (at least 12 characters), twice.
   WRITE THE PASSPHRASE ON PAPER. Without it the backup cannot be opened on the new PC.
4. It does 4 things and says "Done":
     1/4 makes a fresh backup of the database
     2/4 tests that backup (restore test)
     3/4 copies the backup and your key file to E:\TubeForge move
     4/4 copies your videos, pictures and sounds (the media folder)
   It also writes "README - how to restore.txt" in that folder.
5. Take the USB stick and the paper with the passphrase to the new PC.
   The old PC still works; nothing was removed from it.


---------------------------------------------------------------------------
ON THE NEW PC: the one-click installer
---------------------------------------------------------------------------
1. Press the Windows key, type PowerShell, press Enter (a normal window is fine).
2. Paste these one at a time and press Enter after each:

     cd $env:USERPROFILE\Downloads
     curl.exe -L -o install-tubeforge.ps1 https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/infra/windows/install-tubeforge.ps1
     powershell -ExecutionPolicy Bypass -File .\install-tubeforge.ps1

3. Answer its questions. It shows "==== STEP ..." before each part:
   - "Which PC is this?"  Type the number:
       1 = ADMIN PC, brand-new: your own TubeForge (you are the owner), nothing from before.
       2 = ADMIN PC, moving from your OLD (backup) PC: it asks for the folder on the USB
           stick that move-out filled (for example E:\TubeForge move).
       3 = TEAM MEMBER PC: for a person you hire, as Editor, Author or Subscriber/Worker
           (a manager gets one of these roles). This comes with the team edition, after
           Phase 15; today the installer explains the roles and installs nothing.
     Every step then shows "Installing: ADMIN PC (owner), ..." so you always see which
     one is being installed, and the last lines say "Installed: ...".
   - STEP A2: Git, then uv, then Node.js. For each one it asks "Install ... now? (Y/N)".
     Type Y. Windows may show "Do you want to allow this app to make changes?": click Yes.
     A program that is already on the PC is skipped.
   - STEP A3: PostgreSQL 16. Type Y. PostgreSQL's own installer window opens. Choose:
       Data Directory: D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\pgdata
       Password: choose one for "postgres" and WRITE IT DOWN
       Port: 5432 ; at the end untick Stack Builder.
     Back in PowerShell, give that password once (stars show; paste works).
     TubeForge uses it for the rest of the install and does not ask again.
   - STEP B1-B3: it downloads TubeForge, checks the PC and runs setup (10-30 minutes).
     Brand-new: it asks for your e-mail, name and an owner password (at least 12
     characters, hard to guess, typed twice).
     Moving: no account is made here; your old one comes back in the next step.
     "Install your own-voice clone too? (y/N)": y if you narrate in your own voice.
   - STEP C1 (moving only): type the key file's passphrase (from the paper), then YES.
     Your database, key and media come back.
   - STEP B4-B5: the database is set to answer this PC only, and TubeForge starts.
4. At the end it says "TubeForge is installed and running" and opens http://127.0.0.1:8765.
   - Brand-new: sign in, then do PART C2 below (C2-1 to C2-5).
   - Moving: sign in with your OLD e-mail and password, then do C1-4 and C1-5 below.
5. Restart the PC once (so the database answers this PC only).

If it stops with a red FAIL line, it says why. Fix that and run the same command again:
it skips what is done and continues where it stopped.


---------------------------------------------------------------------------
PART A - Install the free programs TubeForge needs (one time)
---------------------------------------------------------------------------
The new PC needs Windows 10 22H2 or Windows 11, 8 GB RAM and at least 60 GB free on D:.

A1. Open PowerShell
    Press the Windows key, type PowerShell, press Enter.
    (A normal window is fine. Do not choose "Run as administrator" unless Windows asks.)

A2. Install Git, uv (runs Python for TubeForge) and Node.js (builds the pages).
    Paste these one at a time and press Enter after each. Answer Y if asked.

      winget install --id Git.Git -e
      winget install --id astral-sh.uv -e
      winget install --id OpenJS.NodeJS.LTS -e

    If "winget" is not found: open Microsoft Store, search "App Installer",
    install or update it, then try again.

A3. Install PostgreSQL 16 (the database)
    1. In Edge open https://www.postgresql.org/download/windows/
       and click "Download the installer" (EDB). Choose version 16.x for Windows x86-64.
    2. Run the installer and click Next through it, with these choices:
       - Components: keep all ticked (Stack Builder is not needed; you may untick it).
       - Data directory: D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\pgdata
       - Password: choose a password for the "postgres" user.
         WRITE IT DOWN. TubeForge asks for it during setup.
       - Port: 5432
       - Locale: Default
    3. Finish. If it offers Stack Builder at the end, untick it and close.

A4. Close PowerShell and open a NEW PowerShell window
    (so it sees the programs you just installed).


---------------------------------------------------------------------------
PART B - Install TubeForge
---------------------------------------------------------------------------
B1. Download TubeForge into D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app
    Paste these one at a time:

      cd $env:USERPROFILE\Downloads
      curl.exe -L -o get-tubeforge.ps1 https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/infra/windows/get-tubeforge.ps1
      powershell -ExecutionPolicy Bypass -File .\get-tubeforge.ps1

B2. Go to TubeForge's folder:

      cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"

B3. Check the PC:

      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 doctor

    Every line should be OK, WARN or INFO. A red FAIL line tells you what to install;
    install it, open a new PowerShell, and run doctor again.

B4. Run setup (10-30 minutes; it downloads the voices, FFmpeg and a small AI model):

      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 setup

    It asks you a few things:
    - PostgreSQL "postgres" password: the password from step A3. A star shows for every
      character; you can paste it with a right-click or Ctrl+V. Then press Enter.
      It may ask more than once; give the same password each time.
    - Owner account: your e-mail, your name and a password: at least 12 characters and
      hard to guess (for example 3 or 4 unrelated words with a number). Stars show while
      you type. If it is not accepted, TubeForge says why; then you type it once more.
      If you are moving from an old PC (PART C1), any account is fine here:
      the restore brings your real account back.
    - "Install your own-voice clone too? (y/N)": press N unless you want TubeForge to
      narrate in your own voice (about 1.5 GB extra; you can add it later with
      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 install-voice-clone).

    At the end it says "Setup complete" and makes a TubeForge icon on the desktop.

B5. Check that the restore test is allowed (needed for Settings > Backups > Test restore):

      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 allow-restore-test

    Type the "postgres" password again. It should say: Restore test  OK

B6. Start TubeForge:

      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 start
      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 status

    Then open http://127.0.0.1:8765 in Edge.
    From now on you can start TubeForge with the TubeForge icon on the desktop.

Now do PART C1 (moving from an old PC) OR PART C2 (brand-new start).


---------------------------------------------------------------------------
PART C1 - Bring your old TubeForge back (moving PCs)
---------------------------------------------------------------------------
C1-1. Plug in the USB stick / external drive with your backup and key file.
      Note its drive letter in File Explorer (for example E:).

C1-2. In PowerShell (still in the infra\windows folder) run - use YOUR file names:

      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 restore -File "E:\db-manual-20261226-035708.dump" -KeyFile "E:\tubeforge-key-20261226.tfkey"

      - Type the key file's passphrase and press Enter.
      - Type YES and press Enter.
      TubeForge stops, saves the new (empty) database first, restores your backup,
      puts your key into Windows Credential Manager, upgrades the database and starts again.
      If anything fails, nothing is changed and it tells you why.

C1-3. Copy your media folder back:
      copy the "media" folder from the USB stick into
      D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\data
      (so it becomes D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\data\media).

C1-4. Open http://127.0.0.1:8765 and press Ctrl+F5.
      Sign in with your OLD e-mail and password (from the old PC).
      Your channels, YouTube connections, Gmail, alerts and settings are back.
      - If a YouTube channel or Gmail says "Reconnect required", press Reconnect once.

C1-5. Make the first backup on the new PC:
      Settings > Backups > Back up now, then Test restore. It should say "Restore test passed".
      Set your extra copy: Settings > Backups > Where backups are saved >
      Extra copy folder (for example E:\TubeForge backups) > Save folders.

Done. Skip PART C2.


---------------------------------------------------------------------------
PART C2 - Brand-new start (no old TubeForge)
---------------------------------------------------------------------------
Open http://127.0.0.1:8765, sign in with the owner account from step B4, then:

C2-1. Settings: turn on two-step sign-in (recommended).
C2-2. Channels > Add channel: follow the onboarding steps one by one
      (Google Cloud project WITHOUT billing, YouTube Data API, sign-in screen, client,
      connect, test upload to the TEST channel). The page explains every click.
C2-3. Cost & Usage > Providers: add your free Gemini key (from a project without billing).
C2-4. Notifications > Channels: set up Gmail e-mail alerts (Notifications > Channels > E-mail),
      then press Send test e-mail.
C2-5. Settings > Backups:
      - Back up now, then Test restore (should say "Restore test passed").
      - Where backups are saved > Extra copy folder: your external drive, e.g. E:\TubeForge backups.
      - Old backups: choose how many to keep (for example the newest 10).
      - Key file: type a passphrase twice > Download key file > move the file to a USB stick
        and write the passphrase on paper.


---------------------------------------------------------------------------
EVERY DAY / UPDATES
---------------------------------------------------------------------------
Start:   double-click the TubeForge icon on the desktop.
Update:  open PowerShell, then
           cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"
           powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 update
           powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 status
         then open http://127.0.0.1:8765 and press Ctrl+F5.
         (Every update makes a database backup first.)
Stop:    powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 stop


---------------------------------------------------------------------------
IF SOMETHING GOES WRONG
---------------------------------------------------------------------------
- "winget is not recognized": update "App Installer" from Microsoft Store.
- "uv / git / psql not found" after installing: close PowerShell and open a new one.
- The postgres password is not accepted: type it (do not paste). Caps Lock off.
- Page does not open: run  tubeforge.ps1 status  then  tubeforge.ps1 start.
- The page says "The TubeForge backend is not responding": the database is not answering
  (often after a restart). Run  tubeforge.ps1 repair-db  and click Yes when Windows asks.
  (start and update do this by themselves too.)
- Old pages still show after an update: press Ctrl+F5 in Edge.
- Restore test says TubeForge is not allowed to make its test database:
    tubeforge.ps1 allow-restore-test  (then type the postgres password).
- Forgot your TubeForge sign-in? Run  tubeforge.ps1 reset-password  and choose a new one.
- Anything else: run  tubeforge.ps1 doctor  and send the red FAIL lines.
