# Backend API Specification

**Version:** 1.0 (approved at C4, 2026-11-08) · **Date:** 2026-11-08
**Base URL:** `http://127.0.0.1:8765/api/v1` · **Framework:** FastAPI (ADR-0002) · **Contract:** OpenAPI 3.1, generated from the Pydantic models. A TypeScript client is generated from it for the web app.
**Schema reference:** `DATABASE_SCHEMA.md` (entity fields) · **Security:** `OAUTH_SECURITY.md`

---

## 1. Conventions

| Topic | Rule |
|---|---|
| Auth | Session cookie `tf_session`. Every non-GET request also needs `X-CSRF-Token`. Unauthenticated → 401. |
| Authorization | Every route declares `perm` (see §4 tables). Channel-scoped routes also check channel access. Denied → 403 + `security_events` PERMISSION_DENIED. |
| Content type | `application/json; charset=utf-8`. Uploads use `multipart/form-data` (≤ 4 GB, streamed to the CAS). |
| IDs | UUIDv7 strings |
| Times | ISO 8601 UTC (`2026-11-08T07:00:00Z`). Clients display them in the owner's timezone. |
| Pagination | Cursor: `?limit=50&cursor=<opaque>` → `{ "items": [...], "next_cursor": "..." \| null }`. Max limit 200. |
| Filtering / sorting | `?filter[state]=SCRIPTING&filter[format]=LONG&sort=-updated_at`. Only whitelisted fields per endpoint. |
| Search | `?q=` full-text on listed fields (PostgreSQL `tsvector` for scripts and ideas) |
| Errors | **RFC 9457 problem+json** `{type, title, status, detail, instance, code, errors?[{field,message}], request_id}`. `code` is stable (e.g. `GUARD_FAILED`, `QUOTA_WAIT`, `IMPLICIT_PRIVACY`). |
| Idempotency | Every POST that creates or triggers something accepts `Idempotency-Key` (UUID). Stored 24 h. A replay returns the first response (same status and body). Required on: approvals, uploads, purchases, transitions, renders. |
| Optimistic locking | PATCH/PUT on versioned entities requires `If-Match: "<version>"`. Mismatch → 412 `VERSION_CONFLICT`. |
| Commands vs CRUD | State changes are **commands**: `POST /…/{id}/commands/{command}`. They return `202 Accepted` + `{transition_id, job_ids}` when work is queued, or `200` when synchronous. States are never PATCHed directly. |
| Audit | Middleware writes an `audit_log` row for every successful write (actor, action = route name, entity, before/after hash). |
| Transactions | Each request = one DB transaction. A command transaction includes state change + transition row + audit + job enqueue (Procrastinate, same connection). |
| Delete | Soft delete (`deleted_at`) for (SD) tables. Hard delete for secrets, voice profiles (async purge) and API data under DP-2/3/4. `DELETE` returns 204. |
| Rate limiting | Login: 5 per 15 min. Others: 600/min (local abuse guard only). |
| Versioning | `/api/v1`. Breaking changes → `/api/v2`. The OpenAPI snapshot is committed, and CI fails on unreviewed contract diffs. |
| Health | `GET /healthz` (process alive, no auth) · `GET /readyz` (DB, keyring, disk, worker heartbeat; no auth, localhost only) |

### 1.1 Standard error codes

| HTTP | code | Meaning |
|---|---|---|
| 400 | `VALIDATION_ERROR` | Field errors in `errors[]` |
| 401 | `UNAUTHENTICATED` | No or expired session |
| 403 | `FORBIDDEN`, `CSRF_FAILED`, `REAUTH_REQUIRED` | Permission, CSRF, or step-up needed (sensitive action) |
| 404 | `NOT_FOUND` | Also returned for resources on channels the user can't access |
| 409 | `GUARD_FAILED`, `ILLEGAL_TRANSITION`, `DUPLICATE`, `EMERGENCY_STOP_ACTIVE`, `KILL_SWITCH_ACTIVE` | State-machine refusals. `detail` lists failed guards |
| 412 | `VERSION_CONFLICT` | If-Match mismatch |
| 422 | `IMPLICIT_PRIVACY`, `RIGHTS_MISSING`, `LICENCE_BLOCKED`, `BUDGET_EXCEEDED`, `AUDIT_BLOCKED`, `APPROVAL_STALE` | Business-rule refusals |
| 423 | `LOCKED` | Account locked |
| 429 | `RATE_LIMITED` | |
| 503 | `NOT_READY`, `QUOTA_WAIT` | Dependency down / waiting for quota (with `retry_after`) |

## 2. Real-time events (SSE)

`GET /api/v1/events/stream` (`text/event-stream`). Supports `Last-Event-ID` replay (events kept 24 h in `audit_log`-backed buffer). Heartbeat comment every 15 s.

| Event | Payload | Emitted when |
|---|---|---|
| `state.changed` | `{entity_type, entity_id, channel_id, from, to, actor}` | Any workflow transition |
| `job.progress` | `{job_id, kind, entity_id, pct, stage, eta_s}` | Render, upload, TTS, clone and agent progress (≤ 1/s per job) |
| `job.finished` | `{job_id, kind, status, error_code?}` | Job end |
| `approval.requested` | `{approval_id, subject_type, subject_id, channel_id}` | New PENDING approval |
| `notification.created` | `{notification_id, severity, title}` | In-app notification |
| `control.changed` | `{emergency_stop, publishing_kill_switch, kill_switches[]}` | Any switch change |
| `quota.updated` | `{gcp_project, bucket, used, limit, reset_at}` | After each ledger write (throttled 1/10 s) |
| `usage.updated` | `{provider_code, metric, used, limit}` | After each settlement (throttled) |
| `channel.health` | `{channel_id, token_status, expires_at?}` | Token health changes |

## 3. Shared schemas (Pydantic → OpenAPI components)

`Problem`, `Page[T]`, `ChannelOut`, `ChannelCreate`, `PublishingRules`, `NicheCandidateOut`, `TrendItemOut`, `IdeaOut/In`, `ProjectOut`, `ProjectCreate`, `ValueAddIn`, `ScriptVersionOut/In`, `ClaimOut`, `StoryboardOut/In`, `SceneIn`, `AssetOut`, `RightsIn`, `StockSearchResult`, `StockQuote`, `VoiceProfileOut`, `NarrationOut`, `TimelineIn/Out` (timeline.json), `RenderJobOut`, `ThumbnailOut`, `SEOPackageIn/Out`, `DisclosureOut/ConfirmIn`, `CaptionTrackOut`, `AuditReportOut`, `OverrideIn`, `ApprovalOut`, `ApprovalDecisionIn`, `UploadChoicesIn`, `UploadJobOut`, `QuotaStatusOut`, `AnalyticsSeries`, `SuggestionOut`, `NotificationOut`, `NotificationPrefsIn`, `AgentConfigOut/In`, `AgentRunOut`, `ProviderOut`, `UsageOut`, `BudgetIn/Out`, `AuditLogOut`, `SecurityEventOut`, `SettingsOut/In`, `HealthOut`.
JSON payload schemas (`timeline.json`, `channel_blueprint.json`, `research_brief.json`, `auto_publish_rules.json`, …) live in `packages/shared/schemas/` and are referenced in OpenAPI.

## 4. Endpoints

Legend: **Perm** = permission code (OAUTH_SECURITY §3) · 🔁 = `Idempotency-Key` required · 🔐 = step-up re-auth (password/TOTP within 5 min) · ⚙ = async (202 + job).

### 4.1 Auth & session

| Method | Path | Request → Response | Perm | Notes |
|---|---|---|---|---|
| POST | `/auth/login` | `{email,password}` → `{user, mfa_required}` | public | Sets cookies. Lockout rules. |
| POST | `/auth/mfa/verify` | `{code}` → `{user}` | session (pre-MFA) | |
| POST | `/auth/logout` | – → 204 | session | |
| GET | `/auth/me` | → `{user, roles, permissions, mfa_enabled}` | session | |
| POST | `/auth/reauth` | `{password, code?}` → 204 | session | Opens a 5-min step-up window |
| POST | `/auth/password` | `{current, new}` → 204 | session 🔐 | Revokes other sessions |
| POST | `/auth/mfa/enroll` | – → `{otpauth_uri, qr_svg}` | session 🔐 | |
| POST | `/auth/mfa/confirm` | `{code}` → `{recovery_codes[]}` | session | Shown once |
| DELETE | `/auth/mfa` | – → 204 | session 🔐 | |
| GET | `/auth/sessions` · DELETE `/auth/sessions/{id}` | list / revoke | session | |

### 4.2 System controls & settings

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/system/controls` | → `{emergency_stop, publishing_kill_switch, kill_switches[]}` | `dashboard.view` |
| POST | `/system/emergency-stop` 🔁 | `{reason}` → controls | `emergency.activate` |
| POST | `/system/emergency-stop/clear` 🔁🔐 | `{reason}` → controls | `emergency.clear` |
| POST | `/system/publishing-kill-switch` 🔁 | `{active, reason}` → controls; turning it off (`active: false`) needs a recent re-auth, like clearing Emergency Stop (2027-01-01) | `publishing.control` |
| POST | `/system/kill-switches` 🔁 | `{scope, target_id, reason}` → KillSwitch | `controls.manage` |
| DELETE | `/system/kill-switches/{id}` | → 204 | `controls.manage` |
| GET | `/users` | → `{items[] (id, email, display_name, role, admin, channels[] {id, name}, two_step, last_login_at, created_at), roles[] (name, description, permissions[], team), channels[]}` (Phase 15T T1) | `settings.manage` |
| POST | `/users` 🔐 | `{email, display_name, role: EDITOR\|AUTHOR\|SUBSCRIBER, channel_ids[], password (≥ 12, strength-checked)}` → 201 user; 409 `USER_EXISTS`, 422 `PASSWORD_WEAK` / `CHANNEL_NOT_FOUND` | `settings.manage` |
| PATCH | `/users/{id}` 🔐 | `{display_name?, role?, channel_ids?}` → user; the Admin account: 409 `ADMIN_USER` | `settings.manage` |
| POST | `/users/{id}/remove` 🔐 | signs them out at once; they cannot sign in again; their work stays; their PC licences are revoked | `settings.manage` |
| POST | `/users/{id}/licences` 🔐 | `{pc_code, days?}` → 201 `{licence (id, pc_code, role, channels, issued_at, expires_at, revoked_at, status ACTIVE\|EXPIRED\|REVOKED), token, file_name}`; earlier licences of that person are revoked; 422 `PC_CODE_INVALID`, 409 `NOT_A_TEAM_MEMBER` (Phase 15T T2, OAUTH_SECURITY §3.1) | `settings.manage` |
| POST | `/licences/{id}/key` 🔐 | → `{licence, token, file_name}`: the saved key again (sealed with the master key; audit `licence.key_shown`); 409 `KEY_NOT_SAVED` for licences made before migration 0046 | `settings.manage` |
| POST | `/licences/{id}/revoke` 🔐 | → licence; the worker PC locks at its next check-in (T4) | `settings.manage` |
| GET | `/team/status` | → `{edition, licensed, pc_code, code, message, licence {email, display_name, role, channels, expires_at, admin_key}, has_account}` | public |
| POST | `/team/activate` | `{licence, password?}` (Team edition) → status; 409 `LICENCE_OTHER_PC` / `LICENCE_EXPIRED` / `LICENCE_OTHER_ADMIN` / `NOT_TEAM_EDITION`, 422 `LICENCE_INVALID` / `PASSWORD_NEEDED` / `PASSWORD_WEAK` | public |
| POST | `/team/admin-activate` | `{licence, password?}` (a new Admin PC, C3, D-18) → status with `admin_licence {email, display_name, expires_at, owner_key}`; makes this PC's own Admin key and, the first time, its OWNER account; a renewal keeps the password; 409 `ADMIN_LICENCE_NOT_FROM_OWNER` / `ADMIN_LICENCE_OTHER_PC` / `ADMIN_LICENCE_EXPIRED` / `ADMIN_LICENCE_OTHER_PERSON` / `OWNERS_PC` / `TEAM_EDITION`, 422 `ADMIN_LICENCE_INVALID` / `PASSWORD_NEEDED` / `PASSWORD_WEAK` | public |
| GET | `/invitations` | → `{items[] (id, user_id, email, display_name, role, channels[], code_hint, licence_days, created_at, expires_at, sent_at, accepted_at, pc_name, pc_code, licence_id, status INVITED\|REPLIED\|ACCEPTED\|EXPIRED\|CANCELLED, reply_at), sender, sender_problem}` (Phase 15T T3; REPLIED = their PC answered through the Team hub, T4); the code itself is never listed | `settings.manage` |
| POST | `/invitations` 🔐 | `{email, display_name, role, channel_ids[], licence_days?}` → 201 `{invitation, code (TFI-XXXX-XXXX-XXXX-XXXX), email {to, subject, text}}`; adds the person as a team member (a random password nobody knows; they choose their own on their PC) or updates the one already there; their earlier open invitations end; the code is valid 7 days, single use, sealed in `invitations.code_enc` with its SHA-256 in `code_hash`; nothing is sent; 409 `ADMIN_USER` / `USER_REMOVED`, 422 `EMAIL_INVALID` / `CHANNEL_NOT_FOUND` | `settings.manage` |
| POST | `/invitations/{id}/show` · `/invitations/{id}/cancel` 🔐 | the code and the e-mail again (audit `invitation.code_shown`) · cancel; 409 `INVITATION_ACCEPTED` / `INVITATION_EXPIRED` / `INVITATION_CANCELLED` | `settings.manage` |
| POST | `/invitations/{id}/send` 🔐 | → `{ok, message, invitation}`: sends the invitation e-mail to the person from the Admin's working Gmail sender (ADR-0052/0053, `gmail.send` scope), **only on the Admin's press**; no working sender: `ok=false` with where to connect one (audit `invitation.sent` / `invitation.send_failed`) | `settings.manage` |
| POST | `/invitations/accept` 🔐 | `{reply}` (`TFR1.…` from the member's PC) → `{invitation, issued {licence, token, file_name}, email}`: signs that PC's licence (no PC code typed; audit `licence.issued` with `via: invitation`, `invitation.accepted`) and uses the invitation up; 422 `REPLY_INVALID`, 404 `INVITATION_UNKNOWN`, 409 as above | `settings.manage` |
| POST | `/licences/{id}/send` 🔐 | → `{ok, message}`: e-mails a saved licence key to its person, on the Admin's press; 409 `LICENCE_REVOKED` / `KEY_NOT_SAVED` | `settings.manage` |
| POST | `/team/reply-code` | `{code}` (Team edition, before sign-in) → `{reply (TFR1.…: the invitation code, this PC's code and name), pc_code, pc_name}`; 422 `INVITE_CODE_INVALID`, 409 `ADMIN_EDITION` | public |
| POST | `/invitations/{id}/approve` 🔐 | **Make their licence** for a reply that came through the Team hub (T4): signs the licence for the PC that answered, with its key, and uses the invitation up; the member PC fetches it itself; 409 `NO_REPLY` and as above | `settings.manage` |
| GET · PUT | `/team/hub` (PUT 🔐) | → `{enabled, address, detected (this PC's Tailscale IPv4 from `tailscale ip -4`), port 8766, message}`; PUT `{enabled, address?}`: only a Tailscale address (100.64.0.0/10, fd7a:115c:a1e0::/48 or `*.ts.net`); 409 `NO_TAILSCALE`, 422 `HUB_ADDRESS_INVALID`; audit `team.hub_changed`; Admin PC only (T4, ADR-0055 amendment) | `settings.manage` |
| POST | `/team/hub-join` | `{code, hub}` (Team edition, before sign-in) → team status: this PC's reply, signed with its own key, goes to the Admin's hub and waits there for the Admin's press; 422 `INVITE_CODE_INVALID` / `HUB_ADDRESS_INVALID` / `HUB_NOT_TAILSCALE`, 502 hub problems (T4) | public on a locked team PC |
| POST | `/team/hub-check` | (Team edition) **Check now**: asks the hub for a waiting licence and checks in → team status; `hub {address, last_checkin_at, last_ok_at, problem, locks_at, join {hub, status WAITING\|READY\|CANCELLED\|EXPIRED\|REVOKED, sent_at, last_poll_at, problem, licence}}`; locks `LICENCE_REVOKED` / `HUB_OFFLINE` (7 days without a good check-in) (T4) | public on a locked team PC |
| — | **Team hub** (`tubeforge-hub`, separate server, Admin PC only) | `POST /hub/v1/ping\|reply\|licence\|checkin\|channel` on this PC's Tailscale address only (port 8766), Tailscale callers only, ≤ 64 KB, 60/min; every body signed by the member PC's Ed25519 key with a time ±15 min; `checkin` answers `{licence_id, status ACTIVE\|REVOKED\|EXPIRED\|UNKNOWN, ts, echo, admin_key, sig}` signed with the Admin key (since T5 also `portal` {YouTube channel id: status}); `channel` (T5) takes a member's channel for approval (notification `team.channel_waiting`); `reply` waits for the Admin's press (notification `team.reply_waiting`); no dashboard or API there (T4, ADR-0055 amendment) | signed PC |
| — | **Client portals** (T5, ADR-0055 amendment) | Member PC: `GET /team/portal`, `POST /team/portal/{channel_id}/send` (`channel.manage`). Admin PC: `GET /team/channel-requests?status=`, `GET /users/{id}/portal` (channels with views/watch/subscribers 28 d, estimated earnings last day/month/so far, PC, work), `POST /team/channel-requests/{id}/approve` (`{owner_confirmed}`; 409 `CONNECT_FIRST` unless connected here with an ACTIVE connection, 422 `OWNER_TICK`), `/reject`, `/remove` (`settings.manage`). Preflight I-13 `REFUSED_PORTAL` on a member PC for a channel not APPROVED. OAuth feature `earnings` (`yt-analytics-monetary.readonly`), Admin PC only (403 `EARNINGS_ADMIN_ONLY`); `estimatedRevenue` added to daily snapshots | session |
| GET | `/admin-licences` | → `{owner_pc, this_pc, items[] (id, email, display_name, brand_name, pc_code, issued_at, expires_at, revoked_at, status)}` (Phase 15T T2c, D-18) | `settings.manage` |
| POST | `/admin-licences` 🔐 | `{email, display_name, brand_name?, pc_code, days (1–3650, default 365)}` → 201 `{licence, token (TFA1…), file_name (.tfadmin)}`; sealed copy in `admin_licences.token_enc`; earlier ones for that e-mail are revoked; 403 `ONLY_OWNER_PC` on any PC but the owner's (D-18 c), 409 `EMAIL_ON_THIS_PC`, 422 `PC_CODE_INVALID` / `EMAIL_INVALID` | `settings.manage` |
| POST | `/admin-licences/{id}/key` · `/admin-licences/{id}/revoke` 🔐 | the saved Admin licence again (audit `admin_licence.key_shown`) · revoke (audit `admin_licence.revoked`); owner's PC only | `settings.manage` |
| GET | `/brand` · `/brand/logo` | → `{name, has_logo, logo_type, editable}` · the logo (PNG/JPEG/WebP, `nosniff`) or 404; a team member PC answers with its Admin's (from its licence) (D-18 a) | public |
| PUT | `/brand` · PUT/DELETE `/brand/logo` | `{name ≤ 60}` · `{data_base64}` (PNG/JPEG/WebP by magic bytes, ≤ 48 KB, no SVG; 409 `BRAND_NAME_FIRST`); Admin PC only; team licences signed afterwards carry them | `settings.manage` |
| — | (all `/users*`, `/licences*` on a Team PC) | 409 `TEAM_EDITION` · every signed-in route and login on a locked worker PC: 423 `LICENCE_*` | — |
| GET/PUT | `/settings` | SettingsIn (quiet hours, night window, disk budget, timezone, defaults) | `settings.manage` (PUT needs If-Match) |
| GET | `/system/health` | → `{ram, disk_d_free_gb, queue_depth, workers[], db, keyring, windows_build, last_backup}` | `dashboard.view` |
| POST | `/system/backups` ⚙ | → 202 `{queued, message}`; queues `mnt.backup_now` (one at a time). **As built (Phase 15 A, ADR-0054):** database only (media is copied by hand) | `settings.manage` |
| GET | `/system/backups` | → `{items[] (id, kind, label, file_name, status, size_bytes, started_at, finished_at, error, key_fingerprint, restore_tested_at, restore_ok, restore_checks[], path, copy_path, copy_error, restore_command, copy_restore_command), folder, folder_is_default, default_folder, folder_connected, copy_folder, copy_folder_connected, found[] (source, file_name, path, size_bytes, modified_at), last_ok_at, next_daily_at, key_fingerprint, key_exported_at, keeps}` | `settings.manage` |
| PUT | `/system/backups/folders` 🔐 | `{folder, copy_folder}` (blank = `data\backups` / no extra copy) → `{queued:false, message}`; each must be a full path on a connected drive that TubeForge can write to; 422 `BACKUP_FOLDER` (ADR-0054 amendment) | `settings.manage` |
| PUT | `/system/backups/keep` 🔐 | `{keep: 5\|7\|10\|15\|20\|null}` → `{message}`; keeps only the newest N backups (older files and extra copies deleted now and after each backup; the newest and the newest restore-tested one stay); 422 `BACKUP_KEEP` | `settings.manage` |
| DELETE | `/system/backups/{id}` 🔐 | → `{message}`; deletes the file and its extra copy (row kept as DELETED, hidden from the list); 404 `BACKUP_NOT_FOUND`, 409 `LAST_BACKUP` | `settings.manage` |
| POST | `/system/backups/found` ⚙ | `{source: main\|copy, file_name}` → 202; adds a dump found in that folder (label IMPORTED) and queues its restore test; 404 `BACKUP_NOT_FOUND` | `settings.manage` |
| POST | `/system/backups/key-export` 🔐 | `{passphrase}` (≥ 12) → `.tfkey` download (`no-store`; scrypt + AES-256-GCM; no copy kept, a KEY_EXPORT row records when); 422 `WEAK_PASSPHRASE` | `settings.manage` |
| POST | `/system/backups/{id}/restore-test` ⚙ | `?source=main\|copy` → 202; queues `mnt.backup_restore_test` (scratch database, opens every secret with this PC's key, result on the row); 404 `BACKUP_NOT_FOUND` (also for `copy` without an extra copy) | `settings.manage` |

### 4.3 Dashboard & search

| Method | Path | Response | Perm |
|---|---|---|---|
| GET | `/dashboard/overview` | `{channels[], pipeline_counts_by_state, pending_approvals, alerts, quota, usage_top, upcoming_schedule, recent_activity}` | `dashboard.view` |
| GET | `/search?q=` | `{results:[{type, id, title, channel_id, snippet}]}` across channels, ideas, projects, assets, notifications | `dashboard.view` |

### 4.4 Channels, onboarding, OAuth

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/channels` | Page[ChannelOut] (filter: state, language, mode) | `channel.view` |
| POST | `/channels` 🔁 | ChannelCreate `{name, content_language, is_test_channel, is_monetised, from_strategy_id?}` → ChannelOut (state APPROVED) | `channel.manage` |
| GET/PATCH | `/channels/{id}` | ChannelOut (+ `oauth_status`) / `{name, audience_timezone, local_only, is_monetised, privacy_policy_url}` (If-Match; setting the privacy URL can complete CONNECTED → ACTIVE) | `channel.view` / `channel.manage` |
| DELETE | `/channels/{id}` 🔐 | 204 (requires DISCONNECTED or never connected) | `channel.manage` |
| POST | `/channels/{id}/commands/{cmd}` 🔁 | cmd ∈ `start-onboarding, pause, resume, disconnect, reconnect` (`disconnect` also 🔐). Illegal moves → 409 `INVALID_TRANSITION` | `channel.manage` |
| POST | `/channels/{id}/mode` 🔁🔐 | `{mode}`. FULLY_AUTOMATIC guards: test runs ≥ N, public-release test, auto rules accepted | `channel.mode` |
| POST | `/channels/{id}/private-only` 🔁🔐 | `{enabled}`. Disabling needs ≥ 3 private test uploads | `channel.mode` |
| GET/PUT | `/channels/{id}/publishing-rules` | PublishingRules (If-Match) | `channel.manage` |
| POST | `/channels/{id}/publishing-rules/accept-auto-rules` 🔁🔐 | `{rules_sha256}` → records DP-6 consent | `channel.mode` |
| GET | `/channels/{id}/onboarding` | `steps[]` | `channel.view` |
| GET | `/channels/{id}/youtube-setup` | `{channel_name, handles[], description, logo_brief, banner_brief, palette[], fonts[], tone[], blueprint_id, art_sizes}`: what the owner types into YouTube at onboarding step 2, from the approved blueprint. Read-only; handles are suggestions (YouTube has no handle API, availability is not checked: ADR-0015) | `channel.view` |
| PATCH | `/channels/{id}/onboarding/{step_code}` | `{status, notes}`; `CONNECT` and `TEST_UPLOAD` are set by TubeForge (409 `SYSTEM_STEP`) | `channel.manage` |
| GET/POST/DELETE | `/oauth/clients` | register the owner's OAuth client `{label, client_id, client_secret?, gcp_project_id?, publishing_status}` (secret write-only, stored encrypted); DELETE → 409 `CLIENT_IN_USE` while a channel uses it | `oauth.manage` |
| POST | `/oauth/youtube/start` 🔁 | `{channel_id, features[]}` → `{authorization_url, expires_at}` (scopes computed; `features` ⊆ upload, readonly, captions, playlists, metadata, comments, analytics) | `oauth.manage` |
| GET | `/oauth/callback` | browser redirect from Google → HTML page "Connected — return to TubeForge" | public (state-checked) |
| GET | `/channels/{id}/oauth/identity` | `{youtube_channel_id, title, handle}` of the signed-in account (`channels.list mine=true`, 1 unit) — shown before the owner confirms | `oauth.manage` |
| POST | `/channels/{id}/oauth/confirm-identity` 🔁 | `{youtube_channel_id}` must equal the fetched ID → state CONNECTED | `oauth.manage` |
| POST | `/channels/{id}/oauth/incremental` 🔁 | `{features[]}` → `{authorization_url}` | `oauth.manage` |
| GET | `/channels/{id}/oauth/health` | `{status, scopes, expires_hint, expiring_soon, last_refresh_at, last_error, publishing_status}` | `channel.view` |
| POST | `/channels/{id}/test-upload` 🔁⚙ | uploads the generated 5-s test clip, private, `is_test` → 202 UploadJobOut; preflight refusals → 409 `REFUSED_*` (503 `WAITING_QUOTA`); job `yt.upload` is created in the same transaction | `upload.execute` |
| POST | `/channels/{id}/delete-api-data` 🔁🔐 | creates a `data_deletion_tasks` row (OWNER_REQUEST, due ≤ 7 days) | `channel.manage` |

### 4.5 Niche discovery, trends, blueprints, competitor lookup, keywords

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| POST | `/niches/reports` 🔁⚙ | `{languages[], interests?, avoid[], weight_profile_id?}` → report | `research.run` |
| GET | `/niches/reports` · `/niches/reports/{id}` | list / detail with candidates | `research.view` |
| GET | `/niches/candidates/{id}` | candidate + criteria + evidence | `research.view` |
| POST | `/niches/candidates/{id}/commands/{cmd}` | `shortlist, dismiss` | `research.run` |
| POST | `/niches/rescore` | `{report_id, weights}` → candidates re-scored (sync, no LLM) | `research.run` |
| GET/POST/PUT | `/niches/weight-profiles` | weight profiles | `research.run` |
| POST | `/strategies` 🔁⚙ | `{niche_candidate_id}` → blueprint generation | `strategy.manage` |
| GET | `/strategies/{id}` · PATCH (If-Match, edits blueprint JSON) | | `strategy.view` / `strategy.manage` |
| POST | `/strategies/{id}/commands/{cmd}` 🔁 | `propose, approve, reject, new-version` | `strategy.manage` |
| GET | `/trends?channel_id=` | Page[TrendItemOut] (filter status, confidence) | `research.view` |
| POST | `/trends/scan` 🔁⚙ | `{channel_id}` | `research.run` |
| POST | `/trends/{id}/commands/{cmd}` | `dismiss, to-idea` | `research.run` |
| POST | `/lookups/youtube` 🔁 | `{kind: CHANNEL\|VIDEO\|SEARCH, query}` → single-item result(s), cached ≤ 30 d (ADR-0015) | `research.lookup` |
| GET | `/lookups/youtube` | recent lookups (non-aggregated list) | `research.lookup` |
| GET/POST/DELETE | `/channels/{id}/keywords` | keyword list with evidence | `research.run` |
| GET/POST/PATCH | `/research-sources` | source registry. Enabling a `REQUIRES_OWNER_APPROVAL` source needs 🔐 | `settings.manage` |
| POST | `/research-sources/{id}/test` | fetch the source once now; returns the stored documents | `research.run` |
| GET | `/research-sources/{id}/documents?limit=` | recent stored documents (title, URL, 300-character excerpt, expiry) | `research.view` |

*`/research-sources` implemented in Phase 6 (`api/v1/research.py`).* GET needs `research.view`; POST and PATCH need `settings.manage`.
- POST `{kind: RSS|WEB_ALLOWLISTED, slug, url, terms_url?}` creates `RSS:<slug>` or `WEB:<slug>`. The allowlist is exactly the URL's host. The source starts switched off as `REQUIRES_OWNER_APPROVAL`.
- POST rejects (422 `INVALID_URL`) anything that is not https on port 443, an IP literal, or a YouTube/Google host.
- PATCH `{enabled?, terms_verified?: true}`. Switching on an unapproved source needs re-auth and makes it `APPROVED`. `BLOCKED` sources cannot be switched on (409).
- Test-fetch errors:
  - 409 for `STOPPED`, `NOT_APPROVED`, `SOURCE_OFF` and `NOT_FETCHABLE`;
  - 422 `FETCH_BLOCKED` for an outbound-policy breach;
  - 502 `FETCH_FAILED` or `FEED_UNREADABLE` when the site fails.

*`/niches/*` and `/strategies` (POST, GET) implemented in Phase 6 step B (`api/v1/niches.py`):*
- **Starting work.** `POST /niches/reports` and `POST /strategies` need an `Idempotency-Key`. They answer 202 and queue `research.discover` or `research.blueprint` on the `agents` queue. While Emergency Stop is on they answer 409 `STOPPED`.
- **Blueprint precondition.** `POST /strategies` needs a SHORTLISTED candidate (409 `NOT_SHORTLISTED`). Its body is `{niche_candidate_id, owner_notes?}`, and it returns `{job_id, status}`.
- **Candidate responses** carry `footer` (the fixed estimate disclaimer), `band` (±10 or null), the criteria with weights and evidence links, and `originality_angles`.
- **Rescore.** `/niches/rescore` takes `weights` or `weight_profile_id` (exactly one). It stores the new scores; unknown criteria or weights outside 0–15 get 422 `INVALID_WEIGHTS`.
- **Weight profiles.** `PUT /niches/weight-profiles/{id}` takes `{name?, weights?, is_default?: true}`; one default at a time.
- **Reading blueprints.** `GET /strategies/{id}` returns the blueprint with `problems`, re-checked on every read. PATCH and the approval commands come in step D.
- **Build without discovery (Phase 7 step D, owner request 2026-11-16).** `POST /niches/build` (Idempotency-Key, `strategy.manage`) takes `{name, summary?, language, originality_angles?, channel_name?, channel_id?, owner_notes?}`.
  - It answers 202 `{candidate, job_id}` and queues `research.blueprint`.
  - Refusals: 422 `FORBIDDEN_PHRASE`; 404 for an unknown channel; 409 `STOPPED`.
  - `CandidateOut` adds `added_by_owner`, `owner_channel_name` and `target_channel_id`.

*`/lookups/youtube` implemented in Phase 6 step C (`api/v1/lookups.py`):*
- **POST** `{kind, query, channel_id?}` needs an `Idempotency-Key` and returns `{id, kind, query_key, items[], cached, fetched_at, expires_at, notice}`.
- **POST errors:**
  - 422 `INVALID_QUERY`;
  - 404 `NOT_FOUND_ON_YOUTUBE`;
  - 409 `STOPPED`, `NO_CONNECTED_CHANNEL`, `NEEDS_REAUTH` or `WAITING_QUOTA` (with `resets_at`);
  - 502 `YOUTUBE_ERROR`.
- **GET** lists the unexpired lookups, newest first, each on its own.
- Successful lookups are audited (`youtube.lookup`: kind, query key and whether the cache answered).

*Phase 6 step D:*
- **Editing a blueprint.** `PATCH /strategies/{id}` needs If-Match with the `etag` (428/412) and works on a DRAFT only (409 `NOT_EDITABLE`). The saved blueprint must match the schema (422 `BLUEPRINT_INVALID`). `niche` and `footer` cannot be edited; other rule problems may stay in a draft.
- **Commands** — `POST /strategies/{id}/commands/{propose|approve|reject|new-version}`:
  - `propose` and `approve` need zero problems (409 `BLUEPRINT_HAS_PROBLEMS`);
  - `approve` needs `channel.manage` and exactly one of:
    - `{channel_name, is_test_channel = true}`: creates the channel (APPROVED, publishing rules, not monetised, language from the niche);
    - `{channel_id}` (Phase 7): attaches the blueprint to an existing channel and supersedes that channel's earlier approved blueprint; the channel itself is unchanged.

    Either way it links the blueprint, marks the candidate CONVERTED and the candidate's other drafts SUPERSEDED;
  - `new-version` copies the blueprint into a new DRAFT.
- **Trends.**
  - `GET /trends?channel_id=&include_inactive=`: expired items are hidden by default, and shown as EXPIRED when included.
  - `POST /trends/scan` (Idempotency-Key) queues `research.trend_scan`.
  - `POST /trends/{id}/commands/{dismiss|to-idea}`: `to-idea` (Phase 7) makes a SUGGESTED owner idea that expires with the trend and marks the trend USED; expired or used trends answer 409 `NOT_ACTIVE`.
- **Keywords** — `GET`, `POST` and `DELETE /channels/{id}/keywords`:
  - POST `{phrase}` adds the phrase now (201, 409 `DUPLICATE_KEYWORD`, 422 `FORBIDDEN_PHRASE`);
  - POST `{seeds}` queues A05 (202, Idempotency-Key).

### 4.6 Ideas & calendar

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/channels/{id}/ideas` | Page[IdeaOut] (filter state, format, pillar; q) | `content.view` |
| POST | `/channels/{id}/ideas` | IdeaIn (owner idea) | `content.edit` |
| POST | `/channels/{id}/ideas/generate` 🔁⚙ | `{count ≤ 20, format?, pillar?}` | `content.edit` |
| PATCH | `/ideas/{id}` | IdeaIn (If-Match) | `content.edit` |
| POST | `/ideas/{id}/commands/{cmd}` 🔁 | `shortlist, schedule{date}, approve, discard` (approve creates a project) | `content.approve` for approve, else `content.edit` |
| GET | `/channels/{id}/outliers` | Page[OutlierOut] own videos: `{youtube_video_id, title, published_at, views, engaged_views, ctr, avd_s, multiple, age_days}` — own analytics only (ADR-0015/0025) | `analytics.view` |
| GET | `/channels/{id}/replicate` | `{winners:[OutlierOut], variations:[IdeaOut]}` | `content.view` |
| POST | `/channels/{id}/ideas/replicate` 🔁⚙ | `{youtube_video_id (own), kind, note?}` → job; ideas with `source=REPLICATE`; 422 `TOO_SIMILAR` when similarity > threshold; 404 if the video is not the channel's own | `content.edit` |
| GET | `/calendar?from=&to=&channel_id=` | `{items:[{date, idea|project, state}]}` | `content.view` |
| PATCH | `/calendar/items/{id}` | `{date}` (drag & drop) | `content.edit` |

*Ideas, calendar and Replicate implemented in Phase 7 step C (`api/v1/ideas.py`):*
- **Owner ideas.** `POST /channels/{id}/ideas` (Idempotency-Key) refuses forbidden phrases with 422 `FORBIDDEN_PHRASE`. It stores the similarity to the channel's earlier ideas (`similarity_max`, `similar_to_id`). `IdeaOut` adds `similar_to_title`, `duplicate` (at or above the method's duplicate limit; approval then needs `override_reason` ≥ 20 characters) and `maybe_same_idea` (the paraphrase band, ADR-0029).
- **Reading and editing ideas.** `GET /ideas/{id}` returns an `ETag`; `PATCH /ideas/{id}` needs `If-Match` and works only while SUGGESTED, SHORTLISTED or SCHEDULED.
- **Idea commands.**
  - `schedule` needs `{date}` (400 otherwise).
  - `approve` (`content.approve`) also takes `override_reason` and `target_duration_s`. In one transaction it creates the project (packaging promise copied, state RESEARCHING) and queues `content.research` → 202 `{idea, transition_id, project_id, job_ids}`.
  - A scheduled idea is approved with the `approve_scheduled` edge.
- **Generating ideas.** `POST /channels/{id}/ideas/generate` queues `content.ideas` (409 `STOPPED` under Emergency Stop or a kill switch).
- **Calendar.** `GET /calendar` returns scheduled ideas with their project state. A range longer than 120 days is cut to 120 days, and `to` before `from` gives an empty list (never a 400, so every request that matches the contract is accepted). `PATCH /calendar/items/{idea_id}` moves one.
- **Outliers** (as built, Phase 13 step E, ADR-0050; replaces the outliers row above): `GET /channels/{id}/outliers` (`analytics.view`) → `OutliersOut` {`connected`, `permission`, `ready`, `reason`, `last_day`, `outliers_this_month`, `best_multiple`, `median_views_7d`, `too_early`, `items`}. Each item: `youtube_video_id`, `title` (TubeForge videos), `project_id`, `format`, `first_day`, `age_days`, `views_7d`, `views`, `engaged_views`, `average_view_duration_s`, `average_view_pct`, `median_7d`, `compared_with`, `same_format`, `multiple`, `level` (BIG_OUTLIER, OUTLIER, NORMAL). Computed from the stored analytics on request; no CTR (not in the API).
- **Replicate.**
  - Winners are the channel's own published projects (test uploads excluded), each with `first_day`, `views`, `multiple` and `level` once it has 7 days of analytics, the biggest outliers first (Phase 13 E).
  - `POST /channels/{id}/ideas/replicate` answers 404 unless the video is one of them, then queues `content.ideas` in variation mode with `count` ≤ 10.
  - Ideas at or above `variation_max` similarity to the source are dropped by the worker and listed in the job result, instead of a synchronous 422 `TOO_SIMILAR`.

### 4.7 Projects (core workflow)

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/projects` | Page[ProjectOut] (filter channel_id, state, format, blocked; sort) | `content.view` |
| POST | `/projects` 🔁 | ProjectCreate `{channel_id, idea_id?, format, working_title, parent_project_id?}` | `content.edit` |
| GET | `/projects/{id}` | ProjectOut + allowed commands (computed from the state machine) + guard status | `content.view` |
| PATCH | `/projects/{id}` | `{working_title, target_duration_s, render_profile}` (If-Match) | `content.edit` |
| POST | `/projects/{id}/commands/{cmd}` 🔁 | cmd ∈ `start, approve-research, request-research-changes, approve-script, request-script-changes, approve-cut, request-cut-changes, retry, pause, resume, cancel, choose-fix-path{target}` → 202 `{transition_id, job_ids}` | `content.approve` for approve-*, `content.edit` otherwise, `project.cancel` for cancel |
| GET | `/projects/{id}/timeline-history` | transitions list | `content.view` |
| GET/PUT | `/projects/{id}/value-add` | ValueAddIn → score recomputed | `content.edit` |
| GET | `/projects/{id}/research` · `/research/{version}` | briefs | `content.view` |
| GET | `/projects/{id}/claims?subject=` | ClaimOut[] | `content.view` |
| POST | `/claims/{id}/override` 🔁 | `{reason ≥ 20}` | `content.approve` |
| GET | `/projects/{id}/script/versions` · `/versions/{v}` · `/diff?a=&b=` | versions / diff | `content.view` |
| POST | `/projects/{id}/script/versions` 🔁 | ScriptVersionIn (owner edit → new version) | `content.edit` |
| POST | `/projects/{id}/script/regenerate` 🔁⚙ | `{section?, instruction}` | `content.edit` |

*Owner parts (ADR-0032):*
- `VersionOut.owner_slots` lists the empty `[[OWNER: …]]` places (`field`, `marker`, `prompt`).
- `VersionOut.part_options` gives A11's suggestions per marker.
- `POST /projects/{id}/script/versions/{n}/part-options {marker}` 🔁⚙ queues `content.part_options` (202). 409 `NOT_EDITABLE` when the part is not empty or the script is not editable.
- The guard `owner_slots_filled` blocks `approve-script` while a raw marker remains. `owner_value_add` is optional by default.

*Pipeline (owner request 2026-11-18, ADR-0031, `api/v1/pipeline.py`):*
- `GET /pipeline?channel_id=` (content.view) returns `PipelineOut`:
  - `channels`: one `ChannelCardOut` per channel (`state`, `private_only`, `videos`, `working`, `queued`, `your_turn`, `attention`, `next_phase`, `published`, `paused`), always over every channel; `channel_id` echoes the filter, and the stations, projects and jobs below are for that channel (owner request 2026-11-27);
  - `stations`: the 15 stations (`key`, `label`, `who` TUBEFORGE|OWNER, `phase`, `ready`, `count`) with a `board` per station: `received_from`, `forwards_to`, `inbox`, `in_progress` (items with `pct`), `attention`, `complete`, `forwarded`.
  - `projects`: each active non-test project with its `station`, `activity` (QUEUED, WORKING, STALLED, STOPPED, WAITING, YOUR_TURN, NOT_BUILT, PAUSED, BLOCKED, DONE), live `progress`, `next` station and `steps`, and `link`: the page of its current station (`STATION_PAGE`, owner report 2026-12-19).
- `GET /projects/{id}/where` (content.view, owner report 2026-12-19) returns `ProjectWhereOut`: `station`, `station_label`, `who`, `activity`, live `progress`, `page` (where the next action is) and `steps` (`key`, `label`, `who`, `status`, `ready`, `page`). Every project page shows it as the step guide.
- `GET /channels/{id}/analytics?days=7|28|90` (analytics.view, Phase 13 A, ADR-0047) returns `AnalyticsOut`: `connected`, `permission`, `start`/`end`, `last_fetched_at`, `totals`, `previous` (only when the whole previous period is stored), `daily`, `traffic_sources` (with `share_pct`) and `top_videos` (10; `title`/`project_id` when TubeForge made the video). Any other `days` gives 400. `POST /channels/{id}/analytics/refresh` (channel.manage) queues `yt.analytics_refresh` once per channel and returns `job_id`, or null when one is already waiting; 409 `NOT_CONNECTED` / `NEEDS_PERMISSION`.
  - `jobs`: recent jobs not tied to a project (ideas, discovery, blueprint);
  - `refresh_s`: 3 while something is queued or running, else 20.
- `ProjectOut.progress` is the live job of the project's current station (`JobProgressOut`: `kind`, `label`, `status`, `pct`, `stage`, `message`, `hint`, `eta_s`, times, `link`).
- Workers record progress in `job_progress` (DATABASE_SCHEMA §9). Queuing a tracked job adds a QUEUED row in the same transaction.

*Phase 7 step C (`api/v1/projects.py`):*
- **Project view.** `ProjectOut` adds `allowed_commands` and `checks`: the guards of the next owner gate (research or script), evaluated from current data.
- **Creating a project.** `POST /projects` creates an owner project without an idea (state IDEA). Passing `idea_id` answers 409 `USE_IDEA_APPROVE`.
- **Commands.**
  - `start` (the orchestrator moves IDEA → RESEARCHING) queues `content.research`.
  - `retry-research {note?}` (RESEARCHING only, no state change) queues research again. The note is up to 5 comma-separated extra search words, used first. It is for when the brief could not be made: too few sources, or A09 refused.
  - `reopen-script` (STORYBOARDING only; owner) brings an approved script back to SCRIPT_REVIEW and clears the lock (ADR-0032).
  - `redo-research {note?}` (SCRIPTING or SCRIPT_REVIEW → RESEARCHING, edge `redo_research`, owner request 2026-12-06) sends the project back to research when the brief lacks facts the script needs (A11 refused because, for example, the promise names food swaps the research never verified). The note is up to 5 comma-separated extra search words, used first; they are audited. The new brief must be approved again before the script is written. The title and packaging promise can also be changed with `PATCH /projects/{id}` (If-Match) in IDEA…SCRIPT_REVIEW.
  - `retry-script {note?}` (SCRIPTING only, no state change; owner request 2026-11-18) queues the script again, with the note as the owner's instruction for the draft. It is for when the draft could not be made or the job stopped. After a refusal (owner request 2026-12-07) it needs a change: without a note it answers `409 SCRIPT_REFUSED_UNCHANGED` while the title, thumbnail text, promise and the approved brief's claims are still those the refused run was given.
  - `ProjectOut.script_refusal` (SCRIPTING only): `{reason, at, changed, suggestion?}` from the project's last A11 draft run when it was refused (`agent_runs`, error class `REFUSAL`). `changed` compares the run's stored input with the project now (title, thumbnail text, promise, approved brief claims). `suggestion {working_title, thumbnail_text, promise_statement, write_note}` comes from A11's refusal (v1.2), else from the brief's `promise_check` (A09 v1.2), checked by `tubeforge.content.promise`.
  - `approve-research` reads the latest SUBMITTED brief's claims for the guard (a contradicted claim needs a claim override). The brief becomes APPROVED and `content.script` is queued.
  - `request-research-changes` rejects the brief and re-queues research.
  - `approve-script` locks the latest version and sets `locked_script_version_id`. The guard facts come from the database: contradicted claims without an override, value-add fields filled and measured duration. If the version is still being fact-checked it answers 409 `FACT_CHECK_PENDING`.
  - `request-script-changes {note}` queues a new draft with the note as the owner's instruction.
  - `pause`, `resume`, `retry` and `cancel` are the engine's universal events. Resuming into RESEARCHING or SCRIPTING re-queues that work.
  - Cut and fix-path commands answer 409 `NOT_AVAILABLE_YET` until Phase 9.
- **Claim overrides.** `POST /claims/{id}/override` sets the reason on the claim and, for a brief claim, on the brief, so the research guard accepts it.
- **Script versions.**
  - `POST /projects/{id}/script/versions {body, based_on_version}` saves an owner edit while SCRIPTING or SCRIPT_REVIEW. A stale `based_on_version` → 412; a body that breaks the A11 schema → 422 `SCRIPT_INVALID`.
  - Word count and duration are measured by code. The craft findings are returned, not enforced.
  - Saving queues `content.fact_check`; the version shows `fact_check: PENDING` until it is DONE.
  - The `_fact_check` bookkeeping key is not part of the script or its fingerprint.
- **Regenerate.** `POST /projects/{id}/script/regenerate` (from SCRIPT_REVIEW only) moves the project back to SCRIPTING and queues a draft. That draft sees the current script and the instruction (and the section, if given).
| GET | `/projects/{id}/storyboard` | latest StoryboardOut (scenes with pictures, template registry, the running storyboard/visuals job) | `content.view` |
| PUT | `/projects/{id}/storyboard` | StoryboardIn `{based_on_version, scenes:[{id, visual_instruction, on_screen_text, style}]}` → new version (412 if stale; narration is not editable) | `content.edit` |
| PUT | `/projects/{id}/scenes/{scene_id}/visual` ⚙ | `{template_id, params}` → 202, queues `media.scene_visual` (422 `SCENE_INVALID` for media templates, bad fields or forbidden text) | `content.edit` |
| POST | `/projects/{id}/commands/retry-storyboard` · `retry-visuals` ⚙ | make the storyboard (STORYBOARDING) or the visuals (ASSET_GENERATION) again | `content.edit` |

**Phase 8 step B (built 2026-11-27).** Approving the script queues `content.storyboard` (A12, agents queue); `storyboard_done` moves the project to ASSET_GENERATION and queues `content.visuals` (A13 + keyframes, heavy queue); `assets_ready` (guard `scenes_have_rights_cleared_visuals`) moves it to VOICEOVER. Every keyframe is a PROCEDURAL `media_assets` row with a SYSTEM_GENERATED `asset_rights` row (lineage: renderer, font, template, scene, palette, cited claims). The owner may change the storyboard and pictures in STORYBOARDING, ASSET_GENERATION and VOICEOVER (409 `NOT_EDITABLE` later). The per-scene regenerate endpoint was replaced by the scene-visual endpoint plus a whole-storyboard redo.

### 4.8 Assets, rights, stock, visuals

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/channels/{id}/channel-art` | ChannelArtOut: newest batch of logos and banners, the picks, the watermark, the blueprint brand and the live job (Phase 8 A) | `asset.view` |
| POST | `/channels/{id}/channel-art/generate` 🔁⚙ | `{tagline?, colours?}` → 202; heavy job `media.channel_art` draws 3 logos (800×800) + 3 banners (2560×1440) from the blueprint, or from `colours` (#RRGGBB, ≤ 4) for a channel without one; topic pattern and related free photos (ADR-0046) | `asset.edit` |
| POST | `/channels/{id}/channel-art/design` 🔁⚙ | `{provider, item_id, layout: centre\|band\|left, align, texts: [{text, size: title\|subtitle\|small}] (1–3), confirm}` → 202; heavy job `media.banner_design` stores the owner's picked free photo with its rights and draws their banner (picked). 409 `STOCK_OFF`/`STOCK_KEY`, 422 `CONFIRM_OWNERSHIP` (owner request 2026-12-19) | `asset.edit` |
| POST | `/channels/{id}/channel-art/upload?role=BANNER\|LOGO&confirm_rights=true&made_with=` 🔁⚙ | raw PNG/JPEG/WebP ≤ 10 MB (e.g. made in the owner's free Canva account) → 202; heavy job `media.art_upload` fits it to 2560×1440 / 800×800 and makes it the pick. 413, 415, 422 `CONFIRM_OWNERSHIP` | `asset.edit` |
| POST | `/channels/{id}/channel-art/{art_id}/choose` | the owner's pick (one per role) → ChannelArtOut | `asset.edit` |
| POST | `/channels/{id}/watermark?confirm_owned=true` 🔁⚙ | raw body: the owner's logo (PNG/JPEG/WebP ≤ 5 MB) → 202; heavy job `media.watermark` makes the 150×150 PNG. 422 `CONFIRM_OWNERSHIP`, 413 `TOO_LARGE`, 415 `UNSUPPORTED_TYPE` | `asset.edit` |
| GET | `/assets/{id}/download` | the file as an attachment; 404 when it has no rights record or is deleted/quarantined (Phase 8 A) | `asset.view` |
| GET | `/assets` | Page[AssetOut] (filter channel_id, project_id, kind, origin, rights_status: OK\|MISSING\|BLOCKED, q). Phase 8 A: `channel_id` filter, rights summary, `download_url` only with rights | `asset.view` |
| POST | `/assets` (multipart) 🔁 | file + `{channel_id?, project_id?, kind, origin}` → AssetOut (rights MISSING until set) | `asset.edit` |
| GET | `/assets/{id}` · `/assets/{id}/content` (Range support) · `/assets/{id}/preview` | metadata / bytes / thumbnail-sized preview | `asset.view` |
| PUT | `/assets/{id}/rights` | RightsIn (licence, commercial flag, editorial_only, attribution, proof_asset_id) → validated against channel monetisation | `asset.edit` |
| DELETE | `/assets/{id}` | soft delete (refused if used in an approved timeline) | `asset.edit` |
| POST | `/projects/{id}/visuals/generate` 🔁⚙ | `{scene_ids[], style}` → procedural visuals (ADR-0010) | `content.edit` |
| POST | `/projects/{id}/scenes/{scene_id}/assign-asset` | `{asset_id, in_s, out_s, effect}` | `content.edit` |
| GET | `/stock/providers` | `{free: [{name, label, enabled, has_key, terms}], paid: [{code, label, configured:false}]}`. Pexels/Pixabay are off until you add your own free key and switch one on (ADR-0035) | `stock.search` |
| GET | `/stock/search?provider=pexels\|pixabay\|unsplash\|wikimedia\|nasa\|openverse&q=&kind=photo\|video&page=1..20` | StockSearchOut: up to 24 items with credit, page link and a preview link served by TubeForge, **no download URL**; cached 24 h, counted against the free limits; 409 STOCK_OFF / STOCK_KEY, 429 RATE_LIMITED | `stock.search` |
| GET | `/stock/preview?provider&u=` | a search preview picture fetched from the provider's own image host only (≤ 2 MB, image types); the browser never contacts the provider | `stock.search` |
| POST | `/projects/{id}/scenes/{scene_id}/stock` ⚙ | `{provider, kind, item_id (digits), template_id, caption, confirm}` → 202, job `media.stock_import` re-reads the item from the API by id, downloads that one file, stores it (`STOCK_FREE_API`, rights `STOCK_FREE_LICENCE` with licence, credit, source page and id) and draws the scene from it | `stock.import` |
| POST | `/stock/{provider}/connect` | `{secret?}` (write-only; not needed for wikimedia, nasa, openverse) → saves your free key (sealed), switches the provider on and runs one test search → `{provider, working, message}` in plain words (ADR-0036) | `providers.manage` |
| POST | `/projects/{id}/stock-fill` ⚙ | 202, job `media.stock_fill`: **stock first** for every drawn scene: a free stock video, else a high-quality photo (Pexels large / Full HD, Pixabay Editor's Choice ≥ 1920 px, right orientation), else the drawing stays; charts with research numbers and your own media are kept; each item once per video; 409 STOCK_OFF without a connected provider. The visuals job does the same automatically when a provider is connected | `stock.import` |
| — | Manual licensed import | built as `POST /projects/{id}/scenes/{scene_id}/media` + `POST /assets/{id}/licence-proof` (step D3, below) | `content.edit` / `asset.edit` |
| — | `/stock/purchases/*` (paid, ADR-0020 path C) | **not built**: no paid stock adapter exists (`PAID_ADAPTERS` empty), so paid slots cannot be enabled or activated (409 NOT_CONFIGURED) and nothing can be bought; the stock budget stays 0 | `stock.purchase` |

### 4.9 Voice

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET/PUT | `/channels/{id}/voice` | VoiceSettingsOut: the channel language's `{source: OWNER_RECORDING\|TTS, voice_id, speaking_rate 0.8–1.2}` plus every registry voice with licence, commercial flag, installed, accepted and the reason it is blocked. PUT refuses a blocked voice (409 `VOICE_BLOCKED`) | view `content.view` · save `content.edit` |
| POST | `/channels/{id}/voice/preview` ⚙ | `{voice_id, text ≤ 300}` → 202, job `media.voice_preview`; the sample's `preview_url` then appears on the voice | `content.edit` |
| POST | `/voices/{voice_id}/listening-check` | `{accepted}`: the owner listened (voices with `listening_check`, e.g. Urdu) | `content.approve` |
| GET | `/projects/{id}/narration` | NarrationOut: scenes with takes (source, voice, duration, `audio_url`), missing count, total, voice settings, running job | `content.view` |
| POST | `/projects/{id}/scenes/{scene_id}/recording` ⚙ | raw `audio/wav` body (16-bit, 16–48 kHz, ≤ 10 min, ≤ 60 MB; else 413/415) → 202, job `media.recording` cleans it (trim, −1 dBFS peak) and selects it | `content.edit` |
| POST | `/narration/{id}/select` | choose take (409 after VOICEOVER) | `content.edit` |
| POST | `/projects/{id}/commands/retry-voice` · `finish-narration` | speak TubeForge's takes again (your recordings stay) · **Use this narration** → ASSEMBLY (guards `narration_complete`, `voice_consent_valid`) | `content.edit` |

**Phase 8 step C (built 2026-11-28, ADR-0033).** Narration takes need no recording token: they are the owner's own content uploaded as WAV. Live-recording tokens stay for voice-profile samples and consent (step D, below). The browser recorder asks for the browser's noise suppression, echo cancellation and automatic gain; the worker trims and levels.
| GET | `/voice-profiles` | own profiles (state, samples, seconds needed, last consent result, clone installed, verify/preview job, `problem` = why the last check could not run, `recordings[]`, `channels[]`) | `voice.profile` (owner only) |
| POST | `/voice-profiles/{id}/recording-session` | `{purpose: SAMPLE\|CONSENT}` → `{token, prompt_text, one_time_code?, expires_at}` (single use, 10 min) — built in Phase 8 D | `voice.profile` |
| POST | `/voice-profiles/{id}/samples` · `/consent` ⚙ | raw `audio/wav` + header `X-Recording-Token`; consent queues `voice.verify` | `voice.profile` |
| POST | `/voice-profiles/{id}/commands/{cmd}` | `samples-done, disable, enable, delete, record-consent-again` (delete wipes samples, consent audio, the clone sample, embedding, clone takes; needs the password again; `record-consent-again` from VERIFYING when no check is running) | `voice.profile` |
| GET | `/voice-profiles/{id}/recordings/{asset_id}/audio` | the owner's own recording (sample, consent or clone sample) as `audio/wav`, decrypted on request, `Cache-Control: no-store`, audited `voice_profile.recording_played`; the profile lists them in `recordings[]` — owner report 2026-12-26, ADR-0019 amendment | `voice.profile` |
| DELETE | `/voice-profiles/{id}/samples/{asset_id}` | remove one sample while RECORDING_SAMPLES (file deleted, minutes reduced) | `voice.profile` |
| POST | `/voice-profiles/{id}/preview` ⚙ | `{voice_id, text ≤ 300}` → 202, job `voice.clone_preview`: a sentence in the cloned voice, kept encrypted on the profile (`preview_asset_id`), no rights record (never rendered) | `voice.profile` |
| POST | `/voice-profiles/{id}/apply` | `{channel_ids[], voice_id?}` → per channel `{applied, message}`: saves each channel's voice as OWNER_CLONE (base voice: the given one, else the channel's, else the default for its language; a blocked voice is refused per channel). The profile lists `channels[]` using it | `voice.profile` + `channel.manage` |
| PUT | `/projects/{id}/voice` | `{use: CHANNEL\|OWNER_CLONE, voice_profile_id?}` → NarrationOut with `video_voice`: this video only narrates in the cloned voice (`video_projects.voice`); then `retry-voice` speaks the scenes again, own recordings stay | `content.edit` |
| POST | `/voice-profiles` 🔁 | `{label, engine}` → RECORDING_SAMPLES | `voice.profile` |
| POST | `/voice-profiles/{id}/samples/session` | → `{recording_token, prompt_text}` | `voice.profile` |
| POST | `/voice-profiles/{id}/samples` (multipart) | live recording + token | `voice.profile` |
| POST | `/voice-profiles/{id}/consent/start` | → `{consent_text, one_time_code, recording_token}` | `voice.profile` |
| POST | `/voice-profiles/{id}/consent` (multipart) ⚙ | consent recording + token → VERIFYING → READY/REJECTED | `voice.profile` |
| POST | `/voice-profiles/{id}/commands/{cmd}` | `disable, enable` | `voice.profile` |
| DELETE | `/voice-profiles/{id}` 🔐 | → DELETED + purge job | `voice.profile` |

### 4.8a Your own photos and clips (Phase 8 step D3)

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| POST | `/projects/{id}/scenes/{scene_id}/media?template_id&source&confirm&caption&licence_name&licence_url&source_url&commercial_use_allowed&editorial_only&attribution_text` ⚙ | raw photo (PNG/JPEG/WebP ≤ 20 MB) or clip (MP4/WebM/MOV ≤ 150 MB) for a media template (`ken_burns_photo`, `owner_cam_frame`, `screen_recording_frame`, `map_highlight`); `source` OWN / LICENSED (needs the licence name) / CC0 / PUBLIC_DOMAIN (need the source page); the file gets its rights record; on a monetised channel a non-commercial or editorial-only file is refused (409); 202 → job `media.scene_media` draws the scene, the keyframe inherits the file's rights | `content.edit` |
| POST | `/assets/{id}/licence-proof` | raw PDF/PNG/JPEG ≤ 10 MB → a `LICENCE_PROOF` asset linked as `asset_rights.proof_asset_id`, rights marked verified by you | `asset.edit` |

### 4.9a Background music (Phase 8 step D)

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/music?mood=` | moods and tracks (each with licence, credit, commercial flag, `audio_url`) | `content.view` |
| POST | `/music/beds` ⚙ | `{mood (17 moods, Phase 15S S1), seconds 10–300, variation 1–3}` → 202, job `media.music_bed` (an original TubeForge bed, SYSTEM_GENERATED) | `content.edit` |
| POST | `/music?title&source&confirm&mood&attribution_text&source_url` | raw WAV/MP3/OGG ≤ 40 MB; source `OWN` (OWNER_CREATED), `YOUTUBE_AUDIO_LIBRARY` (basis YOUTUBE_AUDIO_LIBRARY, with the credit text if asked), `CC0` (needs the https source page); `confirm` required | `content.edit` |
| GET | `/ambience?sound=` | Phase 15S S2: the 15 kinds of sound (`{id, label, group}`) and the sounds in the library (`AUDIO_SFX`, each with licence, credit, commercial flag, `audio_url`) | `content.view` |
| POST | `/ambience/make` ⚙ | `{sound, seconds 10–300}` → 202, job `media.ambience` (an original TubeForge sound, SYSTEM_GENERATED, loops without a seam) | `content.edit` |
| POST | `/ambience?title&source&confirm&sound&attribution_text&source_url` | a real recording: raw WAV/MP3/OGG ≤ 40 MB, the same sources and checks as music import | `content.edit` |
| GET/PUT | `/projects/{id}/ambience` | Phase 15S S3 (GET also lists the video's `scenes` with the sounds their words suggest; each layer says `auto`): `{layers: [{asset_id, volume_db −30…0, scene_ids \| null}] ≤ 8}`; each an `AUDIO_SFX` with rights (409 `MUSIC_BLOCKED` if not commercial on a monetised channel; 422 for another kind or scenes not of this video); stored in `video_projects.ambience`; on an existing cut → new cut version + preview (`cut_version`), a cut in review goes back to assembly | view `content.view` · set `content.edit` |
| GET/PUT | `/channels/{id}/sound-style` | Phase 15S S4: `{style: {mood, ambience ≤ 3, scene_sounds} \| null}`; GET adds `suggested` (local rules from the blueprint); stored in `channels.sound_style`; audit `channel.sound_style_set`; new cuts of the channel's videos then get music and ambience chosen automatically (never replacing the video's own choice) | view `channel.view` · set `channel.manage` |
| GET/PUT | `/projects/{id}/music` | `{asset_id \| null, volume_db −30…−6}`; a non-commercial track is refused on a monetised channel (409 `MUSIC_BLOCKED`); stored in `video_projects.music`, mixed in Phase 9; since Phase 15S also put on an existing cut (`cut_version`) | view `content.view` · set `content.edit` |

### 4.10 Timeline, render, captions

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/projects/{id}/timeline` · `/timeline/versions` | latest / list | `content.view` |
| PUT | `/projects/{id}/timeline` | TimelineIn (validated: rights OK for every asset, durations) → new version | `content.edit` |
| POST | `/projects/{id}/timeline/assemble` 🔁⚙ | auto-assemble from storyboard + narration | `content.edit` |
| POST | `/projects/{id}/renders` 🔁⚙ | `{kind: PROXY\|FINAL, timeline_version_id}` | `render.run` |
| GET | `/renders` · `/renders/{id}` | Page[RenderJobOut] (filter state, kind, channel) incl. QC report | `content.view` |
| POST | `/renders/{id}/commands/{cmd}` 🔁 | `cancel, retry, start-now` | `render.run` |
| DELETE | `/renders/{id}` | → `{id, freed_bytes}`. Deletes an old render: its video file leaves the disk and it is hidden from the lists (row kept for the history; `render_jobs.deleted_at`, 0042). 409 `NOT_DELETABLE` for the project's final video, the preview waiting for review, or a render still running (owner request 2026-12-27). `RenderOut` has `can_delete` and `delete_blocked` | `render.run` |
| POST | `/renders/{id}/override` 🔁🔒 | `{reason}` (20–1000 characters; re-auth) → RenderOut. Accepts the WARNING findings of the newest final's quality report (Phase 9 step D) | `content.approve` |
| GET | `/projects/{id}/captions` | tracks | `content.view` |
| POST | `/projects/{id}/captions/generate` 🔁⚙ | `{languages[]}` | `content.edit` |
| PUT | `/captions/{id}` | edited SRT/VTT text → new asset, `OWNER_EDITED`, `owner_reviewed=true` | `content.edit` |

**As built (Phase 10 step C, captions):** `GET /projects/{id}/captions` → `CaptionsOut {project_state, format, working_title, language, duration_s, can_generate, why_not, editable, tracks[CaptionTrackOut], limits, job}`; a track has `id, language, rtl, format (SRT), method (SCRIPT_ALIGNED|OWNER_EDITED), version, owner_reviewed, needs_review (Urdu), stale (timed on an older final), sync {status PASS|FAIL|NOT_MEASURED, tolerance_ms 200, max_offset_ms, checked, failed[{cue, scene, code OFFSET|SILENCE|MISSING, offset_ms, message}]}, issues[{cue, level, code, message}], cues[{start_s, end_s, text}], srt_url, vtt_url, updated_at`. `POST …/captions/generate` 🔁 `{languages: [] or [channel language]}` → 202 (another language → 409 `NOT_NOW`: translations are not made yet). `PUT /captions/{id}` 🔁 `{base_version, cues[]}` → 201 with the view: a new SRT file, `method` OWNER_EDITED, `owner_reviewed=true`; 422 `CAPTION_RULES` with `errors[{field: "cue.N", cue, code, message}]` (empty, end before start, overlap, past the end, `<`/`>`); 409 `NOT_ALLOWED` for a stale version or after packaging. Added: `POST /captions/{id}/review` 🔁 `{base_version}` (the owner has read them) and `GET /captions/{id}/file?format=srt|vtt` (download). The job is `content.captions` (heavy queue, FFmpeg), queued with the thumbnails and SEO at PACKAGING. Migration 0028 adds `caption_tracks.version`, `render_job_id`, `notes` (speech spans per narration clip, rule check, earlier files) and `updated_at`.

### 4.10a External editors (ADR-0021, optional)

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/external-editors` | registry with enabled flag, supports video/thumbnail, licence notes | `content.view` |
| PATCH | `/external-editors/{code}` | `{enabled, exe_path?, url?}` (exe path must exist and end in `.exe`; URL https) | `settings.manage` |
| POST | `/external-editors` | custom editor `{name, kind, supports_video, supports_thumbnail, launch_type, exe_path?, url?}` | `settings.manage` |
| POST | `/projects/{id}/external-edit` 🔁 | `{subject: VIDEO\|THUMBNAIL, editor_code, source: FINAL_RENDER\|PROXY\|THUMBNAIL_ID}` → session + hand-off path. Launches the exe or returns the URL to open. Project → EXTERNAL_EDITING for VIDEO. | `content.edit` |
| POST | `/external-edit-sessions/{id}/return` (multipart) 🔁 | exported file (or picks the file found in `return\`) + declaration JSON → asset + checks ⚙ | `content.edit` |
| POST | `/external-edit-sessions/{id}/cancel` | | `content.edit` |
| GET | `/external-edit-sessions?project_id=` | sessions | `content.view` |

**As built (Phase 9 step E):** `PATCH /external-editors/{code}` also needs recent re-authentication. `POST /projects/{id}/external-edit` takes `{editor_code}` (video only; thumbnails come in Phase 10) and returns the session (202); the folder is filled by the `external_edit.handoff` maintenance job. The return is two steps instead of one multipart call: `PUT /external-edit-sessions/{id}/upload?name=` (raw body ≤ 20 GB into `return\`, optional when the file was saved there by hand) and `PUT …/proof` (PDF/PNG/JPG ≤ 10 MB), then `POST …/return` `{file_name, declaration}` → the render job in `QC_CHECK` (202; 409 `BLOCKED_LIBRARY_ITEM` or `NOT_NOW`). Also `GET /external-edit-sessions/{id}`, `POST …/open` (`{opened}`: false when not on Windows) and `POST /projects/{id}/use-built-in-final`. Renders now carry `editor_name` and `is_master`.

### 4.11 Thumbnails, SEO, disclosure

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| POST | `/projects/{id}/thumbnails/generate` 🔁⚙ | `{count ≥ 3, aspect, concepts?[]}` | `content.edit` |
| POST | `/projects/{id}/thumbnails` (multipart) | owner-made thumbnail → checks run | `content.edit` |
| GET | `/projects/{id}/thumbnails` | with checks + small-size previews | `content.view` |
| POST | `/thumbnails/{id}/select` | | `content.approve` |
| POST | `/projects/{id}/seo/generate` 🔁⚙ | | `content.edit` |
| GET/PUT | `/projects/{id}/seo` | SEOPackageIn (new version, If-Match). Validation: lengths, chapters vs render | `content.edit` |
| POST | `/projects/{id}/seo/made-for-kids` 🔁 | `{made_for_kids: bool}` — **OWNER only** | `publish.decide` |
| GET | `/projects/{id}/disclosure` | DisclosureOut (recommended value + reasons) | `content.view` |
| POST | `/projects/{id}/disclosure/confirm` 🔁 | `{value: bool}` — OWNER confirms | `publish.decide` |

**As built (Phase 10 step A):** `GET /projects/{id}/thumbnails` → `ThumbnailsOut {project_state, format, working_title, thumbnail_text, can_generate, why_not, selected_id, thumbnails[ThumbnailOut], job}`; each `ThumbnailOut` has `batch, aspect, concept, overlay_text, source (AGENT|CODE|OWNER|EDIT), layout, base, frame_time_s, honesty_check, promise_change, checks[{code,status,detail}], passed_checks, selected, image_url, width, height, size_bytes, can_edit`. `POST …/thumbnails/generate` 🔁 takes `{instruction ≤ 300}` (a wish for the batch; count and aspect come from the project) → 202; 409 `NOT_NOW` before packaging or without a final, `EMERGENCY_STOP`. `POST /projects/{id}/thumbnails` 🔁 takes the raw JPEG/PNG body (not multipart, like the voice recordings) with `?confirm_owned=true&overlay_text=` → 201; 422 `CONFIRM_OWNERSHIP`, 413, 415. `POST /thumbnails/{id}/edit` 🔁 `{overlay_text ≤ 40, layout}` → a new variant on the same picture (201). `POST /thumbnails/{id}/select` 🔁 (`content.approve`): 409 when a check failed; only one is chosen, stored as `video_projects.selected_thumbnail_id`. The job is `content.thumbnails` (heavy queue), queued when the project reaches PACKAGING.

**As built (Phase 10 step B):** `GET /projects/{id}/seo` → `SeoOut {project_state, format, working_title, duration_s, can_generate, why_not, editable, package, versions, disclosure, limits, job}`; `package` = `PackageOut {id, version, created_by_type, made_by (AGENT|AGENT+CODE|CODE|OWNER), title_options, selected_title, description, description_bytes, tags, tags_chars, hashtags, chapters[{start_s,title}], playlist_suggestions, category_hint, made_for_kids_hint, made_for_kids, default_language, issues[{field,level,code,message}], dropped[], created_at}`; `disclosure` = `{recommended_value, reasons[{element,realistic,trigger,rule_ref}], created_at}`. `POST …/seo/generate` 🔁 `{instruction ≤ 300}` → 202; 409 `NOT_NOW` before packaging, `EMERGENCY_STOP`. `PUT /projects/{id}/seo` 🔁 `{base_version, title_options, selected_title, description, tags, hashtags, chapters}` → 201 with a new version (`created_by_type` OWNER); 409 `NOT_ALLOWED` when the version is stale or the project is past packaging; 422 `SEO_RULES` with `errors[{field,code,message}]` for every ERROR (title > 100 or with `<`/`>`, description > 5000 bytes, tags > 500 characters, chapters not from 0:00, fewer than 3, under 10 s, out of order or after the end, chapters on a Short, misleading phrases); warnings are stored in `misleading_check`. The job is `content.seo` (agents queue), queued with the thumbnails when the project reaches PACKAGING. The disclosure is computed in code (`tubeforge/content/disclosure.py`) from the final timeline's asset origins and the external-edit declaration and stored in `disclosure_assessments`; `made-for-kids` and `disclosure/confirm` come with step D. Migration 0027 adds `seo_packages.created_by_type`, `created_by_id`, `notes`.

**As built (Phase 10 step D):** `POST /projects/{id}/seo/made-for-kids` 🔁 `{made_for_kids: bool}` (required, no default; `publish.decide`) → 200 `SeoOut`: stored on the newest `seo_packages` row with who and when, and `content_sha256` is recomputed. `GET /projects/{id}/disclosure` → `{disclosure, reason_min: 10, override_reason_min: 20}`; `POST /projects/{id}/disclosure/confirm` 🔁 `{value, reason ≤ 500}` (`publish.decide`) → 200 `SeoOut`; the reason needs ≥ 10 characters, ≥ 20 when choosing `false` against a `true` recommendation; stored on the newest assessment (`owner_confirmed_value`, `owner_reason` — migration 0029 —, `confirmed_by`, `confirmed_at`) and carried to a new assessment when the recommendation and reasons are unchanged. `GET /projects/{id}/packaging` → `PackagingOut {project_state, items[{code: thumbnails|thumbnail_chosen|title|chapters|captions|made_for_kids|ai_label, ok, detail, link}], ready, can_submit, can_reopen, note}`. `POST …/packaging/submit` 🔁 (`content.approve`) runs `package_ready` (actor ORCH) with the checklist facts as the guard payload → PACKAGING → QC_AUDIT; `POST …/packaging/reopen` 🔁 runs `reopen_packaging` (QC_AUDIT → PACKAGING, OWNER). Decisions are only possible in PACKAGING or BLOCKED; every refusal → 409 `NOT_ALLOWED` with the reason. Audited: `seo.made_for_kids`, `disclosure.confirmed`, `packaging.submitted`, `packaging.reopened`.

**As built (Phase 11 step A):** `PackagingOut` adds `audits[{kind CONTENT|COPYRIGHT|POLICY|QUALITY|THUMBNAIL, result, score, critical, overridden, findings[{code, severity, message, remediation, overridable}], created_at}]` (the newest report of each kind; quality for the current final file). `POST …/packaging/submit` also queues `audit.preupload`; `POST …/packaging/reopen` runs `fix_packaging` when the project is BLOCKED. **Phase 11 step B:** `PackagingOut` adds `originality_score` (0–100 or null) and `min_originality_score`; `reopen` also runs `request_changes` from READY_FOR_APPROVAL; the `audit.preupload` job builds a Gateway for the A22 classifier.

### 4.12 Audits & approvals

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/projects/{id}/audits` | latest report per type + history | `audit.view` |
| POST | `/projects/{id}/audits/run` 🔁⚙ | re-run (e.g. after fixes) | `content.edit` |
| GET | `/audits` | Page (filter result, type, channel, critical) — Policy Center | `audit.view` |
| POST | `/audit-reports/{id}/override` 🔁🔐 | OverrideIn `{reason ≥ 20}`. Refused for copyright-critical | `audit.override` (owner) |
| GET | `/approvals` | Page[ApprovalOut] (filter state=PENDING, subject_type, channel) | `approval.view` |
| GET | `/approvals/{id}` | with subject preview (render link, metadata, thumbnail, audit summary, diff since last approval) | `approval.view` |
| POST | `/approvals/{id}/decision` 🔁 | ApprovalDecisionIn `{decision: APPROVE\|REQUEST_CHANGES\|REJECT, comment?, subject_sha256, upload_choices?}` — `subject_sha256` must match the current subject (else 422 `APPROVAL_STALE`) | depends on subject (`publish.decide` for UPLOAD_PACKAGE) |

**As built (Phase 11 step F):** `GET /approvals` filters `state` (default PENDING, or ALL), `subject_type`, `channel_id`, cursor; rows carry `subject_label`, `title`, `channel_name`, and the page `pending`. `GET /approvals/{id}`: for UPLOAD_PACKAGE the package (`title`, `description`, `tags`, `final_url`, `thumbnail_url`, `made_for_kids`, `contains_synthetic_media` with the reason), the newest final checks, `stale` (the package changed since the request), `can_decide`/`why_not`, `private_only`, and after a decision the `choices`; other subjects (a cut) give `decide_href` and are decided on their own page (409 here). The decision: approving needs the password again (`REAUTH_REQUIRED`); REQUEST_CHANGES and REJECT need a comment (400) and send the video back to packaging; APPROVE re-checks every final check, needs `upload_choices` whose made-for-kids and AI label equal the package's (409: change it in packaging) and runs `approve_publish` (privacy, schedule ≥ 15 min and private-only guards); a changed package → the request expires, a new one opens, 422 `APPROVAL_STALE`. Audit log `approval.approve|request_changes|reject` with the package hash.

`UploadChoicesIn` = `{privacy_status: private|unlisted|public (required), publish_at?: datetime, made_for_kids: bool (required), contains_synthetic_media: bool (required), notify_subscribers: bool, playlist_ids?: [], caption_languages?: []}`. The server re-validates against ADR-0016 and the I-1…I-12 invariants.

**As built (Phase 11 step C):** `GET /audits` → `{items[AuditRowOut {id, project_id, project_title, project_state, channel_id, channel_name, audit_type, result, score, critical, overridden, created_at}], next_cursor, summary {blocked, warnings_30d, overrides_30d}}` (filters `result`, `audit_type`, `channel_id`, `critical`; `limit` ≤ 100; newest first). `GET /audit-reports/{id}` → `AuditDetailOut {project_id, project_title, project_state, channel_name, auditor_agent, report: AuditOut, accepted {reason, by, created_at, carried}|null, min_reason}`. `GET /projects/{id}/audits` → `{project_id, project_state, latest[AuditOut], history[AuditOut]}`. `POST /audit-reports/{id}/override` (Idempotency-Key; re-authentication first, else 403 `REAUTH_REQUIRED`; reason < 20 after trimming → 400; refused → 409 `NOT_ALLOWED` with the reason) returns the detail. `AuditOut` adds `id`, `override_reason`, `can_override`, `why_not_override`, `subject_sha256`; findings add `evidence`, `responsible_agent`, `affected_component`. `POST /projects/{id}/audits/run` is not built: sending the package again re-runs the checks.

### 4.13 Uploads, schedule, quota

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/uploads` · `/uploads/{id}` | Page[UploadJobOut] incl. steps and progress | `upload.view` |
| POST | `/uploads/{id}/commands/{cmd}` 🔁 | `retry-step{step}, cancel` (cancel only before TRANSFERRING completes) | `upload.execute` |
| GET | `/schedule?from=&to=&channel_id=` | scheduled and planned releases | `upload.view` |
| PATCH | `/schedule/{upload_id}` 🔁 | `{publish_at}` → `videos.update` (needs a new approval if changed by > 0 s) | `publish.decide` |
| GET | `/quota` | QuotaStatusOut per project and bucket: used, held, limit, reserve, reset_at (PT + PKT), 7-day forecast | `upload.view` |
| GET/PUT | `/quota/config` | method costs, limits, reserve %, research share (+ source URL, verified_at) | `settings.manage` |

**As built (Phase 12, ADR-0042):** `GET /uploads` → Page[UploadJobOut]; `UploadJobOut` adds `project_title`, `publish_at`, `processing_status`, `steps[{name: thumbnail|captions|playlist, state: TODO|RUNNING|DONE|SKIPPED|LATER|RETRY|FAILED|WAITING_CONSENT, error}]` (empty for test uploads) and `can_retry_steps`. `POST /uploads/{id}/retry-steps` 🔁 (`upload.execute`; 202; nothing failed or waiting → 409 `NOTHING_TO_RETRY`) runs the failed or waiting steps again. `GET /schedule?channel_id=` → `ScheduleRowOut[] {upload_id, project_id, channel_id, title, project_state, privacy_status, publish_at, youtube_video_id, upload_state, can_reschedule}` (scheduled, private and published videos, soonest first). `POST /uploads/{id}/reschedule` 🔁 `{publish_at}` (`publish.decide` + recent re-authentication instead of a new approval: the video, title and thumbnail are unchanged) → `videos.update part=status` (private, the new `publishAt` ≥ now + 15 min, both flags explicit); refusals 409 `REFUSED_*` (Emergency Stop, kill switch, Private-only, too soon, not scheduled, missing force-ssl scope). `GET /channels/{id}/playlists` (`upload.view`) → `PlaylistOut[] {id, title, privacy_status, item_count}` via `playlists.list` (1 unit). The project command `start-upload` (state APPROVED, `upload.execute`) runs the preflight again and starts the upload; a refusal → 409 with the invariant code. The approval decision's `upload_choices` adds `playlist_id` (optional).

### 4.14 Analytics & growth & comments

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/analytics/channels/{id}?from=&to=&metrics=` | AnalyticsSeries (channel level) | `analytics.view` |
| GET | `/analytics/videos/{youtube_video_id}?from=&to=` | per-video series | `analytics.view` |
| POST | `/analytics/refresh` 🔁⚙ | `{channel_id}` | `analytics.view` |
| GET | `/growth/suggestions?channel_id=` | SuggestionOut[] with evidence | `analytics.view` |
| POST | `/growth/suggestions/{id}/decision` 🔁 | `{decision: ACCEPT\|REJECT}` | `content.approve` |
| GET | `/channels/{id}/comment-suggestions` | list (feature off by default) | `comments.moderate` |
| POST | `/comment-suggestions/{id}/decision` 🔁 | `{decision, edited_reply?}` → executes via SafeYouTubeClient if approved | `comments.moderate` |

*As built (Phase 13, ADR-0047/0048; replaces the analytics and growth rows above where they differ):*
- **Analytics:** `GET /channels/{id}/analytics?days=7|28|90` and `POST /channels/{id}/analytics/refresh` (see the Analytics Dashboard note in §4).
- **`GET /growth/suggestions?channel_id=`** (`analytics.view`) returns `GrowthOut`:
  - `permission`;
  - `ready` and `reason` (3 videos with 7 days of data are needed);
  - `last_run_at`;
  - `items`: undecided suggestions first, then the 20 latest decided ones. Each has `kind`, `suggestion`, `evidence` [{`fact_id`, `metric`, `value`, `comparison`}], `experiment`, `idea`, `idea_id`, `project_id`, `state`, `created_at` and `decided_at`.
- **`POST /growth/suggestions/{id}/decision`** 🔁 (`content.approve`) takes `{decision: ACCEPT|REJECT}`.

*As built (Phase 13 step D, ADR-0049; replaces the two comment rows above):* all `comments.moderate`.
- **`GET /channels/{id}/comment-suggestions`** → `CommentsOut` {`enabled`, `connected`, `permission`, `last_fetched_at`, `items`: undecided first, then the 30 latest decided}. Each item: `youtube_comment_id`, `youtube_video_id`, `video_title` (when TubeForge made the video), `author`, `text` (untrusted, plain text), `published_at`, `like_count`, `comment_kind`, `suggestion_kind`, `suggested_reply`, `reason`, `state` (NEW, EXECUTED, REJECTED), `executed_action`, `executed_reply`, `last_error`, `fetched_at`, `expires_at`, `decided_at`.
- **`PUT /channels/{id}/comment-assistant`** `{enabled}` → `{enabled, permission}`; off deletes undecided suggestions; audit `comments.assistant_enabled|disabled`.
- **`POST /channels/{id}/comments/run`** 🔁 → 202 `{job_id}` (`null` when a check is already waiting). 409 `NOT_ENABLED`, `NOT_CONNECTED`, `NEEDS_PERMISSION`, `STOPPED`. Audit `comments.run_requested`.
- **`POST /comment-suggestions/{id}/decision`** 🔁 `{decision: APPROVE|REJECT, action?: REPLY|HOLD_FOR_REVIEW|MARK_SPAM, reply? ≤ 1000}` → the item. APPROVE checks in order: `NOTHING_TO_DO`, `INVALID_REPLY` (422), not ready (409), `STOPPED`, `PUBLISHING_STOPPED` (reply only); then runs the action at once via SafeYouTubeClient (`comments.insert` or `comments.setModerationStatus`, quota reserved). A YouTube, quota or OAuth error keeps the item NEW with `last_error` (502 `YOUTUBE_ERROR` or 409). 409 `ALREADY_DECIDED`. Audit `comments.reply_posted|held_for_review|removed_as_spam|suggestion_rejected`. (No `yt.comment_action` job: the owner's click runs it directly.)
  - It answers 409 `ALREADY_DECIDED` when the suggestion was decided before.
  - ACCEPT on a suggestion with an `idea` creates that idea (state SUGGESTED) and returns its `idea_id`.
  - Nothing is applied to YouTube.
- **`POST /channels/{id}/growth/run`** (`content.approve`) queues `growth.run`, one waiting run per channel; `job_id` is null when a run is already waiting.
  - It answers 409 with `NOT_CONNECTED`, `NEEDS_PERMISSION`, `NOT_READY` or `STOPPED`.

### 4.15 Notifications

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/notifications` | Page (filter unread, severity, channel) | session |
| GET | `/notifications/summary` | `{unread, critical_unread}` for the bell | session |
| POST | `/notifications/{id}/read` · `/notifications/read-all` | | session |
| POST | `/notifications/{id}/delete` | 204; only a **read** notification (unread → 409 `NOTIFICATION_UNREAD`); its delivery rows go with it | session |
| POST | `/notifications/delete-read` | `{deleted}`: removes every read notification of the user; unread stay | session |
| GET | `/notification-settings` | `{quiet_hours, digest_time, channels[], events[]}`: each channel's state without secrets (Telegram code + start link while not linked) and the event × channel matrix `{enabled, digest, custom, locked}` (Phase 14; own paths so they never clash with `/notifications/{id}`) | `settings.manage` |
| PUT | `/notification-settings/quiet-hours` | `{start, end}` "HH:MM" in the owner's time zone (system_settings) | `settings.manage` |
| PUT | `/notification-settings/preferences` | `{items:[{event_type, channel, enabled, digest}], reset}`; CRITICAL rows are ignored (always on, at once) | `settings.manage` |
| POST | `/notification-channels/telegram/connect` | `{token}` → checked with getMe, stored encrypted; returns the code to send to the bot | `settings.manage` |
| POST | `/notification-channels/telegram/verify` | finds the private chat that sent `/start <code>` (getUpdates), links it and sends a welcome message | `settings.manage` |
| POST | `/notification-channels/email` | `{host, port 465/587, username, password?, from_addr, to_addr}`; saved, then a test e-mail; used only once a test works | `settings.manage` |
| GET | `/notification-channels/email/gmail` | Gmail alerts (ADR-0053): the Gmail-only Google client (masked client ID, project number and ID, publishing status, `has_secret`; never the secret) and every connected Gmail account with its status (WORKING · NOT_TESTED · RECONNECT · DISCONNECTED), sender flag, last problem and testing-mode end | `settings.manage` |
| PUT | `/notification-channels/email/gmail/client` | saves the Google client for Gmail only (secret write-only, encrypted; empty keeps it for the same client). A new client ID becomes active and accounts made with another client show "Reconnect required" (kept) | `settings.manage` |
| POST | `/notification-channels/email/gmail` | connect a Gmail account, or reconnect one with `{account_id}` (ADR-0052/0053): returns Google's sign-in address (`gmail.send` + `openid email`, PKCE, 10-min state, `prompt=consent`, `login_hint` on reconnect); `/oauth/callback` saves the account's token encrypted and sends a test e-mail | `settings.manage` |
| POST | `/notification-channels/email/gmail/accounts/{id}/test` · `/sender` · `/disconnect` | test e-mail from that account · send alerts from it · revoke its sign-in and mark it Disconnected (row kept) | `settings.manage` |
| POST | `/notification-channels/semrs` | `{push_url, data_url?, key?, daily_summary}`; https://cs.semrs.com only (ADR-0051); saved, then a test push | `settings.manage` |
| POST | `/notification-channels/{TELEGRAM\|EMAIL\|SEMRS}/test` · `/disconnect` | test message · forget the settings and cancel waiting messages | `settings.manage` |
| GET | `/notification-deliveries?channel=&limit=` | recent outside deliveries: state, attempts, last error, title | session |

Delivery (A29, `tubeforge.notify`): `notify.dispatch` every minute (notify queue) sends due messages and digests; `notify.semrs_summary` daily 09:05 PKT (ADR-0051).

### 4.16 Agents

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/agents` | AgentConfigOut[] + 24 h stats (runs, success %, p50 latency, tokens) | `agents.view` |
| GET | `/agents/{code}` · PATCH (If-Match) | config: enabled, provider_chain, limits, prompt_version. **Auditor agents cannot be disabled via API** (only paused through a kill switch with reason) | `agents.view` / `agents.manage` |
| GET | `/agents/{code}/prompts` | prompt versions (read-only; changed via repo + migration) | `agents.view` |
| GET | `/agent-runs` · `/agent-runs/{id}` | Page[AgentRunOut] (filter agent, status, project); input and output (redacted) | `agents.view` |
| POST | `/agents/{code}/run` 🔁 | `{input}` → 202 `{job_id}`; queues a test run (`agent.run`). 409 `NO_HANDLER` for agents not built yet (Phase 5: only `T00_HELLO`) | `agents.manage` |

*Implemented in Phase 5 (`api/v1/agents.py`).* Pause/resume uses the AGENT kill switch (`/system/kill-switches`), so it is the same switch the orchestrator and workers enforce. A `PATCH` that names an unknown provider in the chain returns 409 `UNKNOWN_PROVIDER`.

### 4.17 Providers, usage, costs

| Method | Path | Request → Response | Perm |
|---|---|---|---|
| GET | `/providers` | ProviderOut[] (tier, enabled, licence, commercial, data-use, limits, verified_at, re-verify due) | `providers.view` |
| PATCH | `/providers/{code}` | `{enabled, limits}` (Tier L/F). Enabling a provider with `data_use_training=true` warns about local-only channels | `providers.manage` |
| PUT | `/providers/{code}/credentials` | `{secret}` write-only | `providers.manage` |
| POST | `/providers/{code}/paid-activation/step1` 🔐 | `{acknowledge_cost: true}` → shows estimated costs | `providers.paid` |
| POST | `/providers/{code}/paid-activation/step2` 🔁🔐 | `{confirm_phrase: "ENABLE PAID <code>", monthly_cap}` (separate request, ≥ 60 s after step 1) | `providers.paid` |
| POST | `/providers/{code}/verify` | `{verified_url, notes}` → updates verified_at | `providers.manage` |
| GET | `/usage?period=day\|month` | UsageOut per provider and metric vs limit | `providers.view` |
| GET/PUT | `/budgets` | BudgetOut[] / `{scope, provider_code?, month, cap_minor}` 🔐 for raising caps | `providers.paid` |
| DELETE | `/providers/{code}/credentials` | removes the stored key (one key per family) | `providers.manage` |
| POST | `/providers/{code}/paid-activation/disable` | switches a paid provider off at once (no re-auth: turning money off must never be hard) | `providers.paid` |
| GET | `/costs/summary` | month spend vs caps, paid providers enabled, banner text | `providers.view` |

*Implemented in Phase 5 (`api/v1/providers.py`).* Provider codes contain `:` and `/` (`groq:openai/gpt-oss-20b`). Routes take them with a path converter whose segments are never `verify`, `credentials` or `paid-activation`, so a code may be sent with a raw or `%2F`-encoded slash. Keys are stored per family (`gemini`, `groq`); Ollama needs none (409 `NO_KEY_NEEDED`). Enabling a Tier P provider through `PATCH` returns 409 `USE_PAID_ACTIVATION`. Saving limits clears the "placeholder" flag.

### 4.18 Audit & security

| Method | Path | Response | Perm |
|---|---|---|---|
| GET | `/audit-log` | Page[AuditLogOut] (filter actor, action, entity, channel, from/to) | `security.view` |
| GET | `/audit-log/verify-chain` | `{ok, first_broken_id?}` | `security.view` |
| GET | `/security-events` | Page (filter kind, severity) | `security.view` |
| GET | `/security/posture` | checks: TOTP on, keyring OK, token health, backups recent, last dependency audit, Windows ESU hint, outbound allowlist status. **As built (Phase 11 step E):** `{security, system}` — the latest A30 report (`generated_at`, `worst`, `checks[]` of code/status/title/detail/fix) and the latest A31 report (`generated_at`, `agents_checked`, `jobs_running`, `chain_ok`, `chain_checked`, `anomalies[]`); each null until it has run once | `security.view` |
| GET | `/health-report?days=7` | **Phase 16 step B:** PRD §8 numbers for the last `days` (1–90) days, worked out from stored data each time: `{start, end, days, lines[] of key/label/value/target/status (OK/WARN/BAD/NONE)/detail, test_uploads}`. Lines: money, blocked_audit_uploads, unintended_public, reliability, duplicates, owner_wait, throughput, value_add, growth, disk. Job `mnt.health_weekly` (Mondays 09:10 PKT) sends the 7-day summary as notification `health.weekly` | `security.view` |
| POST | `/security/posture/run` | run A30 and A31 now (jobs `a30.posture`, `a31.system_scan`; a job still waiting is not queued twice; audit `security.posture_run`) → 202 `{queued}` | `security.view` |

## 5. Background jobs (Procrastinate task names)

| Queue | Task | Trigger |
|---|---|---|
| orchestrator | `orchestrate.on_event`, `orchestrate.reconcile` (every 2 min) | transitions / periodic |
| agents | `agent.run` (all 32 roles by `agent_code`) | orchestrator |
| heavy | `media.tts`, `media.voice_convert`, `media.voice_zero_shot`, `media.record_cleanup`, `media.stt_align`, `media.render`, `media.thumbnail_render`, `voice.verify_consent`, `voice.build_profile` | orchestrator / API |
| youtube | `yt.upload`, `yt.thumbnail`, `yt.captions`, `yt.playlist`, `yt.poll_processing`, `yt.track_publication`, `yt.test_upload`, `yt.comment_action` | orchestrator / API |
| notify | `notify.dispatch`, `notify.digest` (daily 09:00 PKT, weekly Mon) | events |
| maintenance | `mnt.token_health` (daily), `mnt.retention.*` (DATABASE_SCHEMA §15), `mnt.quota_forecast`, `mnt.health_sample` (1 min), `mnt.backup` (daily 03:00 PKT = 22:00 UTC; `mnt.backup_now`, `mnt.backup_restore_test` on request, ADR-0054), `mnt.reverify_reminders`, `mnt.api_inactivity_check`, `mnt.disk_guard` | periodic |

## 6. Contract tests (Phase 3+)
- Schemathesis-style property tests against the committed OpenAPI: every endpoint returns documented status codes and schemas only.
- Authz matrix (route × role × channel scope).
- Idempotency: same key + same body → same response. Same key + different body → 422 `IDEMPOTENCY_MISMATCH`.
- Command guards: each `commands/{cmd}` with each failed guard → 409 `GUARD_FAILED` listing that guard.
- Every write produces exactly one `audit_log` row.
