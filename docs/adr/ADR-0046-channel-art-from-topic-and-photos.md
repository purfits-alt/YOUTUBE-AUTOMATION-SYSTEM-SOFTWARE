# ADR-0046: Channel art follows the channel's topic, with related free photos

**Status:** Accepted (owner request, 2026-12-19) · **Date:** 2026-12-19 · **Deciders:** Owner

## Context
The owner said channel branding made "only the channel name". They asked for pictures from free sites, or art TubeForge creates itself, systematically from the channel name and the approved blueprint's content.

Until now (Phase 8 step A, ADR-0043's luxury style untouched), the logo and banner were the name, the tagline and geometric shapes in the blueprint's colours. The module docstring said "no stock images".

## Decision
1. **A topic pattern on every channel.** It is chosen by code from the blueprint's niche, pillars, positioning and description, else the channel's name:
   - circuit lines for tech and AI;
   - rising bars for money and business;
   - hexagons for science and health;
   - stars for space;
   - waves for nature, calm, travel and food;
   - dots otherwise.

   Its layout comes from the channel's name, so the same channel always gets the same art and two channels never share one. The pattern is never drawn inside the text area, so text contrast does not change. It is used on banner 3 ("Band · Circuit").
2. **Related free photos.** When a free stock site is connected, the `media.channel_art` job looks for up to 2 related photos before drawing (`tubeforge_agents/brand_pictures.py`).
   - **Search phrases, strongest first:** the niche, each pillar, the main words of the positioning, then the channel's name.
   - **Choosing:** the same most-related-first rule and site order as the video scenes (ADR-0045). Landscape and quality only.
   - **Photos only, and only licences that need no credit line**, because a banner has nowhere to show one. A result that needs a credit is skipped for the next one.
   - The two photos come from different phrases, so the two banners show different things.
3. **Where the photos are used:**
   - **Banner 1 "Photo centre":** the whole photo shaded with the brand's dark colour, the text centred.
   - **Banner 2 "Photo band":** the photo stays bright, and a shaded band carries the text.
   - **Logo 3 "Photo monogram":** the photo shaded, with the monogram and the accent ring.
   - **The other designs stay drawn,** so there is always a choice.
   - With no photo, the 3 + 3 designs are drawn as before, with the pattern added to banner 3.
4. **Readable whatever the photo shows.** The shade is the least opacity at which the text reaches 4.5:1 against both the darkest (black) and the lightest (white) pixel the photo could have.
5. **Rights.**
   - Each photo is stored first, as a `STOCK_FREE_API` asset with its own `STOCK_FREE_LICENCE` record: provider, page, author, item id, the phrase it was found by and how well it matched.
   - The drawn art's rights record names the photo (asset id, credit, licence), and its licence line says "photo: …".
6. **Never blocking.** No connected site, nothing related, or a failing site means the art is drawn without a photo. The reason is logged.
7. **A channel without a blueprint** (new or added by hand) is drawn from the owner's chosen colours. Its pattern and photo phrases come from its name.

8. **The owner's own banner (2026-12-19, same day).** The owner can also pick the photo themselves (the same free-site search as video scenes) and write 1–3 text boxes. The same rules apply: no-credit licences only, the photo's own rights record, text inside the area every device shows at ≥ 4.5:1. A design made in the owner's free Canva account can be uploaded with a rights confirmation and is fitted to YouTube's size. TubeForge never signs in to Canva (owner choice: "Open in Canva").

## Consequences
- **Every channel's art now shows what the channel is about,** not just its name.
- **Up to 6 phrases × the connected sites are searched per drawing.** Searches are cached for 24 h, and a site at its limit is skipped.
- **On first drawing, design 1 (the photo banner, when one was found) is picked.** A redraw keeps the owner's earlier pick for the same blueprint.
- **No AI image model, no paid service.** Free sites only, through the registered stock adapters and allowlist.

Free-tier check: introduces no paid dependency ✔.
