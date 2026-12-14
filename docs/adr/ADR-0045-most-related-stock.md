# ADR-0045: Stock pictures are chosen by how well they fit the script, across every free site

**Status:** Accepted (owner request, 2026-12-14) · **Date:** 2026-12-14 · **Deciders:** Owner

## Context
The owner asked that TubeForge pick the images that fit the content best: the script, the focus keywords and the sentence a picture plays under. If one free site has nothing related, TubeForge should search the next free site.

Until now, stock first (ADR-0036) took the **first unused result** of the first site that answered, whatever it showed. It moved to the next site only when a site returned nothing at all.

## Decision
1. **Every result is scored** against the focus words (`tubeforge_agents/stock_match.py`).
   - **Focus words:**
     - for a scene: its search phrases from the visual plan, strongest first, then the main words of its narration;
     - for an extra shot: the sentence it plays under, then the scene's phrases.
   - **What the site says about a result:** its description, tags or title, plus the words in its page address. Pexels clips have no description, but their address names what they show.
   - **Matching:** filler words are dropped and word endings trimmed, so "sleeping" matches "sleep".
   - **Score:** the share of focus words found. The scene's whole narration only breaks ties.
2. **Related** means at least half of the focus words are found.
3. **The search walks every connected free site.** For each phrase, strongest first, every site is asked: clips first, then photos (shots alternate). Sites are asked in the order Pexels, Pixabay, Unsplash, Wikimedia Commons, NASA, Openverse. The first related result is taken.
4. **If no site has a related result,** the best partial match from all sites and phrases is used.
5. **A result that matches none of the focus words is never used.** The scene keeps its drawn picture, and the reason is shown ("no related stock video or photo on any connected site"); an extra shot is left out, and the scene's own picture is framed anew.
6. **A file that cannot be stored** (wrong type, too large) is skipped, and the next best result is tried, up to 3 times.
7. **The fit is recorded:**
   - in the scene's reason ("matches 2 of 3 focus words");
   - in `template_params._stock_match` and each shot's `match`.
8. **Unchanged:** the choice is made by code, not an AI agent; quality filters, rights records, each item once per video, charts stay drawn, the owner's own media are never replaced.

## Consequences
- **Pictures follow the words they play under.** A rare subject is found on whichever free site has it, when more than one is connected.
- **More searches when the first site has nothing related.** At worst, per scene: phrases × 2 kinds × connected sites. Searches stay cached for 24 h, and a site that hits its limit or refuses the key is skipped for the rest of the run, as before.
- **More drawn scenes may remain.** Scenes with no related picture anywhere stay drawn instead of showing something unrelated. The owner can still pick any stock item by hand in Visual Studio.

## Free-tier status
Introduces no paid dependency ✔ (only the free sites the owner has already connected).
