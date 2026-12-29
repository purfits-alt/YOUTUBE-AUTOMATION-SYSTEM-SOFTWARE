TUBEFORGE - TEAM MEMBER PC GUIDE (C2) - for Editors, Authors and Subscribers/Workers
==================================================================================

Source: docs/TEAM_MEMBER_PC_GUIDE.md in the TubeForge repository. TubeForge copies it to
D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides every time setup or update runs.

Everything here is free. Nothing asks for a credit card. Time: about 45-60 minutes.

WHAT A TEAM MEMBER PC IS
  - Your own TubeForge on your own PC, with the role your Admin gives you: Editor, Author or
    Subscriber/Worker. There is no Admin panel on it.
  - It opens only with the licence your Admin makes for YOUR Gmail, YOUR role and THIS PC.
    A licence for another PC, or a copy of TubeForge without a licence, stays locked.
  - You use your OWN free AI keys, made with your own Gmail. The Admin's keys are never shared.

STEP 1. Your Admin invites you: you get an e-mail with an INVITATION CODE (TFI-...), valid
        7 days. (No e-mail? Ask your Admin to add you; then use STEP 3B below.)
        Use only the team member installer below (install-team-pc.ps1).

---------------------------------------------------------------------------
STEP 2. Install TubeForge with the one-click installer
---------------------------------------------------------------------------
1. Press the Windows key, type PowerShell, press Enter (a normal window is fine).
2. Paste these one at a time and press Enter after each:

     cd $env:USERPROFILE\Downloads
     curl.exe -L -o install-team-pc.ps1 https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/infra/windows/install-team-pc.ps1
     powershell -ExecutionPolicy Bypass -File .\install-team-pc.ps1

3. Answer its questions. It shows "==== STEP ..." before each part:
   - It installs only a TEAM MEMBER PC (no Admin panel).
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
STEP 3. Send your reply to your Admin
---------------------------------------------------------------------------
Open http://127.0.0.1:8765. It says "Open this PC with your licence".

If the invitation e-mail gives a HUB ADDRESS (like 100.101.102.103:8766), the easy way:
1. In PowerShell (in the infra\windows folder):
     powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 install-tailscale
   Type Y. Open Tailscale (Start menu) and sign in with the Tailscale invitation your Admin
   sent you. It is free.
2. On the TubeForge page, type the invitation code and the hub address, and press
   "Send my reply". It says "Your reply reached your Admin".
3. Your Admin presses "Make their licence". This PC fetches it by itself within 10 minutes
   (or press "Check now"). It says "Your licence arrived" and fills it in: go to STEP 4.

Without a hub address (or if Tailscale is not possible):
1. Under "I have an invitation code", type the code from the invitation e-mail
   (like TFI-ABCD-EFGH-JKMN-PQRS) and press "Make my reply code".
2. Press "Copy the reply code" and send it to your Admin (reply to the invitation e-mail,
   or by message). It starts with TFR1.
3. Your Admin sends you your licence (an e-mail, a text or a .tflicence file).

STEP 3B (no invitation code): the page also shows THIS PC'S CODE (like
ABCDE-FGHIJ-KLMNO-PQRST). Press "Copy the code" and send it to your Admin instead.
(In PowerShell also:  powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 pc-code)


---------------------------------------------------------------------------
STEP 4. Open this PC with your licence
---------------------------------------------------------------------------
1. Paste the licence into "Paste the licence" (or choose the .tflicence file).
2. Choose your password (at least 12 characters) and type it again.
3. Press "Open this PC", then sign in with your Gmail and that password.
4. Check: the licence shows the Admin key your Admin told you (for example 19F3-BF81-300C-2FE0).


---------------------------------------------------------------------------
STEP 5. Add your OWN free AI keys
---------------------------------------------------------------------------
1. With your own Gmail, make a free key on the provider's site (for example Google AI Studio
   or Groq). Never use a paid plan and never turn on billing.
2. In TubeForge: AI Agent Control Center > Providers: paste your key and save it.

---------------------------------------------------------------------------
STEP 6. (Licences from a Team hub) keep Tailscale on
---------------------------------------------------------------------------
A licence made with your Admin's Team hub checks in by itself every few hours. Keep
Tailscale on and signed in. If this PC cannot reach your Admin's PC for 7 days, it locks
until it can: turn Tailscale on, make sure your Admin's TubeForge is running, then press
"Check now" on the TubeForge page. If your Admin revokes your licence, this PC locks at its
next check-in; your work stays on it. Only counts are sent (version, channels, projects,
uploads), never your videos, scripts, passwords or keys.

---------------------------------------------------------------------------
STEP 7. Your channels: make them, add your Admin as Owner, send for approval
---------------------------------------------------------------------------
A channel uploads from this PC only after your Admin approves it.
1. Ask your Admin to add your Gmail as a test user of their Google project (once).
2. In YouTube, with your own Gmail, make the channel as a Brand Account channel.
3. In YouTube > Settings > Permissions > Invite: your Admin's Gmail, role Owner. You stay
   the primary owner.
4. In TubeForge: Channels > Add channel, and connect it with your own Gmail.
5. Settings > Client portal: press "Send for approval" next to the channel.
6. When your Admin approves it, the channel shows "Approved" (within 6 hours, or press
   Check now). Until then you can prepare videos, but nothing uploads.
Only counts about your work are sent (videos made, approved, published), never videos,
scripts, passwords or keys.

---------------------------------------------------------------------------
STEP 8. A new PC, or leaving the team
---------------------------------------------------------------------------
A licence works on ONE PC only. For a new or repaired PC:
1. Install TubeForge on the new PC (STEP 2).
2. Ask your Admin for a new invitation (STEP 3), or send THIS PC'S CODE (STEP 3B).
3. Open the new PC with the new licence (STEP 4). The new licence replaces the old one:
   the old PC locks at its next check-in.
4. Add your own free AI keys again (STEP 5) and connect your channels again (STEP 7,
   points 4 and 5). Videos and scripts on the old PC stay on the old PC.

Leaving the team: your Admin revokes your licence and removes your channels; this PC
locks at its next check-in. Your channels stay in YOUR Google account. In YouTube >
Settings > Permissions you can remove your Admin's access yourself.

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
- "This PC has no licence yet": do STEP 3 and STEP 4.
- "has not reached your Admin's PC for 7 days": turn Tailscale on and sign in, ask your Admin
  to start TubeForge, then press "Check now" (STEP 6).
- "is not an address inside your Tailscale network": Tailscale is off or signed out here.
- "Check the invitation code": type it again (letters O and 0, I and 1 count the same).
  Codes work for 7 days, once: an ended code needs a new invitation from your Admin.
- "This licence is for another PC": the licence was made for a different PC code. Send THIS
  PC'S CODE to your Admin again; they make a new licence.
- "This licence has ended" or it was revoked: ask your Admin for a new licence.
- "Your Admin has not approved this channel yet": do STEP 7 point 5, then wait for your
  Admin's approval (or press "Check now" after they tell you).
- The channel shows "Rejected" or "Removed": ask your Admin why. Check that your Admin's
  Gmail is an Owner (not a Manager) in YouTube > Settings > Permissions, then send it again.
- "This PC is not linked to your Admin's hub": your licence was not made through the Team
  hub. Ask your Admin for the hub address and a new invitation (STEP 3, the easy way).
- Forgot your TubeForge password?  tubeforge.ps1 reset-password  and choose a new one.
- "winget is not recognized": update "App Installer" from Microsoft Store.
- "uv / git / psql not found" after installing: close PowerShell and open a new one.
- The page says "The TubeForge backend is not responding": run  tubeforge.ps1 repair-db
  and click Yes when Windows asks.
- Old pages still show after an update: press Ctrl+F5 in Edge.
- Anything else: run  tubeforge.ps1 doctor  and send the red FAIL lines to your Admin.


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
PART B - Install TubeForge as a team member PC (by hand)
---------------------------------------------------------------------------
B1. Download TubeForge into D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app
    Paste these one at a time:

      cd $env:USERPROFILE\Downloads
      curl.exe -L -o get-tubeforge.ps1 https://raw.githubusercontent.com/purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE/main/infra/windows/get-tubeforge.ps1
      powershell -ExecutionPolicy Bypass -File .\get-tubeforge.ps1

B2. Go to TubeForge's folder and check the PC:

      cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"
      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 doctor

B3. Run setup as a team member PC (10-30 minutes):

      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 setup -Edition team

    It asks for the PostgreSQL "postgres" password from step A3 and prints THIS PC'S CODE.

B4. Start TubeForge:

      powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 start

    Then do STEP 3 above.
