"""Transcrição local opcional com faster-whisper (sem PyTorch)."""

from __future__ import annotations

import io
import logging
import threading
from pathlib import Path
from typing import Any

from .config import Settings

log = logging.getLogger("miko.stt")

_model = None
_lock = threading.Lock()
_error: str | None = None


def available() -> bool:
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return False
    return True


def _load(settings: Settings):
    global _model, _error
    with _lock:
        if _model is None:
            try:
                from faster_whisper import WhisperModel

                log.info("carregando faster-whisper '%s' (int8/cpu)…", settings.stt.model)
                _model = WhisperModel(
                    settings.stt.model,
                    device="cpu",
                    compute_type=settings.stt.compute_type,
                )
            except Exception as exc:
                _error = str(exc)
                raise
        return _model


def _details(settings: Settings, source: bytes | str | Path) -> dict[str, Any]:
    """Transcreve bytes ou um caminho de áudio e detalha idioma/segmentos."""
    try:
        model = _load(settings)
    except Exception as exc:
        raise RuntimeError(f"faster-whisper indisponível: {_error or exc}") from exc

    if isinstance(source, (str, Path)):
        audio: Any = str(source)
    else:
        audio = io.BytesIO(source)

    segments, info = model.transcribe(
        audio,
        language=settings.stt.language,
        vad_filter=True,
        beam_size=1,
    )
    collected: list[dict[str, Any]] = []
    parts: list[str] = []
    for segment in segments:
        text = segment.text.strip()
        if not text:
            continue
        parts.append(text)
        if len(collected) < 200:
            collected.append(
                {
                    "start": round(float(segment.start), 2),
                    "end": round(float(segment.end), 2),
                    "text": text,
                }
            )

    duration = getattr(info, "duration", None)
    if duration is None:
        duration = getattr(info, "duration_after_vad", None)
    return {
        "text": " ".join(parts).strip(),
        "language": getattr(info, "language", None),
        "language_probability": (
            round(float(info.language_probability), 3)
            if getattr(info, "language_probability", None) is not None
            else None
        ),
        "duration": round(float(duration), 2) if duration else None,
        "segments": collected,
    }


def transcribe_details(settings: Settings, source: bytes | str | Path) -> dict[str, Any]:
    """Versão detalhada usada pela análise de arquivos de áudio."""
    return _details(settings, source)


def transcribe(settings: Settings, data: bytes) -> str:
    """Recebe o áudio gravado pelo navegador (webm/ogg/wav) e devolve o texto."""
    return str(_details(settings, data)["text"]).strip()
