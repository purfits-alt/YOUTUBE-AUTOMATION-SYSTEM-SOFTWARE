# ADR-0037: More free stock sources — Unsplash, Wikimedia Commons, NASA, Openverse

**Status:** Accepted (owner request 2026-11-29) · **Date:** 2026-11-29 · **Deciders:** Owner, TubeForge · **Extends:** ADR-0035, ADR-0036

## Context
- **Owner (2026-11-29):** "on Pexels: New API key issuance is currently paused and cannot be requested. Pixabay done, add all other free sites like this, i.e. Unsplash etc. and more."
- Each candidate's terms were checked on its own pages (2026-11-29, via search, because the build sandbox cannot open them). The test was: free, commercial use in monetised videos, an official API, and no scraping.
  - **Unsplash:**
    - Licence: the Unsplash License allows commercial use; credit is not required.
    - API guidelines: credit the photographer and Unsplash with links (UTM parameters), use the image URLs the API returns, and call `links.download_location` whenever a photo is used. Keep the key secret (a server proxy is fine).
    - Limits: Demo 50 requests per hour.
    - Photos only.
  - **Wikimedia Commons:**
    - Licences: each file has its own licence in `extmetadata` (`LicenseShortName`). Multi-licensed files are noted as unreliable.
    - The User-Agent policy asks clients to identify themselves.
    - No key needed.
  - **NASA Image and Video Library** (`images-api.nasa.gov`):
    - NASA media is generally not copyrighted in the US.
    - NASA logos and insignia are not public domain, and commercial use must not imply NASA endorsement.
    - Identifiable people raise privacy or publicity questions.
    - Third-party items are marked with the copyright holder.
    - No key needed.
  - **Openverse:**
    - Openly licensed media (CC or public domain).
    - Anonymous use is throttled.
    - The API terms say Openverse *may* charge for commercial or heavy use in future.
    - No key needed.
  - **Coverr (videos):**
    - Its free key and commercial licence look fine.
    - But its own pages disagree on credit and limits, and its API documentation could not be read. **Not built**; to be revisited if the owner asks.
  - **Pexels:** stays. Existing keys keep working; new keys are paused by Pexels.

## Decision
1. **Four more adapters** (`tubeforge.stock.sources`), registered after Pexels and Pixabay, all **off by default** (migration 0023):

   | Source | Key | Content | Licences kept |
   |---|---|---|---|
   | Unsplash | owner's free key | photos | Unsplash License |
   | Wikimedia Commons | none | photos, WebM videos ≤ 1080p | public domain, CC0, CC BY (credit recorded) |
   | NASA | none | photos, MP4 videos | NASA's own; third-party-marked items skipped |
   | Openverse | none | photos | CC0, Public Domain Mark, CC BY (credit recorded) |

   Anything NonCommercial, NoDerivatives, ShareAlike, GFDL or unknown is **never** used.
2. **Per-item licences:**
   - Each item carries its own licence, licence link and whether credit is required. These go into the rights record (`licence_name`, `licence_url`, `attribution_required`, `attribution_text`).
   - The credit lines are ready for the video description (Phase 10).
3. **Unsplash rules in code:**
   - `Authorization: Client-ID …`, `content_filter=high`;
   - photographer and site links carry `utm_source=tubeforge&utm_medium=referral`;
   - the photo comes from the API's own `urls.raw`, sized to at most 2400 px;
   - `download_location` is called when the photo is used.
4. **Same network rules** as ADR-0035:
   - every source has a fixed host list (Openverse files only from a few known hosts: Flickr, Wikimedia, rawpixel, nappy);
   - https and public addresses only, redirects re-checked;
   - the User-Agent identifies TubeForge with the owner's contact setting.
5. **Stock first** (ADR-0036) uses every connected source:
   - videos: Pexels, then Pixabay, Wikimedia Commons, NASA;
   - photos: Pexels, Pixabay, Unsplash, Wikimedia Commons, NASA, Openverse.

   Sources without a kind are skipped for that kind.
6. **Connect in one step** (`POST /stock/{provider}/connect`):
   - sources without a key just switch on and run a test search;
   - Unsplash asks for its key;
   - the Visual Studio box lists the sources not connected yet, says which need a key, and notes that Pexels has paused new keys.

## Consequences
- The owner can get stock without Pexels: Pixabay (videos and photos), Unsplash (photos), and three no-key sources.
- NASA is useful mainly for space and science topics.
- Openverse and Commons collections sometimes mislabel licences. The source page is recorded with every file, so the owner can check it.
- Free-tier check: introduces no paid dependency ✔ (all free; Unsplash with the owner's own free key; nothing is bought).
