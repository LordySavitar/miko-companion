r"""Benchmark do TTS pesado local (F5-TTS PT-BR) em GPU CUDA.

Requer um ambiente com `f5-tts` e PyTorch CUDA (por exemplo, um venv separado
para não pesar no ambiente principal da Miko):

    C:\...\f5-venv\Scripts\python.exe scripts\bench_tts_heavy.py

O checkpoint padrão é o F5-TTS PT-BR público `firstpixel/F5-TTS-pt-br`
(licença dos pesos CC-BY-NC-4.0, uso pessoal/local). Os WAVs gerados ficam em
`data/models/tts/f5-ptbr/out/` (fora do git) para você ouvir e comparar.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_CKPT = ROOT / "data" / "models" / "tts" / "f5-ptbr" / "model_last.safetensors"
DEFAULT_VOCAB = ROOT / "data" / "models" / "tts" / "f5-ptbr" / "vocab.txt"
DEFAULT_REF = ROOT / "data" / "models" / "kokoro" / "samples" / "internal-107-0.95.wav"
DEFAULT_REF_TEXT = (
    "Você sabia que o café é uma das bebidas mais consumidas do mundo? "
    "É uma pausa que muita gente faz de manhã."
)
SENTENCES = [
    "Oi! Eu sou a Miko, sua companheira no computador.",
    "A luz da sala está ligada e a temperatura é de vinte e três graus.",
    "No pedido 4821, o total ficou em cento e vinte e nove reais e noventa centavos.",
    "Claro! Posso te ajudar com o Fire TV, o Echo e os arquivos do projeto.",
    (
        "Esta é uma frase mais longa para medir a velocidade de síntese em português "
        "do Brasil, com acentos, vírgulas e pausas naturais."
    ),
]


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


def wav_seconds(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wav:
            rate = wav.getframerate() or 1
            return round(wav.getnframes() / float(rate), 3)
    except Exception:  # noqa: BLE001 - WAV inv?lido vira zero
        return 0.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ckpt", default=str(DEFAULT_CKPT))
    parser.add_argument("--vocab", default=str(DEFAULT_VOCAB))
    parser.add_argument("--ref-audio", default=str(DEFAULT_REF))
    parser.add_argument("--ref-text", default=DEFAULT_REF_TEXT)
    parser.add_argument(
        "--out-dir",
        default=str(ROOT / "data" / "models" / "tts" / "f5-ptbr" / "out"),
    )
    parser.add_argument("--nfe", type=int, default=32)
    parser.add_argument("--cfg", type=float, default=2.0)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=1234)
    parser.add_argument("--device", default="cuda")
    parser.add_argument(
        "--dtype",
        default="float32",
        choices=["float32", "float16"],
        help="Dtype do modelo (na GTX 1660 Ti o fp32 foi bem mais rápido que fp16)",
    )
    parser.add_argument("--text", action="append", default=[])
    parser.add_argument("--out-json", default="")
    args = parser.parse_args()

    ckpt = Path(args.ckpt)
    vocab = Path(args.vocab)
    ref_audio = Path(args.ref_audio)
    for path, label in ((ckpt, "checkpoint"), (vocab, "vocab"), (ref_audio, "referência")):
        if not path.exists():
            print(f"Arquivo de {label} não encontrado: {path}")
            return 2

    try:
        import torch
        from f5_tts.api import F5TTS
    except Exception as exc:  # noqa: BLE001 - dependência opcional
        print("Ambiente sem f5-tts/torch CUDA.")
        print(
            "Instale em um venv separado: "
            "pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu126 "
            "&& pip install f5-tts"
        )
        print(f"Detalhe: {exc}")
        return 2

    cuda = bool(torch.cuda.is_available())
    print(
        f"PyTorch {torch.__version__} · CUDA disponível: {cuda}"
        + (f" ({torch.cuda.get_device_name(0)})" if cuda else "")
    )
    if args.device == "cuda" and not cuda:
        print("CUDA indisponível; rode com --device cpu (bem mais lento) ou ajuste o PyTorch.")
        return 2

    before = gpu_memory_mib()
    started = time.perf_counter()
    try:
        model = F5TTS(
            device=args.device,
            ckpt_file=str(ckpt),
            vocab_file=str(vocab),
        )
    except Exception as exc:  # noqa: BLE001 - diagnóstico de instalação
        print(f"Falha ao carregar F5-TTS: {type(exc).__name__}: {exc}")
        return 2
    if args.dtype == "float32":
        try:
            model.ema_model = model.ema_model.float()
        except Exception as exc:  # noqa: BLE001 - ajuste opcional de dtype
            print(f"Aviso ao converter modelo para float32: {exc}")
    elif args.dtype == "float16":
        try:
            model.ema_model = model.ema_model.half()
        except Exception as exc:  # noqa: BLE001 - ajuste opcional de dtype
            print(f"Aviso ao converter modelo para float16: {exc}")
    load_s = round(time.perf_counter() - started, 2)
    after_load = gpu_memory_mib()
    vram_load = None
    if cuda:
        with contextlib.suppress(Exception):
            torch.cuda.synchronize()
            vram_load = int(torch.cuda.memory_allocated() / (1024 * 1024))
    print(
        f"Modelo carregado em {load_s}s · GPU {before} -> {after_load} · "
        f"VRAM torch alocada {vram_load} MiB"
    )

    texts = args.text or SENTENCES
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    for index, text in enumerate(texts, 1):
        out_wav = out_dir / f"f5_{index:02d}.wav"
        if cuda:
            torch.cuda.synchronize()
            torch.cuda.reset_peak_memory_stats()
        started = time.perf_counter()
        try:
            model.infer(
                ref_file=str(ref_audio),
                ref_text=args.ref_text,
                gen_text=text,
                file_wave=str(out_wav),
                nfe_step=args.nfe,
                cfg_strength=args.cfg,
                speed=args.speed,
                seed=args.seed,
                show_info=lambda *a, **k: None,
            )
        except Exception as exc:  # noqa: BLE001 - continua nas próximas frases
            print(f"[{index}] FALHOU: {type(exc).__name__}: {exc}")
            rows.append({"index": index, "text": text, "error": str(exc)})
            continue
        if cuda:
            torch.cuda.synchronize()
        elapsed = time.perf_counter() - started
        audio_s = wav_seconds(out_wav)
        rtf = round(elapsed / audio_s, 3) if audio_s > 0 else None
        peak_vram = None
        if cuda:
            with contextlib.suppress(Exception):
                peak_vram = int(torch.cuda.max_memory_allocated() / (1024 * 1024))
        row = {
            "index": index,
            "text": text,
            "seconds": round(elapsed, 2),
            "audio_seconds": audio_s,
            "rtf": rtf,
            "peak_vram_mib": peak_vram,
            "gpu_after_mib": (gpu_memory_mib() or (None, None))[0],
            "wav": str(out_wav),
        }
        rows.append(row)
        print(
            f"[{index}] {elapsed:.2f}s para {audio_s:.2f}s de áudio · RTF {rtf} · "
            f"VRAM pico {peak_vram} MiB · {out_wav.name}"
        )

    ok_rows = [row for row in rows if row.get("rtf")]
    summary = {
        "model": "F5-TTS PT-BR (firstpixel/F5-TTS-pt-br)",
        "device": args.device,
        "dtype": args.dtype,
        "load_seconds": load_s,
        "gpu_before_mib": before[0] if before else None,
        "gpu_after_load_mib": after_load[0] if after_load else None,
        "torch_vram_after_load_mib": vram_load,
        "avg_rtf": round(sum(row["rtf"] for row in ok_rows) / len(ok_rows), 3)
        if ok_rows
        else None,
        "rows": rows,
    }
    print(f"\nRTF médio: {summary['avg_rtf']} · WAVs em {out_dir}")
    if args.out_json:
        target = Path(args.out_json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Resultado JSON: {target}")
    return 0 if ok_rows else 1


if __name__ == "__main__":
    raise SystemExit(main())
