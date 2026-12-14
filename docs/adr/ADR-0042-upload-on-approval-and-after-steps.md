# ADR-0042: The upload starts on approval; the steps after it run as one job; schedule moves need the password

**Status:** Accepted · **Date:** 2026-12-13 · **Deciders:** the owner ("approved" of Phases 10–11, start of Phase 12) · **Relates to:** YOUTUBE_API_INTEGRATION §5–§6, WORKFLOW_STATE_MACHINE §3, BACKEND_SPECIFICATION §4.13, FRONTEND_SPECIFICATION §20–§22, gap G4

## Context
Phase 12 turns an approved package into a private or scheduled video on YouTube. The specs left open when the upload starts, how the thumbnail, captions and playlist are run, how often a scheduled video is checked, and how a publish time is moved (the scheduler spec said "requires a new approval").

## Decision
1. **Start on approval.** Entering APPROVED queues the upload at once (preflight I-1…I-12, Upload Job, `yt.upload`). A refusal is recorded and notified, and the project stays APPROVED; the owner fixes the cause and presses **Upload now** (`start-upload`, which runs the full preflight again). No path skips the preflight.
2. **Duplicate guard (G4).** When a session expires before a video ID arrives, the newest 25 items of the channel's uploads playlist are compared (same title, published within ± 2 h of the session start, duration within ± 1 s). A match is adopted; otherwise a new session starts with a new quota reservation. `search.list` is never used.
3. **After the upload: one job, in order.** `yt.after_upload` sets the thumbnail, adds the captions and the chosen playlist, then polls processing (30 s doubling to 10 min, at most 6 h). Each step reserves quota first and records its own state; a failed step never stops the others or the poll. Missing force-ssl permission → the step waits (WAITING_CONSENT) and the owner renews the connection and presses **Try the steps again**. A Short's thumbnail is set after processing succeeds.
4. **Notify subscribers** only when the owner ticked it and the video goes public now.
5. **Publication check every 3 hours** (one batched `videos.list part=status`, 1 unit), not daily, so PUBLISHED shows within a few hours of the release.
6. **Moving a publish time** needs `publish.decide` and the password again (re-authentication), not a new approval: the video, title, thumbnail and flags are unchanged, and the API still forces private + `publishAt` ≥ now + 15 min with both flags explicit. It is refused under Emergency Stop, a publishing kill switch or Private-only.

## Consequences
- The owner approves once; the rest happens on its own and is visible in the Upload Manager.
- Quota stays predictable: about 1,600 + 50 + 400 per caption + 50 per playlist units per video, all reserved before each call.
- Free: only the YouTube Data API within its free quota. Introduces no paid dependency ✔.
