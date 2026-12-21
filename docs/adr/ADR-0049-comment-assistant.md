# ADR-0049: Comment assistant: off by default, A28 only suggests, the owner approves each action

**Status:** Accepted (owner: "Start step D", 2026-12-20) · **Date:** 2026-12-20 · **Deciders:** Owner

## Context
Phase 13 step D adds comment moderation (A28) to the Growth & Optimization Center. The roadmap's acceptance criteria are "injection set passes" (20 cases) and "no action executes without approval". Comment text is written by strangers, so it is untrusted input to a language model.

The YouTube Data API was checked on 2026-12-20 (developers.google.com):
- The comments resource has `delete`, `insert`, `list`, `setModerationStatus` and `update`. **`comments.markAsSpam` no longer exists.**
- `comments.setModerationStatus`: `moderationStatus` = `heldForReview`, `published` or `rejected`. `banAuthor` is only allowed with `rejected`. A rejected comment cannot be published again. Scope `youtube.force-ssl`, 50 units.
- `comments.insert` (reply: `snippet.parentId` + `textOriginal`): force-ssl, 50 units.
- `commentThreads.list` with `allThreadsRelatedToChannelId`: 1 unit, newest first, up to 50 a page.

## Decision
1. **Off by default, per channel.** `channels.comment_assistant_enabled` (default false) is switched on the Comments tab. It also needs the `youtube.force-ssl` scope, asked for by incremental consent (feature `comments`), only when the owner presses **Allow comments**. Turning it off deletes the undecided suggestions.
2. **Fetching.** Daily at 11:50 UTC (16:50 PKT), only channels switched on with the permission, plus **Check comments now** (one waiting check per channel). One `commentThreads.list` call (1 unit) per channel per run: the newest 50 published threads.
   - Skipped: comments already stored, the channel's own comments, and threads the channel already answered.
   - At most 30 comments go to A28 per run; the rest are picked up next time.
   - Refused under Emergency Stop or the A28 kill switch.
3. **What is kept (minimal).** For each comment: its id, video id, author display name, the text (≤ 1,500 characters), published time and likes. It is kept **30 days** and deleted earlier when the channel disconnects, when the video is gone (DP-3 30-day check) or (undecided ones) when the assistant is turned off. Never combined across channels (DP-1).
4. **A28 only suggests.** Comments go in an untrusted data block. A28 returns, per comment, a kind (QUESTION, PRAISE, CRITICISM, SPAM, ABUSE, OTHER), a suggestion (REPLY, HOLD_FOR_REVIEW, MARK_SPAM, NONE), an optional reply draft and a reason. Code checks every item:
   - unknown or repeated comment ids are dropped;
   - a reply draft with a link, an e-mail address, a phone number, a prize or giveaway line, a forbidden phrase, or more than 300 characters is removed, and the suggestion becomes NONE with the reason why;
   - A28 has no tools and cannot call YouTube.
5. **The owner approves each action.** Approve runs one action, at once, in the API, through SafeYouTubeClient with quota reserved:
   - **Post a reply** → `comments.insert` (the owner may edit the reply, ≤ 1,000 characters; the owner's own words are checked only for length, because the owner is responsible for them).
   - **Hold for review** → `setModerationStatus heldForReview`.
   - **Remove as spam** (asks to confirm) → `setModerationStatus rejected`, **without** banning the author. This replaces "mark as spam", which YouTube removed.
   - **Ignore** changes nothing on YouTube.
   - Blocked by Emergency Stop and the A28 kill switch; posting a reply is also blocked by the publishing kill switch. A YouTube error keeps the suggestion open with the error shown.
   - Every decision is audited (`comments.reply_posted`, `held_for_review`, `removed_as_spam`, `suggestion_rejected`).
6. **Quota.** `comments.setModerationStatus` (50) is added to the cost table (migration 0035); `comments.insert` (50) and `commentThreads.list` (1) were already there.

## Consequences
- A comment can never make TubeForge act: the model's output is only a suggestion, checked in code, and every YouTube action is the owner's click.
- "Mark as spam" in the older specs means "remove as spam" (rejected, no ban).
- Comments on videos not made in TubeForge are included (they are the owner's own channel); their video title shows as "one of your videos".
- Introduces no paid dependency ✔ (free YouTube Data API quota; free-tier AI chain).
