import asyncio
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config as config_module
from app import main
from app import tts as tts_service
from app.config import Settings
from app.tts import TTS, length_scale_for, sapi_rate_for, shift_rate


def _settings(**tts_overrides):
    settings = Settings()
    settings.tts.backend = tts_overrides.pop("backend", "auto")
    settings.tts.piper_bin = tts_overrides.pop("piper_bin", "")
    settings.tts.piper_model = tts_overrides.pop("piper_model", "")
    for key, value in tts_overrides.items():
        setattr(settings.tts, key, value)
    return settings


@pytest.fixture()
def env(tmp_path, monkeypatch):
    piper_dir = tmp_path / "vendor" / "piper"
    voice_dir = tmp_path / "data" / "piper"
    piper_dir.mkdir(parents=True)
    voice_dir.mkdir(parents=True)
    monkeypatch.setattr(tts_service, "PIPER_DIR", piper_dir)
    monkeypatch.setattr(tts_service, "PIPER_VOICE_DIR", voice_dir)
    monkeypatch.setattr(tts_service, "CACHE_DIR", tmp_path / "cache")
    # evita achar o piper/SAPI reais durante os testes
    monkeypatch.setattr(tts_service, "ROOT", tmp_path)
    monkeypatch.setattr(tts_service.TTS, "sapi_ready", lambda self: False)
    monkeypatch.setattr(tts_service.TTS, "sapi_voices", lambda self, force=False: [])
    return piper_dir, voice_dir


def test_length_scale_mapping():
    assert length_scale_for(0) == 1.0
    assert length_scale_for(-15) == pytest.approx(1.176, abs=0.001)
    assert length_scale_for(12) == pytest.approx(0.893, abs=0.001)
    assert length_scale_for(-90) == 1.4
    assert length_scale_for(90) == 0.7


def test_sapi_rate_mapping():
    assert sapi_rate_for(0) == "+0%"
    assert sapi_rate_for(-15) == "-15%"
    assert sapi_rate_for(12) == "+12%"
    assert sapi_rate_for(80) == "+25%"
    assert sapi_rate_for(-80) == "-25%"


def test_shift_rate_still_works():
    assert shift_rate("+8%", -15) == "-7%"


def test_thalita_profiles_use_standard_voice():
    assert tts_service.PROFILES["thalita"]["voice"] == "pt-BR-ThalitaNeural"
    assert tts_service.PROFILES["fofa"]["voice"] == "pt-BR-ThalitaNeural"
    assert Settings().tts.voice == "pt-BR-ThalitaNeural"


def test_load_migrates_legacy_thalita_voice(monkeypatch, tmp_path):
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(
        json.dumps(
            {
                "tts": {
                    "voice": "pt-BR-ThalitaMultilingualNeural",
                    "rate": "+4%",
                    "pitch": "+8Hz",
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(config_module, "SETTINGS_FILE", settings_file)

    loaded = Settings.load()

    assert loaded.tts.voice == "pt-BR-ThalitaNeural"
    assert loaded.tts.rate == "+4%"
    assert loaded.tts.pitch == "+8Hz"


def test_discovers_piper_binary_and_voice(env):
    piper_dir, voice_dir = env
    exe = piper_dir / ("piper.exe" if tts_service.sys.platform == "win32" else "piper")
    exe.write_bytes(b"exe")
    (voice_dir / "pt_BR-helena-medium.onnx").write_bytes(b"onnx")
    (voice_dir / "outra.onnx").write_bytes(b"onnx")

    tts = TTS(_settings())
    assert tts.piper_bin() == exe
    assert tts.piper_model().name == "pt_BR-helena-medium.onnx"
    assert tts.piper_ready() is True
    assert "Helena" in tts.offline_label() or "helena" in tts.offline_label().lower()


def test_piper_missing(env):
    tts = TTS(_settings())
    assert tts.piper_ready() is False
    assert tts.offline_label() == "Piper não instalado"


def test_engine_prefers_edge_online_and_piper_offline(env, monkeypatch):
    tts = TTS(_settings())
    monkeypatch.setattr(tts, "piper_ready", lambda: True)
    assert tts._engine(offline=False) == "edge"
    assert tts._engine(offline=True) == "piper"
    tts._edge_down_until = 10**12
    assert tts._engine(offline=False) == "piper"


def test_engine_order_prefers_piper_offline(env, monkeypatch):
    tts = TTS(_settings())
    monkeypatch.setattr(tts, "sapi_ready", lambda: True)
    monkeypatch.setattr(tts, "piper_ready", lambda: True)
    assert tts._engines(offline=True) == ["piper", "sapi"]
    tts._edge_down_until = 10**12
    assert tts._engine(offline=False) == "piper"


def test_sapi_voice_preference(env, monkeypatch):
    tts = TTS(_settings())
    voices = [
        {"name": "Microsoft Zira Desktop", "culture": "en-US", "gender": "Female"},
        {"name": "Microsoft Maria Desktop", "culture": "pt-BR", "gender": "Female"},
    ]
    monkeypatch.setattr(tts, "sapi_voices", lambda force=False: voices)
    assert tts.sapi_voice() == "Microsoft Maria Desktop"
    tts.cfg.sapi_voice = "zira"
    assert tts.sapi_voice() == "Microsoft Zira Desktop"


def test_tts_profile_api(monkeypatch):
    called = {}
    monkeypatch.setattr(
        main.settings, "save_tts", lambda *args: called.update(args=args)
    )
    monkeypatch.setattr(main.tts, "describe", lambda: {"profile": "thalita"})
    with TestClient(main.app) as client:
        response = client.post("/api/tts/profile", json={"profile": "thalita"})
        assert response.status_code == 200
        assert response.json()["profile"] == "thalita"
        missing = client.post("/api/tts/profile", json={"profile": "inexistente"})
        assert missing.status_code == 404
    assert called["args"][1:] == ("+4%", "+8Hz", "+0%")


def test_tts_backend_api(monkeypatch):
    saved = {}
    monkeypatch.setattr(
        main.settings,
        "save_tts_backend",
        lambda backend: saved.update(backend=backend),
    )
    monkeypatch.setattr(
        main.tts,
        "set_backend",
        lambda backend: {"backend": backend, "backends": []},
    )
    monkeypatch.setattr(main.tts, "piper_ready", lambda: True)
    monkeypatch.setattr(main.tts, "sapi_ready", lambda: True)

    with TestClient(main.app) as client:
        response = client.post("/api/tts/backend", json={"backend": "piper"})
        assert response.status_code == 200
        assert response.json()["backend"] == "piper"
        assert saved["backend"] == "piper"

        unknown = client.post("/api/tts/backend", json={"backend": "inexistente"})
        assert unknown.status_code == 404

    monkeypatch.setattr(main.tts, "piper_ready", lambda: False)
    with TestClient(main.app) as client:
        unavailable = client.post("/api/tts/backend", json={"backend": "piper"})
        assert unavailable.status_code == 400


def test_save_tts_backend_persists(monkeypatch, tmp_path):
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(
        json.dumps(
            {
                "tts": {"voice": "pt-BR-ThalitaNeural", "rate": "+4%", "backend": "auto"},
                "llm": {"model": "teste"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(config_module, "SETTINGS_FILE", settings_file)

    settings = Settings()
    settings.save_tts_backend("kokoro")

    data = json.loads(settings_file.read_text(encoding="utf-8"))
    assert data["tts"]["backend"] == "kokoro"
    assert data["tts"]["voice"] == "pt-BR-ThalitaNeural"
    assert data["tts"]["rate"] == "+4%"
    assert data["llm"]["model"] == "teste"
    assert settings.tts.backend == "kokoro"


def test_describe_lists_backends(env, monkeypatch):
    tts = TTS(_settings())
    monkeypatch.setattr(tts, "piper_ready", lambda: True)
    monkeypatch.setattr(tts, "sapi_ready", lambda: True)
    monkeypatch.setattr(tts, "kokoro_ready", lambda: True)

    info = tts.describe()

    ids = [item["id"] for item in info["backends"]]
    assert ids == ["auto", "edge", "piper", "kokoro", "sapi", "none"]
    assert all(item["available"] for item in info["backends"])


def test_describe_uses_sapi_voice(env, monkeypatch):
    tts = TTS(_settings(backend="sapi"))
    monkeypatch.setattr(tts, "sapi_voice", lambda: "Microsoft Maria Desktop")
    monkeypatch.setattr(tts, "sapi_ready", lambda: True)

    info = tts.describe()

    assert info["voice"] == "Microsoft Maria Desktop"


def test_kokoro_engine_order_and_cache(env, monkeypatch):
    tts = TTS(_settings(backend="kokoro"))
    monkeypatch.setattr(tts, "kokoro_ready", lambda: True)
    calls = []

    def fake_synth(text, speed):
        calls.append((text, round(speed, 2)))
        return b"RIFF" + b"\x00" * 40, "audio/wav"

    monkeypatch.setattr(tts._kokoro, "synthesize", fake_synth)

    assert tts._engines(offline=False) == ["kokoro"]
    result = asyncio.run(tts.synth("oi", rate_delta=10))
    cached = asyncio.run(tts.synth("oi", rate_delta=10))

    assert result is not None and result[1] == "audio/wav"
    assert cached is not None
    assert calls == [("oi", 1.1)]
    assert tts.last_engine == "kokoro"


def test_describe_kokoro(env, monkeypatch):
    tts = TTS(_settings(backend="kokoro"))
    monkeypatch.setattr(tts, "kokoro_ready", lambda: True)
    monkeypatch.setattr(tts, "kokoro_label", lambda: "Kokoro · pf_dora")

    info = tts.describe()

    assert info["voice"] == "pf_dora"
    assert info["kokoro_ready"] is True
    assert info["kokoro_label"] == "Kokoro · pf_dora"
    assert next(item for item in info["backends"] if item["id"] == "kokoro")[
        "available"
    ] is True


def test_tts_kokoro_backend_api(monkeypatch):
    saved = {}
    monkeypatch.setattr(
        main.settings,
        "save_tts_backend",
        lambda backend: saved.update(backend=backend),
    )
    monkeypatch.setattr(
        main.tts,
        "set_backend",
        lambda backend: {"backend": backend, "backends": []},
    )
    monkeypatch.setattr(main.tts, "kokoro_ready", lambda: True)

    with TestClient(main.app) as client:
        good = client.post("/api/tts/backend", json={"backend": "kokoro"})
        assert good.status_code == 200
        assert good.json()["backend"] == "kokoro"
        assert saved["backend"] == "kokoro"

    monkeypatch.setattr(main.tts, "kokoro_ready", lambda: False)
    monkeypatch.setattr(main.tts, "kokoro_reason", lambda: "modelo ausente")
    with TestClient(main.app) as client:
        bad = client.post("/api/tts/backend", json={"backend": "kokoro"})
        assert bad.status_code == 400
        assert "Kokoro indisponível" in bad.json()["detail"]


def test_preview_accepts_kokoro(monkeypatch):
    async def fake_preview(profile=None):
        assert profile == "kokoro"
        return b"RIFF" + b"\x00" * 40, "audio/wav"

    monkeypatch.setattr(main.tts, "preview", fake_preview)
    with TestClient(main.app) as client:
        response = client.get("/api/tts/preview?profile=kokoro")
        assert response.status_code == 200
        assert response.headers["content-type"] == "audio/wav"


def test_offline_forces_local_with_edge_backend(env, monkeypatch):
    tts = TTS(_settings(backend="edge"))
    monkeypatch.setattr(tts, "piper_ready", lambda: True)
    monkeypatch.setattr(tts, "sapi_ready", lambda: True)

    assert tts._engines(offline=True) == ["piper", "sapi"]
    assert tts._engines(offline=False) == ["edge"]


def test_warmup_edge_and_cooldown(env, monkeypatch):
    tts = TTS(_settings())
    calls = []

    async def fake_edge_synth(text, voice, rate, pitch, volume):
        calls.append(text)
        return b"RIFF" + b"\x00" * 40, "audio/wav"

    monkeypatch.setattr(tts, "_edge_synth", fake_edge_synth)

    first = asyncio.run(tts.warmup(force=True))
    second = asyncio.run(tts.warmup())

    assert first["ok"] is True
    assert second.get("cached") is True
    assert calls == ["Oi"]


def test_warmup_skips_offline(env):
    tts = TTS(_settings())
    result = asyncio.run(tts.warmup(force=True, offline=True))
    assert result["ok"] is False


def test_backend_piper_without_files(env):
    tts = TTS(_settings(backend="piper"))
    assert tts._engine(offline=False) is None


def test_edge_failure_falls_back_to_piper(env, monkeypatch):
    tts = TTS(_settings())
    monkeypatch.setattr(tts, "piper_ready", lambda: True)
    monkeypatch.setattr(tts, "piper_model", lambda: Path("fake.onnx"))

    calls = {"edge": 0, "piper": 0}

    async def boom(*args, **kwargs):
        calls["edge"] += 1
        raise RuntimeError("sem internet")

    def fake_piper(text, length_scale=1.0):
        calls["piper"] += 1
        return b"RIFF" + b"\x00" * 100, "audio/wav"

    monkeypatch.setattr(tts, "_edge_synth", boom)
    monkeypatch.setattr(tts, "_piper_synth", fake_piper)

    result = asyncio.run(tts.synth("oi"))
    assert result is not None
    assert result[1] == "audio/wav"
    assert calls == {"edge": 1, "piper": 1}
    assert tts.last_engine == "piper"
    assert tts._edge_down_until > 0

    # a próxima frase já vai direto ao Piper (cooldown)
    result2 = asyncio.run(tts.synth("tudo bem?"))
    assert result2 is not None
    assert calls == {"edge": 1, "piper": 2}


def test_cache_keeps_speed_variants_apart(env, monkeypatch):
    tts = TTS(_settings(backend="piper"))
    monkeypatch.setattr(tts, "piper_ready", lambda: True)
    monkeypatch.setattr(tts, "piper_model", lambda: Path("fake.onnx"))

    def fake_piper(text, length_scale=1.0):
        return b"RIFF" + f"{length_scale:.3f}".encode() + b"\x00" * 80, "audio/wav"

    monkeypatch.setattr(tts, "_piper_synth", fake_piper)
    slow = asyncio.run(tts.synth("oi", rate_delta=-15))
    normal = asyncio.run(tts.synth("oi", rate_delta=0))
    assert slow is not None and normal is not None
    assert slow[0] != normal[0]
    assert len(list(tts_service.CACHE_DIR.glob("*.mime"))) == 2


def test_piper_cli_arguments(env, monkeypatch):
    piper_dir, voice_dir = env
    binary = piper_dir / ("piper.exe" if tts_service.sys.platform == "win32" else "piper")
    binary.write_bytes(b"exe")
    model = voice_dir / "pt_BR-helena-medium.onnx"
    model.write_bytes(b"onnx")
    tts = TTS(_settings())

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        out = Path(cmd[cmd.index("--output_file") + 1])
        out.write_bytes(b"RIFF" + b"\x00" * 100)
        return SimpleNamespace(returncode=0, stderr=b"")

    monkeypatch.setattr(tts_service.subprocess, "run", fake_run)
    result = tts._piper_cli_synth("oi", 1.18)
    assert result is not None and result[1] == "audio/wav"
    cmd = captured["cmd"]
    assert str(binary) in cmd
    assert str(model) in cmd
    assert "--length_scale" in cmd
    assert cmd[cmd.index("--length_scale") + 1] == "1.180"
    assert captured["kwargs"]["input"] == b"oi"


def test_piper_api_synth_reuses_voice(env, monkeypatch):
    piper_dir, voice_dir = env
    (piper_dir / ("piper.exe" if tts_service.sys.platform == "win32" else "piper")).write_bytes(b"exe")
    (voice_dir / "pt_BR-helena-medium.onnx").write_bytes(b"onnx")
    tts = TTS(_settings())

    class FakeVoice:
        def __init__(self):
            self.calls = []

        def synthesize_wav(self, text, wav_file, syn_config=None):
            self.calls.append((text, syn_config.length_scale))
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(22050)
            wav_file.writeframes(b"\x00\x00" * 32)

    voice = FakeVoice()
    monkeypatch.setattr(tts, "_piper_voice_instance", lambda: voice)
    fake_piper = ModuleType("piper")
    fake_piper.SynthesisConfig = lambda **kwargs: SimpleNamespace(**kwargs)
    monkeypatch.setitem(sys.modules, "piper", fake_piper)
    first = tts._piper_api_synth("oi", 1.18)
    second = tts._piper_api_synth("tudo bem", 1.0)
    assert first is not None and first[1] == "audio/wav"
    assert second is not None and second[1] == "audio/wav"
    assert voice.calls == [("oi", 1.18), ("tudo bem", 1.0)]
    assert len(first[0]) > 44


def test_ascii_espeak_data_dir_copies_non_ascii_source(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_service.sys, "platform", "win32")
    source = tmp_path / "Projeto Padrão" / "espeak-ng-data"
    source.mkdir(parents=True)
    (source / "phontab").write_text("ok", encoding="utf-8")
    local = tmp_path / "local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("PUBLIC", "")
    dest = tts_service._ascii_espeak_data_dir(source)
    assert dest is not None
    assert str(dest).isascii()
    assert (dest / "phontab").read_text(encoding="utf-8") == "ok"


def test_ascii_espeak_data_dir_keeps_ascii_source(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_service.sys, "platform", "win32")
    source = tmp_path / "espeak-ng-data"
    source.mkdir()
    (source / "phontab").write_text("ok", encoding="utf-8")
    assert tts_service._ascii_espeak_data_dir(source) == source


def test_preview_offline_forces_piper(env, monkeypatch):
    tts = TTS(_settings(backend="edge"))
    monkeypatch.setattr(tts, "piper_ready", lambda: True)
    monkeypatch.setattr(tts, "piper_model", lambda: Path("fake.onnx"))
    monkeypatch.setattr(
        tts,
        "_piper_synth",
        lambda text, length_scale=1.0: (b"RIFF" + b"\x00" * 100, "audio/wav"),
    )
    result = asyncio.run(tts.preview("offline"))
    assert result is not None
    assert result[1] == "audio/wav"


def test_preview_edge_profile_forces_edge(env, monkeypatch):
    tts = TTS(_settings(backend="kokoro"))
    monkeypatch.setattr(tts, "kokoro_ready", lambda: True)
    seen = {}

    async def fake_edge(text, voice, rate, pitch, volume):
        seen.update(voice=voice, rate=rate, pitch=pitch, volume=volume)
        return b"ID3" + b"\x00" * 100, "audio/mpeg"

    monkeypatch.setattr(tts, "_edge_synth", fake_edge)

    result = asyncio.run(tts.preview("thalita"))
    assert result is not None
    assert result[1] == "audio/mpeg"
    assert seen == {
        "voice": "pt-BR-ThalitaNeural",
        "rate": "+4%",
        "pitch": "+8Hz",
        "volume": "+0%",
    }


def test_preview_works_when_backend_is_none(env, monkeypatch):
    tts = TTS(_settings(backend="none"))
    monkeypatch.setattr(tts, "kokoro_ready", lambda: True)
    monkeypatch.setattr(
        tts._kokoro,
        "synthesize",
        lambda text, speed: (b"RIFF" + b"\x00" * 100, "audio/wav"),
    )
    result = asyncio.run(tts.preview("kokoro"))
    assert result is not None
    assert result[1] == "audio/wav"


def test_describe_reports_offline_voice(env, monkeypatch):
    tts = TTS(_settings())
    monkeypatch.setattr(tts, "piper_ready", lambda: True)
    monkeypatch.setattr(tts, "piper_model", lambda: Path("pt_BR-helena-medium.onnx"))
    info = tts.describe()
    assert info["offline_ready"] is True
    assert "Piper" in str(info["offline_label"])
    assert info["backend"] == "auto"
