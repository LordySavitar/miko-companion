"""Configuração: settings.json (não secreto) + .env (segredos)."""

from __future__ import annotations

import ipaddress
import json
import os
import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
UI_DIR = ROOT / "ui"
SETTINGS_FILE = ROOT / "settings.json"
EXAMPLE_FILE = CONFIG_DIR / "settings.example.json"
USER_FILE = CONFIG_DIR / "user.json"

# A variante Multilingual da Thalita soa áspera no início de frases curtas.
# A padrão pt-BR começa limpa; mantemos a migração para quem já usava a antiga.
THALITA_VOICE = "pt-BR-ThalitaNeural"
LEGACY_THALITA_VOICE = "pt-BR-ThalitaMultilingualNeural"

DEFAULTS: dict[str, Any] = {
    "host": "127.0.0.1",
    "port": 8780,
    "persona": "config/persona.md",
    "llm": {
        "provider": "openrouter",
        "model": "openai/gpt-4o-mini",
        "base_url": "",
        "api_key_env": "OPENROUTER_API_KEY",
        "temperature": 0.8,
        "max_tokens": 400,
        "num_ctx": 8192,
    },
    "tts": {
        "backend": "auto",
        "voice": THALITA_VOICE,
        "rate": "+4%",
        "pitch": "+8Hz",
        "volume": "+0%",
        "piper_bin": "",
        "piper_model": "",
        "kokoro_voice": "miko_final_c",
        "kokoro_speed": 1.0,
        "sapi_voice": "",
        "sapi_pitch": "0%",
        "max_sentences": 12,
    },
    "stt": {"enabled": True, "model": "small", "language": "pt", "compute_type": "int8"},
    "vision": {
        "enabled": True,
        "provider": "auto",
        "model": "",
        "local_model": "moondream",
        "local_mode": "describe",
        "mode": "auto",
        "realtime_mode": "describe",
        "ocr_lang": "pt",
        "objects_max": 8,
        "min_brightness": 28,
        "min_contrast": 12,
        "min_sharpness": 18,
        "keep_alive": "5m",
        "max_pixels": 768,
        "caption_language": "en",
        "similarity": 0.82,
        "interval": 20,
        "local_interval": 30,
        "min_gap": 8,
    },
    "files": {
        "enabled": True,
        "roots": ["workspace"],
        "allow_write": True,
        "max_read_kb": 2048,
        "max_write_kb": 2048,
        "max_audio_mb": 60,
        "max_upload_mb": 25,
        "ocr": True,
        "max_ocr_pages": 8,
    },
    "learning": {"enabled": True, "auto_learn": True, "max_items": 200},
    "agent": {
        "enabled": True,
        "max_steps": 3,
        "allowed_permissions": ["read", "memory", "time", "routines"],
        "plan_timeout": 25.0,
        "confirmation_ttl": 120,
    },
    "routines": {"enabled": True, "check_interval": 15, "max_items": 100},
    "skills": {"enabled": True, "max_steps": 10, "max_inputs": 8, "max_versions": 20},
    "home": {
        "enabled": True,
        "allow_private": True,
        "allowlist": [],
        "require_confirmation": True,
        "confirmation_ttl": 60,
        "timeout": 3.0,
        "fake_device_url": "http://127.0.0.1:8791",
        "discovery_timeout": 2.0,
        "ble_allowlist": [],
    },
    "alexa": {
        "enabled": False,
        "provider": "alexapy",
        "email": "",
        "amazon_url": "amazon.com.br",
        "default_device": "",
        "timeout": 20.0,
        "local_port": 80,
        "local_ip": "",
        "local_expose": [],
    },
    "gaming": {
        "enabled": False,
        "bridge_port": 8781,
        "mode": "coach",
        "max_actions_per_minute": 30,
        "confirmation_ttl": 120,
    },
    "network": {
        "enabled": False,
        "host": "0.0.0.0",
        "https": False,
        "certfile": "data/certs/miko.pem",
        "keyfile": "data/certs/miko-key.pem",
        "hostname": "miko.local",
        "mdns": True,
        "allowed_hosts": [],
        "session_days": 30,
        "pairing_ttl": 300,
        "pairing_attempts": 5,
        "pairing_window": 300,
    },
    "offline": {
        "fallback": True,
        "force_local": False,
        "chain": ["cloud", "ollama", "local"],
        "cloud_cooldown": 60,
    },
    "local": {
        "profile": "leve",
        "ollama_url": "http://127.0.0.1:11434",
        "chat_model": "qwen2.5:3b",
        "num_ctx": 4096,
        "temperature": 0.6,
        "recent_turns": 6,
        "learnings_limit": 10,
        "embeddings": True,
        "embedding_model": "intfloat/multilingual-e5-small",
    },
    "memory": {
        "extract_every": 4,
        "recall_turns": 6,
        "recall_facts": 8,
        "recent_turns": 12,
        "relationship_limit": 8,
        "rolling_summary": True,
        "summary_keep_turns": 6,
        "summary_trigger_turns": 4,
        "summary_max_chars": 1400,
    },
    "proactive": {
        "enabled": False,
        "level": "leve",
        "quiet_start": "22:00",
        "quiet_end": "08:00",
        "max_per_day": 2,
        "min_gap_hours": 6,
        "open_loop_followup": True,
        "check_interval": 60,
    },
    "avatar": {
        "mode": "auto",
        "model": "",
        "zoom": 1.0,
        "offset_x": 0.0,
        "offset_y": 0.0,
        "focus": "face",
        "mouth_gain": 1.7,
        "expressions": {},
    },
}


def _deep_merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _pick(cls: type, data: dict[str, Any]) -> Any:
    """Cria o dataclass ignorando chaves extras (ex.: _readme) do settings.json."""
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in names})


def load_dotenv(path: Path | None = None) -> None:
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


@dataclass
class LLMConfig:
    provider: str = "openrouter"
    model: str = "openai/gpt-4o-mini"
    base_url: str = ""
    api_key_env: str = "OPENROUTER_API_KEY"
    temperature: float = 0.8
    max_tokens: int = 400
    num_ctx: int = 8192

    @property
    def api_key(self) -> str:
        return os.getenv(self.api_key_env, "").strip()


@dataclass
class TTSConfig:
    backend: str = "auto"
    voice: str = THALITA_VOICE
    rate: str = "+4%"
    pitch: str = "+8Hz"
    volume: str = "+0%"
    piper_bin: str = ""
    piper_model: str = ""
    kokoro_voice: str = "miko_final_c"
    kokoro_speed: float = 1.0
    sapi_voice: str = ""
    sapi_pitch: str = "0%"
    max_sentences: int = 12


@dataclass
class STTConfig:
    enabled: bool = True
    model: str = "small"
    language: str = "pt"
    compute_type: str = "int8"


@dataclass
class VisionConfig:
    enabled: bool = True
    provider: str = "auto"  # auto | cloud | local
    model: str = ""  # vazio = usa o mesmo modelo do chat (precisa aceitar imagem)
    local_model: str = "moondream"
    local_mode: str = "describe"  # describe | direct (futuro)
    mode: str = "auto"  # auto | describe | read | objects
    realtime_mode: str = "describe"
    ocr_lang: str = "pt"
    objects_max: int = 8
    min_brightness: float = 28.0
    min_contrast: float = 12.0
    min_sharpness: float = 18.0
    keep_alive: str = "5m"
    max_pixels: int = 768
    caption_language: str = "en"
    similarity: float = 0.82
    interval: int = 20  # segundos entre capturas no modo tempo real
    local_interval: int = 30  # intervalo sugerido quando a visão é local
    min_gap: int = 8  # intervalo mínimo entre comentários proativos


@dataclass
class FilesConfig:
    enabled: bool = True
    roots: list[str] = field(default_factory=lambda: ["workspace"])
    allow_write: bool = True
    max_read_kb: int = 2048
    max_write_kb: int = 2048
    max_audio_mb: int = 60
    max_upload_mb: int = 25
    ocr: bool = True
    max_ocr_pages: int = 8


@dataclass
class LearningConfig:
    enabled: bool = True
    auto_learn: bool = True
    max_items: int = 200


@dataclass
class AgentConfig:
    enabled: bool = True
    max_steps: int = 3
    allowed_permissions: list[str] = field(
        default_factory=lambda: ["read", "memory", "time", "routines"]
    )
    plan_timeout: float = 25.0
    confirmation_ttl: int = 120


@dataclass
class RoutinesConfig:
    enabled: bool = True
    check_interval: int = 15
    max_items: int = 100


@dataclass
class SkillsConfig:
    enabled: bool = True
    max_steps: int = 10
    max_inputs: int = 8
    max_versions: int = 20


@dataclass
class HomeConfig:
    enabled: bool = True
    allow_private: bool = True
    allowlist: list[str] = field(default_factory=list)
    require_confirmation: bool = True
    confirmation_ttl: int = 60
    timeout: float = 3.0
    fake_device_url: str = "http://127.0.0.1:8791"
    discovery_timeout: float = 2.0
    ble_allowlist: list[str] = field(default_factory=list)


@dataclass
class AlexaConfig:
    enabled: bool = False
    provider: str = "alexapy"
    email: str = ""
    amazon_url: str = "amazon.com.br"
    default_device: str = ""
    timeout: float = 20.0
    local_port: int = 80
    local_ip: str = ""
    local_expose: list[str] = field(default_factory=list)


@dataclass
class GamingConfig:
    enabled: bool = False
    bridge_port: int = 8781
    mode: str = "coach"
    max_actions_per_minute: int = 30
    confirmation_ttl: int = 120


@dataclass
class NetworkConfig:
    enabled: bool = False
    host: str = "0.0.0.0"
    https: bool = False
    certfile: str = "data/certs/miko.pem"
    keyfile: str = "data/certs/miko-key.pem"
    hostname: str = "miko.local"
    mdns: bool = True
    allowed_hosts: list[str] = field(default_factory=list)
    session_days: int = 30
    pairing_ttl: int = 300
    pairing_attempts: int = 5
    pairing_window: int = 300


@dataclass
class OfflineConfig:
    fallback: bool = True
    force_local: bool = False
    chain: list[str] = field(default_factory=lambda: ["cloud", "ollama", "local"])
    cloud_cooldown: int = 60


@dataclass
class LocalConfig:
    profile: str = "leve"
    ollama_url: str = "http://127.0.0.1:11434"
    chat_model: str = "qwen2.5:3b"
    num_ctx: int = 4096
    temperature: float = 0.6
    recent_turns: int = 6
    learnings_limit: int = 10
    embeddings: bool = True
    embedding_model: str = "intfloat/multilingual-e5-small"


@dataclass
class MemoryConfig:
    extract_every: int = 4
    recall_turns: int = 6
    recall_facts: int = 8
    recent_turns: int = 12
    relationship_limit: int = 8
    rolling_summary: bool = True
    summary_keep_turns: int = 6
    summary_trigger_turns: int = 4
    summary_max_chars: int = 1400


@dataclass
class ProactiveConfig:
    enabled: bool = False
    level: str = "leve"  # leve (só assuntos em aberto) | media (inclui check-in)
    quiet_start: str = "22:00"
    quiet_end: str = "08:00"
    max_per_day: int = 2
    min_gap_hours: int = 6
    open_loop_followup: bool = True
    check_interval: int = 60


@dataclass
class AvatarConfig:
    mode: str = "auto"  # auto | live2d | doll
    model: str = ""
    zoom: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0
    focus: str = "face"  # face | full
    mouth_gain: float = 1.7
    expressions: dict[str, str] = field(default_factory=dict)


@dataclass
class Settings:
    host: str = "127.0.0.1"
    port: int = 8780
    persona: str = "config/persona.md"
    llm: LLMConfig = field(default_factory=LLMConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    stt: STTConfig = field(default_factory=STTConfig)
    vision: VisionConfig = field(default_factory=VisionConfig)
    files: FilesConfig = field(default_factory=FilesConfig)
    learning: LearningConfig = field(default_factory=LearningConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    routines: RoutinesConfig = field(default_factory=RoutinesConfig)
    skills: SkillsConfig = field(default_factory=SkillsConfig)
    home: HomeConfig = field(default_factory=HomeConfig)
    alexa: AlexaConfig = field(default_factory=AlexaConfig)
    gaming: GamingConfig = field(default_factory=GamingConfig)
    network: NetworkConfig = field(default_factory=NetworkConfig)
    offline: OfflineConfig = field(default_factory=OfflineConfig)
    local: LocalConfig = field(default_factory=LocalConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    proactive: ProactiveConfig = field(default_factory=ProactiveConfig)
    avatar: AvatarConfig = field(default_factory=AvatarConfig)
    user: dict[str, str] = field(default_factory=lambda: {"name": "", "city": ""})

    @classmethod
    def load(cls) -> Settings:
        load_dotenv()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)

        if not SETTINGS_FILE.exists() and EXAMPLE_FILE.exists():
            SETTINGS_FILE.write_text(EXAMPLE_FILE.read_text(encoding="utf-8"), encoding="utf-8")

        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError as exc:
                raise SystemExit(f"settings.json inválido: {exc}") from exc

        merged = _deep_merge(DEFAULTS, raw)

        user = {"name": "", "city": ""}
        if USER_FILE.exists():
            try:
                user.update(json.loads(USER_FILE.read_text(encoding="utf-8-sig")))
            except json.JSONDecodeError:
                pass
        if isinstance(merged.get("user"), dict):
            user.update(merged["user"])

        tts_cfg = _pick(TTSConfig, merged["tts"])
        # Migração: a voz Multilingual da Thalita tem ataque áspero em frases
        # curtas; quem ainda estava nela passa para a padrão pt-BR.
        if tts_cfg.voice == LEGACY_THALITA_VOICE:
            tts_cfg.voice = THALITA_VOICE

        return cls(
            host=merged["host"],
            port=int(merged["port"]),
            persona=merged["persona"],
            llm=_pick(LLMConfig, merged["llm"]),
            tts=tts_cfg,
            stt=_pick(STTConfig, merged["stt"]),
            vision=_pick(VisionConfig, merged["vision"]),
            files=_pick(FilesConfig, merged["files"]),
            learning=_pick(LearningConfig, merged["learning"]),
            agent=_pick(AgentConfig, merged["agent"]),
            routines=_pick(RoutinesConfig, merged["routines"]),
            skills=_pick(SkillsConfig, merged["skills"]),
            home=_pick(HomeConfig, merged["home"]),
            alexa=_pick(AlexaConfig, merged["alexa"]),
            gaming=_pick(GamingConfig, merged["gaming"]),
            network=_pick(NetworkConfig, merged["network"]),
            offline=_pick(OfflineConfig, merged["offline"]),
            local=_pick(LocalConfig, merged["local"]),
            memory=_pick(MemoryConfig, merged["memory"]),
            proactive=_pick(ProactiveConfig, merged["proactive"]),
            avatar=_pick(AvatarConfig, merged["avatar"]),
            user=user,
        )

    def save_user(self, name: str, city: str) -> None:
        self.user = {"name": name.strip(), "city": city.strip()}
        USER_FILE.parent.mkdir(parents=True, exist_ok=True)
        USER_FILE.write_text(json.dumps(self.user, ensure_ascii=False, indent=2), encoding="utf-8")

    def save_offline(self, force_local: bool) -> None:
        """Persiste o modo local no settings.json sem perder as outras chaves."""
        self.offline.force_local = bool(force_local)
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("offline")
        if not isinstance(block, dict):
            block = {}
        block["force_local"] = bool(force_local)
        raw["offline"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def save_agent_permissions(self, permissions: list[str]) -> list[str]:
        """Persiste as permissões do agente (write/home entram como opt-in)."""
        allowed = {"read", "memory", "time", "routines", "write", "home", "game"}
        cleaned: list[str] = []
        for item in permissions or []:
            value = str(item).strip().lower()
            if value in allowed and value not in cleaned:
                cleaned.append(value)
        self.agent.allowed_permissions = cleaned
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("agent")
        if not isinstance(block, dict):
            block = {}
        block["allowed_permissions"] = cleaned
        raw["agent"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return cleaned

    def save_vision(
        self,
        *,
        provider: str | None = None,
        mode: str | None = None,
        ocr_lang: str | None = None,
        local_model: str | None = None,
    ) -> None:
        """Persiste provedor, modelo local, modo da câmera e idioma do OCR."""
        updates: dict[str, Any] = {}
        if provider in ("auto", "cloud", "local"):
            self.vision.provider = provider
            updates["provider"] = provider
        if mode in ("auto", "describe", "read", "objects"):
            self.vision.mode = mode
            updates["mode"] = mode
        if ocr_lang in ("pt", "en"):
            self.vision.ocr_lang = ocr_lang
            updates["ocr_lang"] = ocr_lang
        if isinstance(local_model, str) and local_model.strip():
            chosen = local_model.strip()
            self.vision.local_model = chosen
            updates["local_model"] = chosen
        if not updates:
            return
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("vision")
        if not isinstance(block, dict):
            block = {}
        block.update(updates)
        raw["vision"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def save_vision_provider(self, provider: str) -> None:
        """Persiste o provedor de visão (auto/cloud/local) no settings.json."""
        chosen = provider if provider in ("auto", "cloud", "local") else "auto"
        self.save_vision(provider=chosen)

    def save_avatar(
        self,
        *,
        mode: str,
        model: str,
        zoom: float,
        offset_x: float,
        offset_y: float,
        focus: str,
        mouth_gain: float,
        expressions: dict[str, str] | None = None,
    ) -> None:
        """Persiste o avatar e o enquadramento sem perder as outras chaves."""
        self.avatar.mode = mode if mode in ("auto", "live2d", "doll") else "auto"
        self.avatar.model = model.strip()
        self.avatar.zoom = round(min(6.0, max(1.0, float(zoom))), 2)
        self.avatar.offset_x = round(min(0.5, max(-0.5, float(offset_x))), 3)
        self.avatar.offset_y = round(min(0.9, max(-0.5, float(offset_y))), 3)
        self.avatar.focus = focus if focus in ("face", "full") else "face"
        self.avatar.mouth_gain = round(min(3.0, max(0.5, float(mouth_gain))), 2)
        self.avatar.expressions = {
            str(key): str(value) for key, value in (expressions or {}).items()
        }
        block = {
            "mode": self.avatar.mode,
            "model": self.avatar.model,
            "zoom": self.avatar.zoom,
            "offset_x": self.avatar.offset_x,
            "offset_y": self.avatar.offset_y,
            "focus": self.avatar.focus,
            "mouth_gain": self.avatar.mouth_gain,
            "expressions": self.avatar.expressions,
        }
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        raw["avatar"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def save_memory(self, *, rolling_summary: bool | None = None) -> None:
        """Persiste opções de memória (resumo rolante) sem perder o resto."""
        cfg = self.memory
        if rolling_summary is not None:
            cfg.rolling_summary = bool(rolling_summary)
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("memory")
        if not isinstance(block, dict):
            block = {}
        block["rolling_summary"] = bool(cfg.rolling_summary)
        raw["memory"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def save_proactive(
        self,
        *,
        enabled: bool | None = None,
        level: str | None = None,
        quiet_start: str | None = None,
        quiet_end: str | None = None,
        max_per_day: int | None = None,
        open_loop_followup: bool | None = None,
    ) -> None:
        """Persiste as opções de proatividade (opt-in) sem perder o resto."""
        cfg = self.proactive
        if enabled is not None:
            cfg.enabled = bool(enabled)
        if level is not None:
            cfg.level = level if level in ("leve", "media") else cfg.level
        for attr, value in (
            ("quiet_start", quiet_start),
            ("quiet_end", quiet_end),
        ):
            if value and re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", value.strip()):
                setattr(cfg, attr, value.strip())
        if max_per_day is not None:
            cfg.max_per_day = max(1, min(10, int(max_per_day)))
        if open_loop_followup is not None:
            cfg.open_loop_followup = bool(open_loop_followup)
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("proactive")
        if not isinstance(block, dict):
            block = {}
        block.update(
            {
                "enabled": cfg.enabled,
                "level": cfg.level,
                "quiet_start": cfg.quiet_start,
                "quiet_end": cfg.quiet_end,
                "max_per_day": cfg.max_per_day,
                "open_loop_followup": cfg.open_loop_followup,
            }
        )
        raw["proactive"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def save_tts(
        self, voice: str, rate: str, pitch: str, volume: str
    ) -> None:
        """Persiste um perfil de voz edge no settings.json."""
        self.tts.voice = voice
        self.tts.rate = rate
        self.tts.pitch = pitch
        self.tts.volume = volume
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("tts")
        if not isinstance(block, dict):
            block = {}
        block.update({"voice": voice, "rate": rate, "pitch": pitch, "volume": volume})
        raw["tts"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def save_tts_backend(self, backend: str) -> None:
        """Persiste o motor de voz sem perder as outras chaves de tts."""
        chosen = (
            backend
            if backend in ("auto", "edge", "piper", "kokoro", "sapi", "none")
            else "auto"
        )
        self.tts.backend = chosen
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("tts")
        if not isinstance(block, dict):
            block = {}
        block["backend"] = chosen
        raw["tts"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def save_tts_kokoro_voice(self, voice: str) -> None:
        """Persiste a voz pt-BR do Kokoro no settings.json."""
        self.tts.kokoro_voice = voice
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("tts")
        if not isinstance(block, dict):
            block = {}
        block["kokoro_voice"] = voice
        raw["tts"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def save_tts_piper_model(self, model: str) -> None:
        """Persiste a voz do Piper (nome do .onnx ou caminho) no settings.json."""
        self.tts.piper_model = model
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("tts")
        if not isinstance(block, dict):
            block = {}
        block["piper_model"] = model
        raw["tts"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def save_home_ble_allowlist(self, allowlist: list[str]) -> list[str]:
        """Persiste a allowlist BLE (UUIDs de serviços permitidos)."""
        cleaned = [str(item).strip() for item in allowlist if str(item).strip()]
        self.home.ble_allowlist = cleaned
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("home")
        if not isinstance(block, dict):
            block = {}
        block["ble_allowlist"] = cleaned
        raw["home"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return cleaned

    def save_alexa(
        self,
        *,
        enabled: bool | None = None,
        provider: str | None = None,
        email: str | None = None,
        amazon_url: str | None = None,
        default_device: str | None = None,
        local_port: int | None = None,
        local_ip: str | None = None,
        local_expose: list[str] | None = None,
    ) -> None:
        """Persiste a integração Echo/Alexa sem guardar senha nem tokens no JSON."""
        if enabled is not None:
            self.alexa.enabled = bool(enabled)
        if provider is not None:
            chosen = str(provider).strip().lower()
            if chosen not in ("alexapy", "local"):
                raise ValueError("Provedor Alexa inválido (use alexapy ou local).")
            self.alexa.provider = chosen
        if email is not None:
            cleaned = email.strip()
            if cleaned and not re.fullmatch(r"[^@\s/\\]+@[^@\s/\\]+", cleaned):
                raise ValueError("E-mail da Amazon inválido.")
            self.alexa.email = cleaned
        if amazon_url is not None:
            cleaned = amazon_url.strip().lower()
            cleaned = re.sub(r"^https?://", "", cleaned).rstrip("/")
            if not re.fullmatch(r"[a-z0-9.-]+", cleaned):
                raise ValueError("Domínio da Amazon inválido (ex.: amazon.com.br).")
            self.alexa.amazon_url = cleaned or "amazon.com.br"
        if default_device is not None:
            self.alexa.default_device = default_device.strip()[:120]
        if local_port is not None:
            try:
                port = int(local_port)
            except (TypeError, ValueError) as exc:
                raise ValueError("Porta da ponte local inv?lida (use 1 a 65535).") from exc
            if not 1 <= port <= 65535:
                raise ValueError("Porta da ponte local inv?lida (use 1 a 65535).")
            self.alexa.local_port = port
        if local_ip is not None:
            cleaned_ip = local_ip.strip()
            if cleaned_ip:
                try:
                    address = ipaddress.ip_address(cleaned_ip)
                except ValueError as exc:
                    raise ValueError("IP local da ponte inv?lido.") from exc
                if not (address.is_private or address.is_loopback or address.is_link_local):
                    raise ValueError("Use um IP privado/local para a ponte Hue.")
                cleaned_ip = str(address)
            self.alexa.local_ip = cleaned_ip
        if local_expose is not None:
            cleaned_expose: list[str] = []
            for item in local_expose:
                value = str(item or "").strip()
                if value and value not in cleaned_expose:
                    cleaned_expose.append(value)
            if len(cleaned_expose) > 64:
                raise ValueError("Exponha no m?ximo 64 aparelhos na ponte local.")
            self.alexa.local_expose = cleaned_expose
        block = {
            "enabled": self.alexa.enabled,
            "provider": self.alexa.provider,
            "email": self.alexa.email,
            "amazon_url": self.alexa.amazon_url,
            "default_device": self.alexa.default_device,
            "timeout": self.alexa.timeout,
            "local_port": self.alexa.local_port,
            "local_ip": self.alexa.local_ip,
            "local_expose": list(self.alexa.local_expose),
        }
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        existing = raw.get("alexa")
        if isinstance(existing, dict):
            merged = dict(existing)
            merged.update(block)
            block = merged
        raw["alexa"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def save_gaming(
        self,
        *,
        enabled: bool | None = None,
        mode: str | None = None,
        bridge_port: int | None = None,
        max_actions_per_minute: int | None = None,
        confirmation_ttl: int | None = None,
    ) -> None:
        """Persiste o bloco Modo Gaming sem guardar token (fica em data/gaming)."""
        if enabled is not None:
            self.gaming.enabled = bool(enabled)
        if mode is not None:
            chosen = str(mode).strip().lower()
            if chosen not in ("narrator", "coach", "copilot", "virtual_player"):
                raise ValueError(
                    "Modo Gaming inválido (use narrator, coach, copilot ou virtual_player)."
                )
            self.gaming.mode = chosen
        if bridge_port is not None:
            try:
                port = int(bridge_port)
            except (TypeError, ValueError) as exc:
                raise ValueError("Porta da ponte de jogos inválida (use 1 a 65535).") from exc
            if not 1 <= port <= 65535:
                raise ValueError("Porta da ponte de jogos inválida (use 1 a 65535).")
            self.gaming.bridge_port = port
        if max_actions_per_minute is not None:
            try:
                rate = int(max_actions_per_minute)
            except (TypeError, ValueError) as exc:
                raise ValueError("Limite de ações inválido (use 1 a 600).") from exc
            if not 1 <= rate <= 600:
                raise ValueError("Limite de ações inválido (use 1 a 600).")
            self.gaming.max_actions_per_minute = rate
        if confirmation_ttl is not None:
            try:
                ttl = int(confirmation_ttl)
            except (TypeError, ValueError) as exc:
                raise ValueError("TTL de confirmação inválido (use 10 a 3600 s).") from exc
            if not 10 <= ttl <= 3600:
                raise ValueError("TTL de confirmação inválido (use 10 a 3600 s).")
            self.gaming.confirmation_ttl = ttl
        block = {
            "enabled": self.gaming.enabled,
            "bridge_port": self.gaming.bridge_port,
            "mode": self.gaming.mode,
            "max_actions_per_minute": self.gaming.max_actions_per_minute,
            "confirmation_ttl": self.gaming.confirmation_ttl,
        }
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        existing = raw.get("gaming")
        if isinstance(existing, dict):
            merged = dict(existing)
            merged.update(block)
            block = merged
        raw["gaming"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    @property
    def bind_host(self) -> str:
        return self.network.host if self.network.enabled else self.host

    def save_network(
        self,
        *,
        enabled: bool,
        https: bool,
        certfile: str,
        keyfile: str,
        hostname: str,
        allowed_hosts: list[str] | None = None,
    ) -> None:
        """Persiste o bloco de rede sem perder as outras configurações."""
        self.network.enabled = bool(enabled)
        self.network.https = bool(https)
        self.network.certfile = certfile
        self.network.keyfile = keyfile
        self.network.hostname = hostname
        if allowed_hosts is not None:
            self.network.allowed_hosts = list(allowed_hosts)
        raw: dict[str, Any] = {}
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                raw = {}
        block = raw.get("network")
        if not isinstance(block, dict):
            block = {}
        block.update(
            {
                "enabled": self.network.enabled,
                "host": self.network.host,
                "https": self.network.https,
                "certfile": self.network.certfile,
                "keyfile": self.network.keyfile,
                "hostname": self.network.hostname,
                "allowed_hosts": self.network.allowed_hosts,
            }
        )
        raw["network"] = block
        SETTINGS_FILE.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def persona_text(self) -> str:
        path = ROOT / self.persona
        text = path.read_text(encoding="utf-8") if path.exists() else "Você é uma companheira amigável."
        return (
            text.replace("{user_name}", self.user.get("name") or "você")
            .replace("{city}", self.user.get("city") or "sua cidade")
            .replace("{persona_name}", "Miko")
        )


settings = Settings.load()
