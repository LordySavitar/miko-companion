"""Visão local: um modelo multimodal do Ollama descreve a câmera e o cérebro responde.

O Moondream é a opção leve (contexto 2K, mais forte em inglês), então recebe
apenas a imagem + um prompt curto de descrição. O Qwen 3.5 4B (Apache-2.0) é a
opção de qualidade para PCs com GPU: entende bem português, lê texto e descreve
cenas com mais detalhe. O prompt, o contexto e o raciocínio são ajustados por
família de modelo; a legenda volta para o fluxo normal do chat, que mantém
persona, memória e português.

O build atual do Moondream no Ollama 0.40.x devolve uma resposta vazia com prompts
longos; por isso ele mantém prompts curtos e fallbacks.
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

from . import local_models, ocr
from .config import Settings

log = logging.getLogger("miko.vision")

HEALTH_TTL = 20.0

CAPTION_PROMPTS = (
    "Describe this image.",
    "What do you see in this image?",
    "Descreva a imagem.",
)

QWEN_CAPTION_PROMPTS = (
    "Descreva a imagem em português do Brasil e transcreva exatamente todo o texto visível.",
    "O que você vê nesta imagem?",
    "Descreva a imagem.",
)

# Moondream responde melhor em inglês; traduzimos os rótulos mais comuns.
# O dicionário também é usado para extrair objetos da legenda, já que o modelo
# atual não devolve uma lista confiável quando perguntado diretamente.
OBJECTS_PT = {
    "person": "pessoa",
    "people": "pessoas",
    "man": "homem",
    "woman": "mulher",
    "child": "criança",
    "boy": "menino",
    "girl": "menina",
    "baby": "bebê",
    "face": "rosto",
    "smiley face": "rosto sorridente",
    "expression": "expressão",
    "smile": "sorriso",
    "smiling": "sorrindo",
    "happy": "feliz",
    "sad": "triste",
    "serious": "sério",
    "surprised": "surpreso",
    "angry": "bravo",
    "tired": "cansado",
    "sleepy": "sonolento",
    "laughing": "rindo",
    "crying": "chorando",
    "neutral": "neutro",
    "hair": "cabelo",
    "eye": "olho",
    "eyes": "olhos",
    "nose": "nariz",
    "mouth": "boca",
    "beard": "barba",
    "mustache": "bigode",
    "earring": "brinco",
    "necklace": "colar",
    "bracelet": "pulseira",
    "glasses": "óculos",
    "mask": "máscara",
    "hat": "chapéu",
    "cap": "boné",
    "head": "cabeça",
    "shoulder": "ombro",
    "arm": "braço",
    "hand": "mão",
    "finger": "dedo",
    "leg": "perna",
    "foot": "pé",
    "skin": "pele",
    "shirt": "camisa",
    "clothing": "roupa",
    "jacket": "jaqueta",
    "coat": "casaco",
    "dress": "vestido",
    "pants": "calça",
    "skirt": "saia",
    "sweater": "suéter",
    "uniform": "uniforme",
    "shoe": "sapato",
    "shoes": "sapatos",
    "watch": "relógio",
    "clock": "relógio",
    "ring": "anel",
    "wallet": "carteira",
    "key": "chave",
    "keys": "chaves",
    "dog": "cachorro",
    "cat": "gato",
    "bird": "pássaro",
    "pet": "animal de estimação",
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
    "desk": "mesa de trabalho",
    "chair": "cadeira",
    "sofa": "sofá",
    "couch": "sofá",
    "bed": "cama",
    "pillow": "travesseiro",
    "blanket": "cobertor",
    "curtain": "cortina",
    "shelf": "prateleira",
    "cabinet": "armário",
    "door": "porta",
    "window": "janela",
    "wall": "parede",
    "floor": "chão",
    "ceiling": "teto",
    "room": "ambiente",
    "kitchen": "cozinha",
    "bedroom": "quarto",
    "office": "escritório",
    "lamp": "lâmpada",
    "mirror": "espelho",
    "sculpture": "escultura",
    "statue": "estátua",
    "art": "arte",
    "vase": "vaso",
    "sink": "pia",
    "towel": "toalha",
    "soap": "sabonete",
    "toothbrush": "escova de dentes",
    "refrigerator": "geladeira",
    "stove": "fogão",
    "laptop": "notebook",
    "computer": "computador",
    "monitor": "monitor",
    "keyboard": "teclado",
    "mouse": "mouse",
    "phone": "celular",
    "tablet": "tablet",
    "camera": "câmera",
    "microphone": "microfone",
    "speaker": "alto-falante",
    "charger": "carregador",
    "cable": "cabo",
    "router": "roteador",
    "headphones": "fones",
    "tv": "televisão",
    "remote": "controle remoto",
    "game": "jogo",
    "controller": "controle",
    "book": "livro",
    "notebook": "caderno",
    "paper": "papel",
    "newspaper": "jornal",
    "magazine": "revista",
    "pen": "caneta",
    "pencil": "lápis",
    "box": "caixa",
    "bag": "bolsa",
    "backpack": "mochila",
    "toy": "brinquedo",
    "ball": "bola",
    "car": "carro",
    "motorcycle": "moto",
    "bicycle": "bicicleta",
    "bike": "bicicleta",
    "bus": "ônibus",
    "truck": "caminhão",
    "train": "trem",
    "airplane": "avião",
    "boat": "barco",
    "road": "estrada",
    "sidewalk": "calçada",
    "street": "rua",
    "park": "parque",
    "beach": "praia",
    "mountain": "montanha",
    "river": "rio",
    "sea": "mar",
    "sky": "céu",
    "sun": "sol",
    "cloud": "nuvem",
    "rain": "chuva",
    "snow": "neve",
    "building": "prédio",
    "house": "casa",
    "apartment": "apartamento",
    "store": "loja",
    "restaurant": "restaurante",
    "school": "escola",
    "hospital": "hospital",
    "church": "igreja",
    "sign": "placa",
    "plant": "planta",
    "flower": "flor",
    "tree": "árvore",
    "food": "comida",
    "fruit": "fruta",
    "vegetable": "legume",
    "rice": "arroz",
    "bean": "feijão",
    "meat": "carne",
    "cheese": "queijo",
    "egg": "ovo",
    "milk": "leite",
    "juice": "suco",
    "soda": "refrigerante",
    "snack": "lanche",
    "sandwich": "sanduíche",
    "pizza": "pizza",
    "cake": "bolo",
    "bread": "pão",
    "apple": "maçã",
    "banana": "banana",
    "orange": "laranja",
    "grape": "uva",
    "coffee": "café",
    "tea": "chá",
    "water": "água",
    "screen": "tela",
    "poster": "pôster",
    "logo": "logotipo",
    "painting": "pintura",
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

    def _is_qwen(self) -> bool:
        return "qwen" in (self.cfg.local_model or "").lower()

    @staticmethod
    def _model_matches(name: str, wanted: str) -> bool:
        return local_models.model_matches(name, wanted)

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
        wanted = self.cfg.local_model or ""
        info["installed"] = any(
            self._model_matches(name, wanted) for name in info["models"]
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
        qwen = self._is_qwen()
        prompts = QWEN_CAPTION_PROMPTS if qwen else CAPTION_PROMPTS
        payload: dict[str, Any] = {
            "model": self.cfg.local_model,
            "messages": [
                {
                    "role": "user",
                    "content": prompts[0],
                    "images": [self._image_base64(image)],
                }
            ],
            "stream": False,
            "keep_alive": self.cfg.keep_alive or "5m",
            "options": {
                "temperature": 0.2,
                "num_predict": 320 if qwen else 160,
                "num_ctx": 4096 if qwen else 2048,
            },
        }
        if qwen:
            # Qwen 3.x pode gastar o orçamento "pensando"; a visão precisa da
            # resposta direta e mais rápida possível.
            payload["think"] = False
        text = ""
        data: dict[str, Any] = {}
        for prompt in prompts:
            payload["messages"][0]["content"] = prompt
            data = await self._post_chat(payload)
            text = str((data.get("message") or {}).get("content") or "").strip()
            if text:
                break
        if not text:
            raise VisionError(
                "A visão local não descreveu a imagem; tente de novo com mais "
                "luz ou outro ângulo."
            )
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

    def _objects_from_caption(self, caption: str) -> list[str]:
        """Extrai objetos conhecidos da legenda.

        O Moondream atual não devolve uma lista confiável quando perguntado
        diretamente; a legenda em inglês é estável e o dicionário traduz os
        objetos mais comuns. Termos compostos têm prioridade e não são contados
        duas vezes.
        """
        text = (caption or "").lower()
        if not text:
            return []
        pairs: list[tuple[str, str]] = list(OBJECTS_PT.items())
        # Também aceita uma legenda já em português.
        pairs.extend((value, value) for value in set(OBJECTS_PT.values()))
        candidates = sorted(pairs, key=lambda item: len(item[0]), reverse=True)
        used: list[tuple[int, int]] = []
        found: list[tuple[int, str]] = []
        seen: set[str] = set()
        for key, label in candidates:
            if not key or label in seen:
                continue
            pattern = r"(?<![0-9a-zà-ÿ])" + re.escape(key) + r"(?![0-9a-zà-ÿ])"
            match = re.search(pattern, text)
            if not match:
                continue
            start, end = match.span()
            if any(start < used_end and end > used_start for used_start, used_end in used):
                continue
            used.append((start, end))
            seen.add(label)
            found.append((start, label[:40]))
        found.sort(key=lambda item: item[0])
        limit = max(1, int(self.cfg.objects_max or 8))
        return [label for _, label in found[:limit]]

    async def read_text(self, image: str) -> ocr.OcrResult:
        if not ocr.available():
            raise VisionError("OCR local indisponível; instale rapidocr.")
        language = (self.cfg.ocr_lang or "pt").strip().lower()
        try:
            return await asyncio.to_thread(ocr.ocr_data_url, image, language)
        except ocr.OcrError as exc:
            raise VisionError(str(exc)) from exc

    async def caption_objects(self, image: str) -> tuple[Caption, list[str]]:
        """Uma chamada ao Moondream; os objetos saem da própria legenda."""
        caption = await self.caption(image)
        return caption, self._objects_from_caption(caption.text)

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
                if response.status_code >= 400 and "think" in payload:
                    # Alguns builds/modelos não aceitam o campo think; repete sem ele.
                    retry = {key: value for key, value in payload.items() if key != "think"}
                    response = await client.post(url + "/api/chat", json=retry)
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
        payload: dict[str, Any] = {
            "model": self.cfg.local_model,
            "prompt": "",
            "stream": False,
            "keep_alive": self.cfg.keep_alive or "5m",
        }
        if self._is_qwen():
            payload["think"] = False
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
