"""Benchmark opcional do Kokoro-82M pt-BR (voz pf_dora).

Não é usado pelo app ainda: serve para medir latência, RTF e RAM antes de
integrar o motor Kokoro. Os arquivos ficam em data/models/kokoro (fora do git).

Baixe antes:
  kokoro-v1.0.onnx  https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx
  voices-v1.0.bin   https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin

Uso:
  .\\.venv\\Scripts\\python.exe scripts\\bench_kokoro.py
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

import espeakng_loader
import psutil
import soundfile as sf
from kokoro_onnx import Kokoro
from kokoro_onnx.config import EspeakConfig
from misaki.espeak import EspeakG2P
from phonemizer.backend.espeak.wrapper import EspeakWrapper

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / "data" / "models" / "kokoro"
MODEL = MODEL_DIR / "kokoro-v1.0.onnx"
VOICES = MODEL_DIR / "voices-v1.0.bin"
OUT = MODEL_DIR / "samples"
VOICE = "pf_dora"

TEXTS = [
    "Oi! Tudo bem com você?",
    "Claro! Eu estava pensando em algo mais leve hoje.",
    "Você sabia que o café é uma das bebidas mais consumidas do mundo? É uma pausa que muita gente faz de manhã.",
    "Não sonhe sua vida, viva seu sonho.",
]


def memory_mb() -> float:
    return psutil.Process().memory_info().rss / 1024 / 1024


def espeak_paths() -> tuple[str, str]:
    """O espeak-ng não abre caminho com acento; copia os dados para ASCII."""
    espeakng_loader.make_library_available()
    source = Path(espeakng_loader.get_data_path())
    dest = Path(os.environ["LOCALAPPDATA"]) / "Miko" / "espeak-ng-data-kokoro"
    if not (dest / "phontab").is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(dest, ignore_errors=True)
        shutil.copytree(source, dest)
    lib = espeakng_loader.get_library_path()
    EspeakWrapper.set_library(lib)
    EspeakWrapper.set_data_path(str(dest))
    os.environ["PHONEMIZER_ESPEAK_LIBRARY"] = lib
    os.environ["ESPEAK_DATA_PATH"] = str(dest)
    return lib, str(dest)


def run(
    text: str, kokoro: Kokoro, g2p: EspeakG2P, mode: str, speed: float
) -> tuple[dict, object, int]:
    started = time.perf_counter()
    if mode == "misaki":
        phonemes = g2p(text)
        t_phonemes = time.perf_counter()
        samples, sample_rate = kokoro.create(
            phonemes,
            VOICE,
            speed=speed,
            is_phonemes=True,
        )
    else:
        t_phonemes = started
        samples, sample_rate = kokoro.create(
            text,
            VOICE,
            speed=speed,
            lang="pt-br",
        )
    t_synth = time.perf_counter()
    duration = len(samples) / sample_rate if sample_rate else 0.0
    synth = t_synth - t_phonemes
    total = t_synth - started
    result = {
        "text": text,
        "mode": mode,
        "speed": speed,
        "phonemes_s": round(t_phonemes - started, 3),
        "synth_s": round(synth, 3),
        "total_s": round(total, 3),
        "audio_s": round(duration, 3),
        "rtf": round(total / duration, 3) if duration else None,
        "rss_mb": round(memory_mb(), 1),
        "wav": f"{mode}-{len(text)}-{speed:.2f}.wav",
    }
    return result, samples, sample_rate


def main() -> None:
    if not MODEL.is_file() or not VOICES.is_file():
        raise SystemExit(
            f"Baixe o modelo em {MODEL_DIR} antes de rodar o benchmark."
        )
    OUT.mkdir(parents=True, exist_ok=True)
    initial_mb = memory_mb()
    lib, data = espeak_paths()
    started = time.perf_counter()
    kokoro = Kokoro(
        str(MODEL),
        str(VOICES),
        espeak_config=EspeakConfig(lib_path=lib, data_path=data),
    )
    load_s = time.perf_counter() - started
    g2p = EspeakG2P(language="pt-br")
    after_load_mb = memory_mb()

    rows = []
    # Aquecimento (não entra na média)
    run("Oi!", kokoro, g2p, "misaki", 1.0)

    for text in TEXTS:
        for mode in ("internal", "misaki"):
            for speed in (0.95, 1.0, 1.05):
                result, samples, sample_rate = run(text, kokoro, g2p, mode, speed)
                sf.write(OUT / result["wav"], samples, sample_rate)
                rows.append(result)
                print(
                    f"{mode:8s} speed={speed:.2f} "
                    f"total={result['total_s']:5.2f}s audio={result['audio_s']:5.2f}s "
                    f"RTF={result['rtf']} rss={result['rss_mb']}MB  {text[:36]}"
                )

    report = {
        "voice": VOICE,
        "model": str(MODEL),
        "load_s": round(load_s, 2),
        "rss_start_mb": round(initial_mb, 1),
        "rss_after_load_mb": round(after_load_mb, 1),
        "rss_peak_mb": round(max(row["rss_mb"] for row in rows), 1),
        "rows": rows,
    }
    report_path = MODEL_DIR / "benchmark.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nmodelo:", model_report(report))
    print("wavs:", OUT)
    print("json:", report_path)


def model_report(report: dict) -> str:
    rows = [row for row in report["rows"] if row["speed"] == 1.0]
    if not rows:
        return "sem amostras"
    rtf = sum(row["rtf"] for row in rows) / len(rows)
    total = sum(row["total_s"] for row in rows) / len(rows)
    return (
        f"load={report['load_s']}s "
        f"RTF médio={rtf:.2f} "
        f"tempo médio={total:.2f}s "
        f"RAM pico={report['rss_peak_mb']}MB"
    )


if __name__ == "__main__":
    main()
