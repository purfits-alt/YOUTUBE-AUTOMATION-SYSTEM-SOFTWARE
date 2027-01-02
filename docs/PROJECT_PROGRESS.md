# TubeForge — Project Progress

> Living document. Updated at every checkpoint and at the end of every phase.

**Current phase:** Phase 6 — Niche discovery & trends
**Current step:** see `docs/BUILD_TRACKER.md` (gaps G1–G3 closed 2026-11-15; Phase 7 my part done; current: your Phase 7 demo and blind review). Earlier note: Phase 6 approved and merged to `main` (PR #10) on 2026-11-11. Next: Phase 7 (ideas, research, fact-check & scripts) when the owner says go. The owner's manual real-OAuth test (Phase 4) is still open; it will use the new channel. Phase 5 approved 2026-11-10 (PR #9 merged). The owner's manual real-OAuth test (Phase 4) is still open; it will use the owner's new channel.
**Last updated:** 2026-11-11

---

## Checkpoint log

| Checkpoint | Scope | Status | Date | Owner decision |
|---|---|---|---|---|
| C0 | Discovery questions | ✅ Closed | 2026-11-08 | Answers + defaults recorded below |
| C1 | PRODUCT_REQUIREMENTS.md | ✅ Approved | 2026-11-08 | All proposed defaults OQ-1…OQ-6 accepted |
| C2 | Tech stack, provider matrix, ADRs, fact verification | ✅ Approved | 2026-11-08 | All 18 ADRs accepted + owner added: own-voice cloning (ADR-0019) and optional stock media incl. paid (ADR-0020) |
| C3 | System architecture, state machine | ✅ Approved | 2026-11-08 | Defaults A-1…A-3 accepted; install root `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE` |
| C4 | Frontend, backend, DB, OAuth, YouTube API specs | ✅ Approved | 2026-11-08 | Defaults: TOTP optional (recommended), backup 03:00 PKT, digests daily 09:00 / weekly Mon 09:00, no external editors enabled yet |
| C5 | Agents, prompts, discovery, production, SEO, notifications, audit, cost specs | ✅ Approved | 2026-11-08 | Defaults accepted (2 long + 4 Shorts/week start, originality ≥ 70, provider limits entered in Phase 5, 07:00/06:00/03:00 PKT jobs) + owner added script craft: packaging promise in intro, 10–15 s hook, mid-video re-hooks, honest curiosity/suspense, human voice (US-4.5) |
| C6 | Roadmap, QA, deployment, build instructions, risks, compliance, CLAUDE.md — **SPEC APPROVAL** | ✅ Approved | 2026-11-08 | Full specification approved. Owner asked for a completeness re-check → TRACEABILITY_MATRIX.md added; stale glossary/version items fixed. Defaults: merge planning to `main` via PR; one branch per build phase. |

---

## Phase 0 task list (Step 3 — actionable plan)

| ID | Task | Depends on | Output | Acceptance criteria |
|---|---|---|---|---|
| P0-01 | Inspect repo and planning docs; create repo skeleton | — | `docs/`, git repo | ✅ Done. Master prompt saved; repo initialised |
| P0-02 | Validation of the brief | P0-01 | `PHASE0_VALIDATION_REPORT.md` | ✅ Done (draft). Conflicts, gaps, limits, risks listed |
| P0-03 | Discovery questions (Step 0.1) | P0-01 | Owner answers | ✅ Done. Answers/defaults recorded |
| P0-04 | Product requirements (Step 0.2) | P0-03 | `PRODUCT_REQUIREMENTS.md`, `GLOSSARY.md` | ✅ Approved at C1. Personas, user stories with testable acceptance criteria for all 25 workflow steps, non-goals, success metrics (no revenue promises). Owner approves at C1 |
| P0-05 | Verify platform facts F1–F9 from official sources | P0-03 | Records in `FREE_TIER_PROVIDER_MATRIX.md`, `YOUTUBE_API_INTEGRATION.md` | ✅ Done (F7 not needed — adapter disabled). Each fact has URL + verification date, or is marked `UNVERIFIED` with a design workaround |
| P0-06 | Tech-stack evaluation + ADRs (Step 0.3) | P0-03, P0-05 | `TECH_STACK_EVALUATION.md`, `adr/ADR-0001…` | ✅ Approved at C2 (20 ADRs). ≥2 options per area of Section 4, compared on free status, licence, OS support, hardware, maintenance, testability. One ADR per decision. Owner approves at C2 |
| P0-07 | System architecture + state machine (Step 0.4) | P0-06 | `SYSTEM_ARCHITECTURE.md`, `WORKFLOW_STATE_MACHINE.md` | ✅ Approved at C3 (16 Mermaid diagrams, all parse-checked). 7 required Mermaid diagrams. Components A–N with interfaces and failure modes. All 6 state machines with guards and owners. Owner approves at C3 |
| P0-08 | Interface specs (Step 0.5) | P0-07 | Frontend, backend, DB, OAuth security, YouTube API docs | ✅ Approved at C4. All 31 pages fully specified (4 states each). Every endpoint typed. Every table with constraints and indexes. Owner approves at C4 |
| P0-09 | Domain specs (Step 0.6) | P0-07 | Agent architecture, prompts, discovery, production, SEO, notifications, audit, cost docs | ✅ Approved at C5. All 32 agents follow the template in §7.2. Prompts versioned with JSON schemas. Audit blocking rules defined. Owner approves at C5 |
| P0-10 | Roadmap + ops docs (Step 0.7) | P0-08, P0-09 | Roadmap, testing, deployment, build instructions, risk register, compliance checklist, `CLAUDE.md` | ✅ Approved at C6. Each build phase lists tasks, files, acceptance tests, demo script and free-tier check ✔. **C6 spec approval** |

### Build-phase dependency outline (preliminary; finalised in P0-10)

```
P1 Foundation ─┬─ P2 Frontend shell
               └─ P3 Backend/DB/Auth ── P4 OAuth + quota ledger (+ test-only upload)
                                     └─ P5 Orchestrator + Gateway ─┬─ P6 Niche/Trends
                                                                   ├─ P7 Ideas/Research/Scripts ── P8 Storyboard/Images/Voice ── P9 Render
                                                                   │                                                           └─ P10 Thumbs/SEO
                                                                   └──────────────────────────────── P11 Auditing (gates P12)
                                                                       P12 Upload/Schedule ── P13 Analytics/Optimisation (+ comment moderation)
                                                                       P14 Notifications ── P15 Security/E2E/Deploy ── P16 Launch
```

---

## C0 answers (closed 2026-11-08 — owner said "use defaults" for open items)

| Q | Answer | Source |
|---|---|---|
| 1 Hardware | Windows 10, 8 GB RAM, no GPU → **H-LITE** profile (validation report §10). Free disk: unknown → installer checks for ≥ 60 GB and warns | Owner / default |
| 2 Channels / languages | Languages supported: EN, ES, FR, DE, UR. **Launch: 1 channel, English.** Others added after launch review | Owner / default |
| 3 Timezone / notifications | Asia/Karachi. **In-app + Telegram** (email optional, off) | Owner / default |
| 4 Own voice / camera | Unknown → owner-voice recording supported and **recommended**; TTS allowed with value-add checks | Default |
| 5 Niches | None preset → Phase 6 discovery runs open, owner picks | Default |
| 6 Google Cloud / test channel | Not yet → setup guide in DEPLOYMENT_GUIDE, needed before Phase 4 | Default |
| 7 Docker | **Native Windows install primary**; Docker for CI/dev only | Default |
| 8 GitHub repo | `purfits-alt/YOUTUBE-AUTOMATION-SYSTEM-SOFTWARE` (**public**) | Owner |
| 9 Dashboard access | **Localhost only** (`127.0.0.1`) | Default |
| 10 Policy identity / revenue scope | Identity: individual owner, name & email filled in before Phase 4. **No monetary analytics scope** for now | Default |
| D-10 Windows 10 EOL | **Accept risk** with mitigations: localhost-only, encrypted token store, OS-keyring key, updated browser/AV; recorded in RISK_REGISTER | Default |

## Open decisions (beyond C0 questions)
- **Sound library (Phase 15S, owner request 2026-12-26):** more music moods plus separate nature/ambience sounds, automatic and by hand. Owner: build "After Phase 15". Open: before or after Phase 15T — ask when Phase 15 ends.

| ID | Decision | Decide at |
|---|---|---|
| D-1 | Task queue — **decided: Procrastinate (ADR-0004)** | ✅ C2 |
| D-2 | Orchestration — **decided: custom PG state machine (ADR-0005)** | ✅ C2 |
| D-3 | Frontend — **decided: Vite + React SPA (ADR-0006)** | ✅ C2 |
| D-4 | Visuals — **decided: non-generative default, image adapter disabled (ADR-0010)** | ✅ C2 |
| D-5 | TTS — **decided: owner voice > Kokoro > Piper (ADR-0008)** | ✅ C2 |
| D-6 | Privacy-policy hosting — **proposed: GitHub Pages of this public repo (free); domain verification only needed if consent screen goes "In production" with sensitive scopes — detailed in Step 0.5** | C2/C4 |
| D-7 | Dashboard network exposure — **decided: localhost only** | ✅ C0 |
| D-8 | Monetary Analytics scope — **decided: not now** (C0); **changed by the owner 2026-12-26** (TEAM_ROLES_PLAN §5): read-only, Admin PC only, opt-in per co-owned channel (Phase 15T T5) | ✅ C0 · ✅ 2026-12-26 |
| D-9 | Media retention & backup — **decided: 30-day intermediates, daily DB+secrets backup** | ✅ C1 |
| D-10 | Windows 10 EOL — **decided: accept risk with mitigations**; update: enrol in free consumer ESU (to Oct 2027) | ✅ C0 / C2 |
| D-11 | Research data policy under YouTube Data Aggregation rule — **decided: conservative (ADR-0015)** | ✅ C2 |
| D-12 | Publishing safety after F1 reversal — **decided: explicit privacy, private by default (ADR-0016)** | ✅ C2 |
| D-13 | Owner voice cloning — **decided: OpenVoice V2 converter (default) + Chatterbox zero-shot (optional), owner-only with consent (ADR-0019)** | ✅ C2 |
| D-15 | Install location — **decided: `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE`** (all program/data/DB/models on D:) | ✅ C3 |
| D-14 | Stock media — **decided: manual import always; Pexels/Pixabay optional; paid APIs disabled, budget 0 (ADR-0020)** | ✅ C2 |
| D-17 | Team edition AI keys — **decided (owner, 2026-12-27): every member uses their own free keys from their own Gmail, entered on their own PC; the Admin's keys are never shared; the Admin gives only the PC licence (Gmail + role + PC)** (ADR-0055 amendment) | ✅ |
| D-18 | New Admin PCs (C3) — **decided (owner, 2026-12-27):** a separate, fresh Admin (a white-label customer or the owner's second business) opens only with an **Admin licence** the owner makes on C1 (name, Gmail, PC code, end date; saved, shown again); it then makes its own Admin key and is fully separate from C1. a) its own name and logo instead of "TubeForge"; b) every Admin licence has an end date (renewable); c) **only the owner, on C1, makes Admin licences**: a C3 Admin cannot; d) any payment happens outside TubeForge, with no paid service or billing (ADR-0055 amendment) | ✅ built in T2c (2026-12-27) |
| D-16 | Optional external editors (Canva, CapCut, InShot, Filmora, any other) — **decided: built-in default + optional hand-off/re-import picker (ADR-0021)** | ✅ owner request, Step 0.5 |

---

## Phase 0 summary (for C6)
- 26 planning documents in `docs/` + 21 ADRs + root `CLAUDE.md`. All 19 Mermaid diagrams parse-checked.
- Owner additions incorporated: own-voice recording/cloning (ADR-0019), optional stock media incl. paid (ADR-0020), optional external editors (ADR-0021), install root on D:, script craft (US-4.5).
- Unresolved items, dependencies and limitations: see `RISK_REGISTER.md` → "Unresolved items carried into build".

## Phase reports

### Phase 1 — Foundation & repository · report 2026-11-08 · branch `phase-1-foundation` · ✅ accepted 2026-11-08 (PR #4 merged; owner: "go ahead")

**Plan (from IMPLEMENTATION_ROADMAP Phase 1):** monorepo, uv + FastAPI health/readiness, Vite+React placeholder, PostgreSQL + Alembic + Procrastinate (with Windows spike), light/heavy workers, tooling and CI (Linux + Windows path with spaces), `tubeforge.ps1`, RAM measurement.

1. **Modules implemented**
   - `tubeforge.config`: settings from env → TOML → defaults. **Loopback-only host enforced.** Windows default home `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE`.
   - `tubeforge.logging`: structlog JSON with secret redaction (keys + Google/Groq/Telegram/Bearer/DSN-password patterns).
   - `tubeforge.main`: `/healthz`, `/readyz` (DB, queue schema, data dir) as problem+json; Host-header guard (DNS-rebinding defence); serves the built SPA or a placeholder.
   - `tubeforge.db.session`, `tubeforge.queue`: Procrastinate behind a `JobQueue` interface; queues per SYSTEM_ARCHITECTURE §4-E; light (4) and heavy (1) profiles.
   - `tubeforge_workers`: worker CLI (`--queues light|heavy`, `--once`) and smoke tasks.
   - `apps/web`: React 19 + Vite 8 + TS strict placeholder showing backend status.
   - `tools/check_traceability.py`, `tools/check_licenses.py`.
   - `infra/windows/tubeforge.ps1` (doctor / setup / start / stop / status, PowerShell 5.1) and `get-tubeforge.ps1` (download to D:).
2. **Files created/modified:**
   - `pyproject.toml`, `uv.lock`, `apps/api/{alembic.ini, migrations/*, tubeforge/*}`, `workers/tubeforge_workers/*`
   - `apps/web/*` (package.json, pnpm-lock.yaml, src, tests/e2e, configs), `packages/shared/enums.json`
   - `tools/*`, `tests/{conftest.py, unit/*, integration/*}`, `infra/windows/*`, `infra/compose/*`
   - `.github/workflows/ci.yml`, `.pre-commit-config.yaml`, `.gitleaks.toml`, `.gitignore`, `.env.example`, `site/index.html`
   - Updated: `CLAUDE.md` (verified commands), `README.md` (Windows/D: quick start), ADR-0004 (spike result).
3. **Database changes:** Alembic revision `0001` = Procrastinate queue schema (upgrade and downgrade, both tested). No application tables yet (Phase 3).
4. **APIs implemented:** `GET /healthz`, `GET /readyz`, `GET /` (dashboard), `GET /api/docs` and `/api/openapi.json` (dev only; hidden in prod).
5. **Agents created:** none (Phase 5+). Smoke tasks `tf:mnt.ping` (light) and `tf:heavy.ping` (heavy) prove both worker profiles.
6. **Tests executed (Linux, this session):**

   | Suite | Result |
   |---|---|
   | Python (unit + integration, real PostgreSQL 16) | **43 passed** |
   | ruff lint + format | pass |
   | mypy --strict | pass (12 files) |
   | Web: vitest | **2 passed** |
   | Web: eslint + prettier | pass |
   | Web: tsc strict | pass |
   | Web: build | pass (220 kB JS, 69 kB gzipped) |
   | Playwright e2e (desktop + mobile, real API + DB + built web) | **4 passed** |
   | Traceability check | pass |
   | pip-audit | 0 known vulnerabilities |
   | pnpm audit | 0 (a moderate dev-only `minimatch` advisory was fixed via a pnpm override to 11.0.1) |
   | Licence gate (Python + web) | pass |

   The licence-gate test caught a real gap ("GNU Affero …" was not matched) and it was fixed.
   **Not run here:** gitleaks (running an external binary was not permitted in this session; it runs in CI) and the Windows CI job (runs on GitHub after push; see the Actions tab).
7. **Free-tier services used:** none at runtime. Tooling: PostgreSQL, Python/uv, Node/pnpm, Procrastinate (MIT), GitHub Actions (free for public repo). **This phase introduces no paid dependency: ✔**
8. **Resource consumption (idle, Linux container):** API ≈ 94 MB · light worker ≈ 54 MB · heavy worker ≈ 54 MB · PostgreSQL (all backends) ≈ 350 MB RSS (shared memory counted per process, so this overstates it) → **≈ 550 MB total**. Target ≤ 1.5 GB ✔. Owner's Windows PC (2026-11-08): the first `status` showed 4 MB per process because it measured only the `.venv\Scripts` launcher, not its Python child; fixed (now sums the process tree and prints a total). **Windows (owner PC, idle, after fix): API 97 MB · light worker 67 MB · heavy worker 67 MB → 231 MB for TubeForge** (PostgreSQL not included; even with the Linux PostgreSQL figure the total stays well under 1.5 GB ✔).
9. **Known limitations:**
   - **Owner demo, 2026-11-08 (Windows 10 Pro 19045, 7.9 GB RAM, PS 5.1):** `doctor` → PostgreSQL 16 installed (data on D:) → `setup` → `start` (api + both workers, readiness `ready`) → dashboard placeholder opened at http://127.0.0.1:8765 → `stop`. ✔
   - Fixes from the owner run (branch `claude/vigilant-tesla-lkhgme`): README execution-policy/Unblock-File step; uv cache moved to `app\.cache\uv` (hardlink warning); `setup` now verifies the postgres password (psql `-w`, 3 attempts, exit codes checked, pgpass written only on success; previously a failed login could leave a pgpass entry for a role that didn't exist); `status`/`stop` cover the launcher's child processes. These script changes still need the Windows CI job or an owner re-run to confirm.
   - The hidden password prompt is awkward to use (no echo, paste unreliable). Workaround used: `setup -NonInteractive` with `TUBEFORGE_PG_SUPERUSER_PASSWORD`. Better UX deferred to Phase 15 installer.
   - `setup` does not yet install PostgreSQL, Python or FFmpeg automatically. It checks for them and prints install hints (automated installers: Phase 15).
   - The idempotency key currently maps to Procrastinate's queueing lock (blocks duplicate *waiting* jobs). Durable exactly-once via `job_meta` comes in Phase 5.
   - Opening a PR from this session is blocked (GitHub CLI not authorised). Pushing works.
   - ~~No LICENSE file~~ resolved 2026-11-08: owner chose **MIT** (ADR-0022, `LICENSE`).
10. **Remaining tasks for Phase 1 acceptance:**
    - ~~Windows CI job green~~ ✔ (PR #4). The web job's post-step `uv cache prune` timed out because the e2e API ran under `uv run`; fixed in CI after the merge.
    - ~~Owner runs the demo on their PC~~ done 2026-11-08 ✔.
    - ~~Record the Windows memory figure~~ done: 231 MB (fixed `status` confirmed working on Windows) ✔.

**Demo script (owner):** see README "Get it onto your PC" → `tubeforge.ps1 doctor` → (install PostgreSQL 16 if missing) → `tubeforge.ps1 setup` → `tubeforge.ps1 start` → browser shows "TubeForge is running · Backend: ok" → `tubeforge.ps1 status` → `tubeforge.ps1 stop`.

**Open questions for the owner:** (1) ~~Licence~~ MIT, decided 2026-11-08 (ADR-0022). (2) Remote Control folder sharing for D: (lets Claude work directly on the PC).


### Phase 2 — Frontend shell · report 2026-11-08 · branch `claude/vigilant-tesla-lkhgme` · merged to `main` (PR #5) · ✅ approved by the owner 2026-11-08

**Plan (IMPLEMENTATION_ROADMAP Phase 2, FRONTEND_SPECIFICATION §0–§32):**
1. Shell: grouped sidebar (desktop), icon rail (tablet), bottom tab bar + drawer (mobile); top bar; light/dark/system theme via CSS tokens; `i18n/en.json`.
2. Global elements (mocked): Emergency Stop (confirm + reason; clearing needs re-auth), channel switcher with mode badge and Private-only badge, quota/usage meter, notification bell, `Ctrl+K` search, global banners.
3. All 31 routes from a single page registry; data comes through the API client from **MSW** mock handlers. A dev scenario switcher forces empty / loading / error / success on any page.
4. Shared components: DataTable (TanStack Table), StatTile, StateCard, ProblemDisplay (problem+json), ConfirmDialog, ReauthModal, Toasts, SSE client stub.
5. OpenAPI pipeline: stub spec in `packages/shared/openapi.stub.json` → `openapi-typescript` → typed `openapi-fetch` client; CI fails if the generated file is stale. Replaced by the FastAPI spec in Phase 3.
6. Tests: Vitest component tests; Playwright 31 routes × 4 states (124), axe per route (0 serious/critical), mobile 390×844 for pages 1/22/27, visual snapshots of key pages.

Page-specific editors, forms and charts (e.g. weight sliders, script editor, analytics charts) arrive with their feature phases; Phase 2 gives each page its layout frame, mocked table/tiles and actions.

**Owner additions during the phase:** "a premium dashboard", "icons, animation and Lottie" → ADR-0023 (own design tokens, inline icons, SVG charts, CSS motion, our own Lottie animations; all respect "reduce motion").

1. **Modules implemented**
   - Shell (`apps/web/src/app`, `components/Navigation.tsx`, `TopBar.tsx`, `Banners.tsx`): dark "studio" sidebar with logo and group icons (≥1024 px), icon rail (640–1023 px), bottom tab bar + drawer (<640 px); top bar with Emergency Stop, `Ctrl+K` search, channel switcher with mode and Private-only badges, quota meter, notification bell, theme (light/dark/system).
   - Global elements (mock): Emergency Stop (2 clicks, optional reason, pulsing when active; clearing asks for the password via step-up), banners (Emergency Stop, kill switch, Private-only, token expiring, backend offline).
   - 31 routes from one registry (`pages/registry.ts`), texts in `i18n/en.json`. Pages 2–31 share `PageView` (hero, actions, KPI tiles, sortable table, four states); page 1 Overview has its own layout (live Lottie orb, KPI tiles with count-up + sparklines, 14-day views chart, quota rings, pipeline funnel, approvals, alerts, schedule, activity). Project pages 11–18 show the Project header (state stepper, blocking guards).
   - Shared components: DataTable (TanStack Table), StatTile, StateCard (with Lottie), ProblemDisplay (problem+json, code + request id), Dialog/ConfirmDialog (native `<dialog>`), ReauthModal (react-hook-form + zod; retries the request after step-up), Toasts (ARIA live), SSE event-bus stub, icons, charts, Lottie player (lazy).
   - Mock backend: MSW handlers (`mocks/`) for all page endpoints, `/shell`, Emergency Stop, step-up and search. Scenario switcher (`?scenario=` or dev toolbar) forces empty/loading/error/success.
   - OpenAPI pipeline: `packages/shared/openapi.stub.json` → `openapi-typescript` → typed `openapi-fetch` client; `api:check` in CI fails on drift.
   - API: deep links (`/approvals`, `/projects/p-101/script`, …) now serve the SPA; API paths and missing files stay 404.
   - `tools/gen_lottie.py`: generates the three Lottie animations (original artwork).
2. **Files created/modified:** `apps/web/{src/**, tests/e2e/*, public/mockServiceWorker.js, package.json, pnpm-lock.yaml, vite.config.ts, tsconfig.json, playwright.config.ts, .prettierignore}`, `packages/shared/openapi.stub.json`, `apps/api/tubeforge/main.py`, `tests/unit/test_api_system.py`, `tools/gen_lottie.py`, `.github/workflows/ci.yml`, `CLAUDE.md`, ADR-0023 (+ ADR-0006 amended, ADR index), `FRONTEND_SPECIFICATION.md` stack line.
3. **Database changes:** none.
4. **APIs implemented:** none real (mocked in the browser). Backend change: SPA deep-link fallback.
5. **Agents created:** none.
6. **Tests executed (Linux, this session):**

   | Suite | Result |
   |---|---|
   | Vitest (registry, app shell incl. Emergency Stop + step-up, search, states, DataTable, tones) | **17 passed** |
   | Playwright routes × states (31 × 4) | **124 passed** |
   | axe WCAG 2.2 AA, 31 routes × light/dark | **62 passed** (0 serious/critical) |
   | Mobile 390×844 (pages 1, 22, 27 + tab bar/drawer) | **4 passed** |
   | Shell (Emergency Stop flow, theme, Ctrl+K, scenario switcher, all 31 sidebar links), smoke | **9 passed** |
   | Visual snapshots (4 key pages × light/dark) | **8 passed** |
   | Python unit (incl. new SPA fallback test), ruff, mypy --strict, traceability | pass |
   | eslint + prettier, tsc strict, `api:check`, build | pass |
   | Web licence gate (prod deps), pnpm audit (high) | pass / 0 vulnerabilities |

   Two axe findings were real and fixed: low contrast of the page number on the active menu item, and the scrollable KPI row not being keyboard-focusable. Axe and visual tests run with reduced motion, so they measure the final page and not a card halfway through its fade-in.
   **Not run here:** Python integration tests (need PostgreSQL; they run in CI).
7. **Free-tier services used:** none. New dependencies, all free: react-router, TanStack Query/Table, msw, openapi-fetch/openapi-typescript, react-hook-form, zod, Tailwind, lottie-web (MIT), Inter font (OFL-1.1), axe-core/playwright (MPL-2.0, dev only). **This phase introduces no paid dependency: ✔**
8. **Resource consumption:** build JS ≈ 585 kB (180 kB gzip) main + 437 kB MSW (Phase 2 only) + 169 kB Lottie player (lazy, 47 kB gzip). No new server processes.
9. **Known limitations:**
   - All data is mocked; buttons show a "queued (mock)" toast. Real data, auth and permissions arrive in Phase 3.
   - Page-specific editors, forms and charts (script editor, weight sliders, timeline, analytics charts) arrive with their feature phases; Phase 2 gives each page its frame, KPIs, table and actions.
   - The step-up mock accepts any password except "wrong".
   - Visual snapshots: the first baselines (rendered in this session) differed from GitHub's runner by ~2 % of pixels (font anti-aliasing), so baselines are now rendered by CI itself: a commit message containing `[update-snapshots]` makes the web job run the full suite, rewrite the screenshots and commit only that folder.
   - **Fixed after the first CI run (Windows job):** `status`/`stop` walked process trees by parent ID only; with Windows PID reuse, unrelated processes were counted (3.4 GB) and `stop` killed the CI shell. Now a child must start after its parent and be one of TubeForge's own executables, and a stale pid file pointing at another program is ignored. CI now fails if the memory total is implausible or a TubeForge process survives `stop`.
10. **Remaining tasks for Phase 2 acceptance:** ~~CI green on the PR~~ ✔ (PR #5 green on all four jobs, merged 2026-11-08); owner demo below; owner replies "approved".

**Demo script (owner):** `git pull` in `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app` → install Node.js 22 LTS from nodejs.org and then `npm install -g pnpm@10.28.0` (one time, free) → `tubeforge.ps1 setup` (now builds the dashboard) → `tubeforge.ps1 start` → open http://127.0.0.1:8765 → click through every sidebar item → use "Scenario (dev)" bottom-right to show empty / loading / error → press Emergency Stop (add a reason) → clear it (any password) → `Ctrl+K` and search "thumb" → switch Theme to Dark → make the window phone-sized.

### Phase 3 — Backend, database & auth · report 2026-11-08 · branch `claude/vigilant-tesla-lkhgme` · ✅ approved by the owner 2026-11-08

**Plan (IMPLEMENTATION_ROADMAP Phase 3):** full schema + migrations; repository with channel scoping, optimistic locking, soft delete; owner auth with 2FA, sessions, CSRF, Host/Origin checks, lockout, step-up; RBAC on every route; audit log hash chain + security events; secrets (AES-GCM, Credential Manager); controls & settings API; problem+json, idempotency, cursor pagination, SSE; wire the dashboard to the real API with a generated client and a committed OpenAPI snapshot; contract tests.

1. **Modules implemented**
   - **Schema:** `tools/gen_schema_sql.py` generates the DDL for all **80 tables** from DATABASE_SCHEMA.md (ADR-0024): enum CHECKs from `enums.json`, FKs after all tables, `updated_at` triggers, append-only triggers on (AO) tables. Migrations 0002 (schema) and 0003 (41 permissions, 4 roles, settings row). `upgrade head` / `downgrade base` both work.
   - **Repository** (`db/repository.py`): explicit `ChannelScope` on every scoped query (out of scope = 404), `update_versioned` (optimistic locking), soft delete. Typed ORM models for the tables Phase 3 uses.
   - **Secrets** (`secrets/`): AES-256-GCM, HKDF per-purpose keys, AAD `table:column:row_id`; master key in Windows Credential Manager (`keyring`), test-only env key refused in prod on Windows.
   - **Auth** (`api/v1/auth.py`, `auth/`): Argon2id; lockout (5 failures / 15 min → 423); signed session cookie (HMAC, HttpOnly, SameSite=Strict, idle 8 h / absolute 7 d, rotated on login and MFA); double-submit CSRF; Origin check; TOTP enrol/confirm/verify/disable with QR and 10 one-time recovery codes; 5-minute step-up (`/auth/reauth`); password change (≥ 12 chars + zxcvbn ≥ 3, other sessions revoked); sessions list/revoke.
   - **RBAC** (`api/deps.py`): `require("perm")` on routes; denial → 403 + `PERMISSION_DENIED` event. A test walks every `/api/v1` route and fails if one has no rule; only login is public.
   - **Audit** (`audit/`): SHA-256 hash chain under an advisory lock; `/audit-log` (cursor pages), `/audit-log/verify-chain`, `/security-events`. Every write route writes exactly one row.
   - **Controls & settings** (`api/v1/system.py`): Emergency Stop (press: `emergency.activate`; clear: `emergency.clear` + step-up), publishing kill switch, kill switches; settings with ETag / If-Match (428 / 412). Recorded and broadcast now; enforced by the orchestrator/workers from Phase 5.
   - **Cross-cutting:** problem+json everywhere (documented on every route), Idempotency-Key (replay / 422 mismatch, 24 h), cursor pagination, SSE `/events/stream` with Last-Event-ID replay.
   - **Admin CLI:** `tubeforge-admin init-keys | create-owner | has-owner | reset-password`. `tubeforge.ps1 setup` now creates the master key and asks for the owner account; new `tubeforge.ps1 reset-password`.
   - **Web:** sign-in and 2FA screens; real Emergency Stop (Idempotency-Key, password re-entry to clear), live updates over SSE (other tabs see Emergency Stop at once), account menu with Sign out; **Settings** (general settings, 2FA with QR + recovery codes, password, sessions) and **Audit & Security Center** (audit log, verify chain, security events) use the real API. Other pages keep mock data until their phases.
   - **Contract:** `packages/shared/openapi.json` (committed, test fails if stale) → generated TS client; schemathesis property tests on every GET endpoint.
2. **Files created/modified:** `apps/api/tubeforge/{admin.py, api/*, audit/, auth/, events/, secrets/, db/{ids.py, models/, repository.py, schema_v1.sql}, main.py}`, `apps/api/migrations/versions/0002_*, 0003_*`, `tools/{gen_schema_sql.py, export_openapi.py}`, `packages/shared/{openapi.json, openapi.stub.json}`, `apps/web/src/{app/AuthGate.tsx, pages/{SecurityPage,SettingsPage}.tsx, components/UserMenu.tsx, lib/{api/client.ts, useBackend.ts, sse.ts}, mocks/testApi.ts}`, e2e (`global-setup.ts`, `stateful.spec.ts`), `infra/windows/tubeforge.ps1`, CI, docs (DATABASE_SCHEMA, DEPLOYMENT_GUIDE, FRONTEND/ADR index, CLAUDE.md, ADR-0024).
3. **Database changes:** migrations 0002 + 0003. Schema document additions (fixed in the document first): `idempotency_keys`, `user_recovery_codes`, `sessions.reauth_at` — the API/security specs required them but the approved schema had no place for them.
4. **APIs implemented:** 22 under `/api/v1` (auth ×11, controls/settings ×8, audit/security ×3) + `/events/stream`; `/readyz` now also checks the master key.
5. **Agents created:** none (Phase 5).
6. **Tests executed (Linux, this session):**

   | Suite | Result |
   |---|---|
   | Python unit + integration (real PostgreSQL 16) | **88 passed** |
   | Contract (schemathesis: every GET endpoint, generated cases; status codes, content types, schemas, Allow, positive-data acceptance) | **pass (25 groups)** |
   | Vitest (incl. sign-in, sign-out, settings If-Match, security, Emergency Stop + re-auth) | **22 passed** |
   | Playwright: routes × states (124), axe light/dark (62), mobile (4), shell/smoke (7) | **198 passed** |
   | Playwright stateful (Emergency Stop live across tabs + re-auth, audit page, sign-in/out + axe) | **3 passed** |
   | Visual snapshots | to be re-rendered by CI (`[update-snapshots]`): the top bar gained Sign out |
   | ruff, mypy --strict, eslint, prettier, tsc, `api:check`, OpenAPI snapshot, schema-SQL sync, traceability | pass |
   | gitleaks (tree + branch commits), pip-audit, pnpm audit, licence gate | clean |

   Real defects the tests found and fixed this phase: non-IP client addresses broke `inet` columns; sign-out left the app open; the app did not render when service workers are blocked; the contract documented `application/json` errors instead of problem+json, dropped the 405 `Allow` header for multi-method paths, used a regex that differs between Python and JSON Schema, and documented times as JSON-Schema `time` (needs an offset) — settings times are now `HH:MM`; cursors now have a documented pattern.
7. **Free-tier services used:** none. New dependencies (all free): argon2-cffi, pyotp, cryptography (≥ 50.0.2: four advisories fixed in 48–50), keyring, segno, zxcvbn; dev: schemathesis. **This phase introduces no paid dependency: ✔**
8. **Resource consumption:** unchanged process count; Argon2 uses 64 MiB for ≈ 0.1–0.3 s per sign-in.
9. **Known limitations:**
   - Emergency Stop / kill switches are recorded, audited and broadcast, but nothing runs yet to stop (enforcement in Phase 5).
   - SSE uses an in-process buffer (API process only); worker events join via PostgreSQL LISTEN/NOTIFY in Phase 5.
   - Separate auditor / read-only DB roles arrive with the auditors (Phase 11); append-only tables are protected by triggers.
   - Expired `idempotency_keys` are skipped on read; the cleanup job comes with the maintenance queue (Phase 5).
   - General rate limiting (600/min) is not implemented yet (login is protected by the lockout); planned for Phase 15.
   - Only the OWNER role is used; channel-scoped roles are modelled and tested but no UI to invite users (out of scope v1).
10. **Remaining tasks for Phase 3 acceptance:** CI green (incl. Windows `init-keys` against real Credential Manager and CI-rendered snapshots); owner demo; owner replies "approved".

**Owner request during Phase 3 — Channel Trending (2026-11-08):** Outliers, Replicate / "milky" videos and New Ideas. Owner decisions: **own channels only** for outliers (YouTube data policy, ADR-0015), **variations of own winners** with an originality guard (similarity ≤ 0.70 + owner value-add; near copies refused), **plan + screens now**. Done: US-4.6, ADR-0025, FRONTEND_SPECIFICATION §32 (test plan moved to §33), A08 variation mode, API endpoints, schema (`video_ideas.source` + REPLICATE, `based_on_youtube_video_id`, `variation_kind`, `similarity_to_source`), roadmap (Phase 7 variation mode, Phase 13 outliers), compliance line; **Page 32 Channel Trending** (Channels group) with three keyboard-accessible tabs on sample data and the replicate dialog (the guard refuses "Updated version" in the sample). Tests: Vitest 23, Playwright 128 route×state cases + axe for page 32. Also fixed: the menu highlighted "Channel Manager" on every /channels/… page (links now match exactly).

**Demo script (owner, Windows):** `git -C "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app" pull` → `tubeforge.ps1 setup` (creates the master key; asks your e-mail, name and a password) → `tubeforge.ps1 start` → sign in → Settings › Two-factor sign-in › scan the QR with a phone authenticator, enter the code, save the recovery codes → press Emergency Stop (red banner on every page; open a second tab to see it appear there too) → clear it (asks your password and code) → Audit & Security Center › Verify chain → Channels › Channel Trending: switch tabs, press Replicate this, try "Updated version" (refused as too similar) and "New angle" (created).

### Phase 4 — Channel onboarding, OAuth & quota ledger · report 2026-11-09 · branch `claude/vigilant-tesla-lkhgme` · merged to `main` (PR #8) by the owner 2026-11-09 ("merged, go ahead with phase 5") · manual real-OAuth test still open

**Plan (from IMPLEMENTATION_ROADMAP Phase 4), in four steps:**
- **P4-A YouTube core** ✅ — `youtube/errors.py` (classification §7), `youtube/quota.py` (buckets, PT day + PKT reset time, reservations under an advisory lock, ledger, research share, forecast), migration 0004 seeding `quota_config` with the costs verified 2026-11-08, `youtube/client.py` `SafeYouTubeClient` preflight I-1…I-12 (I-4 refuses non-test uploads until Phase 9; I-12 refuses auto-publish until Phase 14) and an httpx REST client (ADR-0026). ORM models for the Phase 4 tables. 5-second private test clip (`youtube/assets/test_clip.mp4`, own artwork). `tzdata` added so time zones work on Windows.
- **P4-B OAuth** ✅ — OAuth client registration (secret encrypted), PKCE loopback flow (`/oauth/callback` on 127.0.0.1:8765), identity confirmation via `channels.list mine=true`, token refresh → NEEDS_REAUTH, revoke + 7-day data deletion, token-health job with Testing-mode 7-day warnings. Mocked Google in tests (a fake that verifies PKCE). Added `GET /channels/{id}/oauth/identity` so the owner sees the signed-in channel before confirming; `tubeforge.notifications.notify_owners` (dedup window) shared by preflight and OAuth.
- **P4-C Channels & test upload** ✅ — Channels API (CRUD, start-onboarding/pause/resume/disconnect/reconnect, publishing rules, private-only/mode with step-up), 10 onboarding steps, resumable private test upload job (8 MiB chunks, persisted offset, resume, idempotent) with a fault-injection test, retention jobs (cache purge, deletion tasks, 30-day re-auth check), minimal notifications + bell count. Built: `channel_lifecycle.py` (allowed moves + workflow_transitions), `youtube/uploads.py` (resumable engine, encrypted session URI, offset committed after each chunk), `youtube/retention.py`, `/uploads`, `/quota`, `/notifications`; the upload job is created in the same DB transaction as the upload record (`queue.defer_in_transaction`). Duplicate guard via the uploads playlist after an expired session is deferred to Phase 10 (a test upload fails instead).
- **P4-D Web, site & docs** ✅ — Channel Manager + Onboarding pages on the real API, bell, `site/privacy.html` + `site/terms.html` (DP-5), owner guide for the Google Cloud project (no billing), OAuth Desktop client and test channel, e2e + CI, phase report. Then the one **manual** real OAuth + private upload on the owner PC.

**Decisions so far:** ADR-0026 (httpx instead of the Google client libraries). Fix: the schema generator now keeps commas inside quoted defaults together (`min_audit_scores`).

**Phase 4 report (TESTING_AND_QA §7)**

1. **Modules implemented**
   - `youtube/errors.py`: sorts Google errors into classes (§7).
   - `youtube/quota.py`: buckets, the PT quota day with the reset time also shown in PKT, reservations under an advisory lock, a ledger row for every call, the research share, and a 7-day forecast.
   - `youtube/client.py`: **SafeYouTubeClient** runs preflight checks I-1…I-12 before every upload, and its httpx client only talks to allowed hosts (ADR-0026).
   - `youtube/oauth.py`: PKCE loopback sign-in, encrypted tokens, identity confirmation, refresh, NEEDS_REAUTH handling, the token health job, and disconnect with revoke.
   - `youtube/uploads.py`: resumable upload engine and the private test upload.
   - `youtube/retention.py`: DP-2/3/4 retention rules.
   - `channel_lifecycle.py`: channel state machine and onboarding steps.
   - `notifications.py`: shared helper for in-app notifications.
   - `queue.defer_in_transaction`: creates a queue job in the same transaction as the database row.
   - Worker jobs: `yt.upload`, plus 5 scheduled maintenance jobs.
   - Web, now on the real API: Channel Manager, Channel Onboarding (10 steps with official help links, OAuth client form, privacy link, Connect with Google, identity confirmation, live test-upload progress), Notification Center, the bell, the channel switcher, the quota meter, and banners. The top-bar channel is shared by all channel pages.
   - The app has its own favicon.
   - `site/privacy.html` and `site/terms.html` meet the DP-5 checklist, published by the `pages` workflow.
2. **Files created/modified:**
   - Backend: `apps/api/tubeforge/{youtube/*, channel_lifecycle.py, notifications.py, api/v1/{oauth,channels,uploads,notifications}.py, queue/__init__.py, db/models}` and migration `0004_seed_quota_config`.
   - Workers: `workers/tubeforge_workers/{tasks,maintenance}.py`.
   - Web: `apps/web/src/{pages/channels/*, pages/NotificationsPage.tsx, lib/channel.tsx, lib/useBackend.ts, components/{TopBar,Banners,Navigation}.tsx, mocks/testApi.ts, i18n/en.json}`, e2e (`global-setup.ts` seeding, `helpers.ts`, `routes.spec.ts`, `stateful.spec.ts`).
   - Site and CI: `site/*`, `.github/workflows/pages.yml`.
   - Docs: ADR-0026, `docs/OWNER_GUIDE_YOUTUBE_CONNECTION.md`, YOUTUBE_API_INTEGRATION, OAUTH_SECURITY, BACKEND_SPECIFICATION, WORKFLOW_STATE_MACHINE, DEPLOYMENT_GUIDE, CLAUDE.md.
   - Generator: `tools/gen_schema_sql.py` (quote-aware split).
3. **Database changes:** migration 0004 seeds `quota_config` with Google's limits and costs, verified 2026-11-08. The ORM now has models for the 17 Phase 4 tables (DDL from Phase 3). There were no schema-document changes.
4. **APIs implemented:** 30 new routes.
   - OAuth (7): clients ×3, start, incremental, identity, confirm-identity, plus health and the public `/oauth/callback` page.
   - Channels (13): CRUD, 5 commands, mode, private-only, publishing rules ×2, accept-auto-rules, onboarding ×2, test-upload, delete-api-data.
   - Uploads ×2, `/quota`, and notifications ×4.
5. **Agents created:** none (Phase 5).
6. **Tests executed (Linux, this session):**
   - **Python: 177 passed** (+55 contract subtests). New tests:
     - each check I-1…I-12 on its own;
     - 20 workers racing for the last quota units (exactly the remaining 5 win);
     - 13 OAuth tests against a fake Google that checks PKCE, including single-use state, expired state, a forged verifier, an un-ticked permission box, and incremental consent;
     - 14 channel and upload tests, including fault injection (connection reset mid-chunk, a 503, a worker crash and resume: every byte sent once, one upload session), refusals, guards, retention and the bell;
     - DP-5 site content.
   - The contract test found two real bugs, both fixed: a NUL byte in a log filter caused a 500, and on an unconnected channel the test upload stopped before its safety checks ran, so no refusal was recorded.
   - **Web unit: 29 passed.**
   - **Playwright, local run against the real API:**
     - **204 passed** on desktop and mobile: 32 routes × 4 states, axe light and dark, mobile, shell.
     - **5/5 stateful**, including the new channel-setup flow (Google's page intercepted) and the bell.
     - 8 visual snapshots differ as expected and are re-rendered by CI.
7. **Free-tier services used:**
   - YouTube Data API v3 (free quota), Google OAuth, GitHub Pages and GitHub Actions (free for public repositories).
   - New dependencies: `httpx` (BSD-3-Clause, now used at runtime) and `tzdata` (Apache-2.0). Without `tzdata`, Windows has no time zones, so this also fixes a latent Phase 3 bug.
   - **This phase introduces no paid dependency: ✔**
8. **Resource consumption:** same processes. Uploads run on the light worker's `youtube` queue, one per channel at a time, in 8 MiB chunks, so memory stays flat.
9. **Known limitations:**
   - Only **private test uploads** pass the checks. Non-test uploads are refused at I-4 until the auditors exist (Phase 9), and auto-publish is refused at I-12 until Phase 14.
   - If an upload session expires (about a week), the test upload fails and the owner presses the button again. The duplicate guard through the uploads playlist arrives with real uploads (Phase 10).
   - The 30-day re-authorisation check covers stored video IDs. Analytics data arrives in Phase 13.
   - Notifications are in-app only. Telegram and e-mail delivery arrive in Phase 12.
   - Help links: 8 of the 14 checked load and are on topic. The consent-screen page was replaced by Google's "Manage App Audience" page, which is linked from the old one. The console, `policies.google.com`, `myaccount`/`security.google.com`, `youtube.com/t/terms` and `studio.youtube.com` could not be reached from the build machine. Those are the addresses Google's own documentation cites.
   - Visual snapshot baselines changed: the top bar now shows the real channel. CI re-renders them.
10. **Remaining tasks for Phase 4 acceptance:**
   - CI green, including refreshed snapshots.
   - **The owner's one manual test** on the PC: real OAuth with the test channel and one private upload. The steps are in `docs/OWNER_GUIDE_YOUTUBE_CONNECTION.md`. The result gets recorded here.
   - The owner fills in name, e-mail and date in `site/privacy.html` and `site/terms.html`, then turns on GitHub Pages.
   - The owner replies "approved".

**Demo script (owner, Windows):**
1. `git -C "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app" pull`, then `tubeforge.ps1 setup` and `tubeforge.ps1 start`.
2. Sign in, then go to **Channels › Add channel** ("My Test Channel", tick "This is my test channel").
3. Follow the 10 steps (the guide has the clicks), then **Connect with Google**, then confirm your channel.
4. **Run test private upload**. The progress bar fills; then **Open in YouTube Studio** shows a private 5-second video.
5. The bell shows "Private test upload done", and the top bar's quota meter moves.
6. Optional: Channels › Pause and Resume.

**Manual real-OAuth test (owner PC):** *not yet run — to be recorded here.*

### Phase 5 — Orchestrator & agent infrastructure · report 2026-11-10 · branch `claude/vigilant-tesla-lkhgme` · merged to `main` (PR #9) · ✅ approved by the owner 2026-11-10 (demo run on the owner PC, steps 1–5)

**Plan (from IMPLEMENTATION_ROADMAP Phase 5), in four steps:**
- **P5-A Orchestrator** ✅ — built: `orchestrator/{machines,guards,engine,approvals,reconciler,controls}.py`; channel helpers, OAuth, retention and the upload runner now change states only through the engine; jobs `orch.reconcile` (2 min) and `orch.approvals_expire` (hourly). Tests: 191 table-driven edge/guard cases, every unlisted (state, event) pair, Emergency Stop per edge, idempotency, actor rules, mode gates, universal states, approval hash invalidation, reconciler lost/stalled/ES, property tests, upload stopped by Emergency Stop at a chunk boundary and resumed. Implementation notes in WORKFLOW_STATE_MACHINE §9a.
  - The 10 state machines of WORKFLOW_STATE_MACHINE as code tables: Channel, Idea, Video Project (with external editing), Render, Upload, Notification delivery, Approval, Voice Profile, Stock Purchase.
  - One transition engine: row lock, Emergency Stop rule, actor rules, mode gates [S]/[F], guard registry, `workflow_transitions` + audit in the same transaction, idempotent replay.
  - Approval requests bound to a subject hash: decide, invalidate, expire.
  - Reconciler: every 2 minutes, re-enqueue lost jobs exactly once.
  - Emergency Stop and kill switches also checked inside running jobs (the upload stops at a chunk boundary).
  - Table-driven tests: every allowed transition, each guard violated on its own, every illegal pair, Emergency Stop, idempotency. Property tests. A reconciler crash test.
- **P5-B AI Provider Gateway** ✅ — built:
  - `gateway/{core,registry,limits,cache}.py` and adapters for Gemini, Groq and Ollama.
  - Migrations: 0006 repairs two tables the generator had cut short; 0007 seeds the registry and placeholder limits.
  - ADR-0027: local model Qwen2.5-1.5B, Apache-2.0.
  - New dependency `jsonschema-rs` (MIT).
  - Tests: 12 adapter tests and 15 pipeline tests, plus a check that every table in a real database matches the generated schema.
  - Registry seeded from FREE_TIER_PROVIDER_MATRIX; encrypted credentials.
  - Atomic usage reservation and settlement against limits.
  - Cache; JSON-schema validation with one repair attempt; fallback chains; local-only, data-use and licence rules.
  - Adapters for Gemini (free tier), Groq (free plan) and Ollama (local), all over httpx and tested against fakes.
- **P5-C Agent framework and cost safety** ✅ — built:
  - `workers/tubeforge_agents/{catalogue,prompting,base,hello}.py`, with prompts in `prompts/T00_HELLO/`.
  - `workers/tubeforge_auditors/a32_cost.py`.
  - `gateway/{paid,indicators}.py`.
  - Migration 0008 seeds the 33 agent configurations.
  - Jobs `agent.run` and `a32.usage_scan`.
  - New dependency `jinja2` (BSD-3).
  - Tests: 10 unit and 10 integration. They include the roadmap demo: a limit of 2 a day, the third run waits and you are notified, then a switch to the local model, then Emergency Stop. They also cover the two-step paid activation (too soon, wrong phrase, no cap, expired step 1), paid calls capped and paused at the cap, paid-tier signs in responses, and A32 thresholds and reminders.
  - Fixes: A32 alerts were not de-duplicated. A NUL byte in the login e-mail caused a 500; it now gets a 400, and any NUL that still reaches PostgreSQL gets a 400 everywhere. Found by the contract test.
  - AgentTask base, schemas, versioned prompt files, `agent_runs` with redacted input and output, metrics, and a "hello" test agent.
  - Paid (Tier P) two-step activation with a 60-second gap, budgets, and the A32 paid-indicator detector.
- **P5-D Web and report** ✅ — built:
  - APIs: `api/v1/agents.py` (7 routes) and `api/v1/providers.py` (12 routes).
  - **Agent Control Center** on the real API:
    - every agent with its kind, state and 24-hour stats;
    - Pause/Resume through the same AGENT kill switch the workers obey;
    - a config dialog: provider chain (reorder, add, remove), runs and tokens per day; saved with If-Match;
    - a test run for the hello agent;
    - recent runs with redacted input and output.
  - **Cost & Usage Manager** on the real API:
    - a spend banner;
    - one write-only key per provider family;
    - a row per model with on/off, usage meters, daily limits, the "placeholder" note and "I checked it today";
    - the two-step paid activation (acknowledge, then the typed phrase, a cap and a 60-second countdown) and "Switch off now";
    - YouTube quota meters and monthly budgets.
  - Fix found by the contract test: provider codes contain `/`, so `PATCH /providers/x/verify` was read as provider `x/verify` and got 403 instead of 405. A path converter now never treats `verify`, `credentials` or `paid-activation` as part of a code.

**Fixes found while building:**
- **Truncated tables.** The schema generator ended a table at `);` inside a comment and mis-split column lists. `provider_credentials` had **no columns** in every database since Phase 3, and `seo_packages` lost 13 columns in Phase 4. The generator now reads table bodies properly. Migration 0006 rebuilds both tables (no data existed). A new test compares every table's real columns with the generated schema.
- **Enum check on the wrong column.** the schema generator put an enum check on the first text column of a line that declares two. `voice_profiles.label` and `notification_deliveries.channel` got the state checks. The generator is fixed, and migration 0005 repairs existing databases.

**Phase 5 report (TESTING_AND_QA §7)**

1. **Modules implemented**
   - **Orchestrator** (`orchestrator/`): 10 state machines as code tables, one transition engine (row lock, Emergency Stop, actor rules, [S]/[F] mode gates, 51 guards, transitions + audit in one transaction, idempotent replay), hash-bound approvals, and a reconciler for lost and stalled jobs. Channel, OAuth, retention and upload code now move states only through the engine.
   - **AI Provider Gateway** (`gateway/`):
     - one pipeline for every AI call: stop checks → policy → key → cache → usage reservation → adapter → schema validation with one repair → settle;
     - adapters for Gemini, Groq and Ollama;
     - two-step paid activation, budgets, and paid-tier detection.
   - **Agents** (`workers/tubeforge_agents`): catalogue of 32 agents plus the hello test agent, versioned prompts with untrusted-input fencing, `run_agent()` (refusal, redaction, waiting for quota, Emergency Stop).
   - **A32 cost monitor** (`workers/tubeforge_auditors/a32_cost.py`): alerts at 70 / 90 / 100 %, re-verify reminders, a day-1 check of the bank statement.
   - **Web:** Agent Control Center and Cost & Usage Manager now run on the real API. New `Meter` component.
2. **Files created/modified:**
   - Backend: `apps/api/tubeforge/{orchestrator/*, gateway/*, api/v1/{agents,providers}.py, main.py, channel_lifecycle.py, youtube/{oauth,uploads,retention}.py, db/models}` and migrations 0005–0008.
   - Workers: `workers/tubeforge_agents/*` (with `prompts/T00_HELLO/`), `workers/tubeforge_auditors/a32_cost.py`, `workers/tubeforge_workers/{tasks,maintenance}.py`.
   - Web: `apps/web/src/{pages/agents/*, pages/usage/*, components/Meter.tsx, lib/api/client.ts, pages/registry.ts, app/routes.tsx, mocks/testApi.ts, i18n/en.json}`, e2e (`helpers.ts`, `stateful.spec.ts`).
   - Contract: `packages/shared/openapi.json`, `openapi.stub.json`.
   - Generator: `tools/gen_schema_sql.py`.
   - Docs: ADR-0027, WORKFLOW_STATE_MACHINE §9a, BACKEND_SPECIFICATION §4.16–4.17, AI provider and cost specs, CLAUDE.md.
3. **Database changes:**
   - 0005 moves two enum checks to the right columns.
   - 0006 rebuilds `provider_credentials` and `seo_packages`, which the generator had cut short (no data existed).
   - 0007 seeds the provider registry and placeholder limits.
   - 0008 seeds the 33 agent configurations.
   - A new test compares every real table with the generated schema.
4. **APIs implemented:** 19 new routes.
   - Agents (7): list, get, edit (If-Match), prompts, test run, runs list, run detail.
   - Providers (12): list, edit, key save/remove, verify, paid step 1/step 2/switch-off, usage, cost summary, budgets get/set.
5. **Agents created:**
   - `T00_HELLO`, a test agent that runs end to end through the gateway.
   - A32, the cost and usage monitor, runs every 15 minutes.
   - The other 31 agents are configured (chain, limits) but have no handler until their phases. Test runs answer `NO_HANDLER`.
6. **Tests executed (Linux, this session):**
   - **Python: 283 passed** (+265 contract subtests). New tests:
     - 191 table-driven state-machine cases;
     - gateway pipeline and adapter tests;
     - agent framework tests;
     - paid activation tests (too soon, wrong phrase, no cap, expired step 1, capped and paused at the cap);
     - A32 thresholds and reminders;
     - 6 API tests for agents and providers;
     - the roadmap demo (a limit of 2 a day, the third run waits, switch to the local model, then Emergency Stop).
   - The contract test found 2 real bugs, both fixed: a NUL byte in the login e-mail caused a 500, and the provider-route clash described above.
   - **Web unit: 32 passed.**
   - **Playwright, local run against the real API:**
     - **204 passed** on desktop and mobile: routes × states, axe light and dark, mobile.
     - **6/6 stateful**, including the new "Agent Control Center and Cost & Usage on the real backend" test: set an agent's daily runs, queue a hello test run, save a key, and paid step 1 (with re-auth) → step 2 locked by the countdown.
     - 8 visual snapshots differ only by local fonts; CI renders the baselines.
   - **Checks:** ruff, mypy --strict, eslint, tsc, `api:check`, traceability, pre-commit (gitleaks), pip-audit, pnpm audit and the licence check are all green.
7. **Free-tier services used:**
   - Gemini API free tier and Groq free plan, both off until the owner saves a key, and both capped by the owner's daily limits. Ollama runs locally for free.
   - New dependencies: `jsonschema-rs` (MIT) and `jinja2` (BSD-3). The local model Qwen2.5-1.5B is Apache-2.0 (ADR-0027).
   - Paid (Tier P) providers stay off. They switch on only through the two-step activation with a monthly cap.
   - **This phase introduces no paid dependency: ✔**
8. **Resource consumption:**
   - Same processes as before.
   - New scheduled jobs are light: the reconciler every 2 minutes, A32 every 15 minutes, approvals expiry hourly.
   - Ollama (optional) needs about 1.5 GB of RAM while a model is loaded.
   - No AI provider was called for real in this session. Tests use fakes.
9. **Known limitations:**
   - The provider limits in the database are **placeholders** until the owner enters the real numbers from the Gemini and Groq pages. The page marks them.
   - Only the hello agent can run. Real agents arrive with their phases (Phase 6 onwards).
   - Paid costs are estimated from per-token prices in the registry. The owner checks the bank statement on day 1 (A32 reminds).
   - Visual snapshot baselines changed for the two new pages. CI re-renders them.
10. **Remaining tasks for Phase 5 acceptance:**
   - CI green, including refreshed snapshots.
   - The owner runs the demo below and replies "approved".
   - Still open from Phase 4: the manual real-OAuth + private upload test.

**Demo script (owner, Windows):**
1. `git -C "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app" pull`, then `tubeforge.ps1 setup` (runs the new database upgrades) and `tubeforge.ps1 start`.
2. Sign in, then open **Cost & Usage**. Every row shows "placeholder" and all paid providers are off.
3. Optional, free: get a Gemini key from Google AI Studio (in a Google Cloud project with **no** billing) and paste it into the Gemini **API key** box, then **Save key**. Then open the Gemini rate-limit page, type today's real requests and tokens per day into one model row, and press **I checked it today**.
4. Open **Agents**. Find **T00_HELLO** and press **Test run**, type a name and press **Run**. It appears in **Recent runs** within a few seconds. With a key (or Ollama) it shows **Done** and a greeting. Without either it shows **Failed** with "no provider available", which is the safe outcome.
5. Press **Pause** on T00_HELLO, then **Resume**. This uses the same switch the workers obey.
6. Press **Emergency Stop** in the top bar, then start another test run: it shows **Stopped**. Clear Emergency Stop.
7. Paid safety, look only: on a paid row, tick the box and press **Step 1: confirm**. Step 2 counts down 60 seconds and asks for the typed phrase and a cap. **Do not finish it.** Press **Switch off now**.

**After the merge (owner PC, 2026-11-10):** the first `setup` stopped at `uv sync` because TubeForge was still running and Windows locks `tubeforge-api.exe` (os error 32). Fix: `setup` now stops TubeForge first and starts it again at the end. Workaround on the old copy: `stop`, then `setup`.

### Phase 6 — Niche discovery & trends · report 2026-11-11 · branch `claude/vigilant-tesla-lkhgme` · ✅ approved by the owner 2026-11-11 (PR opened)

**Owner direction (2026-11-10):** the owner will create a **new YouTube channel from scratch through TubeForge**. Discovery picks the niche with evidence, the owner approves a blueprint, and TubeForge creates the channel record. The owner then creates the YouTube channel and connects it as the **test channel** (Phase 4 onboarding). Private test uploads go only there. Later phases can upgrade it to a real, public channel, but only through the normal gates (auditors from Phase 9, publishing from Phase 12) and the owner's explicit choice. First discovery: the owner chose "let TubeForge suggest" (2026-11-10); the roadmap demo still uses "English, personal finance for students" as a test case.

**Plan (from IMPLEMENTATION_ROADMAP Phase 6), in four steps:**
- **P6-A Research fetcher and sources** ✅ — built (2026-11-10):
  - `research/{net,fetcher,sanitize,sources,wikipedia,rss,trends}.py`, `api/v1/research.py` (5 routes), migration 0009 (registry seed), job `mnt.retention.purge_research_docs`;
  - tests: 61 unit (address rules, IP forms, redirects re-checked, size/time/type caps, peer re-check, sanitiser, safe feed parsing) and 7 integration (seed, pageviews stored as evidence, Emergency Stop and switched-off sources fetch nothing, RSS items, 90-day purge, API with re-auth approval, anti-scraping, roles);
  - the owner chose **"let TubeForge suggest"** for the first discovery (no fixed language or audience);
  - open: Wikimedia's terms and User-Agent policy pages could not be opened from the build machine, so the owner confirms them on the Sources page (step D), and may add a contact to the User-Agent (`research_contact`).
- **Plan for P6-A:**
  - one fetcher behind the allowlist, with an SSRF guard, sanitiser and untrusted-text wrapper;
  - a source registry and its API;
  - adapters for Wikipedia pageviews and RSS;
  - a Trends adapter that stays off unless the owner approves it.
- **P6-B Discovery agents and scoring** ✅ — built (2026-11-10):
  - agents A02, A03, A05, A06 and A07 (prompt v1.0 and schema each) and the pipelines: discovery, trend scan, keywords and blueprint;
  - scoring, rescore, weight profiles (migration 0010), the evidence rule, the forbidden-phrase scan, pageview signals and the blueprint checks, all in code;
  - API: `/niches/*` (9 routes) and `/strategies` (3 routes, 5 after step D);
  - jobs: `research.discover`, `research.blueprint`, `research.keywords`, and `a03.trend_scan` daily at 06:00 PKT;
  - the shared schema `packages/shared/schemas/channel_blueprint.json`;
  - tests: 57 unit tests (score formula, LOW penalty and band, a property test for deterministic rescore, the evidence rule, 30 forbidden and 6 clean phrases, signals, contrast and similarity, calendar limits, fenced prompts with an injection attempt, the ADR-0015 static check) and 7 integration tests with a scripted model ("let TubeForge suggest" end to end, Emergency Stop, waiting for quota, blueprint draft, trend strength and expiry, keywords, API and roles);
  - fix: migration 0008's downgrade now clears blueprint links to agent runs first.
- **Plan for P6-B:**
  - agents A02, A03, A05, A06 and A07 on the Gateway;
  - deterministic scoring and rescore, with weight profiles;
  - evidence on every candidate;
  - a forbidden-phrase scan.
- **P6-C Competitor lookup (A04)** ✅ — built (2026-11-10):
  - `youtube/lookup.py` and `api/v1/lookups.py` (2 routes);
  - one channel, one video or one search (at most 10 snippets) per lookup, started by the owner;
  - only the allowed public fields are stored, cached for at most 30 days (enforced by the database), purged hourly, and metered in the quota ledger;
  - calls use the owner's own connected channel with read-only access, and Emergency Stop blocks them;
  - the static check (step B) confirms that no module both reads this data and writes scores;
  - tests: 7 integration tests (parsing ids, handles and links; channel, video and search with a fake YouTube; dropped fields; cache hit without a call; quota buckets and a failed call metered; expiry and purge; the database refusing more than 30 days; Emergency Stop; quota used up; roles).
- **Plan for P6-C:**
  - one public item per lookup, kept for 30 days;
  - a policy banner;
  - no aggregation and nothing fed into scores (ADR-0015), enforced by a static check and a test.
- **P6-D Web and report** ✅ — built (2026-11-11):
  - pages 2 (Channel Discovery with the research-source registry), 5 (Niche Research), 6 (Trends), 7 (Competitor Research) and 8 (Branding Studio) run on the real API;
  - API: blueprint edit (If-Match) and commands propose / approve (creates the channel) / reject / new version; trends list, scan and dismiss; keywords list, add and delete;
  - a11y fix found by axe: the scrolling ideas and calendar lists are now keyboard-focusable regions;
  - visual snapshot: Discovery (now live data) is replaced by Calendar, a still-mocked page; CI renders the new baselines.
- **Plan for P6-D:**
  - Discovery, Research, Trends, Strategies and Branding Studio (blueprint editor) on the real API;
  - approving a blueprint creates the channel;
  - e2e tests, docs, phase report.

**Phase 6 report (TESTING_AND_QA §7)**

1. **Modules implemented**
   - **Research fetcher** (`research/net.py`, `fetcher.py`, `sanitize.py`), the only way TubeForge reads the web for research:
     - an exact-host allowlist per source, https only, no IP addresses;
     - YouTube and Google pages are never fetched;
     - public addresses only, re-checked after connecting;
     - at most 3 redirects, 2 MB and 15 s per fetch;
     - plain-text sanitising; feeds are parsed without document type declarations.
   - **Sources:** a registry (Wikipedia pageviews on; Google Trends alpha off pending approval; your RSS feeds and web hosts start off). Documents are stored as evidence for 90 days.
   - **Discovery:**
     - agents A02, A03, A05, A06 and A07;
     - scoring, rescore, weight profiles, the evidence rule and the forbidden-phrase scan, all in code;
     - blueprint composition and checks (licensed fonts, contrast, 50 ideas without near-duplicates, calendar limits);
     - the trend scan (strength computed in code) and keyword suggestions (no invented volumes).
   - **Competitor lookup (A04):** one public channel, video or search at a time. Only allowed fields are kept, for at most 30 days, the calls are metered, and nothing is combined or scored.
   - **Blueprint approval → channel:** the channel is created as APPROVED, as a test channel by default and not monetised, and onboarding opens next.
   - **Web:** five pages on the real API, plus the research-source panel.
2. **Files created/modified:**
   - Backend: `apps/api/tubeforge/research/*`, `youtube/lookup.py`, `api/v1/{research,niches,lookups,trends}.py`, `config.py`, `db/models`, and migrations 0009–0010 (plus the 0008 downgrade fix).
   - Workers: `workers/tubeforge_agents/{discovery_agents,discovery}.py`, `prompts/A02…A07/*`, `workers/tubeforge_workers/{maintenance,tasks}.py`.
   - Shared: `packages/shared/schemas/channel_blueprint.json`, `openapi.json`, `openapi.stub.json` (now-real paths removed).
   - Web: `apps/web/src/pages/research/*`, `mocks/researchApi.ts`, `lib/api/client.ts`, `pages/registry.ts`, `app/routes.tsx`, `i18n/en.json`, and e2e (`fixtures.ts`, `helpers.ts`, `global-setup.ts`, `a11y.spec.ts`, `stateful.spec.ts`, `visual.spec.ts`).
   - Docs: CHANNEL_DISCOVERY_SPEC, BACKEND_SPECIFICATION, OAUTH_SECURITY, YOUTUBE_API_INTEGRATION, AGENT_PROMPTS, DEPLOYMENT_GUIDE, CLAUDE.md.
3. **Database changes:**
   - 0009 seeds `research_sources`.
   - 0010 seeds `score_weight_profiles`.
   - ORM models were added for the Phase 3 tables `research_sources`, `source_documents`, `niche_reports`, `niche_candidates`, `score_weight_profiles`, `trend_items`, `keywords` and `channel_strategies`. There were no schema-document changes.
4. **APIs implemented:** 27 new routes.
   - `/research-sources` (5)
   - `/niches/*` (9)
   - `/strategies` (5)
   - `/lookups/youtube` (2)
   - `/trends` (3)
   - `/channels/{id}/keywords` (3)
5. **Agents created:**
   - A02 Niche Discovery, A03 Trend Intelligence, A05 Keyword Research, A06 Channel Strategy and A07 Channel Branding (prompt v1.0 each, running through the Gateway).
   - A04 Competitor Research (deterministic, owner-started).
6. **Tests executed (Linux, this session):**
   - **Python: 426 passed** (+292 contract subtests). New: 119 unit tests and 24 integration tests across steps A–D.
   - The tests found 3 bugs, all fixed:
     - provider-route clash (Phase 5 follow-up);
     - a migration downgrade blocked by blueprint links;
     - an axe finding on the scrolling lists.
   - **Web unit: 38 passed.**
   - **Playwright, local run against the real API:**
     - **206 passed** on desktop and mobile: routes × 4 states, axe light and dark, mobile.
     - **7/7 stateful**, including the new "Channel Discovery, research sources and Competitor Research on the real backend".
     - 6 visual snapshots differ only by local fonts; CI renders the baselines, including the new Calendar one.
   - **Checks:** ruff, mypy --strict, eslint, tsc, `api:check`, traceability, pre-commit (gitleaks), pip-audit and the licence check are all green.
7. **Free-tier services used:**
   - Wikimedia pageviews API (free; pageview data CC0).
   - Your own RSS feeds (free).
   - YouTube Data API read calls on your own quota (1 unit per lookup; searches use the SEARCH bucket).
   - Gemini free tier, Groq free plan or local Ollama for the agents.
   - Google Trends API alpha stays off.
   - No new dependencies.
   - **This phase introduces no paid dependency: ✔**
8. **Resource consumption:**
   - Discovery is a background job on the light worker. It makes up to 24 Wikipedia requests and one AI call (A02 is about 8k input tokens) per run.
   - A blueprint is two AI calls (A07 and A06, up to about 12k output tokens).
   - The trend scan runs once a day per active channel.
   - Lookups make one YouTube call each, and none when the saved copy is used.
   - No new processes; RAM is unchanged.
9. **Known limitations:**
   - **Wikimedia terms:** they could not be opened from the build machine. You confirm them on the Sources panel. Wikimedia may also want contact details in requests (`research_contact`, optional).
   - **"Let TubeForge suggest"** uses a fixed English topic list. Other languages need your interests given as Wikipedia titles in that language.
   - **Google Trends alpha** is off until you are invited and approve it.
   - **Lookups** need one connected channel, because they use its read-only access.
   - **"Turn into idea"** for trends arrives with Ideas in Phase 7.
   - **Real discovery needs an AI key** (Gemini or Groq, free) or Ollama installed. Without one, a run ends as "Failed — no provider available".
10. **Remaining tasks for Phase 6 acceptance:**
   - CI green, including the new Calendar screenshots.
   - The owner runs the demo below and replies "approved".
   - Then the owner creates the YouTube channel for the approved blueprint and does the open Phase 4 test with it: connect with Google, then one private test upload.

**Demo script (owner, Windows):**
1. Get the update, then start TubeForge:
   ```
   git -C "D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\app" pull
   ```
   Then run `tubeforge.ps1 setup` and `tubeforge.ps1 start`.
2. **Free AI access** (needed for real suggestions): on **Cost & Usage**, save a Gemini key from a Google Cloud project with no billing, or install Ollama.
3. **Channel Discovery › Research sources:** open **Terms** for Wikipedia pageviews, read it, and press **I checked the terms**. Optional: add a trusted news feed (it starts off; switching it on asks for your password).
4. Press **Run discovery**, leave interests empty ("let TubeForge suggest"), and add anything to avoid. Wait a few minutes: the run turns **Done** and lists niche candidates with scores. Open one to see its evidence links.
5. Try the **weights**: press **Originality-first**. The scores change instantly, without AI.
6. **Shortlist** the niche you like and press **Generate blueprint**. When it is ready, open it from the niche page under **Blueprints**.
7. **Branding Studio:** read the names, colours, pillars, 50 ideas and calendar. Edit the description if you like and press **Save draft**. Fix anything listed under "things to fix". Then press **Propose**, then **Approve**, choose the channel name and keep "Start as my test channel" ticked.
8. TubeForge creates the channel and opens its **onboarding**. Create the channel on YouTube with that name, then follow the 10 steps: connect with Google and run one private test upload. This also completes the open Phase 4 test.
9. **Competitor Research:** look up one public channel by its @handle. You see one card with the "not combined" notice. Looking it up again uses the saved copy.

**After the merge (owner request, 2026-11-11):** placeholder pages said "queued (mock — no real action in Phase 2)", which read as if something had happened. The message now says "preview only — this page is built in a later phase, so nothing was done". A unit test pins the wording.

**First real discovery run (owner report, 2026-11-12):** it failed with "gemini … returned invalid JSON twice" and 14 Wikipedia topics "HTTP 429". Causes and fixes:
- The prompts said "match the provided schema", but the schema was never sent. Gemini guessed field names (`score`, `document_id`). The output schema is now appended to every agent's system prompt (a test checks all agents).
- The error said only "(root): <whole answer> is not valid…", so the repair call could not help. Errors now name each field to fix (for example `candidates/0/criteria/0: "value" is a required property`). The repair call lists up to 10.
- A02's answer limit went from 6,000 to 10,000 tokens, so 15 candidates with evidence are not cut off.
- Wikipedia: TubeForge asked for pages back-to-back and gave up on the first "slow down". The research fetcher now spaces requests to one site at least 1 s apart, and retries 429/503 twice after the wait the site asks for (at most 30 s). Adding contact details (`research_contact`) also helps with Wikimedia.
- Introduces no paid dependency ✔.

**Second discovery run (owner report, 2026-11-12):** Wikipedia worked. All three AI providers failed:
- Gemini answered 503 ("model overloaded", Google's side). The Gateway used to move on at once. Now a provider that answers 5xx gets two more tries, after 5 s and 15 s.
- The Groq provider has a kill switch on (the owner's choice; it stays off).
- Ollama is not running on the PC (ConnectError). That is not retried.
- Introduces no paid dependency ✔.

**Third discovery run (owner report, 2026-11-12):** all 24 sources were read. Gemini then "did not answer in time". The adapters waited at most 120 s for an answer. Providers send nothing until the whole answer is written, and A02's answer (up to 15 niches × 11 criteria with quotes) can take longer on a busy free tier. They now wait up to 300 s for the answer. Connecting is still limited to 15 s, so a stopped Ollama is skipped at once. Introduces no paid dependency ✔.

**Fourth discovery run (owner report, 2026-11-12):** all 24 sources were read. Gemini 3.8-flash answered 503 three times, including both retries. Groq stays off (its console asked the owner for payment, so it is not used). Fixes:
- Each free Gemini model has its own capacity, but agents only tried one. Chains now try a second free Gemini model on the same key before Groq: REASONING 3.8-flash → 3.6-flash; LIGHT 3.5-flash-lite → 3.1-flash-lite. Migration 0011 updates chains the owner has not edited and leaves edited ones alone. It has a downgrade and an integration test.
- A 5xx error now shows the provider's own reason, e.g. "provider error 503 (The model is overloaded…)".
- Introduces no paid dependency ✔ (all four Gemini models are free-tier rows, tier F).

**Agent job descriptions (owner request, 2026-11-12):** `agents/` now has one file per agent (A01–A32) and an index. Each has the owner's sections: Agent Role, Actions, TubeForge Instructions, Mission, Context, Input, Responsibilities, Process, Output, Handoff Instructions, and Constraints — Security & Misuse Guardrails.
- `tools/gen_agent_docs.py` generates them. The facts come from AI_AGENT_ARCHITECTURE §4 and the agent catalogue, so they cannot drift; a test fails if the files are stale.
- They document the agents. The prompts the agents run stay in `workers/tubeforge_agents/prompts/`.
- The spec's token limits for A02 (400k) and A09 (600k) were corrected to the seeded 300k per day.

**First blueprint (owner report, 2026-11-12):** discovery succeeded (AI concepts 71.8, chess 71.1, history 67.6). Generate blueprint then failed: "Forbidden phrase 'guaranteed' at $.ideas[27].angle". The scan is right to reject it. But the prompts never listed the phrases, and one word in one of 50 ideas threw the whole blueprint away. Fixes:
- A06 and A07 now get the forbidden-phrase list in their request.
- An offending agent is asked once more, with the rule and the field path only.
- A second offence still fails.
- Integration test added. Introduces no paid dependency ✔.

**Niche scoring for long-term ad revenue (owner request, 2026-11-12):** the owner wants niches that bring steady AdSense income from evergreen, long-lasting views, with remarks and a clear recommendation.
- New default weight profile "Evergreen ad revenue" (migration 0012, with a downgrade).
- Deterministic per-niche remarks: strengths and what to watch.
- A "Recommended" badge on Channel Discovery.
- See CHANNEL_DISCOVERY_SPEC §2 for the weights and why the YPP guard stays heavy.
- No score can promise views, virality or earnings; the footer and forbidden-phrase rules still apply.
- Introduces no paid dependency ✔.

**Going live and selling (owner request, 2026-11-14):** the owner wants to sell TubeForge, possibly as white-label software, under semrs.com, a brand they own.
- ADR-0028: the static product site is allowed at `tubeforge.semrs.com`, on the owner's existing Hostinger plan. Nothing else from SEMRS is shared.
- Advised: sell after Phase 12 at the earliest; prefer the self-hosted white-label model; decide the licence soon, because the repo is public under MIT today; check the "TubeForge" trademark; never promise views or earnings.
- Open questions for the owner: the selling model (self-hosted vs SaaS) and the licence for future versions.

**Product site (2026-11-14):** the owner created the subdomain `tubeforge.semrs.com`. `site/product/` holds its first pages:
- `index.html`: features (available and coming) plus an e-mail waitlist;
- `privacy.html`: website privacy;
- `style.css`.

The pages use no cookies, trackers or outside scripts and make no promises; `tests/unit/test_product_site.py` checks both. The owner fills `[CONTACT E-MAIL]`, `[OWNER NAME]`, `[YEAR]` and `[DATE]`, then uploads the files to `public_html/tubeforge` with Hostinger File Manager.

**Live demo of Phases 1–6 (owner request, 2026-11-14):** the owner asked for everything built so far on `tubeforge.semrs.com`. The real app can't run on that static hosting (Python, PostgreSQL, workers) and must not hold YouTube sign-ins there (ADR-0028), so it is published as a demo instead.
- `pnpm -C apps/web build:demo` builds the full dashboard into `dist-demo/` for `/demo/`.
- Every page answers from the unit-test sample data in the browser (`src/mocks/demo.ts`). A demo banner is shown; the live-update stream and the dev scenario switcher are off.
- An `.htaccess` file makes app routes load on Apache.
- Checked in Chromium: 8 main pages, no console errors.
- CI builds the demo as well. The product page links to it.
- Introduces no paid dependency ✔.

**Selling direction (owner decision, 2026-11-14):**
- The live demo goes on `tubeforge.semrs.com`, and the real app runs on the owner's PC. There is no VPS and no Vercel.
- The product page now has: white label for agencies, client onboarding steps, plans ("price announced at launch"), FAQ and waitlist or white-label enquiry.
- The selling features (licence, installer, branding settings, payments) are listed in IMPLEMENTATION_ROADMAP under "After completion".
- Introduces no paid dependency ✔.

## Phase 7 — Ideas, research, fact-check & scripts (started 2026-11-14)
**Plan (four steps, each committed and reported):**
- **A — Content core (no AI):**
  - ORM models for research briefs, scripts, script versions, fact-check claims and owner value-add;
  - the similarity service (ADR-0029);
  - script craft validators and the value-add score.
- **B — Agents:**
  - A08 ideas (packaging promise, variation mode), A09 research, A10 fact-check, A11 scripts v1.1;
  - pipelines: ideas → project → research + fact-check → RESEARCH_REVIEW → script + fact-check → SCRIPT_REVIEW;
  - golden, injection and craft test sets.
- **C — API:**
  - ideas, calendar, projects and commands, value-add, research, claims and overrides;
  - script versions, diff and regenerate; replicate (own videos only);
  - OpenAPI and integration and transition tests.
- **D — Web:**
  - Idea Generator, Content Calendar, Script Studio (hook timer, re-hook markers, owner slots, claims);
  - Channel Trending Replicate and New Ideas tabs;
  - e2e, phase report and demo.

**Step A (done):**
- `tubeforge/content/`:
  - `similarity.py`: model2vec, falling back to trigrams; pinned, checked download; `fetch-models` and `similarity-check`.
  - `craft.py`: 11 rule codes.
  - `value_add.py`: score 0–100.
  - `scripts.py`: fingerprint, unified diff and summary.
- ORM models for the five Phase 7 tables (they already existed in the schema since Phase 3).
- `tubeforge.ps1 setup` downloads the model; a failure only warns.
- Tests: 23 new unit tests, covering the 15-case craft golden set, the similarity methods, and the download host, size and checksum checks.
- The model's scores could not be measured on the build machine (its network blocks the Hugging Face CDN). The owner runs `similarity-check` at the Phase 7 demo.
- Introduces no paid dependency ✔.

**Owner request (2026-11-14): finish the real channel before Phase 7 step B.** The owner picks a niche, approves the blueprint, which creates the test channel, and completes onboarding: OAuth plus one private test upload. That also closes the open Phase 4 manual test.
- The app's privacy and terms pages for the Google consent screen are now in `site/product/app-privacy.html` and `app-terms.html`, for `tubeforge.semrs.com`.
- OWNER_GUIDE step 8 updated.

**Bug fix (owner report, 2026-11-14):** the menu entry "Channel Branding Studio" showed "Invalid request — some fields are not valid".
- Cause: the menu opened `/strategies/st-1`, a Phase 2 sample ID, which the real API rightly rejects. "Niche Research" had the same problem with `/research/niches/nc-1`.
- Fix: menu entries for pages that need a real ID now open new list pages, `/strategies` (your blueprints) and `/research/niches` (niches of the latest discovery run). The detail pages are unchanged.
- Tests: 3 new web tests. Full e2e suite passes locally (204); the 8 screenshot tests always differ here because their baselines come from CI.

**YouTube setup kit (owner request, 2026-11-15):** after the blueprint is approved and the channel name chosen, onboarding step 2 shows what to type into YouTube:
- the channel name;
- suggested @handles (`tubeforge/channel_handles.py`, following YouTube's handle rules);
- the blueprint description;
- logo and banner briefs with the exact art sizes, brand colours and licensed fonts;
- Copy buttons.

Endpoint: `GET /channels/{id}/youtube-setup` (read-only).

TubeForge never edits the YouTube channel:
- YouTube has no API to create a channel or set or reserve a handle;
- checking handle availability would mean scraping (ADR-0015);
- the owner applies the kit in YouTube Studio.

Tests: unit (handle rules), integration (kit after approval), web (kit in step 2). Introduces no paid dependency ✔.

**Channel art planned for Phase 8 (owner decision, 2026-11-15):** IMPLEMENTATION_ROADMAP Phase 8, task 7.
- TubeForge will draw the logo (800×800) and banner (2560×1440, inside the safe area) from the approved blueprint, offering 3 variants each.
- They will show in the Branding Studio and in the onboarding step 2 setup kit, so the two stay linked.
- The owner picks, downloads or copies, and uploads them in YouTube Studio. TubeForge never changes the channel.
- Meanwhile the owner sets the channel name, description and @handle from the setup kit (PR #22).

**Build tracker (owner rule, 2026-11-15):** `docs/BUILD_TRACKER.md` is now the checklist.
- It shows every phase's steps with status, the owner's part per module, and the gaps from earlier phases (G1–G6).
- We build in the roadmap's order, and I raise the owner's part only when its module comes up.
- Channel status: the owner created **Open Node AI** (**@OpenNodeAIHQ**, https://www.youtube.com/@OpenNodeAIHQ), with name, description and handle set from the setup kit.
- The SEMRS-branded video watermark is added to Phase 8 task 7.
- Current module: gap G1 (Phase 4 connection and private test upload), then Phase 7 step B.

**Phase 4 manual test passed (owner, 2026-11-15), closing gap G1:** Open Node AI (@OpenNodeAIHQ) is connected to TubeForge with Google sign-in, and the private 5-second test upload is visible as **private** in YouTube Studio. This closes the Phase 4 acceptance item that had been open since 2026-11-09. Next: gaps G2 (Wikimedia terms) and G3 (`similarity-check`), then Phase 7 step B.

**Gaps G2 and G3 closed (owner, 2026-11-15):**
- G2: Wikimedia terms confirmed.
- G3: `similarity-check` on the owner's PC shows model2vec installed. Scores: reworded 0.89; paraphrases 0.63–0.68 (en, ur, es); new angle 0.53; related 0.51.
- So the limits are now per method (ADR-0029):
  - duplicate ≥ 0.85;
  - a new "same idea in other words" warning at 0.60–0.85;
  - variation of the owner's own video < 0.60.
- The trigram fallback keeps 0.85 / 0.70.
- Next module: Phase 7 step B.

**Phase 7 step B done (2026-11-15): agents A08–A11 and the content pipelines.**
- B1, data:
  - `video_ideas.packaging_promise` and `owner_value_add_prompt` (migration 0013).
  - New research source `WIKIPEDIA_ARTICLES`: search plus plain-text extracts in en/es/fr/de/ur, under the same Wikimedia terms the owner confirmed in G2.
- B2, agents: prompts and output schemas for
  - A08 Idea Generation v1.1 (packaging promise, variation mode);
  - A09 Research v1.0;
  - A10 Fact-Checking v1.0;
  - A11 Scriptwriting v1.1 (craft rules, target words, repair notes).

  All outside text reaches the model only inside `<untrusted_source>`.
- B3, pipelines (`workers/tubeforge_agents/content.py`):
  - **Ideas:** the forbidden-phrase retry; similarity against earlier ideas (stored for the `idea_original` guard); repeats in a batch are dropped; variation mode keeps only ideas below `variation_max`.
  - **Idea → project:** RESEARCHING, with the packaging promise copied.
  - **Research:** Wikipedia articles (at least 2) → A09. The code then drops claims citing unknown documents and instruction-like text, and marks verbatim quotes. Then A10 → claims rows → RESEARCH_REVIEW.
  - **Script:** A11 → craft checks → one repair call naming every failed check. Duration and word count are measured by code. Then version → A10 on the script → SCRIPT_REVIEW. Owner notifications at each review.
- B4, jobs: `content.ideas`, `content.research`, `content.script` on the agents queue. The owner is told when a job cannot finish.
- Tests:
  - unit: prompts and schemas for A08–A11;
  - integration: similarity guard with owner override, variation, a poisoned source page (injection), contradicted claim blocking approval unless overridden, craft repair, two-source minimum, refusals.
- Free-tier check: introduces no paid dependency ✔
- Next module: Phase 7 step C (API).

**Phase 7 step C done (2026-11-16): API for ideas, calendar, Replicate, projects, research, claims and scripts.**
- **Ideas** (`api/v1/ideas.py`):
  - owner ideas, with the forbidden-phrase check and similarity flags;
  - list with filters, search and cursor; edit with If-Match;
  - commands, where approve creates the project and queues research in one transaction;
  - generate (queued A08) and the calendar (list and move);
  - Replicate, for the channel's own videos only; trend → idea now works.
- **Projects** (`api/v1/projects.py`):
  - create, list, view (allowed commands and live gate checks) and edit;
  - commands: start, approve and request changes for research and script, pause, resume, retry, cancel;
  - history, value-add, research briefs, claims with owner override;
  - script versions with craft findings, diff, owner edits (fact-checked by a new `content.fact_check` job) and regenerate with an instruction.
- **Guards read their facts from the database:** contradicted claims, value-add fields and measured duration. The script is locked on approval.
- **Tests:** API integration tests for the idea flow (duplicate needs a reason), research override → approval, the script review gates (fact-check pending, value-add), regenerate/pause/resume/cancel and the Replicate own-video rule. The pipeline test now also covers the owner-edit fact check.
- Free-tier check: introduces no paid dependency ✔
- Next module: Phase 7 step D (pages: Idea Generator, Content Calendar, Script Studio, Channel Trending tabs; browser tests; phase report).

**Owner request (2026-11-16), added to step D:**
1. A **Build** tab beside **Run discovery**: add a niche or channel yourself, with your own channel name or names TubeForge suggests (as in discovery).
2. Channels added outside discovery (onboarded through the 10 steps) are taken into the same pipelines and pages: Idea Generator, Content Calendar, Script Studio and Channel Trending.

Both are done (see below). Decision: an existing channel takes a blueprint by **approving it for that channel**; its earlier blueprint is superseded. A channel with no blueprint still works, with one general pillar.

**Phase 7 step D done (2026-11-16):**
- **D1, backend:**
  - `POST /niches/build`;
  - blueprint approve with `channel_id` (attach to an existing channel; versions counted per channel; this fixed a unique-version clash the test found).
- **D2, Build tab** and the approve dialog with "New channel / A channel I already have"; shared accessible Tabs component.
- **D3, pages on real data:**
  - Idea Generator, Content Calendar, Script Studio, a Projects list;
  - Trends › Turn into idea;
  - Channel Trending: Replicate and New Ideas real; Outliers sample until Phase 13.
- **D4:** docs, tracker and this report.

## Phase 7 report — 2026-11-16 (TESTING_AND_QA §7)

1. **Modules implemented**
   - **Content core (A):**
     - the similarity service (model2vec on the owner's PC, trigram fallback; limits per method, calibrated: ADR-0029);
     - script craft validators (hook 10–15 s / Short ≤ 3 s, promise ≤ 15 s / 3 s, re-hook bands, open loops closed, banned and forbidden phrases, duration ±10 %, owner slots, fact refs);
     - the value-add score; script versions, fingerprint and diff.
   - **Agents and pipelines (B):**
     - A08 Idea Generation v1.1 (packaging promise, variation mode), A09 Research v1.0, A10 Fact-Checking v1.0, A11 Scriptwriting v1.1;
     - pipelines: ideas → project → research (Wikipedia articles) → brief + claims → script → craft repair → fact check;
     - jobs `content.ideas`, `content.research`, `content.script`, `content.fact_check`.
   - **API (C):** ideas, calendar, Replicate (own videos only), projects with commands and live gate checks, research briefs, claims with override, script versions, diff, owner edits, regenerate. Guard facts are read from the database.
   - **Pages (D):** Build tab, Idea Generator, Content Calendar, Script Studio, Projects, Trends › Turn into idea, Channel Trending (Replicate, New Ideas).
2. **Files created/modified:**
   - Backend:
     - `apps/api/tubeforge/content/{similarity,craft,value_add,scripts,ideas}.py`
     - `api/v1/{ideas,projects}.py`
     - `api/v1/{niches,trends}.py`
     - `research/wiki_articles.py`
     - `admin.py`, `db/models`
   - Workers:
     - `workers/tubeforge_agents/{content_agents,content}.py`
     - `prompts/A08…A11/*`
     - `tubeforge_workers/{maintenance,tasks}.py`
   - Web:
     - `src/pages/content/*`, `pages/research/BuildPanel.tsx`
     - `components/Tabs.tsx`, `pages/ChannelTrendingPage.tsx`
     - `mocks/contentApi.ts`
     - e2e: helpers, fixtures, seed, stateful flow
   - Docs:
     - AGENT_PROMPTS, BACKEND_SPECIFICATION, FRONTEND_SPECIFICATION, CHANNEL_DISCOVERY_SPEC, DATABASE_SCHEMA
     - ADR-0029, BUILD_TRACKER, CLAUDE.md
3. **Database changes:**
   - Migration 0013: `video_ideas.packaging_promise` and `owner_value_add_prompt`, plus the `WIKIPEDIA_ARTICLES` research source, with a downgrade.
   - ORM models for the Phase 3 tables `owner_value_add`, `research_briefs`, `scripts`, `script_versions` and `fact_check_claims`.
4. **APIs implemented:** 31 new routes, plus 2 changed.
   - New:
     - `/channels/{id}/ideas` (2), `/ideas/{id}` (2) and commands, `/channels/{id}/ideas/generate`
     - `/calendar` (2)
     - `/channels/{id}/replicate`, `/channels/{id}/ideas/replicate`
     - `/projects` (4) and commands, `timeline-history`
     - `value-add` (2), `research` (2), `claims`, `/claims/{id}/override`
     - `script/versions` (3), `diff`, `regenerate`
     - `/niches/build`
   - Changed: blueprint approve with `channel_id`, and trends `to-idea` (now works).
5. **Agents created:** A08, A09, A10 and A11, all through the Gateway (free providers, then local).
6. **Tests executed (Linux, this session):**
   - **Python: 503 passed** (+321 contract subtests); ruff, mypy --strict, pre-commit and traceability are green.
     - Phase 7 added unit tests for the craft golden set (15 cases), similarity limits and the A08–A11 prompts and schemas.
     - It added integration tests for the pipelines (similarity guard, variation, injection page, contradicted-claim override, craft repair, two-source minimum, owner-edit fact check), the content APIs, and the Build tab with attach-to-existing-channel.
   - **The tests found 3 real bugs, all fixed:**
     - the calendar rejected valid ranges (contract test);
     - the locked version id was lost on refresh;
     - a blueprint version clash when attaching to an existing channel.
   - **Web unit: 48 passed.**
   - **Playwright, local run against the real API:** routes × 4 states, axe (light and dark), mobile and shell all pass (202), and the new stateful "ideas → calendar" flow passes. Only the visual snapshots differ locally; this push asks CI for new baselines (`[update-snapshots]`, key pages now Storyboard and Renders).
7. **Free-tier services used:**
   - Wikipedia (Action API extracts and REST search; Wikimedia terms, confirmed under G2).
   - The free AI providers already configured (Gemini free tier, then Groq free tier, then local Ollama).
   - The local similarity model (MIT, runs on the CPU).
   - No paid service.
8. **Resource consumption:**
   - The similarity model takes about 256 MB of RAM when loaded (half precision), only in the process that needs it.
   - Research fetches stay ≤ 2 MB each, with at most 6 articles per project.
   - Model calls per video: 1 A09, 1–2 A11, 2 A10 (more with owner edits).
   - YouTube quota: 0.
9. **Known limitations:**
   - Outliers (Channel Trending) stay sample data until Phase 13; Replicate lists only published videos, so it is empty until the channel publishes.
   - The calendar has no daily caps or side list of unscheduled ideas yet.
   - Idea Generator has no Kanban view.
   - Research uses Wikipedia only; RSS items are not yet used as research documents.
   - A refused or failed job is reported as a notification; the page shows no live progress bar (SSE `job.progress` comes later).
   - Owner script edits are checked against the A11 schema; rich-text editing is plain text areas.
10. **Remaining tasks (owner):** the Phase 7 demo and the blind review of 10 scripts (≥ 4/5 "sounds human"), then "approved". Next phase: 8 (storyboards, visuals, voice, channel art, SEMRS watermark).
11. **Demo script (on your PC):**
    1. **Update and start TubeForge.** `git pull`, then `tubeforge.ps1 setup`, then `tubeforge.ps1 start`. Check the API and both workers are running (`tubeforge.ps1 status`).
    2. **Build tab.**
       - Go to **Channel Discovery › Build**. Enter a niche, e.g. "Open source AI tools".
       - Choose **A channel I already have › Open Node AI**, then **Build blueprint**.
       - After a minute or two, open **Blueprints**, review it, then **Propose** and **Approve › A channel I already have › Open Node AI**.
       - The Idea Generator for Open Node AI opens.
    3. **Ideas.**
       - **Generate ideas** (10). After a minute, the ideas appear with packaging promises.
       - Shortlist two. Schedule one for a day this month, and see it on the **Content Calendar**.
       - Add one idea of your own; a "guaranteed" title is refused.
    4. **Approve an idea.** The project opens in **Script Studio**. Research runs: wait 1–2 minutes and refresh.
    5. **Review the research brief.** Read the facts and their sources. Accept a contradicted one only if you are sure (write the reason). Then **Approve research**.
    6. **Script.**
       - Wait for the draft and refresh.
       - Check the hook timer (10–15 s) and the re-hook marks.
       - Fill each [[OWNER: …]] slot with your own words and **Save as new version**. Wait about a minute for the fact check.
       - Fill **Your own value** (at least one field), then **Approve script**. The project moves to Storyboard.
    7. **Blind review.**
       - Repeat steps 3–6 for 10 ideas; a mix of long videos and Shorts is fine.
       - Read each final script aloud and rate it 1–5 for "sounds like a real person".
       - Send me the 10 scores. The target is an average of 4 or more.


**Fix after the Phase 7 merge (owner report, 2026-11-16):** Channel Trending › Replicate / Milk crashed on the owner's PC ("Cannot read properties of undefined (reading 'length')").
- **Cause:** the in-browser sample-data layer (MSW, still used for not-yet-real pages) kept an old Replicate mock, which answered instead of the real API with the old data shape.
- **Fix:**
  - removed the stale mocks and their stub-contract paths (Replicate, ideas, calendar, script);
  - a unit test now fails if any browser mock shadows a real API path;
  - a browser test opens every Channel Trending tab with the mock worker on, as in production;
  - pages now show a friendly "Something went wrong" panel with Reload instead of a blank crash.

**Fix (owner report, 2026-11-17): "The blueprint could not be made — gemini returned invalid JSON twice (Unterminated string)".**
- **Cause:** the blueprint answer (50 ideas + calendar) hit the output limit, so Gemini stopped mid-answer. The repair asked again under the same limit and was cut off too, and the Gateway then gave up instead of trying the next free provider.
- **Fix (AI_AGENT_ARCHITECTURE Gateway rules):**
  - adapters report a cut-off answer (Gemini `MAX_TOKENS`, Groq `length`, Ollama `length`);
  - a cut-off answer is asked again once with twice the room (cap 32,768), instead of the repair prompt;
  - a model that still returns invalid output is skipped and the next model in the chain is tried;
  - A06's allowance is raised from 12,000 to 24,000 tokens.
- **Tests:** adapter flags, the doubled retry, and fallback to the next model.

**Owner request (2026-11-17): "add free models that are authentic and give real answers according to our rules and Google, YouTube and AdSense policies".**
- **Part 1 (done):** every agent chain now tries every registered free model (migration 0014; owner-edited chains untouched).
  - Reasoning: Gemini 3.8 Flash → 3.6 Flash → Groq gpt-oss-120b → Gemini 3.5 Flash-Lite → 3.1 Flash-Lite → Groq gpt-oss-20b → local Qwen.
  - Light work: the same models, the lighter ones first.
- **Part 2 (done, ADR-0030):** new free providers were checked on their official pages against the rules below. Results:
  - **added:** Gemma 4 (`gemma-4-31b-it`, `gemma-4-26b-a4b-it`; Apache 2.0, free, same Gemini key), so every chain now has 9 models;
  - **not added:** Groq Qwen (a preview model), Mistral (free API withdrawn), Cerebras (needs a card), OpenRouter free models (prompts may be used for training), GitHub Models (prototyping only);
  - one key per provider: models added later use the stored key.

  The rules:
  - free with no billing;
  - commercial use of the output allowed;
  - acceptable data use;
  - no policy conflict with Google, YouTube or AdSense.

  Every model's output still goes through the same checks (schemas, forbidden phrases, evidence and fact checks, auditors).

**Fix (owner report, 2026-11-17): "New ideas could not be generated: gemini-3.8-flash is disabled; … groq gpt-oss-120b: kill switch".**
- **Cause:** a false A32 alarm.
  - Free-tier quota errors mention billing: Gemini's 429 says "check your plan and billing details", and Groq's links to its billing page.
  - The adapter tested for billing words before limits, so an ordinary free daily limit switched the model off. It set a kill switch and sent a "Possible charges" alert.
  - There were no charges.
- **Fix:**
  - limits (429, RESOURCE_EXHAUSTED, quota, rate limit) are now classified first; only other errors with billing wording, or a 402, raise the paid indicator;
  - Cost & Usage shows a provider's kill switch with its reason and a **Clear kill switch** button (before, provider kill switches could only be cleared through the API);
  - the agent settings dialog has **Use default list**, which restores TubeForge's default chain (all free models) for chains saved before migration 0014 or edited by hand.
- **Owner's part:** in Cost & Usage, clear the kill switch on Groq gpt-oss-120b and switch Gemini 3.8 Flash back on. Then, in Agents › Idea Generation › Settings, press **Use default list** › **Save**.

**Fix (owner report, 2026-11-17): an off-niche idea on PurfitsWellnessHub ("local code completion servers, CodeLlama, DeepSeek-Coder"), then "The research brief could not be made / Research refused the task".**
- **Causes:**
  - A08 received only the pillar names (or "General" when no blueprint was approved), so it did not know the channel's niche;
  - research searched Wikipedia with the whole long title only;
  - A09 correctly refused with too little evidence, and the owner had no way to run research again.
- **Fix:**
  - A08 gets a channel brief (niche, positioning, audience, pillars) and must stay inside it. Before approval, the blueprint built for the channel on the Build tab is used;
  - research also searches the names and key words in the title;
  - Script Studio has **Research again**, with optional extra search words (`retry-research`), and failure notifications say so.

**Fix (owner report, 2026-11-17): "Research refused the task — the sources discuss unrelated topics such as science misconceptions, San Francisco history, phonograph records".**
- **Cause:** loose Wikipedia searches for "temperature and top-P sampling" returned unrelated pages, and all of them went to A09 (which correctly refused).
- **Fix:** research now reads up to 12 candidate articles, ranks them by similarity to the topic, and keeps only the relevant ones (model2vec ≥ 0.30), at most 6. Articles found with the owner's extra search words are always kept. With too few relevant articles, the message asks for the names of Wikipedia articles as extra search words.
- **Owner's quick workaround for that project:** **Research again** with "Top-p sampling, Softmax function, Large language model".

**Owner request (2026-11-18): a proper pipeline for the whole system** — "if one runs its action, it stays in work in progress (not shown how much % is done); after completion it should move to the next station and show what is coming next"; then "a state board on top: each module with a card of inbox (from the previous module, by name), in progress, complete and forwarded to the next module (by name)" (ADR-0031).
- **Plan:** progress table written by workers → pipeline API → Pipeline page, live bars in Script Studio and on the projects list; fix the dead end where a stopped script job could not be run again.
- **Done:**
  - `job_progress` table (migration 0015). Queuing a tracked job records it as waiting. Research, script, fact check, ideas, discovery and blueprint jobs report a % and a stage in plain words while they run ("Reading articles (4 of 9)"), then done, stopped (with the reason) or waiting (free-tier limit).
  - `GET /pipeline`: 15 stations, each with its state board card (**Inbox** from the previous station, **In progress**, **Complete**, **Forwarded** to the next station), and every video's station, live progress, next station and who acts there. Hints when a job waits more than 2 minutes or shows no news for 10 minutes. Time left from earlier runs.
  - **Pipeline** page (Home › 33). Script Studio shows the live bar and loads the new brief or draft by itself when the job finishes. The projects list shows a compact bar.
  - **Write again** (`retry-script`) in Script writing, with an optional instruction.
  - Finished progress rows are deleted after 30 days.
- **Stations still move on by themselves** as before (the orchestrator does that). The line still stops at your approvals; nothing skips them.
- **Tests:**
  - Python: 6 new integration tests (queued → running → done, stopped, waiting, stalled, time left, state board, Write again, retention);
  - Vitest: 3 new;
  - Playwright: Pipeline in routes × states, axe, sidebar and mobile drawer, plus a test on the real API.
- Free-tier check: introduces no paid dependency ✔

**Security check (2026-11-18 → 2026-11-26): `picomatch` advisory GHSA-fc5q-39xc-vjpf.**
- On 2026-11-18 `pnpm audit --audit-level high` started failing on every branch, `main` included. The advisory covered `picomatch` ≤ 4.0.7, a dev-only dependency of vite, vitest and typescript-eslint, with no fixed release.
- The owner approved a narrow exception ("allow this one", 2026-11-26). Before it was added, the audit was run again: it now reports no known vulnerabilities, with `picomatch` still at 4.0.7, so the advisory was withdrawn or corrected upstream. **No exception was added.** The audit stays strict.
- Visual baselines were refreshed by CI for the Pipeline menu entry (`[update-snapshots]`).

**Fix (owner report, 2026-11-27): research for "How Late Meals Impact Deep Sleep and Recovery" (PurfitsWellnessHub) stopped at 50 % with "The provided source documents do not contain evidence … on how late meals, meal timing, or late digestion affect deep sleep, heart rate variability, or overnight recovery".**
- **Causes:**
  - In a Title Case title every word looked like a name, so Wikipedia was searched for "Late", "Meals", "Impact" and "Deep" on their own, never for "deep sleep" or "heart rate variability".
  - A09 v1.0 refused when the articles covered the parts of the idea but not the exact link in the title.
- **Fix:**
  - Searches now use the 2–3-word subjects of the title, angle and promise ("late meals", "deep sleep", "late digestion", "heart rate variability", "deep sleep duration", "meal timing", "overnight recovery quality"). In a Title Case title only real names (CodeLlama, GPT-4, HRV) count as names. Up to 12 searches, each run once.
  - **A09 prompt v1.1** (migration 0016; a prompt version the owner changed is kept): it writes the brief from what the sources say and lists the missing link as an open question ("The sources do not say whether …"). It refuses only when fewer than 2 documents are about any core part of the idea. Claims still need a verbatim quote, and A10 still checks them.
- **Owner's part:** after updating, open the project and press **Research again**. To steer it, add these extra search words: "Heart rate variability, Slow-wave sleep, Sleep hygiene, Circadian rhythm".

**Owner request (2026-11-27): Pipeline page per channel.** "This page works together for all channels; it needs a channel picker so the whole page responds to the active channel, with its state; and a top row showing every channel's state in a card."
- **Done:**
  - **Channel picker** on the page, the same choice as the top bar. The state board, the videos and the other work show the picked channel.
  - **Channels** row: one card per channel with its state, "private uploads only" and its videos on the line (working, waiting, your turn, need attention, next phase, published). Click a card to pick it.
  - API: `PipelineOut.channels` (all channels) and the `channel_id` filter.
- **Tests:**
  - Python: 1 new (two channels, the cards and the filter).
  - Vitest: 1 new (cards, picker and card click switch the page).
  - Playwright: Pipeline routes × states, axe, and the real-API test pass.

**Phase 7 approved by the owner: "APPROVED" (2026-11-27).** The owner ran the demo and the script review on their PC. They replied with approval only and gave no separate rating for the 10 scripts.

## Phase 8 — Storyboards, visuals, voice (incl. own-voice clone) & stock (started 2026-11-27)

**Plan.** Four steps, each committed and reported, with the owner's part raised only when that step comes:
- **A — Assets, rights, procedural renderer, channel art.**
  - Asset library and rights records; an asset without rights never enters a render.
  - Manual licensed import with proof.
  - Procedural renderer (Pillow) and the template registry v1 (16 templates).
  - **Channel art:** logo 800×800 and banner 2560×1440 from the blueprint, 3 variants each, safe-area preview, rights records. They appear in the Branding Studio and in the onboarding setup kit, with Download and Copy.
  - **SEMRS video watermark:** 150×150, from the owner's logo file.
  - Pages 8 and 25, and onboarding step 2.
  - *Owner part:* upload the SEMRS logo file.
- **B — Storyboard and visual plan.**
  - A12 storyboard (hook scene, pattern interrupts) and A13 visual plan; scenes get procedural visuals with rights.
  - Pages 12 and 14; the Pipeline stations Storyboard and Visuals become live.
- **C — Voice.**
  - Browser recorder with noise reduction.
  - Kokoro (EN/ES/FR) and Piper (DE thorsten; UR after the owner's listening check), with a per-voice licence registry; NC voices are blocked on monetised channels.
  - Narration per scene; page 15; the Voice-over station becomes live.
  - *Owner part:* listen to the Urdu voices.
- **D — Own-voice clone, stock, image spike.**
  - Voice profiles: live-recording tokens, consent with a one-time code, local speech-to-text check, speaker similarity, encrypted storage; OpenVoice V2 (licence re-checked before enabling).
  - Pexels/Pixabay adapters (official terms checked first; off by default). Paid stock is an interface only, disabled.
  - Image-provider spike (stays off unless free and commercial-OK).
  - Phase report.
  - *Owner part:* record voice samples and consent; optional free Pexels/Pixabay keys.
- **Free-tier check:** introduces no paid dependency ✔. Kokoro is Apache-2.0, OpenVoice and Chatterbox are MIT, and Piper voices are checked per licence. Paid stock stays disabled, with budget 0.

**✅ Phase 8 approved by the owner (2026-11-29)** with a change, built before Phase 9: *"the free source image/video sites not opened; add the video first then images in scenes; your images for the running script are very low class; add video first, then luxury image style from free sites (common user licences)"*.

**Owner (2026-12-04, evening):** "Reset my voice, it's not fully recorded, I will record it later … and go with Phase 9."
- **Delete and start over:** a voice that is still recording samples, or still waiting for consent, can now be deleted. Its samples are wiped the same way as a full delete. Then "Create my voice profile" starts again. Before, delete was only possible once the voice was Ready or turned off.
- State machine: `RECORDING_SAMPLES`/`CONSENT_PENDING` → `DELETED` (owner only), in WORKFLOW_STATE_MACHINE §8 and in the code.
- **Tests:** an integration test (sample stored → delete → file gone → a new profile can be created) and a Vitest test (the "Delete and start over" button). The orchestrator's every-transition test covers the new edges.

**Owner (2026-12-04, later):** "How do I clone my voice? I can't see this section on the dashboard." → "Add My voice in the Settings page."
- **My voice** (record samples, consent with a code, status, turn off and delete) is now also on **Settings**, so it no longer needs a video project open. It is the same section as in Voiceover Studio, plus a note: once your voice is Ready, choose "My cloned voice" in a video's Voice settings.
- **Tests:** Vitest (My voice on Settings); Settings page routes and accessibility pass.

**Owner (2026-12-04):** "Fill scenes with stock now and Change the picture are still not shown on Purfits Wellness Hub, even though the project 'How late meals impact deep sleep and recovery' has its pictures."
- **Cause:** that project's narration had been finished ("Use this narration"), so it moved to the next stage (ASSEMBLY, Phase 9). Scene pictures were locked from then on; Open Node AI's project was still at the voice-over stage.
- **Fix:**
  - Scene **pictures** stay changeable while the video is being put together (`PICTURE_EDIT_STATES` = storyboard, pictures, voice-over and assembly). This covers Change the picture, your own file, stock picks and Fill with stock.
  - The storyboard **text** stays locked once the narration is finished, because the narration was recorded for it.
  - The API returns `pictures_editable`. When pictures are locked, Visual Studio says why.
- **Tests:** API test (pictures change in ASSEMBLY, storyboard text refused) and Vitest (buttons during assembly; the "locked" note).

**Owner (2026-12-06, report):** "The script draft could not be made: the research brief provides general definitions and deficiency risks but contains no verified food swaps. Under integrity rules, we cannot invent food swaps."
- **Cause:** correct behaviour by A11: the packaging promise named "food swaps", but the approved brief had no verified claims about them, and the script writer may not invent facts. The gap: in Script writing the owner could only press Write again, which keeps the same promise and the same brief, so it would refuse again.
- **Fix (all channels):**
  - **Research again** in Script writing and Script review: back to research with up to 5 extra search words (e.g. "food sources of vitamin D, healthy food swaps"). New owner edge `SCRIPTING/SCRIPT_REVIEW → RESEARCHING` (`redo_research`). The new brief is approved again, then the script is written from it.
  - **Change title and promise** in Script Studio (Idea to Script review), so the promise can match what the research covers; then Write again.
  - The failure notice now names all three ways forward, and the advice is never cut off.
- **Not changed:** the integrity rule. The script still never invents facts the research did not verify.
- **Tests:** Python integration (redo-research from both states, extra words to the job, audited; refused while researching); orchestrator table covers the new edge. Vitest (title/promise form with validation; Research again sends the words). Introduces no paid dependency ✔.

**Owner (2026-12-08, report):** "Why not build again and again, it shows the old version."
- **Cause found:**
  - `setup` rebuilt the web pages without checking whether installing or building them worked. A failure left the old pages in place without a word.
  - Without `pnpm`, it said "placeholder", while in fact the old pages stayed.
  - The page itself had no cache rule, so the browser could keep an old copy.
- **Fixed:**
  - Each web step is checked; a failure prints a red line saying the browser still shows the OLD pages, and the update ends in red instead of "finished".
  - The build is stamped with its commit; `status` shows **Web pages: built from the installed version** or **OLD**.
  - Without `pnpm`, the build runs through Node.js's corepack (free).
  - The API sends the page with `no-cache` (hashed files: one year), so a plain reload loads the new version.
- **Tests:** unit (cache headers; static checks that the Windows script checks each step and that status reports the pages); the Windows CI checks that status prints the Web pages line. Introduces no paid dependency ✔.

**Owner (2026-12-08):** "Update not working yet. If the research or script stage fails, automatically change its title, thumbnail text and video promise according to the topic/focus keywords."
- **Built (all channels):**
  - **Research finds too few articles:** it searches once more with the topic's key words, each word once (for example "budget", "student", the pillar). It fails only if that also finds fewer than 2 articles.
  - **Research does not back the promise:** the title, thumbnail text and promise switch by themselves to the wording A09 suggested from its claims, before your review. The research-ready notice says so.
  - **The writer refuses:** the title, thumbnail text and promise switch to the writer's suggestion (or the brief's), and the script is written once more with its note.
  - **Limits and safety:** at most 2 automatic changes per project (your own edit starts the count again). The old wording is kept, Script Studio shows a before/now box with **Undo**, and each change is notified and audited. No facts are invented, and research and script approval stay yours. When research finds nothing even with the key words, the title is not changed, because there are no facts to base it on.
- **Tests:** unit (old wording kept, at most 2 changes); integration (research switch with notice and audit; refusal → switch → second draft with the note; the third refusal is left to you; second search with the topic's key words); Vitest (the change box and Undo). Introduces no paid dependency ✔.
- **"Update not working":** waiting for the owner's PowerShell output to find the cause.

**Owner (2026-12-08, report):** "There is no proper research / research approve action to initiate a project after clicking idea generation; the step to click forward to the next move is missing."
- **Cause:** a new idea offered only **Shortlist** and **Discard**. **Approve**, which makes the project and starts research, appeared only after Shortlist, and nothing said so. Generated ideas also needed a page reload to appear.
- **Fix (Idea Generator):**
  - A "How an idea becomes a video" box lists the four steps.
  - Each new idea has a primary **Start this video** button. One press makes the project, starts research and opens Script Studio, where the research is approved. It uses the same two owner steps and checks as before; a possible repeat still asks for a reason first.
  - Every card says what to do **Next**, and **Open the project** is a button.
  - After **Generate ideas**, the list refreshes itself for 3 minutes.
- **Tests:** Vitest 101 (one-press start, repeat asks for a reason, steps and Next lines, waiting line after Generate); e2e updated for the renamed button; reference screenshots refreshed by CI. Introduces no paid dependency ✔.

**Fix (CI on Windows, 2026-12-08):** after #62 merged, the Windows job on main failed once: `test_old_notifications_can_be_deleted` got two notifications in the wrong order. Cause: ids made in the same millisecond (Windows' clock moves about every 15 ms) had a random order. `uuid7()` now uses the RFC 9562 counter: within one process ids strictly increase, even in the same millisecond or if the clock goes back. Test: `test_uuid7_strictly_increases_in_the_same_millisecond_and_when_the_clock_goes_back` (fails with the old code). Introduces no paid dependency ✔.

**Owner (2026-12-07):** the Whisper video was refused four times: "The brief lacks empirical benchmarks comparing execution speed and word error rate across Whisper model sizes." Then: "build both; on changing the title, give suggestion text at their boxes: working title, thumbnail text, what the viewer will get, Write again box."
- **Cause:** same as the food-swaps video. Research reads Wikipedia, which has no speed or error-rate tests per model size, and the writer may not invent them. The owner only found out at script writing, and Write again with the same title, promise and research gets the same answer.
- **Built:**
  - **Warning at research review.** A09 v1.2 checks the title, thumbnail text and promise against its claims. It lists what has no fact behind it and suggests a title, thumbnail text, promise and a note for the writer that the research does back. Script Studio shows this in a yellow box on the brief, while the promise is still the one checked. The research-ready notice says so too.
  - **Red box after a refusal.** Script Studio shows the writer's reason and whether anything changed since. A11 v1.2 adds its own suggestion to a refusal; otherwise the brief's is used.
  - **Suggestions at their boxes.** In **Change title and promise**, each box (Working title, Thumbnail text, What the viewer will get) shows "Suggestion: …" with a **Use** button, plus **Use all suggestions**. The Write again box shows a suggested note with **Use this note**.
  - **No repeat press.** After a refusal, Write again stays disabled until there is a note, or the title, promise or research changed. The API refuses it as well (`409 SCRIPT_REFUSED_UNCHANGED`).
- **Not changed:** the writer still never invents facts, and nothing is applied without the owner pressing **Use** and **Save**. Migration 0025 moves A09 and A11 to v1.2, keeping any version the owner changed.
- **Tests:** unit (suggestion limits, instruction-like text dropped, only A11's refusal carries a suggestion); integration (promise check stored with the checked promise, warning notice, refusal suggestion and fallback, change detection, the 409 gate); Vitest (red box, Use buttons, disabled Write again, research-review warning, warning gone after the promise changed). Introduces no paid dependency ✔.

**Owner (2026-12-06, later):** "There is no button to delete old notifications. Show 10 with a fold button, then the next 10 on a 2nd page below, folded in 10s."
- **Delete:** every read notification has a **Delete** button, and **Delete all read** (after a confirmation) clears them all. Unread ones must be read first, so no alert disappears unseen. API: `POST /notifications/{id}/delete` (409 `NOTIFICATION_UNREAD` if unread) and `POST /notifications/delete-read`; delivery records go with them. The audit log is not touched.
- **10 at a time:** the inbox loads 10 notifications per page. Each page is a group with a fold button ("Notifications 1–10 (page 1)"); a folded group shows its unread count. **Show the next 10** adds page 2 below, then page 3, and so on.
- **Tests:** Python integration (delete rules, other users 404, delete-read keeps unread, deliveries removed), contract tests; Vitest 94 (groups of 10, fold, next 10, delete, delete all read). Introduces no paid dependency ✔.

**Owner (2026-12-06):** "Make whole TubeForge frontend/dashboard buttons in 3D styles, with shadow bars and animated floating … whole buttons in whole system, including all pages."
- **Done:** every button on every page now sits on a solid shadow bar (a darker shade of its own colour) with a soft shadow under it, and floats gently. Hover lifts it, a click presses it down onto the bar. This covers the shared `Button` (all four kinds) and every hand-made button: tabs, Emergency Stop, Search, Sign out, the mobile menu, toasts, banners, table sorting, the Pipeline channel cards, the Discovery list, stock-picker tiles, the small "link" buttons, and the browser's "Choose file" button.
- **Owner (same day):** "Add it on channel picker, video project picker, visualization picker; every clickable button must be 3D." Every dropdown picker now has the same shadow bar and float. The bell and the channel-art download link are 3D buttons too. Tick boxes and round options get a small 3D edge. The grey bar is lighter in dark mode so it stays visible.
- **Owner (same day):** "Make the notification bell a shining dark yellow, visible on both screens." The bell is now gold (darker gold on the light screen, bright gold on the dark one) with a soft glow that brightens every few seconds.
- **Calm by design:** disabled buttons are flat and still; with the computer's "reduce motion" setting nothing floats. The end-to-end tests run with that setting so clicks are reliable.
- **Tests:** web lint, types, Vitest 91, build and demo build pass. Reference screenshots refreshed by CI (`[update-snapshots]`). Introduces no paid dependency ✔.

**Owner (2026-12-03, later):** "Fill scenes with stock and Change the picture are still not built on Purfits Wellness Hub, but on Open Node AI they work. Do the same for Purfits Wellness Hub, SEMRS and future channels. Make all buttons 3D."
- **Cause:** nothing depends on the channel. Visual Studio listed the scenes, with Change the picture and Fill with stock, only once at least one picture existed. A project whose storyboard existed but whose pictures had not been drawn yet (or had failed) showed only a message.
- **Fix (all channels, now and future):**
  - As soon as the storyboard exists, every scene is listed with **Change the picture**, and **Fill scenes with stock now** works. A note explains that no picture exists yet.
  - "Make the visuals again" is offered whenever the project is at the pictures stage and no job is running.
  - The pictures job now **keeps** a picture you or stock already put in a scene, instead of drawing over it.
- **3D buttons:** every button has a light top edge, a darker bottom edge and a soft shadow; it lifts on hover and presses down on click. Flat when disabled; no motion with reduced-motion settings. Reference screenshots were refreshed by CI (`[update-snapshots]`).
- **Tests:** Vitest 80 (scenes before any picture). Python: the pictures job keeps the owner's picture. Accessibility checks pass with the new buttons.

**Owner (2026-12-03):** "In the Purfits channel's page: no visualization, no image replacement box, no free sites shown."
- **Cause:** that project had not reached the pictures stage. Pictures, and with them "Change the picture" and the stock box, exist only after the script is approved and the storyboard is made. Visual Studio only said "The storyboard is made after you approve the script".
- **Fix:**
  - Visual Studio now names the project's stage and says what comes next.
  - The free-stock box (connect sites, stock first) shows on every project. Filling waits until the pictures exist.

**Owner (2026-12-01):**
- (1) "TubeForge does not designate the project: when I run a 2nd script on Open Node AI it does not run (need multiple video projects in one channel at a time)";
- (2) "I changed the channel picker from Open Node AI to Purfits Wellness Hub, but idea generation on Purfits Wellness Hub did not act; it still opened the Open Node AI project at the visuals stage".

- **Causes:**
  - The menu's project pages opened the last project viewed on *any* channel. So after a second project was started, Script Studio from the menu still opened the first one.
  - Channel pages (`/channels/<id>/ideas`) kept the channel from their address when the top-bar channel changed.
  - Nothing in the backend limits a channel to one project. Script and research jobs run 4 at a time; picture and voice jobs run one at a time on the PC, to protect its memory.
- **Fix (web):**
  - The last project is remembered **per channel**, and the menu opens the chosen channel's last project, or asks you to choose.
  - Changing the channel in the top bar moves the open page: a channel page opens the same page for the new channel, and a project page opens that channel's last project.
  - Script Studio, Storyboard, Visual Studio and Voiceover get a **Video project** picker that lists the chosen channel's projects with their stage, to switch between several videos of one channel. A note appears when the open project belongs to another channel.
- **Tests:** Vitest 79 (per-channel memory, page follows the channel, the picker on project pages). Playwright against the real API passes. The Calendar route needs an idea scheduled in the current month, which the stateful test creates.

**Owner (2026-11-30):** "not updated yet, new sites not showing" → "fix the update".
- **Cause:**
  - TubeForge kept running the old version while the files were updated (`start` only says "already running").
  - The new stock sites sat behind a small "Connect another free site" link.
- **Fix:**
  - New **`tubeforge.ps1 update`** does it all in one step: it stops TubeForge, downloads the newest version, runs setup and starts again (the setup and start come from the new script). It then says plainly "updated to <version>" or "already the newest version".
  - Files changed inside the app folder, which used to block git, are put aside safely (git stash) instead of failing.
  - `get-tubeforge.ps1` now stops TubeForge first, checks every git step, and shows the version.
  - `status` shows the installed version.
  - Visual Studio always lists the sites not connected yet, under the stock-first bar.

**Owner (2026-11-29):** "Pexels: new API key issuance is currently paused. Pixabay done. Add all other free sites like this, i.e. Unsplash etc. and more."

**Done (2026-11-29): more free stock sites (ADR-0037).** Terms checked on each site's own pages (via search).
- **Unsplash:** high-quality photos with your free key (unsplash.com/developers). TubeForge credits the photographer and Unsplash (with their links) and tells Unsplash when a photo is used, as its rules ask. Limit 50 requests per hour.
- **Wikimedia Commons:** photos and videos, **no key**. Only public domain, CC0 and CC BY files are used; CC BY credit lines are recorded.
- **NASA Image and Video Library:** space and science photos and videos, **no key**. Items marked as someone else's are skipped; no NASA logos or implied endorsement.
- **Openverse:** millions of openly licensed photos, **no key**. Same licence filter as Commons.
- **Licences:** NonCommercial, NoDerivatives, ShareAlike or unknown licences are never used. Each file keeps its own licence, link and credit.
- **Not built:** Coverr (free videos). Its pages disagree on credit and limits, and its API documentation could not be read. I can add it later if you want.
- **Connect box:** Visual Studio lists the sites not connected yet: "free key" or "no key needed" (one click: **Switch on and test**). It also notes that Pexels has paused new keys, while existing Pexels keys still work.
- **Stock first uses every connected site:**
  - videos: Pexels, Pixabay, Commons, NASA;
  - photos: also Unsplash and Openverse.
- **Tests:** 6 unit tests (Unsplash key, UTM links, download call; Commons licence filter and credit; NASA third-party skip and file choice; Openverse licence filter; registry) and 1 integration test (no-key site switched on and tested; Unsplash needs its key).
- Free-tier check: introduces no paid dependency ✔.

**Change done (2026-11-29): stock first in scenes (ADR-0036).**
- **Connect and test in one step:** Visual Studio shows a box (Pexels or Pixabay, a link to the free key page, your key, **Connect and test**). TubeForge saves the key sealed, switches the provider on and runs one test search, then tells you plainly whether it works (wrong key, limit reached, or the site cannot be reached from your PC). Before, the sites were off until set up in Cost & Usage, which is most likely why they "did not open".
- **Videos first, then high-quality photos.** With a provider connected, the visuals job gives every scene a free stock **video** (largest MP4 up to 1080p), else a **photo**, else it keeps the drawn picture with the reason.
  - Quality filters: Pexels large photos and Full HD videos; Pixabay Editor's Choice, most popular, at least 1920 px; landscape for long videos, portrait for Shorts.
  - Each item is used once per video.
  - Charts with research numbers stay drawn, and your own media are never replaced.
  - **Fill scenes with stock now** does the same for projects you already have.
- **Search words:** A13 prompt v1.1 writes 1–3 real-footage phrases for every scene. Without them, TubeForge uses the main words of the scene's visual idea.
- **Rights are unchanged:** every file is read again by its id, comes only from the provider's hosts, is checked, and gets its licence record and credit ("Video by … on Pexels"). Without ffmpeg yet, a stock video's keyframe is the provider's thumbnail.
- **Migration 0022:** scene treatment `STOCK_MEDIA`; A13 prompt v1.0 → v1.1.
- **Bug found by the tests and fixed:** two different stock searches could share one cache entry (a name clash in the cache key), so later scenes got the first search's results.
- **Tests:** 4 new integration tests (videos first, then photos; charts stay drawn; each item once; orientation and quality filters sent; connect with a wrong key, then a good one, and the key never returned; fill needs a connected provider) and 1 unit test; Vitest: connect → test → fill.
- Free-tier check: introduces no paid dependency ✔.

## Phase 8 report — 2026-11-29 (TESTING_AND_QA §7)

1. **Modules implemented**
   - **A — assets and channel art:** content-addressed file store with a rights record for every file (`usable()` is the one check); logo and banner drawn from the blueprint; the video watermark from your logo; Asset Library on the real API.
   - **B — storyboard and pictures:** A12 storyboard and A13 visual plan; 16 procedural templates (12 drawn, 4 from your media); a keyframe per scene with rights; Storyboard Studio and Visual Studio; the Pipeline stations Storyboard and Visuals.
   - **C — voice-over:** 24 licensed voices in all 5 languages (Kokoro, Piper) in their own environment; your recordings cleaned; takes per scene; **Use this narration**.
   - **D1 — styles and your clone:** narration styles (Nature documentary and 4 more) for every voice; My voice (live samples, spoken consent code, same-speaker check, sealed storage, delete wipes all); clone narration with OpenVoice V2, locally.
   - **D2 — music:** music library (your tracks, YouTube Audio Library imports with licence, CC0, TubeForge-made beds in 5 moods); one bed per video.
   - **D3 — your photos and clips:** the rights form per scene (own, licensed, CC0, public domain), licence proof, monetised-channel refusals.
   - **D4 — stock:** Pexels and Pixabay (off by default, your own keys, cached search, one picked item per import with licence and credit); paid stock slots that cannot be activated; the image spike kept off.
   - Also in this phase: project pages from the menu open your last project or ask you to choose one (owner report 2026-11-29).
2. **Files created/modified (main):**
   - Backend: `apps/api/tubeforge/{assets,stock}/`, `api/v1/{assets,channel_art,storyboards,voice,voice_profiles,music,stock,providers,projects}.py`, `gateway/{registry,paid}.py`, `progress.py`, `admin.py`.
   - Workers: `workers/tubeforge_agents/{storyboard,narration,voice_profiles,stock_media}.py`, prompts A12/A13; `workers/tubeforge_media/{channel_art,templates,scene_media,audio,music}.py`, `tts/*` (registry, engines, runners, install, clone); `tubeforge_workers/{maintenance,tasks}.py`.
   - Web: `pages/content/{StoryboardPages,VoicePage,MyVoice,MusicSection,StockPicker,ProjectMissing}.tsx`, Branding Studio channel art, `AssetsPage`, `usage/UsagePage`, `lib/{wav,lastProject}.ts`, mocks, e2e.
   - Docs: ADR-0033, ADR-0034, ADR-0035; BACKEND_SPECIFICATION, FRONTEND_SPECIFICATION, DATABASE_SCHEMA, FREE_TIER_PROVIDER_MATRIX, AGENT_PROMPTS, BUILD_TRACKER, this file.
   - Windows: `tubeforge.ps1 setup` installs the voices and asks about the clone.
3. **Database changes (all with downgrades):** 0017 channel art · 0018 storyboard scenes and visuals · 0019 voice styles and recording tokens · 0020 project music · 0021 stock and image provider rows (all off) and their free limits.
4. **APIs implemented:** 33 routes for this phase (channel art 3, watermark 1, assets 3, storyboard and scenes 5, voice and narration 6, voice profiles 6, music 5, stock 4), plus project commands `retry-storyboard`, `retry-visuals`, `retry-voice`, `finish-narration`, and the provider `available` flag.
5. **Agents created:** A12 Storyboard and A13 Visual Creative (through the Gateway, free providers then local). No agent can search, import or buy stock, record or clone a voice.
6. **Tests executed (Linux, this session):**
   - **Python: 695 passed** (+358 contract subtests) · ruff, ruff format, mypy --strict, pre-commit (gitleaks, traceability) green. The one failure in the full run was the API-contract snapshot, which changed while the run was going; it passes after the re-export.
   - **Web unit (Vitest): 75 passed** (new: stock picker, licence proof in the Asset Library, menu project choice) · eslint, prettier, tsc green.
   - **Playwright against the real API:** desktop, mobile and stateful pass (213), including every sidebar link, the "choose a project" card and Cost & Usage with the new provider rows. Only the visual screenshots differ locally; their baselines come from CI.
   - Real bugs the tests found in this phase, all fixed: the `job_progress` entity check (scene, voice profile), a stale profile read during consent, the NUL-character project filter, the generated-client name clash, the menu's sample project id ("Invalid request"), and the stock client dropping preview sizes.
7. **Free-tier services used:** none new are on by default. Optional, with your own free keys: Pexels and Pixabay. Local and free: Kokoro (Apache-2.0), Piper voices (per-voice licence), OpenVoice V2 and faster-whisper tiny (MIT), Pillow, Source Sans Pro (OFL). No paid service; paid stock cannot be activated; the stock budget is 0.
8. **Resource consumption:** voices ≈ 700 MB on disk for all 5 languages (`--only` picks some); the clone ≈ 1.5 GB more (optional). TTS and the clone run as separate programs only while a job runs; a 10-minute narration on CPU takes a few minutes. Stock: one request per search (cached 24 h) and two per import. YouTube quota: 0 (nothing uploaded in this phase).
9. **Known limitations:**
   - Piper and the clone could not be run for real in the build sandbox (their download hosts are blocked here); Kokoro was. Please check them on your PC (demo steps 4 and 5).
   - Pexels and Pixabay were tested against recorded answers, not live (their sites are blocked here). Recheck the terms on the live pages when the registry asks (every 90 days).
   - There is no separate RAM guard test yet: heavy jobs run one at a time on the heavy queue. Measure RAM during the demo (Task Manager) and tell me the peak.
   - Urdu voices stay "commercial use not confirmed" (open question: their training recordings' licence).
   - Clips show a keyframe only; motion, music mixing, and the stock share warning (60 % of runtime) come with the Phase 9 timeline and render.
   - The Asset Library has no "Stock" tab: stock is picked per scene in Visual Studio. The library now shows each file's credit and source, and **Add licence proof** for licensed files (the button Visual Studio already pointed to was missing; added in D4).
10. **Remaining tasks:**
    - Yours: the demo below, then reply "approved". Open question: Urdu voice licence (ask the voice authors, or record Urdu yourself on monetised channels).
    - Next phase: 9 (editing and rendering: timeline, motion, music mix, captions, proxy and final render).
11. **Demo script (on your PC):**
    1. **Update:** `get-tubeforge.ps1`, then `tubeforge.ps1 setup` (answer **y** to the clone if you want it), then `tubeforge.ps1 start`. Open http://127.0.0.1:8765.
    2. **Channel art:** Branding Studio of Open Node AI › **Draw logo and banner**, pick one of each, download, upload in YouTube Studio › Customization › Branding. Upload your SEMRS logo for the watermark.
    3. **Storyboard and pictures:** open a project from **Projects** that has an approved script, look at Storyboard Studio, then Visual Studio. Change one scene's picture with a template.
    4. **Voice:** Voiceover Studio › listen to a scene, choose **Nature documentary** for the channel, record one scene yourself, press **Use this narration**.
    5. **Your clone:** Voiceover Studio › My voice › record the samples (3 minutes or more) and the consent sentence with the code; when it says READY, make 3 scenes in your cloned voice and 1 in a Kokoro voice.
    6. **Music:** Background music › make a bed (Calm) or import a track with its licence, and choose it for the video.
    7. **Your photo:** Visual Studio › Change the picture › Photo pan › Your file › choose a photo you took.
    8. **Free stock (optional):** get a free key at pexels.com/api, add it in Cost & Usage › Providers › Pexels and switch it on. Then Visual Studio › Change the picture › Photo pan › **Free stock**, search, pick one photo, read the licence, tick, **Use it for this scene**. The scene shows the photo and its credit is in the rights record.
    9. **A bought stock clip (optional):** buy it on the site with your own account, then Visual Studio › Your file › Licensed, enter the licence, upload the clip, and add the receipt in the Asset Library.
    10. Tell me: how the clone sounds, the RAM peak, and anything that looked wrong. Then reply "approved".

**Phase 8 step D4 done (2026-11-29): free stock photos and videos (off by default), paid stock slots, image spike (ADR-0035).**
- **Terms checked first** (2026-11-29, the providers' own pages through search; the sandbox cannot open pexels.com or pixabay.com directly): Pexels API (200 requests per hour, 20,000 per month, credit Pexels and the photographer) and Pexels License; Pixabay API (100 requests per 60 s, **cache 24 h**, no mass downloads, download what you use) and Pixabay Content License. Both allow commercial use without required attribution; what is not allowed is shown before every import.
- **Off by default:** `pexels:stock` and `pixabay:stock` (migration 0021). They work only after you add your own free key in **Cost & Usage › Providers** and switch one on. Their limits are enforced and counted there.
- **Visual Studio › Change the picture** (photo templates) › **Free stock (Pexels / Pixabay)**:
  - search (the visual plan's search ideas are one click away), photos or videos, 24 per page;
  - previews come through TubeForge (your browser never contacts the provider), with the provider's credit line;
  - pick **one** item: the licence, its "not allowed" list and the credit are shown; tick the box, then **Use it for this scene**.
- **Import job** `media.stock_import`: reads the item again from the provider by its id (the download address never comes from the browser), downloads that one file (photo ≤ 20 MB, MP4 up to 1080p ≤ 150 MB), checks it like your own files, and stores it with rights (`STOCK_FREE_LICENCE`, licence name and link, "Photo by … on Pexels", source page and item id, who chose it). The scene is drawn from it; the picture inherits the rights.
- **Network rule:** stock requests go only to the providers' own hosts (api/images/videos.pexels.com, pixabay.com, cdn.pixabay.com), https, public addresses, each redirect re-checked; the key is never sent across a redirect or stored in a cache key.
- **Paid stock:** Shutterstock, Adobe Stock, Storyblocks, Pond5 and Getty are slots marked **Not configured**. They cannot be switched on or activated (no adapter), so nothing can be bought; buy on the provider's site and import with proof (step D3).
- **Image spike:** Cloudflare Workers AI with FLUX.1 [schnell] (Apache-2.0 weights, free daily allowance) is recorded and **kept off with no adapter** (account and token needed, free-plan limits on heavy models unclear, AI pictures need the synthetic-content disclosure). Revisit for thumbnails only if you ask.
- **Fixed while testing:** the stock client dropped the URL's own query (preview sizes) when it added none of its own.
- **Tests:** Python unit 13 (Pexels and Pixabay parsing, key placement, the 1080p video choice, allowed hosts and private addresses, redirects without the key, error messages, size and type limits, paid slots) and integration 3 (off until key and switch; cached search, previews through the API, an outside address blocked, one photo becomes a scene with full rights; rows without an adapter can never be switched on or activated). Vitest: the stock picker (search, licence, confirm, import).
- Free-tier check: introduces no paid dependency ✔ (both APIs free with your own key and off by default; paid slots cannot be activated; image spike off).

**Phase 8 step D3 done (2026-11-28): your own photos and clips in scenes, and licensed imports with proof.**
- **Visual Studio › Change the picture:** the 4 media templates (Photo pan, Your camera, Screen recording, Map) now open **Your photo or clip, with its rights**. You choose:
  - **my own;**
  - **licensed**, with the licence name, page and commercial-use flag;
  - **CC0 or public domain**, with the page you got it from.

  Then add a credit and a caption, confirm, and pick the file. The scene is drawn from it with your brand.
- **Files:** photos (PNG/JPEG/WebP ≤ 20 MB) are decoded safely. For clips (MP4/WebM/MOV ≤ 150 MB), the keyframe is a frame from 1 s in (ffmpeg; without it a branded card until Phase 9).
- **Rights:** every file gets its rights record, and the scene's picture inherits it. On a monetised channel, non-commercial or editorial-only files are refused at upload, and also by the check before the voice-over.
- **Licence proof:** `POST /assets/{id}/licence-proof` keeps your receipt or licence PDF with the rights record (marked verified by you).
- **Tests:** Python: 9 drawing tests (each media template × both sizes, contrast, the photo visible, the clip card, bad files) and the upload API (confirm, licence name, file type, own photo → scene with inherited rights, non-commercial clip allowed then refused when monetised, the guard refuses it too, proof saved). Vitest: the media form.
- Free-tier check: introduces no paid dependency ✔.

**Phase 8 step D2 done (2026-11-28): background music library (owner request).**
- **Voiceover Studio › Background music:** every track needs a licence.
  - **TubeForge-made beds:** original music made in code for a mood (Calm documentary, Inspiring, Upbeat, Suspense, Neutral). About −18 dBFS with fades, so it sits under a voice. Commercial use OK.
  - **Your own music, YouTube Audio Library tracks** (you download them in YouTube Studio › Audio Library and import them with the credit text if asked) and **CC0 tracks** (with the page you got them from). You tick a box to confirm the licence.
  - **No CapCut or Canva library music.**
- **Choose a track for each video.** On a monetised channel, tracks that do not allow commercial use are refused. Phase 9 mixes the music under the narration (about 10 dB quieter).
- **Data:** migration 0020 (`video_projects.music`). **New free dependency:** numpy, declared directly (BSD-3-Clause; it was already installed through another package).
- **Tests:**
  - Python: 6 music-bed tests (level, fades, determinism, moods differ, file types) and the music API (confirm required, CC0 needs a source, non-audio refused, credit kept, bed job, project choice, non-commercial refused when monetised, none).
  - Vitest: 1 new. e2e: the voice page with music.
- Free-tier check: introduces no paid dependency ✔.
- **Your part (D2):** in a project's Voiceover Studio, make a Calm documentary bed and choose it, or import a YouTube Audio Library track with its credit text.

**Phase 8 step D1 done (2026-11-28): narration styles and your own voice clone (ADR-0034).**
- **Owner decision:** the "BBC / wildlife documentary" request means a **narration style**, used optionally with your own voice and with the free voices. No real narrator is imitated, and only your own voice can be cloned.
- **Styles:** Natural, **Nature documentary** (slower, calm, warm, long pauses), Explainer, Storytelling, Calm news.
  - TubeForge's voices and your clone speak sentence by sentence at the style's pace, with its pauses.
  - For your own recordings, a reading tip is shown.
- **My voice** (Voiceover Studio):
  - **Samples:** create a profile, then read the shown passages into the live microphone (no file upload). Each recording needs a single-use token. Samples are encrypted and can never be downloaded.
  - **Consent:** after 3 minutes, read the consent sentence with an 8-digit code. The job `voice.verify` checks the code (local Whisper tiny) and that it is the same voice (OpenVoice embedding), then marks the profile **Ready** or **Not accepted**.
  - **Delete my voice** wipes everything made from your voice.
- **Clone narration:** choose **My cloned voice**, then the TubeForge voice it starts from, and a style. Takes are labelled as your clone. "Use this narration" checks your profile is Ready.
- **Install:** setup asks whether to install the clone (`fetch-voices --clone`, about 1.5 GB: torch CPU, OpenVoice pinned to a commit, Whisper tiny; files sha256-pinned).
- **Not run here:** this sandbox's network blocks the PyTorch host and Hugging Face's file CDN. The clone was therefore tested with stand-ins; **the real clone and the similarity threshold get checked on your PC**.
- **Data:** migration 0019 (`recording_tokens`, `voice_configurations.style`, job progress for voice profiles).
- **Tests:**
  - Python: the voice-profile API flow (no token, used token, encrypted sample never served, samples done, consent code, verify, Ready, clone narration in the documentary style, delete wipes), a wrong code rejected (security event), an expired token, styles on free voices, code-in-words parsing.
  - Vitest: 2 new.
- Free-tier check: introduces no paid dependency ✔.
- **Your part (D1):**
  1. Run setup and answer **y** to the voice clone.
  2. In the Voiceover Studio › My voice, record about 3 minutes, then your consent.
  3. When Ready, choose **My cloned voice** and **Nature documentary**, make a voice-over, and tell me how it sounds.
- **Still open:** Urdu on monetised channels (ask the voices' authors, or record Urdu yourself).

**Phase 8 step C done (2026-11-28): voice-over — free licensed voices and your own recordings (ADR-0033).**
- **Flow:** visuals ready → Voice-over. TubeForge speaks every scene with the channel's voice. Then it is **your turn**: listen, record any scene yourself, pick takes, and press **Use this narration**. The project then moves to video editing (Phase 9).
- **Voices** (`workers/tubeforge_media/tts/voices.json`, each with licence, source and commercial flag):
  - **Kokoro int8:** 12 English voices (US and UK, female and male: Heart, Bella, Nicole, Sarah, Michael, Adam, Fenrir, Emma, Isabella, George, Daniel, Lewis); ES Dora, Alex; FR Siwis. Apache-2.0.
  - **Piper:** ES Davefx (CC0), Ald (Unlicense), Sharvard male and female (CC BY 3.0); FR Siwis (CC BY 4.0); DE Thorsten and Kerstin (CC0); UR Fasih and Aegis. CC BY voices keep their credit line in every take's rights record.
  - **24 voices in all:** EN 12, ES 6, FR 2, DE 2, UR 2.
  - **Urdu:** the model cards say MIT, but the recordings they were trained on state no licence. So they are **"commercial use not confirmed"**: never on a monetised channel, and elsewhere only after you listen and accept them.
- **Engines:** `tubeforge-admin fetch-voices` (run by setup; optional) installs them in their **own environment** (`data\tools\tts`) and downloads ≈ 700 MB of voices for all 5 languages (`--only es,de` picks some), each checked by sha256. The worker runs them as **separate programs**: their GPL parts never mix with TubeForge's code.
- **Your recordings:** the browser recorder uses the browser's noise suppression, echo cancellation and automatic gain, and sends WAV. The job `media.recording` checks the file, trims silence and levels peaks to −1 dBFS. You can also upload a WAV file.
- **Rules:**
  - every take has a rights record (`MODEL_OUTPUT` with the voice licence, or `OWNER_CREATED`);
  - "Use this narration" is refused while a scene has no take, or if a TTS take's licence does not fit a monetised channel;
  - a take belongs to the scene's words, so it survives a new storyboard version.
- **Jobs** (live on the Pipeline page): `content.narration`, `media.voice_preview`, `media.recording`. The Voice-over station is live; after TubeForge's job it shows **Your turn**.
- **API:** `GET`/`PUT /channels/{id}/voice`, voice preview, listening check, `GET /projects/{id}/narration`, the recording upload, take select; commands `retry-voice` and `finish-narration`.
- **Web:** Voiceover Studio (page 15) on the real API.
- **Checked for real here:**
  - `fetch-voices` installed Kokoro, and all 15 Kokoro voices spoke (3.5 s of audio in 1.9 s).
  - The narration pipeline ran against a real database with real Kokoro: 3 scenes in 5.2 s, then Use this narration → editing. The Piper voice files are blocked by this sandbox's network, so Piper was not run here; its command line and files are pinned.
- **Tests:**
  - Python: registry rules, engine argv, WAV clean-up and refusals, installer checksum and host rules; the narration pipeline (TTS → owner take → reselect → redo keeps your take → finish; Urdu unchecked → record; accepted → speaks; monetised → refused); the voice API.
  - Vitest: 3 new (WAV encoder, takes and upload, voice choice).
  - e2e: routes × states, axe and mobile for page 15.
- Free-tier check: introduces no paid dependency ✔.
- **Owner part (now):**
  1. Run setup again (it installs the voices).
  2. Open a project at Voice-over, listen, record a scene yourself if you like, and press **Use this narration**.
  3. For Urdu: press **Listen** on Fasih and Aegis and accept the one that sounds right.
- **Open question (owner):** the Urdu voices' training-data licences. Should we ask their authors, or keep recording Urdu yourself on monetised channels?

**Owner request (2026-11-28, during step C), to be built in step D: a voice-cloning and recording section in the Voiceover Studio, with documentary-style narration ("BBC, wildlife documentary, etc.").**
- **Plan for step D:** a **My voice** section. You record voice samples live and read a consent sentence with a one-time code; TubeForge checks the code with local speech-to-text and checks it is the same speaker. Only then is your voice profile READY, and it can narrate any scene in your own voice (OpenVoice V2 converter, licence re-checked first).
- **Narration styles:** presets such as *Nature documentary* (calm, slower, longer pauses, warm), *Explainer* and *Storytelling*. They work with your voice, your clone and the free voices.
- **Not allowed (ADR-0019, CLAUDE.md):** cloning or imitating any real narrator (for example BBC or wildlife-documentary presenters). Only your own voice can be cloned, with recorded consent.
- **Asked the owner to confirm** that this is what they meant.

**Owner request (2026-11-28): background music, and more voices.**
- **More voices:** done in step C. 8 more free English Kokoro voices were added (Apache-2.0; each one was tested), then (owner request: "add all other language voices") 6 Piper voices for Spanish, French and German, for 24 in all. Voices whose licences are unclear or share-alike were left out (ADR-0033). Urdu has only the two Piper voices that exist.
- **Background music:** planned for step D (music library), then mixed in Phase 9.
  - **Sources, each with a rights record (VIDEO_PRODUCTION_SPEC §7):** your own music; YouTube Audio Library tracks you download in YouTube Studio and import with their licence; CC0 tracks; and music beds TubeForge makes itself. No CapCut or Canva library music.
  - **Moods:** e.g. calm documentary, upbeat, suspense.
  - **Mixing:** in Phase 9 the music sits under the narration, quieter by 10 dB.

**Phase 8 step B done (2026-11-27): storyboard and scene visuals.**
- **Flow:** approving the script now queues the storyboard. Storyboard → Visuals → Voice-over happens by itself, with live progress on the Pipeline page and in both studios. If a step fails, the owner gets a notification and a **Make … again** button.
- **A12 Storyboard v1.1** (job `content.storyboard`):
  - Code splits the locked script into numbered sentences; A12 only groups them into scenes. So the narration is your script word for word, and durations are measured from the words, never guessed.
  - Scene 1 is always exactly the hook. Scenes with a re-hook line are pattern interrupts. On-screen text with a forbidden promise is dropped.
  - A bad cut gets one repair call; if that fails too, code cuts the scenes itself, so the project never stalls here.
- **A13 Visual Creative v1.0** (job `content.visuals`, heavy queue):
  - A13 picks one of the 12 drawable templates per scene, with its fields.
  - **Code checks:** registry, fields, forbidden text, the soft reminder only at the end, and chart numbers only from cited supported claims. Otherwise a text template, with the reason shown.
  - **Variety:** ≤ 40 % per template, a pattern interrupt changes the picture, the hook is bold, and the opening differs from the channel's last 5 videos.
  - Each scene's keyframe is drawn with the channel brand and stored with a rights record. Then `assets_ready` → Voice-over.
- **Template registry v1:** 16 templates; 12 drawn now (`tubeforge_media.templates`); 4 need your media (step D).
- **Data:** migration 0018 adds `storyboards.script_version_id` and `author_type`, the scene hook and interrupt flags, the visual plan and `visual_asset_id`, and `job_progress` for scenes.
- **API:**
  - `GET` and `PUT /projects/{id}/storyboard`: your changes save a new version; narration is not editable.
  - `PUT /projects/{id}/scenes/{scene_id}/visual`: another template for one scene, queued as `media.scene_visual`.
  - Commands `retry-storyboard` and `retry-visuals`.
- **Web:**
  - Storyboard Studio (page 12) and Visual Studio (page 14) on the real API.
  - The Pipeline stations Storyboard and Visuals are live: stations are now marked built one by one, not by phase.
- **Tests:**
  - Python: 20 cutting and visual-rule tests; the template tests; the pipeline from locked script → scenes → pictures with rights → Voice-over (a bad first cut repaired, a contradicted chart and a media template replaced, the pattern-interrupt rule, a redraw); the storyboard API (view, owner version, stale 412, forbidden 422, scene redraw job, media template refused, old-version scene 404, retry commands).
  - Vitest: 2 new; the shell, registry and pipeline tests updated.
- Free-tier check: introduces no paid dependency ✔ (Pillow and Source Sans Pro were already in; the models used are the free chains).
- **Owner part (now):** after updating, open a project at the Storyboard station (or approve a script), watch the Pipeline move to Visuals and Voice-over, then look through both studios and change anything you want.

**Owner report and decisions (2026-11-27): script finalisation before step B (ADR-0032).**
- **Report:** the approved PurfitsWellnessHub script ("How Late Meals Impact Deep Sleep and Recovery") reached the Storyboard inbox with two `[[OWNER: Share your experience …]]` prompts still in its text. Approval checked the "Your own value" fields, not the prompts in the script. The voice-over would have read them aloud.
- **Owner decisions:** your own value is **optional** (TubeForge never needs it). It stays available, with **3 Gemini suggestions** per part to pick from, plus the free-text box.
- **Done:**
  - **Approval:** a new guard, `owner_slots_filled`, refuses a script with a raw `[[OWNER: …]]`.
  - **Drafts:** empty places are lifted out of the spoken text after each A11 draft and kept as optional suggestions (`scripts.lift_owner_slots`).
  - **Value-add:** the "Your own value" minimum defaults to 0.
  - **Reopen:** `reopen-script` (STORYBOARDING → SCRIPT_REVIEW).
  - **Script Studio › Your parts (optional):** your words or a pick; **Put my words in** / **Remove my empty parts**; the suggestions list; the reopen notice.
  - **A11 owner-part options** (`A11_OWNER_PARTS` v1.0, job `content.part_options`): Your sentence with `___` blanks / Ask viewers / General line from the brief. A11 never writes an experience as yours; code drops options that do, and blanks must be filled before inserting.
  - **Framework:** an agent task may carry its own prompt and schema while using the agent's settings and limits (`prompt_name`, `prompt_version`).
- **Tests:**
  - Python: lifting (your script's sentences), approval refusal → fill → approve → reopen → approve, options pipeline (a first-person option dropped, untrusted wrapping), 9 rule cases, the part-options endpoint.
  - Vitest: fill, remove, suggest and pick, blanks, reopen notice.
- **Owner's part:**
  1. Update.
  2. Open the shared project (now in Storyboard) and press **Reopen the script**.
  3. In **Your parts**, write your words, pick a suggestion (filling any `___`), or press **Remove my empty parts**.
  4. Approve again.
- Free-tier check: introduces no paid dependency ✔

**Phase 8 step A done (2026-11-27): channel art, video watermark, asset store and library.**
- **Assets:**
  - The content-addressed file store (`<data>/media/blobs/sha256/…`) and `tubeforge.assets`: every file gets a `media_assets` row and an `asset_rights` row in the same transaction.
  - `usable()` is the single check: a file without rights, or deleted or quarantined, is never served or rendered.
- **Channel art** (`workers/tubeforge_media/channel_art.py`, heavy job `media.channel_art`): 3 logos (800×800) and 3 banners (2560×1440) drawn procedurally from the channel's blueprint (palette, contrast pair, name, tagline).
  - **Font:** Source Sans Pro (SIL OFL 1.1, package `font-source-sans-pro`).
  - **Logo:** all marks stay inside the circle YouTube shows.
  - **Banner:** text stays inside the centre 1546×423.
  - **Contrast:** text is always at least 4.5:1. Mid-tone palettes are deepened so the hue is kept.
  - **Rights:** every file has `SYSTEM_GENERATED`, commercial use, and lineage (renderer, font and licence, blueprint, palette, measured contrast).
  - **Picks:** one pick per role (`channel_art`, migration 0017).
  - **Scripts:** names in scripts the font cannot draw (Urdu) are refused with a plain reason.
- **Video watermark** (heavy job `media.watermark`): from the owner's own logo, uploaded as the raw body. You must confirm it is yours. PNG, JPEG or WebP, up to 5 MB; checked by its first bytes, then decoded safely with a pixel limit. The logo is trimmed and fitted on a transparent 150×150. Rights: `OWNER_CREATED`, verified by the owner.
- **API:** channel-art get/generate/choose, watermark upload, asset download (attachment, rights required) and the asset list. Jobs show live on the Pipeline page.
- **Web:**
  - Branding Studio › **Channel art**: draw, circle preview, desktop and phone boxes, Pick, Download PNG, Copy image, watermark upload, YouTube Studio steps.
  - Setup kit (onboarding step 2): the picked files.
  - **Asset Library** (page 25) on the real API.
- **New dependencies (free):** Pillow (HPND) and font-source-sans-pro (OFL-1.1).
- **Plan change:** the 16 procedural scene templates move to step B (storyboard needs them). The rights form and manual licensed import move to step D (with stock).
- **Tests:**
  - Python: 28 drawing-rule tests (sizes, circle, safe area, contrast for 4 palettes, watermark, refusals) and 3 integration tests (generate → pick → download, no blueprint, watermark upload rules and output; an asset without rights is never served). The worker job was also run against a real database.
  - Vitest: 2 new.
  - Playwright: Asset Library, Branding, Onboarding, routes × states and axe pass.
- Free-tier check: introduces no paid dependency ✔
- **Owner part (now):**
  1. Open the Branding Studio of each channel's blueprint, press **Draw logo and banner**, pick one of each, download them, and upload them in YouTube Studio › Customization › Branding.
  2. Upload your **SEMRS logo** for the watermark.

## Phase 9 — Editing & rendering (started 2026-12-04)

**Owner:** "go with Phase 9" (2026-12-04).

**Plan.** Five steps, each committed and reported. The owner's part (benchmarks on the PC) is raised only when its step comes.
- **A — Timeline, auto-assemble, edit instructions.**
  - Timeline JSON v1: a model, a JSON Schema in `packages/shared/schemas/timeline.json` and checks (rights, ranges, lanes, Short ≤ 180 s).
  - A16 builds the rough cut from scenes, narration and music.
  - A17 turns plain-language edits into fixed operations, which code checks.
  - Timeline API.
- **B — FFmpeg rendering.**
  - The compiler: Ken Burns, overlays, transitions, ducking.
  - Segments and concat, with resume after a crash (built: one segment per scene, ADR-0038).
  - 2-pass loudnorm to −14 LUFS.
  - Proxy and final renders for long-form and Shorts.
  - A RAM guard and the night window.
  - Render jobs on their state machine; `cut_ready` after the proxy.
- **C — Quality checks (A23):** ffprobe streams, duration, resolution, fps; ebur128 loudness; blackdetect, freezedetect and silencedetect, with defect fixtures; the `qc_passed` guard.
- **D — Video Studio and Render Manager pages:**
  - the timeline with a proxy player, the edit tools and the instruction box;
  - Approve the cut;
  - the render list with retry and cancel.
- **E — External editors (ADR-0021):** registry, hand-off folder, return watcher, declaration form, watermark warning; a re-import needs a new approval and re-runs QC.
- **F — Benchmarks on your PC:** update VIDEO_PRODUCTION_SPEC §11 with measured times. *Your part:* run one proxy and one final render when asked.

**Step A — built 2026-12-04.**
- **Timeline v1** (`tubeforge/content/timeline.py`):
  - Five lanes: video, overlay, narration, music, captions.
  - **Start times are always computed, never typed.** Scenes sit back to back; a transition overlaps the previous scene; narration starts 0.3 s after the transition; a scene never ends before its narration.
  - The content hash covers everything except "who made it and why", so an approval is tied to exactly what will be rendered.
- **Checks:**
  - Every file must exist and have a rights record; on a monetised channel it must also be commercial-OK (`RIGHTS_MISSING`, `RIGHTS_NOT_COMMERCIAL`).
  - Source ranges must lie inside the file.
  - No overlaps, no gaps, and no scene that cuts its narration.
  - A Short is vertical and at most 180 s.
- **A16 auto-assemble** (`tubeforge_agents/assembly.py`, job `content.assemble`, queued automatically on entering ASSEMBLY, and again with the project command `retry-assembly`):
  - **Pictures:**
    - stock and own video clips play, looping when shorter than their scene, with the caption as a lower third;
    - photos get a varied Ken Burns move;
    - text and chart pictures only drift slowly (zoom to 1.04) so their text stays sharp;
    - screen recordings stay still.
  - **Transitions:** a cut into scene 1, a quick wipe into pattern interrupts, a dissolve elsewhere; Shorts cut.
  - **Music:** the chosen bed runs under the whole video, ducked 10 dB under the narration, with fades.
  - The same inputs always give the same cut; no new version is saved when nothing changed.
- **Edits:** 10 fixed operations: pause after narration, scene length, start later in a clip, remove, move, transition, motion, gain, music level and ducking, on-screen text. They are checked and laid out again, and each edit saves a new version.
  - If the cut changed meanwhile, the edit is refused (412) instead of overwriting it.
  - An edit during the rough-cut review sends the project back to assembly, so a new approval is needed.
- **A17** (prompt v1.0, job `content.edit`): the instruction enters the prompt as untrusted data. The model only proposes operations; code checks and applies them. An impossible operation is refused and nothing is saved.
- **API:** `GET /projects/{id}/timeline`, `…/timeline/versions`, `…/timeline/versions/{n}`, `POST …/timeline/edits`, `POST …/timeline/instruction`.
- **Tests:**
  - 7 unit tests, including a property test that any pause edits keep the timeline valid and deterministic, and a check that the shared schema file is current.
  - 5 integration tests: assemble with stock clip, music and rights; refusal without rights or with a non-commercial file on a monetised channel; a missing narration; the API with versions, a stale edit, a narration-cutting edit, invalid operations and the locked state; A17 with checked edits and a refused impossible edit.
- Free-tier check: introduces no paid dependency ✔ (A17 uses the free gateway chain).

**Step B — built 2026-12-04.** (Owner: "go ahead with step B".)
- **Renderer** (`workers/tubeforge_media/render/`, ADR-0038):
  - One FFmpeg command per scene, on the frame grid. Each holds the scene's transition in (`xfade`), its picture or clip, and its on-screen text. A finished scene is kept with a marker of what it contains, so a crash, a retry or Emergency Stop resumes at the first missing scene, and an edit re-renders only the scenes it changed.
  - Pictures: cropped once with Pillow (2× when moving); Ken Burns with `zoompan`. Clips: cover the canvas, loop when short.
  - On-screen text: a lower-third band in the channel colours, faded in and out. Layout fix from step A: the text now ends 0.2 s before the next scene comes in.
  - Sound in one pass: narration at its place, music looped with fades and ducked by 10 dB exactly while someone speaks. Finals: two-pass `loudnorm` to −14 LUFS / −1 dBTP. Proxies are not normalised.
  - Joined with `-c copy` and `+faststart`. FFmpeg runs from argument lists only; filter graphs are files (path with spaces, long videos).
- **Render jobs** (`tubeforge_agents/rendering.py`, job `render.run` on the heavy queue):
  - Same cut + kind + preset never renders twice; a newer cut cancels an unfinished render of an older one.
  - **RAM guard:** too little free memory → `WAITING_RESOURCES`, try again in 5 min (Windows: `GlobalMemoryStatusEx`; Linux: `/proc/meminfo`).
  - **Night window:** a long-form final waits for Settings' night window (default 01:00–07:00, your time zone) unless you press **Start now**. Shorts and previews never wait.
  - **Emergency Stop:** nothing starts; a running render stops after the current scene (kept for a retry).
  - **Rights:** every input is checked again just before rendering; the video's rights record lists the inputs and credits and is commercial-OK only if all inputs are.
  - Fails → retried after 1 and 5 min → then you get a notification (a failed final moves the project to FAILED; Retry resumes).
- **Workflow:**
  - After every assembly and edit a **preview** (proxy, half size) is rendered. When it is ready the project moves to the **rough-cut review** and an approval of exactly that cut is requested.
  - **Approve the cut** (project command `approve-cut`) records the approval and starts the **final** render; **Ask for changes to the cut** (`request-cut-changes`) goes back to editing.
  - A final waits in the quality check until A23 (step C) checks it.
  - New render edge `QC_CHECK → SUCCEEDED` (`proxy_ok`) for previews only (technical check: streams, size, length); docs updated.
- **API:** `GET/POST /projects/{id}/renders`, `GET /renders` (`?active=true`), `POST /renders/{id}/commands/{cancel|retry|start-now}`. The file plays from `GET /assets/{id}/download`.
- **FFmpeg on your PC:** `tubeforge-admin fetch-ffmpeg` downloads FFmpeg 7.1.1 (~92 MB, checked by size and sha256) into `data\tools\ffmpeg`; `tubeforge.ps1 setup` (and so `update`) runs it, and `doctor` shows it. CI installs FFmpeg the same way on Windows and with apt on Linux.
- **Tests:**
  - 10 unit tests with real FFmpeg: presets, frame-grid segments, the ducking curve, the night window, the loudness log, the installer (keeps only the programs, no paths outside the folder); a proxy render that crashes at scene 2 and resumes, re-rendering nothing when unchanged and only the changed scene after an edit; a final within ±1 LU of −14 LUFS; the same Short rendered twice gives the same length, streams and frames; missing files and empty cuts refused.
  - 6 integration tests: preview → review → approve the cut → final (night-window wait, Start now, loudness, 1280×720 master); an edit during review needs a new preview and expires the old approval; RAM guard and Emergency Stop; a file without rights is never rendered (2 retries, then FAILED and a notification); cancel between scenes and a newer cut replacing a queued preview; Emergency Stop mid-render and a retry that resumes.
- Free-tier check: introduces no paid dependency ✔ (FFmpeg is free; the build is downloaded on your PC, not shipped).

**Step C — built 2026-12-05.** (Owner: "go ahead with step C".)

**Plan:**
1. Measure each final in one FFmpeg pass.
2. Judge it against its cut (A23).
3. Store the report.
4. Move the project on: packaging, an automatic sound fix, or a failure.

**Built:**
- **Measurements** (`workers/tubeforge_media/render/qc.py`):
  - one ffprobe call for streams, codecs, size, fps, length, and where sound and picture start and end;
  - one FFmpeg pass with `blackdetect`, `freezedetect`, `silencedetect` and `ebur128` (loudness and true peak).
- **A23 Video Quality Auditor** (`workers/tubeforge_auditors/a23_quality.py`, job `a23.quality_check`, ADR-0039):
  - **Context from the cut:** a picture without motion is an intended still, and a stretch with no narration and no music is an intended pause. Neither counts as a defect.
  - **Findings:**
    - CRITICAL (never overridable): corrupt file, no sound, wrong streams, Short over 180 s or not 9:16 / 1:1;
    - WARNING: loudness, true peak, A/V drift, black > 2 s, frozen > 3 s, silence > 3 s, wrong length, size, fps or codec;
    - INFO: caption timing waits for Phase 10.
  - **Score:** 100 − 40 per CRITICAL − 15 per WARNING, against the channel's quality threshold (default 75).
  - **Stored:** one `audit_reports` row (QUALITY, the file's SHA-256) and one `agent_runs` row with all the measurements. New ORM models `AuditReport` and `AuditOverride`.
  - **Independence:** the auditor imports nothing from the production agents and changes nothing in the video.
- **What happens next** (`render.after_qc`):
  - **passed** → project `PACKAGING` and a "final video ready" notification;
  - **only the sound wrong** (loudness, peak, A/V drift) → the final is rendered again with the sound fixed. The finished scenes are reused, and this happens at most twice per cut;
  - **anything else** → the project fails, and the notification lists what was found.
- **Guard and docs:** the `qc_passed` guard now checks true peak, black and frozen separately, A/V drift, the Shorts rules and "no critical finding". VIDEO_PRODUCTION_SPEC §8, AUDIT_AND_POLICY_SPEC §2.4 and WORKFLOW_STATE_MACHINE §3–§4 have "as built" notes, and both diagrams are updated.

**Tests:**
- 9 unit tests with real FFmpeg defect fixtures: a clean file passes, and each of these is detected:
  - black;
  - frozen;
  - silence;
  - no sound;
  - corrupt file;
  - a Short of 181 s;
  - a landscape Short.

  They also cover intended stills and pauses (allowed, and only partly covered), size, length and loudness rules, the automatic-fix decision, A/V drift, the score against the channel threshold, the log parser and the span arithmetic.
- 2 new integration tests and 1 extended:
  - a real final passes A23 with score 100, gets its report and agent run, and the project moves to packaging (a second run changes nothing);
  - a final with the wrong loudness is rendered again with the fix and then passes;
  - a corrupt final fails the project with a notification and is not re-rendered.

**Fix found by Windows CI after step B merged:**
- **Problem:** with the pinned FFmpeg 7.1.1, every render with a transition failed. Linux CI and the dev machine use FFmpeg 6.1, so this had never shown.
- **Cause:** on 7.1, `setpts` leaves the frame rate unknown, and `xfade` then refuses its inputs.
- **Fix:** each scene's chain states the frame rate again (`fps`) after `setpts`. The compiler version is bumped, so no older scene is reused.
- The filter graph file is now read with `-filter_complex_script` up to FFmpeg 7.x (proven on 7.1.1), and with `-/filter_complex` from FFmpeg 8.
- FFmpeg error messages now keep the last 10 lines, which is how the cause was found.

**Still to come:**
- ~~the owner's override of a WARNING (reason ≥ 20 characters) in the Video Studio (step D)~~ built in step D;
- caption and per-narration sync checks (Phase 10).

Free-tier check: introduces no paid dependency ✔.

**Step D — built 2026-12-05.** (Owner: "go ahead with step D".)

**Plan:**
1. Backend for the owner's choices after a failed final: accept the warnings, or go back to the cut.
2. The Video Studio page (13) on the real API.
3. The Render Manager page (19) on the real API.
4. Tests, then docs.

**Built:**
- **Accept the warnings** (`POST /renders/{id}/override`, `rendering.override_quality`):
  - owner only, a reason of 20–1000 characters, and re-authentication;
  - only for the newest final, and only when no finding is CRITICAL;
  - writes `audit_overrides` and the audit log, then the project moves to packaging.
  - The `qc_passed` guard checks the override itself: it must exist, belong to this project's quality report, have no critical finding and a long enough reason.
- **Back to the cut** (`choose-fix-path` with target `cut`, `rendering.fix_cut`):
  - new owner edge `RENDERING → ASSEMBLY` (`fix_cut`);
  - works from a failed final (the project is resumed first) and while the final renders;
  - cancels the running final and renders a preview of the cut. If that preview already exists it is reused, and the project goes straight to the cut review.
- **API:** each render now includes its quality report (findings, score, overrides, whether you can accept it and why not), the project title and the video link. New `GET /renders/{id}`. The project commands list `choose-fix-path` for `RENDERING` and for a failed final.
- **Video Studio** (`apps/web/src/pages/content/StudioPage.tsx`, `RenderCard.tsx`):
  - a hint for each state;
  - the final video and the preview with players, progress, Start now / Cancel / Render again, and the quality report;
  - per scene: transition, picture motion and on-screen text (a saved change makes a new cut and a new preview);
  - *Tell the editor what to change* (A17);
  - Approve the cut, Ask for changes, Render the final again, Back to the cut.
- **Render Manager** (`RendersPage.tsx`): every preview and final, with its project, progress, player and report; a filter for running or waiting renders.

**Tests:**
- 3 new integration tests:
  - accept warnings: a short reason → 400; no re-auth → 403; then 200 → packaging; a second override → 409;
  - back to the cut after a failed final: the preview is reused and the project is back in the cut review;
  - critical findings can never be accepted.
- 4 new web tests: Studio edits, instruction and approval; accept warnings with a reason; back to the cut; Render Manager Start now and the filter.
- Browser tests: Studio and Renders are now checked as real pages (sample cut and renders as fixtures). The visual baselines move to Thumbnails and Uploads, which are still on sample data.

**Not built yet:** the multi-track timeline view and clip inspector, and *Edit with…* (step E).

Free-tier check: introduces no paid dependency ✔.

### Step E — External editors (ADR-0021) — done 2026-12-06

**Owner:** "go ahead with step E".

**Plan:** registry and Settings section; hand-off folder and launch; return folder watcher; declaration with licence guard rails; the same A23 check on the returned file; the built-in final kept and restorable.

**Built:**
- **Registry** (migration 0024): 14 editors seeded **off**: Canva, CapCut, InShot, Filmora, DaVinci Resolve, Kdenlive, Shotcut, OpenShot, GIMP, Krita, Photopea, Adobe Express, Premiere Pro, Photoshop. Settings › External editors turns one on (password asked again), takes the `.exe` path (must exist) or an `https://` address, and adds your own (`custom:<slug>`). The guard `external_editor_enabled` now reads this registry.
- **Hand-off** (`workers/tubeforge_agents/external_edit.py`): *Edit in another app* in the Video Studio, from the cut review or from packaging. The project moves to `EXTERNAL_EDITING`; a maintenance job fills `<data>\handoff\<project>\<session>\` with the video (final or 540p preview), scenes, narration, music and a `README.txt` with the export settings, then (on Windows) opens the folder and starts the app.
- **Return:** save the export in `return\` or upload it in the page. A watcher checks every minute and tells you when a file arrives. The declaration (app, plan, library items with licences, AI content, confirm) is required. CapCut library music/sound effects/effects and Canva library music need licence proof on a monetised channel (409 `BLOCKED_LIBRARY_ITEM`); proof is kept as a `LICENCE_PROOF` asset.
- **Check:** the file becomes a FINAL render job that starts at the quality check: the same A23 rules; a changed length is information only; nothing is re-rendered automatically; free plan of an app that watermarks → `WATERMARK_LIKELY` warning. Passed → packaging, and the edit becomes the project's video (`final_render_job_id`).
- **Back:** cancel returns to where you started (new edge `EXTERNAL_EDITING → PACKAGING`, `back_to_packaging`); *Use TubeForge's own final video* switches back at any time. A retry after a failed external edit reuses the built-in final instead of rendering again.
- **Web:** `ExternalEdit.tsx` (Settings section, picker, session card with folder paths, open again, website link, phone instructions, upload, declaration form with library items and proof); Render cards show *Edited in X* and *The project's video*.

**Tests:**
- 3 new integration tests: the round trip from the cut review (registry off, re-auth, `.exe` checks, hand-off files and README, upload with an unsafe name, declaration required, the returned 540p file fails the size rule with an in-app fix and no re-render); library music blocked until proof, then passed → packaging, master switched and switched back; custom editor, watcher told once, cancel back to packaging.
- 1 new A23 unit test for external mode (length, stills, no auto-fix, watermark).
- 3 new web tests (Settings toggle and path; hand-over, upload, declaration, proof, return; cancel). Browser fixtures for the Studio's new calls.

**Differences from ADR-0021 (recorded there):** watcher every minute instead of every 5 s; watermark warning by declared plan (no image matching); the app is started without arguments; the return is upload + return instead of one multipart call; captions in the folder come with Phase 10.

Free-tier check: introduces no paid dependency ✔.

### Fix — a video no longer fails at the visuals step when the AI picture planner fails (owner report 2026-12-06)

**Owner:** "purfitwellnesshub next video not forwarded at visualization stage, it's fail the project video in this stage".

- **Cause:** at the visuals step, A13 proposes a picture style for each scene. If that AI run failed (a provider error or an unusable answer), the whole project failed. The safe text pictures that code already chooses for every scene were never used.
- **Fix** (`run_visuals`, `workers/tubeforge_agents/storyboard.py`): a failed A13 run is logged and each scene gets the safe text picture chosen in code (stock first still applies when it is on). The project moves on to the voice-over, and every picture can be changed in the Visual Studio.
- **Unchanged:** a quota wait or Emergency Stop still pauses the project.
- **To do:** confirm the cause against the message shown on the owner's PC.
- **Test:** `test_visuals_still_come_when_the_picture_planner_fails`.

Free-tier check: introduces no paid dependency ✔.

### Step F — Benchmarks (VIDEO_PRODUCTION_SPEC §11) — built 2026-12-06

**Owner:** "run step".

- **Built:** `workers/tubeforge_media/render/benchmark.py`, run as `tubeforge-admin benchmark [--minutes 2] [--short] [--skip-voice]` or `tubeforge.ps1 benchmark`.
  - It renders an offline sample cut as a preview and a final with the real renderer, times the A23 measurements, and speaks a paragraph with the first installed voice.
  - Times are scaled to a 10-minute video and saved as JSON in `<data>\benchmarks`.
  - Nothing goes to the database or the internet; the sample files are deleted afterwards.
- **First measurement (build machine, 4 threads):** preview ≈ 6 min, final ≈ 22 min, quality check ≈ 1 min for a 10-minute video. Recorded in §11.
- **Tests:** `tests/unit/test_benchmark.py` (the sample cut is valid and realistic; a small real run reports all three jobs, saves the JSON and cleans up).
- **Owner's part (open):** run `tubeforge.ps1 benchmark` once on the owner's PC; its table replaces §11's placeholders.

Free-tier check: introduces no paid dependency ✔.

## Phase 10 — Thumbnails & SEO (started 2026-12-11)

**Owner (2026-12-11):** "move forward". Phase 9's builder part is done (its owner part, the benchmark on the owner's PC, is still open), so Phase 10 starts. It is built in steps like Phases 8 and 9.

**Plan:**
- **A** — thumbnails: A18 concepts, the composer, the checks, page 16 *Thumbnail Creator*.
- **B** — SEO package and AI-disclosure assessment (A19), page 17.
- **C** — captions, page 18.
- **D** — made-for-kids and disclosure decisions (always the owner's), the packaging approval.

### Step A — Thumbnails (THUMBNAIL_SEO_SPEC §1) — built 2026-12-11

- **When:** when a final video passes its quality check (or a warning is accepted, or TubeForge's own final is chosen again), the project reaches PACKAGING and the `content.thumbnails` job (heavy queue) starts by itself.
- **A18 v1.1** (`ThumbnailDesignAgent`, temperature 0.7): 3–5 concepts from the approved promise, the hook and the scene timings. Code then cleans them (`clean_concepts`):
  - only the first 5 are used;
  - text over 6 words, fake buttons or badges ("LIVE", play buttons, "Subscribe"), forbidden promises, numbers that are not in the script or the research, and repeats are dropped;
  - a still time outside the video becomes the hook time; an owner photo becomes a brand background (owner photos come later); an unknown layout becomes *text left*.
  - If fewer than 3 remain, or A18 fails, concepts made by code from the promise fill up to 3. Emergency Stop still stops the job.
- **Composer** (`workers/tubeforge_media/thumbnail/compose.py`):
  - size: 3840×2160 (Shorts 2160×3840), JPEG quality 90; 1920×1080 when the base would be enlarged more than 2×;
  - base: the sharpest still near the chosen time of the owner's final (`frames.py`, too dark or too bright stills are skipped), else a brand background;
  - text: Source Sans Pro Black, white with a dark outline, split over 1–3 lines at the biggest size that fits; a darkening band is added until the contrast is at least 4.5 : 1;
  - layouts: text left, text right, text in the middle, picture left with text right.
- **Checks** (`checks.py`): size and aspect, file (≤ 50 MB, JPEG or PNG), contrast, letter height at phone size (168×94, at least 9 px), words (warning over 6), fake buttons, numbers, Shorts safe area. A failed check blocks choosing; a warning does not.
- **Rights:** every still and thumbnail is stored with a rights record (own render, or OWNER_CREATED for an upload, which needs the ownership box ticked).
- **API:** `GET /projects/{id}/thumbnails`, `POST …/thumbnails/generate` (a wish for the batch), `POST /projects/{id}/thumbnails` (own upload), `POST /thumbnails/{id}/edit` (same picture, new text or layout → a new variant), `POST /thumbnails/{id}/select` (`content.approve`, one chosen; it is stored on the project).
- **Database:** migration 0026 adds `thumbnails.batch` and `thumbnails.design` (the concept, layout, base and A18's honesty note).
- **Page 16 — Thumbnail Creator** (real API): the variants with their checks, a compare view at 320×180 and 168×94 on a light and a dark page, *Make 3 more* with an optional wish, *Change the text*, *Upload my thumbnail*, *Choose this thumbnail*. The Video Studio links to it at packaging. The station *Thumbnail & SEO* on the pipeline page is now built.
- **Not yet:** Urdu text is not drawn on the picture (the bundled font has no Urdu letters; a warning says so); owner photos; editing in an external app (the Phase 9 hand-off is video only).
- **Tests:** `tests/unit/test_thumbnail_checks.py` (composer and checks: every layout passes at phone size, fake buttons and numbers are caught, clean_concepts), `tests/integration/test_thumbnails.py` (job from a real FFmpeg final, fallback when A18 fails, edit, upload, select rules, API), web `content.test.tsx` (page 16).

Free-tier check: introduces no paid dependency ✔ (Pillow and FFmpeg, both already used; the font is the bundled SIL OFL font).

### Step B — SEO package and AI-disclosure assessment (THUMBNAIL_SEO_SPEC §2–§3) — built 2026-12-11

- **When:** the `content.seo` job (agents queue) is queued together with the thumbnails when the project reaches PACKAGING; the owner can ask for a new version with a wish.
- **A19 v1.0** (`YouTubeSeoAgent`, temperature 0.5): 1–5 titles, a summary and body, tags, hashtags, chapters by scene, a category hint and a made-for-kids hint. If A19 fails, a package made from the promise is used; Emergency Stop still stops the job.
- **Rules in code** (`apps/api/tubeforge/content/seo.py`): title ≤ 100 characters and no `<`/`>` (warning over 70, ALL-CAPS words), description ≤ 5000 bytes, tags ≤ 500 characters by the API rule (a tag with a space counts its quotes), hashtags ≤ 15 (warning over 3), chapters from 0:00, at least 3, each at least 10 s, ascending, before the end, long-form only; misleading phrases and numbers that are not in the video are refused.
- **Description built by code:** summary, body, chapters (mapped from scenes to the final timeline; chapters under 10 s are joined; fewer than 3 → none, with a note), sources (the supported fact-check claims), credits (rights records that need attribution), hashtags. URLs from A19 are removed.
- **Decision:** the AI-label (`containsSyntheticMedia`) advice is computed **in code** from what is in the final cut, not by A19, so a model cannot argue it away (`apps/api/tubeforge/content/disclosure.py`). Triggers: realistic AI images (unless clearly stylised and no real person), an external edit declared as realistic AI. Not triggers: the owner's own voice clone, TTS, graphics, stock, CC0, owner footage, music. It is advice only; the owner confirms in step D.
- **API:** `GET /projects/{id}/seo`, `POST …/seo/generate`, `PUT /projects/{id}/seo` (new version; stale version → 409; rule errors → 422 `SEO_RULES` per field).
- **Database:** migration 0027 adds `seo_packages.created_by_type`, `created_by_id`, `notes`.
- **Page 17 — YouTube SEO Studio** (real API): titles with counters, description with a byte counter, tags, hashtags, chapters, save as a new version, the hints and the disclosure card. Links from the Studio and the Thumbnail Creator.
- **Not yet:** the made-for-kids decision, the disclosure confirmation and the packaging approval (step D); captions (step C); localisations.
- **Tests:** `tests/unit/test_seo_rules.py` (limits incl. Urdu bytes and "Foo Baz" = 9, chapters, description, 15 disclosure fixtures), `tests/integration/test_seo.py` (job with A19, fallback, owner edit and 422/409, API), web `content.test.tsx` (page 17).

Free-tier check: introduces no paid dependency ✔ (A19 runs through the gateway on the owner's free local or free-tier models; no new packages).

### Step C — Captions (A20, VIDEO_PRODUCTION_SPEC §4 and §8, FRONTEND_SPECIFICATION §18) — built 2026-12-11

- **When:** the `content.captions` job (heavy queue, it uses FFmpeg) is queued together with the thumbnails and the SEO package when the project reaches PACKAGING; the owner can make them again.
- **A20 is deterministic:** the text is each scene's narration exactly as written and spoken, so captions never say something the video does not; no AI model is called.
- **Splitting** (`apps/api/tubeforge/content/captions.py`): at most 2 lines of 42 characters per caption, breaking after a sentence (also the Urdu ۔ and ؟), then a comma, then between words; two lines are balanced; a tiny caption is joined to the next.
- **Timing:** FFmpeg `silencedetect` finds where the voice speaks in each narration file (`workers/tubeforge_media/speech.py`); the speech is mapped onto the final video's cut (the clip's start and trim) and each caption gets the share of speech time that its letters have, so pauses in the voice are pauses between captions. Very short captions get a little more time, never over the next one.
- **Checks:** errors refuse a save (empty, end before start, overlap, past the end, `<`/`>`); warnings are shown (long lines, more than 2 lines, under 0.7 s, over 7 s, more than 20 characters per second).
- **Sync check:** the first caption of each narration clip must start within 200 ms of the voice; a caption shown only in silence, or a spoken scene without captions, fails. The speech spans are stored with the track, so the owner's edits are re-checked without FFmpeg.
- **Decision:** no word-level speech recognition (Whisper and similar would add a large download); the voice's own pauses meet the 200 ms rule per clip. Recorded in VIDEO_PRODUCTION_SPEC §8.
- **Stored** as an SRT file (`CAPTION` asset, rights record: SYSTEM_GENERATED from the owner's script, or OWNER_CREATED after an edit) in `caption_tracks`, one row per language; every new file adds a version and keeps the earlier file ids. Urdu must be read by the owner (*I have read them*).
- **API:** `GET /projects/{id}/captions`, `POST …/captions/generate`, `PUT /captions/{id}` (new version, marks it read; rule errors → 422 `CAPTION_RULES` per caption), `POST /captions/{id}/review`, `GET /captions/{id}/file?format=srt|vtt`.
- **Database:** migration 0028 adds `caption_tracks.version`, `render_job_id`, `notes`, `updated_at`.
- **Page 18 — Caption & Subtitle Manager** (real API): the sync badge and the captions that are off the voice, the cue list editor (times as m:ss.mmm, RTL for Urdu), save, *I have read them*, SRT/VTT downloads. Linked from the SEO page. All project pages are now on the real API.
- **Not yet:** burning captions into a Short's picture (needs a new render of the final; with step D or Phase 11), translations, uploading them (Phase 12).
- **Tests:** `tests/unit/test_captions.py` (splitting, timing on speech, checks, sync pass/offset/silence/missing, SRT/VTT round trip with Urdu, the silencedetect log), `tests/integration/test_captions_flow.py` (real FFmpeg on narration files with pauses: captions start with the voice and pass; queued at PACKAGING; owner edit, 422, late caption fails the sync, 409, review, downloads), web `content.test.tsx` (page 18). The visual snapshot of the last mocked project page now shows the Policy Center.

Free-tier check: introduces no paid dependency ✔ (FFmpeg, already used; no model, no new packages).

### Step D — The owner's decisions and the packaging checklist (THUMBNAIL_SEO_SPEC §2–§3, WORKFLOW_STATE_MACHINE §5) — built 2026-12-11

- **Made for kids:** the owner's explicit yes or no on the SEO page, stored on the newest SEO version (`seo_packages.made_for_kids`, who and when; the package hash is recomputed). There is no default: the radios start empty and the API refuses a request without a value. A19's hint is only shown.
- **AI label (`containsSyntheticMedia`):** the owner confirms or changes TubeForge's advice, always with a reason (at least 10 characters; at least 20 to choose *no label* against *label recommended*, and the Policy Auditor checks it again in Phase 11). Stored on the newest assessment (`owner_confirmed_value`, `owner_reason` new in migration 0029). A new SEO run keeps the confirmation when the advice and its reasons are unchanged.
- **Checklist** (`workers/tubeforge_agents/packaging.py`): 3 thumbnails that passed, one chosen, a title ≤ 100 characters, valid chapters, captions in time with the voice (on the current final video, and read by the owner for Urdu), the made-for-kids decision, the AI-label decision with a reason. Each open item links to the page that fixes it.
- **Send to the final checks:** `package_ready` (PACKAGING → QC_AUDIT, actor ORCH on the owner's request) with the checklist facts as the guard payload; the guard `package_complete` now also needs a chosen thumbnail and the made-for-kids decision. **Open it again:** new edge QC_AUDIT → PACKAGING (`reopen_packaging`, OWNER) while the final checks have not run; they come with Phase 11.
- **API:** `POST /projects/{id}/seo/made-for-kids`, `GET /projects/{id}/disclosure`, `POST /projects/{id}/disclosure/confirm` (`publish.decide`); `GET /projects/{id}/packaging`, `POST …/packaging/submit`, `POST …/packaging/reopen` (`content.approve`). Refusals → 409 `NOT_ALLOWED` with the reason. All audited.
- **Page 17** (real API): the made-for-kids card, the AI-label decision with a reason inside the disclosure card, and the packaging checklist with *Send to the final checks* / *Open it again*. The Studio's hint points to it.
- **Tests:** `tests/integration/test_packaging.py` (decisions, reason rules, carry-forward, stale/unread captions, submit → QC_AUDIT, reopen, the API with 400/409), `tests/integration/test_orchestrator.py` (guard payload), web `content.test.tsx` (no default, short reason refused, send and reopen).

Free-tier check: introduces no paid dependency ✔ (no new packages or services).

## Phase 10 report — 2026-12-11 (TESTING_AND_QA §7)

1. **Modules implemented**
   - **A — thumbnails:** A18 concepts, the composer and the checks (size, contrast ≥ 4.5 : 1, phone size, words, no fake buttons or numbers not in the script); Thumbnail Creator: compare small on light and dark, change the text, upload your own, choose one.
   - **B — title, description, tags, chapters:** A19 with the rules in code (100 characters, 5000 bytes incl. Urdu, 500-character tag rule, chapters); sources, credits and chapters added by code; the AI-label advice worked out in code from what is in the final video; YouTube SEO Studio with versions.
   - **C — captions:** A20 from your narration, timed on your voice with FFmpeg, the 200 ms sync check; Caption & Subtitle Manager with SRT/VTT.
   - **D — your decisions:** made for kids (no default), the AI label with a reason, the packaging checklist, *Send to the final checks* and *Open it again*.
2. **Files created/modified (main):** `apps/api/tubeforge/content/{seo,disclosure,captions}.py`, `api/v1/{thumbnails,seo,captions,packaging}.py`, orchestrator guard and edge; `workers/tubeforge_agents/{thumbnails,seo,captions,packaging}.py`, `workers/tubeforge_media/{thumbnail/*,speech.py}`; web `pages/content/{ThumbnailsPage,SeoPage,CaptionsPage,PackagingCards}.tsx`, mocks and e2e fixtures; docs listed in steps A–D.
3. **Database changes (all with downgrades):** 0026 thumbnails · 0027 SEO versions · 0028 caption tracks · 0029 the AI-label reason.
4. **APIs implemented:** thumbnails 5, SEO 3, captions 5, decisions and packaging 6 (see BACKEND_SPECIFICATION §4.10–§4.11 as built).
5. **Agents:** A18 Thumbnail Designer and A19 YouTube SEO through the Gateway (free providers, then local; code fallbacks when a model fails); A20 Captions is code only. No agent decides made for kids, the AI label, or sends the package.
6. **Tests executed (Linux, this session):** Python full suite (unit + integration with real FFmpeg) · Vitest 118 · eslint, prettier, tsc, ruff, mypy --strict, traceability green · Playwright desktop and mobile passed for step C; the visual screenshots come from CI.
7. **Free-tier services used:** none new. FFmpeg and the local models already in use.
8. **Resource consumption:** thumbnails and captions run on the heavy queue (FFmpeg, a few seconds per video); A18 and A19 one model call each. YouTube quota: 0 (nothing uploaded in this phase).
9. **Known limitations:** Urdu text is not drawn on thumbnails yet (the font has no Urdu letters; a warning says so); captions are not burned into Shorts yet; no caption translations; the final checks after *Send* are Phase 11, so for now the package waits there and can be opened again.
10. **Remaining tasks:** yours: the demo below, then reply "approved"; still open from Phase 9: `tubeforge.ps1 benchmark`. Next phase: 11 (copyright, policy and quality auditing).
11. **Demo script (on your PC):** open a project in packaging › Thumbnail Creator: compare at phone size and choose one › YouTube SEO Studio: choose a title and watch the byte counter, then **Made for kids?** (choose yes or no and save) and **Your decision on the AI label** (choose, write why, Confirm) › Caption Manager: check the badge says in time, and mark them read › back on the SEO page, the **Packaging checklist** shows every item done › **Send to the final checks**, then **Open it again**.


## Phase 11 — Copyright, policy & quality auditing (started 2026-12-11)

Plan (IMPLEMENTATION_ROADMAP Phase 11, AUDIT_AND_POLICY_SPEC):
- **A** — the pre-upload audit runner, A21 Copyright, the thumbnail audit, A23's quality report; BLOCKED and back to packaging.
- **B** — A22 content and policy audits (rules in code + the classifier through the Gateway), the originality score, publishing caps; READY_FOR_APPROVAL.
- **C** — the override flow (reason ≥ 20, re-authentication, the never-overridable list) and the Copyright & Policy Center on the real API.
- **D** — auditor independence: import-lint both ways and the `tf_auditor` database role.
- **E** — A30 security posture and A31 system audits (continuous).
- **F** — the Approval Center (upload package view, hash-bound approval) and the "a blocked video cannot be uploaded" tests.

### Step A — Pre-upload audits: copyright, thumbnail, quality (AUDIT_AND_POLICY_SPEC §1, §2.2, §2.4, §2.5, §4) — built 2026-12-11

- **When:** *Send to the final checks* (PACKAGING → QC_AUDIT) queues `audit.preupload` (agents queue) by job name; production code never imports the auditors.
- **A21 Copyright** (`workers/tubeforge_auditors/a21_copyright.py`, deterministic): every file in the final cut (video, narration and music clips of the timeline the final came from), the final file itself and the chosen thumbnail, against its rights record and the channel: RIGHTS_MISSING, LICENCE_NONCOMMERCIAL, EDITORIAL_ONLY, ATTRIBUTION_MISSING (the credit must be in the description), PAID_PROOF_MISSING (warning), BLOCKED_LIBRARY_ITEM, VOICE_CONSENT_MISSING, TTS_VOICE_LICENCE, MUSIC_UNKNOWN, THIRD_PARTY_VIDEO. Each finding names the file, the responsible agent and the fix.
- **Thumbnail audit** (`thumbnail_audit.py`): the chosen thumbnail's checks judged again — none chosen or wrong file/size → CRITICAL, fake buttons or numbers not in the video → CRITICAL (misleading), readability → WARNING; channel threshold (default 70).
- **Quality:** the A23 report of the current final file (Phase 9), with the owner's override if there was one.
- **Reports** (`report.py`): score 100 − 40 per CRITICAL − 15 per WARNING; FAILED on a CRITICAL or a score under the threshold; the subject is a SHA-256 of what was looked at, so any change re-audits. One `agent_runs` and one `audit_reports` row each.
- **Decision:** any FAILED audit not accepted by the owner blocks (the guard `critical_audit_failure` now counts a score failure too, as §2 says "all must be PASSED/WARNING or overridden"); `audits_pass_thresholds` accepts WARNING and overridden reports. The owner is told (`audit.failed`). (Step B added the content and policy audits; a clean package now goes to READY_FOR_APPROVAL.)
- **Back to fix:** *Back to packaging to fix it* runs `fix_packaging` (BLOCKED → PACKAGING); the decisions can be changed while blocked.
- **API:** `GET /projects/{id}/packaging` adds `audits[{kind, result, score, critical, overridden, findings[{code, severity, message, remediation, overridable}]}]`; `POST …/packaging/reopen` also works when blocked.
- **Page 17:** the checklist card shows *Final checks*, one row per check with its findings, fixes and "must be fixed" for never-overridable ones.
- **Tests:** `tests/unit/test_audit_report.py` (scoring, never-overridable list, both guards), `tests/integration/test_preupload_audits.py` (clean package, non-commercial music + missing credit → BLOCKED and back, clone without consent + misleading thumbnail + no quality check, wrong state, the API), web `content.test.tsx`.

Free-tier check: introduces no paid dependency ✔ (no model, no new packages).

### Step B — Content and policy audits, originality, caps (AUDIT_AND_POLICY_SPEC §2.1, §2.3) — built 2026-12-12

- **Measures** (`workers/tubeforge_auditors/measures.py`, read-only): value-add score, the voice heard (owner recording, clone, TTS, none, by narration seconds), stock share of the picture's runtime, template reuse (share of scenes repeating a template already used earlier in the same video), similarity of the locked script to the channel's last 20 locked scripts (`tubeforge.content.similarity`: model2vec when installed, else trigrams).
- **Originality score** = 30 × value-add + 20 × voice (1.0 / 0.8 / 0.4 / 0) + 20 × (1 − similarity) + 15 × (1 − template reuse) + 15 × (1 − stock above 60 %, scaled). Stored on the project with the risk band (`originality_score`, `inauthentic_risk` LOW / MEDIUM / HIGH).
- **A22 classifier** (`classifier.py`, prompt `prompts/A22_POLICY_AUDITOR/v1.1.md`, task `classify`): one review per run through the Gateway, with the agent's configuration, daily limit, Emergency Stop and kill switches; the script, title, description, thumbnail text and promise are sent as untrusted data; the auditors keep their own small runner (no shared code with production agents). If it cannot run → CLASSIFIER_UNAVAILABLE (CRITICAL, cannot be accepted): a video never passes without the review; sending again retries.
- **Content audit** (`a22_content.py`): FACT_CONTRADICTED, FACT_UNSUPPORTED_HIGH (> 20 %), VALUE_ADD_MISSING (critical in semi/fully automatic mode), CATALOGUE_REPETITION (> 0.85 warning, > 0.92 critical), ORIGINALITY_LOW (critical, can be accepted with a reason in step C), VIEWER_VALUE_LOW (AI, warning).
- **Policy audit** (`a22_policy.py`): MADE_FOR_KIDS_UNSET, DISCLOSURE_MISSING, MISLEADING_METADATA (SEO errors), PROMISE_NOT_DELIVERED and OPEN_LOOP_UNCLOSED (the craft checks on the locked script), INAUTHENTIC_TEMPLATE (template reuse > 70 %, no narration, or a repeat of a recent script with no owner input; critical in semi/fully automatic mode or when the channel blocks it), REUSED_CONTENT (stock above the channel's share, no owner voice), CAP_EXCEEDED (rolling 24 h / 7 days, failed and rejected uploads do not count; defaults 1 long a day, 7 a week, 2 Shorts a day), and the classifier's findings weighed by the rules (IMPERSONATION always critical; fake suspense, advertiser risk, other, at most warning).
- **Never overridable, added:** MADE_FOR_KIDS_UNSET, CAP_EXCEEDED, CLASSIFIER_UNAVAILABLE — they are fixes, not judgement calls.
- **Runner:** writes all five reports; all pass → `audits_passed` (QC_AUDIT → READY_FOR_APPROVAL) with `originality_score` and `caps_ok`, which the guard checks again.
- **Packaging:** notes for the final checks and for READY_FOR_APPROVAL; *Open it again* also from READY_FOR_APPROVAL (`request_changes`); `GET …/packaging` adds `originality_score` and `min_originality_score`; page 17 shows the originality line.
- **Tests:** `tests/integration/test_preupload_audits.py` (clean → ready; F3 fixtures: slideshow with no narration, templated script repeating the catalogue in semi-automatic mode, stock montage; AI findings weighed; no AI review blocks; missing decisions + cap used; late promise, open loop, contradicted claim; the API), unit tests for the formula, the risk band and the AI weighing; web `content.test.tsx`.

Free-tier check: introduces no paid dependency ✔ (the classifier uses the existing free provider chain, ending in local Ollama).

### Step C — Override flow and the Copyright & Policy Center (AUDIT_AND_POLICY_SPEC §4, page 29) — built 2026-12-12

- **One rule set** (`apps/api/tubeforge/content/overrides.py`, shared by the API and the auditors): a check can be accepted only by the owner, with a reason of at least 20 characters and recent re-authentication, when the project is BLOCKED, the report is the newest of its kind, FAILED, has no never-overridable finding and is not a COPYRIGHT or QUALITY report with a CRITICAL finding.
- **Accepting** writes `audit_overrides` and the audit-log entry `audit.overridden`; when nothing failed is left, BLOCKED → READY_FOR_APPROVAL (`override`). The guard `audits_pass_thresholds` accepts a low originality score only when the CONTENT check was accepted.
- **Carried forward:** when the owner opens the package again and sends it, an acceptance still counts for a new report with the same subject whose problems are all among the accepted ones; anything new needs a new decision.
- **API:** `GET /audits` (filters, cursor, summary tiles), `GET /audit-reports/{id}`, `GET /projects/{id}/audits` (latest + history), `POST /audit-reports/{id}/override` (`audit.override`, idempotent). `GET …/packaging` audits now carry `id`, `can_override`, `why_not_override`, the evidence and the responsible agent. No separate re-run endpoint: *Send to the final checks* re-runs them.
- **Page 29** (`/policy`) is real: tiles, filters, table, details with evidence and fix, the reason box (password prompt from the client), policy links. Page 17's final checks link failed checks that can be accepted to it (*Accept with a reason*).
- **Tests:** `tests/integration/test_audit_overrides.py` (low originality: short reason, no re-auth, idempotency, twice → 409, audit log; must-fix and passed reports refused; two failed checks → two decisions, the list, paging, carried forward after a resend; EDITOR 403), unit tests for the guard and the never-acceptable cases, web `content.test.tsx`, e2e fixtures (routes × states; the policy visual snapshot is retired as the page is real).

Free-tier check: introduces no paid dependency ✔.

**Fix (owner report 2026-12-13):** `tubeforge.ps1 update` stopped TubeForge before downloading, so a moment without internet ("Could not resolve host: github.com") left it off. It now downloads first (3 tries, 10 s apart) and stops TubeForge only once the new version is on the PC; if the download fails nothing is changed and TubeForge keeps running. Test: `tests/unit/test_windows_script.py`.

### Step D — Auditor independence (AUDIT_AND_POLICY_SPEC §5.1–5.2) — built 2026-12-13

- **Database role `tf_auditor`** (migration 0030): no login, granted to the app's login role; SELECT and INSERT on `audit_reports` only. The trigger `audit_reports_auditor_only` refuses every insert not made as `tf_auditor` (superusers too, so it holds in CI and dev). The migration creates the role where it can (superuser: CI, the Linux dev container) and otherwise stops with "run tubeforge.ps1 setup".
- **Auditors write through one function:** `tubeforge_auditors.role.save_report` flushes the rest of the transaction as the app role, inserts the report under `SET LOCAL ROLE tf_auditor`, and resets the role. A21/A22/thumbnail reports (`report.py`) and A23 quality reports (`a23_quality.py`) use it.
- **Import-lint both ways** (`tests/unit/test_auditor_independence.py`, AST, string module names included): agents and media never import the auditors; the auditors never import the agents; the API never imports the auditors; only `tubeforge_workers/maintenance.py` starts them by job name; only `role.py` names `tf_auditor`; every report is saved through it.
- **Windows:** `setup` creates `tf_auditor` and grants it with the superuser on a new install; on an existing install `Initialize-AuditorRole` checks membership (a query that cannot fail) and asks for the "postgres" password once if it is missing. CI's Windows job creates it the same way.
- **Tests:** the role refuses the app's own inserts (ORM and SQL), `save_report` works and puts the role back, pending rows still go in as the app role, the role's grants are exactly SELECT + INSERT on `audit_reports`; checked by hand that a non-superuser login without the role gets the "run setup" message and that a granted one migrates up and down.
- **Not built:** `tf_readonly` (nothing needs it yet).
- **Fix (owner report 2026-12-13, ADR-0040):** the update asked for the "postgres" password, it was not accepted, and setup stopped before the migrations, leaving TubeForge off. Now the role is preferred, not required: migration 0030 carries on without it; `tf_auditor_ready()` tells whether it is usable; without it the auditors mark their insert with `tubeforge.writer = auditor`, which the trigger accepts only then; `Initialize-AuditorRole` runs after the migrations and never stops setup (Enter skips, a wrong password warns). Tests: the marker path, the marker ignored while the role is ready, the Windows script checks; checked by hand with a login that is not a member (migrates, not ready, ready after the grant, downgrades).

Free-tier check: introduces no paid dependency ✔.

### Step E — Security (A30) and system (A31) auditors (AUDIT_AND_POLICY_SPEC §3) — built 2026-12-13

- **A30 security posture** (`a30_security.py`, job `a30.posture`, daily 02:10 UTC = 07:10 PKT): two-step sign-in, sign-in trouble, master key, YouTube connections, paid providers, allowlist refusals, backups and restore test (INFO until Phase 15 adds the backup command), CI scans, Windows 10 ESU. Not OK → one `SECURITY_POSTURE` event and one notification a day.
- **A31 system audit** (`a31_system.py`, job `a31.system_scan`, hourly at :20): guard refusals, failure > 20 % and repair > 30 % (≥ 5 runs in 24 h), spikes > 3× the 7-day median, stuck jobs (> 2× the usual time, at least 10 min), the audit-log chain. One `SYSTEM_ANOMALY` event and one notification per anomaly per 24 h. The auditors' own runs are left out.
- **API:** `GET /security/posture` (latest of each from `agent_runs`), `POST /security/posture/run` (queues both by job name; the API still never imports the auditors).
- **Page 30:** *Security posture* card with both reports and *Run checks now*.
- **Tests:** `tests/unit/test_security_auditor_checks.py` (keyring, backups, Windows, worst status), `tests/integration/test_system_auditors.py` (posture thresholds and once-a-day notice; A31 quiet when healthy, failure and repair rates, spike, stuck job, violations once a day, broken chain; the API and no double queueing), web `App.test.tsx`.

Free-tier check: introduces no paid dependency ✔.

### Step F — Approval Center and the blocked-upload test — built 2026-12-13

- **Upload package** (`tubeforge/content/upload_package.py`): the hash of exactly what YouTube would get (final file, SEO package with the chosen title and description, the chosen thumbnail file, made for kids, AI label); `audits_problem` (all five final checks present, passed or accepted); `release_problem` (approved, checks clear, package unchanged) — the one re-check used by the decision, the preflight and the upload runner.
- **Orchestrator:** entering READY_FOR_APPROVAL opens the UPLOAD_PACKAGE request (its notification links to `/approvals`); PACKAGING, BLOCKED or CANCELLED expire an open one.
- **API** (`api/v1/approvals.py`): `GET /approvals`, `GET /approvals/{id}`, `POST /approvals/{id}/decision` (re-auth to approve, explicit choices that must match the package, stale → 422 and a new request, comment for changes/reject, idempotent).
- **Upload path hardened:** preflight I-4 now judges real uploads (it refused all of them until now) and refuses a "test" upload of a real project; the upload runner re-checks before any byte and fails only the job.
- **Page 22** Owner Approval Center on the real API (queue, package review, decision bar). The visual snapshot of the mocked page is retired.
- **Tests:** `tests/integration/test_approvals.py` — approve exactly the passed package (re-auth, choices, schedule rule, idempotency, NOT_PENDING), stale package, request changes and expiry on reopen, EDITOR 403, **a blocked video cannot be uploaded through any path** (Approval Center, state machine, forged approval, fake test upload, forced state, queued job), an approved video refused after a change or a newly failed check; web `content.test.tsx`; e2e fixtures.

Free-tier check: introduces no paid dependency ✔.

## Phase 11 report — 2026-12-13 (TESTING_AND_QA §7)

1. **Modules implemented**
   - **A — copyright, thumbnail and quality checks:** A21 (every file of the final, licences, credits, voice consent), the thumbnail audit, A23's report reused; the pre-upload runner that blocks or passes the video.
   - **B — content and policy:** A22 content (claims, your own input, similarity, originality score) and policy (templated or reused content, promise and open loop, made for kids, AI label, misleading text, caps, one AI review through the Gateway).
   - **C — overrides:** accept a failed check with a reason and your password; what must be fixed can never be accepted; Copyright & Policy Center.
   - **D — auditor independence:** the `tf_auditor` role (optional, ADR-0040) and the import-lint both ways.
   - **E — A30 security posture (daily) and A31 system audit (hourly).**
   - **F — Approval Center and the blocked-upload test.**
2. **Files created/modified (main):** `workers/tubeforge_auditors/*` (a21, a22, a23 reuse, thumbnail_audit, classifier, measures, preupload, role, a30, a31), `apps/api/tubeforge/content/{overrides,upload_package}.py`, `api/v1/{audits,approvals,security}.py`, `youtube/{client,uploads}.py`, orchestrator hooks; web `pages/{PolicyPage,ApprovalsPage,SecurityPage}.tsx`, `pages/security/PostureCard.tsx`; `infra/windows/tubeforge.ps1` (auditor role, download before stopping); docs in steps A–F.
3. **Database changes (with downgrades):** 0030 auditor role and the insert trigger on `audit_reports`.
4. **APIs implemented:** audits 4, approvals 3, security posture 2 (BACKEND_SPECIFICATION §4.12, §4.18 as built).
5. **Agents:** A21, A22, A23 (reused), A30, A31 — all auditors; only A22's review calls a model (Gateway, free providers then local). No auditor changes what it audits; none can publish.
6. **Tests executed (Linux, this session):** Python full suite (unit + integration) · Vitest · eslint, prettier, tsc, ruff, mypy --strict, traceability, pre-commit green; Playwright runs in CI.
7. **Free-tier services used:** none new (the existing free AI providers and the local model for A22's review).
8. **Resource consumption:** the final checks take a few seconds per video plus one model call; A30 once a day and A31 once an hour are a few database queries each. YouTube quota: 0 (nothing uploaded).
9. **Known limitations:** approving does not upload yet (Phase 12); no diff since the last approval on page 22; backups are reported as "comes in Phase 15"; Sessions tab and CSV export on page 30 not built.
10. **Remaining tasks:** yours: the demo below, then reply "approved"; still open from Phase 9: `tubeforge.ps1 benchmark`. Next phase: 12 (upload and scheduling).
11. **Demo script (on your PC):** send a test project's package to the final checks › if the music is not cleared it is **blocked** (Copyright & Policy Center shows why; *Back to packaging to fix it*) › fix it and send again › when all five pass, open **Approval Center**: watch the video, check the title and thumbnail, choose Private, made for kids and the AI label, **Approve** (type your password) › try a project whose thumbnail promises something the intro does not say: PROMISE_NOT_DELIVERED › accept a warning with a reason in the Copyright & Policy Center › Audit & Security Center: **Security posture** › *Run checks now*.

| Resource | Used |
|---|---|
| Paid services | None |
| Free-tier APIs | None called yet (research used public web pages only) |
| Idle RAM (Phase 1, Linux) | ≈ 550 MB total (API + 2 workers + PostgreSQL) |
| YouTube API quota | 0 units |

## Review of Phases 1–11 and gap G7 — 2026-12-13

**Owner request:** check all 11 phases before Phase 12; long scenes show one picture (a 6.5-minute video had 16 pictures), captions are not on the video, the cuts should flow like one natural shot.

**Review:** each acceptance item of Phases 1–10 in IMPLEMENTATION_ROADMAP maps to a passing test or a finished owner step (ticked there; the Windows idle-RAM reading comes with the Phase 9 benchmark; Groq stays off because it asked for payment). Phase 11 is built and waits for "approved". Found on the way: a finished video in PACKAGING had no way back to the cut — added `reopen_cut`.

**Plan / built (ADR-0041):**
1. Timeline v1 `VideoClip.shots` (a picture or clip shown from `at_s`), trims, file lists and rights checks cover shots.
2. Renderer: shots joined by a 0.35 s dissolve; captions drawn bottom-centre (Shorts higher); lower thirds to the top while captions are on; compiler version 3.
3. A16: a picture about every 5 s (Shorts 2.2 s), changes at sentence starts, moves never repeat between neighbours; captions on by default except right-to-left languages.
4. Stock: extra pictures searched with that part of the narration, one use per video, each with its rights record; new framings of the scene's photo when no stock source is on.
5. A21 and the stock-share measure count every shot.
6. Job `content.shots` + `POST /projects/{id}/timeline/shots`; project command `reopen-cut`; Video Studio: pictures per scene, *More pictures for long scenes*, *Show captions on the video*, *Back to the cut* in packaging.

**Tests:** `test_render_compiler` (shots shown in turn, Shorts, captions low on the picture), `test_timeline_model` (shot times, trims), `test_timeline` (long scenes get shots, rights needed, Urdu captions off the picture, existing cut + back from packaging), `test_stock_first` (extra stock pictures per sentence), `test_audit_report` (stock share per shot), web `content.test.tsx`.

Free-tier check: introduces no paid dependency ✔.

## Phase 12 — Upload & scheduling (started 2026-12-13, after the owner's "approved" of Phases 10 and 11)

**Plan (IMPLEMENTATION_ROADMAP Phase 12, ADR-0042):**
- **A — upload jobs from the approval:** approval → preflight I-1…I-12 → Upload Job → `yt.upload`; refusal leaves the project APPROVED, *Upload now* (`start-upload`) tries again; body only from the approved package (`youtube/metadata.py`); duplicate guard G4 (uploads playlist, title ± 2 h ± 1 s) or a new session.
- **B — after the upload:** one `yt.after_upload` job: thumbnail (Shorts after processing), captions (≤ 20 MiB, force-ssl or WAITING_CONSENT), the chosen playlist, processing poll (30 s → 10 min, ≤ 6 h); *Try the steps again*.
- **C — scheduling and tracking:** private + `publishAt` ≥ now + 15 min only; *Move* in the Publishing Scheduler (`videos.update`, password again); publication check every 3 h → PUBLISHED.
- **D — Private-only switch, mode guards, FULLY-AUTO rules:** already built in Phase 4 (3 private test uploads before Private-only can go off, `MIN_TEST_UPLOADS_FOR_PUBLIC`; rules acceptance by hash; tests in `test_channels_and_upload`, `test_orchestrator`). Re-checked, nothing to add.
- **E — compliance-audit package:** optional, only for a quota extension; not needed in v1 (one video a day fits the free quota). Not built.

## Phase 12 report — 2026-12-13 (TESTING_AND_QA §7)

1. **Modules implemented:** A–C above; D re-checked; E not needed.
2. **Files created/modified (main):** `apps/api/tubeforge/youtube/{metadata,uploads,publishing}.py`, `orchestrator/{engine,machines,reconciler}.py`, `api/v1/{uploads,channels,approvals,projects}.py`, `workers/tubeforge_workers/{maintenance,tasks}.py`; web `pages/content/PublishingPages.tsx` (Upload Manager, Publishing Scheduler), Approval Center playlist choice, Studio *Upload now*; mocks, tests, docs (YOUTUBE_API_INTEGRATION Y5/Y6 and §6, WORKFLOW_STATE_MACHINE, BACKEND §4.13, FRONTEND §20–§22, THUMBNAIL_SEO_SPEC), ADR-0042.
3. **Database changes (with downgrades):** 0031 adds the `playlists.list` cost (1 unit, Google's quota calculator) to the quota method costs.
4. **APIs implemented:** `POST /uploads/{id}/retry-steps`, `GET /schedule`, `POST /uploads/{id}/reschedule`, `GET /channels/{id}/playlists`, project command `start-upload`; `UploadJobOut` gains the steps.
5. **Agents:** none new. No agent can start, change or publish an upload: the owner's approval starts it, and every call goes through SafeYouTubeClient.
6. **Tests executed (Linux, this session):** Python full suite (unit + integration, incl. `test_publishing`: approve → upload → thumbnail/captions/playlist → scheduled → moved → published; kill switch and Private-only hold it; crash mid-transfer resumes and an expired session adopts the video already there; no copy → starts over; captions wait for permission; rejected processing fails the project; `test_youtube_metadata`: implicit privacy impossible) · Vitest · eslint, prettier, tsc, ruff, mypy --strict, traceability, pre-commit; Playwright in CI (visual baseline moved from Uploads to Growth, which is still on preview data).
7. **Free-tier services used:** the YouTube Data API within the default 10,000 units a day.
8. **Resource consumption:** per video about 1,600 (upload) + 50 (thumbnail) + 400 per caption track + 50 (playlist) + a few 1-unit polls; the 3-hourly publication check is 1 unit per 50 videos. The upload streams the file in 8 MiB pieces (no full copy in memory).
9. **Known limitations:** the real upload is proved only by your demo (the one real-upload acceptance item); no Cancel during the transfer (Emergency Stop and the kill switches stop it at the next checkpoint); the Scheduler is a list (no week/month view or caps indicator yet); the quota strip stays on Channels.
10. **Remaining tasks:** yours: the demo below, then reply "approved"; still open from Phase 9: `tubeforge.ps1 benchmark`. Next phase: 13 (analytics).
11. **Demo script (on your PC, test channel only):** finish a test-channel video through the final checks › **Approval Center**: Private, *Publish at* tomorrow 18:00, made for kids, AI label, a playlist if you have one › **Approve** (password) › **Upload Manager**: watch the progress, then the thumbnail / captions / playlist badges (if Captions says *needs your permission*: Channels › renew the connection › *Try the steps again*) › **Open in YouTube Studio**: the video is Private and scheduled › **Publishing Scheduler**: *Move* it 30 minutes later and see the time change in YouTube Studio › after three private test uploads, Channels › Private-only off (only when you want public videos).

Free-tier check: introduces no paid dependency ✔.

## Owner rule — pipeline order, no step missing — 2026-12-14

**Owner request:** "TubeForge ignored the thumbnail module; a video is at Render without thumbnails. Bind TubeForge to the pipeline, no stage skip, every step followed."

**Found:** the order is right and enforced: thumbnails are made at **Thumbnail & SEO**, the station right after Render, because they are drawn from frames of the finished video; a video cannot reach the final checks without three passing thumbnails and a chosen one. A video at Render has no thumbnails *yet* — they are the next station. Two real gaps: (1) the Pipeline page still showed every station after Voice-over as "arrives in Phase N", so the edit, render, thumbnail, checks, approval and upload work was invisible there; (2) if a thumbnails, title or captions job was lost (worker crash, restart), nothing queued it again and the video would wait at packaging with a step missing.

**Built:** every station up to Upload is shown as built with the jobs that do its work (Render: render + quality check; Thumbnail & SEO: thumbnails, title & description, captions; Upload follows the Upload Job); the reconciler queues a packaging step that never ran or was lost (a stopped one stays for you, with its reason); a test proves no move of a video skips a station.

**Tests:** `tests/unit/test_pipeline_order.py`, `test_orchestrator` (packaging step queued once, a stopped one left), `test_pipeline`, web `content.test.tsx` (Pipeline).

Free-tier check: introduces no paid dependency ✔.

## Owner request — calm, natural "luxury" look — 2026-12-14 (ADR-0043)

**Owner request:** cuts, transitions, motion, animation, funny emojis and captions added naturally, a luxury natural style. Choices: *emojis at key moments only*, *word highlight* captions.

**Built:** captions without the dark box, soft shadow, each spoken word lit in the brand accent (gold when the accent is dark); an emoji at key moments only (30 bundled Noto Emoji, OFL-1.1; a clear word match, never in the first 2 s, at most one every 15 s; pops in); picture moves eased; softer dissolves (0.5 s between shots, 0.6 s between scenes); a dip through black instead of a wipe at pattern interrupts. Compiler version 4 (old cached scenes are rendered again once).

**Tests:** `test_render_compiler` (the lit word moves along the caption in a real render, one caption input per scene, eased moves, emoji choice and pop, highlight colour), `test_timeline` (0.6 s dissolve).

**Known limitation:** word timing is shared by word length inside each caption (the captions themselves sit on the measured voice).

Free-tier check: introduces no paid dependency ✔.

## Owner request — SEMRS brand kit — 2026-12-14 (ADR-0044)

**Owner request:** build the SEMRS brand (captions, emojis, motion, animation, SVGs, icons), add it to the library, and use it for semrs.com, the SEMRS theme and plugins, SEMRS Connect and SEMRS Authenticator. Choices: *Library + download pack*, *You design it*.

**Built:**
- `tools/gen_brand_kit.py` → `brand-kits/semrs/` (static files only):
  - colour, font and motion tokens and `tokens.css` (light/dark, caption and motion classes, reduced motion);
  - S-mark and wordmark (SVG + PNG);
  - 512 px app icons for semrs.com, Theme, Plugins, Connect and Authenticator;
  - 26 UI icons (SVG + PNG);
  - 4 Lottie animations (logo reveal, loader, success, secure pulse);
  - caption style and sample;
  - the 30 Noto emoji with their licence;
  - README with how to use each part.
- `tubeforge-admin import-brand-kit` (run by `setup`) puts the kit's 65 pictures in the Asset Library with rights records (owner-created; emoji under OFL). Downloads get readable names such as `semrs-products-semrs-connect.png`.

**Design for the owner to approve or change:** navy `#0B1B33`, gold `#C9A227`, ivory `#F7F4EC`, Source Sans 3, slow soft motion.

**Tests:**
- `tests/unit/test_brand_kit.py`: the kit is current; it has every part; it is static only (no scripts or outside links in SVGs); the Lottie files are valid.
- `tests/integration/test_brand_kit_library.py`: imported once with rights; re-run skips; download name; a missing kit is reported.

**Your part:** look at the kit (`brand-kits\semrs` in the app folder, and the Asset Library), say "approved" or what to change, then copy the files you want into the SEMRS products yourself.

Free-tier check: introduces no paid dependency ✔.

## Owner request — channel art made by itself for every channel — 2026-12-14

**Owner request:** where to set up Open Node AI's banner, logo, description and thumbnails, and make the module update by itself when a channel is onboarded or chosen, following the channel's content.

**Built:**
- Approving a blueprint for a channel (a new one, or an existing one such as Open Node AI) queues the logo and banner at once.
- Design 1 of each is picked, so the setup kit is complete. A new blueprint version replaces a pick made for the old one; a pick for the same blueprint is kept.
- The reconciler queues the art once for an approved blueprint that has none yet: channels approved before this change, or a lost job. A failed run is not repeated; the owner sees it.
- Unchanged, already automatic:
  - the description, name and handles in the setup kit come from the blueprint;
  - every video's thumbnails are drawn at Thumbnail & SEO from frames of the final video, in the channel's colours.
- TubeForge still never changes the YouTube channel itself. The owner uploads the logo and banner and pastes the description in YouTube Studio.

**Tests:** `test_channel_art` (design 1 picked; a new blueprint replaces the pick; the reconciler queues once and not when art exists) and `test_blueprint_trends_api` (approval queues the art job).

Free-tier check: introduces no paid dependency ✔.

## Owner request — the most related pictures, from any free site — 2026-12-14 (ADR-0045)

**Owner request:** pick the images most related to the content, script, focus keywords and sentence. If one free site has nothing related, search the next one, until related images are found for the scenes.

**Built:**
- Every stock result is scored against the focus words: the scene's search phrases, or the sentence an extra shot plays under. TubeForge compares them with the description, tags or title and page address the site gives.
- At least half of the words found counts as related.
- For each phrase, strongest first, TubeForge asks every connected free site in turn (Pexels, Pixabay, Unsplash, Wikimedia Commons, NASA, Openverse), clips first, then photos, and takes the first related result.
- If none is related, the best partial match is used.
- A picture that matches none of the words is never used: the scene keeps its drawn picture, with the reason.
- The fit is shown in the scene's reason ("matches 2 of 3 focus words").

**Tests:**
- `tests/unit/test_stock_match.py`: word trimming, page addresses, the related threshold, the best fit and tie-break.
- `test_stock_first`: Pexels has only unrelated pictures, so the related one comes from Pixabay; an unrelated-only scene stays drawn.
- The stock, storyboard, render and timeline suites pass (167).

**Tip:** connect more than one free site in Visual Studio (all are free; Wikimedia Commons, NASA and Openverse need no key) so TubeForge has somewhere else to look.

Free-tier check: introduces no paid dependency ✔.

## Owner request — the missing "put the logo, banner and description on YouTube" step — 2026-12-19

**Owner request:** the thumbnail and the YouTube channel set-up (banner, logo, channel creation) had no action step in the modules.

**Found:** the logo, banner and description were made (Branding Studio, setup kit inside step 2), but no onboarding step asked the owner to put them on YouTube. Thumbnails already have their place: Create › Thumbnail Creator per video, at Thumbnail & SEO, uploaded with the video.

**Built:**
- New onboarding step 4 **Logo, banner and description** (`BRAND_CHANNEL`, after phone verification). Existing channels get it as "to do" automatically.
- The step shows the picked logo, banner and watermark (Download PNG / Copy), a **Draw logo and banner** button when none is picked yet, the description with Copy, the five YouTube Studio clicks (Customization › Branding, Basic info, Publish), and where video thumbnails are made.
- Help link: Google's "Manage your YouTube channel's profile" page (support.google.com/youtube/answer/2972003, checked 2026-12-19).
- TubeForge still never changes the channel itself; the owner ticks the step.
- Owner guide, deployment guide, frontend spec and roadmap now say 11 steps.

**Tests:** Vitest (11 steps; the new step shows the art, description, clicks and help link), e2e counts, `test_channels_and_upload` (11 steps).

Free-tier check: introduces no paid dependency ✔.

## Owner request — branding for a new channel in the Branding Studio — 2026-12-19

**Owner request:** the channel branding module had no action for a new channel (banner, logo, customization).

**Found:** the Branding Studio listed only blueprints, and drawing art was refused (409 NO_BLUEPRINT) for any channel without an approved blueprint, so a new or hand-added channel had no way to get a logo or banner.

**Built:**
- Blueprints (Branding Studio) page: new card **Your channels: logo, banner and customization**. Choose any channel; its Channel art panel opens there (draw, pick, download, watermark), with a link to the onboarding step that puts it on YouTube.
- A channel without a blueprint is drawn from **colours the owner chooses** (background, text, accent; a calm default if untouched) and its name. With a blueprint its palette is still used, so the art matches the videos.
- API: `POST /channels/{id}/channel-art/generate` takes optional `colours` (#RRGGBB, up to 4) and no longer refuses a channel without a blueprint.
- The setup-kit link opens the Branding Studio for that channel when it has no blueprint; the onboarding step's draw button works for every channel.

**Tests:** `test_channel_art` (a channel without a blueprint is drawn from the chosen colours, bad colours refused, default palette works), Vitest (the Branding Studio draws for a channel without a blueprint).

Free-tier check: introduces no paid dependency ✔.

## Owner request — channel art with pictures from the channel's topic — 2026-12-19 (ADR-0046)

**Owner request:** channel branding made only the channel name. Add images from free sites, or create its own systematically, following the channel name and the approved blueprint's content.

**Built:**
- **A topic pattern on every channel.** It is chosen from the blueprint (circuit for tech/AI, rising bars for money, hexagons for science, stars for space, waves for nature/calm, dots otherwise) and laid out from the channel's name, so every channel's art is its own. Banner 3 shows it ("Band · Circuit").
- **Related free photos.** When a free stock site is connected (Visual Studio), the drawing job first looks for up to 2 photos related to the niche, pillars, positioning and name. It asks every connected site, most related first, and uses only licences that need no credit.
  - Banner 1 "Photo centre", banner 2 "Photo band" and logo 3 "Photo monogram" are drawn on them.
  - The text stays readable over any photo (at least 4.5:1).
- **Rights.** Each photo is stored with its own rights record. The art's rights record names it, and the Branding Studio shows "Free photo: …" under the photo designs.
- **No site, or nothing related:** the art is drawn as before, plus the pattern.

**Tests:**
- `tests/unit/test_channel_art_pictures.py`: patterns by topic, the same name gives the same art, the text area stays clear, contrast over white/black/yellow photos, search phrases.
- `test_channel_art`: no site gives drawn art with the reason; with Pexels, the photo designs come from the blueprint's words with stock rights.
- Vitest: photo credit shown.

Free-tier check: introduces no paid dependency ✔.

## Owner request — design your own banner, free images, Canva — 2026-12-19

**Owner request:** add a free Canva account and the free image sites (the same as the images module); auto-edit a banner from a selected image, with text boxes in the banner areas and previews for mobile, PC and tablet.

**Owner choice (2026-12-19):** "Open in Canva". TubeForge links to Canva and takes the finished file back; it never signs in to Canva. A Canva developer-app connection was not chosen.

**Built (Branding Studio › Channel art, every channel):**
- **Design your own banner:**
  - Search the connected free photo sites (the same `/stock/search` as video scenes; the site picker shows every switched-on site, keyless ones included) and pick one photo.
  - Write 1–3 text boxes (big, medium, small) and choose a layout: whole photo shaded, photo bright with a text band, or text on the left. Choose a text position: left, centre or right.
  - **Make my banner** queues `media.banner_design`. The worker stores the photo with its own rights record, draws 2560 × 1440 with the text inside the area every device shows (≥ 4.5:1 contrast), and makes it the pick. Photos whose licence asks for a credit line are refused, since a banner cannot show one.
- **Previews:** live tabs for Phone (centre 1546 × 423), Tablet (1855 × 423), PC (2560 × 423) and TV (the whole 2560 × 1440), with the text boxes drawn over the picked photo.
- **Edit in your free Canva account:**
  1. Download the picked banner or logo.
  2. **Open Canva** (canva.com), edit, and download a PNG.
  3. Upload it back, confirming you made it or may use every element in it.
  4. `media.art_upload` fits it (banner 2560 × 1440, at least 2048 × 1152; logo 800 × 800) and makes it the pick. Too small is refused, with what to do.
- **API:** `POST /channels/{id}/channel-art/design`, `POST /channels/{id}/channel-art/upload?role=BANNER|LOGO&confirm_rights=true&made_with=Canva` (raw image, ≤ 10 MB).

**Not verified:** Canva's site and licence pages could not be opened from the build environment (not on the network allowlist). The link goes to Canva's home page, and the owner confirms the rights on upload.

**Tests:**
- Unit: text boxes stay in the safe area, are stacked in order with sizes and alignment, and meet contrast over a white photo; 1–3 boxes; uploads are fitted, too-small and unreadable files refused.
- Integration: design endpoint (confirm, site off, job args), the worker draws and picks it with photo rights, a credit-required photo is refused, Canva upload confirm, fit, pick and size refusal.
- Vitest: search, pick, text boxes, the four device previews, Make my banner, the Canva link and upload.

Free-tier check: introduces no paid dependency ✔ (Canva is used only through the owner's own free account in their browser).

### Fix — the speed test shows its table, and the final checks can save their reports again (owner report 2026-12-19)

**Owner report:**
- `tubeforge.ps1 benchmark` printed only "Benchmark: renders a 2-minute sample video…" and returned with no table.
- `update` printed `ERROR: function tf_auditor_ready() does not exist`.

**Causes and fixes:**
- **Benchmark:** in PowerShell, what a program prints inside a function becomes the function's return value. `Invoke-Benchmark` returned it to `exit`, so the table was never shown. The test itself ran and saved its result in `<data>\benchmarks`. Its output now goes to the screen (`| Out-Host`). The same applied to the web build's messages in `Build-Dashboard`, which setup discarded, including what to send on a failed build. They are now shown too.
- **Auditor guard:** migration 0030 was changed on 2026-12-13 (ADR-0040: the role became optional) after the owner's PC had already run its first version. That database kept the old trigger and never got `tf_auditor_ready()`, so every audit report failed to save, which would also stop the Phase 12 demo at the final checks. New migration **0032** re-applies 0030's current role step and guard. Both are safe to repeat, and no data changes.

**Tests:** integration (a database rebuilt in the first-0030 state is repaired by 0032, up and down); script checks for `Out-Host` in `Invoke-Benchmark` and `Build-Dashboard`.

Free-tier check: introduces no paid dependency ✔

### Owner report (2026-12-19) — "Voiceover, Thumbnail, SEO, Captions: no action button; make the pipeline go one step at a time"

**Finding:** the four pages work. Each one opens at its own step of the production line:
- Voiceover at Voice-over;
- Thumbnails, YouTube SEO and Captions at Thumbnail & SEO, after the final video has passed its quality check.

Before that, each page showed only a one-line note, which was easy to miss. The line already goes one step at a time by itself: TubeForge's steps start the next one when they finish; the owner's steps (check the research, approve the script, use the narration, approve the cut, packaging, approve publishing) wait for the owner; and the reconciler restarts a lost job every 2 minutes.

**Built:**
- **Step guide on every project page:** all 15 steps, where the video is now, whose turn it is, what to press and where, whether this page's step comes later or is done, and **Go to the current step**.
- `GET /api/v1/projects/{id}/where`.
- The Pipeline page links each video to its current step's page instead of always to Script Studio.

**Tests:** integration (where/page/activity for research, voice-over, rough cut, final checks and approval; 404; the Pipeline link); Vitest (a later page says when it opens and links to the current step; the current page says the button is here).

Free-tier check: introduces no paid dependency ✔

## Phase 13 — Analytics & optimisation (started 2026-12-19, owner: "Start Phase 13"; approved 2026-12-21)

The owner asked to start Phase 13 while their parts of Phase 9 (benchmark table) and Phase 12 (the demo and "approved") are still open. Their latest instruction takes precedence, so both stay listed as open in BUILD_TRACKER.

**Plan:**
- **A.** A26 analytics fetch, snapshots and the 30-day check (ADR-0047).
- **B.** Analytics Dashboard, with the Allow analytics button (incremental consent) and Refresh.
- **C.** A27 growth suggestions: retention dips against the hook and re-hook positions; every suggestion cites its metrics; accepting one creates an idea.
- **D.** A28 comment moderation: off by default, incremental consent, the owner approves every action, injection test set.
- **E.** Growth & Optimization Center, and own-channel outliers (`GET /channels/{id}/outliers`) for Channel Trending › Outliers and A08.

### Step A — done 2026-12-19
- **Analytics module** (`youtube/analytics.py`):
  - `reports.query` on `youtubeanalytics.googleapis.com`, which is now on SafeYouTubeClient's host allowlist;
  - channel days, traffic sources, and the top 200 videos per day, stored in `analytics_snapshots` (ORM model added);
  - a 28-day backfill, then the last 3 days again plus the new ones, up to yesterday in Pacific time;
  - a 400 on engaged views is asked once more without them;
  - Emergency Stop and the channel kill switch stop it; a channel without the analytics permission is counted, not fetched.
- **Jobs:** `yt.analytics_fetch` daily at 10:40 UTC (15:40 PKT); `yt.analytics_refresh` for one channel.
- **API:**
  - `GET /channels/{id}/analytics?days=7|28|90` returns totals against the previous period, the daily series, traffic sources with shares, and the top 10 videos (title and project when TubeForge made the video);
  - `POST /channels/{id}/analytics/refresh` (409 NOT_CONNECTED / NEEDS_PERMISSION; one waiting job per channel).
- **Quota:** migration 0033 adds the ANALYTICS row (cost 1, TubeForge's own cap of 1,000 a day; Google states none; an owner row is kept).
- **DP-3:** the 30-day check covers videos known only from analytics.

**Tests:** integration (backfill and refetch, metering, days not ready, the engaged-views fallback, no permission / Emergency Stop, dashboard totals, previous period, sources, top videos with titles, Refresh queueing and 409, DP-3 deletion of a removed video, the quota row).

Free-tier check: introduces no paid dependency ✔

### Step B — done 2026-12-19
- **Analytics Dashboard** (`/analytics`, now on the real API) follows the channel chosen in the top bar.
- **What it shows:**
  - 7, 28 or 90 days;
  - six tiles compared with the previous period;
  - a note on views against engaged views;
  - an area chart of views per day;
  - traffic sources with shares;
  - the top 10 videos;
  - a footnote that CTR and impressions are only in YouTube Studio.
- **Refresh analytics** queues one fetch.
- **Allow analytics:** a card with the one-time Cloud step and the button that opens Google's consent page (incremental, read only).
- **Other states:** "not connected" links to Channel Setup; "no data yet" is the empty state.
- **Tests:**
  - Vitest: 5 dashboard cases (data and comparison, period switch and Refresh, permission and redirect, not connected, empty);
  - e2e: the page is a real page in routes × states (fixtures from `analyticsMock`), with visual baselines refreshed by CI.

**Your part now:**
1. Switch on the free YouTube Analytics API in your Google Cloud project.
2. Press **Allow analytics** on the Analytics page.

Free-tier check: introduces no paid dependency ✔

### Step C — done 2026-12-19
- **Audience retention** (`youtube/analytics.py`, new table `video_retention`, migration 0034):
  - once a week, for TubeForge-made videos first seen in the last 90 days, at most 10 per run;
  - one `reports.query` per video with `elapsedVideoTimeRatio` (watch ratio and YouTube's relative retention);
  - deleted with the channel's other analytics on disconnect and by the 30-day check (DP-3).
- **Measured facts** (`tubeforge/growth.py`): A27 sees only numbers TubeForge computed, each with an id (F1, F2 …):
  - retention: viewers still watching at the end of the hook, and the two biggest drops, each compared with the nearest re-hook position in the locked script;
  - channel: the last 28 days against the 28 before (views, engaged share, watch hours, average view duration, subscribers, top traffic sources);
  - videos: % viewed and first-7-day views (best and worst against the median), Shorts against long videos, length, weekday.
  - Suggestions need at least 3 videos with 7 days of analytics.
- **A27 Growth Analyst** (prompt v1.0 + schema): at most 7 suggestions. Every one must cite at least one fact id; one that cites none, an unknown kind or a forbidden phrase is dropped. Evidence is copied from TubeForge's own facts, never from the model's words.
- **Jobs:** `growth.periodic` every Monday at 11:20 UTC; `growth.run` for one channel. A new run replaces only undecided suggestions; the owner is notified ("growth.ready").
- **Owner decides:** Accept (a TOPIC with an idea creates a SUGGESTED video idea) or Reject; both are audited (ADR-0048).
- **API:** `GET /growth/suggestions?channel_id=`, `POST /growth/suggestions/{id}/decision` (409 ALREADY_DECIDED), `POST /channels/{id}/growth/run` (409 NOT_CONNECTED / NEEDS_PERMISSION / NOT_READY / STOPPED).
- **Growth & Optimization Center** (`/growth`, now on the real API): suggestion cards with their evidence, experiment and idea; Accept / Reject; Get suggestions now; "Decided earlier"; states for no permission and not enough data. Comments come in step D.
- **Tests:**
  - integration: facts, dips (end screen and gentle slopes ignored), evidence-required check, the full A27 → decide → API flow, not enough data / permission / Emergency Stop, disconnect deletion, weekly retention fetch;
  - Vitest: 5 Growth page cases; the generic preview-page tests now use Channel Trending › Outliers, the last page on sample data;
  - e2e: Growth is a real page in routes × states; the visual baseline moves from Growth to Channel Trending (refreshed by CI).
- **Merged** 2026-12-19 (PR #91) before CI had committed the new Channel Trending baselines, so they follow in PR #92 (rendered by CI on 2026-12-19).

Free-tier check: introduces no paid dependency ✔

### Fix — Approval Center link opened "no page at this address" (owner report 2026-12-20)
- **Cause:** for a rough cut, the Approval Center's "decide on its own page" link went to `/projects/<id>`, which had no page. The same address was used by the "A project needs you" notification, and `/channels/<id>` by three upload and quota notifications.
- **Fix:** the Approval Center now links to the Video Studio (`/projects/<id>/studio`), where the cut is approved. `/projects/<id>` now opens the page where the video's next action is (the step guide's page). `/channels/<id>` opens the channel list. Older notifications that are already saved work too.
- **Tests:** two new route tests (`App.test.tsx`); approvals integration tests pass. Introduces no paid dependency ✔.

### Step D — done 2026-12-20 (owner: "Start step D") · comment moderation (A28), ADR-0049
- **Plan:** off by default per channel; fetch new comments daily and on demand; A28 suggests, code checks; the owner approves each action, which runs at once through SafeYouTubeClient.
- **Data:** migration 0035: `channels.comment_assistant_enabled` (default off); `comment_suggestions` gains the video id, kind, reason, executed action and reply, YouTube reply id, last error, agent run; an `expires_at` index; quota cost `comments.setModerationStatus` 50. Kept 30 days; deleted on disconnect, by the DP-3 check for removed videos, and (undecided) when the assistant is turned off.
- **YouTube** (`youtube/comments.py`): `commentThreads.list` (1 unit, newest 50; skips known, own and already-answered threads); reply = `comments.insert`; hold = `setModerationStatus heldForReview`; remove as spam = `setModerationStatus rejected` without ban (`comments.markAsSpam` no longer exists, checked 2026-12-20).
- **A28** (`workers/tubeforge_agents/comments.py`, prompt v1.0): comments in an untrusted block (≤ 30 per run); code drops unknown ids and removes reply drafts with links, e-mail, phone numbers, prize lines or forbidden phrases.
- **Jobs:** `comments.periodic` daily 11:50 UTC (16:50 PKT) and `comments.run` (Check comments now), queue `agents`; Emergency Stop and the A28 kill switch stop them.
- **API:** `GET /channels/{id}/comment-suggestions`, `PUT /channels/{id}/comment-assistant`, `POST /channels/{id}/comments/run`, `POST /comment-suggestions/{id}/decision` (audited; publishing kill switch blocks replies).
- **Web:** Growth & Optimization Center › **Comments** tab: switch, Allow comments, Check comments now, comment cards with an editable reply, an action choice, Approve / Remove as spam (asks first) / Ignore.
- **Tests:** 20-case injection set + reply rules (`tests/unit/test_comment_rules.py`), integration (`tests/integration/test_comments.py`: off by default, run, approve each action, stops, permission, YouTube errors, run now, expiry and deletion), queue config, 4 new web tests.
- **Free-tier check:** introduces no paid dependency ✔ (free YouTube quota; free AI chain).
- **Your part:** open Grow › Growth & Optimization Center › Comments, tick the daily check, press **Allow comments** and allow in Google.

### Step E — done 2026-12-21 (owner: "Start next step") · own-channel outliers, ADR-0050
- **Plan:** rank the channel's own videos from the stored analytics (no YouTube call). Show them on Channel Trending › Outliers, rank the Replicate winners by them, and give A08 the best ones.
- **Rule:** day 1 = the first day a video appears in the analytics. The video's first-7-day views are divided by the median of the channel's last 30 other videos of the same format (all formats when fewer than 3). ≥ 2× = outlier, ≥ 5× = big outlier. It needs 4 videos with 7 days. Videos already there when the analytics started are not ranked (their first days are unknown). No CTR (not in the API).
- **Code:**
  - `tubeforge/outliers.py`;
  - `GET /channels/{id}/outliers` (`analytics.view`);
  - `GET /channels/{id}/replicate` winners now carry `first_day`, `views`, `multiple` and `level`, biggest first;
  - A08 gets `own_outliers` (≤ 5, untrusted block).
- **Web:** the Outliers tab is real: tiles, the ranked table with "median of n videos like it", and **Replicate this** for TubeForge videos. Winners show ×multiple. The Overview is now the only page on sample data, so the scenario tests use it.
- **Tests:** `tests/integration/test_outliers.py` (measure, same-format and all-formats comparison, too-early and too-young videos, API, winners order, not ready, no permission, A08 untrusted block); web tests for the tab; e2e fixtures (routes × states, visual).
- **CI note:** the Channel Trending screenshot test now opens the page through the shared e2e fixtures with the mock worker blocked (a service worker hides requests from `page.route`); new baselines came from CI.
- **Free-tier check:** introduces no paid dependency ✔
- **Phase 13:** every step is built. Your part is still open: allow analytics (and comments) for your channel and switch on the free YouTube Analytics API. Then the demo: charts with real test-channel data.

**Phase 13 approved (2026-12-21, owner: "Approved").** The owner switched on the YouTube Analytics API, allowed analytics and comments for the test channel, and saw charts with the channel's real data. Suggestions, Comments and Channel Trending › Outliers were checked on version ba8204c. Next in order: Phase 14 (Notifications), to start when the owner says so.

## Phase 14 — Notifications (started 2026-12-21, owner: "Start Phase 14")

**Owner request while starting (2026-12-21):** also send notifications to the push notification module at cs.semrs.com and update the SEMRS data center there automatically. The standalone rule forbids this, so the owner was asked and chose **send-only push**, **summary numbers only** for the data center, and a TubeForge-defined message format (no SEMRS API documentation yet). Recorded as ADR-0051, a third narrow exception next to ADR-0028 and ADR-0044.

**Plan:** A, the A29 dispatcher with the Telegram, e-mail and SEMRS senders and the settings API; B, the Notification Center tabs. Both are in one PR, because the owner needs the screens to do their part.

**Step A — dispatcher (done):**
- **Migration 0036:**
  - `notification_preferences.channel` also allows `SEMRS`;
  - new index `notification_deliveries (state, next_attempt_at)`.
- **Models:** `NotificationPreference`, `NotificationTarget`.
- **`tubeforge/notify/` (A29):**
  - `rules.py`: the event catalogue and default routes. CRITICAL goes out at once everywhere and cannot be switched off. Also quiet hours, the daily and weekly digest times, backoff of 2ⁿ × 5 s (never sooner than `retry_after`), content safety (secrets, e-mails and user paths removed), and digest lines (at most 30, plus "+N more").
  - `senders.py`: Telegram Bot API (getMe, getUpdates code match, sendMessage); SMTP with SSL on 465 or STARTTLS on 587 only; SEMRS JSON POST with a Bearer key, `https://cs.semrs.com` only. All HTTPS goes through the address guard, with no redirects, no system proxy and a 1 MB limit. Error messages never contain the token.
  - `targets.py`: settings stored AES-GCM-encrypted per user and channel.
  - `dispatch.py`:
    - `plan`: every notification gets an IN_APP row plus one row per connected channel, each QUEUED, DEFERRED or DIGEST_PENDING;
    - `dispatch_due`, `send_digests`;
    - `semrs_daily_summary` (summary numbers only).
- `notify_owners` now plans the deliveries.
- **Worker jobs:** `notify.dispatch` every minute and `notify.semrs_summary` at 09:05 PKT, both on the notify queue.
- **API `notify_settings.py`:**
  - `/notification-settings` (GET), plus `/quiet-hours` and `/preferences`;
  - `/notification-channels/telegram/connect|verify`, `/email`, `/semrs`, `/{channel}/test|disconnect`;
  - `/notification-deliveries`.

**Step B — Notification Center (done):**
- **Notifications page tabs:** Inbox · Channels · What goes where · Deliveries (`?tab=`).
- **Channels tab:**
  - Telegram in two steps: paste the token → send `/start <code>` to the bot (t.me link) → Check;
  - E-mail form;
  - SEMRS form, cs.semrs.com only, with an optional daily summary.
- **What goes where tab:** quiet hours plus the event × channel matrix (At once / Daily / Weekly / Off; CRITICAL locked).
- **Deliveries tab:** state, tries and problem for each message.
- **Other web changes:** `Card` accepts a `testId`.

**Tests:**
- Python unit `test_notify_rules.py` (12): routing, quiet hours, digest time, backoff, redaction, 50 → 30 digest lines, Telegram 429/retry_after without the token, code match, SEMRS host lock and Bearer key, SMTP.
- Integration `test_notify_dispatch.py` (9): in-app only until a channel is linked, dedup, quiet hours versus CRITICAL, retry then FAILED after 5, daily digest, SEMRS push and summary keys, the Telegram setup flow, preferences, quiet hours, deliveries and disconnect, e-mail and SEMRS setup.
- The old deletion test now expects the remaining in-app delivery row.
- Web `notifications.test.tsx` (+4): Telegram setup, e-mail and SEMRS forms, the matrix and quiet hours, the deliveries log.

**Docs:** ADR-0051, NOTIFICATION_SPEC 1.1 (§6 as built, SEMRS row), BACKEND §4.15, FRONTEND §27, DATABASE_SCHEMA, BUILD_TRACKER, CLAUDE.md (exception and layout).

**Free-tier check:** introduces no paid dependency ✔. The Telegram Bot API is free, SMTP uses the owner's own account, cs.semrs.com is the owner's own service, and only Python's standard `smtplib` and the existing `httpx` are used.

**Phase 14 demo (2026-12-23).** The owner wrote "Approved" and then, right after, "but gmail account not configuring", so the approval is on hold. Telegram could not be used: its sign-up does not verify in Pakistan. The owner chose Gmail e-mail, which does not configure yet; the cause is being investigated. The SEMRS push stays optional until the cs.semrs.com side accepts the ADR-0051 format. Open idea, not built: start e-mail with the phone-style defaults when Telegram is not set up. Next in order: Phase 15 (security, testing and deployment hardening), to start when the owner says so.

**Allow Gmail (2026-12-23, owner choice "Gmail via Google sign-in", ADR-0052).** The Gmail test failed with `SMTPServerDisconnected` on both 587 and 465: the PC or network blocks mail ports before sign-in. Plan and result:
- Notifications › Channels › E-mail now starts with **Allow Gmail**. It uses Google sign-in with the owner's own OAuth client (`gmail.send` + `openid email`, PKCE, single-use 10-minute state; migration 0037 lets `oauth_pending_flows` hold this sign-in). Alerts go to the signed-in Gmail through the Gmail API over HTTPS, so no mail ports are needed.
- A test e-mail is sent right after sign-in; e-mail is used only after it works.
- When Google ends a testing-mode sign-in (about 7 days), e-mail stops and the CRITICAL in-app alert *Alert channel needs sign-in again* appears.
- Clearer errors: Gmail API switched off (says where to enable it), and SMTP cut before sign-in (says mail ports are blocked).
- Disconnecting gives the sign-in back to Google.
- Tests: 6 unit, 5 integration, 1 web. Introduces no paid dependency ✔

**Fix (2026-12-23, owner: Gmail allowed but no test e-mail, and no Send a test button).** *Send a test* now shows for e-mail and SEMRS as soon as they are set up, not only once they work. The reason the last test failed is kept and shown on the card ("Last test did not go through: …") until a test works.

**Dependency audit exception (2026-12-23, owner: "PR with Pillow skip").** A new advisory for Pillow 13.0.0 (CVE-2026-137940 / GHSA-rr9w-vmjp-9cg9: ImageMath integer divide crash) has no fixed release yet, so pip-audit turned CI red. It is skipped in CI until Pillow ships a fix. TubeForge never uses ImageMath, and `tests/unit/test_dependency_exceptions.py` fails if it ever does. To do: remove the skip and upgrade Pillow when the fix is released.

**Gmail diagnosis (2026-12-23).** Right after a fresh Allow Gmail, the owner's test said "Google ended the Gmail sign-in". That can't be the 7-day expiry. The cause is either Google refusing to renew the sign-in or Gmail refusing the access token, and the message did not say which. Gmail errors now carry Google's own words (HTTP status, Google status, reason and message, never tokens), so the next attempt shows the exact cause.

**Gmail on its own Google client (2026-12-25, owner task, ADR-0053).** *Send a test* failed with HTTP 403 `SERVICE_DISABLED` in a project the owner did not mean: Gmail took the newest OAuth client saved for YouTube (onboarding), which is in another Google Cloud project. Phase 1 (inspection) found no hard-coded or `.env` client ID and no Calendar use; the old client is a row in the owner's database. The owner approved the plan ("Yes"), then narrowed it: "TubeForge and onboarding are all well, set only the notification module… Google OAuth is a different setting." Built:
- **Own client, one place:** Notifications › Channels › E-mail › *1. Google client for Gmail* (table `gmail_clients`, migration 0038): Client ID, secret (encrypted, write-only), project ID, Testing / In production. It shows the project number (from the client ID), project ID, masked client ID and "Saved (hidden)". Gmail no longer falls back to YouTube's client; YouTube's onboarding and tokens are not touched.
- **Several Gmail accounts** (table `gmail_accounts`): each with its own encrypted token and the client it was made with; *Connect a Gmail account*, *Reconnect* (Google opens with the address filled in), *Disconnect* (sign-in revoked, row kept), *Send a test*, *Send alerts from this account*. Status: Working / Not tested yet / Reconnect required / Disconnected.
- **Tokens tied to their client:** an account made with another client is never used and shows *Reconnect required*; nothing is deleted. The old one-account sign-in (ADR-0052) is kept, unused, under `legacy_inactive`.
- **Flow and scopes:** system browser, loopback `/oauth/callback`, PKCE, single-use state, `access_type=offline`, `prompt=consent`; `gmail.send` + `openid email` only. The test-user list stays in Google Console (not in the public repo).
- **Messages:** `SERVICE_DISABLED` names Google's project and warns when it is not the Gmail client's project number; `invalid_client`, `access_denied` (Cancel or not a test user), `invalid_grant` (Reconnect), missing scope (tick "Send email").
- **Backup:** `tubeforge.ps1 setup`/`update` saves `data\backups\db-before-update-<time>.dump` before every migration and stops if it fails.
- **Check:** the old project number (from the owner's error message) appears nowhere in code, config or docs.
- Tests: integration `test_notify_gmail_flow.py` (11), unit `test_notify_gmail.py` (12), `test_windows_script.py` (+1), web `notifications.test.tsx` (3 Gmail tests). Introduces no paid dependency ✔

**Fix (2026-12-25, owner: "test gmail button placed beneath the SMTP setup").** The E-mail card's *Send a test* sat at the bottom, under the mail-server section, and tests whatever e-mail uses now. Until a Gmail account connects and its test works, that is still the old SMTP setting, which the owner's PC blocks. Now the button is labelled *Send a test (Gmail)* and sits above the Gmail box when Gmail is in use, or *Send a test (mail server)* inside the folded SMTP section when SMTP is in use. The Gmail box says when e-mail still uses the mail server. The SMTP section is folded by default and marked "(in use now)" when it is. Web test updated. Introduces no paid dependency ✔

**One Gmail for every alert (2026-12-25, owner: "set notification with one gmail for all channels notifications").** Alerts belong to the owner, not to a YouTube channel, so the Gmail account chosen as sender already gets alerts from every YouTube channel. What held e-mail back were the defaults (warnings in a daily summary, information off). *What goes where* now has a button, *Send every alert by e-mail at once*, that sets the E-mail column to *At once* for every event (urgent ones are always at once). Other channels are not changed, quiet hours still hold non-urgent alerts until morning, and *Back to TubeForge's defaults* undoes it. It uses the existing preferences API. Web test added. Introduces no paid dependency ✔

**Fix (2026-12-25, owner: "Gmail not connected … invalid_client").** Google showed its consent screen (so the client ID is right) but refused the client secret at the token exchange. TubeForge trimmed the client ID but not the secret, so a space or line break copied from Google's page was saved with it. The secret is now trimmed, and a secret with a space inside or in its hidden form (`****…`, as the console shows it after creation) is refused with a clear message. The invalid_client message now says how to get a new secret (Clients › your Desktop client › Add secret, starts with `GOCSPX-`). Tests: integration +1, unit +1. Introduces no paid dependency ✔

**Gmail works (2026-12-25, owner: "Gmail connected, test email arrived").** After a fresh client secret was saved with the trimming fix (PR #101), the Gmail sign-in finished and the test e-mail arrived. E-mail is now a working phone channel for Phase 14. Next: the Phase 14 demo (a test message and an approval alert by e-mail), then the owner's "approved".

**Phase 14 approved (2026-12-25).** The owner ran the demo on Gmail e-mail and wrote "approved". Phase 14 is done. Telegram stays blocked (its sign-up does not verify in Pakistan), and the SEMRS push stays optional. Next in order: Phase 15 (security, testing and deployment hardening), to start when the owner says so.

## Phase 15 — Security, testing & deployment hardening (started 2026-12-25, owner: "Start Phase 15")

**Plan** (roadmap Phase 15; acceptance: 0 HIGH/CRITICAL findings open, restore on a clean install works, full E2E passes, clean-machine install < 60 min):
- **A. Backups, key file, restore test** (task 2): daily database backup 03:00 PKT, key file locked with a passphrase, restore test into a scratch database, `tubeforge.ps1 backup/export-key/restore-test/restore`, Settings › Backups. ✅ built (below).
- **B. Threat-model review** (task 1): walk OAUTH_SECURITY's threat table against the code, fix what is open, record each finding with its severity.
- **C. Full E2E on the test channel** (task 3): idea → script → render → approval → upload private/scheduled, automated against fakes, plus the owner's one real test-channel run.
- **D. Deployment guide on a clean machine** (task 4): walk DEPLOYMENT_GUIDE from scratch (CI Windows job + owner's optional clean-machine check).
- **E. Performance** (task 5): update the H-LITE resource numbers from the Phase 9 benchmark.

**Step A — built (2026-12-25, ADR-0054).**
- **Backups:** `tubeforge/backup.py` runs `pg_dump -Fc` into `data/backups/db-<label>-<time>.dump`.
  - The `backups` table records the label, checksum, size and master-key fingerprint (migration 0039).
  - Daily at 03:00 PKT (worker job `mnt.backup`). Only DAILY files are pruned (14 daily + 8 weekly). Manual, before-update and before-restore copies stay.
  - A failure raises the `backup.failed` alert.
- **Key file:** the master key sealed with a passphrase (scrypt n = 2^17 → AES-256-GCM, authenticated header, ≥ 12 characters).
  - Made in Settings › Backups (password re-entry, download only, no copy kept) or with `tubeforge.ps1 export-key`.
- **Restore test:** restores into `tubeforge_restore_test`, checks the schema, the owner and the data, opens every sealed secret (TOTP, YouTube and Gmail clients and tokens, alert targets, provider keys), then drops the scratch database.
  - Results are saved on the row and in `restore-test-<time>.json` (A30 now warns when there is no backup in 48 h, or no restore test in 30 days).
- **Restore:** `tubeforge.ps1 restore -File … -KeyFile …`: stop → safety backup → `pg_restore --clean --single-transaction` → key into Credential Manager (a different existing key saved first) → secrets check → upgrade → start.
- **Setup:** new installs create the `tubeforge` role with CREATEDB; older ones grant it once (optional "postgres" password; Enter skips).
- **API:** `GET/POST /system/backups`, `POST /system/backups/{id}/restore-test`, `POST /system/backups/key-export`.
- **Web:** Settings › Backups card.
- **Tests:**
  - unit: key file, retention, pgpass, next run, script checks;
  - integration against real PostgreSQL: backup → restore test opens the secrets; wrong key and changed file refused; failed dump recorded; pruning; full restore brings data back with a safety copy; API incl. re-auth; worker jobs and alert;
  - web: 3 tests.
- Introduces no paid dependency ✔

**Step A follow-up (2026-12-26, owner: "Restore test failed … fix it and also set where the backup file/folder went … (internal/external) source for backup restore", ADR-0054 amendment).**
- **Cause of the failed restore test:** TubeForge's database login was not yet allowed to create the test database. Setup's question for the "postgres" password is optional, and it had been skipped.
  - The test now checks this first and says exactly what to do. The new `tubeforge.ps1 allow-restore-test` asks for the password (no Enter-to-skip) and checks the result. Other failures show PostgreSQL's own message.
- **Folders:** Settings › Backups › *Where backups are saved*:
  - a main folder (blank = `data\backups`);
  - an extra-copy folder for an external drive. Each backup is copied there and its checksum compared; a missing drive gives the alert *Backup made, extra copy missing*, and the backup stays OK.
  - Migration 0040 adds `backups.copy_path`/`copy_error`; the folders are kept in `system_settings.settings`.
- **Restore source:**
  - **Test external copy** next to **Test restore**;
  - *How to restore this backup* shows the `tubeforge.ps1 restore -File "…"` command for each copy, with a Copy button;
  - *Backups found in your folders* lists dumps the list does not know (another PC, a reinstall), and **Add and test** adds one.
- **Also fixed:** a restore of an older backup now upgrades the restored database before TubeForge records the safety copy in it. A30 counts backups in the chosen folder.
- **Tests:** 8 integration (folder, checked copy, missing drive, folder checks, pruning removes the copy, found dumps, permission message, API with re-auth and source, worker copy test and alert), A30, Windows script, web: 2 more.
- Introduces no paid dependency ✔

**Step A follow-up 2 (2026-12-26, owner: "add the folding buttons, and delete old backup files … keep last 5-10 … or place there delete button").**
- Settings › Backups: every section folds.
- *Old backups* keeps only the newest 5, 7, 10, 15 or 20; the default is still keep all. Older files and their extra copies are deleted after each backup and when the choice is saved. The newest backup and the newest restore-tested one always stay.
- Each backup has **Delete**: confirmation and password; the last good backup can't be deleted.
- Before-update copies are listed as backups.
- API `PUT /system/backups/keep`, `DELETE /system/backups/{id}`. ADR-0054 amendment (2).
- Tests: 4 integration (keep newest with copies and the protected tested one, before-update listing, not before a restore, API with re-auth and the last-backup guard); web: 2 more.
- Introduces no paid dependency ✔

**New-PC setup guide (2026-12-26, owner: "give me a complete setup guide step by step for new pc installations … place a folder in local drive D").**
- `docs/NEW_PC_SETUP_GUIDE.md`, in plain text:
  - what to bring;
  - free programs (Git, uv, Node.js by winget; PostgreSQL 16 with its data on D:);
  - `get-tubeforge.ps1`, `doctor`, `setup`, `allow-restore-test`, `start`;
  - moving from a backup (restore with the key file, media folder) or a brand-new start;
  - daily use, updates, troubleshooting.
- `tubeforge.ps1 setup` (and so `update`) copies it to `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE\Guides\TubeForge - New PC setup guide.txt`. Windows script test added.

**Phase 15 step B (2026-12-26): threat-model review** (OAUTH_SECURITY §11).
- Result: 0 critical, 0 high.
- Fixed:
  - B-1: browser protection headers on every response, and a page CSP;
  - B-2: the password is asked before deleting a voice profile;
  - B-3: the database reach check (A30 daily, `doctor`, and the new `tubeforge.ps1 db-local-only`).
- Accepted (low): B-4 readable non-secret data in dumps; B-5 the public route list.
- Tests: security headers, A30 database reach, the Windows command, voice-profile re-authentication. The e2e suite runs under the CSP.
- Introduces no paid dependency ✔

**Gap fix (2026-12-26): own-voice clone, from recording to applying** (owner: "there is no mechanism for cloned voice … not hearing what I record … full pipeline from recording to applying in channels").
- Why it looked missing: the consent check needs the voice-clone tools (OpenVoice V2 + local speech-to-text, ~1.5 GB), only installed when setup's question was answered "y". Without them `voice.verify` failed quietly and the profile stayed VERIFYING ("Checking…"), so "My cloned voice" (which needs READY) stayed greyed out.
- Built (ADR-0019 amendment, migration 0041): `tubeforge.ps1 install-voice-clone`; consent not started without the tools (409 `CLONE_NOT_INSTALLED`); a check that cannot run → back to CONSENT_PENDING with the reason (`check_failed`); **Record the consent again** / delete from VERIFYING; **Your recordings** player for samples, consent and the clone sample (owner only, decrypted on request, no-store, audited); **Remove this sample**; **Hear my cloned voice** (`voice.clone_preview`); **Narrate these channels in my voice** (`POST /voice-profiles/{id}/apply`); **Voice for this video** (`PUT /projects/{id}/voice`, `video_projects.voice`) then Make the voice-over again.
- Follow-up (owner: "My cloned voice is not openable"): until Ready, **Voice for this video** shows the voice's state and the next step, with **Go to My voice**.
- Follow-up: the **Use my cloned voice** box is always shown under My voice, locked with the state and next step until Ready.
- Fix (owner PC: consent check "TypeError: open() got an unexpected keyword argument 'metadata_errors'"): PyAV 14 dropped an argument faster-whisper 1.1 passes. The clone runner now reads the WAV itself (soundfile, 16 kHz mono) and gives faster-whisper an array, so PyAV is not used; `av>=11,<14` is also pinned for new installs. Only `tubeforge.ps1 update` is needed, then **Record the consent again**. Introduces no paid dependency ✔
- Fix 2 (owner PC: "OpenVoiceBaseClass.__init__() got an unexpected keyword argument 'enable_watermark'"): the pinned OpenVoice passes that keyword to a base class that rejects it. The runner now builds the converter through the base class with no watermark model. Newer torch (2.16) has no `torch.jit.script`, which OpenVoice uses, so the runner makes it a no-op. Verified here with the owner's versions (torch 2.16, numpy 2.5.5, faster-whisper 1.1.0, av 13): embed and convert run end to end with the real converter config. Speech-to-text already passed on the owner's PC. Only `update` is needed. Introduces no paid dependency ✔
- Consent remarks (owner: "add rejection/acceptance remarks"; "the code was different"): My voice shows the result box (✓/✗ code: shown vs heard; ✓/✗ voice match vs 0.75; what to do). **Record the consent again** after Not accepted keeps the samples (REJECTED → CONSENT_PENDING). The code shows in a big box while recording, with "new every time, no need to remember it". The owner asked for a fixed code (20413506); declined, because a reusable code would let a recording be replayed (ADR-0019 live consent). Introduces no paid dependency ✔
- Tests: 4 new integration tests (listen/remove, never stuck incl. the worker job without tools, preview + per video + whole channel), 4 new web tests, ps1 test. Free-tier check: local only, introduces no paid dependency ✔.

**Proposed: team roles, worker PCs and client onboarding (2026-12-26, owner request).**
- Plan: `docs/TEAM_ROLES_PLAN.md`:
  - Admin only on the owner's PC;
  - Team edition (Editor / Author / Subscriber) on worker PCs, invited by e-mail, with a licence bound to the PC and revocable;
  - channels owned by the owner, with earnings per user in the admin panel.
- **Decided 2026-12-26 (owner: "Use recommended choices"), ADR-0055:** D1 Tailscale, D2 channels in the workers' own Gmail accounts, with the owner added as Owner and approving each channel in a client portal (owner's change, same day), D3 roles as in the plan's table, D4 build as Phase 15T after Phase 15.

**Phase 15 step C1 (2026-12-26, owner: "Start step C"): one automated test from idea to scheduled private.**
- `tests/integration/test_full_pipeline.py` runs one video through every stage, the way the workers and the dashboard do:
  - approved idea → research → **Approve research** → script → **Approve script** → storyboard → pictures → narration → **Use this narration**;
  - assembly → preview render (real FFmpeg) → **Approve the cut** → **Start now** → final render → A23 quality check → packaging;
  - thumbnails, title, captions → made-for-kids and AI-label decisions → **Send to the final checks** → all 5 checks PASSED;
  - Approval Center with re-auth: private, made for kids No, AI label No, `publishAt` 2 days ahead → upload → thumbnail, captions → **SCHEDULED**.
- Every owner gate goes through the API; the worker jobs are taken from the real queue in order.
- Stand-ins only at the edges: a scripted model behind the AI Provider Gateway, a fake Wikipedia, a one-second tone for TTS, FakeYouTube for Google's upload protocol.
- It also checks what reaches YouTube: privacyStatus private, both flags explicit, publishAt as approved, the chosen title. Every input of the final video has a rights record.
- Runs in about 70 s (CI has FFmpeg).
- **C2:** the owner's real run on the test channel, guide `docs/TEST_CHANNEL_RUN.md`.
- Free-tier check: test only, introduces no paid dependency ✔.

**Gap fix (owner report 2026-12-26: "TubeForge did not apply my cloned voice" on a rendered Open Node AI video).**
- Cause: the video's narration was made in TubeForge's voice before the clone was applied to the channel. Existing takes are never replaced by themselves, and once past Voice-over there was no way back.
- Fix (ADR-0019 amendment):
  - videos at Voice-over are narrated again by themselves when the voice changes;
  - a video with its preview to review shows how many scenes speak in the old voice, with **Narrate again in my voice** (Voiceover Studio and AI Video Studio; new edge ROUGH_CUT_REVIEW → VOICEOVER);
  - applying the clone names the videos already past it.
- Tests: an integration test of the owner's case (apply → auto re-narration at Voice-over, the past video named, redo-voice, clone takes, nothing stale); a web test; the orchestrator table covers the new edge.
- Free-tier check: introduces no paid dependency ✔.

**Phase 15 step D (2026-12-26, owner: "Start step D"): the deployment guide on a clean machine.**
- **D1, CI job "Windows — clean install following the deployment guide (timed)":**
  - a fresh GitHub Windows machine follows DEPLOYMENT_GUIDE §2 from the first command, in `D:\YOUTUBE AUTOMATION SYSTEM SOFTWARE`, in Windows PowerShell 5.1;
  - it runs `get-tubeforge.ps1` → `doctor` → `setup -NonInteractive` (all downloads, web build) → `start` → `status` (all OK) → owner sign-in;
  - then `backup` → `export-key` to a "USB stick" folder → `restore-test -KeyFile` → `restore -File -KeyFile` → `status` → owner sign-in again → `stop`;
  - each step is timed in the job summary, and the job fails over 60 minutes.
  - This covers the acceptance criteria "Restore on clean install works" and "Clean-machine install < 60 min".
- **D2, DEPLOYMENT_GUIDE v1.1:** corrected against the script:
  - what you install yourself (winget: Git, uv, Node.js LTS; the EDB PostgreSQL 16 installer);
  - what setup really does: Python comes from uv; the downloads are the similarity model, FFmpeg, the brand kit and the voices, with the clone optional;
  - Gmail instead of Telegram as the first notification channel;
  - update: no automatic rollback, the backup made before the update is restored by hand;
  - uninstall by hand (there is no uninstall command); no tray icon.
- **D3, gap G5 (friendlier password prompts):** PowerShell now asks for the owner password: a star per character, paste works, the rules are said first, the reason is given when a password is refused, and it is typed twice (`tubeforge-admin check-password`). The same applies to `reset-password`. The "postgres" prompt says that paste works. `restore -NonInteractive` passes `--yes`.
- **D4, your part (optional):** follow `NEW_PC_SETUP_GUIDE.md` once on a second Windows user or a spare PC, restoring from your USB backup (roadmap demo script).
- Free-tier check: GitHub Actions on a public repository, free downloads only; introduces no paid dependency ✔.
- **Found by the first clean-install run (2026-12-26):** on a PC with only Node.js (no separate pnpm), as the guide installs it, the web pages were never built. corepack, started from the app folder, took the newest pnpm (12.31), and the web project refuses it (`ERR_PNPM_BAD_PM_VERSION`). Setup still ended "Setup complete", and the check passed too, because it only looked at exit codes.
  - Fixed: the web build runs inside `apps\web`, so corepack uses the pinned pnpm 10.28.
  - The CI job is now strict: any `[FAIL]` line fails the step, setup must print an OK line for the dashboard build, and status OK lines for "Web pages built from the installed version" and "Readiness ready".

**One-click install and easy moving (2026-12-26, owner: "automatically install and download all requirements for a new PC at once ... accept/allow one by one ... update the guide/backup step for easy shifting to another PC").**
- **`infra/windows/install-tubeforge.ps1`** does the whole NEW_PC_SETUP_GUIDE in one run:
  - STEP A1: checks Windows, memory, free space and the D: drive;
  - asks **Admin** or **team member PC**: Editor, Author and Subscriber PCs come with Phase 15T, so for now it says so and installs nothing;
  - asks **new** (C2) or **move** (C1);
  - STEP A2/A3: for every missing program it asks Y/N first, then winget installs it (Git, uv, Node.js LTS), and Windows asks to allow it;
  - PostgreSQL 16 opens in its own installer window, with the data folder and port to choose shown first, so the password never goes on a command line or into winget's log;
  - it checks the "postgres" password once, and setup, restore and db-local-only reuse it in that window only;
  - STEP B: download, doctor, setup, database local-only, start;
  - STEP C1: restore with the key file, then the media copied back; no throwaway owner account.
  - It can be run again: what is done is skipped.
- **`tubeforge.ps1 move-out -Out <folder>`** (and `tubeforge-admin move-out --out`), on the old PC: a fresh backup → its restore test → the backup and a new key file into the folder → the media folder → a "README - how to restore" note.
- **CI clean install** now runs the installer as a new PC, then move-out, then the installer again in move mode, and signs in after each.
- **NEW_PC_SETUP_GUIDE:** the installer is the easy way at the top ("ON THE OLD PC", "ON THE NEW PC"); PART A, B, C1 and C2 stay as the by-hand steps.
- **DEPLOYMENT_GUIDE §2** describes the installer and moving.
- Free-tier check: winget, Git, uv, Node.js and PostgreSQL are free; introduces no paid dependency ✔.
- **Owner follow-up (2026-12-26, "keep mentioned at time of installation: Admin (old backup PC) or the new one as Manager/Author/Editor"):**
  - The installer's first question is now "Which PC is this?": 1 = Admin brand-new, 2 = Admin moving from the old backup PC, 3 = team member PC (Editor, Author, Subscriber/Worker; a manager gets one of these roles, ADR-0055).
  - Every step shows "Installing: ...", and the end says "Installed: ...".
  - The first CI run of the installer showed Windows PowerShell 5.1 refusing an empty value in `ValidateSet`, which broke every parameter. The choices are now checked in the script.

### Fix — "The TubeForge backend is not responding" (owner report 2026-12-26)
- **What the owner saw:** the dashboard loaded but showed only "The TubeForge backend is not responding. Data may be out of date." and Retry.
- **What that means:** the page comes from the API, so the API was running. The sign-in check (`/auth/me`) failed, and it fails when the database does not answer.
- **Likely causes:**
  - the PostgreSQL service did not start after a restart;
  - or it listens only on `::1`. Step B's `db-local-only` set `listen_addresses = 'localhost'`, and on some Windows PCs "localhost" is only ::1, while TubeForge connects to 127.0.0.1.
- **Fixes:**
  - **New `tubeforge.ps1 repair-db`:**
    - checks port 127.0.0.1:5432;
    - starts a stopped PostgreSQL service and sets it to start with Windows (Windows asks to allow it);
    - if the database answers only on ::1, sets `listen_addresses = '127.0.0.1'` (one "postgres" password) and restarts PostgreSQL.
  - `start`, `setup` and `update` run the repair first when the port does not answer.
  - `status` and `doctor` show a Database line.
  - `db-local-only` now sets `'127.0.0.1'` itself.
- **CI clean install:** stops PostgreSQL; `start` must bring it back, and the owner signs in again.
- Free-tier check: introduces no paid dependency ✔

**Phase 15 step E (2026-12-27, owner: "Start step E" / "move forward"): performance on H-LITE.**
- **E1, measured on Windows:** the CI clean-install job (GitHub's Windows Server, 4 CPU threads) now records, in its job summary:
  - memory at rest, 30 s after start: API + 2 workers **398 MB**, PostgreSQL **393 MB**, together **791 MB** (NFR-PERF-01 target ≤ 1.5 GB ✔);
  - signed-in answers through the real API: 26–38 ms for the dashboard, channels, projects, pipeline, notifications and audit log;
  - `tubeforge.ps1 benchmark`, its own step (not counted in the 60-minute install time): a 10-minute video takes about 5 min to preview, 23 min to finish at 1080p, 1 min to check, and 8 min to narrate.
- **E2, page speed with a busy database:** `tests/integration/test_page_speed.py` fills 6 channels, 600 videos, 4,000 audit rows, 3,000 notifications and 4,000 AI runs, then times 32 dashboard lists. The limit is 0.6 s, so a PC 3× slower still meets NFR-PERF-03 (< 2 s). On GitHub's Windows machine `/pipeline` took 0.87 s: it asked the database once per video for that video's latest job (600 queries). It now asks once for all of them (`latest_jobs`, PostgreSQL DISTINCT ON): 259 → 58 ms on the build machine, and now the slowest page is about 70 ms.
- **E3, a usable PC while rendering:** `tubeforge.ps1 start` runs the heavy worker (renders, voices, quality check) at below-normal priority; FFmpeg and the voice programs inherit it. `status` shows "below-normal priority".
- **E4, numbers updated:** VIDEO_PRODUCTION_SPEC §11 (Windows table), TECH_STACK_EVALUATION (measured idle footprint), RISK_REGISTER R07 (mitigated, owner-PC benchmark pending), BUILD_TRACKER.
- Free-tier check: introduces no paid dependency ✔.

## Phase 15 report — 2026-12-27 (TESTING_AND_QA §7)

1. **Modules implemented:**
   - A: backups, key file, restore test and restore, Settings › Backups, backup folders.
   - B: threat-model review, with 0 critical and 0 high findings open.
   - C1: one automated test from idea to scheduled private.
   - D: the clean Windows install checked in CI; the one-click installer `install-tubeforge.ps1`; `move-out`; friendlier password prompts (G5); `repair-db`.
   - E: performance.
   - Owner-reported fixes along the way: the voice-clone pipeline; "backend is not responding".
2. **Files created/modified (main):**
   - API: `apps/api/tubeforge/{backup,backup_cli,admin}.py`.
   - Windows: `infra/windows/{tubeforge,install-tubeforge,get-tubeforge}.ps1`.
   - CI: `.github/workflows/ci.yml` (clean-install job).
   - Tests: `tests/integration/{test_backups,test_full_pipeline,test_page_speed}.py`, `tests/unit/{test_windows_installer,test_windows_script,test_admin_password}.py`.
   - Docs: DEPLOYMENT_GUIDE v1.1, NEW_PC_SETUP_GUIDE, TEST_CHANNEL_RUN, VIDEO_PRODUCTION_SPEC §11, TECH_STACK_EVALUATION, RISK_REGISTER, ADR-0054 (+ amendment), ADR-0055.
3. **Database changes (with downgrades):** 0039 (backups), 0040 (backup copies and folders), 0041 (voice recordings, voice for a channel or video). Step E changes none.
4. **APIs implemented:**
   - `GET/POST /system/backups`, restore test, key export, backup folders.
   - Voice-profile listen, remove and record-again.
   - CLI: `tubeforge-admin check-password` and `move-out`.
   - `tubeforge.ps1` commands: `move-out`, `repair-db`, `db-local-only`, `install-voice-clone`, `allow-restore-test`.
5. **Agents:** none new. A30 now warns about a missing backup or restore test.
6. **Tests executed:**
   - Python full suite (unit + integration, real PostgreSQL 16): **1152 passed**, 477 subtests, 0 failed.
   - On Windows: CI's clean install finishes in 3.5 minutes (target < 60). The same job checks restore from a backup and key file, moving to a new PC, a stopped database repaired by `start`, and the benchmark.
   - Each pull request also runs: web unit, build and e2e; gitleaks; and the Windows path-with-spaces smoke test.
7. **Free-tier services used:** none new. Everything runs locally (PostgreSQL tools, FFmpeg, local voices) or on GitHub's free CI.
8. **Resource consumption (Windows, measured):**
   - idle **791 MB** (target ≤ 1.5 GB);
   - pages 26–38 ms (target < 2 s);
   - final 1080p render 0.43× real time on 4 threads (a 10-minute video in about 23 min); narration 1.23× real time;
   - one heavy job at a time, at below-normal priority.
   - Each backup is about the size of the database; 14 daily and 8 weekly copies are kept.
9. **Known limitations:**
   - The numbers come from GitHub's machine, not your PC.
   - The real upload is proved only by your test-channel run (C2).
   - Team PCs (Editor / Author / Subscriber) arrive in Phase 15T.
   - Restore needs the key file and its passphrase: without them the sealed secrets cannot be opened (by design).
10. **Remaining tasks (yours):**
    - C2: one video from idea to scheduled private on the test channel (`docs/TEST_CHANNEL_RUN.md`).
    - The key file to a USB stick, and Test restore once.
    - `tubeforge.ps1 benchmark` once; send the table.
    - Optional: move-out plus the installer on a spare PC.
    - Then reply "approved".
    - Next: Phase 15S (sound library) or 15T (team PCs); your choice.
11. **Demo script:**
    1. `tubeforge.ps1 backup`.
    2. Settings › Backups › download the key file to a USB stick › **Test restore** (green).
    3. `tubeforge.ps1 benchmark`: send the table.
    4. The C2 run (`docs/TEST_CHANNEL_RUN.md`).
    5. Optional: `tubeforge.ps1 move-out -Out E:\TubeForge move`, then the installer on a second Windows user ("2 = ADMIN PC, moving from my OLD PC").

Free-tier check: introduces no paid dependency ✔.

**Phase 15 approved 2026-12-27 (owner: "approved, 15S")**: the key file is on a USB stick, and the owner's benchmark was received. Still open: Test restore, and the C2 test-channel run. Next: Phase 15S.

**Fix (owner report 2026-12-27): the final video waited for ever: "Waiting for free memory: 670 MB free, 2500 MB needed. Close other programs."**
- Cause: the RAM guard asked for 2.5 GB free for a 1080p final. That was a guess; an 8 GB PC with Edge and TubeForge running rarely has it. The owner's own benchmark rendered the same 1080p final with 877 MB free.
- Measured: a 1080p final's FFmpeg peaks at about 1.1 GB.
- Fix:
  - The need is now 1.2 GB (1080p final), 900 MB (720p) and 600 MB (preview).
  - A render short of memory checks again every 5 minutes for at most 20 minutes, then starts anyway (slower while memory is short). The message says when.
- Owner benchmark (8 GB PC): final 0.17× real time (a 10-minute video ≈ 60 min). Recorded in VIDEO_PRODUCTION_SPEC §11 and RISK_REGISTER R07.
- Test: `test_a_render_short_of_memory_starts_anyway_after_20_minutes`. Free-tier check: introduces no paid dependency ✔.

**Fix (owner report 2026-12-27): "there is no delete button after selection/approval of rendered video, to delete/remove old rendering video".**
- Every old render now has **Delete**, in the Render Manager and in Video Studio. It asks first; its video file is removed from the disk (unless another file record shares it) and the render is hidden from the lists. The row is kept for the history and the audit log (`render.deleted`, with the bytes freed).
- Kept, with the reason shown: the project's final video; the preview waiting for your review; a render still running or waiting (cancel it first).
- `DELETE /renders/{id}`; `RenderOut.can_delete` / `delete_blocked`; migration 0042 (`render_jobs.deleted_at`, with downgrade).
- Tests: 2 integration tests (delete frees the file and hides the render; the final, a running render and the review preview are kept) and a web test (asks, deletes, never offered for the final). Free-tier check: introduces no paid dependency ✔.

## Phase 15S — Sound library: music moods, nature and ambience sounds (started 2026-12-27, owner: "approved, 15S")

**Plan** (roadmap Phase 15S; everything TubeForge-made by synthesis, offline, no samples or models, so it is TubeForge's own work: SYSTEM_GENERATED, commercial use OK; real recordings only as the owner's own licensed imports):
- **S1, music moods:** grow the 5 moods to about 16 (Fear/Horror, Happy, Sad, Epic, Mystery, Action, Romantic, Relaxing/Meditation, Playful, Luxury, Tech, Motivational, and the 5 existing). Each has 3 variations, which change the tempo, voicing, octave and an arpeggio or bell layer. Library page: make any mood and variation; listen.
- **S2, nature and ambience sounds,** each a separate `AUDIO_SFX` item, loop-friendly: forest, jungle, birds (morning songbirds, sparrows' chirps, owl at night), insects/crickets, wind in trees, waterfall, river, rain, thunder, ocean waves, campfire and night.
  - Imported recordings (CC0, YouTube Audio Library, your own) keep a rights record, like music.
- **S3, layers:** a video has one music bed plus up to 3 ambience layers, for the whole video or for given scenes. Each layer has its own volume, and every layer ducks under the narration. The timeline gets a `layer` (music or ambience) on its music-track clips; the mixer already mixes several clips with their own start, volume, loop and fades.
- **S4, automatic choice:**
  - Each channel gets a sound style: a mood and default ambience, chosen from the blueprint's niche and tone by local rules.
  - Each scene gets ambience from its script words (rain, forest, sea, night, fire …), using local keyword rules. No AI is needed; any later AI step goes through the gateway.
  - The owner can change all of this.
- **S5, sound studio per video:** listen to each layer, add or remove a layer for the whole video or per scene, set volumes, and hear a 20-second preview mix.
- Tests for each step; docs (VIDEO_PRODUCTION_SPEC §7, FRONTEND_SPECIFICATION, BUILD_TRACKER).
- Free-tier check: introduces no paid dependency ✔.

**Step S1 done (2026-12-27):**
- `tubeforge_media.music` has 17 moods, each in 3 variations; some moods add a plucked arpeggio or bells.
- The variation is chosen with `POST /music/beds`; the job `media.music_bed` takes it and stores it in the lineage.
- The Voiceover Studio's music card has a Variation picker.
- Tests:
  - unit: every mood × variation (−18 dBFS, fades, deterministic);
  - integration: job arguments, and an invalid variation is refused;
  - web: Fear / horror, variation 3.
- Free-tier check: introduces no paid dependency ✔.

**Step S2 done (2026-12-27):**
- **Generator:** `tubeforge_media.ambience` makes 15 nature and ambience sounds by synthesis, each looping without a seam at about −24 dBFS. It also has `suggest(text)` for step S4.
- **Job:** `media.ambience` stores a sound as `AUDIO_SFX` with SYSTEM_GENERATED rights.
- **API:** `GET /ambience`, `POST /ambience/make`, and `POST /ambience` (import with its licence). Music and ambience share the licence table and the file reader.
- **Web:** the Voiceover Studio has a card "Nature and ambience sounds".
- **Tests:**
  - unit: each sound's level, seam and determinism, sounds that differ, and scene-word suggestions;
  - integration: the job, rights, the import checks, and music kept separate;
  - web: make, then import with a licence.
- Free-tier check: introduces no paid dependency ✔.

**Step S3 done (2026-12-27):**
- **Migration 0043:** `video_projects.ambience`, plus `channels.sound_style` for step S4.
- **Timeline:** `AudioClip.layer` (`music` or `ambience`); `relayout` places a scene's layer on its scene with fades; the asset checks are per layer.
- **Assembly:** `music_clips`, `ambience_clips` and `sound_clips`, plus `apply_sounds`, which puts a changed sound on the current cut as a new version and preview, outside A17's edit operations.
- **API:** `GET/PUT /projects/{id}/ambience`. `PUT /projects/{id}/music` now also updates an existing cut.
- **Tests (integration):** a real preview render with a whole-video layer and a one-scene layer; the review goes back to assembly; a music change reaches the cut; the licence and scene checks.
- Free-tier check: introduces no paid dependency ✔.

**Steps S4 and S5 done (2026-12-27):**
- **S4:** `tubeforge_agents.sound_style`:
  - `suggest_style` picks a mood with niche-first keyword rules and ambience from the channel's words;
  - `auto_sounds` runs in `run_assembly` and reuses or makes TubeForge sounds;
  - per-scene picks come from the scene's words; the owner's own choice is never replaced.
- **S4 API:** `GET/PUT /channels/{id}/sound-style` (`channel.manage`). Project music and layers now carry `auto`, and `GET /projects/{id}/ambience` lists the scenes with their suggestions.
- **S5:** the Voiceover Studio has a "Sound studio for this video" card (layers, players, volumes, per-scene add, suggestions, save to the cut) and a "How this channel sounds" card.
- **Tests:**
  - unit: style rules (the niche decides first) and per-scene picks;
  - integration: a style suggested from the blueprint, the automatic choice at assembly, library sounds reused, the owner's choice kept;
  - web: the sound studio and the sound style;
  - the e2e fixtures cover the new calls.
- **The plan's "20-second preview mix":** the video's own new preview (made after Save) is used instead, so the owner hears the real mix.
- Free-tier check: introduces no paid dependency ✔.

## Phase 15S report — 2026-12-27
1. **Modules implemented:**
   - S1: music moods (17 moods × 3 variations);
   - S2: nature and ambience sounds (15, each a separate `AUDIO_SFX`, import with licence);
   - S3: layers per video or per scene, ducked under the narration;
   - S4: automatic choice from the channel's sound style (local rules);
   - S5: the sound studio and the channel sound-style card (Voiceover Studio).
2. **Files:**
   - created: `workers/tubeforge_media/ambience.py`, `workers/tubeforge_agents/sound_style.py`, `apps/api/tubeforge/api/v1/ambience.py`, `apps/web/src/pages/content/AmbienceSection.tsx`, `apps/web/src/pages/content/SoundStudio.tsx`, migration `0043_sound_layers.py`, and the tests `test_ambience.py`, `test_sound_style.py`, `test_ambience_api.py`, `test_sound_layers.py`;
   - modified: `music.py` (media and API), `timeline.py` (`layer`, relayout, checks), `assembly.py` (sound clips, `apply_sounds`, auto sounds), worker jobs, `VoicePage`, i18n, mocks, e2e fixtures, the specs and the tracker.
3. **Database:** migration 0043 adds `video_projects.ambience` jsonb and `channels.sound_style` jsonb, with a downgrade. `schema_v1.sql` was regenerated.
4. **APIs:**
   - `POST /music/beds` now takes `variation`;
   - `GET/POST /ambience`, `POST /ambience/make`;
   - `GET/PUT /projects/{id}/ambience`;
   - `GET/PUT /channels/{id}/sound-style`;
   - `PUT /projects/{id}/music` now also updates an existing cut (`cut_version`).
   - New jobs: `media.ambience`.
5. **Agents:** no new agent. A16 assembly applies the sound style. A17 cannot change sounds, because sounds are not among its edit operations.
6. **Tests:**
   - Python full suite: 1226 passed, 485 subtests, 0 failures (23 min 43 s), including a real FFmpeg preview render with layers;
   - web: 179 passed;
   - ruff, mypy (234 files), eslint, tsc, `api:check`, traceability and gitleaks are all clean.
7. **Free-tier services:** none new. All sounds are TubeForge-made by synthesis, or the owner's licensed imports. Introduces no paid dependency ✔.
8. **Resources:**
   - making a sound takes under 0.5 s per 60 s, and a music bed about 0.4 s per 90 s;
   - a 60 s sound is about 2.6 MB (22.05 kHz mono WAV);
   - each layer adds one FFmpeg audio input to a render (small next to the video).
9. **Known limitations:**
   - synthesised sounds are stylised, not field recordings; real animal calls need the owner's imports;
   - the mix is heard through the video's new preview (made after Save), not a separate 20-second mix;
   - sound-style rules are English keywords.
10. **Remaining:**
    - Owner: pick a sound style per channel and import any real recordings.
    - Then Phase 15T (team edition).
11. **Demo script:**
    1. Update, then open a video's Voiceover Studio.
    2. In **How this channel sounds**, press Use the suggestion, then Save.
    3. In **Nature and ambience sounds**, press Make this sound (e.g. Rain).
    4. In **Sound studio for this video**, add Rain for the whole video, or press a scene's suggestion, set the volume, and press **Save the sounds**.
    5. On an edited video a new preview is made: listen in the Video Studio.

## Fix 2026-12-27: a video stayed at editing and did not move on (owner report)
- **Cause:** when a cut came out the same as one already previewed (assembled again after *Request changes*, or the same sounds saved again), no new preview was rendered. Nothing then moved the video to the rough-cut review, so it waited at editing for ever.
- **Fix:** `request_proxy` sends that preview to the review at once, and a deleted preview is rendered again.
- **Every other way a video could wait for ever between editing and packaging** is now handled by `rendering.recover`, run every 2 minutes with the reconciler:
  - a render or check whose worker stopped (PC restart, sleep) runs again;
  - a render, quality check or after-check step whose job was lost is queued again;
  - a video already stuck at editing with its preview goes on to the review.
- **Tests:** `tests/integration/test_stuck_pipeline.py`, 7 tests. Each stuck case is reproduced first; the same-cut test fails without the fix.
- **Docs:** WORKFLOW_STATE_MACHINE (Reconciler).
- Free-tier check: introduces no paid dependency ✔.

## Phase 15T step T1 — roles and permission checks on one PC (2026-12-27)
- **Plan:** roles in the permission table and migration 0044; a `user_channels` table; one central channel filter for team members; a local Users API; Settings › Users and roles; tests for every role on every route.
- **Built:**
  - roles Editor, Author, Subscriber / Worker as in TEAM_ROLES_PLAN §2 (OAUTH_SECURITY §3 "As built");
  - `user_channels` (DATABASE_SCHEMA): the channels each person works on; a channel a person makes is theirs at once;
  - `tubeforge/auth/scope.py`: every database read in a team member's request leaves out other channels, so their pages, lists and commands see only their channels (404 for anything else);
  - `GET/POST /users`, `PATCH /users/{id}`, `POST /users/{id}/remove` (password re-entry; the Admin account cannot be changed there);
  - web: Settings › **Users and roles**; team members see only their own sign-in settings and no admin pages.
- **Choice (in line with TEAM_ROLES_PLAN §2):** Authors and Subscribers approve the making steps (research, script, rough cut) on their own channels, so they can make a video from start to end. Only an Editor or the Admin approves the upload and publishing.
- **Known limits until the next steps:**
  - everyone signs in on this PC; e-mail invitations come in T3 and worker PCs in T2/T4;
  - draft blueprints not yet tied to a channel and niche research results are visible to every team member;
  - "own PC" rights for Editors (provider keys, backups) come with the worker PCs (T2).
- **Tests:** `tests/integration/test_team_roles.py`: the Users API; channel isolation; and Editor, Author and Subscriber against every route (403 without the permission, never 403 on a page they may read). `tests/unit/test_schema_and_seeds.py`: the role hierarchy. Web: `src/pages/users.test.tsx`.
- Free-tier check: introduces no paid dependency ✔.

## Phase 15T step T2 — Admin key, PC licences, `setup -Edition team` (2026-12-27)
- **Plan:** the Admin key; this PC's code; signed licences; a locked worker PC that opens only with its own licence; licences in Settings › Users; `setup -Edition team`; tests.
- **Built** (OAUTH_SECURITY §3.1, ADR-0055 amendment 2026-12-27):
  - **Admin key** (`tubeforge-admin init-admin-key`, run by setup on your PC): sealed with the master key, so it is in every backup;
  - **PC code** (`tubeforge.ps1 pc-code`): from the PC's Windows ID, system disk serial and CPU ID;
  - **licences:** Settings › Users and roles › *person* › **PC licences**: type their PC's code, pick an end date, **Make the licence**, then copy it or download `<name>.tflicence`. One person, one PC: a new licence replaces the earlier ones. **Revoke** is recorded now and reaches the PC in T4;
  - **Team edition** (`tubeforge.ps1 setup -Edition team`, kept in `config\tubeforge.toml`):
    - no Admin account, users or licence pages;
    - the dashboard is locked until the licence for this PC is pasted in;
    - a licence copied to another PC, changed, ended or signed by another Admin does not open it;
    - only the licence holder signs in, with the rights of their licence's role;
  - migration 0045 (`team_admin_key`, `licences`, `installed_licence`).
- **Not yet (later steps):**
  - e-mailed invitations and one-time codes (T3);
  - revocation and the daily check-in, and the 7-day offline lock (T4);
  - channels given to a Subscriber arriving on their PC (T5).
- **D-17 decided (owner, 2026-12-27):** every team member enters their own free AI keys (their own Gmail) on their own PC; Authors and Subscribers now have that right too. The Admin's keys are never shared; the Admin issues only the PC licence.
- **Tests:**
  - `tests/unit/test_team_licence.py` (PC code; signing and checking; changed, foreign, other PC and ended licences);
  - `tests/integration/test_team_licences.py` (the Admin side; the locked worker PC; activation; a copied, ended or foreign licence; rights on a worker PC);
  - web: `src/pages/users.test.tsx`.
- Free-tier check: introduces no paid dependency ✔ (`cryptography` Ed25519 is already in use).

### Saved authorization keys (owner request, 2026-12-27)
- **Built:**
  - every PC licence (the authorization key for an Editor, Author or Subscriber/Worker) is generated by TubeForge from the person's Gmail, role and PC code;
  - it is saved in full on the Admin PC, locked with the master key (migration 0046);
  - **Show key** in Settings › Users and roles › PC licences shows it again for copy or download. It needs your password, and each view is recorded in the audit log (`licence.key_shown`);
  - licences made before this update have no saved key: make a new one for that PC.
- **Next (T3):** the PC code arrives with the invitation, so the key is made without typing the code.
- Tests: `tests/integration/test_team_licences.py`, `src/pages/users.test.tsx`.
- Free-tier check: introduces no paid dependency ✔.

### Only the owner's PC is an Admin PC (owner decision 2026-12-27)
- **Plan approved** (steps 1-4; private repository "later"):
  1. pin the owner's Admin key;
  2. a new Admin PC only from the owner's backup and key file;
  3. new users get a team member PC;
  4. update the install guides.
- **Built:**
  - **the owner's key is pinned** (`19F3-BF81-300C-2FE0`, `tubeforge/team/admin_pin.py`). An Admin-edition copy without it stays locked: "This is not the Admin PC" (423 `NO_ADMIN_KEY` / `NOT_THE_ADMIN_PC`);
  - **no new Admin key on a new PC:** setup stops with "this PC cannot become an Admin PC". During a move the key comes back with the restore (backup + USB key file + passphrase). A restore of an older backup keeps this PC's own key; restore is refused on a team member PC;
  - **installer:** "Which PC is this?" now offers only 1 = TEAM MEMBER PC (installs the Team edition) and 2 = ADMIN PC (owner only), moving from my old PC;
  - **guides, two separate files (owner request 2026-12-27):** `docs/ADMIN_PC_GUIDE.md` (C1: back up the old PC, set up the new empty PC from the backup, give team members licences) and `docs/TEAM_MEMBER_PC_GUIDE.md` (C2: install, send the PC code, paste the licence, own AI keys). Setup copies them to `D:\...\Guides` (the Admin guide on the Admin PC only); `NEW_PC_SETUP_GUIDE.md` is now an index; DEPLOYMENT_GUIDE §2 updated;
  - CI and tests set `TUBEFORGE_CI_UNPINNED=1` for their throwaway keys.
- **Owner's part:** after updating, run `tubeforge.ps1 move-out -Out "E:\TubeForge move"` once more, so the USB stick has a backup that carries the Admin key (backups made before the T2 update do not).
- **Honest limit:** the code is public; a programmer can remove the pin and run a separate copy with nothing of yours. Making the repository private is decided "later".
- Tests: `tests/unit/test_admin_pin.py`, `tests/integration/test_team_licences.py`, `tests/unit/test_windows_installer.py`, `src/pages/users.test.tsx`.
- Free-tier check: introduces no paid dependency ✔.

### T2c — New Admin PCs (C3) by Admin licence, own name and logo (owner decision D-18, 2026-12-27)
- **Plan:** an Admin licence made only on the owner's PC opens a separate, empty Admin PC (white label or a second business); a Settings card for it (owner asked: "make/build card for section in setting"); its own name and logo; a third installer and guide.
- **Built:**
  - **database (migration 0047):** `admin_licences` (owner's PC, sealed full text, always an end date), `installed_admin_licence` (the new PC), `system_settings.brand_name/brand_logo/brand_logo_type`;
  - **Admin licences** (`tubeforge/team/admin_licence.py`): `TFA1.` text signed with the owner's pinned key; it opens a PC only if the owner signed it, for that PC's code, before its end date. Activation makes the PC's own Admin key and Admin account; a renewal keeps the password; a move needs a new Admin licence for the new PC's code;
  - **only the owner's PC makes them** (D-18 c): a new Admin PC answers 403 `ONLY_OWNER_PC`;
  - **Settings › Admin licences (new Admin PCs)** card: make (name, Gmail, PC code, 30 days–2 years, optional brand name), copy or download `.tfadmin`, show again (password first), revoke;
  - **Settings › Name and logo** card: own name and logo instead of "TubeForge" in the sidebar, top bar and sign-in screens; team licences signed there carry them to the team member PCs;
  - **locked screen:** a locked Admin-edition PC shows its PC code and takes the Admin licence;
  - **installer and guide:** `infra/windows/install-new-admin-pc.ps1`, menu choice 3 in `install-tubeforge.ps1`, `docs/NEW_ADMIN_PC_GUIDE.md` (C3; copied to the Guides folder on every Admin PC), PART E in the Admin PC guide, index updated;
  - `init-admin-key` and `restore` understand a new Admin PC (an update there does not stop; a restore on another PC asks for a new Admin licence).
- **Owner's part:** none needed now. When you have a new Admin: send them the C3 guide, then make their Admin licence in Settings › Admin licences.
- **Honest limit:** as for the rest of T2: the code is public; revocation reaches a PC only with the T4 check-in, so the end date is what stops it until then.
- Tests: `tests/integration/test_admin_licences.py` (4), `tests/unit/test_route_permissions.py`, `tests/unit/test_windows_installer.py`, `tests/unit/test_windows_script.py`, `src/pages/users.test.tsx` (4 new).
- Free-tier check: introduces no paid dependency ✔.

### T3 — Invitations by e-mail (2026-12-28, owner: "Approve T3 plan")
- **Plan (approved):** invite by name, Gmail, role and channels; a one-time code (7 days); the e-mail is shown first and sent only when the owner presses Send; the member's PC makes a reply code (invitation + PC code); pasting it makes the licence with no PC code typed; T4 later carries the codes by itself.
- **Built:**
  - **database (migration 0048):** `invitations` (code sealed with the master key + SHA-256, 7-day end, sent / accepted / cancelled, the PC name, the licence it made);
  - **codes** (`tubeforge/team/invite.py`): `TFI-XXXX-XXXX-XXXX-XXXX` (80 random bits; O/0 and I/L/1 read the same) and the reply code `TFR1.` (code + PC code + cleaned PC name);
  - **API** (`api/v1/invitations.py`): `/invitations` (make, show, send, cancel, accept), `/licences/{id}/send`, and `POST /team/reply-code` on a member PC; the licence signing is one shared helper for both ways in;
  - **sending:** from the owner's working Gmail sender to the person, only on the owner's press; each send or failure is in the audit log; without a working Gmail the card says where to connect one, and the e-mail can be copied instead;
  - **Settings › Invitations (team member PCs)** card: form, code and e-mail preview, Send, the reply-code paste, the licence with Send / Copy / Download, the list with status;
  - **PC licences dialog:** "Send by e-mail";
  - **locked member PC:** "I have an invitation code" → "Make my reply code" → "Copy the reply code";
  - **guides:** Admin PC guide PART D (invitation way first, by-hand way kept); team member guide STEP 1, STEP 3 (reply code) and STEP 3B (PC code).
- **Owner's part:** to send invitations from TubeForge, a Gmail connected in Notification Center › Channels › E-mail (already done if your alerts arrive by Gmail). Otherwise copy the e-mail and send it yourself.
- **Not yet (T4):** the reply code and the licence still travel by e-mail or message; T4 (Tailscale) carries them by itself and adds the check-in that makes revocation reach the PC.
- Tests: `tests/unit/test_invite_codes.py` (4), `tests/integration/test_invitations.py` (3), `tests/unit/test_route_permissions.py`, `src/pages/users.test.tsx` (3 new).
- Free-tier check: introduces no paid dependency ✔ (Gmail API sending is free).

### T4 — Team hub over Tailscale (2026-12-28, owner: "Approve T4 plan")
- **Plan (approved):** a separate small hub on the Admin PC, only on its Tailscale address (port 8766, never the dashboard; ADR-0055 amendment); a reply through the hub waits for the Admin's press, then the member PC fetches its licence; signed check-ins (ACTIVE / REVOKED / EXPIRED, signed with the Admin key); REVOKED and 7 days offline lock the PC (only licences that name a hub); counts only; Settings › Team hub card; last seen and version in PC licences; `install-tailscale`, a firewall command, `start` runs the hub.
- **Built:**
  - **database (migration 0049):** hub on/off and address; licences gain the PC key, last seen, version and counts; invitations gain the hub reply; on a member PC its own key (`team_pc_key`) and the waiting join (`hub_join`); `installed_licence` gains the hub, check-in times, the last problem and revoked;
  - **protocol** (`tubeforge/team/hub.py`): Tailscale-only addresses (100.64.0.0/10, fd7a:115c:a1e0::/48, `*.ts.net` names that resolve inside them), Ed25519 signatures over every field, ±15-minute times, `tailscale ip -4` (argv list) to find this PC's address, a client with no proxy and small answers;
  - **hub** (`tubeforge/hub_app.py`, `team/hub_server.py`, `tubeforge-hub`): four routes, Tailscale callers only, 64 KB bodies, 60 a minute; refuses to listen anywhere but this PC's Tailscale address; off unless turned on;
  - **member PC** (`team/hub_member.py`): "Send my reply" (code + hub address), the licence fetch, the check-in at activation and every 6 hours (job `team.hub`, every 10 minutes), the lock rules in `team/pc.py`;
  - **API:** `GET/PUT /team/hub` (Admin, password again to change), `POST /invitations/{id}/approve` ("Make their licence"), public on a locked member PC `POST /team/hub-join` and `/team/hub-check`; licences show last seen, version and counts; invitations show REPLIED; a "Team member waiting for their licence" notification;
  - **web:** Settings › Team hub card; Invitations "Waiting for you" + Make their licence; PC licences "Last check-in …"; the member lock screen: hub address + Send my reply, the waiting panel with Check now, the licence filled in when it arrives, and Check now on a 7-day or revoked lock;
  - **Windows:** `tubeforge.ps1 install-tailscale` (winget, asks Y/N), `hub-firewall` (Tailscale adapter and addresses only, port 8766), `start`/`status`/`stop` handle the hub (Admin PC only; it says why when it is off);
  - **invitation e-mail:** with the hub on, it carries the hub address and the Tailscale step (the reply-code way stays as a fallback);
  - **guides:** Admin PC guide PART D2 (Team hub), team member guide STEP 3 (the hub way first) and STEP 6 (check-in and the 7-day lock).
- **Owner's part:** a free Tailscale account (Personal plan); install it on this PC (`tubeforge.ps1 install-tailscale`), sign in, run `hub-firewall` once, turn the hub on in Settings › Team hub, `tubeforge.ps1 start`; share the Tailscale network with each team member.
- Tests: `tests/unit/test_team_hub_protocol.py` (6 + parametrized), `tests/integration/test_team_hub.py` (3: the whole way with revoke, the 7-day lock and reopen, unsigned / stale / outside callers), `tests/unit/test_windows_script.py` (1 new), `tests/unit/test_route_permissions.py`, `src/pages/teamHub.test.tsx` (4).
- Free-tier check: introduces no paid dependency ✔ (Tailscale Personal is free; no paid plan is ever chosen).

### Long lists fold after 6 rows (2026-12-28, owner: "the backup history is not foldable … must be foldable after 5–7 entries")
- One shared helper (`apps/web/src/components/Fold.tsx`): the first 6 rows, then "Show N more (all M)" and "Show fewer".
- Applied to every table (`DataTable`) and to the backup history, sessions, users, PC licences, Admin licences, invitations, notification deliveries, the approval queue and the policy audit list.
- Test: `src/pages/backups.test.tsx` (a 10-row history shows 6, then 10, then 6).
- Free-tier check: introduces no paid dependency ✔.

### Animated 3D card icons (2026-12-28, owner: "a 3D animation card section for every internal section under Settings and in other places"; chose "Animated 3D icon")
- `apps/web/src/components/Icon3D.tsx`: 20 own-drawn 3D-style icons (glossy tile, depth, shadow) with gentle motion; every titled card picks one from its title's words, so every Settings section and every other page's cards get one.
- Motion stops for people who turn on *reduce motion* in Windows; icons are hidden from screen readers.
- Test: `src/components/icon3d.test.tsx`. The Overview and Trending screenshot baselines are refreshed by CI.
- Free-tier check: introduces no paid dependency ✔ (own artwork, no download).

### T5 — Client portals and earnings (2026-12-28, owner: "Approve T5 plan")
From TEAM_ROLES_PLAN §5 (decision D2). Two PRs' worth of work in one branch: T5a backend, T5b web and docs.
- **Worker PC — client portal (Settings › Client portal):** the member connects their own Gmail channel (the existing Connect flow), then presses **Send for approval**. The request goes to the Admin PC through the hub (new signed route `/hub/v1/channel-request`). Until approved, the channel can prepare videos but **every upload is refused** (new guard `CHANNEL_NOT_APPROVED`, team edition only).
- **Admin PC — Users › *person* › Client portal:** pending, approved and removed channels; a notification when one waits.
  - **Approve** needs the channel connected on the Admin PC with the owner's own YouTube sign-in (choose that channel in Google's account picker). That proves the owner's account can manage it.
  - Honest limit: YouTube's API cannot tell Owner from Manager, so Approve also asks the owner to tick "I am an Owner of this channel" (checked in YouTube › Settings › Permissions).
  - **Reject** and **Remove** (a removed channel stops uploading at the member's next check-in).
- **Back to the worker:** the signed check-in answer carries the approved channel list, so approval and removal reach the member's PC within 6 hours (or at once with "Check now").
- **Earnings (Admin PC only):** a new optional permission, *YouTube Analytics monetary read-only* (`yt-analytics-monetary.readonly`), asked only when the owner ticks "Read earnings" while connecting a co-owned channel. The daily analytics job then adds estimated revenue for those channels. Earnings exist only for channels in the YouTube Partner Program; others show "not monetised".
- **Person's profile (Users › *person*):** client portal channels with status, views, watch time and subscribers; estimated earnings for today, this month and lifetime, plus the person's total; their PC, last check-in and version; work numbers from the member's report (videos made, approved, published per channel).
- **Data:** migration 0050: a `channel_requests` table (member, channel, status PENDING/APPROVED/REJECTED/REMOVED, owner tick, who and when) and `channels.portal_status` on member PCs.
- **Docs:** ADR-0055 amendment (the monetary permission, opt-in, Admin PC only), OAUTH_SECURITY scope table, both PC guides (the member adds the owner as Owner; the owner adds the member's Gmail as a test user), BUILD_TRACKER T5.
- **Free-tier check:** YouTube Analytics API is free within its quota; introduces no paid dependency ✔.
- **Owner's part (when T5 is merged):** add each member's Gmail as a test user of your Google client; each member invites your Google account as **Owner** in YouTube; on the Admin PC connect each channel with your own sign-in and tick "Read earnings".
- **Built (2026-12-28):** migration 0050; hub route `/hub/v1/channel`; signed answers carry the portal statuses; preflight I-13 `REFUSED_PORTAL`; OAuth feature `earnings` (Admin PC only) and `estimatedRevenue` in the daily snapshots (a 403 from a non-partner channel is skipped); the member report adds videos made/approved/published per channel; API `api/v1/portal.py`; web `pages/ClientPortal.tsx` (member card, Admin queue card, person dialog); notification `team.channel_waiting`.
- **Honest limits:** YouTube's API cannot tell an Owner from a Manager (hence the tick). Earnings start from the day TubeForge began reading them (the first fetch backfills 28 days). A member PC without a hub licence cannot send a channel, so it cannot upload.
- **Tests:** `tests/integration/test_client_portal.py` (send → notify → tick → approve → check-in → profile numbers and earnings → earnings refused on a member PC → remove → resend; connect-first and reject), `test_youtube_core.py` I-13, `test_analytics.py` earnings, `src/pages/clientPortal.test.tsx` (4).
- **Docs:** ADR-0055 amendment, OAUTH_SECURITY scope row (D-8 changed 2026-12-26 in every doc that said "not requested"), BACKEND and FRONTEND spec rows, TEAM_ROLES_PLAN §5, ADMIN_PC_GUIDE PART D3, TEAM_MEMBER_PC_GUIDE STEP 7, BUILD_TRACKER T5 🟡.

### Page header menus (owner request 2026-12-28)
- **Ask:** every sidebar page shows its sections (cards) in a header menu in the sticky top bar, A to Z, bold, no numbers (owner, 2026-12-28); each menu item opens only its own section. Settings first, for the owner's approval; then every other page.
- **Built (Settings):** `components/SectionMenu.tsx` (menu in the top bar slot, `#id` addresses, old links kept), Settings split into 11 items (Admin) or Sign-in & security + Client portal (team member). The notification `team.channel_waiting` now links `/settings#team-channels`.
- **Top bar colour:** Violet (owner chose sample 3 of 3, 2026-12-28), light theme only; `.tf-topbar` in `styles.css`.
- **Rolled out (owner "Approved", 2026-12-28):** Overview, Analytics, Pipeline, Copyright & Policy, Audit & Security, Cost & Usage, AI Agents, Branding Studio; the tab pages (Notifications, Growth, Channel Trending, Discovery) now show their tabs as the header menu. Shared `HeaderMenu` in `SectionMenu.tsx`; it is drawn once, already in the top bar.
- **App name (owner, 2026-12-28):** "SEMRS TubeForge" — the brand from Settings › Branding followed by TubeForge (`brandLabel()`).
- **Next:** the per-video editors (Script Studio, SEO, Studio, Thumbnails, Voice, Storyboard) if the owner wants their cards split too; visual baselines refreshed by CI.

### Channel picker scope and stuck stations (owner report 2026-12-28)
- **Report:** "render manager … show whole channel in render sections … bound all sections accordingly as per channel picker"; "video project stages … hold their job after completion, and work not forwarded to next stage"; "check whole workflow pipeline and auto forward to next stages, check all wirings and trigger between stages".
- **Channel picker:** Render Manager, Uploads, Schedule, Approval Center and the Copyright & Policy Center now show only the channel picked in the top bar (API `channel_id` filter on `/renders`; approvals and the policy summary count only that channel, plus items that belong to no channel). Each shows "Showing <channel> only". Analytics, Assets, Channel Trending, Growth, Pipeline, Calendar, Ideas, Projects and research pages already followed the picker.
- **Wiring check (every station):** research → (owner, or semi-automatic by itself) script → (owner approves) storyboard → visuals → voice → (owner: Use this narration) assembly → preview → (owner approves the cut) final render → packaging jobs → (owner sends) final checks → approval → upload. Each automatic hand-over queues the next job in the same transaction as the state change.
- **Cause found:** when TubeForge or the PC stops while a station's job runs (or an update restarts the workers), the job is gone and the video waits at that station for ever; the 2-minute reconciler only covered uploads, packaging, channel art and renders.
- **Fix:** the reconciler now also restarts the station job of a video waiting at research, script, storyboard, visuals, voice or assembly with no job running (lost, stopped mid-run, or finished once without moving on). A job that stopped with a reason stays for the owner's Retry; voice-over waits for *Use this narration*; assembly waits while its preview renders. Stalled station jobs (worker died) are handed back. Semi-automatic channels: a clean research brief moves on to the script by itself (WORKFLOW_STATE_MACHINE rule 6); script and cut stay the owner's.
- **Tests:** reconciler station restart, once only, FAILED left alone, job map equals the project commands; semi-automatic research hand-over; render/approval/policy channel filters. Introduces no paid dependency ✔.
- **Header menus everywhere (owner: "Header menus then PR"):** pages with their own sections keep their section menu; every other sidebar page now shows its sidebar group in the top bar (Publish, Discover, Channels, Create, Library), and a video's editors open each other for the same video. Tests: `settingsMenu.test.tsx` (9).
- **Channel picker (owner, 2026-12-28, "this setting is pass"):** the picker, the mode badges and a compact "+" (Add a channel, name on hover; full label on very wide screens) sit centred in the first top-bar row between Search and the controls on the right; the row stays on one line on wide screens. A separate second row was tried and dropped at the owner's request.
- **Pipeline empty state:** with no videos the page shows the "start a video" card above the menu (it was hidden inside the Videos section, which broke the e2e empty-state check on main after PR #130).

- **Screenshots after PR #131:** the PR was merged before CI refreshed the visual baselines (new channel row and group menus); a follow-up branch commit refreshes them.
- **Screenshots after PR #132:** #132 was merged before the approved one-row channel picker landed; the branch carries that layout and refreshes the visual baselines for it.
- **Header menus look the same (owner, 2026-12-29):** the Channel Branding Studio list page got its header menu, and every header menu now uses white text on the violet bar with the open page as a white pill (group page links used dark text before).
- **T6 guides (2026-12-29):** checked every button, message and `tubeforge.ps1` command named in the Admin, team member, new Admin and deployment guides against the app (one wrong label fixed: "Needs sign-in" / "Reconnect with Google"); added a member's new PC and leaving the team (ADMIN_PC_GUIDE PART D4, TEAM_MEMBER_PC_GUIDE STEP 8) and the client-portal and hub messages to both troubleshooting lists. Introduces no paid dependency ✔
- **T7 (2026-12-29), my part:** `tests/integration/test_team_journey.py` runs the owner demo script in one test (Author invited through the hub, admin routes refused on the worker PC, a video made, nothing uploads until the channel is approved, the admin profile shows PC and work, a copied licence does not open, revoke locks at the next check-in and the work stays). Owner checklist `docs/TEAM_TEST_T7.md`, copied to Guides on the Admin PC. Introduces no paid dependency ✔
- **Tailscale guide (owner, 2026-12-29):** `docs/TAILSCALE_SETUP_GUIDE.md`, copied to Guides on every PC as "TubeForge - Tailscale and Team hub setup guide.txt": the Admin PC (account, sign-in, key expiry off, hub-firewall, Turn the hub on, start/status check, invite each member) and a team member PC, with troubleshooting.
- **Guides fix (owner report, 2026-12-29):** `status` shows "hub running", not a "listens on" line (that goes to the hub log); the guides now say so, and that a browser on the hub address shows {"detail":"Not Found"} (normal: the hub has no page).
- **reset-password fix (owner report, 2026-12-31):** the password check passed `--name ''` and Windows PowerShell dropped the empty value, so every password was refused ("argument --name: expected one argument"). `--name` is now passed only when set; the prompt asks for the account's e-mail (owner or a team member on this PC). Unit test added.
- **T7 owner progress (2026-12-31):** invitation e-mailed to a second Gmail as Author; with the reset-password fix (#139) the owner gave that account a password and signed in on the Admin PC: the sidebar shows only what an Author may use. The second-PC part waits for a real PC (a virtual PC does not fit in 8 GB RAM / 78 GB free).

## Phase 16 — Launch & monitoring (started 2027-01-01, owner: "start next phase")
**Plan**
- **Step A, runbooks (done):** `docs/runbooks/` README + 01–07 (re-auth, quota, failed upload, provider limit, disk full, Emergency Stop, restore). `Copy-Guides` joins them into `Guides\TubeForge - What to do when something goes wrong.txt` on the Admin PC. DEPLOYMENT_GUIDE §10 now points to them and no longer names pages that do not exist ("System health", "Asset Library › cleanup"). Tests: `tests/unit/test_runbooks.py` (all 7 present and indexed; every bold screen label is a real app string), `test_windows_script.py` (the joined file).
- **Step B, weekly health report (done):** `tubeforge/health_report.py` works out PRD §8's numbers from stored data (nothing new is recorded): money spent and paid calls (confirmed stock purchases, Tier P usage), uploads that went out after a failed check (the newest report of a kind before the upload was FAILED and not overridden), videos made public without the approval choosing public, videos finished vs failed (≥ 95 %), one video uploaded twice, median wait for the owner's decision (≤ 3 h), videos finished per week by format (2 long + 4 Shorts), finished videos with a value-add record (≥ 90 %), growth suggestions reviewed, and free space on the data drive (≥ 20 GB). Test-channel uploads are counted on their own. API `GET /api/v1/health-report?days=7|30` (`security.view`); page **Audit & Security › Weekly health** (7 / 30 days); job `mnt.health_weekly` Mondays 09:10 PKT → notification `health.weekly` (WARNING when something needs fixing, once per week; immediate on phone). "Pipeline runs without manual repair" is measured as finished vs failed videos (a repair is not recorded separately); "owner time per video" as the median approval wait. Tests: `tests/integration/test_health_report.py` (empty week, a week with each kind of problem, API, Monday notification once), web App.test.tsx, settingsMenu.test.tsx.
- **Step C, 30-day launch review:** the launch date is when Private-only is turned off on the real channel; the same report over 30 days, and the owner's SEMI-AUTO decision recorded.
- **Owner's part:** the real channel (task 1), after the test-channel run (Phase 12 demo / Phase 15 step C2, `docs/TEST_CHANNEL_RUN.md`).
- Found while writing: the publishing kill switch had an API and a banner but no button. **Owner (2027-01-01): "Yes add the button".** Done: **Stop uploads** on the Upload Manager (reason required); **Let uploads run again** asks for the password (the API now requires a recent re-auth to turn it off, like clearing Emergency Stop). Tests: web (App.test.tsx), integration (test_controls_api.py). Runbooks 3 and 6 name the button.
- **Owner report (2027-01-01):** after choosing a thumbnail for "Understanding RAG…", the video did not move on. Not a fault: a video leaves Packaging only when the packaging checklist (3 passing thumbnails, a chosen one, title, chapters, captions, made-for-kids, AI label) is complete and the owner presses **Send to the final checks** on YouTube SEO Studio. The Thumbnail Creator did not say so. **Owner: "Add the message".** Done: a green next-step note with an **Open YouTube SEO Studio** button after choosing (content.test.tsx).
- **Owner request (2027-01-01):** "status: give me suggestions, build it as you suggest". Done: `tubeforge.ps1 status` ends with **What needs you**, from `tubeforge-admin next-steps` (`tubeforge/next_steps.py`, read-only, changes nothing, nothing leaves the PC). It lists, most urgent first, each with where to act: Emergency Stop / stopped uploads, channels needing Google sign-in, serious weekly-health lines, approvals waiting, blocked videos, videos with a chosen thumbnail not yet sent to the final checks, failed videos, backup missing or over 2 days old, no restore test in 30 days, invitation codes running out. Every screen label it names is a real app label. Tests: `tests/integration/test_next_steps.py`, `test_windows_script.py`. DEPLOYMENT_GUIDE §5 and CLAUDE.md commands updated.
- **Owner request (2027-01-01):** "AI label: set/build this according to policy and your suggestion". Policy keeps `containsSyntheticMedia` an explicit owner decision, so it is never set automatically. Done: the AI-label decision shows TubeForge's recommendation with a ready reason written from the checked elements; **Use this suggestion** fills both fields, and only **Confirm** saves. The checklist line says "Not confirmed yet. TubeForge suggests: … In the AI-content label card below, press Use this suggestion (or choose yourself), then Confirm." Tests: content.test.tsx, test_packaging.py.
- **Owner request (2027-01-02):** "the RAG video was cancelled but is still in render; how do I restore it" → "Yes, build the Reopen button and stop renders". Done (ADR-0056): the owner's **Reopen this video** (Script Studio, password again) brings a cancelled video back PAUSED; **Resume** continues at the stage it was cancelled in (read from its history, so older cancels work too); from the final checks on it restarts at packaging; a video that went to YouTube cannot be reopened. Cancelling a video now cancels its unfinished renders (finished scenes kept). WORKFLOW_STATE_MACHINE rule 5 updated. Tests: `test_orchestrator.py` (reopen, stop renders), `test_channels_and_upload.py` (API, password). Introduces no paid dependency ✔.
- **Owner report (2027-01-02): `status` stopped after "What needs you".** Windows PowerShell turns any line a program writes on stderr into a stopping error under `$ErrorActionPreference = 'Stop'`, so the list vanished silently. `Show-NextSteps` now reads with 'Continue' (the same fix as `Test-DatabaseLocalOnly`), sets the TubeForge environment, and shows the error as a *Next step* line the owner can paste. `_console` output is plain ASCII with `?` for any other letter, so printing can never fail. `video-report` now prints times in real UTC (the database gave them in the PC's time zone, so "11:20 UTC" was 06:20 UTC) and gives each waiting job its place in its worker's line ("number 1 in the heavy line"). Tests: `test_windows_script.py`, `test_next_steps.py`. Introduces no paid dependency ✔.
- **Owner request (2027-01-02): "Do this video first".** The RAG video waited behind 9 voice-overs in the heavy worker's line. Done: migration 0051 `video_projects.first_at`; `defer_in_transaction` gives the jobs of the video that goes first queue priority 10 (Procrastinate takes the highest first), `set_first` moves its waiting jobs to the front and the previous first video back; `POST /projects/{id}/first` (project edit right, audited `project.first` / `project.first_off`, 409 `NOTHING_TO_MAKE` from the final approval on); it ends by itself at READY_FOR_APPROVAL, CANCELLED or ARCHIVED. Web: AI Video Studio header button *Do this video first* / *Back to the normal order* and a **Goes first** badge. `status` names the video that goes first; `video-report` shows it. Also fixed: the video picker's "cancelled (open it to reopen)" label (#148) never showed because `en.json` had a second `CANCELLED` key. Tests: `test_channels_and_upload.py`, `content.test.tsx`. Introduces no paid dependency ✔.
- **Owner's reports (2027-01-02, after the update):** the heavy worker is working: 13 jobs in line (8 voice-overs, 2 video cuts, 2 renders, 1 recording), one at a time. The RAG video is at ASSEMBLY because *Go back to the cut* was pressed on 1 January (PACKAGING → ASSEMBLY); its new cut waits in that line, then the cut review; the final of 27 December is kept and used again when the cut is the same. The agents that use AI all finished their last runs except A17 (two refusals of requests outside editing). Fixed in the reports: console lines are plain ASCII (the Windows console showed "├ù" for "×"); `tf:media.recording` reads "your recording"; agents without a prompt (voice-over, assembly, captions, upload…) read "no AI, TubeForge's own code does this step" instead of "never ran"; a run left RUNNING for over an hour reads "left unfinished (TubeForge was stopped while it ran)" and is not counted as a problem. Tests: `test_next_steps.py`, `test_windows_script.py`. Introduces no paid dependency ✔.
- **Owner's status (2027-01-02):** "13 jobs have waited over 15 minutes for the heavy worker" while worker-heavy was running, and `agent-report` / `video-report` printed nothing. Fixed: both reports now go through `Invoke-Admin` (Out-Host, with the TubeForge environment), so their lines show. The heavy-worker line now lists what waits (e.g. 5 × a voice-over, 3 × a render) and what the heavy worker is busy with, for which video and for how long (it makes voice-overs, cuts and renders one at a time); after 3 hours on one job it says that looks stuck (stop, then start: the job runs again); with no live job it says it is not working on anything. Tests: `test_next_steps.py`, `test_windows_script.py`. Introduces no paid dependency ✔.
- **Owner report (2027-01-02):** "the AI agents don't do their job in any stage; the pipeline and stages don't work". Checked in code: the 18 pipeline tests (`test_full_pipeline.py` idea → scheduled private through every agent, `test_pipeline.py`, `test_stuck_pipeline.py`) pass, so each stage hands over to the next when the workers run and the agents get an answer. To see the owner's own data: `tubeforge.ps1 agent-report` (read-only) lists each AI agent with its stage, ON/OFF, its results in the last 7 days (ok / failed / waiting for quota / stopped), its last run and its last problem. `video-report` now also lists the video's last 10 AI agent runs with their errors. Test: `test_next_steps.py`. Introduces no paid dependency ✔.
- **Owner report (2027-01-02):** "the RAG render waits and does not start from 0 %; thumbnail, title and description were chosen but it does not move on". To see the owner's real data: `tubeforge.ps1 video-report -Title RAG` (`tubeforge-admin video-report --title`), read-only: the video's stage (and where Resume goes), whether a final and a thumbnail are chosen, its last 8 moves with reasons, its last 6 renders (state, scenes done, the wait or error reason, chosen, deleted) and its last 10 background jobs (task, queue, status, scheduled time, tries). Titles, states and TubeForge's own messages only. Tests: `test_next_steps.py`, `test_windows_script.py`. Introduces no paid dependency ✔.
- **Owner report (2027-01-02):** "the RAG video and others are stuck at voice-over, rendering and video editing". The voice-over, the cut and the renders all run on the heavy worker; a long final waits for the night window unless **Start now**; the cut review and Edit in another app wait for the owner. Done: `tubeforge.ps1 status` › What needs you now says, per video, what it waits for (paused → Resume; cut review → Approve the cut; Edit in another app → upload the export or Stop and go back; rendering with no final running → Render Manager › Render again; a render waiting for the night window or free memory → the reason and Start now), and warns when jobs have waited over 15 minutes for the heavy or light worker (→ stop, then start). Test: `test_next_steps.py`. Introduces no paid dependency ✔.
- **Owner report (2027-01-02):** "still not reopened; the video is not shown in the video project picker". Cause: the Script Studio menu opens the last video's page, never the list with the Cancelled videos card, and the picker left cancelled videos out. Done: the card is also at the bottom of every Script Studio video page, and the picker lists the channel's cancelled videos last, marked "cancelled (open it to reopen)". Test: content.test.tsx.
- **Owner report (2027-01-02):** "RAG video not reopened" (it was not in the Script Studio list: that list shows only the channel chosen at the top). Done: a **Cancelled videos** card on Script Studio lists the chosen channel's cancelled videos with **Reopen this video** (owner: "build everything channel-wise"); cancelled videos of other channels are only named, with their channel, so the owner knows which channel to choose at the top. Test: content.test.tsx.
- **Owner report (2027-01-02):** "open node ai: I chose my cloned voice, but two existing videos kept the old voice and did not move on". Cause: without the clone tools on the PC (`install-voice-clone` not run), a video set to the clone cannot be narrated, so it waits at the voice-over; a video past the voice-over keeps its old takes until **Narrate again in my voice**. Done: applying the clone to a channel now says when the clone tools are not installed; `tubeforge.ps1 status` › What needs you names each video waiting at the voice-over (with the reason) and each video still in the old voice (with the button to press). Tests: `test_voice_profiles.py`. Introduces no paid dependency ✔.
- Tracker: Phase 9 benchmark row marked done (sent 2026-12-27 in Phase 15 step E).
- Introduces no paid dependency ✔
