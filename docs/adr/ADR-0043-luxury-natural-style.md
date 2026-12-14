# ADR-0043: A calm, natural look — words lit as they are spoken, emojis at key moments, eased moves

**Status:** Accepted · **Date:** 2026-12-14 · **Deciders:** the owner (request 2026-12-14: cuts, transitions, motion, animation, funny emojis and captions added naturally, "luxury natural style"; chose *emojis at key moments only* and *word highlight*) · **Relates to:** ADR-0041, VIDEO_PRODUCTION_SPEC §4–§5

## Context
ADR-0041 added several pictures per scene and captions drawn on the picture (white text on a dark box). The owner wants the finished video to feel calmer and more polished, with captions that follow the voice word by word and a light touch of fun.

## Decision
1. **Captions:** two short lines in white with a soft shadow and a thin dark edge (no box). The word being spoken is drawn in the brand accent, or in gold when the accent is too dark to read on a picture. The narration has no word timings, so each caption's time (already laid on the measured speech) is shared between its words by their length.
2. **Emojis at key moments only:** a caption gets an emoji when one of its words clearly matches a fixed list of 30 (money, a tip, a warning, a surprise …), never in the first 2 s and at most one every 15 s. It pops in beside the caption (small → slightly too big → its size, about 0.2 s) and leaves with it. The pictures are Google's **Noto Emoji v2.047** (SIL Open Font License 1.1), bundled in `workers/tubeforge_media/assets/emoji/` with their licence and SHA-256 sums, like the bundled fonts: they are part of the renderer, not media assets, so they need no per-video rights record.
3. **Drawing:** every caption state is a transparent PNG; one FFmpeg concat list per scene shows them in order (one input per scene, however many words).
4. **Motion and transitions:** every picture move is eased (smoothstep: it starts and ends softly); shots inside a scene dissolve over 0.5 s (was 0.35 s); scenes join with a 0.6 s dissolve (was 0.4 s); a pattern interrupt is a 0.5 s dip through black instead of a wipe. Shorts keep their quick cuts.
5. The renderer's compiler version goes to 4, so old cached segments are rendered again once.

## Consequences
- The video reads as one calm, continuous piece; viewers without sound follow word by word.
- Word timing is close but not exact (shared by length); real word timings can replace it later without changing the look.
- Free: Pillow, FFmpeg and bundled OFL pictures. Introduces no paid dependency ✔.
