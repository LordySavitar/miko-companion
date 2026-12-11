"""Cadeia de cérebros: nuvem → Ollama local → determinístico.

O `main` chama `stream`; se a nuvem falhar *antes* de emitir qualquer token, a
Miko tenta o Ollama; se ele também não estiver disponível, o erro sobe e o
`main` responde com a camada determinística (memória + ferramentas).
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from .config import Settings
from .llm import LLM, LLMError

log = logging.getLogger("miko.brain")

HEALTH_TTL = 20.0
OLLAMA_COOLDOWN = 30.0


class Brain:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.last_used: str | None = None
        self._cloud_down_until = 0.0
        self._ollama_down_until = 0.0
        self._health: tuple[float, dict[str, Any]] | None = None

    # -------------------------------------------------------------- estado

    @property
    def cloud_provider(self) -> str:
        return (self.settings.llm.provider or "").lower()

    def cloud_configured(self) -> bool:
        return self.cloud_provider in ("openrouter", "openai")

    def cloud_blocked(self) -> bool:
        if not self.cloud_configured():
            return True
        if not self.settings.llm.api_key:
            return True
        return time.monotonic() < self._cloud_down_until

    def ollama_model(self) -> str:
        if self.cloud_provider == "ollama":
            return (self.settings.llm.model or "").strip()
        return (self.settings.local.chat_model or "").strip()

    def steps(self) -> list[str]:
        if self.settings.offline.force_local:
            return []
        chain = [step for step in (self.settings.offline.chain or [])]
        steps: list[str] = []
        if "cloud" in chain and self.cloud_configured():
            steps.append("cloud")
        if "ollama" in chain and self.ollama_model():
            steps.append("ollama")
        return steps

    def cooldowns(self) -> dict[str, int]:
        now = time.monotonic()
        return {
            "cloud": max(0, int(self._cloud_down_until - now)),
            "ollama": max(0, int(self._ollama_down_until - now)),
        }

    def reset_cooldowns(self) -> None:
        self._cloud_down_until = 0.0
        self._ollama_down_until = 0.0
        self._health = None

    # -------------------------------------------------------------- saúde

    def _model_present(self, info: dict[str, Any], model: str) -> bool:
        if not model:
            return False
        names = [str(name).lower() for name in info.get("models") or []]
        wanted = model.lower()
        short = wanted.split(":")[0]
        for name in names:
            if name == wanted or name == wanted + ":latest" or name.split(":")[0] == short:
                return True
        return False

    async def ollama_health(self, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        if not force and self._health and now - self._health[0] < HEALTH_TTL:
            return self._health[1]
        url = (self.settings.local.ollama_url or "http://127.0.0.1:11434").rstrip("/")
        info: dict[str, Any] = {
            "url": url,
            "running": False,
            "models": [],
            "error": None,
        }
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(1.5)) as client:
                response = await client.get(url + "/api/tags")
                if response.status_code == 200:
                    data = response.json()
                    info["running"] = True
                    info["models"] = [
                        item.get("name", "")
                        for item in data.get("models", [])
                        if isinstance(item, dict)
                    ]
                else:
                    info["error"] = f"HTTP {response.status_code}"
        except Exception as exc:  # noqa: BLE001 - indisponível é estado normal
            info["error"] = str(exc)
        self._health = (now, info)
        return info

    async def planned(self, force: bool = False) -> str:
        """Qual cérebro responderia agora (sem carregar modelo)."""
        if self.settings.offline.force_local:
            return "local"
        steps = self.steps()
        if "cloud" in steps and not self.cloud_blocked():
            return "cloud"
        if "ollama" in steps and not (time.monotonic() < self._ollama_down_until):
            info = await self.ollama_health(force=force)
            if info["running"] and self._model_present(info, self.ollama_model()):
                return "ollama"
        return "local"

    # ------------------------------------------------------------- geração

    async def stream(
        self,
        messages: list[dict[str, object]],
        cloud: LLM,
        usage: dict[str, object] | None = None,
        model: str | None = None,
        image: bool = False,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        self.last_used = None
        effective = cloud
        if max_tokens and hasattr(cloud, "with_config"):
            effective = cloud.with_config(max_tokens=max_tokens)

        # Visão continua exclusivamente na nuvem (modelo multimodal).
        if image:
            self.last_used = "cloud"
            async for piece in effective.stream(messages, usage, model=model):
                yield piece
            return

        errors: list[str] = []
        for step in self.steps():
            if step == "cloud":
                if self.cloud_blocked():
                    continue
                emitted = False
                self.last_used = "cloud"
                try:
                    async for piece in effective.stream(messages, usage, model=model):
                        emitted = True
                        yield piece
                    self.last_used = "cloud"
                    return
                except LLMError as exc:
                    if emitted:
                        raise
                    self.last_used = None
                    errors.append(str(exc))
                    self._cloud_down_until = time.monotonic() + max(
                        5, int(self.settings.offline.cloud_cooldown)
                    )
                    log.warning("nuvem falhou antes do primeiro token: %s", exc)
                    continue

            # ------------------------------------------------------ Ollama
            if time.monotonic() < self._ollama_down_until:
                continue
            info = await self.ollama_health()
            chosen = self.ollama_model()
            if not info["running"]:
                self._ollama_down_until = time.monotonic() + OLLAMA_COOLDOWN
                continue
            if not self._model_present(info, chosen):
                errors.append(
                    f"Ollama está rodando, mas o modelo '{chosen}' não está instalado."
                )
                self._ollama_down_until = time.monotonic() + OLLAMA_COOLDOWN
                continue
            local = cloud.with_config(
                provider="ollama",
                model=chosen,
                base_url=self.settings.local.ollama_url,
                num_ctx=self.settings.local.num_ctx,
                temperature=self.settings.local.temperature,
                max_tokens=max_tokens,
            )
            emitted = False
            self.last_used = "ollama"
            try:
                async for piece in local.stream(messages, usage, model=None):
                    emitted = True
                    yield piece
                self.last_used = "ollama"
                return
            except LLMError as exc:
                if emitted:
                    raise
                self.last_used = None
                errors.append(str(exc))
                self._ollama_down_until = time.monotonic() + OLLAMA_COOLDOWN
                log.warning("Ollama falhou antes do primeiro token: %s", exc)
                continue

        self.last_used = "local"
        raise LLMError("; ".join(errors) or "Nenhum cérebro disponível no momento.")

    async def warmup(self) -> dict[str, Any]:
        info = await self.ollama_health(force=True)
        if not info["running"]:
            raise LLMError(
                "O Ollama não está rodando. Instale/inicie em https://ollama.com/download "
                "e rode de novo."
            )
        model = self.ollama_model()
        if not self._model_present(info, model):
            raise LLMError(
                f"O modelo '{model}' não está instalado. Use o botão 'Baixar base local'."
            )
        url = info["url"] + "/api/generate"
        payload = {
            "model": model,
            "prompt": "oi",
            "stream": False,
            "keep_alive": "30m",
            "options": {"num_ctx": self.settings.local.num_ctx, "num_predict": 1},
        }
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=3)) as client:
                response = await client.post(url, json=payload)
                if response.status_code >= 400:
                    raise LLMError(
                        f"Ollama respondeu {response.status_code}: {response.text[:200]}"
                    )
        except httpx.HTTPError as exc:
            raise LLMError(f"Falha ao aquecer o modelo local: {exc}") from exc
        self.reset_cooldowns()
        return {
            "ok": True,
            "model": model,
            "seconds": round(time.monotonic() - started, 1),
        }
