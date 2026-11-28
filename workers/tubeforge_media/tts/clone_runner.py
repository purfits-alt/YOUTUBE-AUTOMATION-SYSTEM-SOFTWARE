"""Own-voice clone runner: executed by the TTS environment's own Python, never imported by TubeForge.

Usage: ``python clone_runner.py '<json job>'`` with ``cmd`` one of:

- ``embed``: ``{converter, wavs: [...]}`` → prints ``{"embedding": [...], "shape": [...]}`` (the
  OpenVoice V2 tone-colour embedding of the owner's samples).
- ``convert``: ``{converter, src, embedding, shape, out}`` → writes ``out``: the TTS take ``src``
  spoken with the owner's tone colour.
- ``stt``: ``{model_dir, wav, language}`` → prints ``{"text": "..."}`` (faster-whisper tiny, local).

Everything runs on the CPU and offline; the OpenVoice watermark model is not loaded.
"""

import json
import sys
from pathlib import Path


def _converter(path: str):  # type: ignore[no-untyped-def]
    from openvoice.api import ToneColorConverter  # type: ignore[import-not-found]

    converter = ToneColorConverter(str(Path(path) / "config.json"), device="cpu", enable_watermark=False)
    converter.load_ckpt(str(Path(path) / "checkpoint.pth"))
    return converter


def main() -> int:
    job = json.loads(sys.argv[1])
    cmd = job["cmd"]
    if cmd == "stt":
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]

        model = WhisperModel(job["model_dir"], device="cpu", compute_type="int8")
        segments, _info = model.transcribe(job["wav"], language=job.get("language") or None, beam_size=1)
        print(json.dumps({"text": " ".join(s.text.strip() for s in segments)}))
        return 0
    import torch  # type: ignore[import-not-found]

    converter = _converter(job["converter"])
    if cmd == "embed":
        se = converter.extract_se(job["wavs"])
        print(json.dumps({"embedding": se.flatten().tolist(), "shape": list(se.shape)}))
        return 0
    if cmd == "convert":
        src_se = converter.extract_se([job["src"]])
        tgt_se = torch.tensor(job["embedding"], dtype=torch.float32).reshape(job["shape"])
        converter.convert(audio_src_path=job["src"], src_se=src_se, tgt_se=tgt_se, output_path=job["out"])
        return 0
    print(f"unknown command {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
