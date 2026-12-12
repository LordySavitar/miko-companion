import base64
import io
import unicodedata

import pytest
from PIL import Image, ImageDraw, ImageFont

from app import ocr


def _font(size: int = 36):
    candidates = (
        "DejaVuSans.ttf",
        "arial.ttf",
        "Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arial.ttf",
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _image():
    image = Image.new("RGB", (1400, 170), "white")
    draw = ImageDraw.Draw(image)
    draw.text(
        (20, 45),
        "Olá! Você gosta de café com pão e coração? Ação, avô, avó, três.",
        fill="black",
        font=_font(),
    )
    return image


def test_ocr_reads_portuguese():
    if not ocr.available():
        pytest.skip("rapidocr/Pillow não instalados")
    result = ocr.ocr_image(_image(), lang="pt")
    text = unicodedata.normalize("NFC", result.text).lower()
    assert "café" in text
    assert "pão" in text
    assert "coração" in text
    assert result.blocks
    assert result.language == "pt"


def test_ocr_data_url():
    if not ocr.available():
        pytest.skip("rapidocr/Pillow não instalados")
    buffer = io.BytesIO()
    _image().save(buffer, format="PNG")
    payload = base64.b64encode(buffer.getvalue()).decode("ascii")
    result = ocr.ocr_data_url("data:image/png;base64," + payload, lang="pt")
    assert "café" in unicodedata.normalize("NFC", result.text).lower()


def test_ocr_status_reports_engine():
    info = ocr.status("pt")
    assert info["engine"] == "rapidocr"
    assert info["language"] == "pt"
    assert isinstance(info["available"], bool)
