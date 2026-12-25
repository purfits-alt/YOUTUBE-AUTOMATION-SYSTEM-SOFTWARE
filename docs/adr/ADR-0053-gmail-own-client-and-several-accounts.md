# ADR-0053: Gmail alerts get their own Google client and several Gmail accounts

**Status:** Accepted (owner decision, 2026-12-25) · **Date:** 2026-12-25 · **Deciders:** Owner · **Amends:** ADR-0052

## Context
- With ADR-0052, "Send a test" failed with HTTP 403 `SERVICE_DISABLED`: *Gmail API has not been used in project …*. Google named a project the owner did not mean to use for Gmail.
- The cause was in the code, not Google: Gmail took **the newest OAuth client saved for YouTube** (onboarding). That client belongs to another Google Cloud project from the one where the owner enabled the Gmail API.
- The owner asked to (2026-12-25): load the client from one place; stop the fallback; tie every token to its client and show "Reconnect required" when it differs, without deleting old tokens; use the Desktop flow (system browser, loopback, PKCE, state, `access_type=offline`, `prompt=consent`); ask for `gmail.send` + `openid email` only; support several Gmail accounts (connect, reconnect, disconnect, choose the sender); clear messages for `SERVICE_DISABLED`, `invalid_client`, `access_denied`, `invalid_grant` and a missing scope; show the active project number and each account's status, never the secret.
- The owner then said (2026-12-25): **"TubeForge and onboarding are all well. Set only the notification module… Google OAuth is a different setting."** So YouTube's sign-in is not changed.

## Decision
- **Own client, one place:** table `gmail_clients` (migration 0038). The owner enters the Client ID, Client secret, project ID and publishing status in **Notifications › Channels › E-mail › Google client for Gmail**.
  - The secret is AES-GCM encrypted (purpose `oauth-client`, AAD bound to the row) and write-only: the API never returns it.
  - Exactly one row is `active`. Saving the same client ID updates it (an empty secret keeps the saved one); a new client ID becomes the active one.
  - The project number shown is the digits before the first `-` of the client ID. No client ID or project number is hard-coded in the repository.
  - **No fallback:** Gmail never uses `oauth_clients` (YouTube's). YouTube's onboarding, tokens and `client_for` stay exactly as they were.
- **Several accounts:** table `gmail_accounts`, one row per Gmail address, each with its own encrypted refresh token (purpose `oauth-token`, AAD bound to the row), the `gmail_client_id` it was made with, `status` (ACTIVE · NEEDS_REAUTH · INACTIVE), `is_sender` (at most one per user), `last_problem` and `verified_at`.
  - The first connected account becomes the sender. Alerts go from the sender to its own address.
  - **Reconnect** signs in again for the same address (Google opens with `login_hint`); the row keeps its id, the old sign-in is revoked and replaced.
  - **Disconnect** revokes the sign-in and sets `INACTIVE`; the row stays (shown as Disconnected). If it was the sender, another working account takes over.
- **Tokens tied to their client:** an account whose `gmail_client_id` is not the active client is never used (nothing is sent to Google with it) and shows **"Reconnect required"**. Saving a new client marks such accounts NEEDS_REAUTH; nothing is deleted.
  - The single-account sign-in stored by ADR-0052 in `notification_targets` is kept, encrypted and unused, under `legacy_inactive`. SMTP settings are likewise kept under `smtp_inactive` while Gmail is used.
- **E-mail channel:** the EMAIL row of `notification_targets` holds `{"mode": "GMAIL"}` and counts as working only while the sender account is working (same client, active, test passed).
- **Flow:** unchanged from ADR-0052 (PKCE S256, single-use 10-minute `state` with `purpose = 'NOTIFY_GMAIL'`, loopback `/oauth/callback`, `access_type=offline`, `prompt=consent` every time).
- **Scopes:** `openid`, `userinfo.email`, `gmail.send` only (no full mailbox access, no YouTube scopes).
- **Messages:**
  - `SERVICE_DISABLED`: names the project Google reports and, if it is not the Gmail client's project number, warns and says where to check the client ID;
  - `invalid_client`: the client ID or secret is wrong (fix the client; the account is not marked);
  - `access_denied`: Cancel was pressed or the account is not on the test users list;
  - `invalid_grant`: the sign-in expired or was withdrawn: press Reconnect (and the CRITICAL in-app event `notify.signin_needed`);
  - missing scope: tick "Send email on your behalf".
- **Backup:** `tubeforge.ps1 setup` / `update` now saves `data\backups\db-before-update-<time>.dump` (pg_dump) before every migration and stops if the backup fails.

## Consequences
- Gmail alerts use the project the owner chooses for Gmail; YouTube keeps working without reconnecting.
- Owner steps, once: enter the Gmail client (ID, secret, project ID), then press **Connect a Gmail account** for each address. While the app is in Testing, only test users can sign in, and each sign-in lasts about 7 days.
- Undo: `tubeforge-db downgrade -1` drops the two new tables (the ADR-0052 sign-in is still in `legacy_inactive`), or restore the backup file with `pg_restore --clean -d tubeforge <file>`.
- Introduces no paid dependency ✔
