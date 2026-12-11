"""Síntese de voz: edge-tts (nuvem), Piper (offline) ou nenhuma.

O modo padrão é `auto`: tenta o edge-tts; se falhar/estiver sem internet, cai para
o Piper local. O áudio é cacheado por motor + ritmo, então mudar a velocidade não
reaproveita áudio antigo.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .config import DATA_DIR, ROOT, Settings

log = logging.getLogger("miko.tts")

CACHE_DIR = DATA_DIR / "tts_cache"
PIPER_DIR = ROOT / "vendor" / "piper"
PIPER_VOICE_DIR = DATA_DIR / "models" / "piper"
EDGE_COOLDOWN = 300.0
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Perfis de voz (edge-tts). O pitch/rate dão o "tempero" fofo sem exagerar.
PROFILES: dict[str, dict[str, str]] = {
    "fofa": {
        "label": "Thalita fofa",
        "voice": "pt-BR-ThalitaMultilingualNeural",
        "rate": "+8%",
        "pitch": "+25Hz",
        "volume": "+0%",
    },
    "thalita": {
        "label": "Thalita natural",
        "voice": "pt-BR-ThalitaMultilingualNeural",
        "rate": "+4%",
        "pitch": "+8Hz",
        "volume": "+0%",
    },
    "francisca": {
        "label": "Francisca clássica",
        "voice": "pt-BR-FranciscaNeural",
        "rate": "+0%",
        "pitch": "+0Hz",
        "volume": "+0%",
    },
    "antonio": {
        "label": "Antônio masculina",
        "voice": "pt-BR-AntonioNeural",
        "rate": "+0%",
        "pitch": "+0Hz",
        "volume": "+0%",
    },
}

PREVIEW_TEXT = "Oi! Eu sou a Miko. Gostou da minha voz? Podemos conversar do jeitinho que você quiser."


def shift_rate(rate: str, delta: int) -> str:
    """Soma um percentual ao rate do edge-tts (ex.: '+8%' com -15 → '-7%')."""
    if not delta:
        return rate
    match = re.fullmatch(r"\s*([+-]?)(\d+)%\s*", rate or "")
    if not match:
        return rate
    value = int(match.group(2)) * (-1 if match.group(1) == "-" else 1) + int(delta)
    value = max(-50, min(50, value))
    return f"{value:+d}%"


def length_scale_for(rate_delta: int) -> float:
    """Converte o ritmo em `--length_scale` do Piper (maior = mais devagar)."""
    factor = 1.0 + (int(rate_delta or 0) / 100.0)
    if factor <= 0:
        factor = 1.0
    return round(max(0.7, min(1.4, 1.0 / factor)), 3)


class TTS:
    def __init__(self, settings: Settings) -> None:
        self.cfg = settings.tts
        self.backend = (self.cfg.backend or "auto").lower()
        self.last_engine: str | None = None
        self.last_error: str | None = None
        self._edge_down_until = 0.0
        self._warned: dict[str, bool] = {}

    # ------------------------------------------------------------------ setup

    @property
    def edge_enabled(self) -> bool:
        return self.backend in ("edge", "auto")

    def piper_bin(self) -> Path | None:
        candidates: list[Path] = []
        if self.cfg.piper_bin:
            candidates.append(Path(self.cfg.piper_bin))
        candidates.extend(
            [
                ROOT / ".venv" / "Scripts" / "piper.exe",
                ROOT / ".venv" / "bin" / "piper",
                PIPER_DIR / ("piper.exe" if sys.platform == "win32" else "piper"),
                PIPER_DIR / "piper",
                ROOT / "piper" / ("piper.exe" if sys.platform == "win32" else "piper"),
            ]
        )
        found = shutil.which("piper")
        if found:
            candidates.append(Path(found))
        for candidate in candidates:
            try:
                if candidate.is_file():
                    return candidate
            except OSError:
                continue
        return None

    def piper_model(self) -> Path | None:
        if self.cfg.piper_model:
            path = Path(self.cfg.piper_model)
            if path.is_file():
                return path
        try:
            voices = sorted(PIPER_VOICE_DIR.glob("*.onnx"))
        except OSError:
            voices = []
        if not voices:
            return None
        for voice in voices:
            if "helena" in voice.name.lower():
                return voice
        return voices[0]

    def piper_ready(self) -> bool:
        return self.piper_bin() is not None and self.piper_model() is not None

    def offline_label(self) -> str:
        model = self.piper_model()
        if self.piper_bin() is None or model is None:
            return "Piper não instalado"
        return "Piper · " + model.stem

    def _engine(self, offline: bool, force_piper: bool = False) -> str | None:
        if force_piper:
            return "piper" if self.piper_ready() else None
        if self.backend == "none":
            return None
        if self.backend == "piper":
            return "piper" if self.piper_ready() else None
        if self.backend == "edge":
            return "edge"
        # auto
        if offline:
            return "piper" if self.piper_ready() else None
        if time.monotonic() >= self._edge_down_until:
            return "edge"
        return "piper" if self.piper_ready() else None

    def describe(self) -> dict[str, object]:
        model = self.piper_model()
        voice = self.cfg.voice if self.backend in ("edge", "auto") else (
            model.stem if model else ""
        )
        return {
            "backend": self.backend,
            "voice": voice,
            "rate": self.cfg.rate,
            "pitch": self.cfg.pitch,
            "volume": self.cfg.volume,
            "profile": self.active_profile(),
            "enabled": self.backend != "none",
            "profiles": (
                [{"id": key, "label": value["label"]} for key, value in PROFILES.items()]
                if self.edge_enabled
                else []
            ),
            "engine": self._engine(offline=not self.edge_enabled),
            "last_engine": self.last_engine,
            "offline_ready": self.piper_ready(),
            "offline_label": self.offline_label(),
        }

    def active_profile(self) -> str | None:
        """Id do perfil que casa com a voz configurada (ou None)."""
        if not self.edge_enabled:
            return None
        current = (self.cfg.voice, self.cfg.rate, self.cfg.pitch, self.cfg.volume)
        for key, profile in PROFILES.items():
            if (profile["voice"], profile["rate"], profile["pitch"], profile["volume"]) == current:
                return key
        return None

    def _params(self, profile: str | None = None) -> tuple[str, str, str, str]:
        if profile and self.edge_enabled and profile in PROFILES:
            chosen = PROFILES[profile]
            return chosen["voice"], chosen["rate"], chosen["pitch"], chosen["volume"]
        return self.cfg.voice, self.cfg.rate, self.cfg.pitch, self.cfg.volume

    # ------------------------------------------------------------------ synth

    async def synth(
        self,
        text: str,
        profile: str | None = None,
        rate_delta: int = 0,
        offline: bool = False,
        force_piper: bool = False,
    ) -> tuple[bytes, str] | None:
        text = text.strip()
        if not text or self.backend == "none":
            return None

        for _attempt in range(2):
            engine = self._engine(offline, force_piper=force_piper)
            if engine is None:
                return None

            voice = rate = pitch = volume = ""
            length_scale = 1.0
            if engine == "edge":
                voice, rate, pitch, volume = self._params(profile)
                if rate_delta:
                    rate = shift_rate(rate, rate_delta)
            else:
                length_scale = length_scale_for(rate_delta)

            model = str(self.piper_model() or "") if engine == "piper" else ""
            key = hashlib.sha1(
                f"{engine}|{voice}|{rate}|{pitch}|{volume}|{model}|"
                f"{length_scale:.3f}|{text}".encode()
            ).hexdigest()
            cache = CACHE_DIR / key
            meta = cache.with_suffix(".mime")
            if cache.exists() and meta.exists():
                self.last_engine = engine
                return cache.read_bytes(), meta.read_text(encoding="utf-8")

            try:
                if engine == "edge":
                    result = await self._edge_synth(text, voice, rate, pitch, volume)
                else:
                    result = await asyncio.to_thread(self._piper_synth, text, length_scale)
            except Exception as exc:  # noqa: BLE001 - TTS nunca deve derrubar o turno
                self._note_failure(engine, exc)
                if engine == "edge":
                    self._edge_down_until = time.monotonic() + EDGE_COOLDOWN
                    if self.backend == "auto" and self.piper_ready():
                        continue
                return None

            if not result:
                self._note_failure(engine, "síntese vazia")
                if engine == "edge":
                    self._edge_down_until = time.monotonic() + EDGE_COOLDOWN
                    if self.backend == "auto" and self.piper_ready():
                        continue
                return None

            data, mime = result
            try:
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                cache.write_bytes(data)
                meta.write_text(mime, encoding="utf-8")
            except OSError:
                log.debug("não consegui gravar o cache de TTS", exc_info=True)
            self.last_engine = engine
            self.last_error = None
            return data, mime
        return None

    def _note_failure(self, engine: str, exc: object) -> None:
        self.last_error = str(exc)
        if not self._warned.get(engine):
            log.warning("TTS %s falhou; tentando alternativa: %s", engine, exc)
            self._warned[engine] = True

    async def preview(self, profile: str | None = None) -> tuple[bytes, str] | None:
        if profile in ("offline", "piper"):
            return await self.synth(PREVIEW_TEXT, offline=True, force_piper=True)
        return await self.synth(PREVIEW_TEXT, profile=profile)

    async def _edge_synth(
        self, text: str, voice: str, rate: str, pitch: str, volume: str
    ) -> tuple[bytes, str] | None:
        try:
            import edge_tts
        except ImportError:
            raise RuntimeError("edge-tts não instalado (pip install edge-tts)") from None

        communicate = edge_tts.Communicate(
            text, voice, rate=rate, pitch=pitch, volume=volume
        )
        buffer = bytearray()
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                buffer.extend(chunk["data"])
        if not buffer:
            return None
        return bytes(buffer), "audio/mpeg"

    def _piper_synth(self, text: str, length_scale: float = 1.0) -> tuple[bytes, str] | None:
        binary = self.piper_bin()
        model = self.piper_model()
        if binary is None:
            raise RuntimeError("Piper não encontrado; rode a instalação da base local")
        if model is None:
            raise RuntimeError("voz do Piper não encontrada em data/models/piper")

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            out = Path(tmp.name)
        try:
            proc = subprocess.run(
                [
                    str(binary),
                    "--model",
                    str(model),
                    "--output_file",
                    str(out),
                    "--length_scale",
                    f"{length_scale:.3f}",
                    "--sentence_silence",
                    "0.25",
                ],
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=120,
                check=False,
                cwd=str(binary.parent),
                creationflags=CREATE_NO_WINDOW,
            )
            if proc.returncode != 0 or not out.exists():
                raise RuntimeError(proc.stderr.decode("utf-8", "replace")[:300])
            data = out.read_bytes()
            if len(data) < 44:  # WAV mínimo (cabeçalho)
                raise RuntimeError("Piper devolveu um áudio vazio")
            return data, "audio/wav"
        finally:
            out.unlink(missing_ok=True)
