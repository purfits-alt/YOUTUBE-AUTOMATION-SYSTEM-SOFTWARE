# Audit & Policy Specification

**Version:** 1.0 (approved at C5, 2026-11-08) · **Date:** 2026-11-08
**Auditor agents:** A21 Copyright · A22 YouTube Policy · A23 Video Quality · A30 Security · A31 System · A32 Free-Tier Cost & Usage
**Policy sources (verified 2026-11-08):** [YouTube channel monetization policies](https://support.google.com/youtube/answer/1311392) · [Disclosure of altered/synthetic content](https://support.google.com/youtube/answer/14328491) · [YouTube API Developer Policies](https://developers.google.com/youtube/terms/developer-policies)

## 1. Report format (every audit)
```json
{"audit_type":"CONTENT|COPYRIGHT|POLICY|QUALITY|THUMBNAIL|SECURITY|SYSTEM|COST",
 "subject_sha256":"…", "result":"PASSED|WARNING|FAILED", "critical":false, "score":0-100,
 "findings":[{"code":"…","severity":"INFO|WARNING|CRITICAL","message":"…",
   "affected_component":"SCRIPT|METADATA|THUMBNAIL|VIDEO|AUDIO|ASSET|CHANNEL|AGENT|PROVIDER|SYSTEM",
   "responsible_agent":"A11|…|OWNER|EXTERNAL_EDIT","evidence":"…","remediation":"…"}]}
```
`result` = FAILED if any CRITICAL finding, or score < the channel threshold. WARNING if any WARNING finding. Otherwise PASSED.

## 2. Pre-upload audits (run in QC_AUDIT; all must be PASSED/WARNING or overridden)

### 2.1 Content audit (A22 content part + deterministic metrics) — threshold `min_audit_scores.content` (default 70)
| Code | Rule | Severity |
|---|---|---|
| FACT_CONTRADICTED | Any CONTRADICTED claim without owner override | CRITICAL |
| FACT_UNSUPPORTED_HIGH | > 20 % of factual claims UNSUPPORTED | WARNING |
| VALUE_ADD_MISSING | Owner value-add score = 0 | WARNING (CRITICAL in SEMI/FULLY-AUTO) |
| ORIGINALITY_LOW | Originality score < `min_originality_score` (default 70) | FAILED (score-based) |
| CATALOGUE_REPETITION | Script embedding similarity to any of the channel's last 20 videos > 0.85 | WARNING; > 0.92 CRITICAL |
| VIEWER_VALUE_LOW | Classifier: no educational, entertainment or narrative value | WARNING |

**Originality score (0–100)** = 30 × owner_value_add_norm + 20 × voice_factor (owner recording 1.0, owner clone 0.8, TTS 0.4) + 20 × (1 − max_similarity_last20) + 15 × visual_variety (1 − template reuse share) + 15 × (1 − stock_runtime_share above the 60 % threshold, scaled).

**As built (Phase 11 step B):** `workers/tubeforge_auditors/a22_content.py` with `measures.py`. Claims: those of the locked script version (all of the project's when no script is locked). Similarity: the locked script against the channel's last 20 other locked scripts. Template reuse in the formula: the share of the video's scenes repeating a drawn template already used earlier in the same video. VIEWER_VALUE_LOW comes from the classifier, at most WARNING. ORIGINALITY_LOW is CRITICAL (overridable with a reason). The score and the risk band (HIGH below 50, or template reuse > 70 %, or no narration; MEDIUM below the minimum; else LOW) are stored on the project.

### 2.2 Copyright audit (A21) — deterministic
| Code | Rule | Severity | Overridable |
|---|---|---|---|
| RIGHTS_MISSING | Any asset in the cut without a rights record | CRITICAL | **No** |
| LICENCE_NONCOMMERCIAL | `commercial_use_allowed=false` on a monetised channel | CRITICAL | **No** |
| EDITORIAL_ONLY | Editorial licence on a monetised channel | CRITICAL | **No** |
| ATTRIBUTION_MISSING | `attribution_required` but the text is not in the description | CRITICAL | No (fix by adding it) |
| PAID_PROOF_MISSING | Paid stock or manual import without licence proof | WARNING | Yes |
| BLOCKED_LIBRARY_ITEM | External-edit declaration lists CapCut library music, Canva Popular Music or another flagged library without proof | CRITICAL | Only with proof attached |
| VOICE_CONSENT_MISSING | OWNER_CLONE narration without a READY consent | CRITICAL | **No** |
| TTS_VOICE_LICENCE | TTS voice registry commercial ≠ YES on a monetised channel | CRITICAL | No |
| MUSIC_UNKNOWN | Music asset with rights basis unknown | CRITICAL | No |
| THIRD_PARTY_VIDEO | Asset origin indicates a YouTube download (impossible by design; defensive) | CRITICAL | No |

**As built (Phase 11 step A):** `workers/tubeforge_auditors/a21_copyright.py`. Files checked: the video, narration and music clips of the timeline the final was rendered from, the final file (an external edit's declaration and proof included) and the chosen thumbnail. The credit check looks for the exact attribution text in the newest description. Score and result per §1 with no threshold (copyright is pass/fail by its findings). Every finding names the file, the responsible agent (A13 pictures, A15 narration, A16 music and the final, A18 thumbnail, OWNER, EXTERNAL_EDIT) and the fix.

### 2.3 YouTube Policy audit (A22) — threshold `min_audit_scores.policy` (default 80)
| Code | Rule (source) | Severity |
|---|---|---|
| INAUTHENTIC_TEMPLATE | Template-like video per YPP examples: slideshow/scrolling text with minimal narrative; generic AI template without owner insight; channel template reuse > 70 % | WARNING; CRITICAL if `block_high_inauthentic_risk` applies (always in SEMI/FULLY-AUTO; owner choice in MANUAL — OQ-4) |
| REUSED_CONTENT | Third-party material without significant commentary (stock share > 60 % runtime with no owner narration or commentary) | WARNING |
| MISLEADING_METADATA | Title/thumbnail claims not supported by content; deceptive patterns | CRITICAL |
| PROMISE_NOT_DELIVERED | Thumbnail/title promise not addressed in the first 15 s (Shorts 3 s) or never paid off in the body (checked against script `promise_delivery` + transcript of the final render) | CRITICAL (fix script/packaging) |
| OPEN_LOOP_UNCLOSED | A curiosity loop opened in the script is never closed | WARNING |
| FAKE_SUSPENSE | Suspense or cliffhanger with no real payoff, or withholding the core answer only to inflate watch time | WARNING |
| DISCLOSURE_MISSING | Realistic synthetic content present and `containsSyntheticMedia=false` | CRITICAL (override with reason) |
| IMPERSONATION | Content presents a real person saying or doing things they didn't | CRITICAL (no override) |
| CG_RISK | Community Guidelines red flags (harassment, hate, dangerous acts, medical misinformation, spam, scams) | CRITICAL for severe categories, else WARNING |
| ADVERTISER_RISK | Advertiser-unfriendly themes (strong language, violence, controversial issues) — informs, doesn't block | INFO/WARNING |
| MADE_FOR_KIDS_UNSET | Owner hasn't decided | CRITICAL (fix: decide) |
| CAP_EXCEEDED | Publishing would exceed channel caps | CRITICAL (fix: reschedule) |

**As built (Phase 11 step B):** `workers/tubeforge_auditors/a22_policy.py`. Code rules: MADE_FOR_KIDS_UNSET; DISCLOSURE_MISSING when the newest assessment recommends the label and the owner said no or did not confirm; MISLEADING_METADATA from the SEO checks' ERROR findings; PROMISE_NOT_DELIVERED and OPEN_LOOP_UNCLOSED from the craft checks on the locked script (`tubeforge.content.craft`; the transcript of the render is left to the classifier); INAUTHENTIC_TEMPLATE when template reuse > 70 %, the video has no narration, or the script is ≥ 0.85 like a recent one with no owner value-add or voice; REUSED_CONTENT when stock exceeds `max_stock_runtime_share` without the owner's voice; CAP_EXCEEDED on the rolling 24 h / 7 days of the channel's uploads of the same format (failed and rejected ones excluded; defaults 1 / 7 / 2 without a rules row). The classifier (`classifier.py`, one call per run, also feeds VIEWER_VALUE_LOW) adds its findings weighed by code: IMPERSONATION always CRITICAL, INAUTHENTIC_TEMPLATE by the blocking rule, FAKE_SUSPENSE / OPEN_LOOP_UNCLOSED / REUSED_CONTENT / ADVERTISER_RISK / DISCLOSURE_MISSING / OTHER at most WARNING; a code already found by the rules is not counted twice. When the classifier cannot run: CLASSIFIER_UNAVAILABLE, CRITICAL. The runner passes `originality_score` and `caps_ok` to `audits_passed`.

### 2.4 Video quality audit (A23) — threshold `min_audit_scores.quality` (default 75)
Checks per VIDEO_PRODUCTION_SPEC §8. Corrupt or unreadable file, missing audio, or a Short > 180 s or wrong aspect → CRITICAL (no override). Loudness out of range, black/freeze/silence anomalies, caption drift → WARNING with an auto-fix loop (max 2).

**As built (Phase 9 step C, ADR-0039):**

| Code | Severity | Auto-fix | Overridable |
|---|---|---|---|
| FILE_CORRUPT · AUDIO_MISSING · STREAMS_WRONG · SHORT_TOO_LONG · SHORT_WRONG_SHAPE | CRITICAL | no | **no** |
| LOUDNESS_OUT_OF_RANGE · TRUE_PEAK_HIGH · AV_DRIFT | WARNING | yes (re-render with the sound fixed, max 2) | yes |
| BLACK_PICTURE · FROZEN_PICTURE · SILENCE_GAP · DURATION_MISMATCH · RESOLUTION_WRONG · CODEC_WRONG | WARNING | no | yes |
| CAPTIONS_NOT_CHECKED | INFO | – | – |
| WATERMARK_LIKELY (external edit, free plan of an app known to watermark) | WARNING | no | yes |
| LENGTH_CHANGED (external edit only: replaces DURATION_MISMATCH) | INFO | – | – |

- **Score:** 100 − 40 per CRITICAL − 15 per WARNING. The result follows §1, with the channel's `min_audit_scores.quality` (default 75, floor 50).
- **What blocks:** any WARNING or CRITICAL finding makes the render `QC_FAILED`.
- **Override (built in step D):** in the Video Studio the owner can accept a report whose findings are all WARNING (none CRITICAL), for the newest final of the project only. It needs a reason of at least 20 characters (otherwise 400) and recent re-authentication (otherwise 403 `REAUTH_REQUIRED`). It writes an `audit_overrides` row and an audit-log entry (`render.quality_override`), and the project moves to `PACKAGING`. A second override of the same report → 409 `NOT_OVERRIDABLE`.
- **External edits (step E, ADR-0021):** the same rules, but nothing is fixed automatically (the remediation says to fix it in the app); the cut's intended stills and pauses count only while the length is within 0.5 s. `BLOCKED_LIBRARY_ITEM` is enforced when the file is brought back (409), before any check runs.
- **What is stored:** each finding also has `auto_fixable` and `overridable`. The report's `subject_sha256` is the rendered file's SHA-256, and its `agent_run_id` points to the measurements and the expected values.

### 2.5 Thumbnail audit (A22/A18 checks) — threshold `min_audit_scores.thumbnail` (default 70)
Checks per THUMBNAIL_SEO_SPEC §1.3. Wrong size or format → CRITICAL (fix). Misleading → CRITICAL. Low contrast or readability → WARNING.

**As built (Phase 11 step A):** `workers/tubeforge_auditors/thumbnail_audit.py` on the chosen thumbnail's stored checks: none chosen → THUMBNAIL_NOT_CHOSEN and FILE/DIMENSIONS fail → THUMBNAIL_FILE (CRITICAL, fix); FAKE_UI/NUMBERS fail → THUMBNAIL_MISLEADING (CRITICAL, overridable with a reason); any other FAIL or WARN → THUMBNAIL_READABILITY (WARNING). The runner (`preupload.py`, job `audit.preupload`) adds the A23 report of the current final file; any FAILED report not overridden blocks the project (`audit_failed`), and READY_FOR_APPROVAL needs all five kinds (content and policy since step B).

## 3. Continuous audits
| Audit | Agent | Schedule | Checks | Output |
|---|---|---|---|---|
| AI agents | A31 | hourly | permission violations (attempts denied by guards), failure rate > 20 %/24 h, repair rate > 30 %, usage spikes > 3× 7-day median, stuck jobs > 2× expected runtime, audit-log hash chain | notifications + `security_events` |
| Security | A30 | daily 07:00 PKT | TOTP status, lockouts, keyring access, token health and expiry, backups age (< 48 h), restore test age (< 30 d), last dependency audit, gitleaks status, outbound-block count, Windows update hint | posture report (Audit & Security Center) |
| Cost | A32 | on every usage event + hourly | free-tier usage vs limits (70/90/100 %), paid indicators, budgets, quota forecast, re-verification due | provider auto-pause + alerts |

**As built (Phase 11 step E):** deterministic, no AI call, read-only (they change no settings).
- **A30** `workers/tubeforge_auditors/a30_security.py`, job `a30.posture` at 02:10 UTC (07:10 PKT, after the token health check). Checks, each OK / WARN / FAIL / INFO with a fix: two-step sign-in for every owner (WARN off); sign-in trouble in 24 h (WARN at ≥ 5 failures or any lock-out); master key readable (FAIL); YouTube connections (FAIL needs reconnecting, WARN expiring within 2 days); Tier P providers switched on (WARN); allowlist refusals in 24 h (WARN at ≥ 20); backups in `<data>/backups` (INFO until the Phase 15 backup command; then WARN over 48 h, and a `restore-test*` file within 30 days); dependency and secret scans (INFO: CI runs pip-audit, pnpm audit and gitleaks on every change); Windows 10 without ESU (WARN). Not OK → one `SECURITY_POSTURE` security event and one `security.report` notification a day.
- **A31** `workers/tubeforge_auditors/a31_system.py`, job `a31.system_scan` hourly at :20. Anomalies: guard refusals in the last hour (PERMISSION_DENIED, FETCH/SOURCE/STOCK/VOICE/MUSIC_BLOCKED, CONSENT_DENIED, YOUTUBE_PREFLIGHT_REFUSED); per agent with ≥ 5 runs in 24 h, failed or aborted > 20 % and repaired > 30 %; runs in 24 h > 3× the median of the 7 days before; RUNNING jobs older than max(10 min, 2× the median DONE time of that kind over 7 days; 30 min with no history); a broken audit-log chain (CRITICAL). The auditors' own runs are not judged. Each anomaly → one `SYSTEM_ANOMALY` security event and one `system.report` notification per 24 h (key = code + subject).
- Both store their report as their own `agent_runs` row; `GET /security/posture` reads the latest and `POST /security/posture/run` queues both jobs by name (the API never imports the auditors).

## 4. Blocking & overrides
- Any CRITICAL finding → project `BLOCKED` (WORKFLOW_STATE_MACHINE §3). The upload client re-checks independently (invariant I-4). **As built (Phase 11 step F):** `tests/integration/test_approvals.py::test_a_blocked_video_cannot_be_uploaded_through_any_path` — no approval request opens for a blocked package; the state machine refuses approving and uploading from BLOCKED; a forged APPROVED row, a "test upload" of a real project and a state forced to APPROVED are each refused by the preflight (REFUSED_AUDIT); a queued upload job is refused by the runner before any byte; an approved package is refused again after a change or a newly failed check.
- **Override:** owner only, reason ≥ 20 chars, re-authentication required, stored in `audit_overrides` (append-only), visible in Copyright & Policy Center and the audit log.
- **Never overridable:** RIGHTS_MISSING, LICENCE_NONCOMMERCIAL, EDITORIAL_ONLY, VOICE_CONSENT_MISSING, TTS_VOICE_LICENCE, MUSIC_UNKNOWN, THIRD_PARTY_VIDEO, IMPERSONATION, corrupt file, Shorts duration/aspect; since Phase 11 step B also MADE_FOR_KIDS_UNSET (decide), CAP_EXCEEDED (wait or change the cap) and CLASSIFIER_UNAVAILABLE (run the review again) — fixes, not judgement calls.
- **As built (Phase 11 step C):** `tubeforge/content/overrides.py` is the one place that decides. A report can be accepted only when the project is BLOCKED, the report is the newest of its kind (quality: of the current final file), it is FAILED, every WARNING/CRITICAL finding is overridable, and it is not a COPYRIGHT or QUALITY report with a CRITICAL finding. Accepting writes `audit_overrides` and the audit-log entry `audit.overridden` (report, type, reason, codes); when no failed check is left the project moves BLOCKED → READY_FOR_APPROVAL (`override`, guards `override_reason` and `no_copyright_critical`). A low originality score passes the `audits_pass_thresholds` guard only when the CONTENT report was accepted. **Carried forward:** after *Open it again* and *Send* the checks run again; an acceptance still counts for a new report of the same kind and subject (`subject_sha256`) whose WARNING/CRITICAL codes are all among the accepted ones — anything new needs a new decision. There is no separate re-run endpoint: *Send to the final checks* from packaging re-runs them.
- Any change to the audited subject (render, metadata, thumbnail) changes `subject_sha256`, so audits re-run and approvals are invalidated.
- Thresholds are configurable per channel (Publishing rules) within floors: content ≥ 50, policy ≥ 60, quality ≥ 50, thumbnail ≥ 50.

## 5. Independence guarantees
1. Auditor code lives in a separate package (`workers/tubeforge_auditors`). Production agents import nothing from it, and vice versa (import-lint).
2. DB role `tf_auditor` is the only role with INSERT on `audit_reports`. The worker uses it only inside auditor tasks.
3. Auditor prompts get production-agent notes as untrusted input.
   **As built (Phase 11 step D):** `tf_auditor` is a role without login, granted to the app's login role. Migration 0030 grants it SELECT and INSERT on `audit_reports` only, and the trigger `audit_reports_auditor_only` refuses any insert whose `current_user` is not `tf_auditor` — superusers included. `tubeforge_auditors.role.save_report` flushes everything else first, inserts the report under `SET LOCAL ROLE tf_auditor` and resets the role at once; it is the only place that names the role. **ADR-0040:** where the role could not be created (no "postgres" password), `tf_auditor_ready()` is false and the switch is the transaction marker `tubeforge.writer = auditor`, accepted only in that case; setup never stops on the role. Import-lint (`tests/unit/test_auditor_independence.py`, AST, dynamic imports included): the agents and the media workers never import the auditors, the auditors never import the agents, the API never imports the auditors, and only the worker's job table (`tubeforge_workers/maintenance.py`) starts them by name.
4. Auditor agents cannot be disabled via API (only paused through a kill switch with a reason → projects needing that audit wait).

## 6. Acceptance tests (Phase 11)
- **Blocked video cannot upload:** for each non-overridable code, a fixture project → every API path to upload returns 422 `AUDIT_BLOCKED` or the preflight refuses.
- Override flow: reason < 20 → 400; no re-auth → 403 `REAUTH_REQUIRED`; success → audit row + override row + upload allowed.
- F3 example fixtures (slideshow with no narration, templated AI script, reused stock montage) → INAUTHENTIC/REUSED findings.
- Changing the selected thumbnail after approval → approval INVALIDATED.
