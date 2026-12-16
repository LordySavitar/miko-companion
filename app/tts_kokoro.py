"""Kokoro-82M local (ONNX, CPU) com vozes pt-BR e blends da Miko.

O pacote ``kokoro-onnx`` e o modelo são opcionais: o app importa este módulo
sem carregar ONNX/PyTorch e só inicializa o motor quando alguém escolhe Kokoro.
Os blends são médias ponderadas dos vetores de estilo de ``voices-v1.0.bin``,
resolvidas no momento da síntese sem alterar o modelo nem os arquivos originais.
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
DEFAULT_VOICE = "miko_final_c"

# Vozes customizadas da Miko: blends dos vetores de estilo do voices-v1.0.bin.
# A receita da Final C foi escolhida na audição (rodada 4): Ravena sensual/calor
# com mais sopro e timbre mais grave, mantendo fonemas pt-BR.
KOKORO_BLENDS: dict[str, dict[str, object]] = {
    "miko_final_c": {
        "label": "Miko — Final C",
        "gender": "feminina",
        "weights": {
            "pf_dora": 0.48,
            "af_nicole": 0.31,
            "af_kore": 0.12,
            "if_sara": 0.09,
        },
        "speed": 0.99,
    },
}


def voice_label(voice: str) -> str:
    meta = KOKORO_BLENDS.get(voice)
    return str(meta["label"]) if meta else voice


def voice_speed_factor(voice: str) -> float:
    meta = KOKORO_BLENDS.get(voice)
    if not meta:
        return 1.0
    try:
        return float(meta.get("speed", 1.0))
    except (TypeError, ValueError):
        return 1.0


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
        return f"Kokoro · {voice_label(self.voice)}"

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

    def _resolve_voice(self, engine: object, name: str) -> object:
        """Retorna o nome de uma voz stock ou o vetor misturado de um blend."""
        meta = KOKORO_BLENDS.get(name)
        if meta is None:
            return name
        import numpy as np

        bank = getattr(engine, "voices", None)
        if bank is None:
            raise RuntimeError("Banco de vozes do Kokoro indisponível para o blend.")
        weights = dict(meta.get("weights") or {})
        mixed = None
        for voice_id, weight in weights.items():
            if voice_id not in bank:
                raise RuntimeError(
                    f"Voz '{voice_id}' não encontrada no banco do Kokoro."
                )
            data = np.asarray(bank[voice_id], dtype=np.float32)
            part = data * np.float32(float(weight))
            mixed = part if mixed is None else mixed + part
        if mixed is None:
            raise RuntimeError(f"Blend de voz vazio: {name}")
        return np.ascontiguousarray(mixed, dtype=np.float32)

    def synthesize(
        self, text: str, speed: float = 1.0, voice: str | None = None
    ) -> tuple[bytes, str]:
        with self._lock:
            self._load()
            engine = self._engine
            if engine is None:
                raise RuntimeError("Kokoro não inicializado")
            selected = self._resolve_voice(engine, voice or self.voice)
            samples, sample_rate = engine.create(  # type: ignore[attr-defined]
                text,
                selected,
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
