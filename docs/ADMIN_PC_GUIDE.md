TUBEFORGE - ADMIN PC GUIDE (C1) - for the owner only
====================================================

TubeForge copies this guide to D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides every time setup
or update runs on the Admin PC. Source: docs/ADMIN_PC_GUIDE.md in the TubeForge repository.
The guide for your team members' PCs is a separate file:
  "TubeForge - Team member PC guide (C2).txt"  (docs/TEAM_MEMBER_PC_GUIDE.md)

Everything here is free. Nothing asks for a credit card. Time: about 45-60 minutes.

WHAT AN ADMIN PC IS (owner decision 2026-12-27)
  - Only YOUR PC is an Admin PC: the Admin panel (users, licences, every channel and setting).
  - It opens ONLY with your Admin key: 19F3-BF81-300C-2FE0
    (Settings & Integrations > Users and roles shows it).
  - A new Admin PC is made only from YOUR backup: the move-out folder on a USB stick, your
    key file and its passphrase (on paper). A fresh Admin install by anyone else, or one
    without your backup, stays locked: "This is not the Admin PC".
  - Keep the USB stick and the paper safe: together they are your Admin PC.

THE TWO JOBS IN THIS GUIDE
  1. ON THE OLD PC: back everything up onto a USB stick (one command). Do it again after
     every big change, and at least once after the update that added PC licences, so the
     stick carries your Admin key.
  2. ON THE NEW (EMPTY) PC: the Admin PC installer (install-admin-pc.ps1) brings your Admin
     PC back. Team members use their own installer (install-team-pc.ps1, the C2 guide).

---------------------------------------------------------------------------
1. ON THE OLD PC: back everything up onto a USB stick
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
2. ON THE NEW (EMPTY) PC: the one-click installer
---------------------------------------------------------------------------
1. Press the Windows key, type PowerShell, press Enter (a normal window is fine).
2. Paste these one at a time and press Enter after each:

     cd $env:USERPROFILE\Downloads
     curl.exe -L -o install-admin-pc.ps1 https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/infra/windows/install-admin-pc.ps1
     powershell -ExecutionPolicy Bypass -File .\install-admin-pc.ps1

3. Answer its questions. It shows "==== STEP ..." before each part:
   - It installs only an ADMIN PC (the owner only) and asks for the folder on the USB stick
     that move-out filled (for example E:\TubeForge move).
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
     No account is made here; your account and Admin key come back in STEP C1.
     "Install your own-voice clone too? (y/N)": y if you narrate in your own voice.
   - STEP C1: type the key file's passphrase (from the paper), then YES.
     Your database, Admin key and media come back.
   - STEP B4-B5: the database is set to answer this PC only, and TubeForge starts.
4. At the end it says "TubeForge is installed and running" and opens http://127.0.0.1:8765.
   Sign in with your OLD e-mail and password, then do C1-4 and C1-5 below.
5. Restart the PC once (so the database answers this PC only).

If it stops with a red FAIL line, it says why. Fix that and run the same command again:
it skips what is done and continues where it stopped.
The parts below are the same steps by hand: use them only if the installer tells you to.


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
PART B - Install TubeForge for your backup (by hand)
---------------------------------------------------------------------------
B1. Download TubeForge into D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app
    Paste these one at a time:

      cd $env:USERPROFILE\Downloads
      curl.exe -L -o get-tubeforge.ps1 https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/infra/windows/get-tubeforge.ps1
      powershell -ExecutionPolicy Bypass -File .\get-tubeforge.ps1

B2. Go to TubeForge's folder and check the PC:

      cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"
      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 doctor

    Every line should be OK, WARN or INFO. A red FAIL line tells you what to install.

B3. Run setup so that it waits for your backup (10-30 minutes). In the same window:

      $env:TUBEFORGE_RESTORE_PENDING = '1'
      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 setup

    - It asks for the PostgreSQL "postgres" password from step A3.
    - No account is made: your account and your Admin key come back with the restore (PART C1).
    - "Install your own-voice clone too? (y/N)": y only if you narrate in your own voice.
    Without your backup an Admin PC setup stops with "this PC cannot become an Admin PC".

B4. Allow the restore test (needed for Settings > Backups > Test restore):

      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 allow-restore-test

    Then do PART C1.


---------------------------------------------------------------------------
PART C1 - Bring your TubeForge back from the USB stick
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

Done. Check: Settings & Integrations > Users and roles shows "Your Admin key: 19F3-BF81-300C-2FE0".


---------------------------------------------------------------------------
PART C2 - First steps on your Admin PC (reference)
---------------------------------------------------------------------------
The first steps you already did on your Admin PC, kept for reference:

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
PART D - Giving a team member a PC (what you do on the Admin PC)
---------------------------------------------------------------------------
The easy way: an invitation (it needs no PC code typed).
D-1. Settings & Integrations > Invitations (team member PCs): their name, their Gmail, their
     role (Editor, Author or Subscriber/Worker), when their licence ends, and their channels.
     Press "Make the invitation" (TubeForge asks for your password).
D-2. You see the invitation code (TFI-...) and the e-mail exactly as it will be sent. Press
     "Send from my Gmail" to send it (it is sent only when you press it), or "Copy the e-mail"
     and send it yourself. Sending needs a Gmail connected in Notification Center > Channels >
     E-mail. The code works for 7 days, once.
D-3. They install with install-team-pc.ps1 (the e-mail has the steps), type the code on their
     PC and send you back their REPLY CODE (it starts with TFR1.).
D-4. Invitations > Paste a reply code: paste it and press "Make their licence". TubeForge makes
     the licence for THEIR PC. Press "Send the licence by e-mail" (or copy / download the
     .tflicence file and send it). They paste it, choose their password and sign in.

The by-hand way (no e-mail): Users and roles > Add a person, send them the team member guide
("TubeForge - Team member PC guide (C2).txt" in your Guides folder); they send you THEIR PC'S
CODE; Users and roles > the person > PC licences: paste it, choose an end date, press
"Make the licence", and send them the licence.

D-5. Every licence is saved: "Show key" shows it again at any time, and "Send by e-mail" sends
     it again. "Revoke" stops it. A new licence for the same person replaces the old one
     (one person, one PC).
     Your own AI keys are never shared: each person adds their own free keys.


---------------------------------------------------------------------------
PART D2 - The Team hub: licences and check-ins by themselves (Tailscale, free)
---------------------------------------------------------------------------
With the Team hub on, a team member's PC sends its reply to you by itself, fetches its
licence by itself after your press, and checks in every few hours. A licence you revoke
then locks their PC at its next check-in, and a PC that cannot reach you for 7 days locks
until it can. Only counts travel (version, channels, projects, uploads); never videos,
scripts, passwords or keys. Nothing is opened to the internet: only your own private
Tailscale network.

Every step in one place: "TubeForge - Tailscale and Team hub setup guide.txt"
in your Guides folder.

Once, on this Admin PC:
D2-1. Make a free Tailscale account at tailscale.com (the free Personal plan; never a paid
      plan). Sign in with your Gmail.
D2-2. In PowerShell:
        cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"
        powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 install-tailscale
      Type Y. Then open Tailscale (Start menu) and sign in.
D2-3. powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 hub-firewall
      Windows asks to allow it: click Yes. It opens port 8766 to Tailscale only.
D2-4. Open http://127.0.0.1:8765 > Settings & Integrations > Team hub (Tailscale). It shows
      "Tailscale is running here: 100.x.y.z". Press "Turn the hub on" (your password).
D2-5. powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 start
      status then shows "[OK  ] hub  running". (Opening http://100.x.y.z:8766 in a browser
      shows {"detail":"Not Found"}: that is normal; the hub has no page, only TubeForge talks to it.)

For each team member:
D2-6. In Tailscale (the admin console in your browser), share your network with them
      ("Invite users"), so their PC can reach yours.
D2-7. Send the invitation as in PART D. With the hub on, the e-mail carries your hub address.
D2-8. When their PC answers, the invitation shows "Waiting for you" (and you get a
      notification). Press "Make their licence". Their PC fetches it within 10 minutes.
D2-9. Users and roles > the person > PC licences shows "Last check-in", their version and
      their counts. "Revoke" locks their PC at its next check-in.

The hub is off until you turn it on, and the dashboard itself stays on this PC only.


---------------------------------------------------------------------------
PART D3 - Team members' channels and earnings (client portals)
---------------------------------------------------------------------------
Team members make their channels in their OWN Google account. You become an Owner of each
one, approve it here, and only then can it upload from their PC. Earnings are read here,
on your PC, with your own sign-in.

Once:
D3-1. Google Cloud console > your TubeForge project > OAuth consent screen > Test users:
      add each member's Gmail (up to 100). Their YouTube sign-in works only after this.

For each channel a member makes:
D3-2. The member invites YOUR Google account in YouTube > Settings > Permissions, role Owner.
      Accept the invitation from your Gmail.
D3-3. The member presses "Send for approval" (their Settings > Client portal). You get a
      notification, and it shows in Settings & Integrations > Channels from team members.
D3-4. On THIS PC: Channels > Add channel, sign in with YOUR Google account and pick that
      channel in Google's list. The row then shows "Connected on this PC".
D3-5. In YouTube > Settings > Permissions, check that you are an Owner (not only a Manager).
      Tick "I am an Owner of this channel" and press Approve. Their PC learns it within 6
      hours (or at once when they press Check now).
D3-6. Earnings: on the approved channel press "Read earnings" and allow it in Google's page
      (read only). Earnings exist only for channels in the YouTube Partner Program.
D3-7. Users and roles > the person > Client portal shows their channels, views, watch time,
      subscribers, estimated earnings (last day, this month, so far), their total, their PC
      and the videos they made, approved and published.
D3-8. "Remove" stops the channel uploading at their next check-in. To take away their
      access in YouTube itself, use YouTube > Settings > Permissions.


---------------------------------------------------------------------------
PART D4 - A team member gets a new PC, or leaves
---------------------------------------------------------------------------
New or repaired PC (one person, one PC):
D4-1. They install TubeForge on the new PC (install-team-pc.ps1).
D4-2. Send them a new invitation (PART D), or make a licence from THEIR new PC'S CODE.
      The new licence replaces the old one: the old PC locks at its next check-in.
D4-3. Their channels stay approved; they connect them again on the new PC.

They leave the team:
D4-4. Users and roles > the person > PC licences: "Revoke". Their PC locks at its next
      check-in (with the Team hub) or when the licence ends (without it).
D4-5. Settings & Integrations > Channels from team members: "Remove" each of their
      channels. Removed channels cannot upload from any team PC.
D4-6. Tailscale admin console: remove them from your network.
D4-7. The channels belong to THEIR Google account. If you agreed otherwise, settle it in
      YouTube > Settings > Permissions; TubeForge never changes YouTube permissions.


---------------------------------------------------------------------------
PART E - A new, separate Admin PC (white label or your second business)
---------------------------------------------------------------------------
Only YOUR PC makes Admin licences (owner decision D-18). A new Admin PC is empty and separate:
its own channels, team, backups and free AI keys. You see nothing of it, and it sees nothing
of yours.
E-1. Send the new Admin the new Admin PC guide ("TubeForge - New Admin PC guide (C3).txt" in
     your Guides folder). They install with install-new-admin-pc.ps1 and send you THEIR PC'S
     CODE, their name and their Gmail. For your own second business, do this yourself on the
     other PC with another Gmail.
E-2. Settings & Integrations > Admin licences (new Admin PCs): their name, their Gmail, their
     PC's code, an end date (30 days to 2 years) and, if you like, their name for TubeForge.
     Press "Make the Admin licence" (TubeForge asks for your password).
E-3. Copy it or download the .tfadmin file and send it to them (chat or USB stick).
E-4. "Show licence" shows it again at any time. "Revoke" stops it. To renew, make a new one
     before the end date (a new one for the same Gmail replaces the old one).
E-5. Payment for a white-label licence (if any) happens outside TubeForge.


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
- "This is not the Admin PC": this copy does not hold the owner's Admin key. The owner moves the
  Admin PC with PART C1 (backup folder + USB key file); a new user installs a TEAM MEMBER PC (the C2 guide);
  a new, separate Admin pastes the Admin licence you made (PART E, the C3 guide).
- A member's channel says "Not connected on this PC": do D3-4 first, then approve.
- An invitation never shows "Waiting for you": check D2-4 and D2-5 (status shows the hub),
  that you shared Tailscale with them (D2-6), and that Tailscale is on at both ends.
  Without the hub, ask for their reply code and paste it (PART D, D-4).
- A member's PC locked after 7 days: their PC could not reach yours. Start TubeForge here,
  keep Tailscale on, and ask them to press "Check now".
- Anything else: run  tubeforge.ps1 doctor  and send the red FAIL lines.
