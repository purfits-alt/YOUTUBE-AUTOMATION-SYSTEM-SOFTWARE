# ADR-0055: Team edition: roles, worker PCs bound by licence, Tailscale link, owner-owned channels

**Status:** Accepted (owner chose the recommended options 2026-12-26; build after Phase 15) · **Date:** 2026-12-26 · **Deciders:** Owner

## Context
- The owner wants to hire people (for example managing directors) and install TubeForge on their PCs as Editor, Author or Subscriber/Worker.
- Workers create and run channels with the existing features. The owner's admin panel manages users, onboards them by e-mail with a chosen role, and shows their channels and earnings.
- A worker's copy must have no admin panel and must not be movable to another PC without the admin.
- This supersedes PRD NG-8 ("no multi-user team UI") and extends ADR-0013 (single owner).
- Full plan: `docs/TEAM_ROLES_PLAN.md`.

## Options considered
1. **Link between PCs:**
   - **Tailscale (chosen):** private network, devices signed in with the owner's account, free Personal plan;
   - Cloudflare Tunnel (would change ADR-0028);
   - offline report files (not live; revocation only on site).
2. **Channel ownership:**
   - **owner owns every channel as a Brand Account, workers are Managers (chosen);**
   - workers own their channels (earnings unverifiable, channels can't be taken back).
3. **Roles:** **the table in TEAM_ROLES_PLAN §2 (chosen):**
   - an Editor approves and publishes on their channels;
   - an Author sends videos for approval;
   - a Subscriber/Worker produces only on the channels given to them.
4. **Timing:** **after Phase 15 (chosen)**, as its own phase (roadmap "Phase 15T").

## Decision
- **One Admin:** only the owner's PC.
  - It holds an Admin signing key (Ed25519) in Windows Credential Manager, included in the owner's backups and key file. It never goes to a worker PC.
  - The admin panel, invitations, licences and earnings across users exist only there.
- **Team edition:** `tubeforge.ps1 setup -Edition team` leaves the admin pages and commands out. The server also refuses admin actions without the Admin key.
- **Licence bound to the PC:**
  - contents: user, role, channels, machine ID (MachineGuid + system disk serial + CPU ID), expiry, signed with the Admin key;
  - checked at start and at a daily check-in with the owner's hub over Tailscale;
  - the app locks if the licence is revoked or expired, or after 7 days without a check-in;
  - moving a worker to another PC needs the admin: a new activation code, and the old licence is revoked.
- **Onboarding:**
  - Admin panel › Users › Invite (name, e-mail, role, channels, optional expiry);
  - the e-mail goes out through the owner's connected Gmail, with the owner's approval as now. It contains the Team-edition steps (new-PC guide PART A + B + C2) and a one-time code (7 days, single use);
  - the owner installs it on the worker's PC.
- **Channels and earnings:**
  - channels are Brand Accounts owned by the owner's Google account, with workers added as Managers;
  - the Admin PC reads views, subscribers and estimated earnings for those channels through the owner's own YouTube connection (adds the read-only monetary YouTube Analytics permission; own channels only, ADR-0015 unchanged);
  - worker PCs send a daily signed work report (channels, videos made, approved and published). It never contains videos, scripts or secrets.
- **Safeguards stay on every PC:** auditors, approvals, Emergency Stop, explicit privacy, no agent publishing, rights records. Voice clone stays owner-only (ADR-0019).
- **Honest limit:** the repository is public, so the licence check stops ordinary users, not a programmer who rebuilds from source. The real control is ownership of the channels and the revocable licence.

**Amendment 2026-12-26 (owner): channels in the workers' own Google accounts, through client portals.** This replaces "channels are Brand Accounts owned by the owner's Google account, with workers added as Managers".
- The worker connects their own Gmail and creates the channel in it as a Brand Account channel.
- Required onboarding step: the admin's Google account is invited as **Owner** of that Brand Account.
- The worker requests approval in their **client portal**. The admin approves it in Admin panel › Users › *user* › Client portal after TubeForge confirms the admin is an Owner.
- Only approved channels can upload from the worker PC.
- The Admin PC reads analytics and estimated earnings itself, using the admin's Owner access (monetary read-only scope; co-owned channels, ADR-0015 unchanged).
- Workers' Gmail addresses are added as test users of the owner's Google OAuth client while it is in Testing mode.
- Details: TEAM_ROLES_PLAN §5.

**Amendment 2026-12-27 (Phase 15T step T2, as built):**
- **Where the Admin key is kept:** the Admin key's private half is kept **sealed with the master key in the database** (`team_admin_key`), not as a second Credential Manager entry. The master key itself stays in Credential Manager, so the result is the same: the key never leaves the owner's PC unsealed. This also puts it in every backup and lets the key file open it on a new PC, as the decision asks, with no second secret to export.
- **Rights on a worker PC:**
  - the licence (not the database) decides the role, so there is never an OWNER there;
  - "own PC" rights per TEAM_ROLES_PLAN §2: an Editor manages that PC's provider keys, settings and backups; every role may clear an Emergency Stop pressed there, because no Admin sits at that PC;
  - everything owner-only (overrides, paid activation, kill switches, the security log, the voice clone and so on) is refused there whatever the database says;
  - the channel filter of T1 is off on a worker PC: everything on it is the licence holder's.
- **Admin key trust on a worker PC:** the first licence pins the Admin's public key. The owner checks it against *Your Admin key* in Settings › Users. Later licences from another key are refused.
- **AI keys on worker PCs — decided by the owner 2026-12-27 (D-17):**
  - every team member creates their **own free AI keys** on the provider's website (Google AI Studio, Groq and so on), signed in with their own Gmail, and pastes them into **their own PC**. Every role has `providers.manage` on its own PC; paid providers and budgets stay Admin-PC-only;
  - the **Admin's AI keys are never shared**: no licence, invitation or check-in carries a provider key, and nothing on the Admin PC can send one (a test checks the licence fields);
  - what the Admin gives is the **authorization key** (the PC licence): one person, their Gmail, their role, their PC. A copy that anyone downloads and installs as a worker PC stays locked without it;
  - **every authorization key is generated by TubeForge and saved in full on the Admin PC** (owner, 2026-12-27): sealed with the master key in `licences`, shown again in Settings › Users › PC licences › **Show key** after the owner's password, each view logged. The key is made from the person's Gmail, role and PC code; from T3 the PC code arrives with the invitation, so the key is made without typing it.

**Amendment 2026-12-27 (owner decision): only the owner's PC is an Admin PC.**
- **The owner's Admin key is pinned in the code** (`tubeforge/team/admin_pin.py`, fingerprint `19F3-BF81-300C-2FE0`, sent by the owner; a fingerprint is not a secret). The Admin edition opens only with that key. Otherwise login and every signed-in route answer 423: `NO_ADMIN_KEY` for a fresh install, `NOT_THE_ADMIN_PC` for a copy with another key. The dashboard shows "This is not the Admin PC".
- **A new Admin PC comes only from the owner's backup:**
  - `init-admin-key` refuses to make a key on a new PC and setup stops ("this PC cannot become an Admin PC"); during a move (`TUBEFORGE_RESTORE_PENDING=1`) the key comes back with the restore, which needs the owner's backup, USB key file and passphrase;
  - a restore of a backup older than the Admin key keeps this PC's own key (same master key);
  - `restore` is refused on a team member PC.
- **Installer:** new people get a **team member PC** (`setup -Edition team`). The only Admin choice is the owner moving their Admin PC.
- **Tests and CI** make throwaway Admin keys and set `TUBEFORGE_CI_UNPINNED=1`.
- **Honest limit:** the code is public, so a programmer can remove the pin and run a separate copy. That copy has nothing of the owner's and cannot open the owner's team PCs (their licences must be signed by the owner's key). Making the repository private is the further step, decided "later" by the owner (2026-12-27). It needs a separate public repository for the privacy page, fewer Windows CI runs to stay within the free minutes, and a read-only download key on each PC.

**Amendment 2026-12-27 (owner decision D-18): new Admin PCs (C3).**
- **Three kinds of PC:**
  - **C1** is the owner's main Admin PC (pinned key; a new C1 only from the owner's backup);
  - **C2** is a team member PC (a user licence from its own Admin);
  - **C3** is a new, separate Admin PC: a white-label customer, or the owner's second business with new channels.
- **How a C3 opens:** a fresh install stays locked and shows its PC code. The owner makes an **Admin licence** on C1 (Settings › Admin licences: name, Gmail, PC code, end date), signed with the owner's pinned Admin key, saved in full and shown again like user licences. Pasted on the new PC, it lets that PC make **its own** Admin key.
- **What a C3 then is:** a full, independent Admin with its own owner account, channels, team (its C2 licences are signed by its own key), backups and AI keys. Neither C1 nor C3 can see the other's data.
- **Owner's choices (all as recommended):**
  - a) a C3 shows its own name and logo instead of "TubeForge", on the C3 and on its C2 PCs;
  - b) every Admin licence has an end date (renewable), because revocation reaches PCs only with the T4 check-in;
  - c) **only the owner, on C1, makes Admin licences**: a C3 Admin cannot make Admin licences for other Admins;
  - d) any payment for a white-label licence happens outside TubeForge; TubeForge adds no paid service or billing.
- **Before selling:** the third-party licences are checked for commercial use (`tools/check_licenses.py`).
- **Build:** roadmap Phase 15T step T2c (BUILD_TRACKER). **Built 2026-12-27:**
  - `TFA1.` Admin licences (`tubeforge/team/admin_licence.py`) and migration 0047;
  - `POST /team/admin-activate`, `/admin-licences` (owner's PC only), `/brand`;
  - the Settings cards *Admin licences (new Admin PCs)* and *Name and logo*;
  - `install-new-admin-pc.ps1` and `docs/NEW_ADMIN_PC_GUIDE.md`.
- **Amendment to the 2026-12-27 pin decision:** an Admin-edition PC opens with the owner's pinned key (C1) **or** with a valid Admin licence from that key (C3). Nothing else opens one.

**Build note 2026-12-28 (Phase 15T T3, owner approved the plan): invitations by e-mail.**
- The Admin invites a person (name, Gmail, role, channels, licence end) in Settings › Invitations. TubeForge adds them as a team member and makes a one-time `TFI-` code (80 bits, valid 7 days, single use), kept sealed with the master key and as a SHA-256 (migration 0048, `tubeforge/team/invite.py`).
- **Nothing is e-mailed on its own:** the Admin reads the invitation e-mail and presses Send; it goes from the Admin's own working Gmail sender (ADR-0052/0053, scope `gmail.send` only). The Admin can copy it and send it another way instead. This is the first e-mail TubeForge sends to someone other than the owner; it is always the owner's press, and each send is logged.
- On the member's PC the lock screen turns the code into a **reply code** (`TFR1.`: the code, that PC's code and name). The Admin pastes it; TubeForge signs the PC licence for that PC (no PC code to type) and uses the invitation up. The reply code opens nothing by itself.
- The licence can be e-mailed on a press as well. No invitation, reply code or e-mail carries an AI provider key (D-17).
- Until T4 (the Tailscale link) the codes travel by e-mail or a message app; T4 makes the reply and the licence travel by themselves.

**Amendment 2026-12-28 (Phase 15T T4, owner: "Approve T4 plan"): the Team hub over Tailscale — one listener off 127.0.0.1.**
- **The exception:** everything in TubeForge listens on 127.0.0.1 only (config validator). The Team hub is the one exception: a **separate, small server** (`tubeforge-hub`, `tubeforge/hub_app.py`) on the **Admin PC only**, that listens **only on this PC's Tailscale address** (100.64.0.0/10 or fd7a:115c:a1e0::/48, port 8766). It refuses to start anywhere else, and it is off until the owner turns it on in Settings › Team hub (with the password again). The dashboard and the API stay on 127.0.0.1:8765.
- **What it serves:** four routes (`/hub/v1/ping|reply|licence|checkin`), no dashboard, no API docs, bodies ≤ 64 KB, 60 requests a minute per caller, and only callers whose own address is inside Tailscale. Windows Firewall: `tubeforge.ps1 hub-firewall` opens port 8766 only on the Tailscale adapter, only from Tailscale addresses.
- **Signed both ways:** each member PC has its own Ed25519 key (`team_pc_key`, sealed with the master key) and signs every message with a time (±15 minutes). The Admin learns the key from the PC's reply to an invitation, or at the first check-in of a licence made by PC code (trust on first use). The hub answers check-ins **signed with the Admin key** and repeats the PC's time, so a recorded "ACTIVE" answer cannot be played back.
- **Your press stays:** a reply through the hub waits in Settings › Invitations as "Waiting for you"; nothing is signed until the Admin presses **Make their licence**. The member PC then fetches the licence itself (every 10 minutes, or "Check now") and installs it with its own password.
- **Check-in and lock:** a licence made while the hub is on names the hub address. Such a PC checks in at least every 6 hours. **REVOKED** locks it at once; **7 days without a good check-in** locks it until the next good one (its work stays on it). Licences without a hub address (made by hand, or before T4) work as before.
- **What travels:** the licence id, the PC code, the TubeForge version and three counts (channels, projects, uploads in 7 days). No videos, scripts, passwords, tokens or AI keys (D-17). Earnings come in T5.
- **Free:** Tailscale Personal (free). TubeForge installs it with winget only after the owner says Y, and never a paid plan.

**Amendment 2026-12-28 (Phase 15T T5, owner: "Approve T5 plan"): client portals and earnings.**
- **Send, then approve:** a team member connects a channel made in their own Google account and presses **Send for approval** (Settings › Client portal). The PC sends it through the hub (new signed route `/hub/v1/channel`). The owner approves it in Users and roles › *person* › Client portal, or in Settings › Channels from team members (`channel_requests`, migration 0050).
- **Approve needs two things:** the channel connected **on the Admin PC with the owner's own YouTube sign-in** (that proves the owner's account manages it), and the owner's tick **"I am an Owner of this channel"**, because YouTube's API cannot tell an Owner from a Manager. Approve also links the person to that channel (`user_channels`).
- **Uploads only when approved:** on a team member PC, preflight **I-13** refuses every upload from a channel that is not APPROVED (`REFUSED_PORTAL`). Every signed answer from the hub (send and each check-in) carries the member's channel statuses, so approval, rejection and **Remove** reach the PC within 6 hours, or at once with Check now. A member PC without a hub licence cannot send, so it cannot upload: the hub is needed to publish from a member PC.
- **Earnings (D-8 changed by the owner 2026-12-26):** the read-only `yt-analytics-monetary.readonly` permission, asked only on the Admin PC and only when the owner presses **Read earnings** for a co-owned channel (incremental consent; refused on a member PC). The daily analytics job then adds `estimatedRevenue`; a channel outside the YouTube Partner Program answers 403 and simply has none. Figures are YouTube's estimates in US dollars, from the day TubeForge began reading them.
- **The person's profile** shows their channels with status, views, watch time and subscribers (28 days), estimated earnings (last day, this month, so far) and the person's total, their PC with its last check-in and version, and the work their PC reports (videos made, approved and published per channel — counts only).

## Free-tier status
Tailscale Personal (free; paid plans never enabled), Gmail sending, YouTube Analytics read: free ✔. Introduces no paid dependency ✔.

## Licences
Tailscale client: BSD-3-Clause (open-source client; coordination service free tier). `cryptography` (Ed25519) already in use.
