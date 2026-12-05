# ADR-0038: FFmpeg rendering — scene segments, exact ducking, and FFmpeg installed by setup

**Status:** Accepted · **Date:** 2026-12-04 · **Deciders:** Owner ("go ahead with step B"), TubeForge · **Relates to:** VIDEO_PRODUCTION_SPEC §2–§4, WORKFLOW_STATE_MACHINE §4, SYSTEM_ARCHITECTURE (RAM guard)

## Context
Phase 9 step B turns timeline JSON v1 into an MP4 on the owner's Windows PC (H-LITE). It must be resumable after a crash, keep picture and sound in sync, meet the loudness target, respect the RAM guard and the night render window, and never let an asset without a rights record into a render. FFmpeg is the only free tool that does all of this; the owner's PC does not have it yet ("not found (needed from Phase 9)" in `doctor`).

## Decision
1. **Segments = scenes.** One FFmpeg command per scene (not fixed 60-s pieces): a scene is the natural unit for transitions, on-screen text and edits, so a crash loses at most one scene and an edit re-renders only the scenes it changed. Boundaries are on the frame grid; segments use identical encoder settings and are joined with `-c copy`.
2. **Sound in one pass**, separate from the picture. Music ducking is an exact `volume` expression from the narration's positions (0.3-s ramps), not a sidechain compressor, so it is deterministic and testable. Finals are normalised with two-pass `loudnorm` (linear).
3. **FFmpeg on Windows:** `tubeforge-admin fetch-ffmpeg` (run by `tubeforge.ps1 setup`, so also by `update`) downloads a pinned build — FFmpeg 7.1.1 "essentials" from the GyanD/codexffmpeg GitHub release, 92,234,348 bytes, sha256 `04861d33…a2d4` — checks size and sha256, and keeps only `ffmpeg.exe`, `ffprobe.exe` and the licence in `<data>\tools\ffmpeg`. `tubeforge.ps1` passes its path to the workers (`TUBEFORGE_FFMPEG`). On Linux and macOS FFmpeg comes from the package manager. CI uses the same installer on Windows and `apt` on Linux.
4. FFmpeg runs as a separate program from argument lists (never a shell), with filter graphs in files (`-filter_complex_script` up to FFmpeg 7.x, `-/filter_complex` from 8; the `-/` syntax failed on 7.1.1 in Windows CI).

## Consequences
- Free: FFmpeg is free software; the build is downloaded once on the owner's PC and is not shipped in this repository. That build is GPL-licensed; TubeForge only runs it as a separate program and does not link it, so TubeForge's own licence is unaffected. Introduces no paid dependency ✔.
- One more download in setup (~92 MB, once). If it fails, setup warns and TubeForge works except rendering; a render then fails with a plain message telling the owner to run setup.
- Many short segments cost a little more time than a few long ones; measured on the owner's PC in step F.
