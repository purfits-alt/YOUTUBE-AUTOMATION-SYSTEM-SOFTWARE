# ADR-0019: Owner voice recording and owner-only voice cloning

**Status:** Accepted (owner request at C2, 2026-11-08) · **Date:** 2026-11-08 · **Deciders:** Owner, Claude Code

## Context
The owner asked for an option to record their own voice **and** to clone it, so that narration in their voice can be generated without recording every line. Verified on 2026-11-08:
- **YouTube policy:** the official "Disclosing altered or synthetic content" help page lists "*Cloning one's own voice to create voice overs or dubs*" among the examples that **creators don't have to disclose** ([YouTube Help 14328491](https://support.google.com/youtube/answer/14328491)). Cloning *someone else's* voice is a disclosure case and is forbidden in TubeForge (NG-4).
- **OpenVoice V2** (MyShell): "Starting from April 2024, both V2 and V1 are released under MIT License. Free for commercial use." It has a tone-colour converter that is independent of language. Native base languages: EN, ES, FR, ZH, JA, KO.
- **Chatterbox Multilingual V3** (Resemble AI): MIT licence. 0.5B parameters. Zero-shot cloning in 23 languages, **including EN, ES, FR, DE and Hindi, but not Urdu**. A built-in PerTh audio watermark. The repository is archived (no support or updates).
- H-LITE has 8 GB RAM and no GPU. Model fine-tuning (e.g. training a Piper voice) is not realistic on CPU.

## Options considered
1. **OpenVoice V2 tone-colour conversion applied to Kokoro/Piper output** (light, all 5 languages).
2. **Chatterbox Multilingual V3 zero-shot cloning** (better likeness, slower on CPU, no Urdu, archived).
3. Train a custom Piper voice on the owner's recordings (needs a GPU; deferred to H1+).
4. Paid cloud cloning (e.g. ElevenLabs) — Tier P, disabled.

## Decision
Voice options in the Voiceover Studio, in order of preference:

| Rank | Option | Engine | Languages | H-LITE speed |
|---|---|---|---|---|
| 1 | **Owner records narration** | Browser recorder, noise reduction, per-scene retakes | All | Real time |
| 2 | **Owner voice clone, "converter" mode** (default clone engine) | Kokoro/Piper TTS → **OpenVoice V2 tone-colour converter** with the owner's voice profile | EN, ES, FR, DE, UR | Moderate |
| 3 | **Owner voice clone, "zero-shot" mode** (optional) | **Chatterbox Multilingual V3** | EN, ES, FR, DE (no UR) | Slow (batch / overnight) |
| 4 | Stock TTS voice | Kokoro / Piper (licence-gated) | Per voice | Fast |
| — | Paid cloud cloning | Adapter only, Tier P, disabled | — | — |

**Anti-misuse and consent controls (mandatory):**
- **Owner only.** A voice profile can only be built from audio **recorded live inside TubeForge**. File upload of reference audio is not allowed, which blocks cloning third parties from downloaded audio.
- **Consent recording.** The owner reads a consent statement that includes a random one-time code shown on screen. The system checks the code with STT and checks that the consent audio and the training samples are the same speaker (speaker-embedding similarity above a threshold). The consent record (text, code, audio hash, timestamp) is stored.
- **Storage.** Voice profiles (embeddings and samples) are biometric-like data. They are encrypted at rest (ADR-0012), never exported, never sent to cloud providers, and deletable with one click (which also deletes derived audio caches).
- **Labelling.** Every generated clip is tagged `voice_source = owner_clone` in its rights record. Chatterbox output also carries its built-in watermark.
- **Disclosure.** Using the owner's *own* cloned voice does **not** by itself set `containsSyntheticMedia = true` (per YouTube's guidance). The AI-disclosure assessment records this reason with the help-page link. Other realistic synthetic elements are still assessed separately.
- **Originality scoring** (F3): owner-recorded voice > owner clone > stock TTS. A clone does not replace the need for the owner's own insights and value-add.

## Free-tier status
All local and free. ✔ The paid cloud cloning adapter is disabled (Tier P).

## Licences
OpenVoice V1/V2: MIT (verified in the README, 2026-11-08). Chatterbox: MIT (code verified in LICENSE). **Model-weight licences on Hugging Face are re-checked in the Phase 8 spike** before enabling. Kokoro: Apache-2.0. Piper voices: per voice.

## Consequences
- Adds an encrypted `voice_profiles` table and a `voice_consents` table (Step 0.5 DB schema).
- Clone quality on CPU must be measured in Phase 8. If OpenVoice quality is poor in a language, that language falls back to owner recording or stock TTS.
- Chatterbox is archived, so it is pinned by hash and treated as frozen. If it breaks, the converter mode still works.

## Amendment (2026-12-26, owner report: "no mechanism for cloned voice … not hearing what I record")
The owner recorded samples and consent, but the profile stayed "Checking…" (the clone tools were never installed, and the check failed without telling anyone), so "My cloned voice" never became selectable. Decided, with the controls above unchanged (owner only, live recordings only, consent code + same speaker, encrypted, one-click delete):
- **Listen to your own recordings.** The owner can play their samples, the latest consent and the clone sample: decrypted on request for the owner's session only, `Cache-Control: no-store`, every play audited. Still no download link in the asset library, no rights record, never rendered, never exported. This replaces "never served back".
- **Remove one sample** while still recording samples.
- **Never stuck at "Checking…".** No consent recording without the clone tools (the owner is shown `tubeforge.ps1 install-voice-clone`); a check that cannot run returns the profile to consent with the reason; the owner can go back or delete it from VERIFYING.
- **Hear my cloned voice** before use (`voice.clone_preview`), kept encrypted on the profile and deleted with it.
- **Apply in one step** to whole channels from My voice, or to **one video** (`video_projects.voice`) in the Voiceover Studio. Whose voice it is and the consent are unchanged; each use is audited.
Free-tier check: local only, no new dependency ✔.

## References
- `docs/FREE_TIER_PROVIDER_MATRIX.md` §3.3a · `docs/PRODUCT_REQUIREMENTS.md` US-5.3

**Amendment (2026-12-26, consent check fix):** the local consent check (faster-whisper tiny) gets the recording as a 16 kHz mono array read with soundfile, not a file path, so PyAV is never used for it. PyAV 14 removed an argument faster-whisper 1.1 passes, which stopped the check on the owner's PC. `av>=11,<14` is pinned in the clone packages as a second guard. Nothing else changes; still local, offline and free.
The converter is built through OpenVoice's base class with no watermark model (the pinned commit's `enable_watermark=False` reaches a base class that rejects it), and `torch.jit.script` is made a no-op when torch no longer has it.

**Amendment (2026-12-26, consent remarks and retry):** the owner asked for a fixed, reusable consent code. Kept one-time: a fixed code would let an old or someone else's recording of the sentence be replayed, which is what the live code prevents. Instead the code is shown large while recording, the result shows the code shown against the digits heard and the voice match against the threshold, and a consent that was not accepted can be recorded again with a new code without losing the samples (REJECTED → CONSENT_PENDING).

**Amendment (2026-12-26, a voice change reaches videos already narrated):** the owner applied the clone to two channels after a video's narration was made, and the video kept the old TubeForge voice: narration takes are never replaced by themselves, and past Voice-over there was no way back. Now:
- `stale_takes` counts the scenes TubeForge narrated in another voice than the one chosen now (the video's own choice, else the channel's). The owner's own recordings never count.
- Changing the voice narrates videos at Voice-over again by itself: applying the clone to channels, saving a channel's voice, or setting this video's voice.
- A video past it (preview to review) gets **Narrate again in my voice**: the new edge ROUGH_CUT_REVIEW → VOICEOVER (`redo_voice`, OWNER) plus a narration job with `redo`. The owner listens, presses Use this narration, and a new cut and preview follow.
- It is not automatic there, because going back drops edits made to the cut. Apply names those videos.
