# ADR-0052: E-mail alerts through the Gmail API with Google sign-in

**Status:** Accepted (owner decision, 2026-12-23) · **Date:** 2026-12-23 · **Deciders:** Owner

## Context
- Telegram cannot be used: its sign-up does not verify in Pakistan (owner, 2026-12-21).
- The owner chose Gmail e-mail as the phone channel instead.
- On the owner's PC, the test e-mail failed on both mail ports with `SMTPServerDisconnected`: 587 (STARTTLS) and 465 (SSL). The connection was cut before sign-in, so the app password was never checked. Usual causes are an antivirus mail shield or the internet provider blocking SMTP.
- Ordinary HTTPS works on that PC; YouTube and Google sign-in already run over it.
- Two options went to the owner:
  - **Gmail via Google sign-in:** Google's own Gmail API over HTTPS.
  - **ntfy phone app:** a new outside service.
- On 2026-12-23 the owner chose **"Gmail via Google sign-in"**.

## Decision
- **E-mail gets a second way to send:** `mode = GMAIL` in the EMAIL row of `notification_targets`. SMTP stays as it was (`mode = SMTP`).
- **No new channel:**
  - preferences, digests, quiet hours and retries are the same for both ways;
  - the owner's choices for *E-mail* still apply.
- **Sign-in:** the owner presses **Allow Gmail** in Notifications › Channels › E-mail.
  - It uses the owner's own Desktop OAuth client (the newest registered one, the same as for YouTube).
  - PKCE S256 and a single-use 256-bit `state` with a 10-minute lifetime, stored in `oauth_pending_flows` with `purpose = 'NOTIFY_GMAIL'` and the owner's `user_id`. Migration 0037 makes `channel_id` nullable for this purpose only.
  - It comes back on the same loopback address (`/oauth/callback`) as YouTube.
- **Scopes (least privilege):**
  - `gmail.send`: send only. TubeForge cannot read, list, change or delete mail.
  - `openid email`: tells TubeForge which address signed in.
  - No YouTube scopes are asked for, and `include_granted_scopes` is not used.
  - If the "Send email" box is not ticked, the token is given back to Google and nothing is saved.
- **Address:** alerts go to the Gmail address that signed in. It is read from Google's ID token, which arrives straight from Google's token endpoint over TLS (OpenID Connect Core §3.1.3.7). The issuer, audience and `email_verified` are checked.
- **Storage:** the refresh token, client ID and client secret are AES-GCM encrypted in `notification_targets.target_enc` (purpose `notify-target`). Access tokens are kept in memory only.
- **Hosts:** `oauth2.googleapis.com` for tokens and `gmail.googleapis.com` for sending. Network rules:
  - sending goes through the guarded client: HTTPS only, public addresses, no redirects, system proxies ignored, 1 MB answer cap, 20 s timeout;
  - the token host is checked the same way as for YouTube (ADR-0026).
- **Verification:** right after sign-in, TubeForge sends a test e-mail. E-mail is used only after a test works, the same rule as for SMTP.
- **Testing-mode expiry:** Google ends testing-mode sign-ins after about 7 days.
  - The settings show roughly when that will happen.
  - When Google refuses the refresh (`invalid_grant`), the dispatcher marks e-mail as not working and raises the CRITICAL in-app event `notify.signin_needed` ("allow Gmail again"), at most every 12 hours.
- **Clear errors:**
  - Gmail API switched off in the project → says where to enable it.
  - SMTP cut before sign-in → says that mail ports are blocked and suggests Allow Gmail.
- **Disconnect or switching to SMTP** gives the Gmail sign-in back to Google (revoke, best effort).

## Consequences
- E-mail alerts work on networks that block mail ports. There is no app password to type.
- Owner steps, once: enable the Gmail API in the same Google Cloud project, then press Allow Gmail. In testing mode, press it again when TubeForge says so (about weekly).
- This is a Google API, not another product's system, so the standalone rule is not affected. The Gmail API is free: sending costs 100 of the 1,000,000,000 daily quota units, and 15,000 units per user per minute.
- Introduces no paid dependency ✔
