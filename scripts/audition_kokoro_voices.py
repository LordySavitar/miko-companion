r"""Gera uma audição de vozes/blends do Kokoro para a identidade da Miko.

Os blends são médias ponderadas dos vetores de estilo de ``voices-v1.0.bin``
(shape ``[510, 1, 256]``) e são passados diretamente ao ``kokoro-onnx``, sem
treinar nem alterar o modelo. Os WAVs, um ``manifest.json`` e uma página
``index.html`` com players ficam em ``data/models/kokoro/samples/audicao_miko``
(fora do git).

Uso:
    .\.venv\Scripts\python.exe scripts\audition_kokoro_voices.py
"""

from __future__ import annotations

import argparse
import html
import json
import sys
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.tts_kokoro import VOICES_FILE, KokoroEngine

DEFAULT_OUT = ROOT / "data" / "models" / "kokoro" / "samples" / "audicao_miko"

VOICES: list[dict] = [
    {
        "id": "00_pf_dora_atual",
        "label": "Base atual — pf_dora",
        "description": "Voz pt-BR atual, sem blend",
        "weights": {"pf_dora": 1.0},
        "speed": 1.0,
    },
    {
        "id": "01_miko_gotica",
        "label": "Miko gótica (ponte)",
        "description": "Clareza pt-BR + sopro + faísca jovem",
        "weights": {"pf_dora": 0.65, "af_nicole": 0.20, "af_sky": 0.15},
        "speed": 1.06,
    },
    {
        "id": "02_ravena_br",
        "label": "Ravena BR (seca/baixa)",
        "description": "Mais grave, calma, seca e irônica",
        "weights": {"pf_dora": 0.60, "af_nicole": 0.25, "af_kore": 0.15},
        "speed": 1.08,
    },
    {
        "id": "03_vampira_br",
        "label": "Vampira BR (rouca/calorosa)",
        "description": "Sopro, calor e deboche",
        "weights": {"pf_dora": 0.65, "af_nicole": 0.20, "af_aoede": 0.15},
        "speed": 1.08,
    },
    {
        "id": "04_akali_br",
        "label": "Akali BR (punk/elétrica)",
        "description": "Mais rápida, brilhante e atrevida",
        "weights": {"pf_dora": 0.65, "af_aoede": 0.20, "af_sky": 0.15},
        "speed": 1.14,
    },
    {
        "id": "05_miko_completa",
        "label": "Miko completa",
        "description": "Equilíbrio entre as três referências",
        "weights": {
            "pf_dora": 0.60,
            "af_nicole": 0.20,
            "af_aoede": 0.12,
            "af_sky": 0.08,
        },
        "speed": 1.10,
    },
    {
        "id": "06_ponte_latina",
        "label": "Ponte latina",
        "description": "Timbre espanhol/português para testar naturalidade",
        "weights": {"pf_dora": 0.55, "ef_dora": 0.25, "af_nicole": 0.20},
        "speed": 1.08,
    },
]

LINES: list[dict] = [
    {
        "id": "ravena_seca",
        "label": "Seca / Ravena",
        "text": "Tudo bem. Se precisar de mim, eu estou por aqui. Só não faz barulho.",
    },
    {
        "id": "akali_punk",
        "label": "Punk / Akali",
        "text": (
            "Calma lá! Você achou mesmo que eu ia ficar paradinha? "
            "Vem, que hoje eu tô inspirada!"
        ),
    },
    {
        "id": "vampira_deboche",
        "label": "Deboche / Vampira",
        "text": "Relaxa, docinho. Eu não mordo… pelo menos não hoje.",
    },
]


def mix_voice(bank: np.lib.npyio.NpzFile, weights: dict[str, float]) -> np.ndarray:
    total = sum(weights.values())
    if total <= 0:
        raise ValueError("Pesos do blend precisam ser positivos.")
    mixed: np.ndarray | None = None
    for name, weight in weights.items():
        if name not in bank:
            raise KeyError(f"Voz não encontrada em {VOICES_FILE}: {name}")
        data = np.asarray(bank[name], dtype=np.float32)
        part = data * np.float32(weight / total)
        mixed = part if mixed is None else mixed + part
    assert mixed is not None
    return np.ascontiguousarray(mixed, dtype=np.float32)


def save_wav(path: Path, samples: np.ndarray, sample_rate: int) -> None:
    pcm = np.asarray(samples, dtype=np.float32)
    pcm = np.clip(pcm, -1.0, 1.0)
    pcm16 = (pcm * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(int(sample_rate))
        wav.writeframes(pcm16.tobytes())


def seconds_of(path: Path) -> float:
    with wave.open(str(path), "rb") as wav:
        return round(wav.getnframes() / float(wav.getframerate() or 1), 2)


def write_html(path: Path, rows: list[dict], voices: list[dict]) -> None:
    by_voice: dict[str, list[dict]] = {}
    for row in rows:
        by_voice.setdefault(row["voice_id"], []).append(row)
    cards: list[str] = []
    for voice in voices:
        voice_rows = by_voice.get(voice["id"], [])
        recipe = " + ".join(
            f"{name} {round(weight * 100)}%"
            for name, weight in voice["weights"].items()
        )
        audios = "\n".join(
            f"""
          <div class="line">
            <div class="line-label">{html.escape(row['line_label'])}</div>
            <audio controls preload="none" src="{html.escape(row['wav'])}"></audio>
            <div class="meta">{row['seconds']:.2f}s · {html.escape(row['wav'])}</div>
          </div>"""
            for row in voice_rows
        )
        cards.append(
            f"""
        <section class="card">
          <h2>{html.escape(voice['label'])}</h2>
          <p class="desc">{html.escape(voice['description'])}</p>
          <p class="recipe">{html.escape(recipe)} · speed {voice['speed']:.2f}×</p>
          {audios}
        </section>"""
        )
    page = f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Miko — audição de vozes Kokoro</title>
<style>
  :root {{ color-scheme: dark; --bg:#120f18; --card:#1c1726; --ink:#f1e9ff;
           --muted:#b7a8cc; --accent:#a970ff; --line:#332a45; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; padding:24px; background:radial-gradient(circle at top,#251a36,#120f18 55%);
         color:var(--ink); font-family:system-ui,Segoe UI,sans-serif; }}
  h1 {{ margin:0 0 6px; font-size:1.6rem; }}
  .intro {{ color:var(--muted); margin:0 0 22px; max-width:900px; line-height:1.5; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:16px; }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:16px;
          padding:16px 18px; box-shadow:0 10px 30px #0004; }}
  h2 {{ margin:0 0 4px; font-size:1.12rem; color:#d9c4ff; }}
  .desc {{ margin:0 0 6px; color:var(--ink); font-size:.92rem; }}
  .recipe {{ margin:0 0 12px; color:var(--muted); font-size:.8rem; }}
  .line {{ border-top:1px solid var(--line); padding-top:10px; margin-top:10px; }}
  .line-label {{ font-size:.85rem; color:var(--accent); font-weight:600; margin-bottom:4px; }}
  audio {{ width:100%; }}
  .meta {{ color:var(--muted); font-size:.72rem; margin-top:2px; }}
</style>
</head>
<body>
<h1>Miko — audição de vozes Kokoro</h1>
<p class="intro">Blends gerados localmente com fonemas pt-BR (<code>lang="pt-br"</code>).
Escute as três falas de cada opção e escolha 2–3 favoritas. A primeira é a voz atual
(<code>pf_dora</code>) para comparação.</p>
<div class="grid">{''.join(cards)}</div>
</body>
</html>
"""
    path.write_text(page, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not VOICES_FILE.is_file():
        print(f"Arquivo de vozes não encontrado: {VOICES_FILE}")
        return 2

    bank = np.load(str(VOICES_FILE), allow_pickle=True)
    wrapper = KokoroEngine("pf_dora")
    wrapper._load()  # reutiliza o mesmo carregamento/espeak do app
    engine = wrapper._engine
    if engine is None:
        print("Não consegui carregar o Kokoro.")
        return 2

    rows: list[dict] = []
    started = time.perf_counter()
    for voice in VOICES:
        pack = mix_voice(bank, voice["weights"])
        for line in LINES:
            filename = f"{voice['id']}__{line['id']}.wav"
            target = out_dir / filename
            samples, sample_rate = engine.create(  # type: ignore[attr-defined]
                line["text"],
                voice=pack,
                speed=float(voice["speed"]),
                lang="pt-br",
            )
            save_wav(target, samples, sample_rate)
            seconds = seconds_of(target)
            rows.append(
                {
                    "voice_id": voice["id"],
                    "voice_label": voice["label"],
                    "weights": voice["weights"],
                    "speed": voice["speed"],
                    "line_id": line["id"],
                    "line_label": line["label"],
                    "text": line["text"],
                    "wav": filename,
                    "seconds": seconds,
                }
            )
            print(f"{filename} · {seconds:.2f}s")

    manifest = {
        "lang": "pt-br",
        "voices": VOICES,
        "lines": LINES,
        "rows": rows,
        "generated_seconds": round(time.perf_counter() - started, 2),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_html(out_dir / "index.html", rows, VOICES)
    print(f"\n{len(rows)} WAVs em {out_dir}")
    print(f"Playlist: {out_dir / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
