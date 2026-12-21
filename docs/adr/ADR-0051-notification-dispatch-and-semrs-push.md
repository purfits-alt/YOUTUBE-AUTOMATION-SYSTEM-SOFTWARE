# ADR-0051: Notification dispatch, and send-only push to cs.semrs.com

**Status:** Accepted (owner decision, 2026-12-21) · **Date:** 2026-12-21 · **Deciders:** Owner

## Context
Phase 14 adds outside delivery for notifications: Telegram, e-mail and the in-app inbox (NOTIFICATION_SPEC, ADR-0014). When Phase 14 started, the owner also asked for two more things:
- every notification sent to the **push notification module at cs.semrs.com**;
- an **automatic update of the SEMRS data center** at cs.semrs.com.

CLAUDE.md says TubeForge is standalone: it must never connect to another product's notifications, APIs or data. The owner's latest instruction ranks above that rule. On 2026-12-21 the owner chose:
- **"Approve, send-only"** for push;
- **"Summary numbers only"** for the data center;
- **"I don't have it yet"** for the SEMRS API, so TubeForge defines the message format below and the cs.semrs.com side must accept it.

This ADR records a third narrow exception, next to ADR-0028 and ADR-0044.

## Decision
**Dispatcher (A29):**
- Every in-app notification gets delivery rows in the same transaction:
  - IN_APP, which is SENT at once;
  - one row per connected outside channel (Telegram, e-mail, SEMRS).
- Defaults for each event:
  - CRITICAL goes out at once on every connected channel. It ignores quiet hours, digests and switches.
  - WARNING goes out at once on Telegram and SEMRS, and in the daily e-mail digest.
  - INFO:
    - a short list (approval needed, script ready, video finished, upload complete, published, record your narration, edit returned) goes out at once;
    - the rest go into the daily Telegram digest at 09:00, or the weekly one on Monday at 09:00 for provider re-checks.
- The owner can change any non-CRITICAL event per channel in the Notification Center.
- Quiet hours come from `system_settings` (23:00–08:00 Asia/Karachi by default). Non-CRITICAL messages wait until the quiet hours end.
- `notify.dispatch` runs every minute on the `notify` queue:
  - Telegram messages are spaced 1.1 s apart;
  - 429 and 5xx errors are retried with a backoff of 2ⁿ × 5 s, never sooner than `retry_after`;
  - after 5 attempts the delivery is FAILED, and the in-app copy stays.
- A digest has at most 30 lines, grouped by channel, with a "+N more" line when it is cut.
- **Content safety:** before any text leaves the PC, these are removed:
  - tokens, keys and passwords;
  - full e-mail addresses (shown as `o…@domain`);
  - user names in file paths.
- **Secrets:** the bot token, SMTP password and SEMRS key are stored AES-GCM-encrypted in `notification_targets`. They are never returned by the API or written to logs.

**SEMRS push (send-only):**
- Off until the owner pastes the push address and key in the Notification Center, and a test push works.
- The address must be `https://cs.semrs.com/…`. Any other host is refused, including an http address, an IP address or a private address. Redirects are not followed.
- TubeForge sends `POST <push_url>` with `Authorization: Bearer <key>` and this JSON:
  ```json
  {"source": "tubeforge", "kind": "notification" | "digest" | "test",
   "event_type": "...", "severity": "INFO|WARNING|CRITICAL", "title": "...",
   "text": "...", "link": "http://127.0.0.1:8765/...", "created_at": "ISO-8601"}
  ```
- Only the HTTP status is read back, plus an optional `id`. Nothing from SEMRS changes anything in TubeForge.

**SEMRS data center (summary numbers only):**
- Off unless the owner ticks *Send daily summary numbers* and pastes a `https://cs.semrs.com/…` data address.
- `notify.semrs_summary` runs daily at 09:05 PKT and posts yesterday's numbers:
  ```json
  {"source": "tubeforge", "kind": "daily_summary", "day": "YYYY-MM-DD",
   "channels": [{"name", "is_test_channel", "analytics_day", "views", "watch_minutes",
                 "subscribers_gained", "subscribers_lost"}],
   "uploads": n, "approvals_pending": n, "notifications": n}
  ```
- It never sends:
  - tokens or keys;
  - scripts or comments;
  - e-mail addresses;
  - video files;
  - other channels' data (ADR-0015).

**Still forbidden:**
- reading from SEMRS;
- SEMRS accounts or logins in TubeForge;
- SEMRS code;
- any address other than cs.semrs.com.

## Consequences
- The owner gets alerts on the phone (Telegram, SEMRS) and by e-mail, without noise at night.
- The cs.semrs.com side must accept the JSON above with a Bearer key. If it needs another format, the adapter (`tubeforge/notify/senders.py: Semrs`) changes and this ADR is updated.
- Links in outside messages open TubeForge only on the owner's PC (127.0.0.1). The welcome message says so.
- The CLAUDE.md standalone rule now names this exception.

## Free-tier status
Introduces no paid dependency ✔:
- the Telegram Bot API is free;
- SMTP uses the owner's own mail account;
- cs.semrs.com is the owner's own service;
- Python's standard `smtplib` and the existing `httpx`.
