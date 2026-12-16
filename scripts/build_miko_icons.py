r"""Gera os ícones oficiais da Miko a partir do retrato de referência.

Uso:
    .\.venv\Scripts\python.exe scripts\build_miko_icons.py
    .\.venv\Scripts\python.exe scripts\build_miko_icons.py --source caminho\retrato.jpg

O recorte padrão usa o retrato roxo/laranja em
``data/reference/miko/retrato.jpg`` (fora do git). Os arquivos finais ficam em
``ui/icons/`` e são versionados. Para trocar a arte oficial, basta substituir o
retrato de referência e rodar o script novamente.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = ROOT / "data" / "reference" / "miko" / "retrato.jpg"
ICONS_DIR = ROOT / "ui" / "icons"
MASTER_PATH = ICONS_DIR / "miko-master.png"

# Recorte quadrado do retrato original (736x1226): rosto, cabelo e gargantilha.
CROP_BOX = (30, 20, 706, 696)


def load_master(source: Path) -> Image.Image:
    image = Image.open(source).convert("RGB")
    width, height = image.size
    left, top, right, bottom = CROP_BOX
    if right > width or bottom > height:
        side = min(width, height)
        left = (width - side) // 2
        top = 0
        right = left + side
        bottom = side
    cropped = image.crop((left, top, right, bottom))
    return cropped.resize((1024, 1024), Image.Resampling.LANCZOS)


def save_icon(master: Image.Image, size: int, target: Path) -> None:
    resized = master.resize((size, size), Image.Resampling.LANCZOS)
    resized.save(target, format="PNG", optimize=True)


def save_maskable(master: Image.Image, target: Path, size: int = 512) -> None:
    # Arte full-bleed com o rosto no círculo seguro (80% central) do Android.
    content = master.resize((size, size), Image.Resampling.LANCZOS)
    content.save(target, format="PNG", optimize=True)


def save_favicon(master: Image.Image, target: Path) -> None:
    sizes = [(16, 16), (32, 32), (48, 48)]
    images = [master.resize(item, Image.Resampling.LANCZOS) for item in sizes]
    images[0].save(
        target,
        format="ICO",
        sizes=sizes,
        append_images=images[1:],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    args = parser.parse_args()
    source = Path(args.source)
    if not source.is_file():
        print(f"Imagem de referência não encontrada: {source}")
        return 2
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    master = load_master(source)
    master.save(MASTER_PATH, format="PNG", optimize=True)
    outputs = {
        "miko-512.png": 512,
        "miko-192.png": 192,
        "miko-180.png": 180,
        "favicon-32.png": 32,
        "favicon-16.png": 16,
    }
    for name, size in outputs.items():
        target = ICONS_DIR / name
        save_icon(master, size, target)
        print("gerado", target.relative_to(ROOT))
    maskable = ICONS_DIR / "miko-maskable-512.png"
    save_maskable(master, maskable)
    print("gerado", maskable.relative_to(ROOT))
    favicon_ico = ICONS_DIR / "favicon.ico"
    save_favicon(master, favicon_ico)
    print("gerado", favicon_ico.relative_to(ROOT))
    print("master", MASTER_PATH.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
