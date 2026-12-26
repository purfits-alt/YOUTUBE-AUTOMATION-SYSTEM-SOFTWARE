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
    """The OpenVoice V2 converter on the CPU, without the watermark model.

    Two fixes for the pinned OpenVoice commit (owner PC, 2026-12-26):
    - ``ToneColorConverter(..., enable_watermark=False)`` passes the keyword on to the base class,
      which rejects it ("unexpected keyword argument 'enable_watermark'"). The converter is built
      through the base class instead, with no watermark model (wavmark is not installed).
    - Its modules decorate helpers with ``torch.jit.script``, which newer torch no longer has; the
      helpers then run as plain Python (same results).
    """
    import torch  # type: ignore[import-not-found]

    if not hasattr(torch.jit, "script"):
        torch.jit.script = lambda fn: fn
    from openvoice.api import OpenVoiceBaseClass, ToneColorConverter  # type: ignore[import-not-found]

    converter = ToneColorConverter.__new__(ToneColorConverter)
    OpenVoiceBaseClass.__init__(converter, str(Path(path) / "config.json"), device="cpu")
    converter.watermark_model = None
    converter.version = getattr(converter.hps, "_version_", "v1")
    converter.load_ckpt(str(Path(path) / "checkpoint.pth"))
    return converter


def _audio_16k(path: str):  # type: ignore[no-untyped-def]
    """The WAV as 16 kHz mono float32, read with soundfile. faster-whisper's own reader uses PyAV, and
    PyAV 14 removed an argument faster-whisper 1.1 still passes (owner PC, 2026-12-26: "open() got an
    unexpected keyword argument 'metadata_errors'"), so PyAV is not used at all."""
    import librosa  # type: ignore[import-not-found]
    import numpy as np
    import soundfile as sf  # type: ignore[import-not-found]

    data, rate = sf.read(path, dtype="float32", always_2d=True)
    mono = data.mean(axis=1)
    if rate != 16000:
        mono = librosa.resample(mono, orig_sr=rate, target_sr=16000)
    return np.ascontiguousarray(mono, dtype=np.float32)


def main() -> int:
    job = json.loads(sys.argv[1])
    cmd = job["cmd"]
    if cmd == "stt":
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]

        model = WhisperModel(job["model_dir"], device="cpu", compute_type="int8")
        audio = _audio_16k(job["wav"])
        segments, _info = model.transcribe(audio, language=job.get("language") or None, beam_size=1)
        print(json.dumps({"text": " ".join(s.text.strip() for s in segments)}))
        return 0
    import torch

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
