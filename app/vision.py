"""Visão local: Moondream descreve a câmera e o cérebro normal responde.

O Moondream tem contexto pequeno (2K) e é mais forte em inglês, então ele recebe
apenas a imagem + um prompt curto de descrição. A legenda volta para o fluxo
normal do chat, que mantém persona, memória e português.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import Settings

log = logging.getLogger("miko.vision")

HEALTH_TTL = 20.0

CAPTION_PROMPT_EN = (
    "Describe this image briefly. "
    "Mention people, objects, clothing, setting and facial expression if visible."
)
CAPTION_PROMPT_PT = (
    "Describe this image briefly in Portuguese. "
    "Mention people, objects, clothing, setting and facial expression if visible."
)

STOPWORDS = {
    "a", "o", "as", "os", "de", "do", "da", "dos", "das", "um", "uma", "uns", "umas",
    "e", "em", "no", "na", "nos", "nas", "com", "por", "para", "que", "se", "ao",
    "the", "and", "with", "from", "this", "that", "there", "are", "is", "was", "were",
    "his", "her", "their", "its", "has", "have", "had", "very", "some", "any",
}


class VisionError(RuntimeError):
    """Visão local indisponível ou falhou (mensagem amigável)."""


@dataclass
class Caption:
    text: str
    engine: str
    model: str
    usage: dict[str, Any] = field(default_factory=dict)


class Vision:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.cfg = settings.vision
        self._health: tuple[float, dict[str, Any]] | None = None

    @property
    def provider(self) -> str:
        return (self.cfg.provider or "auto").lower()

    # ------------------------------------------------------------- decisão

    def plan(self, *, cloud_blocked: bool, offline: bool) -> str:
        """Retorna 'cloud', 'local' ou 'off' para o turno com imagem."""
        if not self.cfg.enabled:
            return "off"
        if self.provider == "cloud":
            return "cloud"
        if self.provider == "local":
            return "local"
        # auto: nuvem primeiro; local quando a nuvem está bloqueada/offline
        return "local" if (offline or cloud_blocked) else "cloud"

    # -------------------------------------------------------------- saúde

    async def local_status(self, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        if not force and self._health and now - self._health[0] < HEALTH_TTL:
            return self._health[1]
        url = (self.settings.local.ollama_url or "http://127.0.0.1:11434").rstrip("/")
        info: dict[str, Any] = {
            "url": url,
            "running": False,
            "models": [],
            "installed": False,
            "error": None,
        }
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(1.5)) as client:
                response = await client.get(url + "/api/tags")
                if response.status_code == 200:
                    info["running"] = True
                    info["models"] = [
                        str(item.get("name") or "")
                        for item in (response.json() or {}).get("models", [])
                        if isinstance(item, dict)
                    ]
                else:
                    info["error"] = f"HTTP {response.status_code}"
        except Exception as exc:  # noqa: BLE001 - indisponível é estado normal
            info["error"] = str(exc)
        wanted = (self.cfg.local_model or "").lower()
        info["installed"] = any(
            name.lower() == wanted
            or name.lower() == wanted + ":latest"
            or name.lower().split(":")[0] == wanted.split(":")[0]
            for name in info["models"]
        )
        self._health = (now, info)
        return info

    async def available_local(self, force: bool = False) -> bool:
        info = await self.local_status(force=force)
        return bool(info["running"] and info["installed"])

    async def status(self) -> dict[str, Any]:
        info = await self.local_status()
        return {
            "enabled": bool(self.cfg.enabled),
            "provider": self.provider,
            "model": self.cfg.local_model,
            "installed": bool(info.get("installed")),
            "running": bool(info.get("running")),
            "local_mode": self.cfg.local_mode,
            "caption_language": self.cfg.caption_language,
            "similarity": self.cfg.similarity,
            "interval": (
                self.cfg.local_interval if self.provider == "local" else self.cfg.interval
            ),
            "error": info.get("error"),
        }

    # ------------------------------------------------------------- legenda

    def _prompt(self) -> str:
        return (
            CAPTION_PROMPT_PT
            if (self.cfg.caption_language or "en").lower().startswith("pt")
            else CAPTION_PROMPT_EN
        )

    def _image_base64(self, image: str) -> str:
        data = (image or "").strip()
        if not data.startswith("data:image/") or "," not in data:
            raise VisionError("Imagem inválida.")
        payload = data.split(",", 1)[1]
        if not payload:
            raise VisionError("Imagem vazia.")
        return payload

    async def caption(self, image: str) -> Caption:
        info = await self.local_status()
        if not info["running"]:
            raise VisionError("O Ollama não está rodando para a visão local.")
        if not info["installed"]:
            raise VisionError(
                f"O modelo de visão '{self.cfg.local_model}' não está instalado."
            )
        payload = {
            "model": self.cfg.local_model,
            "messages": [
                {
                    "role": "user",
                    "content": self._prompt(),
                    "images": [self._image_base64(image)],
                }
            ],
            "stream": False,
            "keep_alive": self.cfg.keep_alive or "5m",
            "options": {
                "temperature": 0.2,
                "num_predict": 120,
                "num_ctx": 2048,
            },
        }
        text = ""
        for attempt in range(2):
            if attempt == 1:
                # Alguns prompts deixam o Moondream em silêncio; tenta a
                # formulação em inglês antes de desistir.
                payload["messages"][0]["content"] = CAPTION_PROMPT_EN
            data = await self._post_chat(payload)
            text = str((data.get("message") or {}).get("content") or "").strip()
            if text:
                break
        if not text:
            raise VisionError("O modelo de visão não descreveu a imagem.")
        usage = {
            "prompt": int(data.get("prompt_eval_count") or 0),
            "completion": int(data.get("eval_count") or 0),
            "cost": None,
            "estimated": False,
        }
        if not usage["prompt"] and not usage["completion"]:
            usage = {}
        return Caption(text=text, engine="local", model=self.cfg.local_model, usage=usage)

    async def _post_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = (self.settings.local.ollama_url or "http://127.0.0.1:11434").rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=3)) as client:
                response = await client.post(url + "/api/chat", json=payload)
                if response.status_code >= 400:
                    raise VisionError(
                        f"Ollama respondeu {response.status_code}: {response.text[:200]}"
                    )
                return response.json() or {}
        except httpx.HTTPError as exc:
            raise VisionError(f"Falha ao falar com o Ollama: {exc}") from exc

    async def warmup(self) -> dict[str, Any]:
        info = await self.local_status(force=True)
        if not info["running"]:
            raise VisionError("O Ollama não está rodando.")
        if not info["installed"]:
            raise VisionError(
                f"Instale o modelo de visão '{self.cfg.local_model}' primeiro."
            )
        url = info["url"] + "/api/generate"
        payload = {
            "model": self.cfg.local_model,
            "prompt": "",
            "stream": False,
            "keep_alive": self.cfg.keep_alive or "5m",
        }
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=3)) as client:
                response = await client.post(url, json=payload)
                if response.status_code >= 400:
                    raise VisionError(
                        f"Ollama respondeu {response.status_code}: {response.text[:200]}"
                    )
        except httpx.HTTPError as exc:
            raise VisionError(f"Falha ao aquecer a visão local: {exc}") from exc
        self._health = None
        return {
            "ok": True,
            "model": self.cfg.local_model,
            "seconds": round(time.monotonic() - started, 1),
        }

    # ----------------------------------------------------------- comparação

    @staticmethod
    def _tokens(text: str) -> set[str]:
        words = re.findall(r"[a-zà-ÿ0-9]{3,}", (text or "").lower())
        return {word for word in words if word not in STOPWORDS}

    def similarity(self, a: str, b: str) -> float:
        left = self._tokens(a)
        right = self._tokens(b)
        if not left or not right:
            return 0.0
        # Coeficiente de sobreposição: uma legenda que é subconjunto da outra
        # (comum quando a câmera acrescenta detalhes) conta como igual.
        return len(left & right) / min(len(left), len(right))

    def is_similar(self, previous: str | None, current: str) -> bool:
        if not previous:
            return False
        return self.similarity(previous, current) >= float(self.cfg.similarity)

    # ------------------------------------------------------------- contexto

    def context_block(self, caption: str) -> str:
        return (
            "[Visão local — descrição objetiva da câmera]\n"
            f"{caption}\n"
            "[Fim da descrição]\n"
            "Use a descrição para responder como Miko; se ele mostrou um objeto, roupa ou "
            "expressão, opine de forma natural e carinhosa. Não invente além dela e nunca "
            "diga que não consegue ver quando a descrição estiver presente."
        )

    def user_note(self, caption: str) -> str:
        return (
            "\n\n[Visão local — você acabou de olhar pela câmera]\n"
            f"{caption}\n"
            "Responda à pergunta usando essa descrição. Se ele mostrou um objeto, roupa ou "
            "expressão, comente de forma natural e carinhosa. Não diga que não vê nada."
        )

    def proactive_message(self, previous: str | None, caption: str) -> str:
        before = previous or "(primeira olhada)"
        return (
            "[Modo tempo real — visão local]\n"
            f"Descrição anterior: {before}\n"
            f"Descrição atual: {caption}\n"
            "Se houver algo novo, uma mudança de expressão ou emoção que valha um comentário, "
            "diga UMA frase curta e natural, em português, como Miko. "
            "Se nada mudou ou não vale a pena interromper, responda exatamente [silêncio]."
        )
