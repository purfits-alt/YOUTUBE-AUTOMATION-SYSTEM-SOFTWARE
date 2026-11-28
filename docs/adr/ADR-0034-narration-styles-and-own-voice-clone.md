# ADR-0034: Narration styles, and the owner's own voice clone as built

**Status:** Accepted (owner decision 2026-11-28, Phase 8 step D) · **Date:** 2026-11-28 · **Deciders:** Owner, TubeForge

## Context
- **Owner request:** "a voice cloning / record voices section, set into narrations… (BBC, wildlife documentary etc.)". Clarified the same day: *"that narration style, applied to my own voice and the free voices also (optional)"*.
- ADR-0019 allows cloning **only the owner's own voice**, from live recordings with a spoken consent code and a same-speaker check. Imitating any real narrator (a BBC presenter, for example) is not allowed and is not offered.
- **Licence re-check (2026-11-28):**
  - OpenVoice V2 weights on Hugging Face (`myshell-ai/OpenVoiceV2`): MIT.
  - faster-whisper tiny (`Systran/faster-whisper-tiny`): MIT.
  - The OpenVoice package pins very old dependencies (numpy 1.22, gradio 3), which cannot be installed on Python 3.12.

## Decision
1. **Narration styles** (registry `styles`): Natural, **Nature documentary** (speed 0.88, 0.7 s pauses, calm and warm), Explainer, Storytelling, Calm news.
   - Each is a channel option (`voice_configurations.style`, NULL = natural).
   - For TubeForge's voices and the clone, code speaks sentence by sentence at the style's pace and joins the sentences with its pauses.
   - For the owner's own recordings, the style shows a reading tip.
2. **Own voice profile** (Voiceover Studio › My voice, permission `voice.profile`):
   - **Samples:** each recording needs a single-use 10-minute token (`recording_tokens`, sha256 only) from the live recorder. There is no file input. Samples are sealed with SecretBox (bound to the profile) and stored without a rights record (`retention_class SENSITIVE`; `usable()` refuses them), so they are never served or rendered.
   - **Consent:** at least 3 minutes of samples, then a consent sentence with a random 8-digit code. The job `voice.verify` checks the code with local faster-whisper tiny and the speaker with the OpenVoice tone-colour embedding (cosine ≥ `voice_similarity_threshold`, default 0.75).
   - **Result:** an append-only `voice_consents` row, then READY (with the embedding sealed on the profile) or REJECTED (security event).
   - **Delete:** wipes the samples, the consent audio, the embedding and every clone take; the consent record stays.
3. **Clone narration:** source `OWNER_CLONE` with a READY profile and a base TubeForge voice.
   - The base voice speaks (in the style); the OpenVoice V2 converter gives it the owner's tone colour, locally.
   - Takes are labelled `voice_source = owner_clone` with the profile id, and the asset origin is `VOICE_CLONE`.
   - The narration guard `voice_consent_valid` checks the profile is READY.
4. **Install:** `fetch-voices --clone` (setup asks; about 1.5 GB).
   - Packages: torch (CPU), librosa, soundfile, faster-whisper and small text packages, installed in the separate TTS environment, plus OpenVoice from a **pinned commit archive installed without its old dependency pins**.
   - Files: the converter checkpoint and Whisper tiny, each sha256-pinned.
   - Everything runs as separate programs (`clone_runner.py`), offline.

## Consequences
- **Not run in the dev container:** its network blocks the PyTorch host and Hugging Face's file CDN. Clone quality and the similarity threshold must be checked on the owner's PC; the threshold is a setting. The flow is tested end to end with stand-ins.
- Using the owner's own cloned voice does not by itself require the synthetic-media disclosure (ADR-0019); the AI-disclosure assessment (Phase 11) records this.
- Free-tier check: no paid dependency ✔ (all MIT/Apache, local).
