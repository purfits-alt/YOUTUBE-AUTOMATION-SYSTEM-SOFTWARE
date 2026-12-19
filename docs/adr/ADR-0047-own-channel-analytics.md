# ADR-0047: Own-channel analytics: daily snapshots, TubeForge's own quota cap, no impressions/CTR

**Status:** Accepted (owner: "Start Phase 13", 2026-12-19) · **Date:** 2026-12-19 · **Deciders:** Owner

## Context
Phase 13 step A (A26) fetches the owner's own YouTube Analytics. Google's pages (reports.query, metrics, dimensions, channel reports; read 2026-12-19) say:
- `reports.query` is `GET https://youtubeanalytics.googleapis.com/v2/reports`.
- The scope is `yt-analytics.readonly`, and the reference also asks for `youtube.readonly`, which TubeForge's base scopes already include.
- `engagedViews` exists.
- The top-videos report needs `sort` and allows at most 200 rows.
- There are **no** thumbnail-impression or click-through-rate metrics.
- **No** per-call cost or daily limit is stated.

The quota ledger refuses a method without a configured cost, and ANALYTICS had no default row.

## Decision
1. **Daily fetch, 10:40 UTC (15:40 PKT),** for every connected channel whose owner allowed the analytics permission (incremental consent, feature `analytics`). The owner's **Refresh** queues the same job for one channel.
2. **Three report kinds:**
   - channel days (`dimensions=day`);
   - traffic sources per day (`day,insightTrafficSourceType`);
   - the top 200 videos for each day (`dimensions=video`, one day per call).

   If YouTube refuses a combination with `engagedViews` (400), the same query is asked once more without it, and the dashboard then shows engaged views as not reported.
3. **Window:** the first fetch goes back 28 days. Later fetches re-fetch the last 3 stored days, because YouTube revises them, and go up to yesterday in Pacific time. Days YouTube has not finished are left out by the API itself. A fetched day replaces its stored rows (NULL video IDs defeat `ON CONFLICT`).
4. **Quota:** migration 0033 adds `ANALYTICS` with `youtubeAnalytics.reports.query = 1` and a cap of **1,000 calls a day**. This is TubeForge's own cap, not Google's. A row the owner entered is kept. A normal day needs about 3 calls per channel; a first fetch needs 30.
5. **Impressions and CTR are not shown,** because the API does not offer them. The owner sees them in YouTube Studio.
6. **Compliance:**
   - **DP-1:** only the owner's own channels; never another channel's data and never combined across channels.
   - **DP-3:** the 30-day check now also covers every video known only from analytics (not made in TubeForge), and deletes the analytics of a video that is gone.
   - **DP-4:** the disconnect deletion already covers `analytics_snapshots`.
   - Emergency Stop and the channel kill switch stop the fetch.

## Consequences
- Charts can show real data once the owner allows the permission and switches the YouTube Analytics API on in their Cloud project (free, no billing).
- If Google later publishes a quota, `quota_config` is updated from the source and the cap stays at or below it.

Free-tier check: introduces no paid dependency ✔
