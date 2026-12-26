"""Voice licence registry, engine commands, WAV clean-up and the voice installer (Phase 8 step C)."""

from __future__ import annotations

import hashlib
import io
import wave
from array import array
from pathlib import Path

import httpx
import pytest
from tubeforge_media import audio
from tubeforge_media.tts import engines, install, registry


def test_registry_lists_licensed_voices_for_every_channel_language() -> None:
    langs = {v.language for v in registry.voices().values()}
    assert langs == {"en", "es", "fr", "de", "ur"}
    for v in registry.voices().values():
        assert (
            v.licence
            and v.licence_url.startswith("https://")
            and v.commercial_use in ("OK", "NO", "UNVERIFIED")
        )
        for f in registry.files_for(v):
            assert len(f.sha256) == 64 and f.size > 0 and f.url.startswith("https://")
    urdu = registry.for_language("ur")
    assert urdu and all(v.listening_check and v.commercial_use == "UNVERIFIED" for v in urdu)
    assert registry.get("piper:de_DE-thorsten-medium").commercial_use == "OK"  # type: ignore[union-attr]


def test_voices_unfit_for_the_channel_are_blocked_with_a_reason() -> None:
    fasih = registry.get("piper:ur_PK-fasih-medium")
    heart = registry.get("kokoro:af_heart")
    assert fasih is not None and heart is not None
    assert registry.blocked_reason(heart, language="en", monetised=True, accepted=False) is None
    assert "language" in (
        registry.blocked_reason(heart, language="de", monetised=False, accepted=False) or ""
    )
    assert "monetised" in (registry.blocked_reason(fasih, language="ur", monetised=True, accepted=True) or "")
    assert "Listen to" in (
        registry.blocked_reason(fasih, language="ur", monetised=False, accepted=False) or ""
    )
    assert registry.blocked_reason(fasih, language="ur", monetised=False, accepted=True) is None
    assert registry.default_voice("ur", monetised=False, accepted=set()) is None
    assert registry.default_voice("ur", monetised=False, accepted={fasih.id}) == fasih
    assert registry.default_voice("en", monetised=True, accepted=set()) == heart


def test_engines_run_as_separate_programs_with_argv_lists(tmp_path: Path) -> None:
    data = tmp_path / "TubeForge data"  # the owner's install path has spaces
    piper = registry.get("piper:de_DE-thorsten-medium")
    kokoro = registry.get("kokoro:ff_siwis")
    assert piper is not None and kokoro is not None
    argv = engines.command(data, piper, tmp_path / "t.txt", tmp_path / "o.wav", 1.25)
    assert argv[0].endswith(("piper", "piper.exe")) and "--input-file" in argv
    assert argv[argv.index("--length-scale") + 1] == "0.800"
    assert argv[argv.index("--model") + 1].endswith("de_DE-thorsten-medium.onnx")
    kargv = engines.command(data, kokoro, tmp_path / "t.txt", tmp_path / "o.wav", 1.0)
    assert kargv[1].endswith("kokoro_runner.py") and '"lang": "fr-fr"' in kargv[2]
    assert not engines.installed(data, kokoro)
    with pytest.raises(engines.TtsError, match="not installed yet"):
        engines.speak(data, kokoro, "Bonjour.")


def wav(samples: list[int], rate: int = 24_000, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array("h", samples).tobytes())
    return buf.getvalue()


def test_takes_are_trimmed_and_levelled_and_bad_files_refused() -> None:
    def take(level: int) -> list[int]:  # 3 s: 1 s of sound between two seconds of silence
        return [0] * 24_000 + [level if i % 2 else -level for i in range(24_000)] + [0] * 24_000

    pcm = audio.clean(audio.read_wav(wav(take(8000))))
    assert 1.0 < pcm.seconds < 1.4  # silence trimmed, a short pause kept
    assert round(audio.dbfs(max(abs(x) for x in pcm.samples))) == -1  # peak at −1 dBFS
    faint = audio.clean(audio.read_wav(wav(take(1000))))
    assert max(abs(x) for x in faint.samples) == 10_000  # gain limited to +20 dB
    stereo = audio.read_wav(wav([3000, 1000] * 12_000, channels=2))
    assert stereo.samples[0] == 2000 and stereo.seconds == 0.5
    for data, why in [
        (b"not audio at all", "not a WAV"),
        (wav([0] * 8000, rate=8000), "16 and 48 kHz"),
        (wav([0] * 1000), "quarter of a second"),
    ]:
        with pytest.raises(audio.AudioError, match=why):
            audio.read_wav(data)
    with pytest.raises(audio.AudioError, match="silent"):
        audio.clean(audio.read_wav(wav([0] * 24_000)))
    assert audio.read_wav(audio.tone(0.5)).seconds == 0.5


def test_installer_keeps_only_files_that_match_their_checksum(tmp_path: Path) -> None:
    good = b"model bytes"
    f = registry.ModelFile(
        "m.onnx", "https://huggingface.co/x/m.onnx", len(good), hashlib.sha256(good).hexdigest()
    )
    served = {"body": good}
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=served["body"]))
    )
    assert install.fetch_file(client, f, tmp_path) and (tmp_path / "m.onnx").read_bytes() == good
    assert not install.fetch_file(client, f, tmp_path)  # already right: skipped
    (tmp_path / "m.onnx").unlink()
    served["body"] = b"tampered!!!"
    with pytest.raises(ValueError, match="checksum"):
        install.fetch_file(client, f, tmp_path)
    assert not (tmp_path / "m.onnx").exists() and not (tmp_path / "m.onnx.part").exists()
    with pytest.raises(ValueError, match="Refusing"):
        install._check_host(httpx.Request("GET", "https://example.com/voice.onnx"))
    install._check_host(httpx.Request("GET", "https://us.aws.cdn.hf.co/xet-bridge/abc"))
    assert {v.id for v in install.chosen(["de", "kokoro:af_heart"])} == {
        "piper:de_DE-thorsten-medium", "piper:de_DE-kerstin-medium", "kokoro:af_heart",
    }  # fmt: skip


def test_every_tubeforge_language_has_licensed_voices_and_credits_are_kept(tmp_path: Path) -> None:
    counts = {lang: len(registry.for_language(lang)) for lang in ("en", "es", "fr", "de", "ur")}
    assert counts == {"en": 12, "es": 6, "fr": 2, "de": 2, "ur": 2}
    for v in registry.voices().values():
        if "CC BY" in v.licence:
            assert v.attribution, v.id  # the licence asks for credit: it goes into every take's rights
        assert "lessac" not in v.licence.lower() and "SA" not in v.licence.split()  # unresolved / share-alike
    female = registry.get("piper:es_ES-sharvard-medium:F")
    assert female is not None and female.speaker == 1 and female.engine_voice == "es_ES-sharvard-medium"
    argv = engines.command(tmp_path, female, tmp_path / "t.txt", tmp_path / "o.wav", 1.0)
    assert argv[argv.index("--speaker") + 1] == "1"
    davefx = registry.get("piper:es_ES-davefx-medium")
    assert davefx is not None and "--speaker" not in engines.command(
        davefx_dir := tmp_path, davefx, davefx_dir, davefx_dir, 1.0
    )


def test_consent_code_is_heard_in_digits_or_words_and_voices_are_compared() -> None:
    from tubeforge_media.tts import clone

    assert clone.spoken_digits("My code is four 7, one nine - 2 0 three eight.") == "47192038"
    assert clone.code_matches("I am Sam. My code is 4 7 1 9, 2 0 3 8.", "47192038")
    assert not clone.code_matches("My code is 4 7 1 9.", "47192038")
    a = clone.Embedding((1.0, 0.0, 0.5), (1, 3, 1))
    assert clone.Embedding.from_bytes(a.to_bytes()) == a
    assert round(clone.similarity(a, a), 6) == 1.0
    assert clone.similarity(a, clone.Embedding((0.0, 1.0, 0.0), (1, 3, 1))) == 0.0
    engine = registry.clone_engine()
    assert "MIT" in engine.licence and any("74a1d147" in p for p in engine.no_deps_packages)
    assert {f.name for f in engine.files} >= {"openvoice/checkpoint.pth", "whisper-tiny/model.bin"}
    assert {s for s in registry.styles()} >= {"NONE", "NATURE_DOCUMENTARY"}
    assert registry.style("unknown").id == "NONE"


def test_clone_stt_reads_the_wav_itself_not_through_pyav(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Owner PC, 2026-12-26: faster-whisper 1.1 passes ``metadata_errors`` to ``av.open``, which
    PyAV 14 removed. The runner hands faster-whisper a 16 kHz float32 array instead of a path, so
    PyAV is never used for the consent check; ``av`` is also pinned below 14."""
    import importlib
    import json
    import sys
    import types

    import numpy as np

    seen: dict[str, object] = {}

    class Seg:
        text = " hello code 1234 "

    class Model:
        def __init__(self, *_a: object, **_k: object) -> None: ...

        def transcribe(self, audio: object, **_k: object) -> tuple[list[Seg], None]:
            seen["audio"] = audio
            return [Seg()], None

    fw = types.ModuleType("faster_whisper")
    fw.WhisperModel = Model  # type: ignore[attr-defined]
    sf = types.ModuleType("soundfile")
    sf.read = lambda *_a, **_k: (np.zeros((44100, 2), dtype=np.float32), 44100)  # type: ignore[attr-defined]
    lr = types.ModuleType("librosa")
    lr.resample = lambda y, orig_sr, target_sr: y[:: max(1, orig_sr // target_sr)]  # type: ignore[attr-defined]
    for name, mod in {"faster_whisper": fw, "soundfile": sf, "librosa": lr}.items():
        monkeypatch.setitem(sys.modules, name, mod)
    runner = importlib.import_module("tubeforge_media.tts.clone_runner")
    job = {"cmd": "stt", "model_dir": "m", "wav": "consent.wav", "language": "en"}
    monkeypatch.setattr(sys, "argv", ["clone_runner.py", json.dumps(job)])
    assert runner.main() == 0
    audio = seen["audio"]
    assert isinstance(audio, np.ndarray) and audio.dtype == np.float32 and audio.ndim == 1
    assert json.loads(capsys.readouterr().out)["text"] == "hello code 1234"
    assert "av>=11,<14" in registry.clone_engine().packages


def test_clone_converter_built_without_watermark_on_new_torch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Owner PC, 2026-12-26: the pinned OpenVoice passes ``enable_watermark`` on to a base class that
    rejects it, and newer torch has no ``torch.jit.script``. The runner builds the converter through
    the base class with no watermark model, and lets the scripted helpers run as plain Python."""
    import importlib
    import sys
    import types

    torch = types.ModuleType("torch")
    torch.jit = types.SimpleNamespace()  # type: ignore[attr-defined]
    calls: dict[str, object] = {}

    class Base:
        def __init__(self, config_path: str, device: str = "cuda:0") -> None:
            calls["base"] = (config_path, device)
            self.hps = types.SimpleNamespace(_version_="v2")

        def load_ckpt(self, path: str) -> None:
            calls["ckpt"] = path

    class Converter(Base):
        def __init__(self, *_a: object, **_k: object) -> None:
            raise AssertionError("must not be called: it rejects enable_watermark")

    api = types.ModuleType("openvoice.api")
    api.OpenVoiceBaseClass = Base  # type: ignore[attr-defined]
    api.ToneColorConverter = Converter  # type: ignore[attr-defined]
    for name, mod in {
        "torch": torch,
        "openvoice": types.ModuleType("openvoice"),
        "openvoice.api": api,
    }.items():
        monkeypatch.setitem(sys.modules, name, mod)
    runner = importlib.import_module("tubeforge_media.tts.clone_runner")
    conv = runner._converter("D:/data/models/tts/openvoice")
    assert isinstance(conv, Converter) and conv.watermark_model is None and conv.version == "v2"
    assert calls["base"] == (str(Path("D:/data/models/tts/openvoice") / "config.json"), "cpu")
    assert str(calls["ckpt"]).endswith("checkpoint.pth")
    assert torch.jit.script(len) is len  # type: ignore[attr-defined]
