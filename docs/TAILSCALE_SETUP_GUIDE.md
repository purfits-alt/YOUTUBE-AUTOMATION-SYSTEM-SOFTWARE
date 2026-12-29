TUBEFORGE - TAILSCALE AND TEAM HUB SETUP GUIDE
==============================================

Source: docs/TAILSCALE_SETUP_GUIDE.md in the TubeForge repository. TubeForge copies it to
D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides every time setup or update runs.

What it is for: Tailscale joins your Admin PC and your team member PCs in a private network
of your own. Over it, team PCs send their replies, fetch their licences and check in by
themselves. Nothing is opened to the internet, and only counts travel (version, channels,
projects, uploads), never videos, scripts, passwords or keys.

Everything here is free (Tailscale's Personal plan). Never choose a paid plan.

PART 1 is for the ADMIN PC (yours). PART 2 is for each TEAM MEMBER PC.


===========================================================================
PART 1 - THE ADMIN PC
===========================================================================

---------------------------------------------------------------------------
1A. Your free Tailscale account (once)
---------------------------------------------------------------------------
1. In Edge open https://login.tailscale.com/start and sign up with your own Gmail.
2. Choose the free Personal plan. It asks for no card.

---------------------------------------------------------------------------
1B. Sign this PC in to Tailscale (once)
---------------------------------------------------------------------------
1. Open PowerShell (Windows key, type PowerShell, Enter).
2. Paste, then press Enter:
     cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"
3. Paste, then press Enter:
     powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 install-tailscale
   It asks "Install Tailscale (free, about 30 MB) with winget now? [Y/N]": type Y.
   If Windows asks "Do you want to allow this app to make changes?": click Yes.
4. Open Tailscale from the Start menu. Its icon appears next to the clock. Click it, choose
   "Log in" and sign in with the same Gmail as your Tailscale account.
5. Click the Tailscale icon again: it says "Connected" and shows this PC's address, which
   starts with 100. (for example 100.101.102.103).

---------------------------------------------------------------------------
1C. Keep this PC's address from ending (recommended, once)
---------------------------------------------------------------------------
By default Tailscale asks each PC to sign in again after a while (about 180 days). If the
Admin PC is signed out, team PCs cannot reach it.
1. In Edge open https://login.tailscale.com/admin/machines and sign in.
2. Find this PC in the list, click the "..." at the right end of its row and choose
   "Disable key expiry".

---------------------------------------------------------------------------
1D. Open the hub door, for Tailscale only (once)
---------------------------------------------------------------------------
1. In PowerShell (still in the infra\windows folder):
     powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 hub-firewall
2. Windows asks to allow it: click Yes.
   It says "OK  port 8766 open to Tailscale only". The dashboard (port 8765) stays closed
   to everyone else.

---------------------------------------------------------------------------
1E. Turn the Team hub on in TubeForge (once)
---------------------------------------------------------------------------
1. Open http://127.0.0.1:8765 and sign in.
2. Settings & Integrations > the card "Team hub (Tailscale)". It shows
   "Tailscale is running here: 100.x.y.z".
3. Press "Turn the hub on" and type your TubeForge password when asked.
4. In PowerShell:
     powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 start
     powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 status
   Check: status shows "[OK  ] hub  running (pid ...)".
   (Opening http://100.x.y.z:8766 in a browser shows {"detail":"Not Found"}. That is normal:
   the hub has no page; only TubeForge on the team PCs talks to it.)
   Your Admin side is now working. From now on "start" (and the desktop icon) starts the
   hub too.

---------------------------------------------------------------------------
1F. For each team member
---------------------------------------------------------------------------
1. In Edge open https://login.tailscale.com/admin/users and press "Invite users". Type their
   Gmail. They accept it from their Gmail.
   The free plan allows only a few users. If Tailscale refuses another one, stop and ask;
   never choose a paid plan.
2. In TubeForge: Settings & Integrations > Invitations. Their name, their Gmail, their role,
   the licence end and their channels; press "Make the invitation", then "Send from my
   Gmail". With the hub on, the e-mail carries your hub address (100.x.y.z:8766).
3. They do PART 2 below on their PC.
4. When their PC answers, the invitation shows "Waiting for you" (you also get a
   notification). Press "Make their licence". Their PC fetches it within 10 minutes.
5. Users and roles > the person > PC licences shows "Last check-in". "Revoke" locks their
   PC at its next check-in.

Keep the Admin PC on with TubeForge running when team PCs need to reach it. A team PC that
cannot reach it for 7 days locks until it can.


===========================================================================
PART 2 - A TEAM MEMBER PC
===========================================================================
First install TubeForge as a team member PC (the team member guide, STEP 2).

1. Accept the Tailscale invitation e-mail from your Admin (sign in with your Gmail; free).
2. Open PowerShell and paste, one at a time:
     cd "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app\infra\windows"
     powershell -ExecutionPolicy Bypass -File .\tubeforge.ps1 install-tailscale
   Type Y. Click Yes if Windows asks.
3. Open Tailscale from the Start menu, choose "Log in" and sign in with your Gmail (the one
   your Admin invited). The icon shows "Connected".
4. Open http://127.0.0.1:8765. Type the invitation code and the hub address from the
   invitation e-mail and press "Send my reply". It says "Your reply reached your Admin".
5. When your Admin has pressed "Make their licence", the page says "Your licence arrived"
   (within 10 minutes, or press "Check now"). Choose your password and press "Open this PC".
Keep Tailscale on and signed in: the PC checks in by itself every few hours.


===========================================================================
IF SOMETHING GOES WRONG
===========================================================================
- No "Tailscale is running here" line (1E step 2): Tailscale is signed out. Do 1B step 4
  again, then refresh the page.
- status shows no "hub  running" line (1E step 4): press "Turn the hub on" again, then run
  start. The hub stops by itself when it is off in Settings or Tailscale is signed out.
- "hub-firewall" says FAIL: answer Windows' question with Yes, and make sure Tailscale is
  installed (1B) first.
- The invitation never shows "Waiting for you": check that Tailscale says "Connected" on
  both PCs, that the member accepted your Tailscale invitation (1F step 1), and that the
  Admin PC is on with TubeForge running. Without the hub, the member can still press
  "Make my reply code" and send you the code (team member guide, STEP 3).
- "is not an address inside your Tailscale network": Tailscale is off or signed out on that
  PC, or the hub address was typed wrong (it starts with 100.).
- A team PC says it has not reached your Admin's PC for 7 days: start TubeForge on the Admin
  PC, keep Tailscale on at both ends, then press "Check now" on the team PC.
