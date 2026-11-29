# ADR-0035: Free stock adapters (Pexels, Pixabay) as built, paid stock slots, and the image-provider spike

**Status:** Accepted (Phase 8 step D4, owner "go ahead with D4", 2026-11-29) · **Date:** 2026-11-29 · **Deciders:** Owner, TubeForge

## Context
- ADR-0020 chose three stock paths:
  - A: manual licensed import (built in step D3);
  - B: optional free API adapters, off by default;
  - C: paid API slots, disabled with budget 0.
- The roadmap asked us to verify the official Pexels and Pixabay API terms before building B. It also asked for an image-provider spike that stays off unless the provider is free and commercial-OK (ADR-0010).
- **Terms check (2026-11-29).** The provider pages could not be opened from the build sandbox (its network blocks pexels.com and pixabay.com). So the terms were read from search results of the providers' **own** pages: pexels.com/api/documentation, help.pexels.com, pexels.com/license, pixabay.com/api/docs, pixabay.com/service/license-summary and pixabay.com/service/terms. Each registry row records the page and the date. Recheck on the live pages when a row's "reverify" badge appears (`verified_at` + 90 days).
  - **Pexels API:**
    - The key goes in the `Authorization` header.
    - Free limits are **200 requests per hour and 20,000 per month**; limit increases are paused.
    - Caching responses for 24 h is recommended.
    - Show a prominent link to Pexels ("Photos provided by Pexels") and credit photographers where possible.
    - Do not replicate Pexels (an app that only serves images to download).
  - **Pexels License:**
    - Free commercial use; attribution is not required.
    - Not allowed: selling unaltered copies; redistributing on stock or wallpaper sites; showing identifiable people in a bad light or implying endorsement; use in a trademark or business name; people in political contexts.
    - Scraping or automated collection is forbidden, including for machine learning.
  - **Pixabay API:**
    - The key is the `key` query parameter.
    - Default limit is **100 requests per 60 s**.
    - Requests **must be cached for 24 h**; systematic mass downloads are not allowed.
    - Do not hotlink permanently: download the images you use.
    - Show where results come from.
  - **Pixabay Content License:**
    - Commercial use is allowed; attribution is not required.
    - Not allowed: standalone sale or distribution of unaltered content; commercial use of recognisable trademarks or logos; immoral, illegal or misleading use; bulk copying; training AI.

## Decision
1. **Registry rows (migration 0021), all disabled.**
   - `pexels:stock` and `pixabay:stock` (STOCK, Tier F). Each has its own key family, so the two keys are separate.
   - Published limits are shown, and enforced as `usage_limits`: Pexels 20,000 per month, Pixabay 100 per minute.
   - The owner adds their own free key in Cost & Usage › Providers and switches the provider on. Keys are sealed with SecretBox, like every provider key.
2. **One HTTP client for stock (`tubeforge.stock.StockHttp`).**
   - Allowed hosts are fixed per provider: `api.pexels.com`, `images.pexels.com`, `videos.pexels.com`; `pixabay.com`, `cdn.pixabay.com`.
   - The research fetcher's address rules apply: https only, no IP literals, every resolved address public, the connected peer re-checked, each redirect re-checked.
   - The key is never sent across a redirect, and never put in a cache key or a log.
   - Limits: JSON ≤ 2 MB, previews ≤ 2 MB, photos ≤ 20 MB, MP4 ≤ 150 MB. Only the expected content types are accepted.
3. **Search:**
   - Search runs only when the owner asks, never from an agent. The agents' `stock_search_terms` are shown as clickable ideas.
   - Each answer is cached 24 h in `gateway_cache` and counted in `usage_records`.
   - Previews come through `GET /stock/preview`, which accepts only the provider's own hosts and image types. The browser never contacts the provider.
   - The provider's credit line is shown under the results.
4. **Import of one item:**
   - `POST /projects/{id}/scenes/{scene_id}/stock` needs permission `stock.import`, a confirm tick and the licence summary shown first.
   - The job `media.stock_import` reads the item **again from the API by its numeric id**; the download URL never comes from the browser. It then downloads that one file: a photo, or an MP4 of 1080p at most.
   - The file is checked like the owner's own files (sniffed type; photos are decoded safely).
   - It is stored with origin `STOCK_FREE_API` and a rights record: basis `STOCK_FREE_LICENCE`, licence name and URL, commercial use allowed, credit "Photo by … on Pexels", source page and item id, and lineage (author, chosen by, API terms, date checked).
   - The scene keyframe inherits those rights (`attach_media`). There is no bulk import and no automatic import.
5. **Paid stock (path C) stays an interface only.**
   - Slots are added for Shutterstock, Adobe Stock, Storyblocks, Pond5 and Getty/iStock (Tier P), and `PaidStockProvider` defines the methods an adapter must provide.
   - `PAID_ADAPTERS` is empty, so `registry.has_adapter()` is false for these slots. As a result the enable switch and the two-step paid activation both refuse with `NOT_CONFIGURED`.
   - Nothing can be bought, and the stock budget stays 0. Paid stock is bought on the provider's site and imported with proof (path A).
6. **Image-provider spike → kept off.**
   - Candidate: Cloudflare Workers AI with FLUX.1 [schnell]. The weights are Apache-2.0. The free allowance is 10,000 "neurons" a day, and use above it needs the paid Workers plan.
   - It is recorded as `cloudflare:flux-1-schnell` (IMAGE, Tier F, commercial use REVIEW), with **no adapter**, so it cannot be switched on.
   - Reasons to keep it off now:
     - It needs a Cloudflare account and token.
     - The free plan restricts some heavy models, and the search did not say whether this one is restricted.
     - AI pictures need the YouTube "altered or synthetic content" disclosure.
     - Procedural templates plus the owner's own or stock media already cover Phase 8.
   - Revisit in Phase 10 (thumbnails) only if the owner asks. Gemini image models stay ⛔ (not on the free tier).

## Consequences
- The owner can use free stock photos and videos in scenes with correct credits. The rights travel with the picture into the render, and the credit lines are available for the video description (Phase 10).
- The Originality Auditor's stock-share warning (60 % of runtime, ADR-0020) arrives with the Phase 9 timeline, which knows each scene's duration.
- Free-tier check: introduces no paid dependency ✔. Both APIs are free with the owner's own keys and off by default; paid slots cannot be activated; the image spike is off.
