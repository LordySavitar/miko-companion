"""Síntese de voz: edge-tts (nuvem), Piper (offline) e SAPI (reserva Windows).

O modo padrão é `auto`: tenta o edge-tts; se falhar/estiver sem internet, usa o
Piper e, se ele não estiver disponível, a voz do Windows (SAPI). O áudio é
cacheado por motor + voz + ritmo, então mudar a velocidade não reaproveita áudio
antigo.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

from .config import DATA_DIR, ROOT, Settings
from .tts_kokoro import DEFAULT_VOICE as DEFAULT_KOKORO_VOICE
from .tts_kokoro import KOKORO_BLENDS, KokoroEngine, voice_speed_factor

log = logging.getLogger("miko.tts")

CACHE_DIR = DATA_DIR / "tts_cache"
PIPER_DIR = ROOT / "vendor" / "piper"
PIPER_VOICE_DIR = DATA_DIR / "models" / "piper"
SAPI_SCRIPT = ROOT / "scripts" / "sapi_tts.ps1"
EDGE_COOLDOWN = 300.0
SAPI_CACHE_TTL = 300.0
# Muda quando o phonemizer/motor muda para não reaproveitar áudio antigo.
PIPER_CACHE_VERSION = "1.8.0"
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

# Perfis de voz (edge-tts). O pitch/rate dão o "tempero" sem exagerar.
# A variante Multilingual da Thalita tem um ataque áspero em frases curtas
# (o "Oi!" inicial); a voz pt-BR padrão começa limpa.
PROFILES: dict[str, dict[str, str]] = {
    "fofa": {
        "label": "Thalita fofa",
        "voice": "pt-BR-ThalitaNeural",
        "rate": "+8%",
        "pitch": "+25Hz",
        "volume": "+0%",
    },
    "thalita": {
        "label": "Thalita natural",
        "voice": "pt-BR-ThalitaNeural",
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

# Motores de voz disponíveis na interface.
BACKENDS: dict[str, str] = {
    "auto": "Automático (nuvem → local)",
    "edge": "Edge (nuvem)",
    "piper": "Piper (local)",
    "kokoro": "Kokoro (local, expressivo)",
    "sapi": "Windows SAPI (local)",
    "none": "Nenhum (só texto)",
}

# Vozes do Kokoro-82M: blends oficiais da Miko + vozes pt-BR presentes em
# voices-v1.0.bin. A Miko — Final C é o blend padrão.
_KOKORO_BLEND_VOICES: tuple[dict[str, str], ...] = tuple(
    {
        "id": voice_id,
        "label": str(meta["label"]),
        "gender": str(meta["gender"]),
    }
    for voice_id, meta in KOKORO_BLENDS.items()
)
KOKORO_VOICES: tuple[dict[str, str], ...] = _KOKORO_BLEND_VOICES + (
    {"id": "pf_dora", "label": "Dora", "gender": "feminina"},
    {"id": "pm_alex", "label": "Alex", "gender": "masculina"},
    {"id": "pm_santa", "label": "Santa", "gender": "masculina"},
)
KOKORO_VOICE_IDS = {item["id"] for item in KOKORO_VOICES}


def piper_voice_label(path: Path) -> str:
    """Nome amigável para um arquivo `pt_BR-helena-medium.onnx`."""
    stem = path.stem
    parts = stem.split("-")
    if len(parts) >= 3 and "_" in parts[0]:
        name = parts[1].replace("_", " ").strip().title()
        quality = " ".join(parts[2:]).strip()
        if name:
            return f"{name} ({quality})" if quality else name
    return stem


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


def sapi_rate_for(rate_delta: int) -> str:
    """Ritmo do SAPI em percentual (SSML), limitado para não soar estranho."""
    value = max(-25, min(25, int(rate_delta or 0)))
    return f"{value:+d}%"


def _is_ascii_path(path: Path) -> bool:
    return all(ord(char) < 128 for char in str(path))


def _ascii_espeak_data_dir(source: Path) -> Path | None:
    """Copia o espeak-ng para um caminho ASCII quando necessário (Windows).

    O `espeakbridge` do piper-tts 1.8.0 não abre o diretório de dados quando o
    caminho absoluto tem caracteres não-ASCII (ex.: `Projeto Padrão`). Nesses
    casos, copiamos os dados uma vez para um local ASCII e passamos o caminho
    explicitamente ao Piper.
    """
    if sys.platform != "win32" or _is_ascii_path(source):
        return source if source.exists() else None

    candidates: list[Path] = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Miko" / "espeak-ng-data")
    public = os.environ.get("PUBLIC")
    if public:
        candidates.append(Path(public) / "Miko" / "espeak-ng-data")
    candidates.append(Path("C:/ProgramData/Miko/espeak-ng-data"))
    candidates.append(Path(tempfile.gettempdir()) / "miko-espeak-ng-data")

    for dest in candidates:
        if not _is_ascii_path(dest):
            continue
        try:
            if (dest / "phontab").exists():
                return dest
            dest.parent.mkdir(parents=True, exist_ok=True)
            staging = dest.with_name(dest.name + ".tmp")
            shutil.rmtree(staging, ignore_errors=True)
            shutil.copytree(source, staging)
            shutil.rmtree(dest, ignore_errors=True)
            staging.replace(dest)
            return dest
        except OSError as exc:
            log.debug("não consegui preparar espeak-ng em %s: %s", dest, exc)
    return None


class TTS:
    def __init__(self, settings: Settings) -> None:
        self.cfg = settings.tts
        self.backend = (self.cfg.backend or "auto").lower()
        self.last_engine: str | None = None
        self.last_error: str | None = None
        self._edge_down_until = 0.0
        self._warned: dict[str, bool] = {}
        self._sapi_cache: list[dict[str, str]] | None = None
        self._sapi_cache_at = 0.0
        self._piper_lock = threading.RLock()
        self._piper_voice: object | None = None
        self._piper_voice_key: str | None = None
        self._kokoro = KokoroEngine(self.cfg.kokoro_voice)
        self._last_warmup = 0.0
        self._warmup_ok: bool | None = None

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

    @staticmethod
    def _resolve_piper_candidate(configured: str) -> Path | None:
        raw = (configured or "").strip()
        if not raw:
            return None
        candidate = Path(raw)
        names = [candidate]
        if candidate.suffix.lower() != ".onnx":
            names.append(candidate.with_name(candidate.name + ".onnx"))
        for name in names:
            if name.is_absolute():
                options = [name]
            else:
                options = [ROOT / name, name, PIPER_VOICE_DIR / name]
            for option in options:
                try:
                    if option.is_file():
                        return option
                except OSError:
                    continue
        return None

    def piper_models(self) -> list[Path]:
        try:
            voices = [path for path in PIPER_VOICE_DIR.glob("*.onnx") if path.is_file()]
        except OSError:
            voices = []
        voices.sort(key=lambda path: path.name.lower())
        configured = self._resolve_piper_candidate(self.cfg.piper_model)
        if configured is not None and not any(
            self._same_path(configured, voice) for voice in voices
        ):
            voices.insert(0, configured)
        return voices

    @staticmethod
    def _same_path(left: Path, right: Path) -> bool:
        try:
            return left.resolve() == right.resolve()
        except OSError:
            return str(left) == str(right)

    def piper_model(self) -> Path | None:
        configured = self._resolve_piper_candidate(self.cfg.piper_model)
        if configured is not None:
            return configured
        voices = self.piper_models()
        if not voices:
            return None
        for voice in voices:
            if "helena" in voice.name.lower():
                return voice
        return voices[0]

    def piper_voice_path(self, voice_id: str) -> Path | None:
        key = (voice_id or "").strip().lower()
        if not key:
            return None
        for path in self.piper_models():
            if path.stem.lower() == key or path.name.lower() == key:
                return path
        return None

    def piper_voice_items(self) -> list[dict[str, object]]:
        current = self.piper_model()
        items: list[dict[str, object]] = []
        for path in self.piper_models():
            items.append(
                {
                    "id": path.stem,
                    "label": piper_voice_label(path),
                    "active": bool(current and self._same_path(path, current)),
                }
            )
        return items

    def set_piper_voice(self, voice_id: str) -> Path:
        path = self.piper_voice_path(voice_id)
        if path is None:
            raise ValueError("Voz Piper não encontrada.")
        try:
            local = path.parent.resolve() == PIPER_VOICE_DIR.resolve()
        except OSError:
            local = False
        self.cfg.piper_model = path.name if local else str(path)
        try:
            key = str(path.resolve())
        except OSError:
            key = str(path)
        with self._piper_lock:
            if self._piper_voice_key != key:
                self._piper_voice = None
                self._piper_voice_key = None
        return path

    def piper_ready(self) -> bool:
        return self.piper_bin() is not None and self.piper_model() is not None

    def offline_label(self) -> str:
        model = self.piper_model()
        if self.piper_bin() is None or model is None:
            return "Piper não instalado"
        return "Piper · " + piper_voice_label(model)

    def kokoro_ready(self) -> bool:
        return self._kokoro.available()

    def kokoro_label(self) -> str:
        return self._kokoro.label()

    def kokoro_reason(self) -> str:
        return self._kokoro.reason_unavailable() or "disponível"

    def kokoro_voice_items(self) -> list[dict[str, object]]:
        current = self.cfg.kokoro_voice or DEFAULT_KOKORO_VOICE
        return [
            {
                "id": item["id"],
                "label": item["label"],
                "gender": item["gender"],
                "active": current == item["id"],
            }
            for item in KOKORO_VOICES
        ]

    def set_kokoro_voice(self, voice: str) -> str:
        chosen = (voice or "").strip()
        if chosen not in KOKORO_VOICE_IDS:
            raise ValueError("Voz Kokoro desconhecida.")
        self.cfg.kokoro_voice = chosen
        self._kokoro.set_voice(chosen)
        return chosen

    # ------------------------------------------------------------------- SAPI

    def sapi_voices(self, force: bool = False) -> list[dict[str, str]]:
        if sys.platform != "win32" or not SAPI_SCRIPT.exists():
            return []
        now = time.monotonic()
        if (
            not force
            and self._sapi_cache is not None
            and now - self._sapi_cache_at < SAPI_CACHE_TTL
        ):
            return self._sapi_cache
        voices: list[dict[str, str]] = []
        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(SAPI_SCRIPT),
                    "-ListVoices",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=False,
                creationflags=CREATE_NO_WINDOW,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout.strip().splitlines()[-1])
                if isinstance(data, dict):
                    data = [data]
                voices = [
                    {
                        "name": str(item.get("name") or ""),
                        "culture": str(item.get("culture") or ""),
                        "gender": str(item.get("gender") or ""),
                    }
                    for item in data
                    if isinstance(item, dict)
                ]
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            log.debug("não consegui listar vozes do Windows: %s", exc)
            voices = []
        self._sapi_cache = voices
        self._sapi_cache_at = now
        return voices

    def sapi_voice(self) -> str | None:
        voices = self.sapi_voices()
        if not voices:
            return None
        configured = (self.cfg.sapi_voice or "").strip().lower()
        if configured:
            for voice in voices:
                if configured == voice["name"].lower():
                    return voice["name"]
            for voice in voices:
                if configured in voice["name"].lower():
                    return voice["name"]
        for voice in voices:
            if voice["culture"] == "pt-BR" and "maria" in voice["name"].lower():
                return voice["name"]
        for voice in voices:
            if voice["culture"] == "pt-BR":
                return voice["name"]
        return None

    def sapi_ready(self) -> bool:
        return self.sapi_voice() is not None

    def sapi_label(self) -> str:
        voice = self.sapi_voice()
        if not voice:
            return "SAPI indisponível"
        return "Windows · " + voice

    # ------------------------------------------------------------------ motores

    def _engines(
        self,
        offline: bool,
        force_piper: bool = False,
        force_sapi: bool = False,
        force_kokoro: bool = False,
        force_edge: bool = False,
    ) -> list[str]:
        if force_edge:
            return ["edge"]
        if force_piper:
            return ["piper"] if self.piper_ready() else []
        if force_sapi:
            return ["sapi"] if self.sapi_ready() else []
        if force_kokoro:
            return ["kokoro"] if self.kokoro_ready() else []
        if self.backend == "none":
            return []
        if self.backend == "piper":
            return ["piper"] if self.piper_ready() else []
        if self.backend == "kokoro":
            return ["kokoro"] if self.kokoro_ready() else []
        if self.backend == "sapi":
            return ["sapi"] if self.sapi_ready() else []
        if offline:
            # Modo local força a cadeia local mesmo com Edge/Automático.
            engines: list[str] = []
            if self.piper_ready():
                engines.append("piper")
            if self.kokoro_ready():
                engines.append("kokoro")
            if self.sapi_ready():
                engines.append("sapi")
            return engines
        if self.backend == "edge":
            return ["edge"]

        engines = []
        if time.monotonic() >= self._edge_down_until:
            engines.append("edge")
        if self.piper_ready():
            engines.append("piper")
        if self.kokoro_ready():
            engines.append("kokoro")
        if self.sapi_ready():
            engines.append("sapi")
        return engines

    def _engine(
        self,
        offline: bool,
        force_piper: bool = False,
        force_sapi: bool = False,
        force_kokoro: bool = False,
        force_edge: bool = False,
    ) -> str | None:
        engines = self._engines(
            offline,
            force_piper=force_piper,
            force_sapi=force_sapi,
            force_kokoro=force_kokoro,
            force_edge=force_edge,
        )
        return engines[0] if engines else None

    def backend_available(self, backend: str) -> bool:
        if backend in ("auto", "edge", "none"):
            return True
        if backend == "piper":
            return self.piper_ready()
        if backend == "kokoro":
            return self.kokoro_ready()
        if backend == "sapi":
            return self.sapi_ready()
        return False

    def backend_detail(self, backend: str) -> str:
        if backend == "auto":
            return "Edge → Piper → Kokoro → SAPI"
        if backend == "edge":
            return "Precisa de internet; o texto vai para a Microsoft"
        if backend == "piper":
            return self.offline_label()
        if backend == "kokoro":
            return self.kokoro_label() if self.kokoro_ready() else self.kokoro_reason()
        if backend == "sapi":
            return self.sapi_label()
        return "Sem áudio"

    def describe(self) -> dict[str, object]:
        model = self.piper_model()
        if self.edge_enabled:
            voice = self.cfg.voice
        elif self.backend == "sapi":
            voice = self.sapi_voice() or ""
        elif self.backend == "piper":
            voice = model.stem if model else ""
        elif self.backend == "kokoro":
            voice = self.cfg.kokoro_voice
        else:
            voice = ""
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
            "backends": [
                {
                    "id": key,
                    "label": label,
                    "available": self.backend_available(key),
                    "detail": self.backend_detail(key),
                }
                for key, label in BACKENDS.items()
            ],
            "engine": self._engine(offline=not self.edge_enabled),
            "last_engine": self.last_engine,
            "offline_ready": self.piper_ready(),
            "offline_label": self.offline_label(),
            "piper_voice": model.stem if model else "",
            "piper_voices": self.piper_voice_items(),
            "kokoro_ready": self.kokoro_ready(),
            "kokoro_label": self.kokoro_label(),
            "kokoro_voice": self.cfg.kokoro_voice,
            "kokoro_voices": self.kokoro_voice_items(),
            "kokoro_reason": self.kokoro_reason(),
            "sapi_ready": self.sapi_ready(),
            "sapi_voice": self.sapi_voice(),
            "sapi_label": self.sapi_label(),
            "sapi_pitch": self.cfg.sapi_pitch,
        }

    def set_backend(self, backend: str) -> dict[str, object]:
        """Troca o motor em memória; o settings.json é salvo pelo chamador."""
        previous = self.backend
        self.backend = backend if backend in BACKENDS else "auto"
        if previous == "kokoro" and self.backend != "kokoro":
            self._kokoro.unload()
        self._edge_down_until = 0.0
        self.last_error = None
        self._warned.clear()
        return self.describe()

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
        if profile and profile in PROFILES:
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
        force_sapi: bool = False,
        force_kokoro: bool = False,
        force_edge: bool = False,
        voice_override: str | None = None,
    ) -> tuple[bytes, str] | None:
        text = text.strip()
        forced = force_edge or force_piper or force_sapi or force_kokoro
        if not text or (self.backend == "none" and not forced):
            return None

        for engine in self._engines(
            offline,
            force_piper=force_piper,
            force_sapi=force_sapi,
            force_kokoro=force_kokoro,
            force_edge=force_edge,
        ):
            voice = rate = pitch = volume = ""
            length_scale = 1.0
            sapi_rate = "0%"
            sapi_pitch = "0%"
            speed = float(self.cfg.kokoro_speed or 1.0)
            kokoro_override: str | None = None
            piper_override: Path | None = None
            piper_model_path: Path | None = None
            if engine == "edge":
                voice, rate, pitch, volume = self._params(profile)
                if rate_delta:
                    rate = shift_rate(rate, rate_delta)
            elif engine == "kokoro":
                if voice_override in KOKORO_VOICE_IDS:
                    kokoro_override = str(voice_override)
                voice = (
                    kokoro_override
                    or self.cfg.kokoro_voice
                    or DEFAULT_KOKORO_VOICE
                )
                speed = max(
                    0.8,
                    min(
                        1.2,
                        speed
                        * voice_speed_factor(voice)
                        * (1 + rate_delta / 100.0),
                    ),
                )
            elif engine == "sapi":
                voice = self.sapi_voice() or ""
                sapi_pitch = self.cfg.sapi_pitch or "0%"
                sapi_rate = sapi_rate_for(rate_delta)
            else:
                length_scale = length_scale_for(rate_delta)
                if voice_override:
                    piper_override = self.piper_voice_path(voice_override)
                piper_model_path = piper_override or self.piper_model()

            model = ""
            version = ""
            if engine == "piper":
                model = str(piper_model_path or "")
                version = PIPER_CACHE_VERSION
            elif engine == "kokoro":
                model = str(self._kokoro.model_path)
                version = "kokoro-v1"
            key = hashlib.sha1(
                f"{engine}|{voice}|{rate}|{pitch}|{volume}|{model}|{version}|"
                f"{length_scale:.3f}|{speed:.3f}|{sapi_pitch}|{sapi_rate}|{text}".encode()
            ).hexdigest()
            cache = CACHE_DIR / key
            meta = cache.with_suffix(".mime")
            if cache.exists() and meta.exists():
                self.last_engine = engine
                return cache.read_bytes(), meta.read_text(encoding="utf-8")

            try:
                if engine == "edge":
                    result = await self._edge_synth(text, voice, rate, pitch, volume)
                elif engine == "kokoro":
                    if kokoro_override:
                        result = await asyncio.to_thread(
                            self._kokoro.synthesize, text, speed, kokoro_override
                        )
                    else:
                        result = await asyncio.to_thread(
                            self._kokoro.synthesize, text, speed
                        )
                elif engine == "sapi":
                    result = await asyncio.to_thread(
                        self._sapi_synth, text, sapi_rate, sapi_pitch
                    )
                elif piper_override is not None:
                    result = await asyncio.to_thread(
                        self._piper_synth, text, length_scale, piper_override
                    )
                else:
                    result = await asyncio.to_thread(self._piper_synth, text, length_scale)
            except Exception as exc:  # noqa: BLE001 - TTS nunca deve derrubar o turno
                self._note_failure(engine, exc)
                if engine == "edge":
                    self._edge_down_until = time.monotonic() + EDGE_COOLDOWN
                continue

            if not result:
                self._note_failure(engine, "síntese vazia")
                if engine == "edge":
                    self._edge_down_until = time.monotonic() + EDGE_COOLDOWN
                continue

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

    async def preview(
        self, profile: str | None = None, *, voice: str | None = None
    ) -> tuple[bytes, str] | None:
        if profile in ("sapi",):
            return await self.synth(PREVIEW_TEXT, force_sapi=True)
        if profile in ("kokoro",):
            return await self.synth(
                PREVIEW_TEXT, force_kokoro=True, voice_override=voice
            )
        if profile in ("offline", "piper"):
            return await self.synth(
                PREVIEW_TEXT,
                offline=True,
                force_piper=True,
                voice_override=voice,
            )
        if profile in PROFILES:
            # O perfil é do Edge; força o motor para o preview não sair com a
            # voz do backend atual (ex.: Kokoro).
            return await self.synth(PREVIEW_TEXT, profile=profile, force_edge=True)
        return await self.synth(PREVIEW_TEXT, profile=profile)

    async def warmup(self, *, force: bool = False, offline: bool = False) -> dict[str, object]:
        """Aquece a conexão do edge-tts; a primeira síntese pode levar segundos."""
        now = time.monotonic()
        if not force and now - self._last_warmup < 60:
            return {"ok": self._warmup_ok, "cached": True}
        self._last_warmup = now
        if offline or not self.edge_enabled:
            self._warmup_ok = False
            return {"ok": False, "reason": "edge desativado"}
        try:
            result = await self._edge_synth(
                "Oi",
                self.cfg.voice,
                self.cfg.rate,
                self.cfg.pitch,
                self.cfg.volume,
            )
        except Exception as exc:  # noqa: BLE001 - aquecimento é opcional
            log.debug("aquecimento do edge falhou: %s", exc)
            self._warmup_ok = False
            return {"ok": False, "error": str(exc)}
        self._warmup_ok = bool(result)
        log.info("edge-tts aquecido (%s)", self.cfg.voice)
        return {"ok": self._warmup_ok}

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

    def _sapi_synth(
        self, text: str, rate: str = "0%", pitch: str = "0%"
    ) -> tuple[bytes, str] | None:
        if sys.platform != "win32" or not SAPI_SCRIPT.exists():
            raise RuntimeError("SAPI disponível apenas no Windows")
        voice = self.sapi_voice()
        if not voice:
            raise RuntimeError("nenhuma voz pt-BR do Windows encontrada")
        text_path = None
        out = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", suffix=".txt", delete=False, encoding="utf-8"
            ) as handle:
                handle.write(text)
                text_path = Path(handle.name)
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
                out = Path(handle.name)
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(SAPI_SCRIPT),
                    "-TextFile",
                    str(text_path),
                    "-OutputFile",
                    str(out),
                    "-Voice",
                    voice,
                    "-Pitch",
                    pitch,
                    "-Rate",
                    rate,
                ],
                capture_output=True,
                timeout=90,
                check=False,
                creationflags=CREATE_NO_WINDOW,
            )
            if proc.returncode != 0 or not out.exists():
                raise RuntimeError(proc.stderr.decode("utf-8", "replace")[:300])
            data = out.read_bytes()
            if len(data) < 44:
                raise RuntimeError("SAPI devolveu um áudio vazio")
            return data, "audio/wav"
        finally:
            if text_path is not None:
                text_path.unlink(missing_ok=True)
            if out is not None:
                out.unlink(missing_ok=True)

    def _piper_voice_instance(self, model_path: Path | None = None) -> object:
        """Carrega (e reaproveita) a voz do Piper no processo."""
        model = model_path or self.piper_model()
        if model is None:
            raise RuntimeError("voz do Piper não encontrada em data/models/piper")
        key = str(model.resolve())
        with self._piper_lock:
            if self._piper_voice is not None and self._piper_voice_key == key:
                return self._piper_voice
            from piper import PiperVoice

            kwargs: dict[str, object] = {}
            try:
                from piper.phonemize_espeak import ESPEAK_DATA_DIR

                data_dir = _ascii_espeak_data_dir(Path(ESPEAK_DATA_DIR))
                if data_dir is not None:
                    kwargs["espeak_data_dir"] = str(data_dir)
            except Exception:
                log.debug("não consegui preparar o espeak-ng do Piper", exc_info=True)
            voice = PiperVoice.load(str(model), **kwargs)
            self._piper_voice = voice
            self._piper_voice_key = key
            return voice

    def _piper_api_synth(
        self, text: str, length_scale: float = 1.0, model_path: Path | None = None
    ) -> tuple[bytes, str] | None:
        """Síntese in-process (mais rápida e com acentos corretos no 1.8.0)."""
        from piper import SynthesisConfig

        voice = (
            self._piper_voice_instance()
            if model_path is None
            else self._piper_voice_instance(model_path)
        )
        buffer = io.BytesIO()
        with self._piper_lock:
            with wave.open(buffer, "wb") as wav:
                voice.synthesize_wav(
                    text,
                    wav,
                    syn_config=SynthesisConfig(length_scale=length_scale),
                )
        data = buffer.getvalue()
        if len(data) < 44:  # WAV mínimo (cabeçalho)
            raise RuntimeError("Piper devolveu um áudio vazio")
        return data, "audio/wav"

    def _piper_cli_synth(
        self, text: str, length_scale: float = 1.0, model_path: Path | None = None
    ) -> tuple[bytes, str] | None:
        """Reserva: usa o binário do Piper quando o pacote Python não existe."""
        binary = self.piper_bin()
        model = model_path or self.piper_model()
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

    def _piper_synth(
        self, text: str, length_scale: float = 1.0, model_path: Path | None = None
    ) -> tuple[bytes, str] | None:
        try:
            if model_path is None:
                return self._piper_api_synth(text, length_scale)
            return self._piper_api_synth(text, length_scale, model_path)
        except ImportError:
            if model_path is None:
                return self._piper_cli_synth(text, length_scale)
            return self._piper_cli_synth(text, length_scale, model_path)
