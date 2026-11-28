# ADR-0033: TTS runs in its own environment as separate programs; the owner confirms the narration

**Status:** Accepted (Phase 8 step C) · **Date:** 2026-11-28 · **Deciders:** Owner ("go ahead with step C"), TubeForge

## Context
- ADR-0008 chose the owner's own voice first, then Kokoro (EN/ES/FR) and Piper (DE thorsten; UR after the owner's listening check), each voice with a licence entry and NC voices blocked on monetised channels.
- The engines bring GPL-3.0 code: the Piper engine (`piper-tts`, piper1-gpl) and eSpeak NG, which both Piper and Kokoro's phonemiser use. ADR-0008 already said the Piper engine runs as a separate process (no linking).
- Checked 2026-11-28: the two Urdu Piper voices (`ur_PK-fasih-medium`, `ur_PK-aegis_female-medium`) have MIT model cards, but their **training recordings do not state a licence** (Urdu_Audio-Realistic "used with the contributor's approval"; UAT).
- H-LITE: 8 GB RAM, no GPU. Measured in the dev container: Kokoro int8 speaks 3.5 s of audio in 1.9 s (model load included).

## Decision
1. **Own environment.** `tubeforge-admin fetch-voices` (run by setup; optional) creates `<data>/tools/tts/venv` with the pinned `kokoro-onnx==0.6.1` and `piper-tts==1.8.0`, and downloads the registry's model files to `<data>/models/tts`. Every file is checked by **size and sha256** and comes only from Hugging Face or GitHub. TubeForge's own environment never installs or imports these packages.
2. **Separate programs.** The worker runs `piper` or a tiny `kokoro_runner.py` with the TTS environment's own Python: argv list, text in a file, WAV out, 10-minute timeout. Tests replace the engine with a tone (`engines.use_engine`).
3. **Registry** (`workers/tubeforge_media/tts/voices.json`):
   - Kokoro: 12 EN, 2 ES, 1 FR, Apache-2.0, commercial OK.
   - Piper (owner request 2026-11-28, "all languages"): ES Davefx (CC0), Ald (Unlicense), Sharvard male and female (CC BY 3.0); FR Siwis (CC BY 4.0); DE Kerstin (CC0). For CC BY voices the registry holds a credit line that is copied into every take's rights record (`attribution_required`).
   - **Not added:** voices fine-tuned from the lessac base (dataset licence unresolved, ADR-0008), share-alike (CC BY-SA) and AGPL voices, many-speaker MLS models, and a voice whose dataset source is unclear.
   - Piper thorsten (DE): CC0 dataset, commercial OK.
   - Urdu Fasih and Aegis: `commercial_use: UNVERIFIED`, `listening_check: true`.
   - **Rules:** a voice whose commercial use is `NO` or `UNVERIFIED` is never used on a monetised channel. A voice that needs a listening check narrates only after the owner listens and accepts it. A voice must speak the channel's language.
4. **Narration flow.** Visuals ready → VOICEOVER → job `content.narration` speaks every scene without a take with the channel's voice. Each take is trimmed, peak-levelled to −1 dBFS (gain ≤ +20 dB) and stored with a rights record (`MODEL_OUTPUT` with the voice licence, or `OWNER_CREATED` for recordings). Then it is the **owner's turn**: listen, record any scene (browser recorder with the browser's noise suppression, uploaded as WAV, cleaned by the job `media.recording`), pick takes, and press **Use this narration** (`finish-narration`). The orchestrator then moves the project to ASSEMBLY through `narration_complete` and `voice_consent_valid`. `tts_licence_commercial` is true only if every TTS take may be used on this channel.
5. If no voice can narrate (e.g. Urdu before the check), the owner is told to record the narration; nothing is spoken.

## Consequences
- The download (≈ 700 MB for all languages; `--only` picks some) is optional: recording always works.
- The Urdu voices stay off monetised channels until their dataset licences are confirmed. Open question for the owner (BUILD_TRACKER): ask the voices' authors, or keep recording Urdu yourself.
- Free-tier check: no paid dependency ✔. Apache-2.0 (Kokoro), CC0 (thorsten), GPL-3.0 engines run as separate programs.
