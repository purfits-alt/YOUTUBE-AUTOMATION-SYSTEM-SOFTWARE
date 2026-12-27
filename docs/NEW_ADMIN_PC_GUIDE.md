TUBEFORGE - NEW ADMIN PC GUIDE (C3) - a separate Admin: white label or a second business
=========================================================================================

Source: docs/NEW_ADMIN_PC_GUIDE.md in the TubeForge repository. TubeForge copies it to
D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides on every Admin PC, every time setup or update runs.

Everything here is free. Nothing asks for a credit card. Time: about 45-60 minutes.

WHAT A NEW ADMIN PC IS (owner decision D-18)
  - A separate, full TubeForge with its own Admin, channels, team, backups and free AI keys:
    a white-label customer, or the owner's own second business with new channels.
  - It is EMPTY: nothing of the owner's PC (C1) comes with it, and the owner sees nothing of it.
  - It opens only with the ADMIN LICENCE the owner makes on their Admin PC for YOUR Gmail and
    THIS PC. Every Admin licence has an end date; the owner makes a new one to renew it.
  - Only the owner makes Admin licences. A new Admin PC cannot make them for anyone else.
  - Its own name and logo (Settings > Name and logo) are shown instead of "TubeForge", on it
    and on its team member PCs.

STEP 1. Tell the owner your name, your Gmail and (if you like) your name for TubeForge.
        Use only the new Admin PC installer below (install-new-admin-pc.ps1).

---------------------------------------------------------------------------
STEP 2. Install TubeForge with the one-click installer
---------------------------------------------------------------------------
1. Press the Windows key, type PowerShell, press Enter (a normal window is fine).
2. Paste these one at a time and press Enter after each:

     cd $env:USERPROFILE\Downloads
     curl.exe -L -o install-new-admin-pc.ps1 https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/infra/windows/install-new-admin-pc.ps1
     powershell -ExecutionPolicy Bypass -File .\install-new-admin-pc.ps1

3. Answer its questions. It shows "==== STEP ..." before each part:
   - It installs only a NEW ADMIN PC (locked until the Admin licence is pasted in).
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
     No account is made here; you choose your password in STEP 4.
     "Install your own-voice clone too? (y/N)": press N.
   - STEP B4-B5: the database is set to answer this PC only, and TubeForge starts.
4. At the end it says "TubeForge is installed and running" and opens http://127.0.0.1:8765.
5. Restart the PC once (so the database answers this PC only).

If it stops with a red FAIL line, it says why. Fix that and run the same command again.
By hand instead (only if the installer tells you to): PART A and PART B at the end.



---------------------------------------------------------------------------
STEP 3. Send THIS PC'S CODE to the owner
---------------------------------------------------------------------------
Open http://127.0.0.1:8765. It says "This is not the Admin PC" and shows THIS PC'S CODE
(like ABCDE-FGHIJ-KLMNO-PQRST). Press "Copy the code" and send it to the owner.
(In PowerShell also:  powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 pc-code)
The owner makes your Admin licence (Settings > Admin licences on their PC) and sends it to you
(text or a .tfadmin file).


---------------------------------------------------------------------------
STEP 4. Open this PC with your Admin licence
---------------------------------------------------------------------------
1. Paste it into "Paste the Admin licence" (or choose the .tfadmin file).
2. Choose your password (at least 12 characters) and type it again.
3. Press "Open this Admin PC", then sign in with your Gmail and that password.
4. Check: Settings > Admin licences says the PC opens with the owner's Admin licence, signed by
   the owner's Admin key (the owner tells you theirs, for example 19F3-BF81-300C-2FE0), and
   shows when it ends.


---------------------------------------------------------------------------
STEP 5. First steps on your Admin PC
---------------------------------------------------------------------------
1. Settings: turn on two-step sign-in.
2. Settings > Name and logo: your name (and a PNG/JPEG/WebP logo up to 48 KB).
3. Channels > Add channel: connect YOUR OWN YouTube channels with your own Gmail.
4. AI Agent Control Center > Providers: your OWN free AI keys (for example Google AI Studio or
   Groq), made with your own Gmail. Never a paid plan; never turn on billing.
5. Settings > Backups: choose the backup folders and press "Back up now".
6. Your own team: Settings > Users and roles. Your team members install with
   install-team-pc.ps1 (the team member guide, C2) and open their PCs with licences YOU make.


---------------------------------------------------------------------------
RENEWING, AND MOVING THIS ADMIN PC TO ANOTHER PC
---------------------------------------------------------------------------
- Before the end date: send THIS PC'S CODE to the owner again. Paste the new Admin licence in
  the dashboard when it asks (your account, password and everything on the PC stay).
- A new PC: on this PC run  tubeforge.ps1 move-out -Out "E:\TubeForge move"  (USB stick, key
  file, passphrase on paper). On the new PC run install-admin-pc.ps1 and bring the backup back.
  The new PC has a NEW code: send it to the owner and paste the new Admin licence there.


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
- "This is not the Admin PC": do STEP 3 and STEP 4.
- "This Admin licence is for another PC": it was made for a different PC code. Send THIS
  PC'S CODE to the owner again; they make a new one.
- "This Admin licence has ended": ask the owner for a new one and paste it.
- "This Admin licence was not made on the owner's Admin PC": only the owner's licences work.
- "winget is not recognized": update "App Installer" from Microsoft Store.
- "uv / git / psql not found" after installing: close PowerShell and open a new one.
- The page says "The TubeForge backend is not responding": run  tubeforge.ps1 repair-db
  and click Yes when Windows asks.
- Old pages still show after an update: press Ctrl+F5 in Edge.
- Anything else: run  tubeforge.ps1 doctor  and send the red FAIL lines to the owner.


---------------------------------------------------------------------------
PART A - Install the free programs TubeForge needs (by hand)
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
PART B - Install TubeForge as a new Admin PC (by hand)
---------------------------------------------------------------------------
B1. Download TubeForge into D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app
    Paste these one at a time:

      cd $env:USERPROFILE\Downloads
      curl.exe -L -o get-tubeforge.ps1 https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/infra/windows/get-tubeforge.ps1
      powershell -ExecutionPolicy Bypass -File .\get-tubeforge.ps1

B2. Go to TubeForge's folder and check the PC:

      cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"
      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 doctor

B3. Run setup as a new Admin PC (10-30 minutes):

      $env:TUBEFORGE_NEW_ADMIN = '1'
      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 setup

    It asks for the PostgreSQL "postgres" password from step A3. It makes no account: your
    Admin account is made when you paste the Admin licence (STEP 4).

B4. Start TubeForge:

      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 start
