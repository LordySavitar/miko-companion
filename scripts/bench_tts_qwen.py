r"""Benchmark do Qwen3-TTS 0.6B local (Base, clonagem de voz) em GPU CUDA.

Requer um ambiente isolado com `qwen-tts==0.1.1` e PyTorch CUDA, sem entrar
no `requirements.txt` da Miko:

    C:\...\qwen-tts-venv\Scripts\python.exe scripts\bench_tts_qwen.py

O modelo padrão é o `Qwen/Qwen3-TTS-12Hz-0.6B-Base` (Apache-2.0), baixado
para `data/models/tts/qwen3-tts/0.6B-Base`. A voz de referência padrão é uma
amostra pt-BR do Kokoro em `data/models/kokoro/samples/`. Os WAVs saem em
`data/models/tts/qwen3-tts/out/` (fora do git).

Na GTX 1660 Ti (Turing, 6 GB): `fp16` dispara CUDA device-side assert (issue
#43 do Qwen3-TTS); `bfloat16` roda, mas é mais lento; `float32` é o caminho
estável, usando ~5,5 GB no total da GPU. Por isso o padrão é `float32`.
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

DEFAULT_MODEL = ROOT / "data" / "models" / "tts" / "qwen3-tts" / "0.6B-Base"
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
    except Exception:  # noqa: BLE001 - nvidia-smi é opcional
        return None


def wav_seconds(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wav:
            rate = wav.getframerate() or 1
            return round(wav.getnframes() / float(rate), 3)
    except Exception:  # noqa: BLE001 - WAV inválido vira zero
        return 0.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", default=str(DEFAULT_MODEL))
    parser.add_argument("--ref-audio", default=str(DEFAULT_REF))
    parser.add_argument("--ref-text", default=DEFAULT_REF_TEXT)
    parser.add_argument("--language", default="Portuguese")
    parser.add_argument(
        "--dtype",
        default="float32",
        choices=["float32", "float16", "bfloat16"],
        help="Dtype do modelo (na GTX 1660 Ti: float32 é o estável/mais rápido)",
    )
    parser.add_argument("--attn", default="sdpa", help="Attention implementation")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument(
        "--x-vector-only",
        action="store_true",
        help="Usa só o embedding do falante (sem ref_text/códigos de referência)",
    )
    parser.add_argument(
        "--out-dir",
        default=str(ROOT / "data" / "models" / "tts" / "qwen3-tts" / "out"),
    )
    parser.add_argument("--text", action="append", default=[])
    parser.add_argument("--out-json", default="")
    args = parser.parse_args()

    model_dir = Path(args.model_dir)
    ref_audio = Path(args.ref_audio)
    if not model_dir.exists():
        print(f"Modelo não encontrado: {model_dir}")
        return 2
    if not args.x_vector_only and not ref_audio.exists():
        print(f"Áudio de referência não encontrado: {ref_audio}")
        return 2

    try:
        import soundfile as sf
        import torch
        from qwen_tts import Qwen3TTSModel
    except Exception as exc:  # noqa: BLE001 - dependência opcional
        print("Ambiente sem qwen-tts/torch CUDA.")
        print(
            "Crie um venv isolado: pip install torch torchaudio "
            "--index-url https://download.pytorch.org/whl/cu126 && pip install qwen-tts"
        )
        print(f"Detalhe: {exc}")
        return 2

    dtype = {
        "float32": torch.float32,
        "float16": torch.float16,
        "bfloat16": torch.bfloat16,
    }[args.dtype]
    cuda = bool(torch.cuda.is_available())
    print(
        f"PyTorch {torch.__version__} · CUDA disponível: {cuda}"
        + (f" ({torch.cuda.get_device_name(0)})" if cuda else "")
    )
    if args.device.startswith("cuda") and not cuda:
        print("CUDA indisponível; ajuste o PyTorch ou use --device cpu.")
        return 2

    before = gpu_memory_mib()
    started = time.perf_counter()
    try:
        model = Qwen3TTSModel.from_pretrained(
            str(model_dir),
            device_map=args.device,
            dtype=dtype,
            attn_implementation=args.attn,
        )
    except Exception as exc:  # noqa: BLE001 - diagnóstico de instalação
        print(f"Falha ao carregar Qwen3-TTS: {type(exc).__name__}: {exc}")
        return 2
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

    prompt_s = 0.0
    try:
        prompt_started = time.perf_counter()
        prompt = model.create_voice_clone_prompt(
            ref_audio=str(ref_audio),
            ref_text=None if args.x_vector_only else args.ref_text,
            x_vector_only_mode=args.x_vector_only,
        )
        prompt_s = round(time.perf_counter() - prompt_started, 2)
        print(f"Prompt de voz criado em {prompt_s}s")
    except Exception as exc:  # noqa: BLE001 - alguns dtypes quebram no carregamento
        print(f"Falha ao criar prompt de voz: {type(exc).__name__}: {exc}")
        return 2

    texts = args.text or SENTENCES
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    for index, text in enumerate(texts, 1):
        out_wav = out_dir / f"qwen_{index:02d}.wav"
        if cuda:
            torch.cuda.synchronize()
            torch.cuda.reset_peak_memory_stats()
        started = time.perf_counter()
        try:
            wavs, sample_rate = model.generate_voice_clone(
                text=text,
                language=args.language,
                voice_clone_prompt=prompt,
                non_streaming_mode=True,
            )
            sf.write(str(out_wav), wavs[0], sample_rate)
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
        "model": "Qwen3-TTS 12Hz 0.6B Base (clone de voz)",
        "model_dir": str(model_dir),
        "device": args.device,
        "dtype": args.dtype,
        "attn": args.attn,
        "language": args.language,
        "x_vector_only": bool(args.x_vector_only),
        "load_seconds": load_s,
        "prompt_seconds": prompt_s,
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
        target.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Resultado JSON: {target}")
    return 0 if ok_rows else 1


if __name__ == "__main__":
    raise SystemExit(main())
