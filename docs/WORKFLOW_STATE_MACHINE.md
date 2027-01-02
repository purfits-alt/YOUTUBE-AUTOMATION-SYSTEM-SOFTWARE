# Workflow State Machines

**Version:** 1.0 (approved at C3, 2026-11-08) · **Date:** 2026-11-08
**Owner of all transitions:** Master Orchestrator (`SYSTEM_ARCHITECTURE.md` §4-C).

## 0. Rules that apply to every state machine

1. **Persisted and atomic.** A transition is one DB transaction:
   - lock the entity row (`SELECT … FOR UPDATE`)
   - check the guard
   - write the new state
   - insert a `workflow_transitions` row (entity, from, to, event, actor, reason, idempotency key, timestamp)
   - insert an `audit_log` row
   - enqueue the next job(s)
2. **Idempotent.** `(entity_id, idempotency_key)` is unique in `workflow_transitions`. Replaying an event is a no-op that returns the existing result.
3. **Resumable.** On restart the orchestrator scans for entities whose state expects a job and has no live job, and re-enqueues them (a "reconciler" periodic job, every 2 min). It also queues channel art (`media.channel_art`) once for an approved blueprint that has no logo or banner yet and no run since its approval (owner request 2026-12-14). **Video stations** (owner report 2026-12-28, "work not forwarded to the next stage"): a video at RESEARCHING, SCRIPTING, STORYBOARDING, ASSET_GENERATION, VOICEOVER or ASSEMBLY for more than 5 minutes with no live job gets its station job again when the last run was lost or stopped mid-run (its progress row still QUEUED/RUNNING, e.g. the PC or TubeForge was stopped or updated) or finished once without moving the video on (not at VOICEOVER, where a finished job means the owner listens and presses *Use this narration*, and not at ASSEMBLY while the cut's preview render is still working); a run that stopped with a reason (FAILED, WAITING) is left for the owner (Retry), and a run that finished twice without moving on is not repeated. Station jobs whose worker died are handed back like upload jobs.
4. **Actors.**
   - `OWNER` — human, via the API.
   - `ORCH` — the orchestrator's automatic rules.
   - `AGENT:<id>` — task completion.
   - `AUDITOR:<id>` — an independent audit.
   - `SYSTEM` — monitors such as token health, quota or emergency stop.
5. **Universal states** (any non-terminal state can move to them):
   - `PAUSED` — by Emergency Stop, a kill switch or the owner. It stores `resume_to` = the previous state. Resuming needs an OWNER action. A SYSTEM resume is allowed only for quota and resource waits.
   - `CANCELLED` — OWNER only. Terminal, except that the owner can **reopen** a cancelled video project (ADR-0056): it moves to `PAUSED` with `resume_to` = the stage it was cancelled in (from the final checks on: `PACKAGING`; `UPLOADING` or later: not possible). Entering `CANCELLED` cancels the video's unfinished renders.
   - `FAILED` — SYSTEM/AGENT after retries are exhausted. OWNER may retry, which moves the entity back to the last stable state.
6. **Mode-dependent approvals.** "Owner approval" gates below apply in MANUAL mode. In SEMI-AUTOMATIC mode only the gates marked **[S]** remain. In FULLY-AUTOMATIC mode only gates marked **[F]** remain; the others are satisfied by an **auto-approval record** produced by the owner-accepted rule set, if the rule conditions hold (audit scores ≥ thresholds, topic allowed, caps not exceeded, not in quiet hours). **As built (2026-12-28):** in SEMI-AUTOMATIC mode a research brief with no contradicted claims and a promise the research backs moves on to the script by itself (`approve_research` by ORCH, then `content.script`); any other brief waits for the owner. The script and the rough cut stay owner gates ([S]), as does every Approval Request.
7. **Emergency Stop** blocks every transition except → `PAUSED` / `CANCELLED`.

---

## 1. Channel

```mermaid
stateDiagram-v2
    [*] --> PROPOSED : blueprint generated (AGENT channel_strategy)
    PROPOSED --> APPROVED : OWNER approves blueprint
    PROPOSED --> REJECTED : OWNER rejects
    APPROVED --> ONBOARDING : OWNER starts guided setup
    ONBOARDING --> CONNECTED : OAuth ok AND owner confirmed channel identity
    CONNECTED --> ACTIVE : test private upload succeeded (≥1) AND privacy policy URL set
    ACTIVE --> PAUSED : OWNER / kill switch / Emergency Stop
    PAUSED --> ACTIVE : OWNER resumes (guards re-checked)
    CONNECTED --> NEEDS_REAUTH : SYSTEM token invalid_grant / revoked
    ACTIVE --> NEEDS_REAUTH : SYSTEM token invalid_grant / revoked
    NEEDS_REAUTH --> ACTIVE : OWNER re-authorises (same channel ID verified)
    ACTIVE --> DISCONNECTING : OWNER disconnects
    NEEDS_REAUTH --> DISCONNECTING : OWNER disconnects
    DISCONNECTING --> DISCONNECTED : token revoked AND API data deleted (≤ 7 days, DP-4)
    DISCONNECTED --> ONBOARDING : OWNER reconnects
    REJECTED --> [*]
```

| Transition | Guard | Side effects |
|---|---|---|
| ONBOARDING → CONNECTED | `channels.list(mine)` ID == ID the owner confirmed. Scopes granted ⊇ required. | Store encrypted token. Set `private_only_mode = ON`. |
| CONNECTED → ACTIVE | ≥ 1 successful private test upload (`is_test`) on a test channel **or** on this channel. Privacy-policy URL configured. | Enable job scheduling for the channel. |
| any → NEEDS_REAUTH | Token refresh fails with `invalid_grant` or 401. | Pause the channel's YouTube jobs. Critical notification. |
| DISCONNECTING → DISCONNECTED | Revoke call done (or token already invalid). Retention job purged YouTube API data for the channel. | Deletion deadline monitor closed. |
| `private_only_mode` OFF | OWNER only. ≥ 3 successful private test uploads. | Audit log + security event. |

Implementation (Phase 4, `channel_lifecycle.py`): every change writes `workflow_transitions` + `audit_log`. Beyond the diagram, the owner may also pause or disconnect a CONNECTED channel and disconnect a PAUSED or ONBOARDING one; a paused channel resumes to the state it was paused from.

## 2. Idea

```mermaid
stateDiagram-v2
    [*] --> SUGGESTED : AGENT idea_generation / OWNER manual
    SUGGESTED --> SHORTLISTED : OWNER
    SUGGESTED --> DISCARDED : OWNER / ORCH (expired trend, duplicate)
    SHORTLISTED --> SCHEDULED : OWNER assigns calendar date
    SHORTLISTED --> APPROVED : OWNER approves (creates Video Project)
    SCHEDULED --> APPROVED : OWNER / ORCH on date [S]
    APPROVED --> IN_PRODUCTION : project created
    IN_PRODUCTION --> PRODUCED : project PUBLISHED or PRIVATE_DONE
    DISCARDED --> [*]
    PRODUCED --> [*]
```

Guards:
- **→ APPROVED:** similarity to existing channel ideas and videos < threshold (default 0.85), or OWNER override with reason. Topic not on the channel's blocked list.
- **ORCH discard:** a trend-based idea past `expires_at`, unless shortlisted.

## 3. Video Project (long-form and Short share this machine; `format` = LONG | SHORT)

```mermaid
stateDiagram-v2
    [*] --> IDEA
    IDEA --> RESEARCHING : ORCH (idea approved)
    RESEARCHING --> RESEARCH_REVIEW : AGENT research + AGENT fact_check done
    RESEARCH_REVIEW --> RESEARCHING : OWNER requests changes
    RESEARCH_REVIEW --> SCRIPTING : OWNER approves
    SCRIPTING --> SCRIPT_REVIEW : AGENT scriptwriting + AGENT fact_check done
    SCRIPT_REVIEW --> SCRIPTING : OWNER requests changes
    SCRIPTING --> RESEARCHING : OWNER researches again (missing facts, 2026-12-06)
    SCRIPT_REVIEW --> RESEARCHING : OWNER researches again (missing facts, 2026-12-06)
    SCRIPT_REVIEW --> STORYBOARDING : OWNER approves [S] (no empty [[OWNER]] parts; value-add optional, ADR-0032)
    STORYBOARDING --> SCRIPT_REVIEW : OWNER reopens the script (ADR-0032)
    STORYBOARDING --> ASSET_GENERATION : AGENT storyboard done (OWNER review optional)
    ASSET_GENERATION --> VOICEOVER : all scenes have rights-cleared visuals
    VOICEOVER --> ASSEMBLY : narration complete (owner rec / owner clone / TTS)
    ASSEMBLY --> ROUGH_CUT_REVIEW : timeline JSON + proxy render ready
    ROUGH_CUT_REVIEW --> ASSEMBLY : OWNER requests changes
    ROUGH_CUT_REVIEW --> VOICEOVER : OWNER narrates again (new voice)
    ROUGH_CUT_REVIEW --> RENDERING : OWNER approves cut
    ROUGH_CUT_REVIEW --> EXTERNAL_EDITING : OWNER picks Edit with external app (optional, ADR-0021)
    PACKAGING --> EXTERNAL_EDITING : OWNER edits final video externally (optional)
    EXTERNAL_EDITING --> RENDERING : OWNER re-imports file + declaration (QC runs on the imported master)
    EXTERNAL_EDITING --> ROUGH_CUT_REVIEW : OWNER cancels external edit (built-in cut kept)
    EXTERNAL_EDITING --> PACKAGING : OWNER cancels an edit started in packaging (back_to_packaging)
    RENDERING --> PACKAGING : final render + QC report OK
    RENDERING --> RENDERING : QC failed, sound fixable – re-render, max 2
    RENDERING --> ASSEMBLY : caption track missing (Phase 10)
    RENDERING --> ROUGH_CUT_REVIEW : OWNER goes back to the cut (via ASSEMBLY, preview reused)
    PACKAGING --> QC_AUDIT : thumbnails ≥3 (one chosen), SEO package, captions, made-for-kids and AI-disclosure decisions
    QC_AUDIT --> PACKAGING : OWNER reopens packaging (reopen_packaging) before the audits run
    PACKAGING --> ASSEMBLY : OWNER goes back to the cut (reopen_cut, ADR-0041)
    QC_AUDIT --> BLOCKED : any audit FAILED (critical finding or score below threshold) and not overridden
    QC_AUDIT --> READY_FOR_APPROVAL : all audits ≥ thresholds
    BLOCKED --> ASSEMBLY : OWNER chooses fix path (or PACKAGING / SCRIPTING)
    BLOCKED --> READY_FOR_APPROVAL : OWNER override with reason (logged)
    READY_FOR_APPROVAL --> APPROVED : OWNER approves [S][F] – selects thumbnail, privacy, madeForKids, publish time
    READY_FOR_APPROVAL --> PACKAGING : OWNER requests changes
    APPROVED --> UPLOADING : ORCH creates Upload Job
    UPLOADING --> PROCESSING : video_id received
    PROCESSING --> SCHEDULED : privacy=private + publishAt set
    PROCESSING --> PRIVATE_DONE : privacy=private, no schedule (owner publishes in Studio)
    PROCESSING --> PUBLISHED : privacy=public/unlisted (approved)
    SCHEDULED --> PUBLISHED : SYSTEM detects publish time passed (videos.list status)
    PRIVATE_DONE --> PUBLISHED : SYSTEM detects owner made it public
    PUBLISHED --> ANALYZING : ORCH after 48 h
    ANALYZING --> ARCHIVED : ORCH after analysis window (default 28 days)
    ARCHIVED --> [*]
```

Universal: any non-terminal state → `PAUSED` | `CANCELLED` | `FAILED`. Owner only: `CANCELLED` → `PAUSED` (`reopen`, ADR-0056).

### Guard table (Video Project)

| Transition | Guard (all must hold) | Responsible |
|---|---|---|
| RESEARCH_REVIEW → SCRIPTING | Research brief valid. Every claim has ≥ 1 source. No `contradicted` claim without owner override. | OWNER |
| SCRIPT_REVIEW → STORYBOARDING | Script version locked. Fact-check: 0 `contradicted` (or override). **Owner value-add** fields: optional by default (`min_value_add_fields` = 0; the owner may set a minimum, ADR-0032). **No empty `[[OWNER: …]]` part** left in the spoken text (`owner_slots_filled`, ADR-0032). Estimated duration fits the format (SHORT ≤ 180 s). | OWNER [S] |
| STORYBOARDING → SCRIPT_REVIEW | Owner reopens the approved script (`reopen-script`); the lock is cleared and the next approval locks a version again (ADR-0032). | OWNER |
| ASSET_GENERATION → VOICEOVER | Every scene has ≥ 1 visual asset with a valid **rights record**. No asset with an editorial-only or non-commercial licence on a monetised channel. Stock purchases (if any) confirmed individually by the owner within budget. | ORCH |
| VOICEOVER → ASSEMBLY | Every scene has narration audio. If `voice_source = owner_clone`, a valid consent record exists for the voice profile. TTS voices have commercial-OK licences. | ORCH |
| ROUGH_CUT_REVIEW → RENDERING | Owner approved the specific timeline version hash. | OWNER |
| ROUGH_CUT_REVIEW → VOICEOVER | Owner presses *Narrate again in my voice* (`redo_voice`, owner report 2026-12-26): the voice was changed after the narration was made. TubeForge's takes are spoken again in the voice chosen now (own recordings stay); the owner presses *Use this narration* and a new cut and preview follow. | OWNER |
| RENDERING → PACKAGING | QC: duration matches the timeline (±0.1 s), required streams present, resolution and fps as configured, integrated loudness within ±1 LU of target, no black or frozen segment > 2 s (unless intended), no silence gap > 3 s (unless intended). | ORCH |
| PACKAGING → QC_AUDIT | ≥ 3 thumbnails pass technical checks and one of them is chosen. SEO: title ≤ 100 chars, chapters validated against the final duration. Captions synced. The owner's explicit `made_for_kids` decision. `containsSyntheticMedia` decision + reason present (Phase 10 step D: the owner presses *Send to the final checks*; ORCH runs the transition with the checklist facts). | ORCH |
| QC_AUDIT → PACKAGING | Owner reopens the package (`reopen_packaging`) to change it before the audits have run (Phase 10 step D). | OWNER |
| PACKAGING → ASSEMBLY | Owner goes back to the cut (`reopen_cut`, gap G7) to change pictures or captions; a new proxy is made, then the cut is approved again and the final rendered again. | OWNER |
| QC_AUDIT → READY_FOR_APPROVAL | All audit reports PASSED (content, copyright, policy, quality, thumbnail). Originality score ≥ threshold. Channel publishing caps would not be exceeded. | AUDITORS |
| BLOCKED → READY_FOR_APPROVAL | OWNER override with a written reason (≥ 20 chars). **Not available** for copyright-critical failures (missing rights record) — those must be fixed. | OWNER |
| READY_FOR_APPROVAL → APPROVED | Owner selected: thumbnail, final title, `privacyStatus` (explicit), `selfDeclaredMadeForKids` (explicit), `containsSyntheticMedia` (confirmed), publish time (optional). If Private-only mode is ON, privacy must be `private` and no `publishAt`. Approval record stores a hash of the exact metadata + render + thumbnail. | OWNER [S][F] |
| APPROVED → UPLOADING | Approval hash == current package hash (any change after approval invalidates it). Channel ACTIVE. Publishing kill switch OFF (for public or scheduled). | ORCH |

### 3a. Optional external editing (ADR-0021)
| Transition | Guard | Responsible |
|---|---|---|
| ROUGH_CUT_REVIEW / PACKAGING → EXTERNAL_EDITING | Editor enabled in Settings. Hand-off folder created. | OWNER |
| EXTERNAL_EDITING → RENDERING | Re-imported file present. **Declaration form complete** (app, plan, library assets + licences, AI content). In RENDERING the imported master skips FFmpeg rendering and goes straight to QC_CHECK. All later audits and approvals apply as normal (content hash changed → old approvals invalidated). | OWNER |
| EXTERNAL_EDITING → ROUGH_CUT_REVIEW | Owner cancels. The session is closed and the built-in timeline is kept. | OWNER |
| EXTERNAL_EDITING → PACKAGING | Owner cancels an edit that started in packaging (`back_to_packaging`, Phase 9 step E). The project's video stays as it was. | OWNER |

**Thumbnails:** the same round trip without a project-state change. The re-imported image becomes a new thumbnail variant (`origin = EXTERNAL_EDIT`) that must pass thumbnail checks and the rights declaration before it can be selected.

### What "auto-fixable" means (RENDERING → ASSEMBLY)
Loudness out of range (re-normalise), a small A/V drift (re-mux), or a missing caption track. After two loops the project goes to `FAILED` and the owner is notified.

**As built (Phase 9 step C, ADR-0039):** the loudness, true-peak and A/V-drift fixes do not go back to `ASSEMBLY`. The cut is unchanged, so sending it back would only ask the owner to approve the same cut again. The project stays in `RENDERING`: the render job is `QC_FAILED`, and a new final render of the same cut with `fix` is queued (at most 2 per cut). The `qc_failed_fixable` edge stays reserved for the missing-caption-track fix (A20, Phase 10). Any other failed check → project `fail` and a `render.qc_failed` notification; a passed check → `render_ok` (guard `qc_passed`) → `PACKAGING` and a `render.ready` notification.

**As built (Phase 9 step D):** after a failed final the owner has three ways on, all in the Video Studio:
- **Accept the warnings** (`POST /renders/{id}/override`): owner only, a reason of at least 20 characters, re-authentication. It is refused when any finding is CRITICAL or the render is not the newest final of the project. One `audit_overrides` row is written. A `FAILED` project is first resumed with `retry`; then `render_ok` runs with `qc.override_id`. The `qc_passed` guard accepts an override only when it exists, belongs to a QUALITY report of this project, has no critical finding and its reason is long enough.
- **Render the final again** (`retry`): back to `RENDERING`, which queues a new final.
- **Back to the cut** (`choose-fix-path` with `{target: "cut"}`): from `FAILED` the project is resumed with `retry`; then active final renders are cancelled and the new owner edge `RENDERING → ASSEMBLY` (`fix_cut`) is taken. A proxy of the current cut is queued, or the finished one is reused, which takes the project on to `ROUGH_CUT_REVIEW` straight away. The cut must then be approved again. `choose-fix-path` is also offered while the final renders.

## 4. Render Job

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> WAITING_RESOURCES : RAM/disk insufficient OR outside night window (final long-form)
    WAITING_RESOURCES --> QUEUED : SYSTEM re-check OK
    QUEUED --> RUNNING : heavy worker picks job
    RUNNING --> SEGMENT_DONE : segment n rendered (checkpoint)
    SEGMENT_DONE --> RUNNING : next segment
    SEGMENT_DONE --> CONCATENATING : all segments done
    CONCATENATING --> QC_CHECK
    QC_CHECK --> SUCCEEDED : QC pass
    QC_CHECK --> SUCCEEDED : proxy_ok (PROXY only - technical check)
    QC_CHECK --> QC_FAILED : QC fail
    RUNNING --> RETRYING : transient error / OOM
    RETRYING --> QUEUED : backoff elapsed (1 min, then 5 min)
    RETRYING --> FAILED : attempts exhausted (max 2 retries)
    RUNNING --> CANCELLED : Emergency Stop / OWNER / a newer cut (stops between scenes)
    SUCCEEDED --> [*]
    QC_FAILED --> [*]
    FAILED --> [*]
    CANCELLED --> [*]
```

Resume after a crash restarts from the last `SEGMENT_DONE` checkpoint. Proxy renders use the same machine with `kind = PROXY` (no night window).

**As built (Phase 9 step B):**
- One segment per scene. A finished segment is kept in the work folder with a marker of exactly what it contains (the scene, its transition and on-screen text, the preset). After a crash, a retry or a cancel, the next run reuses every matching segment. `segments_done` counts them; the `segment_done` and `concatenate` events are recorded once, when the last segment is finished (no workflow row per scene).
- `QUEUED → WAITING_RESOURCES` happens when free RAM is below the preset's need (proxy 1 GB, final 1.8–2.5 GB); the job tries again 5 minutes later. It also happens for a long-form **final** outside the night window (Settings, default 01:00–07:00 in the owner's time zone); the job is scheduled for the next window start. **Start now** runs it at once. Shorts and proxies never wait for the night.
- Emergency Stop: nothing starts while it is on. A running render stops after the current scene and becomes `CANCELLED`, keeping its finished scenes.
- `QC_CHECK → SUCCEEDED` (`proxy_ok`, guard `proxy_checked`) is for proxies only: the file has one video and one audio stream, the right size, and a length within 0.1 s. A final goes to A23 (job `a23.quality_check`, step C): `qc_pass` (guard `qc_passed`) or `qc_fail`, then `render.after_qc` moves the project (see §3 "As built").
- Proxy `SUCCEEDED` for the project's latest cut while the project is in `ASSEMBLY` → project `cut_ready` (ORCH) and an approval request `ROUGH_CUT` for that cut's SHA-256. The owner's **Approve the cut** records the approval and takes `approve_cut`; entering `RENDERING` queues the final render. An edit during the review sends the project back to `ASSEMBLY` and queues a new proxy; a newer cut cancels a proxy of an older cut that has not finished.
- A render that fails after its retries notifies the owner. A final that fails moves the project to `FAILED` (Retry on the project resumes rendering).

## 5. Upload Job

```mermaid
stateDiagram-v2
    [*] --> PREFLIGHT
    PREFLIGHT --> REJECTED : invariant violated (privacy unset, audit not passed, no/invalid approval, kill switch)
    PREFLIGHT --> WAITING_QUOTA : bucket insufficient
    WAITING_QUOTA --> PREFLIGHT : PT midnight reset
    PREFLIGHT --> SESSION_STARTED : quota reserved, resumable session URI persisted
    SESSION_STARTED --> TRANSFERRING
    TRANSFERRING --> TRANSFERRING : chunk ok (offset persisted)
    TRANSFERRING --> RESUMING : network error / crash
    RESUMING --> TRANSFERRING : status query → offset
    RESUMING --> FAILED : session expired AND retries exhausted
    TRANSFERRING --> UPLOADED : video_id returned (idempotency complete)
    UPLOADED --> SETTING_THUMBNAIL
    SETTING_THUMBNAIL --> SETTING_CAPTIONS
    SETTING_CAPTIONS --> SETTING_PLAYLIST
    SETTING_PLAYLIST --> POLLING_PROCESSING
    POLLING_PROCESSING --> COMPLETED : processingStatus=succeeded
    POLLING_PROCESSING --> PROCESSING_FAILED : processingStatus=failed/rejected
    REJECTED --> [*]
    COMPLETED --> [*]
    PROCESSING_FAILED --> [*]
    FAILED --> [*]
```

Notes:
- The DB enforces **one non-failed upload per (project_id, file_sha256)**. A second attempt reuses the existing job.
- If a session expired and the resumable upload cannot continue, a new session is created **only** after confirming via the uploads playlist (title + session time window + duration match, YOUTUBE_API_INTEGRATION §6) that the first attempt did not finish. This prevents duplicates without adding anything to the viewer-facing description.
- Each `SETTING_*` step is retried on its own. On permanent failure the job completes with a warning and the owner is notified (for example, thumbnail rejected → set manually in Studio).

## 6. Notification

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> SUPPRESSED : dedup key seen within window / preference off
    CREATED --> DEFERRED : quiet hours AND severity < CRITICAL
    CREATED --> DIGEST_PENDING : channel prefers digest
    DEFERRED --> QUEUED : quiet hours end
    DIGEST_PENDING --> QUEUED : digest time (daily 09h00 / weekly Mon 09h00 Asia/Karachi)
    CREATED --> QUEUED
    QUEUED --> SENT : provider accepted
    QUEUED --> RETRYING : 429 / 5xx
    RETRYING --> QUEUED : backoff (respect retry_after)
    RETRYING --> FAILED : attempts exhausted (5) → fallback to in-app
    SENT --> READ : owner opens (in-app)
    SUPPRESSED --> [*]
    READ --> [*]
    FAILED --> [*]
```

Each delivery channel (in-app, Telegram, email) has its own delivery row with this state machine. In-app delivery is always created.

## 7. Approval Request (used by every OWNER gate)

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> APPROVED : OWNER (or auto-rule in FULLY-AUTO with rule ID recorded)
    PENDING --> CHANGES_REQUESTED : OWNER with comment
    PENDING --> REJECTED : OWNER
    PENDING --> EXPIRED : subject changed (hash mismatch) / timeout (default 14 days)
    APPROVED --> INVALIDATED : subject content changed after approval
```

The approval record stores: subject type and ID, **subject content hash**, actor, mode, rule ID (if auto), comment and timestamp. Downstream guards compare the hash.

**As built (Phase 11 step F), UPLOAD_PACKAGE:** entering READY_FOR_APPROVAL opens the request; its hash covers the final file, the SEO package (and the chosen title and description), the chosen thumbnail file, made for kids and the AI label (`tubeforge/content/upload_package.py`). Going back to PACKAGING, BLOCKED or CANCELLED expires an open request. REQUEST_CHANGES and REJECT both send the project back to PACKAGING (`request_changes`); nothing is published. `release_problem` is the one independent re-check used by the decision, the upload preflight (I-4/I-5) and the upload runner: the project is APPROVED/UPLOADING, every final check passed or was accepted, and the approved hash equals the current package.

**As built (Phase 12, ADR-0042), the upload:** entering APPROVED starts the upload on its own (`on_enter` hook → `queue_upload`: preflight I-1…I-12, an Upload Job, `start_upload` with the approved hash, privacy and publish time, then `yt.upload` on the YouTube queue). A refused preflight is recorded and notified and the project **stays APPROVED**; once the cause is fixed the owner presses **Upload now** (project command `start-upload`, needs `upload.execute`; 409 with the refusal code otherwise). UPLOAD job: an expired session with no copy on the channel starts again (`RESUMING → SESSION_STARTED`, `new_session`, new quota reservation); a copy found by the duplicate guard is adopted. After `video_id_received` (→ PROCESSING) one `yt.after_upload` job sets the thumbnail, captions and playlist (UPLOADED → SETTING_THUMBNAIL → SETTING_CAPTIONS → SETTING_PLAYLIST → POLLING_PROCESSING) and polls processing: success → COMPLETED and the project gets `processed_scheduled` / `processed_private` / `processed_public`; failed or rejected → PROCESSING_FAILED and the project `fail`. SCHEDULED → PUBLISHED by `publish_detected` from the 3-hourly publication check. The reconciler re-defers a lost `yt.after_upload`.

## 8. Voice Profile (ADR-0019)

```mermaid
stateDiagram-v2
    [*] --> RECORDING_SAMPLES : OWNER starts (live mic only)
    RECORDING_SAMPLES --> CONSENT_PENDING : ≥ required sample minutes
    CONSENT_PENDING --> VERIFYING : OWNER reads consent text + one-time code
    VERIFYING --> READY : STT code match AND speaker-similarity ≥ threshold
    VERIFYING --> REJECTED : mismatch (logged as security event)
    READY --> DISABLED : OWNER
    DISABLED --> READY : OWNER
    READY --> DELETED : OWNER (profile + derived caches purged)
    DISABLED --> DELETED : OWNER
    RECORDING_SAMPLES --> DELETED : OWNER starts over (samples purged)
    CONSENT_PENDING --> DELETED : OWNER starts over (samples purged)
    VERIFYING --> CONSENT_PENDING : SYSTEM check_failed (clone tools missing / error; reason shown)
    VERIFYING --> CONSENT_PENDING : OWNER record_consent_again (no check running)
    VERIFYING --> DELETED : OWNER starts over
    REJECTED --> CONSENT_PENDING : OWNER record_consent_again (new one-time code, samples kept)
    REJECTED --> DELETED : OWNER starts over
    DELETED --> [*]
```

Owner 2026-12-26 ("add rejection/acceptance remarks"): REJECTED is no longer final. A consent that was not accepted (a misread code, a noisy room) is recorded again with a new one-time code; the samples are kept and every attempt is checked the same way. My voice shows the result of the last check: the code shown and the digits heard, the voice match against the threshold, and what to do for each failed test. The code is one-time by design and is never a fixed or reusable code (ADR-0019).

Owner report 2026-12-26 ("no mechanism for cloned voice"): the profile stayed VERIFYING ("Checking…") for ever when the voice-clone tools were not installed. Now the consent recording is not started without them (409 `CLONE_NOT_INSTALLED`, with the command `tubeforge.ps1 install-voice-clone`), a check that cannot run sends the profile back to CONSENT_PENDING with the reason (`check_failed`), and the owner can go back (`record_consent_again`) or delete it from VERIFYING (ADR-0019 amendment).

## 9. Stock Purchase (ADR-0020, paid providers only)

```mermaid
stateDiagram-v2
    [*] --> QUOTED : OWNER selects asset; adapter returns price + licence
    QUOTED --> REFUSED : budget cap exceeded / provider disabled / editorial-only on monetised channel
    QUOTED --> CONFIRMED : OWNER confirms THIS purchase (price shown)
    CONFIRMED --> LICENSED : provider confirms licence
    LICENSED --> DOWNLOADED : file stored + rights record (licence proof) written
    CONFIRMED --> FAILED : provider error (no charge recorded)
    REFUSED --> [*]
    DOWNLOADED --> [*]
    FAILED --> [*]
```

Agents can never create a `CONFIRMED` transition. Only the `OWNER` actor is allowed, and this is enforced in the orchestrator **and** in the Stock adapter.

---

## 9a. Implementation notes (Phase 5, `apps/api/tubeforge/orchestrator/`)

- **Code tables.** `machines.py` holds every machine above as data: each edge lists its source states, target, event, allowed actors, guards and approval gate (`None`, `""`, `"S"`, `"SF"`). `engine.transition()` is the only code that changes a workflow state. The channel helpers, OAuth, retention and the upload runner all go through it. External editing (§3a) is part of the Video Project table.
- **Mode gates.** An owner gate may be taken by `ORCH`:
  - in SEMI mode only when unmarked;
  - in FULLY mode only when not `[F]` and the event names its accepted `auto_rule_id`, which is recorded in the audit row.

  Approvals of money, privacy and permission subjects stay owner-only in every mode: `UPLOAD_PACKAGE`, `AUTO_RULES`, `STOCK_PURCHASE`, `PRIVATE_ONLY_OFF`, `MODE_CHANGE`, `PAID_PROVIDER_ENABLE`.
- **Emergency Stop (rule 7) exemptions.** Besides moves to PAUSED or CANCELLED, these safety and alert moves stay possible during Emergency Stop, because blocking them would make an emergency worse:
  - token revoked (`NEEDS_REAUTH`), disconnect, and data deletion (`DISCONNECTED`);
  - approval expiry and invalidation;
  - every notification-delivery move;
  - failing an upload, refusing or failing a stock purchase;
  - disabling or deleting a voice profile.
- **Payload facts.** Guards whose data arrives in later phases (research claims, QC report, audits, package checks, voice verification, stock budget) read named facts from the event payload (`guards.FACTS`). The phase that stores the data replaces the fact with a database lookup.
- **Additions to §1 and §5.**
  - Channel: CONNECTED may also be paused; a disconnect may also come from SYSTEM when a revocation is detected.
  - Upload: `UPLOADED → COMPLETED` exists for **test uploads** only, which have no thumbnail, caption or playlist steps. `SESSION_STARTED → RESUMING` and `RESUMING → UPLOADED` exist because a status query can find the upload already finished. `FAILED` is reachable from every active upload state.
  - A test project may go APPROVED → UPLOADING while its channel is CONNECTED (mirrors SafeYouTubeClient I-3).
- **Reconciler** (every 2 min, `orch.reconcile`):
  - Stalled jobs (no worker heartbeat for 5 min) are handed back with Procrastinate's own retry function, so the same job runs again exactly once and keeps its lock.
  - Entities in a job-expecting state without a waiting or running job get one; the `queueing_lock` prevents duplicates.
  - **Missing packaging steps (owner rule 2026-12-14, "no stage skip, no step missing"):** a video at PACKAGING whose thumbnails, title & description or captions job never ran for its current final (since its last RENDERING → PACKAGING), or was lost mid-run, gets that job again after a 5-minute grace period (`queueing_lock` `packaging:{task}:{project}`). A job that stopped with a reason (FAILED, WAITING) stays for the owner, who sees it on the Pipeline page.
  - **Renders and cuts that would wait for ever (owner report 2026-12-27, "the video stays in editing"; `rendering.recover`, run by the same job):**
    - A render, quality check, after-check step or assembly whose worker stopped (for example the PC restarted mid-render) runs again. A render that was running goes back to the queue, and this does not count as a failed attempt; finished scenes are kept.
    - A render or quality check in a waiting or working state with no job, or the newest final that passed or failed its check while the video still waits at rendering with no `render.after_qc` job, gets its job again. There is a 2-minute grace period.
    - A video at editing (ASSEMBLY) whose latest cut already has its preview, with no assembly running, goes on to the rough-cut review. This happens 2 minutes after it entered editing.
    - The root cause is fixed too: a cut that comes out the same as one already previewed (assembled again after *Request changes*, or the same sounds saved again) goes straight to the review (`request_proxy`). A deleted preview is rendered again instead of reused.
    - Every move is in the audit log (`orch.recovered`).
  - Nothing is re-enqueued during Emergency Stop.
  - Long jobs check Emergency Stop and kill switches at each checkpoint (the upload runner: before every chunk).

**Station order (owner rule 2026-12-14):** a video moves through the Pipeline stations one at a time: Research → Check the research → Script → Approve the script → Storyboard → Visuals → Voice-over → Video edit → Check the rough cut → Render → **Thumbnail & SEO** → Quality & policy checks → Approve publishing → Upload → Analytics. No edge of the project machine lands more than one station ahead (the one exception returns a video to packaging that it already passed); `tests/unit/test_pipeline_order.py` checks this. Thumbnails are made right after Render because they are drawn from frames of the finished video, and the final checks cannot start until three thumbnails passed and one is chosen (`package_complete`).

## 10. Test requirements for this document (Phase 5)
- Table-driven test per machine: every allowed transition succeeds with its guard satisfied, and fails with each guard violated individually.
- Every unlisted (from, event) pair is rejected.
- Emergency Stop: every transition except → PAUSED/CANCELLED is rejected.
- Idempotency: the same event twice → one transition row.
- Crash simulation: kill the worker between the state write and the job enqueue — impossible by design (same TX). Kill it during a job → the reconciler re-enqueues it exactly once.
- Approval hash invalidation: edit metadata after approval → APPROVED → UPLOADING is rejected.
