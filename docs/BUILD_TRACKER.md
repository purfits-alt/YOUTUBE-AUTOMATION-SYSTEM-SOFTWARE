# TubeForge build tracker

This is our checklist. We build **phase by phase, in the roadmap's order** (`IMPLEMENTATION_ROADMAP.md`).
Each phase lists its steps and **your part** for that module.

**How we work (owner rule, 2026-11-15):**
- We work on one module at a time, together.
- I raise **your part** only when that module's turn comes. I don't ask for later parts early.
- A module is finished only when **both** parts are done: my build (tested, merged) **and** your part.
- **Gaps** from earlier phases are closed before the next new module starts.
- I update this file whenever a status changes, in the same PR as the work.

**Status:**

| Mark | Meaning |
|---|---|
| ✅ | done |
| 🟡 | in progress |
| ⬜ | not started |
| ⛔ | excluded: paid, or it would break a provider rule (with the reason) |

## Where we are now

| | |
|---|---|
| **Current module** | **Phase 15 (security, testing and deployment hardening) built; report 2026-12-27 in PROJECT_PROGRESS; waiting for your parts and "approved".** Step E done: idle 791 MB of 1.5 GB, pages under 0.2 s, renders at below-normal priority. Steps A–D are built: backups, security review, the full automated pipeline test, the one-click installer and move-out, and `repair-db`. Publish pages (Render Manager, Upload Manager, Publishing Scheduler, Owner Approval Center) are built on the real API (Phases 9, 11, 12). They fill in as a video moves through the steps, and their real check is your test-channel run (step C2 = the Phase 12 demo, `docs/TEST_CHANNEL_RUN.md`). Still open from Phase 9: run `tubeforge.ps1 benchmark` once and send the table. |
| Your channel | **Open Node AI**, handle **@OpenNodeAIHQ**, https://www.youtube.com/@OpenNodeAIHQ (created 2026-11-15; name, description and handle set from the setup kit) |
| Created in TubeForge | yes, from the approved blueprint, as a test channel (private uploads only) |
| Connected | ✅ 2026-11-15: Google sign-in done; private test upload visible (private) in YouTube Studio |

## Gaps from earlier phases (closed before new work)

| # | Gap | From | My part | Your part | Status |
|---|---|---|---|---|---|
| G1 | Real YouTube connection and one private test upload for Open Node AI | Phase 4 | ✅ built (onboarding, OAuth, setup kit, privacy pages) | Onboarding steps 3–10: phone verification; Google Cloud project (no billing); YouTube Data API v3; consent screen (Testing, yourself as test user); Desktop OAuth client pasted into TubeForge; privacy page on `tubeforge.semrs.com/app-privacy.html`; **Connect with Google**; **private test upload**. Then tell me the result. | ✅ 2026-11-15 |
| G2 | Confirm Wikimedia's terms on the Research sources panel | Phase 6 | ✅ built | Open **Terms**, read them, press **I checked the terms** | ✅ 2026-11-15 |
| G3 | Check the similarity model's scores | Phase 7 step A | ✅ built (`fetch-models`, `similarity-check`) | Run `uv run tubeforge-admin similarity-check` once after `setup` and send me the output | ✅ 2026-11-15: model2vec installed; limits calibrated (ADR-0029) |
| G4 | Duplicate-upload guard after an expired upload session | Phase 4 → moved | built in Phase 12 step A (uploads playlist; same title, ± 2 h, ± 1 s → adopt; else a new session) | none | ✅ |
| G5 | Friendlier password prompt in `setup` | Phase 1 | ✅ 2026-12-26 (Phase 15 step D): stars while typing, paste works, rules said first, the reason shown, typed twice; also `reset-password` | none | ✅ |
| G6 | Add a contact to research requests (Wikimedia asks for one) | Phase 6 | ✅ built (`research_contact`) | Optional: add `research_contact = "..."` to `config\tubeforge.toml` | ⬜ optional |
| G7 | Long scenes held one picture; no captions on the video (owner, 2026-12-13) | Phase 9 | ✅ built (ADR-0041): a picture about every 5 s changing at sentence starts, captions drawn on the picture, *More pictures for long scenes* and *Back to the cut* in the Video Studio | Optional: turn on free stock sources (Settings › Providers) for real extra pictures; press *More pictures for long scenes* on your existing project | 🟡 waiting for your check |

## Phase 1 — Foundation & repository ✅
| Step | Status |
|---|---|
| Repo layout, Python/uv, FastAPI health, config, logging | ✅ |
| Web app served by the API | ✅ |
| PostgreSQL, migrations, job queue (Windows tested) | ✅ |
| Workers (light and heavy) | ✅ |
| Lint, types, tests, security and licence tooling | ✅ |
| CI on Linux and Windows (path with spaces) | ✅ |
| `tubeforge.ps1` (setup, start, stop, status, doctor) | ✅ |
| Your part: install PostgreSQL 16, free space on D: | ✅ |

## Phase 2 — Frontend shell ✅
| Step | Status |
|---|---|
| App shell, themes, i18n, global elements | ✅ |
| All routes (now 32) with sample data and states | ✅ |
| Shared components, API client pipeline | ✅ |
| Browser tests (routes × states, accessibility, visual) | ✅ |
| Your part: none | — |

## Phase 3 — Backend, database & auth ✅
| Step | Status |
|---|---|
| All tables and migrations; repository layer | ✅ |
| Sign-in, 2FA, sessions, CSRF, lockout, re-auth | ✅ |
| Permissions on every route; audit hash chain; security events | ✅ |
| Encrypted secrets (Windows Credential Manager) | ✅ |
| Emergency Stop, kill switches, settings | ✅ |
| Errors, idempotency, pagination, live updates | ✅ |
| Your part: none (2FA is recommended: Audit & Security Center › enable 2FA) | — |

## Phase 4 — Channel onboarding, OAuth & quota ledger ✅
| Step | Status |
|---|---|
| 10-step onboarding with help links | ✅ |
| Privacy and terms pages (now on `tubeforge.semrs.com`) | ✅ |
| OAuth (PKCE), identity check, token health, revoke | ✅ |
| SafeYouTubeClient, quota ledger | ✅ |
| Private test upload (test channel only) | ✅ |
| Retention jobs; notifications | ✅ |
| Channel Manager and onboarding pages | ✅ |
| **Added:** YouTube setup kit (name, @handles, description, brand briefs) | ✅ |
| Your part: Google Cloud project, OAuth client, channel, privacy page details, connect, test upload | ✅ 2026-11-15 (G1) |

## Phase 5 — Orchestrator & agent infrastructure ✅
| Step | Status |
|---|---|
| Orchestrator, guards, approvals, reconciler, Emergency Stop | ✅ |
| State machines as code | ✅ |
| AI Provider Gateway (limits, cache, validation, retries, 300 s waits, second Gemini model) | ✅ |
| Gemini adapter | ✅ |
| Ollama adapter (local fallback) | ✅ (optional to install) |
| Groq adapter | ✅ built · ⛔ **not used**: Groq asked you for payment, so its kill switch stays on |
| Agent framework, prompts, run logs | ✅ |
| Paid activation (two steps), budgets, paid-sign detector | ✅ (paid providers stay off) |
| Agent Control Center, Cost & Usage pages | ✅ |
| Your part: Gemini key from a no-billing project | ✅ |
| Your part: Groq free account | ⛔ (payment asked) |

## Phase 6 — Niche discovery & trends ✅
| Step | Status |
|---|---|
| Research fetcher (allowlist, safety), source registry, Wikipedia, RSS | ✅ |
| Google Trends adapter | ⛔ off: no approved free API; scraping is forbidden (ADR-0015) |
| Discovery agents, scoring, weight profiles ("Evergreen ad revenue" default, remarks, Recommended) | ✅ |
| Competitor lookup (single item, 30-day cache) | ✅ |
| Branding Studio, approve → channel; blueprint and niche list pages | ✅ |
| **Added:** agent job descriptions (`agents/`), product site and demo on `tubeforge.semrs.com` | ✅ |
| Your part: none (Wikimedia terms: see G2) | — |

## Phase 7 — Ideas, research, fact-check & scripts ✅ (approved 2026-11-27)
| Step | Status |
|---|---|
| A — Content core: similarity (ADR-0029), script craft checks, value-add score, script versions | ✅ |
| B — Agents A08 ideas, A09 research, A10 fact-check, A11 scripts; pipelines; golden, injection and craft tests | ✅ |
| C — API: ideas, calendar, projects, research, claims, script versions and diff, replicate | ✅ |
| D — Pages: Idea Generator, Content Calendar, Script Studio, Channel Trending tabs; browser tests; phase report | ✅ |
| Owner request (2026-11-16): **Build** tab beside Run discovery (your own channel name or TubeForge's names, or a channel you already have) | ✅ |
| Owner request (2026-11-16): channels onboarded outside discovery go through the same ideas, calendar, Script Studio and Trending pages (blueprint can be attached to them) | ✅ |
| Owner request (2026-11-18): **Pipeline** page: state board (per station: inbox from the previous station, in progress, complete, forwarded to the next), live % and stage of every job, what comes next, stopped or stalled jobs shown with the reason; live bar in Script Studio; **Write again** for the script (ADR-0031) | ✅ |
| Fix (owner report 2026-11-27): research searches the subjects of the title, angle and promise; A09 v1.1 writes a brief with open questions instead of refusing over a missing link | ✅ |
| Owner request (2026-11-27): Pipeline page per channel: channel picker (synced with the top bar) and a top row with every channel's state card | ✅ |
| Fix (owner report 2026-12-08): after `update` the browser kept showing the old version. Web build failures are now reported in red, the build is stamped with its commit, `status` shows "Web pages: OLD/OK", the page is never cached stale, and corepack is used when pnpm is missing | ✅ |
| Owner request (2026-12-08): research and script switch the title, thumbnail text and promise to wording the research backs by themselves (≤ 2 per project, Undo in Script Studio); the script is then written once more; research searches again with the topic's key words when it finds too few articles | ✅ |
| Fix (owner report 2026-12-08): Idea Generator shows the way forward: steps box, **Start this video** (project + research in one press), Next line on every card, the list refreshes itself after Generate ideas | ✅ |
| Owner request (2026-12-07): research review warns when the research does not back the title or promise; a refused script shows why in red; suggested title, thumbnail text, promise and Write again note with a **Use** button at each box; Write again needs a change after a refusal (A09/A11 v1.2) | ✅ |
| Fix and owner decision (2026-11-27): empty `[[OWNER: …]]` parts can no longer be approved or spoken; your own value is optional, with 3 AI suggestions per part (never written as your experience); approved scripts can be reopened (ADR-0032) | ✅ |
| Your part, now: run the Phase 7 demo (`PROJECT_PROGRESS.md`, Phase 7 report, item 11) and rate 10 scripts for "sounds human" (≥ 4/5), then reply "approved" | ✅ "APPROVED", 2026-11-27 |

## Phase 8 — Storyboards, visuals, voice & stock ✅ (approved 2026-11-29)
| Step | Status |
|---|---|
| Storyboard, visual plan, 16 procedural templates, renderer | ✅ step B (2026-11-27): A12 storyboard, A13 visual plan checked in code, 12 drawn templates (4 need your media, step D), keyframes with rights, Storyboard and Visual Studio · your part: look through a storyboard and its pictures ⬜ |
| Asset library, rights forms, manual licensed import | ✅ library (step A); rights form for your own/licensed/CC0/public-domain photos and clips per scene, licence proof (step D3, 2026-11-28) |
| Pexels/Pixabay free adapters (off by default) | ✅ step D4 (2026-11-29): terms checked (ADR-0035); off until you add your own free key; Visual Studio › Change the picture › Free stock: search (cached 24 h), pick one photo or video, licence shown, credit recorded · your part (optional): get a free key, add it in Cost & Usage › Providers, switch it on, use one photo in a scene ⬜ |
| **Stock first (owner request 2026-11-29):** every scene gets a free stock video first, then a high-quality photo, then the drawn picture; connect and test Pexels/Pixabay in Visual Studio | ✅ (2026-11-29, ADR-0036) · your part: connect a key in Visual Studio and fill a project's scenes ⬜ |
| **More free stock sites (owner request 2026-11-29, Pexels keys paused):** Unsplash (free key), Wikimedia Commons, NASA, Openverse (no key); only commercial-OK licences | ✅ (2026-11-29, ADR-0037) · your part: switch on the no-key sites and add an Unsplash key in Visual Studio ⬜ |
| Paid stock | ⛔ interface only (step D4): 5 slots shown as "Not configured", cannot be switched on or activated; buy on the site and import with proof instead |
| Voice: recorder, Kokoro and Piper TTS with licence registry | ✅ step C (2026-11-28): Voiceover Studio, 24 registry voices in all 5 languages, own TTS environment, recordings cleaned, Use this narration · your part: listen and confirm a narration; listen to the Urdu voices ⬜ · open question: Urdu voices' dataset licences |
| Background music library (owner request 2026-11-28): your music, YouTube Audio Library imports with licence, CC0, TubeForge-made beds; moods; mixed under the narration in Phase 9 | ✅ step D2 (2026-11-28) library and choice per video · Phase 9 (mix) ✅ step B · your part: make or import a track and choose it ⬜ |
| Own-voice clone with live consent (owner's voice only) | ✅ step D1 (2026-11-28): My voice (live samples, consent code, same-speaker check, encrypted, delete), clone narration; narration styles incl. Nature documentary for all voices (ADR-0034) · your part: install the clone, record samples and consent, try a documentary-style narration ⬜ |
| Image-provider spike (only free, commercial-OK; otherwise off) | ✅ step D4 (2026-11-29): Cloudflare Workers AI FLUX.1 [schnell] evaluated, kept **off** with no adapter (ADR-0035) |
| **Channel art:** logo 800×800 and banner 2560×1440 from the blueprint, in Branding Studio and the setup kit; Download/Copy; you upload | ✅ step A (2026-11-27) · automatic on blueprint approval, design 1 picked (2026-12-14) · onboarding step "Logo, banner and description" with the YouTube Studio clicks (2026-12-19) · every channel in the Branding Studio, also without a blueprint (your colours) (2026-12-19) · topic pattern + related free photos, ADR-0046 (2026-12-19) · design your own banner from a free photo with text boxes + phone/tablet/PC/TV previews, Canva round-trip (2026-12-19) · your part: check the pick, upload in YouTube Studio ⬜ |
| **Video watermark with your SEMRS brand:** 150×150 PNG from your SEMRS logo file (yours, with a rights record), shown next to the channel art; Download; you set it in YouTube Studio › Customization › Branding › Video watermark | ✅ step A (2026-11-27) · your part: upload your SEMRS logo file ⬜ |
| **SEMRS brand kit (ADR-0044):** tokens, S-mark, wordmark, app icons for semrs.com/Theme/Plugins/Connect/Authenticator, 26 UI icons, Lottie, caption style, emoji in `brand-kits/semrs/`; its pictures in the Asset Library | ✅ (2026-12-14) · your part: approve or change the design, copy the files into the SEMRS products ⬜ |
| Your part (when Phase 8 starts): record voice samples and consent; listen to Urdu voices; optional Pexels/Pixabay keys; **give your SEMRS logo file** (PNG/SVG) for the watermark | ⬜ |

## Phase 9 — Editing & rendering 🟡
| Step | Status |
|---|---|
| Timeline schema, auto-assemble, edit instructions | ✅ step A (2026-12-04): timeline v1 + checks, A16 auto-assemble, A17 instructions → checked edits, API |
| FFmpeg rendering (segments, loudness, RAM guard) | ✅ step B (2026-12-04): scene segments with resume, transitions, Ken Burns, on-screen text, exact music ducking, 2-pass loudness, proxy → review → Approve the cut → final, RAM guard, night window, Start now, FFmpeg installed by setup |
| Quality checks (black, frozen, silence, loudness) | ✅ step C (2026-12-05): A23 checks every final in one FFmpeg pass (black, frozen, silence, loudness, true peak, A/V, size, length, Shorts rules), ignores intended stills and pauses, stores the report; passed → packaging, sound wrong → automatic re-render (max 2), else the project fails and you are told what was found |
| Video Studio, Render Manager | ✅ step D (2026-12-05): Video Studio shows the cut, preview and final with players, per-scene edits and the instruction box, Approve the cut; the quality report with each finding and its fix; accept warnings with a reason (password asked) or go back to the cut; Render Manager lists every render with Start now, Cancel and Render again |
| External editors (hand-off and return, declaration) | ✅ step E (2026-12-06): 14 apps listed in Settings, all off until you turn one on; *Edit in another app* puts the video, pictures, narration and music in a folder and opens it with the app; bring the export back (folder or upload) with a declaration; library music needs licence proof on a monetised channel; the same quality check; TubeForge's own final is kept and can be chosen again |
| Benchmarks on your PC | ✅ step F (2026-12-06): `tubeforge.ps1 benchmark` times a 2-minute sample preview, final, quality check and voice and scales them to a 10-minute video; first measurement on the build machine (final ≈ 22 min for 10 min of video) · your part: done 2026-12-27 ✅ |
| Your part: run `tubeforge.ps1 update`, then `tubeforge.ps1 benchmark` (a few minutes), and send the table it prints | ✅ 2026-12-27 (sent in Phase 15 step E; VIDEO_PRODUCTION_SPEC §11) |

## Phase 10 — Thumbnails & SEO ✅ (built 2026-12-11; approved 2026-12-13)
| Step | Status |
|---|---|
| Thumbnail concepts, composer, checks | ✅ step A (2026-12-11): made by themselves when the final video passes; A18 designs 3–5 variants on stills of your video, code drops dishonest ones (fake buttons, numbers not in the script, more than 6 words); each is checked (size, contrast, phone size, words); Thumbnail Creator page: compare small on light and dark, change the text, upload your own, choose one |
| SEO package and AI-disclosure assessment | ✅ step B (2026-12-11): made by themselves next to the thumbnails; A19 writes 1–5 titles, the description, tags, hashtags and chapters; code checks YouTube's limits (title 100 characters, description 5000 bytes, tags 500 characters, chapters from 0:00, at least 3, each at least 10 s), drops dishonest titles, and adds the sources, credits and chapters to the description; the AI-label advice is worked out by code from what is really in the final video (your own voice clone and TTS are not a reason); you edit and save new versions |
| Captions | ✅ step C (2026-12-11): made by themselves next to the thumbnails and SEO; A20 writes them from your narration (no AI model), at most 2 lines of 42 characters, and times them on where the voice really speaks (FFmpeg finds the pauses); the sync check flags any caption more than 200 ms from the voice or shown in silence; Caption Manager page: edit times and text, save versions, "I have read them" (required for Urdu), download SRT/VTT. Burning captions into a Short's picture comes later (needs a new render) |
| Made-for-kids and disclosure decisions (always yours) | ✅ step D (2026-12-11): on the SEO page you choose made for kids yes or no (nothing is chosen for you) and confirm or change the AI label with a reason (a longer reason to skip a label TubeForge recommends); the packaging checklist shows what is still open with a link to fix it, and *Send to the final checks* moves the video on (you can open it again until the final checks exist in Phase 11) |
| Pages wired | ✅ page 16 Thumbnail Creator (step A) · page 17 YouTube SEO Studio (step B, decisions and checklist in step D) · page 18 Caption & Subtitle Manager (step C) |
| Your part: none | — |

## Phase 11 — Copyright, policy & quality auditing ✅ built and approved 2026-12-13
| Step | Status |
|---|---|
| Copyright, policy and quality auditors; originality score | ✅ step A (2026-12-11): when you send the package, the copyright check looks at every file in the final video, the music and voice licences, the credits in the description and your voice consent; the thumbnail check and the video quality check join it; anything that fails blocks the video and tells you what to fix, with *Back to packaging to fix it*. Step B (2026-12-12): the content check (facts, your own input, repeats of your earlier videos, the originality score) and the YouTube policy check (templated or reused content, the promise in the intro, made for kids, the AI label, misleading text, your publishing caps, and an AI review) join them; when all five pass, the video is ready for your approval |
| Separate auditor role | ✅ step D (2026-12-13): only the auditors can write a check result — the database itself refuses one from anywhere else (their own role `tf_auditor`), and a test makes sure the auditors and the agents whose work they judge never share code. On your PC the update offers to create that role with the PostgreSQL "postgres" password; press Enter to skip, TubeForge works without it (ADR-0040) |
| Override flow (reason, re-auth, non-overridable list) | ✅ step C (2026-12-12): you can accept a failed check with a reason of at least 20 characters after typing your password again; copyright and quality problems marked "must be fixed", missing decisions, caps and a missing AI review can never be accepted; the decision is in the audit log, and it still counts when you send the same video again with nothing new found |
| Security and system auditors | ✅ step E (2026-12-13): every morning (07:10) a security check looks at two-step sign-in, failed sign-ins, the master key, your YouTube connections, paid providers, refused internet requests, backups and Windows updates; every hour a system check looks for agents that fail or need repairs too often, unusual bursts of work, stuck jobs, refused actions and any change to the audit log. Both show on the Audit & Security Center under *Security posture* (*Run checks now* runs them at once) and send you one notification when something needs a look |
| Copyright & Policy Center, Approval Center | ✅ step C (2026-12-12): Copyright & Policy Center (page 29) on the real API — every final check, what blocks a video, what you accepted, the details of each finding and the YouTube rules behind them · step F (2026-12-13): Approval Center (page 22) — when every check passes, the video waits there with its final file, thumbnail, title and description; you choose privacy, made for kids and the AI label yourself and approve with your password, or send it back with a note; if anything changes after the request or after you approve, it must be approved again, and a blocked video can never reach YouTube (tested on every path) |
| Your part: none | — |

## Phase 12 — Upload & scheduling 🟡 built 2026-12-13, waiting for your demo and "approved"
| Step | Status |
|---|---|
| Full upload safety rules; upload jobs; duplicate guard (G4) | ✅ |
| Thumbnail, captions, playlists after upload | ✅ |
| Scheduling (private + publish time ≥ now + 15 min) | ✅ |
| Private-only switch, mode guards | ✅ (built in Phase 4, re-checked) |
| Quota-extension audit package (optional) | — not needed in v1 |
| Your part: the demo (one real private + scheduled upload to the test channel) | ⬜ |

## Phase 13 — Analytics & optimisation ✅ approved 2026-12-21 (owner: "Approved")
| Step | Status |
|---|---|
| Analytics fetch and snapshots; 30-day re-auth checks | ✅ step A (ADR-0047) |
| Analytics Dashboard | ✅ step B (Allow analytics button, Refresh, 7/28/90 days) |
| Growth suggestions (retention vs hooks) | ✅ step C (ADR-0048; Growth & Optimization Center, Accept adds the idea) |
| Comment moderation (you approve every action) | ✅ step D (ADR-0049; Growth & Optimization Center › Comments tab) |
| Own-channel outliers (Channel Trending) | ✅ step E (ADR-0050; Channel Trending › Outliers, winners ranked, A08 learns from them) |
| Your part: allow the analytics permission for Open Node AI and switch on the free YouTube Analytics API in your Google Cloud project (steps on the Analytics page) | ✅ done 2026-12-21 (charts show the test channel's real data) |
| Your part: on the Comments tab, tick the daily check and press Allow comments for your channel | ✅ done 2026-12-21 |
| Your part: Phase 13 demo (update to the newest version, then check suggestions, comments and Channel Trending › Outliers) and reply "approved" | ✅ approved 2026-12-21 |

## Phase 14 — Notifications ✅ approved by the owner 2026-12-25 (e-mail through Gmail)
| Step | Status |
|---|---|
| Dispatcher, Telegram, e-mail (SMTP), digests, quiet hours | ✅ step A (ADR-0051; every minute, retries with backoff, secrets removed from messages) |
| SEMRS push to cs.semrs.com and daily summary numbers to the SEMRS data center (owner request 2026-12-21) | ✅ step A (ADR-0051: send-only, cs.semrs.com only, off until you set it up) |
| Notification Center | ✅ step B (Notifications › Channels, What goes where, Deliveries) |
| Your part: create a Telegram bot with @BotFather, paste the token in Notifications › Channels, send the code to the bot and press Check | ⛔ blocked 2026-12-21: Telegram sign-up does not verify in Pakistan (owner). Owner chose Gmail e-mail instead (next row) |
| Your part: Gmail e-mail as your phone channel (owner choice 2026-12-21): app password, smtp.gmail.com 587, test e-mail; set *Approval needed* → E-mail: At once | ⛔ 2026-12-23: SMTPServerDisconnected on 587 and 465 (mail ports blocked on your PC or network) |
| Allow Gmail: e-mail through the Gmail API with Google sign-in, no mail ports (owner choice 2026-12-23, ADR-0052) | ✅ built |
| Your part: enable the Gmail API in your Google Cloud project, press Allow Gmail in Notifications › Channels › E-mail, check the test e-mail; *Approval needed* → E-mail: At once | ⛔ 2026-12-25: SERVICE_DISABLED: Gmail used YouTube's client, which is in another Google Cloud project (next row) |
| Gmail gets its own Google client and several Gmail accounts; tokens tied to their client ("Reconnect required"); clear Google error messages; database backup before every update (owner task 2026-12-25, ADR-0053). YouTube's sign-in unchanged | ✅ built |
| Your part: in Notifications › Channels › E-mail, enter the Google client for Gmail (Client ID, secret, project ID of the project where the Gmail API is on), press Connect a Gmail account for each address, check the test e-mails, choose the sender; *Approval needed* → E-mail: At once | ✅ 2026-12-25: Gmail connected, test e-mail arrived (owner). Optional: connect more accounts; press *Send every alert by e-mail at once* in What goes where |
| Your part (optional): the cs.semrs.com push address and key (the SEMRS side must accept the message format in ADR-0051) | ⬜ when you want |
| Your part: Phase 14 demo (a test message and an approval alert on a working channel) and reply "approved" | ✅ "approved" 2026-12-25 (Gmail e-mail) |

## Phase 15 — Security, testing & deployment hardening 🟡 started 2026-12-25
| Step | Status |
|---|---|
| Threat-model review and fixes | ✅ 2026-12-26 (step B, OAUTH_SECURITY §11): 0 critical/high; fixed: browser protection headers + page CSP, password before deleting a voice profile, database reach check (A30, doctor, `db-local-only`) |
| Your part (step B): run `tubeforge.ps1 db-local-only` once if Security posture or doctor shows "Database reach" WARN, then restart the PC | ⬜ after the update |
| Backups, key export, restore test | ✅ built 2026-12-25 (step A, ADR-0054): daily 03:00 PKT, Settings › Backups, key file, restore test, `tubeforge.ps1 backup/export-key/restore-test/restore` · 2026-12-26: main folder + checked extra copy (external drive), restore from either copy, found backups, `allow-restore-test`; folding sections, keep only the newest 5–20, Delete button |
| Gap fix (owner report 2026-12-26): own-voice clone pipeline, recording → applying | ✅ 2026-12-26 (ADR-0019 amendment): listen to every recording, remove a sample, never stuck at "Checking…" (no consent without the clone tools; a failed check returns to consent with the reason; record again / delete), `tubeforge.ps1 install-voice-clone`, Hear my cloned voice, Narrate these channels in my voice, Voice for this video (migration 0041) · 2026-12-26: a voice changed after the narration reaches the video (videos at Voice-over narrated again by themselves; past it: Narrate again in my voice) |
| Your part (voice): run `tubeforge.ps1 install-voice-clone`, then in My voice press "Record the consent again", read it; when Ready, hear the sample and tick your channels | ⬜ after the update |
| Full end-to-end test on the test channel | 🟡 C1 ✅ 2026-12-26: `tests/integration/test_full_pipeline.py` runs one video through every stage (idea → research → script → storyboard → visuals → narration → assembly → render → quality check → packaging → 5 final checks → approval → upload → scheduled private), owner gates through the API, stand-ins only for the AI, the web and YouTube · C2: your run ⬜ |
| Your part (step C): one video from idea to scheduled private on the test channel, following `docs/TEST_CHANNEL_RUN.md` | ⬜ now |
| Deployment guide verified on a clean Windows machine; installer (G5) | 🟡 2026-12-26 (step D): CI job "Windows — clean install following the deployment guide (timed)" follows the guide from the first command and restores from a backup + key file; DEPLOYMENT_GUIDE v1.1 corrected; G5 done · the green CI run confirms it |
| One-click installer `install-tubeforge.ps1` (asks before each program; Admin / team PC; new or move) + `tubeforge.ps1 move-out` (owner request 2026-12-26) | 🟡 built; the CI clean-install job runs it as a new PC and as a move · your check below |
| Your part (step D): on a second Windows user or spare PC, run move-out on the old PC, then the one-click installer ("Move from my old PC") | ⬜ |
| Performance tuning | ✅ 2026-12-27 (step E): heavy worker at below-normal priority; page-speed test with a busy database (`tests/integration/test_page_speed.py`, slowest 189 ms, limit 0.6 s); on Windows (CI clean install): idle 791 MB of 1.5 GB, pages 26–38 ms, benchmark in every job summary (VIDEO_PRODUCTION_SPEC §11) |
| Your part (step E): run `tubeforge.ps1 benchmark` once and send the table | ✅ 2026-12-27: final 0.17× real time (10-minute video ≈ 60 min), 877 MB free; recorded in VIDEO_PRODUCTION_SPEC §11 |
| Fix (owner report 2026-12-27): "no delete button to remove old rendered videos" | ✅ **Delete** on every old render (Render Manager and Video Studio), after a confirmation; the file leaves the disk; the final video, the preview waiting for review and running renders are kept (migration 0042) |
| Fix (owner report 2026-12-27): final stuck at "Waiting for free memory: 670 MB free, 2500 MB needed" | ✅ need lowered to the measured peak (1080p 1.2 GB, 720p 900 MB, preview 600 MB); the wait is at most 20 minutes, then it renders anyway |
| Your part (step A): download the key file to a USB stick, press Test restore once | 🟡 2026-12-27: key file on USB ✅ · Test restore ⬜ |
| Your part: none (a clean-machine check if you have one) | — |

## Phase 15S — Sound library: music moods, nature and ambience sounds 🟡 (owner request 2026-12-26; built 2026-12-27, your part open)
| Step | Status |
|---|---|
| S1 More music moods (TubeForge-made, several variations) | ✅ 17 moods × 3 variations (2026-12-27) |
| S2 Nature and ambience sounds, each separate (forest, birds, waterfall, rain, thunder, …) | ✅ 15 sounds + import with licence (2026-12-27) |
| S3 Layers per video and per scene, ducked under the narration | ✅ up to 8 layers, whole video or scenes; on an existing cut as a new version (2026-12-27) |
| S4 Automatic choice per channel style and per scene of the script | ✅ local rules; style suggested from the blueprint, owner saves it (2026-12-27) |
| S5 Sound studio: listen, add/remove per scene, volumes | ✅ Voiceover Studio › Sound studio for this video (2026-12-27) |
| Your part: pick a sound style per channel (Voiceover Studio › How this channel sounds); import any real recordings you want (with their licence) | ⬜ now |
| Open question: build before or after Phase 15T? | ✅ answered: 15S first (owner, 2026-12-27: "approved, 15S") |

## Phase 15T — Team edition: roles, worker PCs, onboarding ⬜ (ADR-0055, decided 2026-12-26; after Phase 15)
| Step | Status |
|---|---|
| T1 Roles and permission checks on one PC | ✅ Editor, Author, Subscriber; channels per person; Settings › Users and roles (2026-12-27) |
| T2 Admin key, PC-bound licences, `setup -Edition team` | ✅ PC code, signed licences, locked worker PC, Settings › Users › PC licences (2026-12-27) |
| T2b Only the owner's PC is an Admin PC (pinned Admin key); separate Admin / team installers and guides | ✅ (2026-12-27) |
| T2c New Admin PCs (C3: white label or a second business), opened by an Admin licence made only on C1; own name and logo; end date | ✅ (2026-12-27, D-18): Settings › Admin licences and Name and logo cards, install-new-admin-pc.ps1, C3 guide |
| T3 E-mail invitations and activation codes | ✅ (2026-12-28): Settings › Invitations: invite by Gmail, role and channels; one-time code (7 days); the e-mail is sent from your Gmail only when you press Send; the member's PC makes a reply code; paste it and the PC licence is made with no PC code typed; licences can be e-mailed too |
| T4 Tailscale hub link: activate, check-in, revoke, daily report | 🟡 my part done 2026-12-28 (Team hub on the Tailscale address only, signed reply → your press → the PC fetches its licence, check-in every 6 h, revoke and 7-day lock, last seen + version + counts; `install-tailscale`, `hub-firewall`); your part: a free Tailscale account and a try with a second PC |
| T5 Client portals: workers' own Gmail channels, you added as Owner, approve each channel; earnings in the admin panel | 🟡 my part done 2026-12-28 (Send for approval through the hub; Approve = connected here with your sign-in + your Owner tick; uploads only when approved (I-13); Remove; Read earnings on the Admin PC only; person profile with numbers, earnings, PC and work); your part: test users, Owner invites, Read earnings |
| T6 Admin and Team new-PC guides | ✅ (2026-12-29): C1, C2 and C3 guides and installers (2026-12-27); invitation steps (T3) and the hub way (T4) in both guides; every button, message and command in them checked against the app; new: a member's new PC or leaving the team (Admin PART D4, member STEP 8) and the team messages under "If something goes wrong" |
| T7 Full test on the test channel | 🟡 my part done 2026-12-29: the whole demo as one automatic test (invite → hub licence → make a video → approve the channel → revoke locks; a copied licence does not open); your checklist `docs/TEAM_TEST_T7.md` (Guides › "TubeForge - Team test (T7).txt"); your part: the real try on two PCs and the test channel. Done so far (2026-12-31): invitation e-mailed to the Author; the Author signed in on the Admin PC and the sidebar shows only what an Author may use. Waiting for the second PC |
| Your part: a free Tailscale account; workers add your Google account as Owner of their channels; their Gmail as test users of your Google client | ⬜ (T4 and T5 are built: ADMIN_PC_GUIDE PART D2 and D3) |

## Phase 16 — Launch & monitoring 🟡 started 2027-01-01 (owner: "start next phase")
| Step | Status |
|---|---|
| Real channel live (Private-only ON → OFF after 3 tests) | ⬜ your part, after the test-channel run (Phase 12 demo / Phase 15 step C2); the 3-test rule is already enforced (Phase 4) |
| Publishing kill switch button (owner: "Yes add the button", 2027-01-01) | ✅ **Stop uploads** / **Let uploads run again** (password) on the Upload Manager |
| Runbooks | ✅ step A (2027-01-01): `docs/runbooks/` (re-auth, quota, failed upload, provider limit, disk full, Emergency Stop, restore), one file in Guides on the Admin PC; every screen label checked against the app by a test |
| Monitoring and weekly review | ✅ step B (2027-01-01): **Audit & Security › Weekly health** (last 7 or 30 days, each goal Good / Look at / Fix now / Not yet, with what to do) and a Monday 09:10 notification "Weekly health: …" |
| 30-day launch review | ⬜ step C: launch date = Private-only turned off on the real channel; the 30-day report against PRD §8 and your SEMI-AUTO decision recorded |
| Your part: none listed (your approvals at each publish) | — |

## After completion — White-label selling (not scheduled) ⬜
| Step | Status |
|---|---|
| Product site, white-label pages, live demo (`tubeforge.semrs.com`) | ✅ |
| Licence decision for future versions (repository public under MIT today) | ⬜ (your decision) |
| "TubeForge" trademark check | ⬜ (your part) |
| Branding settings, licence key, Windows installer, payments, end-user licence agreement, support | ⬜ |
| Hosted online version (SaaS) | ⛔ not planned: needs a paid VPS, Google verification and its own ADR |
| Hosting on Vercel's free plan | ⛔ its free plan forbids commercial use |
