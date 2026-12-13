"""OCR local compartilhado: arquivos, PDFs e quadros da câmera.

Usa RapidOCR (onnxruntime) com o modelo de reconhecimento em português. O
engine é carregado uma vez e reaproveitado entre as chamadas.
"""

from __future__ import annotations

import base64
import io
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger("miko.ocr")

DEFAULT_LANG = "pt"
MAX_SIDE = 1600

_engine_lock = threading.RLock()
_engines: dict[str, Any] = {}
_engine_errors: dict[str, str] = {}


class OcrError(RuntimeError):
    """OCR indisponível ou falhou."""


@dataclass
class OcrResult:
    text: str
    blocks: list[dict[str, Any]] = field(default_factory=list)
    engine: str = "rapidocr"
    language: str = DEFAULT_LANG
    elapsed: float = 0.0


def available() -> bool:
    try:
        import rapidocr  # noqa: F401
        from PIL import Image  # noqa: F401
    except ImportError:
        return False
    return True


def _engine(lang: str):
    lang = (lang or DEFAULT_LANG).strip().lower()
    with _engine_lock:
        if lang in _engines:
            return _engines[lang]
        try:
            from rapidocr import RapidOCR

            try:
                engine = RapidOCR(params={"Rec.lang_type": lang})
            except Exception:  # noqa: BLE001 - fallback para o modelo padrão
                # Se o modelo daquele idioma não existir, usa o multilíngue padrão.
                engine = RapidOCR()
            _engines[lang] = engine
            return engine
        except Exception as exc:
            _engine_errors[lang] = str(exc)
            raise OcrError(f"OCR indisponível: {exc}") from exc


def _image_from_data_url(data_url: str):
    from PIL import Image

    data = (data_url or "").strip()
    if not data.startswith("data:image/") or "," not in data:
        raise OcrError("Imagem inválida.")
    payload = data.split(",", 1)[1]
    if not payload:
        raise OcrError("Imagem vazia.")
    try:
        raw = base64.b64decode(payload)
        return Image.open(io.BytesIO(raw))
    except Exception as exc:
        raise OcrError(f"Não consegui abrir a imagem: {exc}") from exc


def _normalize_image(image):
    from PIL import Image, ImageOps

    if isinstance(image, Image.Image):
        img = image
    else:
        import numpy as np

        img = Image.fromarray(np.asarray(image))
    img = ImageOps.exif_transpose(img).convert("RGB")
    if max(img.size) > MAX_SIDE:
        img = img.copy()
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    return img


def _extract(result: Any) -> tuple[str, list[dict[str, Any]]]:
    texts = list(getattr(result, "txts", None) or ())
    scores = list(getattr(result, "scores", None) or ())
    boxes = getattr(result, "boxes", None)
    blocks: list[dict[str, Any]] = []
    for index, raw_text in enumerate(texts):
        text = str(raw_text).strip()
        if not text:
            continue
        block: dict[str, Any] = {"text": text}
        if index < len(scores):
            try:
                block["score"] = round(float(scores[index]), 4)
            except (TypeError, ValueError):
                pass
        if boxes is not None and index < len(boxes):
            try:
                import numpy as np

                block["box"] = np.asarray(boxes[index], dtype=float).round(1).tolist()
            except Exception:
                log.debug("caixa do OCR ignorada", exc_info=True)
        blocks.append(block)
    return "\n".join(block["text"] for block in blocks), blocks


def ocr_image(image: Any, lang: str = DEFAULT_LANG) -> OcrResult:
    started = time.monotonic()
    language = (lang or DEFAULT_LANG).strip().lower()
    try:
        import numpy as np

        img = _normalize_image(image)
        result = _engine(language)(np.asarray(img))
        text, blocks = _extract(result)
        return OcrResult(
            text=text,
            blocks=blocks,
            language=language,
            elapsed=round(time.monotonic() - started, 3),
        )
    except OcrError:
        raise
    except Exception as exc:
        raise OcrError(f"OCR falhou: {exc}") from exc


def load_data_url(data_url: str):
    """Decodifica um data URL para PIL (usado pelo quality gate da visão)."""
    return _image_from_data_url(data_url)


def ocr_data_url(data_url: str, lang: str = DEFAULT_LANG) -> OcrResult:
    return ocr_image(_image_from_data_url(data_url), lang=lang)


def warmup(lang: str = DEFAULT_LANG) -> dict[str, Any]:
    started = time.monotonic()
    language = (lang or DEFAULT_LANG).strip().lower()
    engine = _engine(language)
    try:
        import numpy as np
        from PIL import Image

        # Uma imagem pequena só para carregar os modelos e aquecer o runtime.
        engine(np.asarray(Image.new("RGB", (320, 80), "white")))
    except Exception as exc:
        raise OcrError(f"Falha ao aquecer o OCR: {exc}") from exc
    return {
        "ok": True,
        "engine": "rapidocr",
        "language": language,
        "seconds": round(time.monotonic() - started, 2),
    }


def status(lang: str = DEFAULT_LANG) -> dict[str, Any]:
    language = (lang or DEFAULT_LANG).strip().lower()
    return {
        "available": available(),
        "engine": "rapidocr",
        "language": language,
        "loaded": language in _engines,
        "error": _engine_errors.get(language),
    }
