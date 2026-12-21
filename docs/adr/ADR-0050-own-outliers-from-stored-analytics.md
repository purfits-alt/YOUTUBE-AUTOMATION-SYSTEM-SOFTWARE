# ADR-0050: Own-channel outliers come from the stored analytics; day 1 is the first day a video appears

**Status:** Accepted (owner: "Start next step", 2026-12-21) · **Date:** 2026-12-21 · **Deciders:** Owner

## Context
Phase 13's last step is own-channel outlier detection (`GET /channels/{id}/outliers`, US-4.6). It feeds Channel Trending › Outliers, the Replicate winners and A08. ADR-0025 defines an outlier: an own video whose views at age N days are ≥ 2 × the channel median at the same age (last 30 videos of the same format); ≥ 5 × is a big outlier.

The stored analytics (ADR-0047) have a few limits:
- per-video daily rows (the top 200 videos a day, from a 28-day backfill onward);
- no publish date or title for videos not made in TubeForge;
- no CTR or impressions.

## Decision
1. **No new YouTube call.** Outliers are computed on request from `analytics_snapshots` of that one channel. Only the owner's own channel; nothing is combined across channels (ADR-0015, DP-1).
2. **Day 1** of a video is the first day it appears in the stored analytics. A video that is already there on the channel's first stored day was published before TubeForge started reading analytics. Its first days are unknown, so it is **not ranked**; the page says how many such videos there are.
3. **The measure:** views in the first 7 days (N = 7, as in ADR-0048). It is compared with the median first-7-day views of the channel's last 30 other ranked videos of the same format.
   - The format is LONG or SHORT for a TubeForge video, and unknown for a video made elsewhere (those are compared with each other).
   - With fewer than 3 videos of the same format, the comparison uses all formats, and the page says so.
4. **The levels:** multiple = 7-day views ÷ that median. ≥ 2 = outlier, ≥ 5 = big outlier, otherwise "usual".
   - The page ranks every video that has 7 days of data (up to 100), highest multiple first.
   - It needs at least 4 such videos; otherwise it shows the reason.
5. **Shown per video:**
   - the multiple and level;
   - the first-7-day views and the median it was compared with;
   - total views, engaged views and average view duration;
   - day 1.

   CTR is not shown (not in the API, ADR-0047).
6. **Tiles:**
   - outliers whose day 1 is in the last 30 days;
   - the best multiple;
   - the median first-7-day views of the ranked videos.
7. **Replicate** lists the channel's own TubeForge videos with their multiple and level, the biggest outliers first. **Replicate this** is offered only for TubeForge videos, because a variation needs the source project.
8. **A08** receives up to 5 of the channel's own outliers (TubeForge titles, format, multiple) in an untrusted data block. It may follow what worked, never repeat it.

## Consequences
- An older channel sees its outliers only for videos published after TubeForge started reading its analytics.
- A video made elsewhere shows as "Video <id> (not made in TubeForge)". Fetching its title would need a `videos.list` call; this can be added later if the owner asks.
- Introduces no paid dependency ✔ (stored data only).
