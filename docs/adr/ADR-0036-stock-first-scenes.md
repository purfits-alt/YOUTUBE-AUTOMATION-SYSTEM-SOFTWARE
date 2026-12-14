# ADR-0036: Stock first in scenes — free stock videos, then high-quality photos, then drawn pictures

**Status:** Accepted (owner instruction 2026-11-29, with the Phase 8 approval) · **Date:** 2026-11-29 · **Deciders:** Owner, TubeForge · **Amends:** ADR-0020 ("only the owner selects stock") and ADR-0035 §4

## Context
- **Owner (2026-11-29):** "approved, BUT THE FREE SOURCE IMAGE/VIDEO SITES NOT OPENED. ALSO ADD THE VIDEO FIRST THEN IMAGES IN SCENES. YOUR IMAGES FOR RUNNING SCRIPT ARE VERY LOW CLASS. ADD VIDEO FIRST THEN LUXURY IMAGES STYLE FROM FREE SITES (COMMON USER LICENCES)."
- Until now each scene got a picture drawn by TubeForge (templates). Stock was only used when the owner picked one item by hand, and only after connecting Pexels or Pixabay in Cost & Usage. The owner reports the free sites "did not open", most likely because no key was connected yet.
- **Licences:** the Pexels License and the Pixabay Content License both allow free commercial use without required credit (ADR-0035). Their API terms allow search and download of the items an app uses: Pexels within 200 requests per hour, Pixabay with 24 h caching and no mass downloads.
- **Risk:** YouTube's reused-content policy. A video made mostly of stock footage needs real narration and the owner's own value. TubeForge always has narration and the owner's parts. The 60 % stock-share warning (ADR-0020) comes with the Phase 9 timeline.

## Decision
1. **Stock first (default when a free stock provider is connected).**
   - After the visual plan draws every scene (the fallback is always there), `fill_scenes` gives each scene a free stock **video** first. Pexels is tried, then Pixabay.
   - If no video fits, the scene gets a **photo**.
   - Only if neither fits does the scene keep its drawn picture, with the reason stored and shown.
   - **Charts with research numbers stay drawn,** because their numbers must come from the brief. The owner's own or hand-picked media are never replaced.
   - Each item is used **once per video**.
2. **"Luxury" quality filters, picked by code:**
   - Pexels: photos `size=large` (24 MP+), videos `size=medium` (Full HD).
   - Pixabay: Editor's Choice, most popular first, at least 1920 px wide for photos and 1280 px for videos. If Editor's Choice finds nothing, one more search runs without it.
   - Orientation: landscape for long videos, portrait for Shorts.
   - Downloads: videos are the largest MP4 up to 1080p; photos are Pexels `large2x` or Pixabay `largeImageURL`.
   - A scene is drawn full-frame (`ken_burns_photo`) with its on-screen text as the caption. The motion is added by the Phase 9 renderer.
3. **Search words:**
   - A13 Visual Creative prompt **v1.1** gives every scene 1–3 English phrases that describe real footage (a concrete subject and setting, no brands, no famous people). Migration 0022 moves installs still on the seeded v1.0.
   - Without them, code uses the main words of the scene's visual idea.
4. **Who chooses:**
   - The choice is made by **code**, not by an AI agent. Since 2026-12-14 (ADR-0045) it is the **most related** unused result across all connected free sites, scored against the scene's focus words; before, it was the first unused result of the first site. Agents still never buy, download or publish anything.
   - Rights lineage records `chosen_by: TubeForge (stock first, owner setting 2026-11-29)`.
   - The owner can replace any scene in Visual Studio (their own file, another stock item, or a template).
5. **Rights and rules are unchanged** (ADR-0035):
   - every file is read again by its id from the provider's API and comes only from the provider's hosts;
   - each file is checked, then stored as `STOCK_FREE_API` with a `STOCK_FREE_LICENCE` record (licence, credit "Video by … on Pexels", source page, item id);
   - the scene keyframe inherits these rights;
   - scene `treatment` is `STOCK_MEDIA` (migration 0022).
   - Without ffmpeg yet, a stock video's keyframe is the provider's own thumbnail picture.
6. **"The sites did not open" → connect and test in one step:**
   - `POST /stock/{provider}/connect` saves the owner's free key (sealed), switches the provider on, and runs one test search.
   - It answers in plain words whether the key works ("Pexels works: a test search found … photos", or why not: wrong key, limit reached, the site could not be reached from this PC).
   - Visual Studio shows this connect box at the top, with links to the free key pages.
   - `POST /projects/{id}/stock-fill` (job `media.stock_fill`) fills an existing project's drawn scenes with stock.
7. **Limits:**
   - A video of N scenes costs at most about N × (2 to 4 searches + 1 item lookup) Pexels requests, well under 200 per hour for a 20-scene video. Searches are cached 24 h.
   - Rate limits or a refused key stop that provider for the rest of the run, and the drawn pictures stay.

## Consequences
- With Pexels or Pixabay connected, new videos come with real footage in most scenes, and with high-quality photos where no footage fits.
- Disk: stock videos are about 10–40 MB each at 1080p, so a 20-scene video can use about 300–600 MB of stock in its project folder.
- Free-tier check: introduces no paid dependency ✔ (both providers are free with the owner's own key; nothing is bought).
