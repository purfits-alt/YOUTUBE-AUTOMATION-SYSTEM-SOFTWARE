TUBEFORGE - NEW PC SETUP GUIDE (step by step)
=============================================

TubeForge copies this guide to D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides every time
setup or update runs, so the copy on your PC is always the newest one.
Source: docs/NEW_PC_SETUP_GUIDE.md in the TubeForge repository.

Everything here is free. Nothing asks for a credit card.
Time: about 45-60 minutes (most of it is downloads).

There are two ways to use this guide:
  PART A + PART B + PART C1  = moving to a new PC and bringing your old TubeForge back
  PART A + PART B + PART C2  = a brand-new TubeForge with nothing from before


---------------------------------------------------------------------------
BEFORE YOU START: what to bring from the OLD PC (only for moving, PART C1)
---------------------------------------------------------------------------
Copy these to a USB stick or external drive while the old PC still works:

  1. A recent backup: a file named db-....dump
     - It is in D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\data\backups
       (or in your extra-copy folder, for example E:\TubeForge backups).
     - Make a fresh one first: Settings > Backups > Back up now,
       then Test restore. Use one that says "Restore test passed".
  2. Your key file: tubeforge-key-....tfkey
     - Settings > Backups > Key file > type a passphrase twice > Download key file.
  3. The key file's PASSPHRASE (written on paper, not stored on the PC).
  4. Your videos and pictures: the whole folder
     D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\data\media
     (backups do not include this folder).

Without the key file AND its passphrase, a backup cannot be opened on another PC.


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
- Old pages still show after an update: press Ctrl+F5 in Edge.
- Restore test says TubeForge is not allowed to make its test database:
    tubeforge.ps1 allow-restore-test  (then type the postgres password).
- Forgot your TubeForge sign-in? Run  tubeforge.ps1 reset-password  and choose a new one.
- Anything else: run  tubeforge.ps1 doctor  and send the red FAIL lines.
