"""Visão local: Moondream descreve a câmera e o cérebro normal responde.

O Moondream tem contexto pequeno (2K) e é mais forte em inglês, então ele recebe
apenas a imagem + um prompt curto de descrição. A legenda volta para o fluxo
normal do chat, que mantém persona, memória e português.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from . import ocr
from .config import Settings

log = logging.getLogger("miko.vision")

HEALTH_TTL = 20.0

CAPTION_PROMPT_EN = (
    "Describe this image briefly. "
    "Mention people, objects, clothing, setting and facial expression if visible. "
    "Only describe what you can clearly see. If the image is dark, blurry, or "
    "you are unsure, say that you cannot see clearly instead of guessing."
)
CAPTION_PROMPT_PT = (
    "Describe this image briefly in Portuguese. "
    "Mention people, objects, clothing, setting and facial expression if visible. "
    "Descreva apenas o que consegue ver claramente. Se a imagem estiver escura, "
    "desfocada ou você não tiver certeza, diga que não consegue ver bem em vez de adivinhar."
)
OBJECTS_PROMPT = (
    "List only the objects you can clearly see in this image, as a comma-separated "
    "list in English. Use short names, up to 8 items. Do not describe. "
    "If the image is dark, blurry, or you are unsure, return an empty list. "
    "Do not guess. Example: person, table, cup, laptop, chair."
)

# Moondream responde melhor em inglês; traduzimos os rótulos mais comuns.
OBJECTS_PT = {
    "person": "pessoa",
    "people": "pessoas",
    "man": "homem",
    "woman": "mulher",
    "child": "criança",
    "face": "rosto",
    "hand": "mão",
    "dog": "cachorro",
    "cat": "gato",
    "bird": "pássaro",
    "cup": "xícara",
    "urn": "xícara",
    "mug": "caneca",
    "glass": "copo",
    "bottle": "garrafa",
    "spoon": "colher",
    "fork": "garfo",
    "knife": "faca",
    "plate": "prato",
    "bowl": "tigela",
    "saucer": "pires",
    "table": "mesa",
    "chair": "cadeira",
    "sofa": "sofá",
    "couch": "sofá",
    "bed": "cama",
    "door": "porta",
    "window": "janela",
    "laptop": "notebook",
    "computer": "computador",
    "keyboard": "teclado",
    "mouse": "mouse",
    "phone": "celular",
    "tv": "televisão",
    "book": "livro",
    "paper": "papel",
    "pen": "caneta",
    "pencil": "lápis",
    "bag": "bolsa",
    "backpack": "mochila",
    "car": "carro",
    "bicycle": "bicicleta",
    "bike": "bicicleta",
    "food": "comida",
    "cake": "bolo",
    "bread": "pão",
    "apple": "maçã",
    "banana": "banana",
    "coffee": "café",
    "tea": "chá",
    "water": "água",
    "plant": "planta",
    "flower": "flor",
    "tree": "árvore",
    "sky": "céu",
    "building": "prédio",
    "street": "rua",
    "sign": "placa",
    "text": "texto",
    "screen": "tela",
    "wall": "parede",
    "floor": "chão",
    "urn of coffee": "xícara de café",
    "cup of coffee": "xícara de café",
}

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


@dataclass
class VisionResult:
    caption: str = ""
    text: str = ""
    objects: list[str] = field(default_factory=list)
    engine: str = "local"
    model: str = ""
    mode: str = "describe"
    usage: dict[str, Any] = field(default_factory=dict)
    quality: dict[str, Any] = field(default_factory=dict)
    elapsed: float = 0.0

    def signature(self) -> str:
        parts = [self.caption, self.text, " ".join(self.objects)]
        return " | ".join(part for part in parts if part).strip()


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
            "mode": self.cfg.mode,
            "realtime_mode": self.cfg.realtime_mode,
            "ocr_lang": self.cfg.ocr_lang,
            "ocr_available": ocr.available(),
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

    @staticmethod
    def _translate_object(label: str) -> str:
        clean = " ".join((label or "").strip().strip(".,;:!?").split()).lower()
        if not clean:
            return ""
        if clean in OBJECTS_PT:
            return OBJECTS_PT[clean]
        # "urn of coffee" / "cup of coffee"
        if "coffee" in clean and ("cup" in clean or "urn" in clean):
            return OBJECTS_PT["cup of coffee"]
        words = [OBJECTS_PT.get(word, word) for word in clean.split()]
        return " ".join(words)

    def _objects_from_text(self, raw: str) -> tuple[str, list[str]]:
        text = (raw or "").strip()
        if not text:
            return "", []
        caption = ""
        values: list[str] = []
        data: Any = None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if match:
                try:
                    data = json.loads(match.group(0))
                except json.JSONDecodeError:
                    data = None
        if isinstance(data, dict):
            caption = str(data.get("caption") or "").strip()
            raw_values = data.get("objects") or []
            values = [str(item) for item in raw_values] if isinstance(raw_values, list) else []
        elif isinstance(data, list):
            values = [str(item) for item in data]
        else:
            # Lista simples: "cup, saucer, spoon." ou uma por linha.
            for line in re.split(r"[\n;]+", text):
                for item in line.split(","):
                    value = item.strip()
                    if value:
                        values.append(value)
        objects: list[str] = []
        seen: set[str] = set()
        for value in values:
            label = self._translate_object(value)
            if not label:
                continue
            key = label.lower()
            if key in seen:
                continue
            seen.add(key)
            objects.append(label[:40])
        limit = max(1, int(self.cfg.objects_max or 8))
        return caption or (text if not objects else ""), objects[:limit]

    async def _list_objects(self, image: str) -> tuple[list[str], dict[str, Any]]:
        payload = {
            "model": self.cfg.local_model,
            "messages": [
                {
                    "role": "user",
                    "content": OBJECTS_PROMPT,
                    "images": [self._image_base64(image)],
                }
            ],
            "stream": False,
            "keep_alive": self.cfg.keep_alive or "5m",
            "options": {
                "temperature": 0.1,
                "num_predict": 100,
                "num_ctx": 2048,
            },
        }
        data = await self._post_chat(payload)
        raw = str((data.get("message") or {}).get("content") or "").strip()
        _, objects = self._objects_from_text(raw)
        usage = {
            "prompt": int(data.get("prompt_eval_count") or 0),
            "completion": int(data.get("eval_count") or 0),
            "cost": None,
            "estimated": False,
        }
        if not usage["prompt"] and not usage["completion"]:
            usage = {}
        return objects, usage

    async def read_text(self, image: str) -> ocr.OcrResult:
        if not ocr.available():
            raise VisionError("OCR local indisponível; instale rapidocr.")
        language = (self.cfg.ocr_lang or "pt").strip().lower()
        try:
            return await asyncio.to_thread(ocr.ocr_data_url, image, language)
        except ocr.OcrError as exc:
            raise VisionError(str(exc)) from exc

    async def caption_objects(self, image: str) -> tuple[Caption, list[str]]:
        info = await self.local_status()
        if not info["running"]:
            raise VisionError("O Ollama não está rodando para a visão local.")
        if not info["installed"]:
            raise VisionError(
                f"O modelo de visão '{self.cfg.local_model}' não está instalado."
            )
        caption_result: Caption | None = None
        caption_error: VisionError | None = None
        objects: list[str] = []
        object_usage: dict[str, Any] = {}
        results = await asyncio.gather(
            self.caption(image),
            self._list_objects(image),
            return_exceptions=True,
        )
        caption_value, object_value = results
        if isinstance(caption_value, Caption):
            caption_result = caption_value
        elif isinstance(caption_value, VisionError):
            caption_error = caption_value
        if isinstance(object_value, tuple) and len(object_value) == 2:
            objects = list(object_value[0])
            object_usage = dict(object_value[1])
        if caption_result is None:
            if not objects:
                raise caption_error or VisionError("A visão local não respondeu.")
            caption_result = Caption(
                text=", ".join(objects),
                engine="local",
                model=self.cfg.local_model,
                usage=object_usage,
            )
        else:
            usage = dict(caption_result.usage or {})
            for key in ("prompt", "completion"):
                usage[key] = int(usage.get(key) or 0) + int(object_usage.get(key) or 0)
            if usage["prompt"] or usage["completion"]:
                usage["cost"] = None
                usage["estimated"] = False
            caption_result.usage = usage
        return caption_result, objects

    def _quality(self, image: str) -> dict[str, Any]:
        try:
            import numpy as np
            from PIL import ImageOps

            img = ImageOps.exif_transpose(ocr.load_data_url(image)).convert("L")
            img.thumbnail((512, 512))
            arr = np.asarray(img, dtype=np.float32)
            if arr.size == 0:
                return {"ok": False, "error": "A imagem está vazia."}
            brightness = float(arr.mean())
            contrast = float(arr.std())
            lap = (
                -4 * arr[1:-1, 1:-1]
                + arr[:-2, 1:-1]
                + arr[2:, 1:-1]
                + arr[1:-1, :-2]
                + arr[1:-1, 2:]
            )
            sharpness = float(lap.var()) if lap.size else 0.0
            ok = (
                brightness >= float(self.cfg.min_brightness)
                and contrast >= float(self.cfg.min_contrast)
                and sharpness >= float(self.cfg.min_sharpness)
            )
            return {
                "ok": ok,
                "brightness": round(brightness, 1),
                "contrast": round(contrast, 1),
                "sharpness": round(sharpness, 1),
            }
        except Exception as exc:  # noqa: BLE001 - imagem inválida vira mensagem
            return {
                "ok": False,
                "error": f"Não consegui analisar a imagem: {exc}",
            }

    async def analyze(self, image: str, mode: str | None = None) -> VisionResult:
        started = time.monotonic()
        chosen = (mode or self.cfg.mode or "describe").strip().lower()
        if chosen not in ("describe", "read", "objects", "auto"):
            chosen = "describe"
        quality = await asyncio.to_thread(self._quality, image)
        if not quality.get("ok", True):
            raise VisionError(
                quality.get("error")
                or "A imagem está escura ou desfocada. Ilumine o ambiente, "
                "aproxime a câmera e tente de novo."
            )

        if chosen == "describe":
            caption = await self.caption(image)
            return VisionResult(
                caption=caption.text,
                engine=caption.engine,
                model=caption.model,
                mode=chosen,
                usage=caption.usage,
                quality=quality,
                elapsed=round(time.monotonic() - started, 2),
            )

        if chosen == "read":
            result = await self.read_text(image)
            return VisionResult(
                text=result.text,
                engine="ocr",
                model="rapidocr",
                mode=chosen,
                quality=quality,
                elapsed=round(time.monotonic() - started, 2),
            )

        if chosen == "objects":
            caption, objects = await self.caption_objects(image)
            return VisionResult(
                caption=caption.text,
                objects=objects,
                engine="local",
                model=caption.model,
                mode=chosen,
                usage=caption.usage,
                quality=quality,
                elapsed=round(time.monotonic() - started, 2),
            )

        # auto: tenta OCR primeiro; se houver texto, não gasta o Moondream.
        result = None
        try:
            result = await self.read_text(image)
        except VisionError as exc:
            log.debug("OCR indisponível no modo auto: %s", exc)
        if result is not None and result.text.strip():
            return VisionResult(
                text=result.text,
                engine="ocr",
                model="rapidocr",
                mode=chosen,
                quality=quality,
                elapsed=round(time.monotonic() - started, 2),
            )
        caption, objects = await self.caption_objects(image)
        return VisionResult(
            caption=caption.text,
            objects=objects,
            engine="local",
            model=caption.model,
            mode=chosen,
            usage=caption.usage,
            quality=quality,
            elapsed=round(time.monotonic() - started, 2),
        )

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
        ocr_info: dict[str, Any]
        try:
            ocr_info = await asyncio.to_thread(
                ocr.warmup, (self.cfg.ocr_lang or "pt").lower()
            )
        except Exception as exc:  # noqa: BLE001 - OCR é um extra
            ocr_info = {"ok": False, "error": str(exc)}
        return {
            "ok": True,
            "model": self.cfg.local_model,
            "seconds": round(time.monotonic() - started, 1),
            "ocr": ocr_info,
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

    def _vision_sections(
        self, caption: str = "", text: str = "", objects: list[str] | None = None
    ) -> str:
        parts: list[str] = []
        if caption:
            parts.append(f"[Descrição da câmera]\n{caption}")
        if text:
            parts.append(f"[Texto lido pela câmera]\n{text}")
        if objects:
            parts.append("[Objetos reconhecidos: " + ", ".join(objects) + "]")
        return "\n\n".join(parts)

    def context_block(
        self,
        caption: str = "",
        text: str = "",
        objects: list[str] | None = None,
    ) -> str:
        body = self._vision_sections(caption, text, objects)
        if not body:
            return ""
        return (
            "[Visão local — informação objetiva da câmera]\n"
            f"{body}\n"
            "[Fim da visão]\n"
            "Use essas informações para responder como Miko; se ele mostrou um objeto, roupa, "
            "texto ou expressão, opine de forma natural e carinhosa. Não invente além delas e "
            "nunca diga que não consegue ver quando houver informação presente."
        )

    def user_note(
        self,
        caption: str = "",
        text: str = "",
        objects: list[str] | None = None,
    ) -> str:
        body = self._vision_sections(caption, text, objects)
        return (
            "\n\n[Visão local — você acabou de olhar pela câmera]\n"
            f"{body}\n"
            "Responda à pergunta usando essas informações. Se houver texto, leia/responda "
            "com base nele; se houver objetos, comente de forma natural e carinhosa. "
            "Não diga que não vê nada."
        )

    def proactive_message(
        self,
        previous: str | None,
        caption: str,
        text: str = "",
        objects: list[str] | None = None,
    ) -> str:
        before = previous or "(primeira olhada)"
        body = self._vision_sections(caption, text, objects)
        return (
            "[Modo tempo real — visão local]\n"
            f"Informação anterior: {before}\n"
            f"Informação atual:\n{body}\n"
            "Se houver algo novo, uma mudança de expressão, texto ou objeto que valha um "
            "comentário, diga UMA frase curta e natural, em português, como Miko. "
            "Se nada mudou ou não vale a pena interromper, responda exatamente [silêncio]."
        )
