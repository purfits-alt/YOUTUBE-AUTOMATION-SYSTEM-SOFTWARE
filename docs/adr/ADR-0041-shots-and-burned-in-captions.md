# ADR-0041: Several pictures per scene ("shots") and captions drawn on the picture by default

**Status:** Accepted · **Date:** 2026-12-13 · **Deciders:** the owner (request 2026-12-13: a 6.5-minute video showed only 16 pictures, long scenes held one picture, no captions on the video; "show it as one natural shot") · **Relates to:** VIDEO_PRODUCTION_SPEC §4–§5, WORKFLOW_STATE_MACHINE §2, gap G7

## Context
The cut had one picture or clip per scene. Scenes of 20–40 seconds held one picture with a slow move, which looks like a slideshow. Captions were made (Phase 10) but only sent to YouTube as a caption file, so the video itself had no text on it.

## Decision
1. **Shots inside a clip.** Timeline v1 `VideoClip` gets an optional `shots` list (`asset_id`, `at_s` from the clip's start, `still`, `in_s`, `effects`). The edit model stays one clip per scene, so every existing edit, trim and owner change keeps working. A trim drops a shot left with under 0.5 s.
2. **How many.** A16 aims for one picture about every 5 s on long videos (3–7.5 s) and every 2.2 s on Shorts (1.4–3.5 s). Each change moves to a sentence start when one is within 1.5 s (0.6 s on Shorts), so the picture changes with what is said.
3. **Which pictures.** Free stock (ADR-0037 sources, commercial-OK licences only, each with its rights record) is searched with words from that part of the narration, then the scene's own words; each item is used once per video, video clips and photos alternate. With no stock source on, a photo scene gets new framings of its own picture. Text and chart pictures stay one shot. Every shot is checked by the asset rules (rights record, kind) and counted by A21 and the stock-share measure for the time it is on screen.
4. **Flow.** Shots join with a short dissolve (0.35 s); moves cycle through zoom in, pan, zoom out so neighbours never repeat a move.
5. **Captions on the picture by default** (`captions.burn_in = true`), drawn bottom-centre in a dark rounded box (higher on Shorts), from the same timed captions as the caption file. On-screen text moves to the top while captions are on. Right-to-left languages (Urdu, Arabic, Persian, Hebrew) stay off the picture until a shaping font is bundled. The owner turns it on or off per video (`set_captions` edit).
6. **Existing cuts.** `POST /projects/{id}/timeline/shots` (job `content.shots`) adds shots and captions to the current cut as a new version, keeping the owner's edits. A finished project in PACKAGING can go back to the cut (`reopen_cut`, owner only); a new approval and a new final render follow.

## Consequences
- Long videos look like continuous footage instead of a slideshow, and viewers without sound can follow.
- More stock requests per video (capped at 12 extra pictures per scene), all on free sources and inside their limits.
- The renderer's compiler version goes to 3, so old cached segments are rendered again once.
- Free: only free stock sources and FFmpeg. Introduces no paid dependency ✔.
