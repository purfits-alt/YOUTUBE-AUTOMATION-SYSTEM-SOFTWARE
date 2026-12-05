"""FFmpeg rendering (Phase 9 step B): timeline JSON v1 → proxy or final MP4.

- :mod:`.profiles`: the render presets (VIDEO_PRODUCTION_SPEC §2).
- :mod:`.compiler`: one FFmpeg command per scene segment, the audio mix and the final mux.
- :mod:`.loudness`: two-pass ``loudnorm`` to the target (−14 LUFS by default).
- :mod:`.tools`: finding FFmpeg, running it (argument lists, never a shell), RAM and the night window.
"""
