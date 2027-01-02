# Frontend Specification

**Version:** 1.0 (approved at C4, 2026-11-08) · **Date:** 2026-11-08
**Stack:** Vite + React + TypeScript (strict) + React Router + TanStack Query/Table + Tailwind (ADR-0006). Hand-built components, inline SVG icons and charts, CSS motion and our own Lottie animations replace shadcn/ui and Recharts (ADR-0023). Served by FastAPI at `http://127.0.0.1:8765`.
**API:** `BACKEND_SPECIFICATION.md` (typed client generated from OpenAPI) · **Permissions:** `OAUTH_SECURITY.md` §3

---

## 0. Global design

### 0.1 App shell
- **Desktop (≥ 1024 px):** collapsible left sidebar (grouped nav), top bar, content area. Max content width 1440 px.
- **Tablet (640–1023 px):** sidebar collapses to icons.
- **Mobile (< 640 px):** bottom tab bar (Home, Approvals, Projects, Notifications, More) and a drawer for everything else.
- **Buttons (owner, 2026-12-06):** every button on every page is 3D (`.tf-btn-3d` in `styles.css`). It sits on a solid **shadow bar** in a darker shade of its own colour (purple, red or grey) with a soft floor shadow, and **floats** gently up and down (3 px, about 3 s, neighbours out of step). Hover lifts it and stops the float; a click presses it down onto the bar. Borderless buttons (tabs, menus, links-as-buttons, list rows, table sort) use a thinner bar (`.tf-btn-soft`). The browser's "Choose file" button has the same look. **Pickers** (every dropdown: channel, project, visual template, theme and the rest) sit on the same bar and float; pointing at one or opening it holds it still. Tick boxes and round options get the accent colour and a small edge (no float). In dark mode the grey bar is lighter (`--tf-bar-neutral`) so it shows on the dark background. The **notification bell** is a shining dark yellow (gold): `--tf-bell` #b07d00 on light, #f2b705 on dark, with a soft glow that brightens briefly every few seconds (still with "reduce motion"). Disabled buttons are flat and still. With the computer's "reduce motion" setting there is no float and no movement (Playwright runs with it, so clicks see still buttons).
- **Top bar (always visible on every page):**
  - 🔴 **Emergency Stop** button. A red outlined button; when active it is solid red with "STOPPED". Pressing it opens a confirm dialog with an optional reason field (target < 2 clicks). Clearing it needs re-authentication.
  - **Global search** (`Ctrl+K`): searches channels, ideas, projects, assets and notifications.
  - **Channel switcher** with a **mode badge** (MANUAL / SEMI / AUTO) and a **Private-only badge** for the selected channel.
  - **Quota/usage meter**: a mini bar for the YouTube DEFAULT bucket plus the highest free-tier usage %. Click → Cost & Usage.
  - **Notification bell** with unread count.
  - User menu.
- **Global banners** (stacked, dismissible only where noted):
  - Emergency Stop active (not dismissible).
  - Publishing kill switch active.
  - Private-only mode ON for the selected channel ("Uploads stay private; you publish in YouTube Studio").
  - Token expiring within 24 h or NEEDS_REAUTH.
  - Backend offline.
  - Re-verification overdue.

### 0.2 Navigation groups
| Group | Pages |
|---|---|
| Home | 1 Overview · 33 Pipeline |
| Discover | 2 Channel Discovery · 5 Niche Research · 6 Trend Intelligence · 7 Competitor Research |
| Channels | 3 Channel Manager · 4 Onboarding · 8 Branding Studio · 32 Channel Trending |
| Create | 9 Idea Generator · 10 Content Calendar · 11 Script Studio · 12 Storyboard · 13 Video Studio · 14 Visual Assets · 15 Voiceover · 16 Thumbnails · 17 SEO · 18 Captions |
| Publish | 19 Render Manager · 20 Upload Manager · 21 Scheduler · 22 Approval Center |
| Grow | 23 Analytics · 24 Growth & Optimization |
| Library | 25 Asset Library |
| Control | 26 Cost & Usage · 27 Notifications · 28 Agent Control · 29 Copyright & Policy · 30 Audit & Security · 31 Settings |

Project-scoped pages (11–18) share a **Project header**: title, channel, format, state stepper (from WORKFLOW_STATE_MACHINE), allowed commands as buttons (computed by the API), and blocking-guard hints.

### 0.3 Standard states (every page implements all four)
| State | Pattern |
|---|---|
| **Empty** | Illustration-free card: one-sentence explanation + primary action + link to help |
| **Loading** | Skeletons that match the layout. Show them after 150 ms. Never a blank page. |
| **Error** | problem+json `title`/`detail` shown in plain language, plus `code` and `request_id` in a details toggle. Retry button. For 409 GUARD_FAILED, list each failed guard with a link to fix it. |
| **Success** | Toast (4 s) for actions. Inline "saved" indicators for forms. SSE-driven live updates without full reload. |

### 0.4 Cross-cutting behaviour
- **Forms:** react-hook-form + zod schemas generated from the OpenAPI/JSON Schemas. Server errors are mapped to fields. Unsaved-changes guard on navigation. Optimistic locking via `If-Match`; on 412, show a merge/reload dialog.
- **Idempotency:** each command button generates an `Idempotency-Key` on first click and is disabled until the response arrives (no double submits).
- **Step-up (re-auth):** a 403 `REAUTH_REQUIRED` opens a password/TOTP modal, then retries the request automatically.
- **Real-time:** a single SSE connection (`/events/stream`) feeds TanStack Query cache invalidation by entity type.
- **Accessibility:** WCAG 2.2 AA. Keyboard reachable. Focus rings. ARIA live region for toasts and progress. Colour never the only signal (badges have icons and text). Contrast checked in CI with axe.
- **Theming:** light/dark/system. Design tokens in CSS variables.
- **i18n:** all strings in `apps/web/src/i18n/en.json` (English UI v1). Content fields support RTL (`dir="auto"`) for Urdu.
- **Time display:** owner timezone (Asia/Karachi) by default. YouTube quota reset shown in both PT and PKT. Schedules show PKT and the channel's audience timezone.
- **Safety copy:** pages that show scores or analytics carry the note "Estimates with sources — not a promise of views or earnings."
- **Tables:** TanStack Table with server-side sort/filter/pagination (cursor), column visibility, CSV export where noted, sticky header, 50 rows per page.

### 0.5 Route permissions
The router reads `/auth/me` permissions. Pages the user can't view show a 403 page. Action buttons the user can't use are hidden (not just disabled), except approval buttons, which are shown disabled with a tooltip explaining who can approve.

---

## 1. Overview Dashboard

| Item | Specification |
|---|---|
| **Route** | `/` |
| **Purpose** | At-a-glance status of all channels, pipeline, approvals, quota, usage and alerts. |
| **Layout — desktop** | 12-col grid: KPI row (channels active, projects in progress, pending approvals, quota today, free-tier usage peak); Pipeline board (counts per state, click → Projects filtered); Pending approvals list (top 5); Alerts (critical first); Upcoming schedule (7 days); Recent activity feed. |
| **Layout — mobile** | Single column; KPI row becomes horizontal scroll cards; pipeline as collapsible list. |
| **Components** | StatTile, PipelineBoard, ApprovalList, AlertList, ScheduleList, ActivityFeed, QuotaMeter, UsageMeter |
| **Forms & validation** | None. |
| **Buttons & actions** | Open approval · Open project · Open alert target · Refresh. |
| **Tables** | Recent activity (time, actor, action, entity) — 20 rows, link to Audit Center. |
| **API calls** | GET /dashboard/overview |
| **Real-time events** | state.changed, approval.requested, notification.created, quota.updated, usage.updated, control.changed |
| **Permissions** | dashboard.view (all roles) |
| **Empty state** | No channels yet → hero card 'Start with Channel Discovery or add an existing channel' + two buttons. |
| **Loading state** | Skeleton tiles and list rows (no spinners over 300 ms without skeleton). |
| **Error state** | Inline error card per widget with Retry; global banner if API offline. |
| **Success state** | Live counters update; toast for new approvals. |

## 2. Channel Discovery

| Item | Specification |
|---|---|
| **Route** | `/discovery` |
| **Purpose** | Run niche discovery and compare opportunity candidates with transparent scores and evidence. |
| **Layout — desktop** | Left: 'New discovery' form card. Right: Reports list. Report detail: candidates table + side panel with criteria breakdown (value × weight, evidence links, confidence), inauthentic-risk and hardware-difficulty badges, weight sliders (live re-score). |
| **Layout — mobile** | Form full width; candidates as cards; criteria panel as bottom sheet. |
| **Components** | DiscoveryForm, ReportList, CandidateTable, CriteriaBreakdown, WeightSliders, EvidenceList, RiskBadge |
| **Forms & validation** | Discovery form: languages (multi-select of en/es/fr/de/ur, ≥1), interests (tags, ≤10, each ≤40 chars), avoid niches (tags), weight profile (select). Weight sliders: 0–10 each, normalised. |
| **Buttons & actions** | Run discovery (⚙ job) · Shortlist · Dismiss · Generate blueprint (→ Branding Studio) · Save weight profile. |
| **Tables** | Candidates: name, language, opportunity score (sortable), inauthentic risk, difficulty, confidence, status; filters: status, risk, language. |
| **API calls** | POST /niches/reports, GET /niches/reports/{id}, POST /niches/rescore, POST /niches/candidates/{id}/commands/*, GET/POST /niches/weight-profiles, POST /strategies |
| **Real-time events** | job.progress, job.finished |
| **Permissions** | research.view; run/shortlist research.run; blueprint strategy.manage |
| **Empty state** | No reports → explainer of how scoring works (no YouTube aggregation, ADR-0015) + 'Run first discovery'. |
| **Loading state** | Report running → progress bar with stage names (fetch sources, analyse, score). |
| **Error state** | Job failed → reason + 'Retry'; source blocked → link to Settings › Research sources. |
| **Success state** | Candidates appear; banner: 'Scores are estimates with sources — not a promise of earnings.' |

**Build tab (owner request 2026-11-16, Phase 7 step D).** The page has two tabs: **Run discovery** (everything above) and **Build**.
- **What the owner enters:** the niche (2–80 characters), an optional summary, the language, optional originality angles (≤ 5), optional notes, and the channel. The channel is one of:
  - a **new channel**, with the owner's own name or "Let TubeForge suggest channel names" (A07 proposes 10 names in the blueprint);
  - a **channel I already have**, picked from Channel Manager, for channels onboarded without discovery.
- **Build blueprint** calls `POST /niches/build` and queues the blueprint at once. The niche shows as "Added by you · not scored".
- **Approval:** the Branding Studio approve dialog is prefilled from these choices.

## 3. Channel Manager

| Item | Specification |
|---|---|
| **Route** | `/channels` |
| **Purpose** | List and manage all channels: state, mode, private-only, token health, caps. |
| **Layout — desktop** | Table of channels + detail drawer (overview, publishing rules, mode, kill switch, voice config summary, OAuth health, danger zone). |
| **Layout — mobile** | Cards per channel; drawer becomes full screen. |
| **Components** | ChannelTable, ChannelDrawer, ModeSwitcher (2-step), PrivateOnlyToggle, TokenHealthBadge, PublishingRulesForm, DangerZone |
| **Forms & validation** | Publishing rules: max long/day (0–5), long/week (0–21), shorts/day (0–10), min originality (0–100), min audit scores per type (0–100), allowed/blocked topics (tags), max stock share (0–100 %), block high inauthentic risk in MANUAL (bool). Channel edit: name (1–80), audience timezone (IANA select), local-only (bool), monetised (bool). |
| **Buttons & actions** | Add channel · Pause/Resume · Change mode (2-step + re-auth) · Private-only on/off (re-auth) · Accept auto-publish rules (shows rules diff, re-auth) · Kill switch · Disconnect & delete data (re-auth) · Delete channel. |
| **Tables** | Channels: name, language, state, mode, private-only, token status (expiry hint), projects in progress, last upload; sort by name/state/last upload. |
| **API calls** | GET/POST/PATCH /channels, POST /channels/{id}/commands/*, /mode, /private-only, GET/PUT /publishing-rules, accept-auto-rules, /oauth/health, POST /system/kill-switches |
| **Real-time events** | state.changed, channel.health, control.changed |
| **Permissions** | channel.view; edits channel.manage; mode/private-only channel.mode (owner) |
| **Empty state** | No channels → 'Create from a blueprint' or 'Add existing channel'. |
| **Loading state** | Table skeleton. |
| **Error state** | Row-level error badge (e.g. NEEDS_REAUTH → 'Re-authorise' button). |
| **Success state** | Toasts for saves; mode badge updates everywhere. |

## 4. Channel Onboarding

| Item | Specification |
|---|---|
| **Route** | `/channels/:id/onboarding` |
| **Purpose** | Guided manual channel creation, Google Cloud/OAuth setup, connection, identity confirmation and test upload. |
| **Layout — desktop** | Stepper (11 steps from onboarding_steps; step 4 "Logo, banner and description" shows the picked channel art with Download, the description with Copy, and the YouTube Studio clicks — owner request 2026-12-19) with instructions, official help links, screenshots placeholders; right panel shows status and what is still missing. |
| **Layout — mobile** | Vertical stepper, one step per screen. |
| **Components** | OnboardingStepper, StepInstructions, OAuthClientForm, ConnectButton, IdentityConfirmCard, PrivacyPolicyChecklist, TestUploadCard |
| **Forms & validation** | OAuth client: label (1–60), client ID (regex '^[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com$'), client secret (optional, write-only). Privacy policy URL (https, must be reachable — checked server-side). Step notes (≤500). |
| **Buttons & actions** | Mark step done/skip · Register OAuth client · Connect with Google (opens consent) · Confirm channel identity · Run test private upload · Finish (→ ACTIVE when guards met). |
| **Tables** | None (stepper). |
| **API calls** | GET /channels/{id}/onboarding, PATCH steps, POST /oauth/clients, POST /oauth/youtube/start, POST /channels/{id}/oauth/confirm-identity, POST /channels/{id}/test-upload |
| **Real-time events** | state.changed, job.progress (test upload), channel.health |
| **Permissions** | oauth.manage, channel.manage (owner) |
| **Empty state** | N/A (always has steps). |
| **Loading state** | Waiting for Google callback → 'Complete sign-in in the browser tab…' with cancel. |
| **Error state** | OAuth error (denied, wrong account, scope missing) → explanation + retry; identity mismatch → 'This is not the channel you selected'. |
| **Success state** | Green check per step; final 'Channel is ACTIVE (Private-only ON)'. Warning card: 'Testing mode: re-authorise every 7 days' with guide link. |

## 5. Niche Research

| Item | Specification |
|---|---|
| **Route** | `/research/niches/:candidateId` |
| **Purpose** | Deep dive into one niche: evidence, sources, audience notes, risks, keyword evidence. |
| **Layout — desktop** | Header (score, risks) + tabs: Evidence, Audience, Content pillars draft, Risks & policy, Keywords. |
| **Layout — mobile** | Tabs become segmented control; evidence as list. |
| **Components** | EvidenceTable, SourceCard, RiskList, KeywordEvidenceTable |
| **Forms & validation** | Keyword add: phrase (1–80), language. |
| **Buttons & actions** | Shortlist · Dismiss · Add keyword · Generate blueprint. |
| **Tables** | Evidence: criterion, source (domain), quote/snippet, fetched at, confidence. Keywords: phrase, evidence count, notes. |
| **API calls** | GET /niches/candidates/{id}, /channels/{id}/keywords |
| **Real-time events** | — |
| **Permissions** | research.view |
| **Empty state** | No evidence (should not happen) → 'Re-run analysis'. |
| **Loading state** | Skeleton. |
| **Error state** | Source unavailable → marked 'expired' with refresh option. |
| **Success state** | — |

## 6. Trend Intelligence

| Item | Specification |
|---|---|
| **Route** | `/trends` |
| **Purpose** | Rising topics per channel from permitted sources, with expiry and confidence. |
| **Layout — desktop** | Channel selector; trend cards grid (topic, summary, sources, strength, confidence, expires in); filters. |
| **Layout — mobile** | Single column cards. |
| **Components** | TrendCard, SourceChips, ConfidenceBadge, ExpiryCountdown |
| **Forms & validation** | Scan options: channel (required). |
| **Buttons & actions** | Scan now (⚙) · Dismiss · Turn into idea. |
| **Tables** | Optional table view: topic, strength, confidence, detected, expires, status. |
| **API calls** | GET /trends, POST /trends/scan, POST /trends/{id}/commands/* |
| **Real-time events** | job.progress, job.finished |
| **Permissions** | research.view; actions research.run |
| **Empty state** | No trends → 'Run a scan' + note on which sources are enabled (link to Settings › Research sources). |
| **Loading state** | Card skeletons. |
| **Error state** | Source failures listed per source; partial results still shown. |
| **Success state** | New trends highlighted; 'Turned into idea' toast with link. |

## 7. Competitor Research

| Item | Specification |
|---|---|
| **Route** | `/research/lookup` |
| **Purpose** | Owner-initiated lookup of ONE public channel/video at a time (Developer-Policy compliant, ADR-0015). |
| **Layout — desktop** | Lookup form (kind + query) → result card (public metadata of that single item); recent lookups list (not combined). Permanent info banner explaining the no-aggregation rule and 30-day cache. |
| **Layout — mobile** | Form then card. |
| **Components** | LookupForm, ChannelInfoCard, VideoInfoCard, PolicyBanner, QuotaCostHint |
| **Forms & validation** | Kind (CHANNEL|VIDEO|SEARCH), query (1–200; channel ID 'UC…', @handle, video ID/URL). SEARCH shows 'uses 1 of 100 daily searches (research share 30)'. |
| **Buttons & actions** | Look up · Attach to project as reference note · Open on YouTube (external link). |
| **Tables** | Recent lookups: kind, query, fetched, expires (no aggregated columns). |
| **API calls** | POST /lookups/youtube, GET /lookups/youtube |
| **Real-time events** | quota.updated |
| **Permissions** | research.lookup |
| **Empty state** | No lookups → explanation + example queries. |
| **Loading state** | Spinner on the result card (single call). |
| **Error state** | Quota wait → 'Search quota used — resets at HH:MM PKT'; not found. |
| **Success state** | Result card; cached badge with expiry date. |

## 8. Channel Branding Studio

| Item | Specification |
|---|---|
| **Route** | `/strategies/:id` |
| **Purpose** | View/edit the channel blueprint (names, description, brand identity, logo/banner briefs, positioning, audience, pillars, formats, 30-day calendar, 50 ideas, risks). |
| **Layout — desktop** | Section navigation left; editable sections right; version selector; approval bar. |
| **Layout — mobile** | Accordion sections. |
| **Components** | BlueprintEditor (JSON-schema form), VersionSelector, NameIdeasList (with 'check availability manually' note), BrandPalettePreview, CalendarPreview, IdeaListPreview |
| **Forms & validation** | All blueprint fields per channel_blueprint.json (e.g. description ≤1000, pillars 3–7, each idea title ≤100). |
| **Buttons & actions** | Save (new version) · Propose · Approve (creates channel) · Reject · Regenerate section (⚙). |
| **Tables** | Ideas (50): title, format, pillar. |
| **API calls** | GET/PATCH /strategies/{id}, POST /strategies/{id}/commands/* |
| **Real-time events** | job.finished |
| **Permissions** | strategy.view; edit/approve strategy.manage |
| **Empty state** | Generating → section placeholders. |
| **Loading state** | Skeleton per section. |
| **Error state** | Schema validation errors inline per field. |
| **Success state** | Approved → 'Channel created — continue to onboarding'. |

**Approve options (Phase 7 step D).** The approve dialog offers:
- **New channel:** the name, prefilled with the owner's Build name or A07's first idea; the test-channel box; creates the channel and opens onboarding.
- **A channel I already have:** attaches the blueprint to that channel and opens its Idea Generator. The channel keeps its name and YouTube connection, and its earlier blueprint is superseded.

## 9. Idea Generator

| Item | Specification |
|---|---|
| **Route** | `/channels/:id/ideas` |
| **Purpose** | Backlog of ideas with similarity warnings; generate, edit, shortlist, approve. |
| **Layout — desktop** | Toolbar (generate, filters, search) + Kanban columns (Suggested, Shortlisted, Scheduled, Approved) or table toggle. |
| **Layout — mobile** | List with state filter chips. |
| **Components** | IdeaCard (similarity badge), IdeaForm, GenerateDialog, KanbanBoard |
| **Forms & validation** | Idea: title (1–100), angle (1–500), target viewer (≤200), format (LONG|SHORT), pillar (select), originality notes (≤1000). Generate: count (1–20), format, pillar. |
| **Buttons & actions** | Generate (⚙) · New idea · Shortlist · Schedule (date picker) · Approve (→ project; blocked if similarity ≥ threshold unless override reason) · Discard. |
| **Tables** | Table: title, format, pillar, similarity, source, state, calendar date; sort/filter. |
| **API calls** | GET/POST /channels/{id}/ideas, POST generate, PATCH /ideas/{id}, POST /ideas/{id}/commands/* |
| **Real-time events** | job.finished, state.changed |
| **Permissions** | content.view; edit content.edit; approve content.approve |
| **Empty state** | No ideas → 'Generate ideas from your blueprint' or 'Add your own idea'. |
| **Loading state** | Card skeletons. |
| **Error state** | Generation failed (quota) → wait time + fallback provider info. |
| **Success state** | New ideas animate in; similarity warnings shown in amber. |

**Implemented in Phase 7 step D:**
- **Layout:** cards in a two-column grid with state filter buttons; the Kanban view is deferred.
- **Each card shows:** the packaging promise, the owner prompt, and the similarity badges ("Same as …": approval needs a reason of ≥ 20 characters; "Maybe the same idea …": a hint).
- **Generate** is a queued job.
- **Channels without a blueprint** see a hint linking to Discovery › Build. Ideas there use one general pillar.

**Clear next step (owner report 2026-12-08):** a new idea used to offer only Shortlist and Discard, so there was no visible way to start research.
- A **"How an idea becomes a video"** box lists the four steps: generate, Start this video, approve the research in Script Studio, review the script.
- A suggested idea has a primary **Start this video** button. It sends the idea's two owner commands, `shortlist` then `approve`, with all their checks. That creates the project, queues research and opens Script Studio. A possible repeat stops after Shortlist and asks for the reason first.
- The other buttons read **Shortlist (decide later)** and **Approve and start research**.
- Every card shows its **Next:** line, and **Open the project** is a button.
- After **Generate ideas**, the list refreshes every 5 s for 3 minutes, with a "Writing your ideas…" line.

## 10. Content Calendar

| Item | Specification |
|---|---|
| **Route** | `/calendar` |
| **Purpose** | Month/week view of planned ideas, projects in production and scheduled releases across channels. |
| **Layout — desktop** | Month grid with channel colour coding; side list of unscheduled shortlisted ideas (drag onto days). Caps indicator per day. |
| **Layout — mobile** | Agenda list view. |
| **Components** | CalendarGrid, DraggableIdea, CapIndicator, ChannelLegend |
| **Forms & validation** | Date change via drag or date picker. |
| **Buttons & actions** | Drag to schedule · Open item · Filter channels. |
| **Tables** | Agenda: date, channel, title, state. |
| **API calls** | GET /calendar, PATCH /calendar/items/{id} |
| **Real-time events** | state.changed |
| **Permissions** | content.view; edit content.edit |
| **Empty state** | Empty month → 'Drag shortlisted ideas here'. |
| **Loading state** | Grid skeleton. |
| **Error state** | Drop rejected (cap exceeded) → toast with reason. |
| **Success state** | Item moved; caps recalculated. |

**Implemented in Phase 7 step D:**
- **Layout:** month grid (Monday first), with an "All channels" toggle.
- **Moving an item:** drag it to a day, or set its date (keyboard accessible).
- **Item links:** each item links to its project's Script Studio or to the channel's ideas.
- **Deferred:** caps per day and the side list of unscheduled ideas.

## 11. Script Studio

| Item | Specification |
|---|---|
| **Route** | `/projects/:id/script` |
| **Purpose** | Edit AI-drafted script with versions, fact-check results and owner value-add fields. |
| **Layout — desktop** | Three panes: outline (hook/sections/CTA) · editor (rich text, word count, est. duration) · right panel tabs: Fact-check claims, Research brief, Value-add, Versions/diff. |
| **Layout — mobile** | Editor full screen; panels as bottom sheet tabs. |
| **Components** | ScriptEditor, ClaimList (verdict colours), ResearchBriefViewer, ValueAddForm, VersionDiff, DurationEstimator |
| **Forms & validation** | Script body (sections ≥1; hook ≤ 60 words recommended; SHORT total ≤ 180 s est.). Value-add: opinion, experience, data, examples (each ≤ 2000), owner voice (NONE|RECORDED|CLONE), owner footage/photos (bool). Claim override reason (≥20). |
| **Buttons & actions** | Save version · Regenerate section (⚙) · Run fact-check (⚙) · Override claim · Approve research / Approve script (gate) · Request changes. |
| **Tables** | Claims: claim, verdict, sources, explanation, override. |
| **API calls** | GET /projects/{id}, script/versions, /diff, POST script/versions, regenerate, GET claims, POST /claims/{id}/override, GET/PUT value-add, POST commands approve-script |
| **Real-time events** | job.progress, job.finished, state.changed |
| **Permissions** | content.view; edit content.edit; approve content.approve |
| **Empty state** | No script yet → 'Script is being written…' progress or 'Start scripting'. |
| **Loading state** | Editor skeleton. |
| **Error state** | Contradicted claims block approval → list with links; version conflict → merge dialog. |
| **Success state** | Version saved toast; value-add score shown. |

**Implemented in Phase 7 step D:**
- **Header:** state stepper; live gate checks (`ProjectOut.checks`); command buttons from `allowed_commands`.
- **Your parts (optional, ADR-0032):** one box per empty `[[OWNER: …]]` place.
  - Each place has the prompt, a free-text box, and **Suggest 3 options**, then a pick list (Your sentence / Ask viewers / General line).
  - A pick fills the box and can be edited. **Put my words in** stays disabled while a `___` blank remains.
  - **Put my words in** and **Remove my empty parts** each save a new version.
  - **Suggestions** list the lifted prompts.
  - In STORYBOARDING, a version with empty parts shows a notice and **Reopen the script**.
  - "Your own value" is marked optional.
- **Research:** the research brief with open questions; claims for the brief and the shown version, with verdict badges and source links. Contradicted and unsupported claims can be accepted with a reason.
- **Script:**
  - a hook timer (10–15 s long form, ≤ 3 s Shorts) and a timeline with re-hook markers;
  - the craft findings;
  - a section editor that saves a new version, with a fact-check status badge;
  - a diff against an earlier version;
  - **New draft**, with the owner's instruction.
- **Value-add** form with its score.
- **Menu:** the link opens `/projects`, the list of the selected channel's projects.

## 12. Storyboard Studio

| Item | Specification |
|---|---|
| **Route** | `/projects/:id/storyboard` |
| **Purpose** | Scene list with narration, visual instruction, on-screen text, durations. |
| **Built (Phase 8 step B)** | Real API. Scene cards: Hook / Pattern interrupt badges, seconds, narration (read-only: the locked script word for word; to change words, reopen the script), editable visual idea, on-screen text and style; **Save as a new version**; total vs target; **Make the storyboard again** at the storyboard station; live job bar. Reorder, add and remove scenes are not offered (the narration must stay the script in order). |
| **Layout — desktop** | Scene table/cards with drag reorder; scene detail panel; total duration vs target. |
| **Layout — mobile** | Scene cards stacked. |
| **Components** | SceneList (sortable), SceneEditor, DurationBar |
| **Forms & validation** | Scene: narration (1–2000), visual instruction (1–1000), on-screen text (≤120), duration (0.5–120 s), style (select). |
| **Buttons & actions** | Add/remove/reorder scene · Regenerate scene (⚙) · Save (new version). |
| **Tables** | Scenes: #, narration excerpt, visual, duration. |
| **API calls** | GET/PUT /projects/{id}/storyboard, POST scenes/{id}/regenerate |
| **Real-time events** | job.finished |
| **Permissions** | content.view; edit content.edit |
| **Empty state** | Not generated → progress or 'Generate storyboard'. |
| **Loading state** | Skeleton cards. |
| **Error state** | Duration mismatch warning (> ±10 % of target). |
| **Success state** | Saved toast. |

## 13. AI Video Studio

| Item | Specification |
|---|---|
| **Route** | `/projects/:id/studio` |
| **Purpose** | Timeline editor with proxy preview; assemble, adjust, approve rough cut. |
| **Built (Phase 9 step D)** | Real API (`GET /projects/{id}/timeline`, `/projects/{id}/renders`). A hint for each project state; the cut's version, scene count and length; the assembly progress and any problems. The **final video** (up to 2) and the **preview** are shown with a player, render progress, Start now / Cancel / Render again and the quality report: score, each finding with its evidence and how to fix it, and the overrides. **Accept and continue** needs a reason of at least 20 characters and your password, and is offered only for warnings. Per scene: the narration, the transition in, the picture motion and the on-screen text → `POST timeline/edits` (a new cut and a new preview). **Tell the editor what to change** → `POST timeline/instruction` (A17). Buttons: Render the preview again · Approve the cut · Ask for changes to the cut · Render the final again · **Back to the cut** (`choose-fix-path`, target `cut`). **Gap G7 (2026-12-13, ADR-0041):** each scene shows how many pictures it has; the card **Pictures and captions** has *More pictures for long scenes* (`POST timeline/shots`, a job, then a new cut) and *Show captions on the video* (`set_captions` edit); in PACKAGING **Back to the cut** (`reopen-cut`). **Do this video first (owner request 2027-01-02, migration 0051):** in the header, *Do this video first* (`POST /projects/{id}/first {first: true}`) puts this video's waiting jobs at the front of the workers' line (queue priority 10, also for its later jobs); one video at a time (choosing another moves the first one back); a **Goes first** badge; *Back to the normal order* undoes it; it ends by itself at the final approval, a cancel or an archive; hidden once nothing is left to make (409 `NOTHING_TO_MAKE`). The heavy worker still makes one voice-over, cut or render at a time. The multi-track timeline and clip inspector are not built yet. |
| **Built (Phase 9 step E)** | **Edit in another app** card (cut review and packaging): a picker of the editors turned on in Settings, or a link to Settings when none is on → *Hand it over*. While editing: the hand-off folder and `return` folder paths, *Open the app and folder again* (PC apps), the website link (web apps) or copy instructions (phone apps), the app's licence note, *Stop and go back*, an upload for the export, the returned files (files still being saved cannot be chosen), and the declaration form (file, app, plan, AI content, library items with licences, licence proof, confirm) → *Bring it back and check it*. The flagged library of the app is named, and a blocked item is explained. Render cards show *Edited in X* and *The project's video*; in packaging *Use TubeForge's own final video* switches back. **Settings › External editors**: each app with on/off (password asked), type, video/pictures, free-plan watermark, licence notes, `.exe` path or website, and *Another app*. |
| **Layout — desktop** | Top: preview player (proxy). Bottom: multi-track timeline (video, overlays/text, narration, music, SFX, captions). Right: inspector for selected clip (in/out, effect, transition, text style). Toolbar: assemble, render proxy, approve cut. |
| **Layout — mobile** | Preview + read-only timeline summary; editing recommended on desktop (banner). |
| **Components** | PreviewPlayer, Timeline (tracks, clips, playhead, zoom), ClipInspector, AssetPicker, RenderProgress |
| **Forms & validation** | Clip in/out (≥0, ≤asset duration), transition (none|cut|fade|slide, 0–2 s), Ken Burns params, text style (font from licensed list, size, colour with contrast check), music volume (−40–0 dB, ducking on/off). |
| **Buttons & actions** | Auto-assemble (⚙) · Add asset · Save timeline (version) · Render proxy (⚙) · Approve cut (gate) · Request changes · **Edit with… ▾** (picker, ADR-0021): *Built-in (default)* plus every external editor enabled in Settings (Canva, CapCut, InShot, Filmora, DaVinci Resolve, Kdenlive, Shotcut, OpenShot, Premiere Pro, Other…). Choosing one opens the hand-off dialog (folder path, Open folder, Launch app / Open website, mobile copy instructions), then the **Return dialog**: drop the exported file + mandatory declaration (app & plan, library assets used with licences, AI content added). A licence warning is shown for CapCut library music and Canva Popular Music on monetised channels. |
| **Tables** | None (timeline). |
| **API calls** | GET/PUT /projects/{id}/timeline, POST timeline/assemble, POST renders {PROXY}, POST commands approve-cut |
| **Real-time events** | job.progress (render), job.finished |
| **Permissions** | content.view; edit content.edit; approve content.approve |
| **Empty state** | No timeline → 'Auto-assemble from storyboard'. |
| **Loading state** | Timeline skeleton; proxy rendering progress overlay on player. |
| **Error state** | Assets without rights highlighted red; save blocked with list. |
| **Success state** | Proxy ready → plays; 'Cut approved' badge. |

## 14. Image & Visual Asset Studio

| Item | Specification |
|---|---|
| **Route** | `/projects/:id/visuals` |
| **Purpose** | Create/assign visuals per scene: procedural graphics, charts, kinetic text, owner media, CC0, stock import. |
| **Built (Phase 8 step B)** | Real API (`GET /projects/{id}/storyboard`). Per scene: the drawn picture, template and treatment, why TubeForge changed the suggestion, the research claims behind chart numbers, stock search ideas (nothing is bought), **Rights record ✓**; **Change the picture**: pick a template (media templates shown, disabled until uploads in step D) and fill its fields → `PUT scenes/{id}/visual`; **Make the visuals again**. **Step D3:** the photo/clip templates open **Your photo or clip, with its rights**: where it is from (my own / licensed with licence name, page, commercial use / CC0 / public domain with the page), credit, caption, a confirmation, then the file; the scene is drawn from it. Free stock arrives with D4. |
| **Layout — desktop** | Scene list left; per-scene visual options right (generated procedural variants, uploads, stock search tab). |
| **Layout — mobile** | Scene by scene wizard. |
| **Components** | SceneVisualPicker, ProceduralTemplateGallery, UploadDropzone, StockSearchPanel, RightsStatusBadge |
| **Forms & validation** | Procedural style (select), chart data (CSV paste, validated), text overlay (≤120). |
| **Buttons & actions** | Generate visuals (⚙) · Upload own media · Search/import stock (if enabled) · Assign to scene. |
| **Tables** | Per scene: assigned asset, origin, rights status. |
| **API calls** | POST /projects/{id}/visuals/generate, POST /assets, POST scenes/{id}/assign-asset, GET /stock/search, POST /stock/import |
| **Real-time events** | job.finished |
| **Permissions** | content.edit |
| **Empty state** | No visuals → template gallery suggestions. |
| **Loading state** | Thumbnails skeleton. |
| **Error state** | Licence blocked (editorial/NC on monetised channel) → explanation. |
| **Success state** | Scene marked complete. |

## 15. Voiceover Studio

| Item | Specification |
|---|---|
| **Route** | `/projects/:id/voice` |
| **Purpose** | Produce narration per scene: record own voice, use own voice clone, or licensed TTS; manage voice profiles. |
| **Built (Phase 8 step C)** | Real API. **How this channel is narrated:** your own voice or a free TubeForge voice of the channel's language, each with its licence, commercial badge, **Listen** (sample job), **Sounds right: accept** for voices that need a listening check, why a voice is blocked, and the speaking speed. **Per scene:** the words, every take with a player (TubeForge's voice or Your recording, seconds), **Use this take**, **Record this scene** (microphone with noise suppression; encoded as WAV in the browser) or **upload a WAV file**. **Make the voice-over again** and **Use this narration** (disabled while a scene has no take); live job bars. **Background music (step D):** choose a track for this video, make a TubeForge music bed for a mood, or add a file (YouTube Audio Library with its credit text, my own music, CC0 with its page) after ticking the licence confirmation; non-commercial tracks are marked. **Phase 15S:** **Variation** (1 as written, 2 brighter, 3 darker) beside the 17 moods; **Nature and ambience sounds**: pick one of 15 sounds and **Make this sound** (TubeForge-made, loops without a gap), listen on loop, or add a real recording (YouTube Audio Library sound effect with its credit text, my own recording, CC0 with its page) after ticking the licence confirmation. **Sound studio for this video (S5):** each layer with a player on loop, where it plays (Whole video / Scenes n, m), a volume slider and Remove; Add a sound (whole video or ticked scenes); Suggested from the words of each scene (one click per scene); Save the sounds (on an edited video: a new cut version and preview); "Chosen automatically" when the channel's style picked them. **How this channel sounds (S4):** TubeForge's suggestion, music mood, up to 3 nature sounds, sounds per scene on/off, Use the suggestion, Save, Turn off automatic sounds. **Step D (ADR-0034):** source **My cloned voice** (after consent; it starts from a TubeForge voice you pick); **Narration style** (Natural, Nature documentary, Explainer, Storytelling, Calm news) with a reading tip; **My voice**: create profile → record samples by reading the shown text (live microphone only, no upload) → I have recorded enough → record consent with the code → checking → Ready / Not accepted; Turn off / on; Delete my voice. **Owner report 2026-12-26 (ADR-0019 amendment):** My voice shows the 4 steps; **Your recordings** with a player for every sample, the consent and the clone sample, **Remove this sample** while recording; when the clone tools are missing, a box with the `tubeforge.ps1 install-voice-clone` command (consent recording hidden until installed); why a check could not run; **Record the consent again** when stuck at Checking…; when Ready: **Hear my cloned voice** (starting from a TubeForge voice of the channel's language) and **Narrate these channels in my voice** (tick channels → one step). Voiceover Studio: **Voice for this video** — the channel's voice or **My cloned voice (this video only)**, then **Make the voice-over again**. Before Ready, the card says where your voice is (state) and the one next step (create, record samples, install the clone tools, record consent, wait for the check / record again, turn on, start again) with **Go to My voice**. The **Use my cloned voice** box (Hear my cloned voice, channel ticks, apply) is always shown under My voice, locked with the voice's state and next step until Ready. The consent recording shows its one-time code in large digits. After a check, a **result box** shows ✓/✗ for the code (shown vs heard) and the voice match (score vs needed), with what to do; after Not accepted, **Record the consent again** keeps the samples. **Voice changed after the narration (owner report 2026-12-26):** a box says how many scenes still speak in the old voice: at Voice-over with **Make the voice-over again**; past it (preview to review) with **Narrate again in my voice**, also on the AI Video Studio; applying the clone to channels narrates their videos at Voice-over again by itself and names the videos already past it. |
| **Layout — desktop** | Tabs: Narration (scene list with take player, record button, generate buttons), Voice settings (channel voice config), My voice profiles (create/enrol/consent/delete). |
| **Layout — mobile** | Scene-by-scene recorder. |
| **Components** | SceneNarrationList, Recorder (level meter, countdown, noise reduction toggle), TakeSelector, VoicePicker (licence badges), VoiceProfileWizard (samples → consent code → verify), ConsentCodeCard |
| **Forms & validation** | Voice config: source (OWNER_RECORDING|OWNER_CLONE|TTS), TTS voice (only commercial-OK for monetised), clone mode (CONVERTER|ZERO_SHOT; zero-shot disabled for ur), speaking rate (0.8–1.2). Profile: label (1–40), engine. |
| **Buttons & actions** | Record take · Select take · Generate narration (⚙) · Preview TTS voice · Create voice profile · Record samples · Record consent · Disable/Delete profile (re-auth). |
| **Tables** | Scenes: #, text excerpt, source, take, duration, status. |
| **API calls** | GET/PUT /channels/{id}/voice-config/{lang}, GET /voices/tts, POST /voices/tts/preview, POST narration/generate, recordings/session, recordings, /narration/{id}/select, voice-profiles endpoints |
| **Real-time events** | job.progress, job.finished |
| **Permissions** | content.edit; voice profiles voice.profile (owner only) |
| **Empty state** | No narration → 'Record your voice (recommended) or generate'. |
| **Loading state** | Generating per scene progress. |
| **Error state** | Mic permission denied → instructions; consent mismatch → security notice; language unsupported by engine → alternatives. |
| **Success state** | Take saved; profile READY badge. |

## 16. Thumbnail Creator

| Item | Specification |
|---|---|
| **Route** | `/projects/:id/thumbnails` |
| **Purpose** | Generate/upload ≥3 thumbnails, check them, compare side by side, select. |
| **Layout — desktop** | Grid of variants with check results; comparison mode (2–4 side by side at large and mobile sizes); editor for text overlay. |
| **Layout — mobile** | Swipe carousel. |
| **Components** | ThumbnailGrid, CheckList (dimensions, size ≤50 MB, contrast, small-size readability), CompareView, OverlayEditor |
| **Forms & validation** | Overlay text (≤40 chars recommended, warn >6 words), font (licensed), colours (contrast ≥4.5:1 check), aspect (16:9; 9:16 for Shorts). |
| **Buttons & actions** | Generate (⚙) · Upload own · Edit overlay · Select final (gate input for approval) · **Edit with… ▾** (picker, ADR-0021): *Built-in overlay editor (default)* plus enabled external editors (Canva, CapCut, InShot, Filmora, Photopea, GIMP, Krita, Adobe Express, Photoshop, Other…). Hand-off pack = base image + overlay text + brand colours/fonts + required size (recommended 3840×2160 for videos / 2160×3840 for Shorts; minimum 640 px on the short side). The returned image becomes a new variant and must pass checks and the rights declaration. |
| **Tables** | None. |
| **API calls** | POST thumbnails/generate, POST thumbnails, GET thumbnails, POST /thumbnails/{id}/select |
| **Real-time events** | job.finished |
| **Permissions** | content.edit; select content.approve |
| **Empty state** | None yet → 'Generate 3 variants'. |
| **Loading state** | Grid skeleton. |
| **Error state** | Check failures shown per variant. |
| **Success state** | Selected badge. |

**As built (Phase 10 step A):** real API. Header with the project, its state and the promise text; job progress; *Make thumbnails* card (optional wish, *Make 3 thumbnails* / *Make 3 more*) next to *Upload my thumbnail* (JPEG/PNG ≤ 50 MB, the words on it, and an ownership box that must be ticked); a compare view of the newest batch at 320×180 and 168×94 on a light and a dark page; a card per variant with the picture, layout, base, A18's concept and honesty note, a warning when the text changes the promise, the checks (failures and warnings named, passes counted), *Choose this thumbnail* (disabled when a check failed), *Change the text* (text and layout → a new variant) and *Open full size*. Before packaging the page says why nothing can be made yet. Mobile: the grid becomes one column (no carousel). *Edit with…* in external apps is not built yet (Phase 9's hand-off is video only).


## 17. YouTube SEO Studio

| Item | Specification |
|---|---|
| **Route** | `/projects/:id/seo` |
| **Purpose** | Titles, description, tags, hashtags, chapters, playlists, language, made-for-kids (owner), AI disclosure. |
| **Layout — desktop** | Form sections + live preview of how title/description appear; chapter editor synced to render duration; disclosure card with reasons. |
| **Layout — mobile** | Sections accordion. |
| **Components** | TitleOptions (char counters), DescriptionEditor (≤ 5000 **bytes** — byte counter, important for Urdu), TagInput, ChapterEditor (validates first at 0:00, ≥3 chapters, ≥10 s each), PlaylistPicker, MadeForKidsDecision (explicit yes/no, no default), DisclosureCard |
| **Forms & validation** | Title ≤100 chars, no `<` `>` (warn >70), description ≤5000 bytes, tags total ≤500 chars (commas and quotes around multi-word tags count), hashtags ≤15, chapters valid vs final duration, category, default language, audio language, made_for_kids (required explicit), containsSyntheticMedia confirm (required explicit). |
| **Buttons & actions** | Generate (⚙) · Save version · Decide made-for-kids · Confirm disclosure value. |
| **Tables** | Chapters: start, title. |
| **API calls** | POST seo/generate, GET/PUT /projects/{id}/seo, POST seo/made-for-kids, GET/POST disclosure |
| **Real-time events** | job.finished |
| **Permissions** | content.edit; made-for-kids & disclosure publish.decide (owner) |
| **Empty state** | Not generated → 'Generate SEO package'. |
| **Loading state** | Form skeleton. |
| **Error state** | Misleading-metadata warning with explanation. |
| **Success state** | Saved; checks green. |

**As built (Phase 10 step B):** real API. Header with the project, its state and links to the Studio and the thumbnails; job progress; *Write the title and description* / *Write a new version* with an optional wish; the version line (who wrote it: A19, A19 topped up from the promise, made from the promise, or the owner's edit) and the titles A19 wrote that code dropped. Editor: title options with a radio for the chosen one and a character counter (warning over 70), the description with a **byte** counter, tags (comma-separated, counter by the API rule), hashtags (space-separated), chapter rows (m:ss and title; add/remove), *Save as a new version*; a 422 shows each error under its field. Hints: category, playlist, made-for-kids hint (a suggestion only). Disclosure card: TubeForge's advice and each element with its reason and rule. Not yet: the made-for-kids decision and the disclosure confirmation (step D), PlaylistPicker, the live preview, language fields (they come from the channel). Mobile: one column.

**As built (Phase 10 step D):** below the editor: *Made for kids?* with two radios that start empty, A19's hint and *Save my decision*; inside the disclosure card, *Your decision on the AI label* (label / no label), a required reason with a live character count (10, or 20 with a warning when skipping a recommended label) and *Confirm*; the *Packaging checklist* (7 items, each *Done* or *Open* with the detail and a *Fix it* link), *Send to the final checks* (enabled when every item is done) and, after sending, a note and *Open it again*. The Studio's hint in PACKAGING and QC_AUDIT points here.

## 18. Caption & Subtitle Manager

| Item | Specification |
|---|---|
| **Route** | `/projects/:id/captions` |
| **Purpose** | Generate, edit and review caption tracks per language. |
| **Layout — desktop** | Track list; editor with waveform + cue list; sync check result. |
| **Layout — mobile** | Cue list editor. |
| **Components** | TrackList, CueEditor, WaveformTimeline, SyncCheckBadge |
| **Forms & validation** | Cue text (≤ 42 chars/line recommended, ≤2 lines), times (non-overlapping, within duration). |
| **Buttons & actions** | Generate (⚙) · Edit & save · Mark reviewed (required for Urdu). |
| **Tables** | Tracks: language, method, reviewed, sync status. |
| **API calls** | GET captions, POST captions/generate, PUT /captions/{id} |
| **Real-time events** | job.finished |
| **Permissions** | content.edit |
| **Empty state** | No tracks → 'Generate from script'. |
| **Loading state** | Skeleton. |
| **Error state** | Sync check failed → highlighted cues. |
| **Success state** | Saved. |

**As built (Phase 10 step C):** real API. Header with the project and links to Thumbnails and SEO; job progress; *Make captions from the script* / *Make the captions again*. One card per language: the sync badge (in time with the voice / some captions are off / not measured), read-by-you badge (Urdu: *Please read*), *timed on an older final video* when stale, version and who made it, *Download SRT* / *Download VTT*; the list of captions that are off the voice; the cue list (number, start and end as m:ss.mmm, text with RTL for Urdu, *Add after*, *Remove*), with late or broken cues highlighted and their messages under them; *Save as a new version* (also marks them read) and *I have read them*. Not built: the waveform, translations into other languages. Mobile: the cue rows wrap.

## 19. Render Manager

| Item | Specification |
|---|---|
| **Route** | `/renders` |
| **Purpose** | All proxy/final render jobs with progress, QC reports and resource waits. |
| **Built (Phase 9 step D)** | Real API (`GET /renders?active=`). One card per render, newest first: preview or final, state, cut version, size, a link to the project's Video Studio, scene progress, the error, the player and the quality report. Actions: Start now · Cancel · Render again · **Delete** (old renders only, after a confirmation; frees the disk space; never the final video or the preview waiting for review; owner request 2026-12-27). Filter: *only renders that are running or waiting*. |
| **Layout — desktop** | Table with filters; detail drawer with segments progress, QC report (duration, streams, loudness, black/freeze/silence findings), logs. |
| **Layout — mobile** | Cards. |
| **Components** | RenderTable, SegmentProgress, QCReportView, ResourceWaitBadge, NightWindowInfo |
| **Forms & validation** | None. |
| **Buttons & actions** | Cancel · Retry · Open project. |
| **Tables** | Renders: project, kind, state, progress %, ETA, started, duration, QC result; filter state/kind/channel. |
| **API calls** | GET /renders, /renders/{id}, POST commands |
| **Real-time events** | job.progress, job.finished |
| **Permissions** | content.view; actions render.run |
| **Empty state** | No renders. |
| **Loading state** | Skeleton. |
| **Error state** | Failure class + stderr excerpt (redacted). |
| **Success state** | QC pass badge. |

## 20. Upload Manager

| Item | Specification |
|---|---|
| **Route** | `/uploads` |
| **Purpose** | Upload jobs with step-by-step progress (transfer, thumbnail, captions, playlist, processing), quota and retries. |
| **Layout — desktop** | Quota strip (three buckets + reset time PT/PKT + forecast) + uploads table + detail drawer with step timeline. |
| **Layout — mobile** | Cards; quota strip collapsible. |
| **Components** | QuotaStrip, UploadTable, StepTimeline, PreflightResult |
| **Forms & validation** | None. |
| **Buttons & actions** | Retry step · Cancel (before transfer completes) · Open on YouTube Studio. |
| **Tables** | Uploads: project, channel, privacy, publish at, state, progress, video ID, steps status. |
| **API calls** | GET /uploads, /uploads/{id}, POST commands, GET /quota |
| **Real-time events** | job.progress, job.finished, quota.updated |
| **Permissions** | upload.view; actions upload.execute |
| **Empty state** | No uploads. |
| **Loading state** | Skeleton. |
| **Error state** | Preflight refusal shown with invariant code (e.g. IMPLICIT_PRIVACY) and fix link. |
| **Success state** | Completed with video link. |

**As built (Phase 12):** one card per upload (newest first): title (or “Test upload (private)”), privacy and publish time, a progress bar while sending, then a badge per step after the upload (Thumbnail / Captions / Playlist: done, skipped, after processing, needs your permission, failed) with the reason on hover, a hint and a link to Channels when YouTube needs the captions/playlist permission, **Try the steps again**, **Open in YouTube Studio** and **Open the project**. The list refreshes every 4 s while an upload is moving. The quota strip and Cancel are not built (quota is on Channels; an upload cannot be stopped halfway — Emergency Stop and the kill switches stop it at the next checkpoint).

## 21. Publishing Scheduler

| Item | Specification |
|---|---|
| **Route** | `/schedule` |
| **Purpose** | See and adjust scheduled releases (private + publishAt), respecting caps and quiet hours. |
| **Layout — desktop** | Week/month timeline per channel; list of scheduled items; reschedule dialog. |
| **Layout — mobile** | Agenda list. |
| **Components** | ScheduleTimeline, RescheduleDialog, CapIndicator |
| **Forms & validation** | Publish at (datetime, ≥ now + 15 min, shown in PKT and channel audience tz). |
| **Buttons & actions** | Reschedule (requires new approval) · Open project. |
| **Tables** | Scheduled: channel, title, publish at (PKT/audience tz), privacy, state. |
| **API calls** | GET /schedule, PATCH /schedule/{upload_id} |
| **Real-time events** | state.changed |
| **Permissions** | upload.view; reschedule publish.decide |
| **Empty state** | Nothing scheduled. |
| **Loading state** | Skeleton. |
| **Error state** | Private-only ON → scheduling disabled with explanation. |
| **Success state** | Rescheduled toast. |

**As built (Phase 12):** a list of scheduled, private and published videos (soonest first) with the project state, privacy and time; a scheduled video has a **New time** field (the computer's time zone) and **Move**, which asks for the password again (re-authentication instead of a new approval, ADR-0042) and calls `POST /uploads/{id}/reschedule`. The week/month timeline and the caps indicator are not built yet.

## 22. Owner Approval Center

| Item | Specification |
|---|---|
| **Route** | `/approvals` |
| **Purpose** | All pending decisions in one place with full context and hash-bound approval. |
| **Layout — desktop** | Queue list left; review pane right: subject preview (player for cuts/renders, script diff, thumbnail, metadata), audit summary, changes since last approval, decision bar. For UPLOAD_PACKAGE: explicit choice controls (privacy, publish at, made-for-kids, synthetic, notify subscribers) with no defaults pre-selected for made-for-kids. |
| **Layout — mobile** | Queue → full-screen review. |
| **Components** | ApprovalQueue, SubjectPreview, AuditSummary, DiffView, UploadChoicesForm, DecisionBar |
| **Forms & validation** | Upload choices: privacy (required radio, Private pre-selected), publish at (optional, ≥ now+15 min; disabled in Private-only), made-for-kids (required yes/no), synthetic (required, prefilled with assessment), comment (≤1000; required for REJECT/REQUEST_CHANGES). |
| **Buttons & actions** | Approve · Request changes · Reject. |
| **Tables** | Queue: type, channel, subject, requested, age; filter type/channel. |
| **API calls** | GET /approvals, /approvals/{id}, POST /approvals/{id}/decision |
| **Real-time events** | approval.requested, state.changed |
| **Permissions** | approval.view; decisions per subject (publish.decide for uploads) |
| **Empty state** | No pending approvals → 'All caught up'. |
| **Loading state** | Skeleton. |
| **Error state** | APPROVAL_STALE → 'Content changed since this request — reload'. |
| **Success state** | Decision recorded; next item auto-selected. |
| **As built (Phase 11 step F)** | Real API. Queue on the left (waiting; *Show decided and expired too*), review on the right: the final video, the chosen thumbnail, title, description, the package's made-for-kids and AI-label decisions, a badge per final check, and the decision bar — privacy (Private pre-selected; others disabled in private-only mode), *Publish at* (private only, ≥ 15 min), made for kids (nothing pre-selected), AI label (pre-filled from the package), notify subscribers, comment. *Approve* asks for the password (client prompt on `REAUTH_REQUIRED`); *Request changes* and *Reject* need a comment. A stale package shows a warning and no decision bar. Cuts link to their own page. Diff since the last approval is not built yet. |
| **As built (Phase 12)** | The decision bar adds an optional *Add to a playlist* list (the channel's playlists from `GET /channels/{id}/playlists`; hidden when YouTube cannot be asked). Approving starts the upload on its own; the Studio shows **Upload now** when a refused upload can start again. |

## 23. Analytics Dashboard

| Item | Specification |
|---|---|
| **Route** | `/analytics` |
| **Purpose** | Own-channel performance over time (views, engaged views, watch time, AVD, CTR, subs) per channel and video. |
| **Layout — desktop** | Filters (channel, date range); KPI tiles; line charts; top videos table; per-video detail. |
| **Layout — mobile** | Stacked charts. |
| **Components** | KpiTile, TimeSeriesChart, VideoTable, VideoDetail |
| **Forms & validation** | Date range (≤ 365 d), metrics multi-select. |
| **Buttons & actions** | Refresh (⚙) · Export CSV. |
| **Tables** | Videos: title, published, views, engaged views, watch time, AVD, CTR. |
| **API calls** | GET /analytics/channels/{id}, /analytics/videos/{id}, POST /analytics/refresh |
| **Real-time events** | job.finished |
| **Permissions** | analytics.view |
| **Empty state** | No data → 'Analytics appear 48 h after first publish' or enable analytics scope. |
| **Loading state** | Chart skeletons. |
| **Error state** | Scope missing → 'Grant analytics access' button (incremental consent). |
| **Success state** | Charts render; footnote on view-count definition change (2026). |

*As built (Phase 13 step B, 2026-12-19, ADR-0047; this replaces the rows above where they differ):*
- **Channel:** the page follows the channel chosen in the top bar.
- **Period:** 7, 28 or 90 days. It shows the days that have data, up to yesterday.
- **Tiles:** views, engaged views ("—" when YouTube did not report them), watch hours, average view duration, net subscribers (gained and lost in the hint) and likes. Each is compared with the previous period of the same length, when that is stored.
- **Charts and lists:**
  - a note explaining views against engaged views;
  - an area chart of views per day;
  - traffic sources as labelled bars with shares;
  - the top 10 videos (title when TubeForge made the video, else its ID), with views, engaged views, watch hours, average view duration and % viewed.
- **No CTR or impressions:** these are not in the YouTube Analytics API, so a footnote sends the owner to YouTube Studio. The CTR column and Export CSV are dropped.
- **Refresh analytics** (`POST /channels/{id}/analytics/refresh`) is the only action.
- **States:**
  - not connected → a link to Channel Setup;
  - no permission → a card with the one-time "enable YouTube Analytics API" step and **Allow analytics** (`POST /channels/{id}/oauth/incremental` with `features: ["analytics"]`, then Google's consent page);
  - no data yet → the empty state with Refresh.
- **API calls:** `GET /channels/{id}/analytics?days=`.

## 24. Growth & Optimization Center

| Item | Specification |
|---|---|
| **Route** | `/growth` |
| **Purpose** | Data-backed suggestions (topics, hooks, length, upload time) and comment moderation assistant — owner decides. |
| **Layout — desktop** | Suggestions list with evidence; comment suggestions tab (off by default). |
| **Layout — mobile** | Cards. |
| **Components** | SuggestionCard (evidence), CommentSuggestionList, EnableFeatureCard |
| **Forms & validation** | Edited reply (≤ 1000). |
| **Buttons & actions** | Accept · Reject · (Comments) Approve reply / Reject / Enable feature (incremental consent). |
| **Tables** | Suggestions: kind, suggestion, evidence, state. |
| **API calls** | GET /growth/suggestions, POST decision, GET comment-suggestions, POST decision |
| **Real-time events** | notification.created |
| **Permissions** | analytics.view; decide content.approve; comments comments.moderate |
| **Empty state** | No suggestions yet → needs ≥ 3 published videos with 7 days data. |
| **Loading state** | Skeleton. |
| **Error state** | — |
| **Success state** | Accepted suggestions linked to new ideas/tasks. |

*As built (Phase 13 step C, 2026-12-19, ADR-0048; this replaces the rows above where they differ — comments arrive in step D):*
- **Channel:** the page follows the channel chosen in the top bar. A short line explains the weekly run (Mondays) and that nothing changes until the owner accepts.
- **Suggestion card:** kind badge, the suggestion, **Based on** (each cited fact: metric, value, "compared with …"), an optional **Try this:** experiment, and for a TOPIC an optional **Suggested next video** (title, long/short, angle).
- **Buttons:** **Accept** (on a card with an idea: **Accept: add to Ideas**) and **Reject** (`POST /growth/suggestions/{id}/decision` with an Idempotency-Key; 409 ALREADY_DECIDED refreshes the list). **Get suggestions now** (`POST /channels/{id}/growth/run`) is enabled only with the analytics permission and enough data.
- **Lists:** "Waiting for your decision (n)", then "Decided earlier" (the 20 latest, with their state and an **Open Ideas** link when an idea was created).
- **States:** no permission → a card that sends the owner to the Analytics page; not enough data → the empty state with the server's reason ("… (1 so far)"); ready but none yet → the empty state with Get suggestions now; error → problem display with Retry; loading → skeleton.
- **API calls:** `GET /growth/suggestions?channel_id=`.

*As built (Phase 13 step D, 2026-12-20, ADR-0049):* the page has two tabs, **Suggestions** and **Comments** (`/growth?tab=comments`; notifications `comments.suggested` link there). **Get suggestions now** shows on the Suggestions tab only.
- **Comment Assistant card:** the checkbox "Check new comments on this channel every day" (off by default; `PUT /channels/{id}/comment-assistant`); without a YouTube connection a hint to the Channels page; without the comments permission **Allow comments** (incremental consent, feature `comments`, like Allow analytics); when on, **Check comments now** (`POST /channels/{id}/comments/run`) and "Last checked".
- **Comment card:** kind badge, the video ("on “title”" or "on one of your videos"), author, the comment as plain text, "Suggested: … — reason", an earlier error if the last try failed, **What to do on YouTube** (Post a reply · Hold for review · Remove as spam; starts at A28's suggestion), the editable reply (≤ 1000, counter), **Approve: post reply / Approve: hold for review / Remove as spam** (the last asks to confirm: "cannot be undone; the author is not banned") and **Ignore**.
- **Lists:** "Waiting for your decision (n)", then "Decided earlier" (state badge, the reply posted).
- **States:** loading skeleton; error with Retry; on with nothing waiting → "No new comments waiting…".

**Phase 8 step A — Channel art (owner request 2026-11-15).** When the blueprint belongs to a channel, the Branding Studio has a **Channel art** card:
- an optional banner tagline (default: a line from the positioning) and **Draw logo and banner** / **Draw new choices**;
- the live job bar;
- 3 logos (800 × 800), each with a circle preview, and 3 banners (2560 × 1440), each with dashed desktop and phone boxes;
- per file: **Pick this one** (`aria-pressed`), **Download PNG** and, where the browser allows, **Copy image**;
- **Video watermark · 150 × 150**: your logo file (PNG, JPEG or WebP ≤ 5 MB), the checkbox "This is my own brand logo" (required), then **Make watermark**;
- the YouTube Studio steps.

**Automatic (owner request 2026-12-14):** approving a blueprint for a channel (new or existing) queues the drawing at once, and design 1 of each is picked; a new blueprint version replaces a pick made for the earlier one, while a pick for the same blueprint is kept. The reconciler queues the drawing once for an approved blueprint that has no art yet (channels approved before this, or a lost job).

The onboarding **setup kit** (step 2) shows the picked logo, banner and watermark with Download/Copy, and links to the Branding Studio. Both read the same picks. Before a blueprint is approved for a channel, the card says so instead.

**Every channel (owner request 2026-12-19):** the Blueprints page (Branding Studio menu entry) has a card **Your channels: logo, banner and customization** with a channel picker (`?channel=<id>`, else the top-bar channel) and that channel's Channel art card. A channel without a blueprint shows three colour pickers (Background, Text, Accent; default #1B1F3B, #F5F3EE, #E4572E) and is drawn from them and its name. A link leads to the onboarding step **Logo, banner and description**. Designs drawn on a free photo (ADR-0046: "Photo centre", "Photo band", "Photo monogram") show **Free photo: <credit> (<licence>)** under them.

**Design your own banner and Canva (owner request 2026-12-19):** the Channel art card also has:
- **Design your own banner:** the free-photo search (connected sites, same as video scenes), 3 text boxes each with a size (Big / Medium / Small), Layout (whole photo shaded, text band, text left) and Text position, and live **Phone / Tablet / PC / TV** preview tabs (`role=tablist`; visible areas 1546 × 423, 1855 × 423, 2560 × 423, 2560 × 1440). Then the licence checkbox and **Make my banner**.
- **Edit in your free Canva account:** steps with a download link for the pick and **Open Canva**, a Banner/Logo select, a file input, the rights checkbox, then **Upload my design**.

## 25. Asset Library

| Item | Specification |
|---|---|
| **Route** | `/assets` |
| **Purpose** | All media with rights status; upload, set rights, manual stock import, free stock search, paid purchase (optional). |
| **Layout — desktop** | Tabs: Library (grid/table), Stock (search per enabled provider), Manual import, Purchases. Detail drawer: preview, metadata, rights form, usage (where used). |
| **Layout — mobile** | Grid with filters sheet. |
| **Components** | AssetGrid, AssetTable, RightsForm, StockSearch, ManualImportForm, PurchaseQuoteDialog (price, budget remaining, confirm), UsageList |
| **Forms & validation** | Rights: basis (enum), licence name, licence URL, commercial (bool), editorial-only (bool), attribution text, proof file. Manual import: file, provider name, asset ref/URL, licence type, cost+currency (optional), proof file (required for paid). |
| **Buttons & actions** | Upload · Set rights · Import stock · Get quote · Confirm purchase (owner, re-auth) · Delete. |
| **Tables** | Assets: preview, kind, origin, channel, rights status, licence, size, created; filter kind/origin/rights status/channel. |
| **API calls** | GET/POST /assets, PUT rights, GET /stock/providers, /stock/search, POST /stock/import, /stock/manual-import, /stock/purchases/quote, /confirm |
| **Real-time events** | job.finished |
| **Permissions** | asset.view; edit asset.edit; stock per provider permissions; purchase owner |
| **Empty state** | Empty library → upload or import. |
| **Loading state** | Grid skeleton. |
| **Error state** | BUDGET_EXCEEDED / provider disabled → link to Cost & Usage. |
| **Success state** | Rights OK badge. |

**Phase 8 step A (real API):** the library lists every file of the channel picked in the top bar (`GET /assets`), each with its kind, origin, size, licence and a rights badge (commercial use OK / not for commercial use / no rights record). Only files with a rights record have Download. Upload, the rights form, manual stock import and stock search arrive in step D.

## 26. Cost & Usage Manager

| Item | Specification |
|---|---|
| **Route** | `/usage` |
| **Purpose** | Every provider's usage vs limit, YouTube quota buckets, stock/paid budgets, disk usage; provider enable/verify; paid activation. |
| **Layout — desktop** | Top: zero-cost status banner ('€0 this month — no paid providers enabled'). Provider table; quota buckets; budgets; disk usage per channel. |
| **Layout — mobile** | Cards. |
| **Components** | ProviderTable (tier, licence, commercial, data-use, limits, verified, re-verify due), UsageBar, QuotaBuckets, BudgetCard, PaidActivationWizard (2 steps, 60 s gap, confirm phrase), DiskUsageChart |
| **Forms & validation** | Limits per provider (≥0 ints). Budget cap (≥0; raising needs re-auth). Credentials (write-only). Verify: URL + notes. |
| **Buttons & actions** | Enable/disable provider · Set limits · Save credentials · Mark verified · Paid activation step 1/2 · Set budget. |
| **Tables** | Providers & usage as described; filter capability/tier. |
| **API calls** | GET /providers, PATCH, PUT credentials, POST paid-activation/step1, step2, POST verify, GET /usage, GET/PUT /budgets, GET /quota |
| **Real-time events** | usage.updated, quota.updated |
| **Permissions** | providers.view; manage providers.manage; paid providers.paid (owner) |
| **Empty state** | N/A. |
| **Loading state** | Skeleton. |
| **Error state** | Re-verification overdue warnings. |
| **Success state** | Saved. |

## 27. Notification Center

| Item | Specification |
|---|---|
| **Route** | `/notifications` |
| **Purpose** | Inbox of notifications; preferences per event × channel; targets setup (Telegram, email, SEMRS push — ADR-0051); quiet hours; delivery tracking. |
| **Layout — desktop** | Tabs (as built, Phase 14): **Inbox** · **Channels** (`?tab=channels`: Telegram, E-mail, SEMRS push cards with a Working / Not finished / Not set up badge) · **What goes where** (`?tab=events`: quiet hours + the event × channel matrix; each cell At once / Daily digest / Weekly digest / Off; CRITICAL rows read *Always, at once*) · **Deliveries** (`?tab=deliveries`). |
| **Layout — mobile** | Inbox list; matrix as per-event list. |
| **Components** | NotificationList, PreferenceMatrix, TelegramSetup (BotFather guide), EmailSetup, DeliveryTable |
| **Forms & validation** | Telegram: bot token only (checked by the API with getMe); the chat is found from `/start <code>` sent to the bot (no chat ID typed). E-mail: **Gmail** first (ADR-0052/0053): *1. Google client for Gmail* (Client ID must end in `.apps.googleusercontent.com`, Client secret as a password box, empty keeps the saved one, project ID, Testing / In production; after saving it shows the project number, project ID, the client ID with its middle hidden and "Saved (hidden)", never the secret; *Change Google client*), then *2. Gmail accounts* (each address with Working / Not tested yet / Reconnect required / Disconnected, *Sends alerts* on the sender, the last problem, about when Google ends a testing-mode sign-in, and *Send alerts from this account*, *Send a test*, *Reconnect*, *Disconnect*; *Connect a Gmail account* opens Google sign-in for `gmail.send` and is off until a client is saved), *Send a test* shows as soon as e-mail or SEMRS is set up (for e-mail it says which way it sends: *Send a test (Gmail)* above the Gmail box, or *Send a test (mail server)* inside the folded SMTP section, marked "in use now"; the Gmail box says when e-mail still uses the mail server), and the reason of the last failed test stays on the card; and under *Or use a mail server (SMTP) instead*: SMTP host, port 465/587, user, password (empty keeps the saved one), from, to. SEMRS: push address and data center address must start with `https://cs.semrs.com/`; the data address is needed when *daily summary* is ticked; key (empty keeps the saved one). Quiet hours: two `HH:MM` times, saved here (Phase 14). *What goes where* has *Send every alert by e-mail at once* (sets every non-CRITICAL event's E-mail choice to At once; one Gmail gets every alert for all YouTube channels; *Back to TubeForge's defaults* undoes it). Secrets are never shown again. |
| **Buttons & actions** | Mark read · Mark all read · **Delete** (a read notification) · **Delete all read** (with a confirmation; unread ones stay) · Add bot · Check · Save and send a test · Send a test · Disconnect · Save (matrix) · Back to TubeForge's defaults · Save quiet hours. |
| **Inbox paging (owner, 2026-12-06)** | The inbox loads **10 at a time**. Each group of 10 has a fold button ("Notifications 1–10 (page 1)") that shows or hides it; a folded group says how many are unread. **Show the next 10** adds the next group below, open. An unread notification has no Delete button: read it first, so no alert disappears unseen. |
| **Tables** | Deliveries: notification, channel, state, attempts, last error, sent at. |
| **API calls** | GET /notifications (limit 10, cursor), POST read, POST /notifications/{id}/delete, POST /notifications/delete-read; GET /notification-settings, PUT /notification-settings/quiet-hours and /preferences, POST /notification-channels/telegram/connect and /verify, POST /notification-channels/email, /email/gmail and /semrs, POST /notification-channels/{channel}/test and /disconnect, GET /notification-deliveries (BACKEND §4.15) |
| **Real-time events** | notification.created |
| **Permissions** | session; targets settings.manage |
| **Empty state** | Inbox zero. |
| **Loading state** | Skeleton. |
| **Error state** | Telegram test failed → error text + guide. |
| **Success state** | Test message delivered. |

## 28. AI Agent Control Center

| Item | Specification |
|---|---|
| **Route** | `/agents` |
| **Purpose** | All 32 agents: status, config, limits, runs, errors; pause via kill switch. |
| **Layout — desktop** | Agent grid (grouped: Research, Production, Publishing, Auditors, Ops) with health; detail: config form, prompt version, recent runs, metrics. |
| **Layout — mobile** | List grouped. |
| **Components** | AgentCard, AgentConfigForm, RunTable, RunDetail (input/output JSON viewer, redacted), MetricsChart |
| **Forms & validation** | Provider chain (ordered select from enabled providers with licence/data-use compatibility), limits (calls/day, tokens/day, max runtime), enabled (not editable for auditors). |
| **Buttons & actions** | Save config · Pause agent (kill switch with reason) · Resume · Open run. |
| **Tables** | Runs: time, agent, project, status, provider, tokens, duration, quality score. |
| **API calls** | GET /agents, PATCH /agents/{code}, GET /agents/{code}/prompts, GET /agent-runs, POST /system/kill-switches |
| **Real-time events** | job.progress, job.finished, control.changed |
| **Permissions** | agents.view; manage agents.manage |
| **Empty state** | N/A. |
| **Loading state** | Skeleton. |
| **Error state** | Agent failing rate > 20 % flagged. |
| **Success state** | Saved. |

## 29. Copyright & Policy Center

| Item | Specification |
|---|---|
| **Route** | `/policy` |
| **Purpose** | All audit reports across projects; blocked items; overrides; policy reference. |
| **Layout — desktop** | Summary tiles (blocked, warnings, overrides 30 d); audits table; report detail (findings with evidence and remediation); override dialog. |
| **Layout — mobile** | Cards. |
| **Components** | AuditTable, FindingList, OverrideDialog (reason ≥20, re-auth), PolicyReferenceLinks |
| **Forms & validation** | Override reason (≥20 chars). |
| **Buttons & actions** | Open project · Re-run audit · Override (owner; not for copyright-critical). |
| **Tables** | Audits: project, channel, type, result, score, critical, date; filter result/type/channel. |
| **API calls** | GET /audits, GET /projects/{id}/audits, POST audits/run, POST /audit-reports/{id}/override |
| **Real-time events** | state.changed |
| **Permissions** | audit.view; override audit.override (owner) |
| **Empty state** | No audits yet. |
| **Loading state** | Skeleton. |
| **Error state** | — |
| **Success state** | Override recorded (visible in Audit & Security Center). |

**As built (Phase 11 step C):** real API. Three tiles (videos blocked now, checks with advice and acceptances in 30 days); filters for result and check; table with *Details*; the detail card (opened with `?report=<id>`, also from *Accept with a reason* on the SEO page's final checks) lists each finding with evidence, fix and the agent to fix it in, shows an earlier acceptance (also one carried forward), and — only when the check can be accepted — the reason box (counter, enabled at 20 characters); the password prompt comes from the client on `REAUTH_REQUIRED`. When it cannot be accepted, the reason is shown. *Re-run* is *Send to the final checks* on the SEO page. Policy links: monetisation policies (1311392), altered or synthetic content (14328491), Developer Policies.

## 30. Audit & Security Center

| Item | Specification |
|---|---|
| **Route** | `/security` |
| **Purpose** | Audit log (hash-chain verified), security events, security posture checklist, sessions. |
| **As built (Phase 11 step E)** | One page, no tabs yet: *Security posture* card first — the daily security check (each line with its status badge, and *What to do* when not OK) and the hourly system check (summary line and anomalies, or *Nothing unusual*), each "Not run yet" until it has run; *Run checks now* queues both. Then the audit log and security events. Sessions and CSV export are not built yet. |
| **Layout — desktop** | Tabs: Posture, Audit log, Security events, Sessions. |
| **Layout — mobile** | Tabs as list. |
| **Components** | PostureChecklist, AuditLogTable, ChainVerifyBadge, SecurityEventTable, SessionList |
| **Forms & validation** | Filters only. |
| **Buttons & actions** | Verify chain · Revoke session · Export CSV. |
| **Tables** | Audit log: time, actor, action, entity, channel, details; security events: time, kind, severity, details. |
| **Weekly health (Phase 16 step B)** | Section *Weekly health* (`#health`, `security/HealthReportCard.tsx`): *Last 7 days* / *Last 30 days*; one line per PRD §8 goal with its value, a badge (Good / Look at / Fix now / Not yet), the goal, and what to do when not good; a note of test-channel uploads not counted. The Monday notification links here. |
| **API calls** | GET /security/posture, /health-report, /audit-log, /audit-log/verify-chain, /security-events, /auth/sessions |
| **Real-time events** | control.changed |
| **Permissions** | security.view (owner) |
| **Empty state** | N/A. |
| **Loading state** | Skeleton. |
| **Error state** | Chain broken → CRITICAL banner with first broken ID. |
| **Success state** | Chain OK badge. |

## 31. Settings & Integrations

| Item | Specification |
|---|---|
| **Route** | `/settings` |
| **Purpose** | System settings, Google Cloud/OAuth clients, research sources, AI providers shortcuts, notifications targets, backups, account & 2FA, about/versions. |
| **Layout — desktop** | Left nav sections: General, Account & security, YouTube & Google, Research sources, AI providers (link to Cost & Usage), Notifications, **External editors** (enable/disable each app, set exe path or website, add custom editor, licence notes such as 'free-plan watermark' or 'library music not for monetised YouTube'), Storage & backups, Advanced. |
| **Layout — mobile** | Section list → detail. |
| **Components** | SettingsForm, OAuthClientList, ResearchSourceTable, BackupPanel (run, list, restore-test, key export), AccountSecurity (password, TOTP enrol, recovery codes) |
| **Forms & validation** | Timezone (IANA), quiet hours, night render window, disk budget (GB ≥ 20), default render profile, password (≥12, strength), TOTP code (6 digits), backup passphrase (≥ 12, confirm). |
| **Buttons & actions** | Save (If-Match) · Enrol/disable TOTP · Run backup · Export key file · Restore test · Enable source (approval-required ones re-auth). |
| **Tables** | OAuth clients; research sources; backups list. |
| **API calls** | GET/PUT /settings, /oauth/clients, /research-sources, /system/backups*, /auth/* |
| **Real-time events** | — |
| **Permissions** | settings.manage (owner) |
| **Empty state** | N/A. |
| **Loading state** | Skeleton. |
| **Error state** | Validation errors inline. |
| **Success state** | Saved toast. |
| **As built — Backups (Phase 15 step A, ADR-0054)** | Card **Backups** (`#backups`): last backup, next automatic one (03:00 PKT), folder, what is kept; **Back up now**; the newest 10 database backups (file, date, label, size, status, restore-test result and its first failing check) with **Test restore**; **Key file** box: this PC's key fingerprint, when a key file was last made, passphrase + repeat (zod ≥ 12, equal) → **Download key file** (password re-entry via the ReauthModal, file saved by the browser, fields cleared). The list refreshes every 5 s while a backup runs. **Since 2026-12-26 (ADR-0054 amendment):** each backup says where it is saved (and its extra copy or why that is missing), has **Test external copy** when it has one, and *How to restore this backup* with the PowerShell command for each copy and a **Copy** button; *Backups found in your folders* lists unknown dumps with **Add and test**; *Where backups are saved* sets the main folder (blank = `data\backups`) and the extra-copy folder (external drive), each with a "not connected" badge, saved after password re-entry. **Since 2026-12-26 (2):** every section folds (*Your backups* open; *Backups found*, *Old backups*, *Where backups are saved* closed; *Key file* open until one is made); *Old backups* chooses "keep all" or "only the newest 5/7/10/15/20"; each backup has **Delete** with a confirmation (password re-entry via the ReauthModal); before-update copies are in the list. |
| **As built — Users and roles (Phase 15T step T1, ADR-0055)** | Card **Users and roles** (Admin only): each person with name, e-mail, role badge (Admin, Editor, Author, Subscriber / worker), their channels and a "No two-step sign-in yet" badge; **Change** (dialog: role and channels) and **Remove** (confirmation; signs them out at once). *Add a team member*: name, e-mail, role (with one line on what the role can do), first password (zod ≥ 12), channels (checkboxes) → **Add this person**; every change asks for the password again (ReauthModal). **A team member** sees only *Your own sign-in settings* (two-step sign-in, password, sessions); the PC settings, backups, users and the Audit & Security Center are left out of their pages and menu (`PageDef.perm`, from `/auth/me` permissions). |
| **As built — Invitations (Phase 15T step T3, ADR-0055)** | **Settings › Invitations (team member PCs)** (Admin PC): who invitations are sent from (or why sending is not ready, with where to connect Gmail); the form *Their name*, *Their Gmail*, *Role*, *Their licence ends*, *Channels* → **Make the invitation** opens a dialog with the code (TFI-…), the e-mail as it will be sent (To, Subject, text) and **Send from my Gmail** (off without a working Gmail sender) and **Copy the e-mail**; nothing is sent until that press. **Paste a reply code** (`TFR1.…`) → **Make their licence**: a dialog with the licence (copy, download `.tflicence`), its e-mail and **Send the licence by e-mail**. The list: name, Gmail, role, the code's last 4 letters, Invited / Licence made / Ended / Cancelled, valid until, e-mailed or not, the PC name and code once used; **Show the e-mail** and **Cancel** while invited. PC licences dialog: **Send by e-mail** next to Copy and Download. **Locked team member PC:** the box *I have an invitation code* (type the code → **Make my reply code** → the reply code with **Copy the reply code**), above *No invitation code? This PC's code*. Tests: `users.test.tsx`. |
| **As built — Team hub (Phase 15T step T4, ADR-0055)** | **Settings › Team hub (Tailscale)** (Admin PC): On/Off, *Tailscale is running here: 100.x.y.z* (or how to install it), the hub address team PCs use, what `tubeforge-hub` says, **Turn the hub on** (password again; off without Tailscale) / **Turn the hub off**, **Look again**, and the four set-up steps. **Invitations:** a reply through the hub shows *Waiting for you* with their PC name and code → **Make their licence** (the licence dialog opens; their PC fetches it itself) or **Cancel**. **PC licences:** *Last check-in … · version … · counts* or *No check-in yet*. **Locked team member PC:** *Your Admin's hub address* + **Send my reply** (next to **Make my reply code**); then the panel *Your reply reached your Admin* with **Check now** (and every minute by itself) until *Your licence arrived*, which fills in the licence; on a revoked or 7-day lock the panel shows the hub, the last try and **Check now**. Tests: `teamHub.test.tsx`. |
| **Long lists fold (owner rule 2026-12-28)** | Every long list shows its first **6** rows, then **Show N more (all M)** / **Show fewer** (`components/Fold.tsx`, `useFold`; a list with one extra row is not folded). Used by every `DataTable` and by the backup history, sessions, users, PC licences, Admin licences, invitations, notification deliveries, the approval queue and the policy audit list. Tests: `backups.test.tsx`. |
| **Animated 3D card icons (owner request 2026-12-28; owner chose "Animated 3D icon")** | Every card with a title (`Card` in `components/ui.tsx`) shows a small animated 3D icon by its title (`components/Icon3D.tsx`): own SVG artwork on a glossy tile with depth and a soft shadow, 20 kinds (gear, shield, key, users, mail, globe, disk, bell, chart, video, calendar, check, palette, clock, folder, search, music, mic, coin, spark), chosen from the title's words (`iconFor`), or given with `icon=` (`icon={false}` = none). Each kind has a gentle motion (float, turn, swing, pop), faster on hover; motion stops with *reduce motion*. Decorative: `aria-hidden`. Tests: `icon3d.test.tsx`. |
| **Client portals (Phase 15T T5)** | `pages/ClientPortal.tsx`. Member PC: Settings › **Client portal** (`MyPortalCard`, testid `my-portal`): each channel with its status, "Send for approval", "Check now", how-to. Admin PC: Settings › **Channels from team members** (`PortalQueueCard`, `portal-queue`, pending count) and Users and roles › person › **Client portal** (`PersonPortal` dialog, `person-portal`: totals, PC, channels). Each row (`PortalRow`): status, connected here, the Owner tick (`owner-tick`) + Approve / Reject, or numbers (views, watch, subscribers, work, earnings `earn-day/month/lifetime`), Read earnings, Remove. Lists fold after 6. Tests: `clientPortal.test.tsx`. |
| **Page header menu (owner request 2026-12-28)** | `components/SectionMenu.tsx`: each sidebar page lists its sections as an A to Z menu (bold, no numbers; items slide in one after another, and lift with a growing underline on hover) inside the sticky top bar, which is Violet in the light theme (owner's choice 2026-12-28: purple-to-pink gradient, white text, the open item white; the dark theme keeps its dark bar) (slot `#tf-page-menu` in `TopBar.tsx`, testid `page-menu`). A menu item opens only its own section (`section-<id>`); the open item is the address `#id`, so links, Back and reload keep it, and old links (`/settings#users`, `#backups`, `#portal`) still work. WAI-ARIA tabs keys. **Settings** first (11 items for the Admin: Admin licences, Backups, Branding, General, Invitations, My voice, Sign-in & security, Team channels, Team hub, Users and roles, Video editors; General opens first); then (owner approved Settings 2026-12-28) **Overview** (Activity, Alerts, Approvals, Pipeline, Quota, Schedule, Views; KPI tiles stay above), **Analytics** (Daily views, Sources, Top videos; totals stay above), **Pipeline** (Channels, Stations, Videos, Other work), **Copyright & Policy** (Reports, Sources), **Audit & Security** (Audit log, Security events, Security posture, Weekly health), **Cost & Usage** (Free providers — every family inside, Paid providers, YouTube quota, Budgets), **AI Agents** (Agents, Recent runs), **Branding Studio** (Names, Identity, Channel art, Description, Pillars, Formats, Ideas, 30-day calendar, Risks). Pages that already had tabs (Notifications, Growth, Channel Trending, Discovery) show those tabs as the header menu (`Tabs` with `header`); Notifications and Growth keep `?tab=` in the address, the others use `#tab`. Every other sidebar page (owner report 2026-12-28, "most of them have the old one") shows its **sidebar group** as the header menu (`components/GroupMenu.tsx`, A to Z, the open page marked with `aria-current`, items are page links, not tabs): Publish (Approvals, Render Manager, Schedule, Uploads), Discover (Discovery, Trends, Competitor lookup; on a niche page also that page), Channels (Channels, Branding Studio, Channel Trending; on onboarding also that page), Create (Ideas, Calendar and the video editors) and Library (Assets). On a video's editor (Script, Storyboard, Visuals, Voice, Studio, Thumbnails, SEO, Captions) the editors open **for that same video**. Tests: `settingsMenu.test.tsx`. |
| **Channel picker place (owner approved 2026-12-28)** | First row of the sticky top bar, centred between Search and the controls on the right (`ChannelRow` in `TopBar.tsx`, test id `channel-row`): channel picker, mode badges and a compact "+" Add a channel button (`add-channel`, label on hover; text on 2xl screens). The row does not wrap from `lg` up. |
| **Reopen a cancelled video (owner request 2027-01-02, ADR-0056)** | The Script Studio menu opens the last video, not the list, so the **Cancelled videos** card is also at the bottom of every Script Studio video page, and the **Video project** picker lists the channel's cancelled videos last, marked "cancelled (open it to reopen)". Script Studio list: a **Cancelled videos** card lists the chosen channel's cancelled videos (work stays channel by channel, owner 2027-01-02), each with **Reopen this video**; cancelled videos of other channels are only named with their channel ("Choose that channel at the top to reopen it there"), because the RAG video was not in the list (password again), which opens the video's Script Studio page. That page shows the same button; the video comes back paused, and **Resume** continues where it stopped. |
| **AI-label suggestion (owner request 2027-01-01)** | YouTube SEO Studio › AI-content label card › *Your decision on the AI label*: a blue box (`disclosure-suggestion`) says "TubeForge suggests: No label" (or "Show the label") with a reason written from the checked elements, and **Use this suggestion** fills in the choice and the reason. Nothing is saved until the owner presses **Confirm** (the value stays an explicit owner decision, CLAUDE.md NEVER list). The Packaging checklist line for the AI label shows the same suggestion and says where to confirm it. |
| **Next step after choosing a thumbnail (owner report 2027-01-01)** | Thumbnail Creator: once a thumbnail is chosen and the video is in Packaging, a green note (`thumb-next-step`) says "Chosen. Next: open YouTube SEO Studio, finish the packaging checklist there, and press Send to the final checks." with an **Open YouTube SEO Studio** button. Choosing a thumbnail never moves the video by itself: the checklist and **Send to the final checks** do. |
| **Publishing kill switch button (owner request 2027-01-01, Phase 16)** | Upload Manager title row (`PublishingSwitch.tsx`, test id `publishing-switch`), only for `publishing.control`: **Stop uploads** asks for a reason (at least 3 characters) and stops uploads and schedule changes; then a red **Uploads stopped** badge and **Let uploads run again**, which asks for the password. The red banner on every page still shows while it is on. |
| **Channel picker scope (owner report 2026-12-28)** | Render Manager, Uploads, Schedule, Approval Center and Copyright & Policy Center list only the channel picked in the top bar (`components/ChannelScope.tsx`: `usePickedChannel`, `channel_id` in the query key and request) and say so ("Showing <channel> only", test id `channel-scope`). Approvals and policy also show items that belong to no channel. |
| **App name with the brand (owner request 2026-12-28)** | `components/Brand.tsx` `brandLabel()`: the name in the sidebar, top bar and sign-in screen is the brand followed by "TubeForge" ("SEMRS" → **SEMRS TubeForge**); a brand that already says TubeForge is shown once; no brand → "TubeForge". Set in Settings › Branding. |
| **As built — Admin licences, Name and logo, the locked new Admin PC (Phase 15T T2c, D-18)** | **Settings › Admin licences (new Admin PCs)** (owner's PC): the list (name, Gmail, PC code, brand name, Active / Ended / Revoked, end date) with **Show licence** and **Revoke**; the form *Their name*, *Their Gmail*, *Their PC's code* (20 letters and digits), *Ends* (30, 90, 180, 365 or 730 days: every Admin licence ends), *Their name for TubeForge* (optional) → **Make the Admin licence** (password first, ReauthModal) → the text with **Copy** and **Download &lt;name&gt;.tfadmin**. On a new Admin PC the card says *Only the owner's Admin PC makes Admin licences* and shows its own licence's end date and the owner's key. **Settings › Name and logo** (Admin PCs): the name shown instead of "TubeForge" and a logo (PNG/JPEG/WebP ≤ 48 KB, after a name), with a preview; the sidebar, top bar and sign-in screens use them (`components/Brand.tsx`); a team member PC shows its Admin's. **A locked Admin-edition PC** ("This is not the Admin PC") shows *This PC's code* with **Copy the code**, *Paste the Admin licence* (or the `.tfadmin` file), the first time *Choose your password* + repeat → **Open this Admin PC** → the sign-in. |
| **As built — PC licences and the locked worker PC (Phase 15T step T2, ADR-0055)** | **Users and roles** shows *Your Admin key: XXXX-XXXX-XXXX-XXXX*. Each team member has **PC licences** (dialog): their licences (PC code, Active / Ended / Revoked, end date) with **Show key** (every key is saved, locked, on the Admin PC: shown again for copy or download, password first) and **Revoke**; *Their PC's code* (checked: 20 letters and digits) and *Ends* (no end date, after 30, 90 or 365 days) → **Make the licence** → the licence text with **Copy** and **Download &lt;name&gt;.tflicence**. Password re-entry via the ReauthModal. **A worker PC (Team edition) without a licence** shows *Open this PC with your licence* before the sign-in: why it is locked, *This PC's code* with **Copy the code**, *Paste the licence* (or choose the `.tflicence` file), and the first time *Choose your password* + repeat (zod: equal, ≥ 12) → **Open this PC** → the sign-in. |

---

## 32. Channel Trending

*Owner request during Phase 3 (US-4.6, ADR-0025). Screens with sample data now; real data from Phase 7 (ideas) and Phase 13 (own analytics).*

| Item | Specification |
|---|---|
| **Route** | `/channels/:id/trending` |
| **Purpose** | One place to double down on what works **for this channel**: own outliers, variations of own winners, and fresh ideas. |
| **Layout — desktop** | Channel header; three tabs: **Outliers** (own videos ranked by outlier multiple, with KPI tiles: outliers this month, best multiple, median views), **Replicate / Milk** (own winners with variation suggestions and their similarity to the source), **New Ideas** (newest suggested ideas with the reason). |
| **Layout — mobile** | Tabs as a segmented control; tables as cards. |
| **Components** | Tabs, StatTile, DataTable, OutlierBadge (×multiple), VariationCard, SimilarityMeter, SafetyNote |
| **Forms & validation** | Replicate: variation kind (PART_2, NEW_ANGLE, UPDATE, SHORT_FROM_LONG, LONG_FROM_SHORT, SERIES), optional note ≤ 500 chars. |
| **Buttons & actions** | Outliers: Refresh analytics (⚙), Replicate this. Replicate: Create variation idea (blocked when similarity > threshold), Open source on YouTube Studio. New Ideas: Generate ideas (⚙), Shortlist, Open in Idea Generator. |
| **Tables** | Outliers: title, published, views, multiple, engaged views, CTR, AVD. Replicate: source, variation, angle, similarity, state. New Ideas: title, format, reason, similarity, state. |
| **API calls** | GET /channels/{id}/outliers, GET /channels/{id}/replicate, POST /channels/{id}/ideas/replicate 🔁⚙, GET /channels/{id}/ideas?source=AGENT, POST /channels/{id}/ideas/generate 🔁⚙ |
| **Real-time events** | job.finished, state.changed |
| **Permissions** | content.view + analytics.view; create/generate content.edit |
| **Empty state** | Outliers: "No outliers yet — they appear once your videos have 7 days of analytics." Replicate: "Pick an outlier to replicate." New Ideas: "Generate ideas from your trends and winners." |
| **Loading state** | Tile and table skeletons. |
| **Error state** | Per-tab problem card with Retry. |
| **Success state** | "Variation idea created" toast with link to the Idea Generator. Safety note: "Estimates with sources — not a promise of views or earnings." |
| **Compliance** | Own channels only (ADR-0015, ADR-0025): no other channel's videos are ranked or compared. Variations must pass the originality guard (similarity ≤ threshold, owner value-add) and the auditors. |


**Phase 7 step D:**
- **Replicate** uses the real API: the channel's own published videos (test uploads excluded) and the variations made from them. A Replicate request is queued; variations too close to the source are dropped by the worker.
- **New Ideas** lists the channel's suggested ideas, with Generate.
- **Outliers** stays sample data until Phase 13 (own analytics) and says so on the page.

*As built (Phase 13 step E, 2026-12-21, ADR-0050):* **Outliers** uses `GET /channels/{id}/outliers`.
- **Tiles:** Outliers in the last 30 days · Best multiple · Median first-7-day views.
- **Table** (highest multiple first): title ("Video <id> (not made in TubeForge)" for others), multiple badge (×n · big outlier / outlier), first 7 days with "median m of n videos like it" (or "(all formats)"), views, engaged views, average view duration, day 1, and **Replicate this** (TubeForge videos; opens the Replicate dialog for that video).
- **Notes:** how outliers are measured; how many older videos are not ranked; CTR is not in the API.
- **States:** not connected or no analytics permission → a card linking to the Analytics page; not enough data → the server's reason; loading skeleton; error with Retry.
- **Replicate:** each winner shows ×multiple and its level; the biggest outliers come first.

## 33. Pipeline
*Owner request, 2026-11-18 (ADR-0031): "there is no proper pipeline for the workflow of the whole system". The page shows the whole production line, live.*

| Item | Specification |
|---|---|
| **Route** | `/pipeline` (menu: Home) |
| **Purpose** | Show every video on one production line: what is being worked on now, how far it is (%), what comes next, and where the line waits for the owner. |
| **Layout — desktop** | **Channel picker** (synced with the top-bar channel: the board, videos and other work below show the picked channel) and **Channels**: one card per channel with its state (Active, Setting up, …), "private uploads only", videos on the line and how many are working, waiting, your turn, need attention, next phase and published; clicking a card picks that channel (owner request 2026-11-27). Then the **State board** of the picked channel: one card per station (15, in order: Research → Check the research → Script writing → Approve the script → Storyboard → Visuals → Voice-over → Video edit → Check the rough cut → Render → Thumbnail & SEO → Quality & policy checks → Approve publishing → Upload → Analytics). Each card has four boxes: **Inbox** ("from <previous station>", videos that arrived and have not started), **In progress** (with % and "N need attention" when stopped, stalled or blocked), **Complete** (videos that finished this station) and **Forwarded** ("to <next station>", videos handed on and now at the next station). Owner stations are marked "You"; stations of later phases are marked "Phase N". Then **Videos on the line**: per video, a dot per station (done, now, next, later), **Now** (live job: label, status, % bar, stage in plain words, time left) and **Next** (next station; "your turn", "starts by itself" or "arrives in Phase N"). Then **Other work** (ideas, discovery, blueprints of the last 24 h). |
| **Layout — mobile** | Cards stack in one column. |
| **Components** | StateBoard, JobProgress (also used in Script Studio and on the projects list), step dots. |
| **Buttons & actions** | Refresh; links to each video's current step (the page where its next action is, owner report 2026-12-19) and to the page of each other job. |
| **API calls** | GET /pipeline (polled: every 3 s while a job runs, 20 s otherwise: `refresh_s`). |
| **Real-time events** | Polling (ADR-0031); `job.progress` over SSE may come later on the same data. |
| **Permissions** | content.view |
| **Empty state** | "No videos are in production yet. Approve an idea to start one." |
| **Loading state** | Skeleton. |
| **Error state** | Problem card with Retry. |
| **Success state** | State board and the list of videos. A job queued for more than 2 minutes, or running with no news for 10 minutes, shows a hint (is TubeForge running? restart it). A stopped job shows its reason. |
| **Compliance** | Read-only. Owner stations still need the owner's approval; the page never moves a video itself. |

**Step guide on every project page** (owner report 2026-12-19: the Voiceover, Thumbnail, SEO and Caption pages "show no action button"). Each project page works at its own step, so Script Studio, Storyboard, Visuals, Voiceover, Studio, Thumbnails, SEO and Captions show the guide under the project picker (`GET /projects/{id}/where`, every 5 s while TubeForge works, else 20 s):
- all 15 steps as chips (✓ done, the current one highlighted, the ones this page serves ringed);
- **Now: step N, <step>** and whose turn it is, then what to do (on the owner's turn, the exact button and page, e.g. "press Approve script in Script Studio"; on TubeForge's turn, "you don't need to press anything"), with the live bar;
- on a page whose step comes later: "This page opens at step N, <step>. Until then there is nothing to press here"; on an earlier one: "<step> is done for this video";
- **Go to the current step: <step>** links to the page where the next action is; on that page it says the button is below.

**Script Studio** shows the same live bar under the stepper and follows the project to the next station by itself (the new brief or draft loads when the job finishes). In **Script writing** it offers **Write again** with an optional instruction (`retry-script`). In **Script writing** and **Script review** it also offers **Research again** with extra search words (`redo-research`, back to research; owner report 2026-12-06), and from Idea to Script review **Change title and promise** (title, thumbnail text, one-sentence promise; react-hook-form + zod; `PATCH /projects/{id}` with If-Match), so the promise can match what the research covers. The projects list shows a compact bar per project.

**Promise check and refusals (owner request 2026-12-07):**
- **Research review:** when the brief's `promise_check` says the research does not back the promise (and the title and promise are still the ones checked), the brief card shows a yellow box: what has no fact behind it, the suggested title, thumbnail text and promise, and **Use the suggested title and promise** (opens Change title and promise).
- **Refused script:** in Script writing, a red box (`role="alert"`) shows the writer's reason, whether something changed since, and the suggestion, with **Change title and promise to the suggestion**.
- **Suggestions at their boxes:** in Change title and promise, each box (Working title, Thumbnail text, What the viewer will get) has "Suggestion: …" and a **Use** button under it, plus **Use all suggestions**. The Write again box shows "Suggested note: …" with **Use this note** (a general note when there is no suggestion).
- **Automatic change (owner request 2026-12-08):** when research or the writer switched the title, thumbnail text and promise by itself, a box shows why, a before/now table for the three boxes, and **Undo: put the old title and promise back** (a PATCH with the old wording).
- **No repeat press:** after a refusal, **Write again** stays disabled until a note is typed or the title, promise or research changed, with the reason under the box.

## 34. Test plan for the frontend (Phase 2 onward)
- **Phase 2 (shell):** all 31 routes render with mocked data in all four states. A Playwright test visits each route × state via MSW (Mock Service Worker) scenarios.
- **Emergency Stop** button is visible on every route (Playwright asserts it on all 31).
- **axe** accessibility scan per route: no serious or critical violations.
- **Visual regression** (Playwright screenshots, desktop + mobile) for key pages: 1, 13, 15, 22, 25, 26.
- **Contract:** the generated TS client is compiled with `tsc --strict` in CI. A breaking API change fails the build.
