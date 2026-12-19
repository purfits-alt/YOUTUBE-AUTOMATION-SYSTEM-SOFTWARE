# ADR-0048: Growth suggestions cite facts measured in code; retention curves of own videos

**Status:** Accepted (owner: "Start step C", 2026-12-19) · **Date:** 2026-12-19 · **Deciders:** Owner

## Context
Phase 13 step C needs A27 growth suggestions, including retention dips compared with the hook and re-hook positions. The roadmap's acceptance criteria are "suggestions cite metrics" (an evidence-required test) and "no action executes without approval".

A model asked to cite metrics can still invent a number or quote one wrongly. Retention needs data that step A did not store: YouTube Analytics' audience-retention report (`dimensions=elapsedVideoTimeRatio`, `filters=video==ID`, metrics `audienceWatchRatio` and `relativeRetentionPerformance`). It works for one video per call.

## Decision
1. **Retention curves** are stored in a new table, `video_retention`: one row per own TubeForge video, with 100 points from 1 % to 100 % of the video.
   - They are fetched with the daily analytics job, at most once a week per video, only for videos first seen in the last 90 days, and at most 10 per run. Each fetch is 1 call in the ANALYTICS bucket.
   - A video YouTube refuses (too few views) is stored with an empty curve, so it is not asked again for a week.
   - Videos not made in TubeForge get no retention fetch, because there are no hooks to compare them with.
2. **Facts in code** (`tubeforge/growth.py`):
   - channel totals against the previous 28 days;
   - traffic-source shares;
   - each video against the channel median;
   - Shorts against long videos, length, and the day a video was first seen;
   - for each TubeForge video with a curve, the share of viewers still watching at the end of the hook (from the locked script's `hook.est_s`), plus up to two sharp drops (≥ 3 × the curve's typical step and ≥ 3 points; the last 5 % is ignored). Each drop is placed against the script's re-hooks ("1 % of the video after the re-hook at 30 %").

   Every fact gets an id (`F1`…, at most 40).
3. **A27 cites fact ids, not numbers.**
   - Its output schema requires at least one `{"fact_id"}` per suggestion. Code drops any suggestion that cites no existing fact, and any suggestion with a forbidden phrase (a growth promise).
   - The stored evidence is copied from the facts (metric, value, comparison), so a stored number always comes from the owner's own analytics.
   - This refines AGENT_PROMPTS A27, whose evidence used to be free text.
4. **Minimum data:** suggestions need 3 videos with 7 days of analytics (FRONTEND_SPECIFICATION §24 empty state). Without that data the run is skipped and the reason is shown.
5. **Schedule:** weekly on Mondays at 11:20 UTC (16:20 PKT), after the daily fetch. The owner can also press **Get suggestions now**: one waiting run per channel, refused under Emergency Stop or a kill switch.
6. **Replacing suggestions:** a new run replaces the undecided suggestions and keeps the decided ones.
7. **Owner decides every one:**
   - Accepting a suggestion that carries an idea (TOPIC) creates that idea in Ideas, in state SUGGESTED, with `growth_suggestions.idea_id` linking the two. Any other suggestion is only marked accepted.
   - Nothing is ever applied to YouTube.
   - Each decision is audited.
8. **Data rules:**
   - DP-3: `video_retention` rows of a removed video are deleted by the 30-day check.
   - DP-4: `video_retention` and `growth_suggestions` (derived from the analytics) are deleted with the channel's API data.
   - DP-1: only the owner's own channel; never combined across channels.

## Consequences
- The evidence shown to the owner can be trusted: it is the measured number, not the model's wording.
- A27 cannot invent a metric, but it can still misread one. The owner reads the evidence next to each suggestion before deciding.
- A channel with very few videos sees "not enough data yet" until the third video has a week of data.

Free-tier check: introduces no paid dependency ✔
