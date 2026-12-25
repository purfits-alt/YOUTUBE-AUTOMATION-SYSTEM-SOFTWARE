# Architecture Decision Records

| ADR | Title | Status |
|---|---|---|
| [ADR-0001](ADR-0001-native-windows-install.md) | Native Windows install as the primary deployment | Accepted |
| [ADR-0002](ADR-0002-backend-fastapi.md) | Backend: Python FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic | Accepted |
| [ADR-0003](ADR-0003-postgresql.md) | Database: PostgreSQL for all environments | Accepted |
| [ADR-0004](ADR-0004-task-queue-procrastinate.md) | Task queue: Procrastinate (PostgreSQL-backed) | Accepted |
| [ADR-0005](ADR-0005-custom-state-machine.md) | Orchestration: custom state machine persisted in PostgreSQL | Accepted |
| [ADR-0006](ADR-0006-frontend-vite-react.md) | Frontend: Vite + React + TypeScript SPA served by FastAPI | Accepted |
| [ADR-0007](ADR-0007-llm-gateway-strategy.md) | LLM strategy: Gateway with Gemini free tier → Groq free tier → local Ollama | Accepted |
| [ADR-0008](ADR-0008-tts-strategy.md) | Text-to-speech: owner voice first, then Kokoro / Piper with per-voice licence gate | Accepted |
| [ADR-0009](ADR-0009-stt-faster-whisper.md) | Speech-to-text and captions: faster-whisper (local) | Accepted |
| [ADR-0010](ADR-0010-visuals-non-generative-default.md) | Visuals: non-generative by default; generative image adapter disabled | Accepted |
| [ADR-0011](ADR-0011-ffmpeg-timeline-compiler.md) | Video engine: FFmpeg driven by a timeline-JSON compiler | Accepted |
| [ADR-0012](ADR-0012-secrets-encryption.md) | Secrets: AES-256-GCM envelope encryption, master key in Windows Credential Manager | Accepted |
| [ADR-0013](ADR-0013-owner-auth.md) | Owner authentication: local accounts, Argon2id, optional TOTP | Accepted |
| [ADR-0014](ADR-0014-notifications.md) | Notifications: in-app SSE + Telegram; SMTP optional; WhatsApp disabled | Accepted |
| [ADR-0015](ADR-0015-research-data-policy.md) | Research data policy: comply with the YouTube 'Data Aggregation' rule | Accepted |
| [ADR-0016](ADR-0016-publishing-safety.md) | Publishing safety after the 2 Nov 2026 change: explicit privacy, private by default | Accepted |
| [ADR-0017](ADR-0017-testing-ci.md) | Testing and CI: pytest, Vitest, Playwright, GitHub Actions | Accepted |
| [ADR-0018](ADR-0018-repo-tooling.md) | Monorepo layout and tooling | Accepted |
| [ADR-0019](ADR-0019-owner-voice-cloning.md) | Owner voice recording and owner-only voice cloning | Accepted |
| [ADR-0020](ADR-0020-stock-media-providers.md) | Optional stock video and image providers (free and paid) | Accepted |
| [ADR-0021](ADR-0021-optional-external-editors.md) | Optional external editors for video and thumbnails | Accepted |
| [ADR-0022](ADR-0022-project-licence-mit.md) | Project licence: MIT | Accepted |
| [ADR-0023](ADR-0023-dashboard-visual-design.md) | Dashboard visual design: tokens, inline icons, own Lottie animations | Accepted |
| [ADR-0024](ADR-0024-schema-generated-from-document.md) | Database DDL generated from DATABASE_SCHEMA.md | Accepted |
| [ADR-0025](ADR-0025-channel-trending-own-outliers.md) | Channel Trending: own-channel outliers and replicating own winners | Accepted |
| [ADR-0026](ADR-0026-youtube-rest-via-httpx.md) | YouTube and Google OAuth REST via httpx (no Google client libraries) | Accepted |
| [ADR-0027](ADR-0027-local-llm-qwen2.5-1.5b.md) | Local LLM fallback: Qwen2.5-1.5B-Instruct on Ollama (Apache-2.0) | Accepted |
| [ADR-0028](ADR-0028-product-site-on-semrs-subdomain.md) | Product site at tubeforge.semrs.com (web address and static hosting only) | Accepted |
| [ADR-0029](ADR-0029-local-similarity-model2vec.md) | Local similarity: model2vec static embeddings (potion-multilingual-128M, MIT) with trigram fallback | Accepted |
| [ADR-0030](ADR-0030-free-model-admission.md) | Free AI model admission rules (free, production, commercial-OK, data use, allowlisted host); Gemma 4 added; all free models in every chain | Accepted |
| [ADR-0032](ADR-0032-owner-value-add-optional.md) | The owner's own value is optional; empty `[[OWNER: …]]` parts are lifted out of the spoken text (guard `owner_slots_filled`); 3 A11 suggestions per part, never written as the owner's experience; reopen an approved script | Accepted |
| [ADR-0033](ADR-0033-tts-runtime-and-narration.md) | TTS engines in their own environment as separate programs (pinned, sha256-checked); voice licence rules (UNVERIFIED/NO never on monetised channels, listening check); TubeForge speaks, the owner confirms the narration | Accepted |
| [ADR-0034](ADR-0034-narration-styles-and-own-voice-clone.md) | Narration styles (Nature documentary etc., for the free voices and your own); your own voice clone: live-only recordings with single-use tokens, sealed samples, spoken code + same-speaker consent check, OpenVoice V2 converter, delete wipes all | Accepted |
| [ADR-0035](ADR-0035-free-stock-adapters-and-image-spike.md) | Free stock (Pexels, Pixabay) as built: off by default, your own keys, fixed hosts, 24 h cache, one owner-picked item per import with licence and credit; paid stock slots cannot be activated; image spike (Cloudflare FLUX.1 schnell) kept off | Accepted |
| [ADR-0036](ADR-0036-stock-first-scenes.md) | Stock first in scenes (owner 2026-11-29): with Pexels/Pixabay connected, each scene gets a free stock video, else a high-quality photo (Editor's Choice / large / Full HD, right orientation), else the drawn picture; charts with research numbers stay drawn; connect-and-test in one step | Accepted |
| [ADR-0037](ADR-0037-more-free-stock-sources.md) | More free stock: Unsplash (photos, free key), Wikimedia Commons, NASA and Openverse (no key); only commercial-OK licences (PD, CC0, CC BY with credit); Coverr not built (unclear terms); Pexels keys paused | Accepted |
| [ADR-0038](ADR-0038-ffmpeg-rendering-and-install.md) | FFmpeg rendering: one segment per scene (resumable), exact music ducking, two-pass loudness; FFmpeg 7.1.1 installed by setup (pinned, sha256-checked) | Accepted |
| [ADR-0039](ADR-0039-a23-quality-check.md) | A23 quality check: one FFmpeg measuring pass; intended stills/pauses excluded; true peak +0.5 dB tolerance; auditor only judges, production acts; sound fixes re-render in RENDERING (max 2) | Accepted |
| [ADR-0040](ADR-0040-auditor-role-optional.md) | The auditors' database role `tf_auditor` is used when it exists; otherwise a transaction marker only the auditor package sets; setup never stops on the role | Accepted |
| [ADR-0041](ADR-0041-shots-and-burned-in-captions.md) | Several pictures per scene (shots, one about every 5 s, changing at sentence starts, free stock with rights records); captions drawn on the picture by default (not for right-to-left languages); back to the cut from packaging | Accepted |
| [ADR-0042](ADR-0042-upload-on-approval-and-after-steps.md) | Upload starts on approval (refusal → stays APPROVED, *Upload now*); duplicate guard via the uploads playlist; thumbnail, captions, playlist and processing poll as one job; publication check every 3 h; moving a publish time needs the password, not a new approval | Accepted |
| [ADR-0043](ADR-0043-luxury-natural-style.md) | Calm, natural look: captions with each spoken word lit (no box), emojis at key moments only (Noto Emoji, OFL, bundled), eased picture moves, softer dissolves, dip to black instead of wipes | Accepted |
| [ADR-0044](ADR-0044-semrs-brand-kit.md) | SEMRS brand kit made in TubeForge: static files only (tokens, logo, app icons, UI icons, Lottie, caption style, emoji); its pictures in the asset library; copied into SEMRS products by hand, no code or connection | Accepted |
| [ADR-0045](ADR-0045-most-related-stock.md) | Stock pictures scored against the focus words (scene phrases, the sentence a shot plays under); every connected free site is asked in turn; at least half the words = related; best partial match otherwise; never a picture that matches none | Accepted |
| [ADR-0046](ADR-0046-channel-art-from-topic-and-photos.md) | Channel art follows the topic: a pattern chosen from the blueprint and laid out from the name; up to 2 related free photos (no-credit licences only, most related first) behind banners 1–2 and logo 3, text ≥ 4.5:1 over any photo; never blocks the drawing | Accepted |
| [ADR-0047](ADR-0047-own-channel-analytics.md) | Own-channel analytics: daily snapshots (channel days, traffic sources, top 200 videos per day), 28-day backfill and 3-day refetch, TubeForge's own ANALYTICS cap (1,000 calls/day, cost 1), no impressions/CTR (not in the API), the 30-day check covers analytics-only videos | Accepted |
| [ADR-0048](ADR-0048-growth-suggestions-from-measured-facts.md) | Growth suggestions (A27) cite fact ids measured in code (channel periods, videos vs median, format/length/day, retention at the hook end and dips vs re-hooks); evidence copied from the facts; `video_retention` curves of own TubeForge videos weekly; needs 3 videos × 7 days; weekly run + Get suggestions now; accepting a TOPIC suggestion creates an idea | Accepted |
| [ADR-0049](ADR-0049-comment-assistant.md) | Comment assistant: off by default per channel + force-ssl by incremental consent; daily fetch (1 unit) + Check now; minimal snapshot kept 30 days; A28 only suggests, checked in code (no links, e-mail, phone, prize lines); the owner approves each reply / hold / remove-as-spam (setModerationStatus rejected, no ban; markAsSpam no longer exists) | Accepted |
| [ADR-0050](ADR-0050-own-outliers-from-stored-analytics.md) | Own-channel outliers from the stored analytics (no YouTube call): day 1 = first day in the analytics (videos already there when the analytics started are not ranked); first-7-day views ÷ median of the last 30 other videos of the same format (all formats under 3); ≥ 2× outlier, ≥ 5× big; needs 4 videos; winners ranked by multiple; A08 gets up to 5 own outliers | Accepted |
| [ADR-0051](ADR-0051-notification-dispatch-and-semrs-push.md) | Notification dispatch (A29): delivery rows per channel; CRITICAL at once on every channel; quiet hours 23–08 PKT; daily/weekly digests (≤ 30 lines); 5 retries with backoff and retry_after; secrets, e-mails and user paths removed; send-only push to cs.semrs.com (owner exception) and optional daily summary numbers to the SEMRS data center | Accepted |
| [ADR-0052](ADR-0052-gmail-api-for-notification-email.md) | E-mail alerts through the Gmail API with Google sign-in ("Allow Gmail"), for PCs where mail ports are blocked: `gmail.send` + `openid email` only, sent to the signed-in address, refresh token encrypted, test e-mail first, testing-mode expiry → CRITICAL "allow Gmail again" | Accepted |
| [ADR-0053](ADR-0053-gmail-own-client-and-several-accounts.md) | Gmail alerts get their own Google client (`gmail_clients`, entered in Notifications › E-mail, secret write-only, one active) instead of YouTube's newest client, and several Gmail accounts (`gmail_accounts`: own encrypted token, client it was made with, sender choice, reconnect/disconnect, kept not deleted); clear `SERVICE_DISABLED` / `invalid_client` / `access_denied` / `invalid_grant` / scope messages; DB backup before migrations. YouTube's sign-in unchanged | Accepted |
| [ADR-0031](ADR-0031-live-pipeline-progress.md) | Live pipeline progress: `job_progress` table written by workers, `GET /pipeline` polled by the web; stations, % done, next station; Write again | Accepted |
