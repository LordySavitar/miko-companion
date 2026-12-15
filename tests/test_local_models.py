import asyncio
import subprocess
import sys

import pytest

from app import local_models
from app.config import Settings


def test_manifest_is_consistent():
    assert local_models.validate_manifest() == []


def test_profiles_fit_their_budget():
    data = local_models.manifest()
    for profile, info in data["profiles"].items():
        total = sum(
            float(data["items"][item_id]["size_gb"]) for item_id in info["items"]
        )
        assert total <= float(info["approx_gb"]) * 1.35, profile
        assert total > 0


def test_status_reports_installed_items(monkeypatch):
    async def fake_info(settings):
        return {
            "url": "http://127.0.0.1:11434",
            "installed": True,
            "running": False,
            "version": None,
            "models": [],
            "error": "off",
        }

    monkeypatch.setattr(local_models, "ollama_info", fake_info)
    monkeypatch.setattr(local_models, "whisper_cached", lambda model: model == "small")
    monkeypatch.setattr(local_models, "embeddings_cached", lambda: False)
    monkeypatch.setattr(local_models, "piper_ready", lambda: False)

    settings = Settings()
    settings.local.profile = "leve"
    data = asyncio.run(local_models.status(settings))

    assert data["profile"] == "leve"
    assert data["manifest_errors"] == []
    ids = {item["id"] for item in data["items"]}
    assert {"chat-leve", "stt-small", "embeddings", "tts-piper"} <= ids
    stt = next(item for item in data["items"] if item["kind"] == "whisper")
    assert stt["installed"] is True
    chat = next(item for item in data["items"] if item["kind"] == "ollama")
    assert chat["installed"] is False
    voice = next(item for item in data["items"] if item["kind"] == "piper")
    assert voice["installed"] is False
    extras = {item["id"]: item for item in data["extras"]}
    assert "vision-moondream" in extras
    assert "vision-qwen35" in extras
    assert extras["vision-moondream"]["installed"] is False
    assert extras["vision-qwen35"]["installed"] is False
    assert data["installed_gb"] == pytest.approx(0.48, abs=0.01)


def test_vision_model_matching_and_install_status(monkeypatch):
    async def fake_info(settings):
        return {
            "url": "http://127.0.0.1:11434",
            "installed": True,
            "running": True,
            "version": "0.40.22",
            "models": [
                {"name": "qwen3.5:4b", "size_gb": 3.32},
                {"name": "moondream:latest", "size_gb": 1.74},
            ],
            "error": None,
        }

    monkeypatch.setattr(local_models, "ollama_info", fake_info)
    monkeypatch.setattr(local_models, "whisper_cached", lambda model: False)
    monkeypatch.setattr(local_models, "embeddings_cached", lambda: False)
    monkeypatch.setattr(local_models, "piper_ready", lambda: False)

    data = asyncio.run(local_models.status(Settings()))
    extras = {item["id"]: item for item in data["extras"]}
    assert extras["vision-qwen35"]["installed"] is True
    assert extras["vision-moondream"]["installed"] is True
    assert local_models.model_matches("qwen3.5:4b", "qwen3.5:4b") is True
    assert local_models.model_matches("qwen3.5:9b", "qwen3.5:4b") is False
    assert local_models.model_matches("moondream:latest", "moondream") is True


def test_status_reports_offline_voice(monkeypatch):
    async def fake_info(settings):
        return {
            "url": "",
            "installed": False,
            "running": False,
            "version": None,
            "models": [],
            "error": "off",
        }

    monkeypatch.setattr(local_models, "ollama_info", fake_info)
    monkeypatch.setattr(local_models, "whisper_cached", lambda model: False)
    monkeypatch.setattr(local_models, "embeddings_cached", lambda: False)
    monkeypatch.setattr(local_models, "piper_ready", lambda: True)

    settings = Settings()
    settings.local.profile = "leve"
    data = asyncio.run(local_models.status(settings))
    voice = next(item for item in data["items"] if item["kind"] == "piper")
    assert voice["installed"] is True
    assert data["installed_gb"] == pytest.approx(0.09, abs=0.005)


def test_cannot_start_two_installs(monkeypatch):
    monkeypatch.setitem(local_models.JOB, "running", True)
    try:
        with pytest.raises(RuntimeError):
            asyncio.run(local_models.start_install(Settings(), "leve"))
    finally:
        local_models.JOB["running"] = False


def test_unknown_profile_is_rejected():
    with pytest.raises(ValueError):
        local_models.profile_items("inexistente")


@pytest.mark.skipif(sys.platform != "win32", reason="instalador e PowerShell")
def test_installer_dry_run():
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(local_models.SCRIPT_PATH),
            "-Profile",
            "leve",
            "-DryRun",
        ],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "plano:" in result.stdout
    assert "qwen2.5:3b" in result.stdout
    assert "piper" in result.stdout.lower()


@pytest.mark.skipif(sys.platform != "win32", reason="instalador e PowerShell")
def test_installer_dry_run_vision_qwen():
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(local_models.SCRIPT_PATH),
            "-Profile",
            "leve",
            "-Only",
            "vision-qwen35",
            "-DryRun",
        ],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "qwen3.5:4b" in result.stdout
    assert "moondream" not in result.stdout.lower()
