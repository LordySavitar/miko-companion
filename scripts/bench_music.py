"""Benchmark opcional do detector local de música em arquivos WAV.

Uso:
    .\\.venv\\Scripts\\python.exe scripts\\bench_music.py caminho\\musica.wav [outra.wav ...] [--expected 120]

Lê o WAV (16-bit PCM), converte para 16 kHz mono e roda o mesmo MusicDetector
do servidor, sem gravar nem enviar áudio. Útil para calibrar BPM/ativação com
músicas reais localmente.
"""

from __future__ import annotations

import argparse
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.music import SAMPLE_RATE, MusicDetector


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wav:
        if wav.getsampwidth() != 2:
            raise SystemExit(f"{path}: só WAV 16-bit PCM é suportado neste benchmark.")
        channels = wav.getnchannels()
        rate = wav.getframerate()
        raw = wav.readframes(wav.getnframes())
    data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    if rate != SAMPLE_RATE:
        ratio = rate / SAMPLE_RATE
        out_len = int(len(data) / ratio)
        out = np.empty(out_len, dtype=np.float32)
        for index in range(out_len):
            start = int(index * ratio)
            end = max(start + 1, int((index + 1) * ratio))
            out[index] = float(np.mean(data[start:end]))
        data = out
    return data


def analyze(path: Path, sensitivity: float = 1.0) -> dict:
    audio = load_wav(path)
    detector = MusicDetector(sensitivity=sensitivity)
    states: list[dict] = []
    chunk = 4000
    for start in range(0, len(audio), chunk):
        piece = np.clip(audio[start : start + chunk], -1.0, 1.0)
        pcm = (piece * 32767).astype("<i2").tobytes()
        states.append(detector.feed(pcm, sensitivity=sensitivity))
    active = [state for state in states if state["active"]]
    bpms = [state["bpm"] for state in active if state["bpm"] > 0]
    return {
        "seconds": round(len(audio) / SAMPLE_RATE, 1),
        "active_ratio": round(len(active) / max(1, len(states)), 2),
        "bpm_median": round(float(np.median(bpms)), 1) if bpms else 0.0,
        "last": states[-1] if states else {},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--expected", type=float, default=0.0)
    parser.add_argument("--sensitivity", type=float, default=1.0)
    args = parser.parse_args()
    for path in args.files:
        result = analyze(path, args.sensitivity)
        extra = ""
        if args.expected and result["bpm_median"]:
            extra = f" | erro={abs(result['bpm_median'] - args.expected):.1f} BPM"
        state = result["last"]
        print(
            f"{path.name}: {result['seconds']}s ativo={result['active_ratio']:.0%} "
            f"bpm≈{result['bpm_median']:.1f} mood={state.get('mood', '—')} "
            f"conf={state.get('confidence', 0):.2f}{extra}"
        )


if __name__ == "__main__":
    main()
