"""Provedores de LLM: OpenRouter, Ollama e qualquer API OpenAI-compatível."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator
from dataclasses import replace

import httpx

from .config import LLMConfig, Settings

log = logging.getLogger("miko.llm")

DEFAULT_BASES = {
    "openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
    "ollama": "http://127.0.0.1:11434",
}


class LLMError(RuntimeError):
    pass


class LLM:
    def __init__(self, settings: Settings, cfg: LLMConfig | None = None) -> None:
        self.settings = settings
        self.cfg = cfg or settings.llm

    def with_config(
        self,
        *,
        provider: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        num_ctx: int | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLM:
        """Cria um clone com outro provedor/modelo sem mexer nas configurações globais."""
        changes: dict[str, object] = {}
        if provider is not None:
            changes["provider"] = provider
        if model is not None:
            changes["model"] = model
        if base_url is not None:
            changes["base_url"] = base_url
        if num_ctx is not None:
            changes["num_ctx"] = num_ctx
        if temperature is not None:
            changes["temperature"] = temperature
        if max_tokens is not None:
            changes["max_tokens"] = max_tokens
        return LLM(self.settings, replace(self.cfg, **changes))

    @property
    def provider(self) -> str:
        return (self.cfg.provider or "openrouter").lower()

    @property
    def vision_model(self) -> str:
        """Modelo usado quando há imagem; vazio = mesmo modelo do chat."""
        return (self.settings.vision.model or self.cfg.model).strip() or self.cfg.model

    def _base(self) -> str:
        base = (self.cfg.base_url or DEFAULT_BASES.get(self.provider, "")).rstrip("/")
        if not base:
            raise LLMError(f"base_url não configurada para o provedor '{self.provider}'.")
        return base

    def _headers(self) -> dict[str, str]:
        if self.provider == "ollama":
            return {}
        key = self.cfg.api_key
        if not key:
            raise LLMError(
                f"Sem chave de API: defina {self.cfg.api_key_env} no arquivo .env "
                "(para OpenRouter: https://openrouter.ai/keys)."
            )
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        if self.provider == "openrouter":
            headers["HTTP-Referer"] = "http://127.0.0.1"
            headers["X-Title"] = "Miko"
        return headers

    def describe(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "model": self.cfg.model,
            "vision_model": self.vision_model,
            "vision": self.settings.vision.enabled,
        }

    async def stream(
        self,
        messages: list[dict[str, object]],
        usage: dict[str, object] | None = None,
        model: str | None = None,
    ) -> AsyncIterator[str]:
        """Gera a resposta em pedaços e, ao final, preenche `usage` com os tokens."""
        if self.provider == "ollama":
            async for chunk in self._stream_ollama(messages, usage, model):
                yield chunk
        else:
            async for chunk in self._stream_openai(messages, usage, model):
                yield chunk

    async def _stream_openai(
        self,
        messages: list[dict[str, object]],
        usage: dict[str, object] | None = None,
        model: str | None = None,
    ) -> AsyncIterator[str]:
        url = self._base() + "/chat/completions"
        payload = {
            "model": model or self.cfg.model,
            "messages": messages,
            "stream": True,
            "temperature": self.cfg.temperature,
            "max_tokens": self.cfg.max_tokens,
        }
        timeout = httpx.Timeout(connect=15, read=300, write=30, pool=15)
        reported: dict[str, object] | None = None
        chars = 0
        for attempt in range(2):
            body = dict(payload)
            if self.provider == "openrouter":
                # O openrouter/auto pode escolher um modelo de raciocínio e
                # gastar todo o max_tokens "pensando", devolvendo texto vazio.
                body["reasoning"] = {"effort": "low"}
            if attempt == 0:
                # OpenAI/OpenRouter devolvem o usage no último chunk quando pedimos.
                body["stream_options"] = {"include_usage": True}
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    async with client.stream(
                        "POST", url, json=body, headers=self._headers()
                    ) as resp:
                        if resp.status_code >= 400:
                            text = (await resp.aread()).decode("utf-8", "replace")
                            # Compatibilidade: alguns servidores não conhecem stream_options.
                            if (
                                attempt == 0
                                and resp.status_code in (400, 422)
                                and "stream_options" in text.lower()
                            ):
                                log.debug("servidor recusou stream_options; repetindo sem ele")
                                continue
                            raise LLMError(_friendly_error(resp.status_code, text))
                        async for line in resp.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if not data or data == "[DONE]":
                                continue
                            try:
                                event = json.loads(data)
                            except json.JSONDecodeError:
                                continue
                            found = _tokens_from_usage(event.get("usage"))
                            if found:
                                reported = found
                            choices = event.get("choices") or []
                            if not choices:
                                continue
                            delta = choices[0].get("delta") or {}
                            piece = delta.get("content")
                            if piece:
                                chars += len(piece)
                                yield piece
                        break
            except httpx.HTTPError as exc:
                raise LLMError(f"Falha de rede ao chamar {url}: {exc}") from exc
        if usage is not None:
            usage.update(reported or estimate_usage(messages, chars))

    async def _stream_ollama(
        self,
        messages: list[dict[str, object]],
        usage: dict[str, object] | None = None,
        model: str | None = None,
    ) -> AsyncIterator[str]:
        url = self._base() + "/api/chat"
        chosen = model or self.cfg.model
        payload = {
            "model": chosen,
            "messages": _for_ollama(messages),
            "stream": True,
            "options": {
                "temperature": self.cfg.temperature,
                "num_predict": self.cfg.max_tokens,
                "num_ctx": self.cfg.num_ctx,
            },
        }
        timeout = httpx.Timeout(connect=3, read=300, write=30, pool=10)
        reported: dict[str, object] | None = None
        chars = 0
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream("POST", url, json=payload) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        raise LLMError(
                            f"Ollama respondeu {resp.status_code}: {body[:300]}. "
                            f"O modelo '{chosen}' está instalado? (ollama pull {chosen})"
                        )
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if event.get("error"):
                            raise LLMError(f"Ollama: {event['error']}")
                        if event.get("done"):
                            prompt = event.get("prompt_eval_count") or 0
                            completion = event.get("eval_count") or 0
                            if prompt or completion:
                                reported = {
                                    "prompt": int(prompt),
                                    "completion": int(completion),
                                    "cost": None,
                                    "estimated": False,
                                }
                        piece = (event.get("message") or {}).get("content")
                        if piece:
                            chars += len(piece)
                            yield piece
        except httpx.HTTPError as exc:
            raise LLMError(
                f"Não consegui falar com o Ollama em {url}. Ele está rodando? ({exc})"
            ) from exc
        if usage is not None:
            usage.update(reported or estimate_usage(messages, chars))

    async def complete(
        self,
        messages: list[dict[str, object]],
        usage: dict[str, object] | None = None,
        model: str | None = None,
    ) -> str:
        parts: list[str] = []
        async for piece in self.stream(messages, usage, model):
            parts.append(piece)
        return "".join(parts)

    # ------------------------------------------------------------- ferramentas

    def _chat_url(self) -> str:
        return self._base() + ("/api/chat" if self.provider == "ollama" else "/chat/completions")

    async def _post_json(
        self, payload: dict[str, object], timeout: float = 60.0
    ) -> dict[str, object]:
        url = self._chat_url()
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(timeout, connect=10)
            ) as client:
                response = await client.post(url, json=payload, headers=self._headers())
                if response.status_code >= 400:
                    raise LLMError(_friendly_error(response.status_code, response.text))
                return response.json() or {}
        except httpx.HTTPError as exc:
            raise LLMError(f"Falha de rede ao chamar {url}: {exc}") from exc

    def plan_payload(
        self, messages: list[dict[str, object]], tools: list[dict[str, object]]
    ) -> dict[str, object]:
        if self.provider == "ollama":
            return {
                "model": self.cfg.model,
                "messages": _for_ollama(messages),
                "stream": False,
                "tools": tools,
                "options": {
                    "temperature": 0.1,
                    "num_predict": 700,
                    "num_ctx": self.cfg.num_ctx,
                },
            }
        payload: dict[str, object] = {
            "model": self.cfg.model,
            "messages": messages,
            "stream": False,
            "temperature": 0.1,
            "max_tokens": 700,
            "tools": tools,
            "tool_choice": "auto",
        }
        if self.provider == "openrouter":
            payload["reasoning"] = {"effort": "low"}
        return payload

    @staticmethod
    def _normalize_calls(raw_calls: object) -> list[dict[str, object]]:
        calls: list[dict[str, object]] = []
        if not isinstance(raw_calls, list):
            return calls
        for call in raw_calls:
            if not isinstance(call, dict):
                continue
            function = call.get("function") or {}
            if not isinstance(function, dict):
                continue
            name = str(function.get("name") or "").strip()
            if not name:
                continue
            arguments = function.get("arguments")
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments or "{}")
                except json.JSONDecodeError:
                    arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            calls.append({"name": name, "args": arguments})
        return calls

    async def plan(
        self,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]],
        usage: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Chama o modelo uma vez com tools e devolve calls/content/usage."""
        data = await self._post_json(self.plan_payload(messages, tools), timeout=60)
        if self.provider == "ollama":
            message = data.get("message") or {}
            content = str(message.get("content") or "")
            calls = self._normalize_calls(message.get("tool_calls"))
            prompt = int(data.get("prompt_eval_count") or 0)
            completion = int(data.get("eval_count") or 0)
            found = (
                {
                    "prompt": prompt,
                    "completion": completion,
                    "cost": None,
                    "estimated": False,
                }
                if prompt or completion
                else None
            )
        else:
            choices = data.get("choices") or []
            message = (choices[0].get("message") if choices else {}) or {}
            content = str(message.get("content") or "")
            calls = self._normalize_calls(message.get("tool_calls"))
            found = _tokens_from_usage(data.get("usage"))
        if usage is not None:
            usage.update(found or estimate_usage(messages, len(content)))
        return {"calls": calls, "content": content, "usage": usage}

    async def complete_json(
        self,
        messages: list[dict[str, object]],
        usage: dict[str, object] | None = None,
        schema: dict[str, object] | None = None,
    ) -> dict[str, object] | None:
        """Resposta JSON não-streaming, para o planejador e extrações."""
        if self.provider == "ollama":
            payload: dict[str, object] = {
                "model": self.cfg.model,
                "messages": _for_ollama(messages),
                "stream": False,
                "format": schema or "json",
                "options": {
                    "temperature": 0.1,
                    "num_predict": 700,
                    "num_ctx": self.cfg.num_ctx,
                },
            }
        else:
            payload = {
                "model": self.cfg.model,
                "messages": messages,
                "stream": False,
                "temperature": 0.1,
                "max_tokens": 700,
                "response_format": {"type": "json_object"},
            }
            if self.provider == "openrouter":
                payload["reasoning"] = {"effort": "low"}
        data = await self._post_json(payload, timeout=60)
        if self.provider == "ollama":
            message = data.get("message") or {}
            content = str(message.get("content") or "")
            prompt = int(data.get("prompt_eval_count") or 0)
            completion = int(data.get("eval_count") or 0)
            found = (
                {
                    "prompt": prompt,
                    "completion": completion,
                    "cost": None,
                    "estimated": False,
                }
                if prompt or completion
                else None
            )
        else:
            choices = data.get("choices") or []
            message = (choices[0].get("message") if choices else {}) or {}
            content = str(message.get("content") or "")
            found = _tokens_from_usage(data.get("usage"))
        if usage is not None:
            usage.update(found or estimate_usage(messages, len(content)))
        return _parse_json_object(content)


def _for_ollama(messages: list[dict[str, object]]) -> list[dict[str, object]]:
    """Converte o formato multimodal da OpenAI para o formato do Ollama."""
    out: list[dict[str, object]] = []
    for message in messages:
        content = message.get("content")
        if not isinstance(content, list):
            out.append(message)
            continue
        texts: list[str] = []
        images: list[str] = []
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                texts.append(str(part.get("text") or ""))
            elif part.get("type") == "image_url":
                url = str((part.get("image_url") or {}).get("url") or "")
                if "," in url:
                    url = url.split(",", 1)[1]
                if url:
                    images.append(url)
        converted: dict[str, object] = {
            "role": message.get("role", "user"),
            "content": "\n".join(texts),
        }
        if images:
            converted["images"] = images
        out.append(converted)
    return out


def _tokens_from_usage(usage: object) -> dict[str, object] | None:
    """Normaliza o objeto usage do provedor (OpenRouter, OpenAI, etc.)."""
    if not isinstance(usage, dict):
        return None
    prompt = usage.get("prompt_tokens", usage.get("input_tokens")) or 0
    completion = usage.get("completion_tokens", usage.get("output_tokens")) or 0
    if not prompt and not completion:
        return None
    cost = usage.get("cost", usage.get("total_cost"))
    return {
        "prompt": int(prompt),
        "completion": int(completion),
        "cost": float(cost) if isinstance(cost, (int, float)) else None,
        "estimated": False,
    }


def estimate_usage(
    messages: list[dict[str, object]], completion_chars: int
) -> dict[str, object]:
    """Aproximação (~4 caracteres por token) para provedores que não informam usage."""
    prompt_chars = 0
    images = 0
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            prompt_chars += len(content)
        elif isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    prompt_chars += len(str(part.get("text") or ""))
                elif part.get("type") == "image_url":
                    images += 1
    # uma imagem custa muitas centenas de tokens; 1000 é uma aproximação honesta
    return {
        "prompt": max(1, prompt_chars // 4 + images * 1000),
        "completion": max(0, completion_chars // 4),
        "cost": None,
        "estimated": True,
    }


def _parse_json_object(content: str) -> dict[str, object] | None:
    text = (content or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return data if isinstance(data, dict) else None


def _friendly_error(status: int, body: str) -> str:
    snippet = body.strip()[:400]
    if status in (401, 403):
        return "Chave de API recusada. Confira a chave no .env e se a conta tem créditos."
    if status == 402:
        return "Sem créditos no provedor. Adicione crédito (OpenRouter é pré-pago)."
    if status == 404:
        return f"Modelo ou endereço não encontrado: {snippet}"
    if status == 429:
        return "Limite de requisições atingido. Tente de novo em instantes."
    return f"Provedor respondeu {status}: {snippet}"
