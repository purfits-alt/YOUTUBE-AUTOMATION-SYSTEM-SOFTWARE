"""Kokoro runner: executed by the TTS environment's own Python, never imported by TubeForge.

Usage: ``python kokoro_runner.py '<json job>'`` with model, voices, voice, lang, speed, text_file, out.
Writes a 16-bit mono WAV. Kept tiny and standard-library-only apart from kokoro-onnx and numpy.
"""

import json
import sys
import wave
from pathlib import Path


def main() -> int:
    job = json.loads(sys.argv[1])
    import numpy as np
    from kokoro_onnx import Kokoro  # type: ignore[import-not-found]

    text = Path(job["text_file"]).read_text(encoding="utf-8").strip()
    engine = Kokoro(job["model"], job["voices"])
    samples, rate = engine.create(text, voice=job["voice"], speed=float(job["speed"]), lang=job["lang"])
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(job["out"], "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(int(rate))
        out.writeframes(pcm.tobytes())
    return 0


if __name__ == "__main__":
    sys.exit(main())
