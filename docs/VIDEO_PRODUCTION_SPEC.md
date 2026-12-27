# Video Production Specification

**Version:** 1.0 (approved at C5, 2026-11-08) · **Date:** 2026-11-08
**Agents:** A11–A18, A20 · **ADRs:** 0010 (visuals), 0011 (FFmpeg), 0019 (voice clone), 0020 (stock), 0021 (external editors)

## 1. Project contents (every video project)
| Item | Stored in |
|---|---|
| Research brief + sources + fact-check | `research_briefs`, `source_documents`, `fact_check_claims` |
| Script (versioned), hook | `script_versions` |
| Owner value-add record | `owner_value_add` |
| Storyboard, scenes, visual instructions | `storyboards`, `scenes` |
| Visual assets with rights | `media_assets` + `asset_rights` |
| Narration (owner, clone or TTS) | `narration_segments` |
| Music/SFX with rights | `media_assets` (AUDIO_MUSIC/SFX) + rights |
| Timeline JSON (versioned) | `timeline_versions` |
| Captions | `caption_tracks` |
| Final render + QC report | `render_jobs`, `media_assets` |
| ≥ 3 thumbnails | `thumbnails` |
| SEO package + disclosure | `seo_packages`, `disclosure_assessments` |
| Audit reports | `audit_reports` |
| External edit sessions (optional) | `external_edit_sessions` |

## 1a. Script & retention craft (owner requirement at C5)
| Element | Rule | Agent | Checked by |
|---|---|---|---|
| Packaging promise | Title idea + thumbnail text + one-sentence promise drafted with the idea; the contract for intro, thumbnail and title | A08 (draft), owner (approve) | A22 PROMISE_NOT_DELIVERED |
| Promise in intro | Addressed within the first 15 s (Shorts 3 s) and paid off in the body | A11 | Validator + A22 (on the final render transcript) |
| Opening hook | 10–15 s (≈ 25–40 words) long-form; 1–3 s Shorts; techniques: surprising fact, question, stakes, cold-open story, bold true claim, before/after, visual reveal | A11, A12 (hook scene with the strongest visual) | Validator |
| Mid-video re-hooks | At ≈ 25/50/75 % and every 60–120 s in videos > 8 min; open loop, pattern interrupt, twist, progress marker, mini-cliffhanger, preview | A11 (words), A12/A13 (visual pattern interrupt) | Validator |
| Curiosity & suspense | Only where honest and appropriate; every open loop closed | A11 | Validator + A22 OPEN_LOOP_UNCLOSED / FAKE_SUSPENSE |
| Story structure | Setup → tension → exploration → reveal → payoff → next step | A11 | Owner review |
| Human voice | Conversational, varied sentences, rhetorical questions, emotional beats, callbacks, no AI filler phrases, owner stories in `[[OWNER: …]]` slots | A11 + owner | Banned-phrase scan; owner rating |
| Retention data loop | After publish, A27 compares audience-retention dips (Analytics, own channel) to hook/re-hook positions and suggests improvements | A27 | Owner accepts |

## 1b. Craft validators and value-add score (implemented in Phase 7, `tubeforge/content/`)
**Craft validators** (`content/craft.py`) run on every script version, from the agent or the owner. Durations are measured from the words at the channel's speaking rate (default 150 wpm), never taken from the model.

| Code | Rule | Severity |
|---|---|---|
| HOOK_LENGTH | Long-form hook 10–15 s; Short hook ≤ 10 words (1–3 s) | ERROR |
| HOOK_GREETING | No greeting ("hi", "hello", "welcome") before the hook | ERROR |
| PROMISE_MISSING / PROMISE_LATE | Packaging promise addressed by 15 s (Shorts 3 s) | ERROR |
| REHOOK_MISSING | Long-form re-hooks in the 20–30 %, 45–55 % and 70–80 % bands | ERROR |
| REHOOK_SPARSE | Videos over 8 min: no gap over 120 s (+10 %) without a re-hook | WARNING |
| OPEN_LOOP_UNCLOSED | Every open loop closed in a later, existing section | ERROR |
| BANNED_PHRASE | AI filler and pressure phrases, plus the channel's recent script phrases | ERROR |
| FORBIDDEN_PROMISE | Forbidden-phrase rules (no promises of money, views or virality) | ERROR |
| DURATION / SHORT_TOO_LONG | Within ±10 % of the target; Shorts ≤ 180 s | ERROR |
| OWNER_SLOTS | ≥ 2 `[[OWNER: …]]` slots long-form, ≥ 1 Short | ERROR |
| FACT_REF_UNKNOWN | Every `fact_refs` id is a claim of the approved brief | ERROR |

An agent draft with ERROR findings gets one repair call. For owner edits the findings are shown in Script Studio.

**Owner value-add score (0–100)** (`content/value_add.py`): it measures what the owner adds that AI cannot.
- Points: own experience 25, own opinion 20, own data 20, own examples 15 (each text counts from 30 characters); own footage 12, own photos 8.
- Voice is scored in the originality score, not here.
- The SCRIPT_REVIEW → STORYBOARDING guard needs at least `min_value_add_fields` filled fields (default 0: optional, owner decision 2026-11-27, ADR-0032).
- Empty `[[OWNER: …]]` places are lifted out of the spoken text after every A11 draft and kept as optional suggestions; a script with a raw `[[OWNER: …]]` cannot be approved (`owner_slots_filled`). The owner can ask A11 for 3 suggestions per part (fill-in with `___` blanks, a question to viewers, a neutral line from the brief), never written as the owner's own experience.

## 2. Render profiles (defaults; per project in `render_profile`)

| Profile | Resolution | FPS | Video codec | Audio | Loudness target | Notes |
|---|---|---|---|---|---|---|
| LONG_1080 (default) | 1920×1080 | 30 | H.264 High, CRF 20, preset `faster` (H-LITE) | AAC-LC 48 kHz stereo 192 kbps | −14 LUFS integrated, true peak ≤ −1 dBTP, LRA ≤ 11 | Night render window |
| LONG_720 (fast) | 1280×720 | 30 | H.264 CRF 21 `veryfast` | same | same | For slow PCs |
| SHORT_1080 | 1080×1920 | 30 | H.264 CRF 20 `faster` | same | same | Duration ≤ 180 s (Y9). Captions burned in by default. |
| PROXY | ½ of the target resolution | 30 | H.264 CRF 28 `ultrafast` | AAC 96 kbps | not normalised | Preview only |

The −14 LUFS figure is a widely used target for online video. YouTube applies its own normalisation, so the value is configurable (`render_profile.loudness_lufs`) and is not presented as a YouTube requirement.

## 3. Timeline JSON (`packages/shared/schemas/timeline.json`, schema version 1)
```json
{
  "schema_version": "1",
  "canvas": {"width": 1920, "height": 1080, "fps": 30, "background": "#000000"},
  "duration_s": 612.4,
  "tracks": [
    {"id": "video", "type": "video", "clips": [
      {"id": "c1", "asset_id": "…", "in_s": 0, "out_s": 6.5, "start_s": 0,
       "effects": [{"type": "ken_burns", "from": {"x":0,"y":0,"zoom":1.0}, "to": {"x":0.1,"y":0.05,"zoom":1.15}}],
       "transition_in": {"type": "fade", "duration_s": 0.4}}]},
    {"id": "overlay", "type": "graphics", "clips": [
      {"id": "t1", "template_id": "kinetic_title_v2", "params": {"text": "…", "font": "Inter", "color": "#FDE68A"}, "start_s": 0.5, "duration_s": 3}]},
    {"id": "narration", "type": "audio", "clips": [{"id": "n1", "asset_id": "…", "start_s": 0.3, "gain_db": 0}]},
    {"id": "music", "type": "audio", "clips": [{"id": "m1", "asset_id": "…", "start_s": 0, "gain_db": -18, "duck_under": "narration", "duck_db": -10}]},
    {"id": "captions", "type": "captions", "caption_track_id": "…", "burn_in": false}
  ]
}
```
Validation: every `asset_id` exists **and has a rights record allowed for the channel**, clip times are within asset durations, no overlaps on single-lane tracks, and the total duration fits the format.

**Built in Phase 9 step A** (`tubeforge/content/timeline.py`; schema generated by `tools/gen_timeline_schema.py`):
- The lanes are fixed and in order: `video`, `overlay`, `narration`, `music`, `captions`. A top-level `format` (LONG/SHORT) and a `meta` block (who made the version and why; not part of `content_sha256`) are added to the example above.
- Clips carry `scene_id`. Video clips also have `duration_s` (time on the timeline), `still` (a picture) and `fill: loop` (a clip shorter than its scene loops). Audio clips have `fade_in_s`/`fade_out_s`. Transitions are `cut`, `fade`, `dissolve`, `wipeleft` and `slideleft` (≤ 1 s, into the scene; A16 uses a 0.6 s dissolve between scenes and a 0.5 s fade through black at a pattern interrupt, cuts on Shorts — ADR-0043), and Ken Burns effects have a `motion` preset and a `gentle` flag for text pictures; every move is eased (starts and ends softly).
- **Layout is computed:** scene k starts where scene k−1 ends minus k's transition; its narration starts 0.3 s after the transition; a scene lasts at least transition + 0.3 s + narration + 0.1 s; music runs for the whole video. Checks add `GAP`, `NARRATION_CUT`, `ASPECT` and `RIGHTS_NOT_COMMERCIAL` to the rules above.
- Edit operations (owner and A17): `set_pause_after`, `set_duration`, `set_source_in`, `remove_scene`, `move_scene`, `set_transition`, `set_motion`, `set_gain`, `set_music`, `set_overlay_text`, `set_captions` (draw the captions on the picture or not).
- **Shots (gap G7, ADR-0041):** a video clip may carry `shots`: `[{asset_id, at_s, still, in_s, effects}]`, each starting `at_s` seconds after the clip's start, in order. The scene shows its own picture first, then each shot in turn, joined by a 0.5 s dissolve (ADR-0043; 0.35 s before). A16 aims for a picture about every 5 s (long videos, 3–7.5 s) or 2.2 s (Shorts), moving each change to a sentence start within 1.5 s (0.6 s). Extra pictures come from free stock searched with that part of the narration (one use per video, clips and photos alternate); without stock, a photo gets new framings of itself. Text and chart scenes stay one shot. Shots follow trims (one under 0.5 s is dropped) and the same rights rules as the clip.
- **Captions on the picture:** `captions.burn_in` is true by default (false for right-to-left languages). The renderer draws the timed captions bottom-centre (higher on Shorts) in white with a soft shadow, each word lit in the brand accent (gold when the accent is too dark) while it is spoken, and an emoji at key moments only (a clear word match, at most one every 15 s, popping in; Noto Emoji, OFL, bundled) — ADR-0043. Lower thirds move to the top while captions are on. Owner: *Show captions on the video* in the Video Studio. *More pictures for long scenes* (`POST /projects/{id}/timeline/shots`) adds shots and captions to an existing cut.

## 4. Pipeline stages

| Stage | Agent | What happens | Output |
|---|---|---|---|
| Script | A11 (+A10) | Draft with owner slots, fact refs, anti-template phrase list | script_versions |
| Owner value-add | Owner | Fill opinion, experience, data, examples. Choose voice source. | owner_value_add (score) |
| Storyboard | A12 | Scenes with verbatim narration and durations | scenes |
| Visual plan | A13 | Treatment per scene (template, chart, kinetic text, owner media, stock suggestion) | visual plan |
| Visual assets | A14 + owner | Procedural renders; owner uploads; stock imports (owner-selected) | media_assets + rights |
| Voiceover | A15 | Owner recording → noise reduction (RNNoise/ffmpeg `afftdn`) + loudness. Clone: Kokoro/Piper → OpenVoice converter, or Chatterbox zero-shot. TTS: licensed voice. | narration_segments |
| Assembly | A16 | Timeline JSON + proxy render | timeline_versions, PROXY render |
| Rough-cut review | Owner | Approve, request changes, or **Edit with… (optional external editor)** | approval |
| Final render | A16 (renderer) | Segmented render (one segment per scene), concat, loudnorm 2-pass, QC | FINAL render |
| Captions | A20 | Script-aligned SRT/VTT; Shorts burn-in | caption_tracks |
| Packaging | A18, A19 | Thumbnails, SEO, disclosure | thumbnails, seo_packages |

**Built in Phase 9 step B** (`workers/tubeforge_media/render/`, jobs in `tubeforge_agents/rendering.py`, ADR-0038):
- **One FFmpeg command per scene.** Segment *k* runs from scene *k*'s start to scene *k+1*'s start on the frame grid (`round(t × fps)`), so picture and sound never drift. It holds scene *k*'s transition in (`xfade` from the end of scene *k−1*: `fade` → fade through black, `dissolve` → crossfade, `wipeleft`, `slideleft`), the scene itself and its on-screen text. A finished segment is kept with a marker of exactly what it contains: after a crash, a retry or Emergency Stop the next run resumes at the first missing scene, and an edit re-renders only the scenes it changed.
- **Pictures** are cropped to the canvas shape once with Pillow (twice the size when they move, so a slow zoom stays sharp). Ken Burns is `zoompan` with the timeline's start and end framing. **Video clips** are scaled to cover the canvas and looped (`-stream_loop`) when shorter than their scene.
- **On-screen text** is a transparent full-frame PNG in the channel's colours (a lower-third band), faded in and out (0.25 s). Layout rule added: the text ends 0.2 s before the next scene starts to come in.
- **Sound** is mixed in one pass: each narration clip at its place (`adelay`), the music and every ambience layer (Phase 15S) looped, faded in (1 s) and out (2 s), and ducked by `duck_db` exactly while someone speaks (0.3 s ramps; a `volume` expression, not a compressor). A **final** is normalised in two passes (`loudnorm`, measured then applied linearly) to the profile's target (−14 LUFS, −1 dBTP, LRA 11) and encoded AAC 48 kHz; a proxy is not normalised.
- **Mux:** segments joined with the concat demuxer (`-c copy`) plus the sound, `+faststart`. FFmpeg always runs from an argument list (never a shell) and reads filter graphs from files, so the install path with spaces and long videos are safe.
- **Proxy:** half the size (LONG_1080 → 960×540), CRF 28 `ultrafast`. It is queued after every assembly and edit; when it is ready the project goes to the rough-cut review. A final is rendered after the owner approves exactly that cut.
- **Rights:** each input is checked again right before rendering (rights record, not deleted or quarantined, commercial-OK on a monetised channel). The video gets a `SYSTEM_GENERATED` rights record that is commercial-OK only if every input is, with the timeline SHA-256, the input ids and any credits in its lineage.
- **Waiting:** free RAM below the preset's need (proxy 600 MB, final 900 MB at 720p or 1.2 GB at 1080p; measured 2026-12-27: a 1080p final's FFmpeg peaks at about 1.1 GB) → check again every 5 min, for at most 20 min, then render anyway (Windows pages; slower, never stuck; owner PC 2026-12-27: a final rendered with 877 MB free); a long-form final outside the night window → wait for it (or **Start now**). See WORKFLOW_STATE_MACHINE §4.
- **Check after a render:** a proxy gets the technical check (one video and one audio stream, the right size, length within 0.1 s). A final gets the full quality check by A23 (§8).

## 5. Visual styles available on H-LITE (procedural template registry v1)
`kinetic_title`, `lower_third`, `bullet_reveal`, `quote_card`, `bar_chart`, `line_chart`, `pie_chart`, `number_counter`, `map_highlight` (public-domain base maps only), `timeline_steps`, `split_compare`, `ken_burns_photo`, `screen_recording_frame`, `owner_cam_frame`, `progress_bar`, `subscribe_reminder_soft` (no fake buttons).
Rules: any one template ≤ 40 % of a video's scenes, and the template sequence must differ from the last 5 videos (A13 check). The goal is variety, to avoid the "template look" (F3).

**Built in Phase 8 step B** (`workers/tubeforge_media/templates.py`):
- Each template has a strict parameter model. The 12 drawn by TubeForge use Pillow, the channel's brand palette (from its blueprint; a default palette otherwise) and Source Sans Pro (OFL-1.1). The other 4 (`ken_burns_photo`, `screen_recording_frame`, `owner_cam_frame`, `map_highlight`) need the owner's own media or a public-domain map and arrive with uploads in step D.
- One **keyframe** per scene: 1920×1080 (long-form) or 1080×1920 (Short), text always ≥ 4.5:1 contrast and inside the picture. Motion (zooms, reveals, counters) is added by the renderer in Phase 9 from the same template id and parameters.
- Every keyframe is stored as a PROCEDURAL asset with a SYSTEM_GENERATED rights record, so `scenes_have_rights_cleared_visuals` passes and nothing without rights can enter a render.
- Charts and big numbers show only numbers found in the cited, supported research claims (checked in code); otherwise the scene gets a text template.
- **Phase 8 step D3:** the 4 media templates draw from the owner's own or licensed photo, or from a frame 1 s into a clip (taken with ffmpeg; without ffmpeg a branded "your clip" card), using `tubeforge_media.scene_media`. The keyframe inherits the file's rights. Editorial-only or non-commercial files never pass `scenes_have_rights_cleared_visuals` on a monetised channel.

## 6. Voice options (ADR-0019)

| Option | When | Quality / speed on H-LITE |
|---|---|---|
| Owner recording | Always available (recommended) | Best originality. Real time. |
| Owner clone, converter | Owner profile READY; any of the 5 languages | Moderate; ≈ 1–3× real time (measure in Phase 8) |
| Owner clone, zero-shot | READY profile; EN/ES/FR/DE | Slow; batch at night |
| TTS (Kokoro EN/ES/FR, Piper DE/UR) | Commercial-OK voices only for monetised channels | Fast |

**Built in Phase 8 step C (ADR-0033):** owner recording (browser recorder, cleaned: trimmed, peak −1 dBFS, gain ≤ +20 dB) and TTS with the registry voices: Kokoro int8 for EN (12 voices), ES (2) and FR (1), and Piper for ES (Davefx, Ald, Sharvard male and female), FR (Siwis), DE (Thorsten, Kerstin) and UR (Fasih and Aegis, after the owner's listening check; not on monetised channels while their dataset licences are unconfirmed). The engines run as separate programs in their own environment. The clone options arrive in step D.

Recording guidance shown in the Voiceover Studio: a quiet room, 15–20 cm from the mic, record each scene separately, −12 dBFS peaks, and a 3-s room-tone capture for noise reduction.

## 7. Music & SFX
Sources:
- the owner's own music;
- the **YouTube Audio Library** (the owner downloads tracks manually in Studio and records the licence, including attribution if required);
- CC0 sources;
- procedurally generated beds;
- stock imports with a licence.

**Built in Phase 8 step D:** the music library in the Voiceover Studio. It holds TubeForge-made beds (original synthesis per mood: Calm documentary, Inspiring, Upbeat, Suspense, Neutral; about −18 dBFS average with fades; `tubeforge_media.music`), your own music, YouTube Audio Library imports with their licence and credit text, and CC0 tracks with their source page. Each video picks one track (`video_projects.music`), and Phase 9 mixes it under the narration.

**Phase 15S step S1 (2026-12-27): more moods.** There are now 17 moods: the 5 above plus Fear / horror, Happy, Sad, Epic, Mystery, Action, Romantic, Relaxing / meditation, Playful, Luxury, Tech and Motivational. Each comes in 3 variations (`POST /music/beds {mood, seconds, variation}`):
1. as written;
2. two semitones higher, 8% faster, with a plucked arpeggio;
3. three semitones lower, 8% slower, no pulse, more drone.

Some moods add a plucked arpeggio or soft bells. All are still made by synthesis only (no samples or models: SYSTEM_GENERATED, commercial use OK). The track's lineage records `variation`.

**Phase 15S step S2 (2026-12-27): nature and ambience sounds** (`tubeforge_media.ambience`). Each sound is a separate `AUDIO_SFX` item, and there are 15 of them:
- forest; jungle;
- birds: morning songbirds, chirping sparrows, owl at night;
- crickets; insects (cicadas);
- wind in the trees; waterfall; river or stream; rain; thunderstorm; ocean waves; campfire;
- night (crickets, an owl, soft wind).

How they are made and stored:
- **Synthesis only:** shaped noise, chirps and pulses, with no samples or recordings, so the rights are SYSTEM_GENERATED and commercial use is OK.
- **Level:** about −24 dBFS, quieter than music.
- **Loops without a seam:** the noise is shaped over the whole length in the frequency domain, events wrap round the end, and steady pulses are rounded to whole cycles.
- **Real recordings** (animal calls and the like) come only from the owner's imports, with their licence: their own recording, a YouTube Audio Library sound effect with its credit, or CC0 with its page.
- **Separate from music:** sounds and music are listed separately.

**Phase 15S step S3 (2026-12-27): layers.** A video has one music bed plus up to 8 ambience layers (`video_projects.ambience`, `PUT /projects/{id}/ambience`). Each layer is `{asset_id, volume_db −30…0 (default −6), scene_ids}`: with `scene_ids` null it plays under the whole video, otherwise only under those scenes.
- **On the timeline:** the layers sit on the music lane as clips with `layer: "ambience"`. A whole-video layer loops to the end, like the bed. A scene's layer is placed on that scene by `relayout`, with a fade in and out of up to 1 s, and it follows the scene when scenes are trimmed, moved or removed.
- **In the mix:** every layer is ducked under the narration exactly like the music, and the renderer mixes every music-lane clip (`audio_argv`).
- **Rights:** an ambience clip must be an `AUDIO_SFX` file with a rights record (commercial-OK on a monetised channel), and it is an input of the render's lineage.
- **Changing sounds on an existing cut:** a change to the music or the layers after the cut exists makes a new cut version and a new preview (`assembly.apply_sounds`), and a cut under review goes back to assembly. This does not go through the edit operations, so A17 can never choose sounds.

**Phase 15S step S4 (2026-12-27): automatic choice** (`tubeforge_agents.sound_style`, local rules, no AI).
- **The channel's sound style** (`channels.sound_style`, `GET/PUT /channels/{id}/sound-style`) is `{mood, ambience: up to 3 sounds under every video, scene_sounds}`.
  - TubeForge suggests one from the blueprint. Keyword rules look at the niche first, then the tone, then the pillars, the description and the channel's name. For example, a horror channel gets Fear / horror, a meditation channel gets Relaxing plus rain, and an ocean-wildlife channel gets Calm documentary plus ocean waves.
  - Nothing is automatic until the owner saves a style.
- **At assembly,** for a channel with a style:
  - a video with no music gets a TubeForge bed of the mood (reused from the library, or made);
  - a video with no layers gets the style's sounds under the whole video, plus (with `scene_sounds`) one sound per scene from its words (narration, picture description, on-screen text), with scenes that share a sound joined into one layer;
  - everything is marked `auto` and shown as "chosen automatically";
  - the owner's own choice is never replaced.
- Any later AI step for this goes only through the AI Provider Gateway.

**Phase 15S step S5 (2026-12-27): the sound studio** (Voiceover Studio › **Sound studio for this video**):
- every layer with a player (on loop), where it plays (Whole video or Scenes n, m) and a volume slider (−30…0 dB), plus Remove;
- **Add a sound** from the ambience library, for the whole video or for ticked scenes;
- **Suggested from the words of each scene**: one click adds that sound for that scene, and if it is not in the library yet TubeForge makes it;
- **Save the sounds**: on an edited video this makes a new cut version, and the new preview is the way to hear the mix.

Beside it, **How this channel sounds**: the suggested style, the music mood, up to 3 nature sounds, sounds per scene on or off, Use the suggestion, Save, and Turn off automatic sounds.

**Not allowed by default:** CapCut library music, Canva Popular Music (ADR-0021), and any track without a rights record. Music ducks under narration by 10 dB.

## 8. Quality control (A23, after every FINAL render and on re-imported external edits)

| Check | Tool | Threshold |
|---|---|---|
| Container, streams | ffprobe | 1 video + 1 audio stream; codec as profile |
| Duration | ffprobe | Matches timeline ±0.1 s (external edit: within the declared format limits) |
| Resolution / FPS | ffprobe | As profile |
| Loudness | `ebur128` | Integrated within target ±1 LU; true peak ≤ −1 dBTP |
| Black frames | `blackdetect=d=2:pix_th=0.10` | No unplanned run > 2 s |
| Frozen frames | `freezedetect=n=-60dB:d=3` | No unplanned run > 3 s (excluding intended stills) |
| Silence | `silencedetect=n=-50dB:d=3` | No gap > 3 s outside intended pauses |
| A/V sync | narration start offsets vs timeline | ≤ 80 ms drift |
| Captions | cue times vs narration alignment | ≤ 200 ms |
| Shorts | aspect 9:16 or 1:1, ≤ 180 s | hard |
| Watermark (external edits) | template match on known free-plan watermarks (best effort) | warning |

**Built in Phase 9 step C** (measurements `workers/tubeforge_media/render/qc.py`, rules `workers/tubeforge_auditors/a23_quality.py`, ADR-0039):
- **One ffprobe call and one FFmpeg pass** per final: `blackdetect`, `freezedetect` and `silencedetect` with the settings above, and `ebur128=peak=true` for integrated loudness and true peak.
- **Intended stills** are pictures shown without motion (Ken Burns `none`), so a frozen run inside one is fine. **Intended pauses** are stretches with no narration and no music clip. Only the part of a run outside them counts.
- **Thresholds as built:**
  - duration ±0.1 s;
  - 1 video + 1 audio stream, H.264 + AAC;
  - the profile's size and fps;
  - loudness within ±1 LU of the target;
  - true peak ≤ −1 dBTP + 0.5 dB, because AAC encoding can overshoot the limiter slightly;
  - black run ≤ 2 s;
  - unplanned frozen run ≤ 3 s;
  - unplanned silence ≤ 3 s;
  - A/V drift ≤ 80 ms, measured as the gap between where the sound and the picture start and end;
  - Shorts ≤ 180 s and 9:16 or 1:1.
- **A/V sync per narration onset and caption sync** are measured once captions and word alignment exist (A20, Phase 10). Until then the report carries an INFO finding `CAPTIONS_NOT_CHECKED`.
- **Caption sync (Phase 10 step C, as built):** captions are made after the final passes its quality check, so A23 still reports `CAPTIONS_NOT_CHECKED`; A20's own sync check measures them instead (`tubeforge/content/captions.py`): FFmpeg `silencedetect` (−35 dB, pauses ≥ 0.25 s) finds where each narration clip speaks; the first caption of each clip must start within 200 ms of the speech onset, and no caption may be shown in silence only. Without FFmpeg the captions follow the clip length and the check says *not measured*. Word-level alignment (an ASR model) is not used: the free local options would add a large download, and timing by the voice's own pauses meets the 200 ms rule at each clip.
- **The watermark check** applies only to external edits (Phase 10+).
- **Automatic fix:** when only loudness, true peak or A/V drift is wrong, the final is rendered again with `fix`. The finished scenes are reused, the encoded sound is measured and normalised a second time, and sound and picture are joined again. This happens at most twice per cut. Anything else fails the project, and the owner is told what was found.

## 9. Shorts specifics
- From an idea (SHORT format) or **cut from the owner's own long-form** (parent_project_id). Never from third-party videos.
- Hook within the first 2 s, burned-in captions, safe areas (top 10 %, bottom 20 % kept clear of key text).
- The repetition guard compares against the channel's last 20 Shorts (script similarity + template sequence).

## 10. External editors (optional, ADR-0021)
Hand-off folder → owner edits in any enabled app → re-import with a declaration → same QC, rights, policy and thumbnail gates → new approval. The built-in cut is always kept.

As built (Phase 9 step E): see ADR-0021 "As built". The hand-off folder holds the video (the final from packaging, or the 540p preview from the cut review), each scene's picture or clip, the narration, the music and a `README.txt` with the export settings of §5 (size, fps, H.264/AAC, −14 LUFS, Shorts ≤ 180 s and upright). The returned file is checked with §8 in external mode: a changed length is INFO `LENGTH_CHANGED`, no automatic re-render, and `WATERMARK_LIKELY` for a free plan known to watermark.

## 11. Performance expectations on H-LITE (measured in Phase 9 and Phase 15 step E)
| Job | Estimate (unverified) |
|---|---|
| 10-min long-form FINAL 1080p30 render | 30–90 min (CPU-dependent) — night window |
| Proxy (540p) | 5–15 min |
| TTS 10 min narration (Kokoro) | 5–15 min |
| Voice-clone converter 10 min | 15–40 min |
| Captions alignment 10 min | 5–10 min |
These numbers are placeholders until benchmarks run on the owner's PC. The UI shows measured ETAs.

**How to measure (Phase 9 step F):** `tubeforge.ps1 benchmark` (or `tubeforge-admin benchmark`) builds a 2-minute sample cut offline (photo-like pictures with Ken Burns, a video clip every fourth scene, transitions, on-screen text, narration, ducked music), renders it with the real renderer as a preview and a final, runs the quality-check measurements, and speaks a paragraph with the first installed voice. Times are scaled to a 10-minute video and saved in `<data>\benchmarks\benchmark-<date>.json`. Nothing goes to the database or the internet.

**First measurement (build machine, Linux, 4 CPU threads, FFmpeg 6, 2026-12-06), for a 10-minute long video:**

| Job | Measured | Speed |
|---|---|---|
| Preview 960×540 | about 6 min | 1.8× real time |
| Final 1920×1080 (x264 `faster`, CRF 20, 2-pass loudness) | about 22 min | 0.46× real time |
| Quality check (A23 measurements) | about 1 min | 9.9× real time |
| TTS, voice clone, captions | not measured there (no voices installed) | – |

**Second measurement (GitHub's Windows Server machine, AMD EPYC, 4 CPU threads, the pinned FFmpeg 7.1.1, `tubeforge.ps1 benchmark` in the CI clean-install job, 2026-12-27; Phase 15 step E)**, for a 10-minute long video:

| Job | Measured | Speed |
|---|---|---|
| Preview 960×540 | about 5 min | 1.96× real time |
| Final 1920×1080 | about 23 min | 0.43× real time |
| Quality check | about 1 min | 9.1× real time |
| Narration (Kokoro, Bella, US English) | about 8 min | 1.23× real time |

The heavy worker runs at below-normal Windows priority (Phase 15 step E), so the PC stays usable while a render runs; renders use every CPU thread (`-threads 0`). An 8 GB home PC with a slower CPU can take 1.5–2× longer; the job summary of every CI clean install repeats this table, so a slowdown shows.

**Owner's PC (H-LITE, 8 GB, 4 CPU threads, 877 MB free while TubeForge and other programs ran), `tubeforge.ps1 benchmark` 2026-12-27**, for a 10-minute long video:

| Job | Measured | Speed |
|---|---|---|
| Preview 960×540 | about 12 min | 0.85× real time |
| Final 1920×1080 | about 60 min | 0.17× real time |
| Quality check | about 6 min | 1.69× real time |
| Narration (Kokoro, Bella) | about 23 min | 0.43× real time |

About 3× slower than GitHub's machine: low free memory (Windows moves data to disk) and a slower CPU. A long final therefore belongs in the night window (01:00–07:00, the default). Closing Edge tabs and other programs before a daytime render helps.

## 12. Acceptance tests (Phases 8–9)
- The same timeline rendered twice gives the same duration, streams and resolution (determinism).
- A timeline containing an asset without rights → save is refused (`RIGHTS_MISSING`).
- Loudness of a fixture render lands within ±1 LU of target.
- Defect fixtures (black, freeze, silence, wrong aspect) are each detected.
- A Short > 180 s → QC hard fail.
- A narration with source OWNER_CLONE fails without a READY consent record.
