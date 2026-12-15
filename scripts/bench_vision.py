r"""Benchmark de modelos de visão locais no Ollama (CPU/GPU, latência e VRAM).

Uso:
    .\.venv\Scripts\python.exe scripts\bench_vision.py
    .\.venv\Scripts\python.exe scripts\bench_vision.py --models moondream:latest qwen3-vl:4b-instruct --image foto.jpg

Sem `--image`, gera imagens sintéticas de teste (documento com texto em
português e cena colorida) em uma pasta temporária. Tudo é local: nenhuma
imagem sai da máquina.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_PROMPT = (
    "Descreva a imagem em português e transcreva exatamente todo o texto visível."
)
DEFAULT_MODELS = [
    "moondream:latest",
    "qwen2.5vl:3b",
    "qwen3-vl:4b-instruct",
    "qwen3.5:4b",
]


def _font(size: int) -> ImageFont.ImageFont:
    for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_test_images(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    doc = Image.new("RGB", (1100, 680), "white")
    draw = ImageDraw.Draw(doc)
    draw.rectangle((0, 0, 1100, 90), fill=(34, 48, 96))
    draw.text((36, 28), "MIKO - TESTE DE VISAO", fill="white", font=_font(38))
    lines = [
        ("Pedido: 4821", (25, 70, 150)),
        ("Cliente: Ana Souza", (20, 20, 20)),
        ("Total: R$ 129,90", (160, 30, 30)),
        ("Entrega: 15/12/2026", (20, 20, 20)),
        ("Itens: cafe, pao e leite", (20, 20, 20)),
    ]
    y = 140
    for text, color in lines:
        draw.text((48, y), text, fill=color, font=_font(42))
        y += 88
    draw.ellipse((820, 140, 1030, 350), fill=(250, 204, 21))
    draw.rectangle((820, 400, 1030, 590), fill=(34, 197, 94))
    doc_path = folder / "documento.png"
    doc.save(doc_path)
    paths.append(doc_path)

    scene = Image.new("RGB", (1100, 680), (135, 206, 250))
    draw = ImageDraw.Draw(scene)
    draw.ellipse((820, 60, 980, 220), fill=(255, 215, 0))
    draw.polygon([(0, 500), (280, 300), (560, 500)], fill=(76, 175, 80))
    draw.polygon([(350, 520), (650, 320), (950, 520)], fill=(56, 142, 60))
    draw.rectangle((0, 500, 1100, 680), fill=(76, 175, 80))
    draw.rectangle((430, 420, 640, 590), fill=(220, 60, 60))
    draw.polygon([(400, 420), (535, 320), (670, 420)], fill=(140, 30, 30))
    draw.rectangle((470, 500, 520, 590), fill=(90, 50, 20))
    draw.rectangle((560, 470, 615, 520), fill=(255, 235, 120))
    draw.rectangle((80, 80, 260, 200), fill="white")
    draw.text((100, 105), "SOL", fill=(30, 30, 30), font=_font(44))
    scene_path = folder / "cena.png"
    scene.save(scene_path)
    paths.append(scene_path)
    return paths


def gpu_memory_mib() -> tuple[int, int] | None:
    try:
        output = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        )
        first = output.strip().splitlines()[0]
        used, total = (int(part.strip()) for part in first.split(",")[:2])
        return used, total
    except Exception:  # noqa: BLE001 - nvidia-smi ? opcional
        return None


def _chat(
    url: str,
    model: str,
    prompt: str,
    image_path: Path,
    *,
    timeout: float,
    disable_thinking: bool,
) -> dict:
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    payload: dict = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": prompt,
                "images": [encoded],
            }
        ],
        "stream": False,
        "keep_alive": "2m",
        "options": {
            "temperature": 0.1,
            "num_ctx": 4096,
            "num_predict": 260,
        },
    }
    if disable_thinking:
        payload["think"] = False
    started = time.perf_counter()
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=5)) as client:
        response = client.post(url.rstrip("/") + "/api/chat", json=payload)
        if response.status_code >= 400 and disable_thinking:
            payload.pop("think", None)
            response = client.post(url.rstrip("/") + "/api/chat", json=payload)
        if response.status_code >= 400:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:200]}")
        data = response.json() or {}
    elapsed = time.perf_counter() - started
    message = data.get("message") or {}
    return {
        "seconds": round(elapsed, 2),
        "content": str(message.get("content") or "").strip(),
        "thinking": str(message.get("thinking") or "").strip(),
        "eval_count": data.get("eval_count"),
        "total_duration_s": round(float(data.get("total_duration") or 0) / 1e9, 2),
    }


def _unload(url: str, model: str) -> None:
    with contextlib.suppress(Exception):
        with httpx.Client(timeout=30) as client:
            client.post(
                url.rstrip("/") + "/api/generate",
                json={"model": model, "prompt": "", "keep_alive": 0, "stream": False},
            )


def _loaded_vram(url: str, model: str) -> int | None:
    try:
        with httpx.Client(timeout=10) as client:
            data = client.get(url.rstrip("/") + "/api/ps").json() or {}
        for item in data.get("models") or []:
            if str(item.get("model") or item.get("name") or "") == model:
                size = item.get("size_vram")
                return int(size) // (1024 * 1024) if size else None
    except Exception:  # noqa: BLE001 - /api/ps ? opcional
        return None
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default="http://127.0.0.1:11434",
        help="URL do Ollama (padrão: http://127.0.0.1:11434)",
    )
    parser.add_argument(
        "--models",
        nargs="+",
        default=DEFAULT_MODELS,
        help="Modelos Ollama para comparar",
    )
    parser.add_argument(
        "--image",
        action="append",
        default=[],
        help="Imagem local (pode repetir); sem isso usa imagens sintéticas",
    )
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--timeout", type=float, default=240.0)
    parser.add_argument(
        "--keep-thinking",
        action="store_true",
        help="Não envia think=false para modelos com raciocínio",
    )
    parser.add_argument("--out", default="", help="Salvar resultado JSON neste caminho")
    args = parser.parse_args()

    if args.image:
        images = [Path(item) for item in args.image]
    else:
        images = make_test_images(Path(tempfile.gettempdir()) / "miko-vision-bench")
        print("Imagens sintéticas:", ", ".join(str(path) for path in images))

    results: list[dict] = []
    for model in args.models:
        print(f"\n=== {model} ===")
        for image in images:
            _unload(args.url, model)
            time.sleep(0.5)
            before = gpu_memory_mib()
            try:
                result = _chat(
                    args.url,
                    model,
                    args.prompt,
                    image,
                    timeout=args.timeout,
                    disable_thinking=not args.keep_thinking,
                )
                after = gpu_memory_mib()
                vram = _loaded_vram(args.url, model)
                item = {
                    "model": model,
                    "image": image.name,
                    "prompt": args.prompt,
                    "gpu_before_mib": before[0] if before else None,
                    "gpu_after_mib": after[0] if after else None,
                    "model_vram_mib": vram,
                    **result,
                }
                results.append(item)
                used = f"{vram} MiB" if vram is not None else "?"
                print(
                    f"[{image.name}] {result['seconds']}s · VRAM modelo {used} · "
                    f"tokens {result['eval_count']}"
                )
                print(result["content"] or "(resposta vazia)")
                if result["thinking"]:
                    print("(thinking:", result["thinking"][:180].replace("\n", " "), "...)")
            except Exception as exc:  # noqa: BLE001 - benchmark continua nos outros
                print(f"[{image.name}] FALHOU: {exc}")
                results.append(
                    {"model": model, "image": image.name, "error": str(exc)}
                )
            finally:
                _unload(args.url, model)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\nResultados em {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
