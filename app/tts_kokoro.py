"""Kokoro-82M local (ONNX, CPU) para a voz pt-BR ``pf_dora``.

O pacote ``kokoro-onnx`` e o modelo são opcionais: o app importa este módulo
sem carregar ONNX/PyTorch e só inicializa o motor quando alguém escolhe Kokoro.
"""

from __future__ import annotations

import gc
import importlib.util
import io
import logging
import os
import shutil
import tempfile
import threading
import wave
from pathlib import Path

from .config import DATA_DIR

log = logging.getLogger("miko.tts.kokoro")

MODEL_DIR = DATA_DIR / "models" / "kokoro"
MODEL_FILE = MODEL_DIR / "kokoro-v1.0.onnx"
VOICES_FILE = MODEL_DIR / "voices-v1.0.bin"
DEFAULT_VOICE = "pf_dora"


def _is_ascii(path: Path) -> bool:
    return all(ord(char) < 128 for char in str(path))


def _ascii_espeak_data(source: Path) -> Path:
    """O espeak-ng não abre caminho com acento (ex.: Projeto Padrão)."""
    if _is_ascii(source):
        return source
    base = Path(
        os.environ.get("LOCALAPPDATA")
        or os.environ.get("TEMP")
        or tempfile.gettempdir()
    )
    dest = base / "Miko" / "espeak-ng-data-kokoro"
    if (dest / "phontab").is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    staging = dest.with_name(dest.name + ".tmp")
    shutil.rmtree(staging, ignore_errors=True)
    shutil.copytree(source, staging)
    shutil.rmtree(dest, ignore_errors=True)
    staging.replace(dest)
    return dest


class KokoroEngine:
    def __init__(self, voice: str = DEFAULT_VOICE) -> None:
        self.voice = voice or DEFAULT_VOICE
        self._engine: object | None = None
        self._lock = threading.RLock()

    @property
    def model_path(self) -> Path:
        return MODEL_FILE

    def reason_unavailable(self) -> str | None:
        if not MODEL_FILE.is_file() or not VOICES_FILE.is_file():
            return "modelo Kokoro não baixado em data/models/kokoro"
        if importlib.util.find_spec("kokoro_onnx") is None:
            return "pacote kokoro-onnx não instalado (requirements-kokoro.txt)"
        return None

    def available(self) -> bool:
        return self.reason_unavailable() is None

    def label(self) -> str:
        return f"Kokoro · {self.voice}"

    def set_voice(self, voice: str) -> None:
        with self._lock:
            self.voice = (voice or DEFAULT_VOICE).strip() or DEFAULT_VOICE

    def _espeak_config(self) -> object:
        import espeakng_loader
        from kokoro_onnx.config import EspeakConfig

        espeakng_loader.make_library_available()
        source = Path(espeakng_loader.get_data_path())
        data = _ascii_espeak_data(source)
        return EspeakConfig(
            lib_path=espeakng_loader.get_library_path(),
            data_path=str(data),
        )

    def _load(self) -> None:
        if self._engine is not None:
            return
        from kokoro_onnx import Kokoro

        self._engine = Kokoro(
            str(MODEL_FILE),
            str(VOICES_FILE),
            espeak_config=self._espeak_config(),
        )
        log.info("Kokoro carregado (%s)", self.voice)

    def synthesize(
        self, text: str, speed: float = 1.0, voice: str | None = None
    ) -> tuple[bytes, str]:
        with self._lock:
            self._load()
            engine = self._engine
            if engine is None:
                raise RuntimeError("Kokoro não inicializado")
            samples, sample_rate = engine.create(  # type: ignore[attr-defined]
                text,
                voice or self.voice,
                speed=max(0.8, min(1.2, float(speed))),
                lang="pt-br",
            )
            import numpy as np

            pcm = np.asarray(samples, dtype=np.float32)
            pcm = np.clip(pcm, -1.0, 1.0)
            pcm16 = (pcm * 32767.0).astype("<i2")
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(int(sample_rate))
                wav.writeframes(pcm16.tobytes())
            return buffer.getvalue(), "audio/wav"

    def unload(self) -> None:
        with self._lock:
            if self._engine is None:
                return
            self._engine = None
            gc.collect()
            log.info("Kokoro descarregado da RAM")
