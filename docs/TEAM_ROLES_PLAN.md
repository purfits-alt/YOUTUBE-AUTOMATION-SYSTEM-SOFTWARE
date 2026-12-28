# Team roles, worker PCs and client onboarding: build plan

**Status:** accepted on 2026-12-26: the owner chose the recommended options (ADR-0055). The build is roadmap Phase 15T, after Phase 15.
**Asked by the owner on 2026-12-26.** Summary of the request:
- Add user roles: Admin (only on the owner's own PC), Author, Editor, Subscriber/Worker.
- Hire people ("managing directors" or workers) and install TubeForge on their PCs, with the owner's permission only.
- A worker's copy has no admin panel, and it cannot be moved to another PC without the admin.
- Workers create channels and work on them with the existing features.
- The owner's admin panel shows each user's profile, how many channels they run and those channels' earnings.
- Users are onboarded by e-mail with a chosen role.
- New PC for a worker = PART A + B + C2 of the new-PC guide; the admin's own PC = PART A + B + C1, plus the admin panel.

This changes earlier decisions, so the build needs new ADRs:
- PRD NG-8 says "no multi-user team UI" in v1.
- ADR-0013 says "localhost-only single owner".
- CLAUDE.md says "for one owner".

The owner's latest instruction outranks those documents. They are updated in the same change as the ADRs (precedence rule in CLAUDE.md).

---

## 1. The shape: one Admin Hub, many worker PCs

```
 Owner's PC (Admin edition)                        Worker PC (Team edition)  × N
 ┌───────────────────────────────┐                ┌───────────────────────────────┐
 │ TubeForge (everything, as now)│                │ TubeForge (no admin panel)    │
 │ + Admin panel                 │  private link  │ - signs in as one user        │
 │   users, roles, invitations,  │◄──────────────►│ - only its assigned channels  │
 │   PCs, licences, channels,    │  (§4, owner    │ - licence bound to this PC    │
 │   earnings, activity          │   chooses)     │ - daily signed report to hub  │
 │ + Admin key (never leaves)    │                │ - no admin key, cannot invite │
 └───────────────────────────────┘                └───────────────────────────────┘
```

- **Every PC still runs its own TubeForge** with its own database, renders and AI keys, as now (local-first). Nothing is hosted online.
- **The owner's PC is the only Admin.** It holds the **Admin key**, a signing key made once and kept in Windows Credential Manager, the same way the master key is kept. The key is included in the owner's backups and key file. It never goes to a worker PC.
- **A worker PC is the "Team edition".**
  - The installer leaves the admin pages and admin commands out (`tubeforge.ps1 setup -Edition team`).
  - The app also refuses admin actions without the Admin key, so removing pages is not the only protection (see §6).

## 2. Roles: who can do what

The defaults below are proposed. The owner can change any line (decision D3).

| Can… | Admin (owner PC) | Editor | Author | Subscriber / Worker |
|---|---|---|---|---|
| Admin panel: users, roles, invitations, PCs, licences | ✅ | – | – | – |
| See all users' channels and earnings | ✅ | – | – | – |
| See own channels' analytics and earnings | ✅ | ✅ | ✅ (own channels) | ✅ (own channels) |
| Create / connect a channel (own Gmail, admin added as Owner, admin approves) | ✅ | ✅ | ✅ | – |
| Discovery, ideas, scripts, storyboards, voice, render | ✅ | ✅ | ✅ | ✅ (only on channels given to them) |
| Approve a video for upload | ✅ | ✅ | – (sends to Editor/Admin) | – |
| Upload / schedule / publish | ✅ | ✅ (after approval, as now) | – | – |
| Free AI provider keys (their own, from their own Gmail; D-17) | ✅ | own PC only | own PC only | own PC only |
| Paid providers, budgets | ✅ | – | – | – |
| Emergency Stop | ✅ (all PCs) | own PC | own PC | own PC |
| Voice clone | owner only (ADR-0019 stays) | – | – | – |
| Backups / restore | ✅ | own PC | – | – |
| Move the install to another PC | ✅ only | – | – | – |

**All the existing safeguards stay on every PC:** auditors, approvals, Emergency Stop, the explicit privacy settings, no agent publishing, and rights records. A worker's PC is as safe as the owner's.

## 3. Onboarding a worker (by e-mail, with the role chosen)

1. **Admin panel › Users › Invite:**
   - name, e-mail, role (Editor / Author / Subscriber);
   - the channels to give them (optional; can be added later);
   - an expiry date (optional).
2. TubeForge sends the invitation e-mail from your connected Gmail (Phase 14 e-mail; it needs your approval to send, as now). The e-mail contains:
   - a welcome note;
   - the Team-edition install steps (the new-PC guide PART A + PART B + PART C2, without C1 and without the admin panel);
   - a **one-time activation code** (valid 7 days, single use).
3. **You install it on their PC** (your rule: only with your permission):
   - run `tubeforge.ps1 setup -Edition team`;
   - enter the activation code.
4. **Activation binds the licence to that PC:**
   - the worker PC sends the code and its machine ID to your Admin Hub;
   - the hub returns a **licence** signed with the Admin key: user, role, channels, this machine ID, expiry.
5. The worker sets their own password and two-step sign-in, then starts working on the channels you gave them.
6. **Admin panel › Users** shows:
   - status: invited → activated → active;
   - the PC name;
   - when it was last seen;
   - the version;
   - their channels.

**Removing a worker:** Admin panel › Users › Revoke. The hub marks the licence revoked. At its next check the worker PC locks: it stops, and its local data stays for you to collect. As the owner of the channels, you also remove their YouTube access (§5).

## 4. How the worker PCs reach your PC (decision D1)

Your PC must stay closed to the internet. The options below are all free.

| Option | How | Good | Watch out |
|---|---|---|---|
| **A. Tailscale (recommended)** | You install Tailscale on your PC and on each worker PC, signed in with **your** Tailscale account. They form a private network only your devices can join. | Nothing is public; encrypted; works across cities and countries; free Personal plan (up to 100 devices); you can remove a PC from your network in one click. | It is a third-party service (free tier); ADR needed. |
| B. Cloudflare Tunnel | Your PC publishes only the hub's small API at a private address such as `hub.tubeforge.semrs.com`, behind Cloudflare Access (e-mail login). | Free; uses your domain. | Changes ADR-0028 (no app on that domain); harder to set up. |
| C. Offline report files | Each worker's TubeForge writes a signed daily report file; it reaches you by e-mail or USB and you import it. | No network service at all. | Not live; revocation only when you visit the PC; more manual work. |

The hub's API is small:
- activate;
- daily check-in (licence still valid? version);
- daily report (channels, videos, earnings numbers);
- revoke list.

It never receives videos, scripts or secrets.

## 5. Channels, client portals and earnings (decision D2, changed by the owner 2026-12-26)

**Owner's decision (2026-12-26, replaces "the owner owns every channel"):**
> "the user adds their own Gmail (user Google account), to make established new channel in their accounts, and in users profiles I can see/watch and managed and approved their channel in (client portal section built for this). In short, I can control every channel and earning, but users use their own gmail accounts …, under the administration of the main admin panel."

**How it works:**
1. **The worker's own Google account.** On their PC, the worker connects their own Gmail (Google account) and creates the new channel in it, as a **Brand Account** channel (YouTube offers this when a channel is made).
2. **The admin's Google account is added as Owner** of that Brand Account. This is a required onboarding step: in YouTube, *Settings › Permissions › Invite*, using your Google account, role **Owner**.
   - The worker stays the primary owner and keeps working as now.
   - You get the same control as an owner: you can see everything (including revenue), manage the channel, and remove the worker's access if needed.
   - Primary ownership can be transferred to you later, at your choice.
3. **The worker sends the channel for approval** in their **client portal** (their own profile area on their PC). The request reaches your admin panel through the hub (§4).
4. **You approve the channel** in Admin panel › Users › *user* › Client portal › Channels:
   - TubeForge checks that your Google account is an Owner of the channel. Your admin PC connects to it with your own YouTube sign-in.
   - Only an approved channel can upload from the worker's PC. Until then, the worker can prepare videos but not publish them.
5. **Earnings and numbers.**
   - Your admin PC reads views, subscribers and estimated earnings for every approved channel itself, using your Owner access. It adds the read-only *monetary* YouTube Analytics permission, and earnings exist only for channels in the YouTube Partner Program.
   - So the figures don't depend on the worker's PC. These are channels you co-own, so this is not reading other people's channels (ADR-0015).
   - The worker's daily report adds the work numbers: videos made, approved and published.
6. **Each user's profile in the admin panel** shows:
   - their client portal: channels pending, approved and removed;
   - per channel: owners, status, views, watch time, subscribers;
   - estimated earnings by day, month and lifetime, plus the total per user;
   - their PC, last check-in and version.
7. **If a worker won't add you as Owner:** the channel is not approved, and it cannot upload through TubeForge.
8. **Built in T5 (2026-12-28):** Settings › Client portal (member), Settings › Channels from team members and Users and roles › *person* › Client portal (Admin). YouTube's API cannot tell an Owner from a Manager, so Approve also asks for the owner's tick "I am an Owner of this channel". Earnings are YouTube's estimates in US dollars, from the day TubeForge began reading them.

**Google sign-in for workers:**
- Workers sign in through the same Google OAuth client as yours. While that client is in *Testing* mode, add each worker's Gmail as a **test user** in your Google Cloud project (up to 100). Testing-mode sign-ins expire after 7 days, as now.
- Publishing the client to *Production* removes that expiry, but Google may then ask for app verification. That stays your choice, as before.

## 6. "The worker cannot move TubeForge to another PC"

How it works:
- **Licence bound to the PC:**
  - the machine ID combines Windows MachineGuid, the system disk serial and the CPU ID;
  - the licence is signed with your Admin key, so a worker can't edit or forge it;
  - on another PC the ID differs: TubeForge doesn't start and shows "This copy is licensed to another PC. Ask the admin."
- **Daily check-in with your hub:**
  - a revoked or expired licence locks the app;
  - after 7 days without a check-in the app locks until it reconnects (this allows for internet cuts).
- **Backups are locked on worker PCs:**
  - only the admin can export the key file or restore;
  - the worker's database is encrypted with that PC's master key, which stays in Windows Credential Manager on that PC.
- **Moving a worker to a new PC:**
  - Admin panel › PCs › Move;
  - you get a new activation code for the new PC;
  - the old licence is revoked.

**To be honest about the limits:**
- The repository is **public**, so a skilled programmer could rebuild TubeForge from the source without these checks.
- The real protection is therefore the **ownership** in §5 (you are an Owner of every approved channel and can remove a worker in YouTube) and the **revocable licence**, not secrecy of the code.
- If you want the source closed, that is the "licence for future versions" item in the roadmap's white-label section (a separate decision).

## 7. The two install paths (new-PC guide)

- **Admin (only you): PART A + PART B + PART C1.**
  - Restore your backup with your key file. The Admin key comes back with it.
  - `setup` installs the Admin edition, including the admin panel.
  - The guide gets an "Admin only" note.
- **Worker: PART A + PART B + PART C2.**
  - `setup -Edition team`, then the activation code.
  - A brand-new TubeForge with only the worker's role and channels.
  - The guide gets a separate "Team member PC" copy without C1 and without the admin panel; the invitation e-mail links to it.

## 8. Build steps (each a PR, with tests, docs and checks, as usual)

| Step | What | Owner sees |
|---|---|---|
| **T0** | ADRs; PRD NG-8, ADR-0013 and CLAUDE.md updated; this plan approved | – |
| **T1** | Users and roles on one PC: `users` gain a role; permission checks on every API route; the web hides what a role can't do; tests for each role × route | Admin panel › Users (local), sign in as another role |
| **T2** | Admin key, licences, editions: key in Credential Manager and in backups; machine ID; signed licence check at start; `setup -Edition team` leaves admin out | Team edition install on a test PC |
| **T3** ✅ | Invitations by e-mail: invite form, one-time codes, e-mail through the existing Gmail sender (approval as now), activation. **Built 2026-12-28:** the member PC makes a reply code (code + PC code); pasting it makes the licence (ADR-0055 build note) | Invite yourself on a second PC |
| **T4** 🟡 | Hub link (option from D1): activate, check-in, revoke, daily report; offline lock after 7 days. **Built 2026-12-28 (my part):** a separate hub on the Admin PC's Tailscale address only; signed messages both ways; a reply waits for the Admin's press; check-in every 6 h; revoke and 7-day lock (ADR-0055 amendment). Owner's part: a free Tailscale account | PCs list: last seen, version, revoke |
| **T5** | Client portals: the worker's own Gmail channel, you added as Owner, approval in your admin panel (uploads only after approval); monetary analytics read on the Admin PC; user profile with channels, work and earnings | Users › profile › client portal › earnings |
| **T6** | Guides: Admin vs Team new-PC guides; the invitation e-mail text; the update command per edition | Two guides in `D:\…\Guides` |
| **T7** | Full test: invite → install → work → approve → upload to the **test channel** → revoke → move PC | Demo script |

**Order:** the roadmap's rule is phase by phase. Phase 15 has steps B–E left (security review, full test, clean-PC install, performance). Decision D4 is whether to finish those first.

**Free-tier check:**
- Tailscale Personal and Cloudflare Tunnel are free.
- Gmail sending and the YouTube Analytics read are free.
- No paid dependency ✔ (Tailscale's paid plans are never enabled).

## 9. Open decisions for the owner

- **D1 – Link between PCs:** A. Tailscale (recommended), B. Cloudflare Tunnel, or C. offline report files.
- **D2 – Channel ownership:** decided — channels in the workers' own Google accounts, you added as Owner, each channel approved in their client portal (§5).
- **D3 – Roles:** keep the table in §2, or change it (for example, should an Editor publish without you?).
- **D4 – When:** finish Phase 15 first and then build this as the next phase (recommended), or start T1 now.
