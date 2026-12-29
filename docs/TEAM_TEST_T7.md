TUBEFORGE - TEAM TEST (T7) - your full try on two PCs and the test channel
==========================================================================

Source: docs/TEAM_TEST_T7.md in the TubeForge repository. TubeForge copies it to
D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides on the Admin PC every time setup or update runs.

What this proves: a second PC, invited as an Author, makes a video on your TEST channel; you
approve it as Admin; then you revoke the person and their PC locks. The same journey runs as an
automatic test (tests/integration/test_team_journey.py); this is the real one.

Everything here is free. Use your TEST channel only. Time: about 2-3 hours, mostly waiting.

You need:
  - Your Admin PC (this PC), updated and running.
  - A second Windows PC (a laptop is fine): 8 GB RAM, 60 GB free on D:.
  - A second Gmail for the "team member" (it can be another Gmail of your own).
  - Your test channel. For this try, the second Gmail makes a new test channel of its own in
    STEP 4, as a real team member would.

Tick each box as you go. If a step fails, write down the red message and send it to me.


---------------------------------------------------------------------------
STEP 1. Tailscale on both PCs (free)                                 [ ]
---------------------------------------------------------------------------
1. On this Admin PC: make a free Tailscale account at https://login.tailscale.com/start
   (Personal plan, free; sign in with your own Gmail; never choose a paid plan).
2. Admin guide PART D2, steps D2-2 to D2-5: install-tailscale, hub-firewall, turn the hub on
   in Settings & Integrations > Team hub (Tailscale), then tubeforge.ps1 start.
   Check: tubeforge.ps1 status shows "[OK  ] hub  running". (A browser on http://100.x.y.z:8766
   shows {"detail":"Not Found"}: normal, the hub has no page.)
3. Tailscale admin console: "Invite users" with the second Gmail (D2-6).


---------------------------------------------------------------------------
STEP 2. Invite the second Gmail as an Author                         [ ]
---------------------------------------------------------------------------
1. Google Cloud console > your TubeForge project > OAuth consent screen > Test users: add the
   second Gmail (Admin guide D3-1).
2. Settings & Integrations > Invitations: their name, the second Gmail, role AUTHOR, licence
   90 days. Press "Make the invitation", then "Send from my Gmail" (Admin guide PART D).
   Check: the e-mail shows your hub address (100.x.y.z:8766).


---------------------------------------------------------------------------
STEP 3. Install the second PC as a team member PC                    [ ]
---------------------------------------------------------------------------
On the SECOND PC, follow the team member guide (C2), STEP 2 to STEP 4:
1. install-team-pc.ps1, then restart the PC once.
2. install-tailscale, sign in with the second Gmail (accept your Tailscale invitation).
3. On http://127.0.0.1:8765 type the invitation code and the hub address, press "Send my reply".
4. On the Admin PC: the invitation shows "Waiting for you". Press "Make their licence".
5. Back on the second PC: "Your licence arrived". Choose a password, press "Open this PC",
   sign in with the second Gmail.
Check on the second PC: there is no Users and roles, no Audit log, no Admin licences.
Check on the Admin PC: Users and roles > the person > PC licences shows "Last check-in".


---------------------------------------------------------------------------
STEP 4. The member's channel: Owner, send, approve                   [ ]
---------------------------------------------------------------------------
1. Second PC: add its own free AI key (team member guide STEP 5).
2. With the second Gmail, make a new channel in YouTube as a Brand Account channel and invite
   YOUR Gmail as Owner (YouTube > Settings > Permissions). Accept it from your Gmail.
3. Second PC: Channels > Add channel, connect it with the second Gmail, then Settings >
   Client portal > "Send for approval".
4. Admin PC: Channels > Add channel, sign in with YOUR Gmail and pick that channel. Then
   Settings & Integrations > Channels from team members: tick "I am an Owner" and press Approve.
5. Second PC: Settings > Client portal > "Check now". Check: "Approved: uploads are allowed."


---------------------------------------------------------------------------
STEP 5. Make one short video on the second PC                        [ ]
---------------------------------------------------------------------------
On the second PC, follow docs/TEST_CHANNEL_RUN.md (the same steps as your own test run) with a
SHORT format, up to the private, scheduled upload. Privacy stays PRIVATE.
Check in YouTube Studio (second Gmail): the video is there, Private, scheduled.
Check on the Admin PC: Users and roles > the person > Client portal shows videos
made / approved / published.


---------------------------------------------------------------------------
STEP 6. Revoke and see the PC lock                                   [ ]
---------------------------------------------------------------------------
1. Admin PC: Users and roles > the person > PC licences > "Revoke".
2. Second PC: press "Check now" (or wait up to 6 hours).
   Check: the second PC shows its lock screen ("revoked"). The video stays on it.
3. (Optional) Copy the second PC's app folder to a third PC: it does not open there.
4. Clean up: Channels from team members > "Remove" their channel; in YouTube Studio delete the
   test video by hand if you like (TubeForge never deletes YouTube videos).


---------------------------------------------------------------------------
WHEN EVERY BOX IS TICKED
---------------------------------------------------------------------------
Tell me "T7 passed". I then mark Phase 15T done in the build tracker.
