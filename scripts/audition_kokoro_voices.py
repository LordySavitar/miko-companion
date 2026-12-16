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

SAMPLES_DIR = ROOT / "data" / "models" / "kokoro" / "samples"
DEFAULT_OUT = SAMPLES_DIR / "audicao_miko"

ROUND1_VOICES: list[dict] = [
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

ROUND2_VOICES: list[dict] = [
    {
        "id": "00_ref_miko_gotica",
        "label": "Ref. Miko gótica (rodada 1)",
        "description": "Referência da rodada 1",
        "weights": {"pf_dora": 0.65, "af_nicole": 0.20, "af_sky": 0.15},
        "speed": 1.06,
    },
    {
        "id": "01_ref_ravena_br",
        "label": "Ref. Ravena BR (rodada 1)",
        "description": "Referência da rodada 1",
        "weights": {"pf_dora": 0.60, "af_nicole": 0.25, "af_kore": 0.15},
        "speed": 1.08,
    },
    {
        "id": "02_ref_akali_br",
        "label": "Ref. Akali BR (rodada 1)",
        "description": "Referência da rodada 1",
        "weights": {"pf_dora": 0.65, "af_aoede": 0.20, "af_sky": 0.15},
        "speed": 1.14,
    },
    {
        "id": "10_miko_gotica_mais_sopro",
        "label": "Miko gótica + sopro",
        "description": "Mais af_nicole, ritmo mais lento: mais sexy/sussurrado",
        "weights": {"pf_dora": 0.55, "af_nicole": 0.30, "af_sky": 0.15},
        "speed": 1.00,
    },
    {
        "id": "11_miko_gotica_rouca",
        "label": "Miko gótica mais grave/rouca",
        "description": "Adiciona af_kore (mais grave) e reduz af_sky",
        "weights": {"pf_dora": 0.55, "af_nicole": 0.25, "af_sky": 0.10, "af_kore": 0.10},
        "speed": 0.98,
    },
    {
        "id": "12_miko_gotica_latina",
        "label": "Miko gótica + toque latino",
        "description": "Sopro + if_sara para um timbre mais sensual",
        "weights": {"pf_dora": 0.52, "af_nicole": 0.25, "if_sara": 0.13, "af_sky": 0.10},
        "speed": 1.00,
    },
    {
        "id": "20_ravena_mais_sopro",
        "label": "Ravena + sopro/calor",
        "description": "Mais af_nicole e velocidade menor: mais intimista",
        "weights": {"pf_dora": 0.52, "af_nicole": 0.33, "af_kore": 0.15},
        "speed": 1.00,
    },
    {
        "id": "21_ravena_rouca_grave",
        "label": "Ravena mais grave/rouca",
        "description": "Adiciona af_alloy (voz mais grave) e desacelera",
        "weights": {
            "pf_dora": 0.52,
            "af_nicole": 0.28,
            "af_kore": 0.15,
            "af_alloy": 0.05,
        },
        "speed": 0.98,
    },
    {
        "id": "22_ravena_sensual",
        "label": "Ravena sensual",
        "description": "Sopro + if_sara + af_kore: mais grave e latina",
        "weights": {"pf_dora": 0.48, "af_nicole": 0.27, "if_sara": 0.15, "af_kore": 0.10},
        "speed": 1.00,
    },
    {
        "id": "30_akali_mais_sopro",
        "label": "Akali + sopro (punk sexy)",
        "description": "Mais af_nicole e um pouco mais lenta, sem perder atitude",
        "weights": {"pf_dora": 0.58, "af_aoede": 0.17, "af_sky": 0.10, "af_nicole": 0.15},
        "speed": 1.06,
    },
    {
        "id": "31_akali_rouca",
        "label": "Akali mais rouca/grave",
        "description": "Adiciona af_nicole e af_kore ao brilho punk",
        "weights": {
            "pf_dora": 0.55,
            "af_aoede": 0.18,
            "af_sky": 0.10,
            "af_nicole": 0.12,
            "af_kore": 0.05,
        },
        "speed": 1.04,
    },
    {
        "id": "32_akali_sensual",
        "label": "Akali sensual",
        "description": "Sopro + if_sara + af_aoede num ritmo punk mais cadenciado",
        "weights": {
            "pf_dora": 0.55,
            "af_aoede": 0.15,
            "af_sky": 0.10,
            "af_nicole": 0.12,
            "if_sara": 0.08,
        },
        "speed": 1.05,
    },
]

ROUND3_VOICES: list[dict] = [
    {
        "id": "00_ref_20_ravena_mais_sopro",
        "label": "Ref. Ravena + sopro/calor (rodada 2)",
        "description": "Favorita da rodada 2",
        "weights": {"pf_dora": 0.52, "af_nicole": 0.33, "af_kore": 0.15},
        "speed": 1.00,
    },
    {
        "id": "01_ref_22_ravena_sensual",
        "label": "Ref. Ravena sensual (rodada 2)",
        "description": "Favorita da rodada 2",
        "weights": {"pf_dora": 0.48, "af_nicole": 0.27, "if_sara": 0.15, "af_kore": 0.10},
        "speed": 1.00,
    },
    {
        "id": "02_ref_30_akali_mais_sopro",
        "label": "Ref. Akali + sopro (rodada 2)",
        "description": "Favorita da rodada 2",
        "weights": {"pf_dora": 0.58, "af_aoede": 0.17, "af_sky": 0.10, "af_nicole": 0.15},
        "speed": 1.06,
    },
    {
        "id": "03_ref_32_akali_sensual",
        "label": "Ref. Akali sensual (rodada 2)",
        "description": "Favorita da rodada 2",
        "weights": {
            "pf_dora": 0.55,
            "af_aoede": 0.15,
            "af_sky": 0.10,
            "af_nicole": 0.12,
            "if_sara": 0.08,
        },
        "speed": 1.05,
    },
    {
        "id": "10_ravena_sopro_plus",
        "label": "Ravena + sopro/calor Plus",
        "description": "Mais sopro e um pouco mais lenta que a favorita",
        "weights": {"pf_dora": 0.50, "af_nicole": 0.35, "af_kore": 0.15},
        "speed": 0.98,
    },
    {
        "id": "11_ravena_sensual_plus",
        "label": "Ravena sensual Plus",
        "description": "Mais if_sara e af_nicole, timbre mais latino e íntimo",
        "weights": {"pf_dora": 0.45, "af_nicole": 0.28, "if_sara": 0.17, "af_kore": 0.10},
        "speed": 1.00,
    },
    {
        "id": "20_akali_sopro_plus",
        "label": "Akali + sopro Plus",
        "description": "Mais sopro e ritmo um pouco mais cadenciado",
        "weights": {"pf_dora": 0.55, "af_aoede": 0.17, "af_sky": 0.10, "af_nicole": 0.18},
        "speed": 1.04,
    },
    {
        "id": "21_akali_sensual_plus",
        "label": "Akali sensual Plus",
        "description": "Mais af_nicole e if_sara, atitude punk mais sedosa",
        "weights": {
            "pf_dora": 0.52,
            "af_aoede": 0.15,
            "af_sky": 0.10,
            "af_nicole": 0.13,
            "if_sara": 0.10,
        },
        "speed": 1.03,
    },
    {
        "id": "30_miko_hibrida_equilibrada",
        "label": "Miko híbrida equilibrada",
        "description": "Ponte entre Ravena sensual e Akali + sopro",
        "weights": {
            "pf_dora": 0.52,
            "af_nicole": 0.26,
            "af_aoede": 0.10,
            "if_sara": 0.07,
            "af_sky": 0.05,
        },
        "speed": 1.03,
    },
    {
        "id": "31_miko_hibrida_sensual",
        "label": "Miko híbrida sensual",
        "description": "Mais sopro e toque latino, com um resto de brilho jovem",
        "weights": {
            "pf_dora": 0.50,
            "af_nicole": 0.26,
            "if_sara": 0.12,
            "af_aoede": 0.08,
            "af_sky": 0.04,
        },
        "speed": 1.02,
    },
    {
        "id": "32_miko_hibrida_punk",
        "label": "Miko híbrida punk",
        "description": "Mais atitude de Akali, sem perder o sopro sensual",
        "weights": {
            "pf_dora": 0.54,
            "af_nicole": 0.20,
            "af_aoede": 0.12,
            "if_sara": 0.06,
            "af_sky": 0.08,
        },
        "speed": 1.06,
    },
]

ROUND4_VOICES: list[dict] = [
    {
        "id": "00_ref_10_ravena_sopro_plus",
        "label": "Ref. Ravena + sopro/calor Plus (rodada 3)",
        "description": "Favorita da rodada 3",
        "weights": {"pf_dora": 0.50, "af_nicole": 0.35, "af_kore": 0.15},
        "speed": 0.98,
    },
    {
        "id": "01_ref_11_ravena_sensual_plus",
        "label": "Ref. Ravena sensual Plus (rodada 3)",
        "description": "Favorita da rodada 3",
        "weights": {"pf_dora": 0.45, "af_nicole": 0.28, "if_sara": 0.17, "af_kore": 0.10},
        "speed": 1.00,
    },
    {
        "id": "02_ref_21_akali_sensual_plus",
        "label": "Ref. Akali sensual Plus (rodada 3)",
        "description": "Favorita da rodada 3",
        "weights": {
            "pf_dora": 0.52,
            "af_aoede": 0.15,
            "af_sky": 0.10,
            "af_nicole": 0.13,
            "if_sara": 0.10,
        },
        "speed": 1.03,
    },
    {
        "id": "03_ref_32_miko_hibrida_punk",
        "label": "Ref. Miko híbrida punk (rodada 3)",
        "description": "Favorita da rodada 3",
        "weights": {
            "pf_dora": 0.54,
            "af_nicole": 0.20,
            "af_aoede": 0.12,
            "if_sara": 0.06,
            "af_sky": 0.08,
        },
        "speed": 1.06,
    },
    {
        "id": "10_final_media_4",
        "label": "Final A — Média das 4 favoritas",
        "description": "Equilíbrio total entre as quatro direções escolhidas",
        "weights": {
            "pf_dora": 0.50,
            "af_nicole": 0.24,
            "af_kore": 0.06,
            "if_sara": 0.08,
            "af_aoede": 0.07,
            "af_sky": 0.05,
        },
        "speed": 1.02,
    },
    {
        "id": "11_final_ponte_sensual",
        "label": "Final B — Ponte sensual (Ravena + Akali)",
        "description": "Mistura direta de Ravena sensual Plus com Akali sensual Plus",
        "weights": {
            "pf_dora": 0.485,
            "af_nicole": 0.205,
            "if_sara": 0.135,
            "af_kore": 0.05,
            "af_aoede": 0.075,
            "af_sky": 0.05,
        },
        "speed": 1.02,
    },
    {
        "id": "12_final_calor_ravensensual",
        "label": "Final C — Ravena sensual/calor",
        "description": "Mais sopro, timbre mais grave e íntimo; direção Ravena",
        "weights": {
            "pf_dora": 0.48,
            "af_nicole": 0.31,
            "af_kore": 0.12,
            "if_sara": 0.09,
        },
        "speed": 0.99,
    },
    {
        "id": "13_final_punk_atitude",
        "label": "Final D — Akali punk/sensual",
        "description": "Mais brilho, atitude e ritmo; direção Akali",
        "weights": {
            "pf_dora": 0.53,
            "af_nicole": 0.165,
            "af_aoede": 0.135,
            "af_sky": 0.09,
            "if_sara": 0.08,
        },
        "speed": 1.05,
    },
]

ROUNDS: dict[str, list[dict]] = {
    "1": ROUND1_VOICES,
    "2": ROUND2_VOICES,
    "3": ROUND3_VOICES,
    "4": ROUND4_VOICES,
}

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


def write_html(
    path: Path, rows: list[dict], voices: list[dict], *, round_id: str = "1"
) -> None:
    intros = {
        "1": (
            "Blends gerados localmente com fonemas pt-BR (<code>lang=\"pt-br\"</code>). "
            "Escute as três falas de cada opção e escolha 2–3 favoritas. A primeira é a "
            "voz atual (<code>pf_dora</code>) para comparação."
        ),
        "2": (
            "Rodada 2 — refinamento das favoritas (Ravena BR, Akali BR e Miko gótica) "
            "com mais sopro, timbre mais grave e ritmo mais lento para buscar um tom "
            "mais rouco e sensual. As três primeiras são as referências da rodada 1."
        ),
        "3": (
            "Rodada 3 — refinamento das quatro favoritas da rodada 2 (Ravena + sopro/calor, "
            "Ravena sensual, Akali + sopro e Akali sensual), com versões Plus e três "
            "híbridas Miko que misturam as duas direções."
        ),
        "4": (
            "Rodada 4 — finalistas: média das quatro favoritas da rodada 3 e blends "
            "diretos entre as direções Ravena sensual/calor e Akali punk/sensual. "
            "Escolha a voz oficial da Miko."
        ),
    }
    intro = intros.get(round_id, f"Rodada {round_id} — audição de vozes Kokoro.")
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
<h1>Miko — audição de vozes Kokoro (rodada {html.escape(round_id)})</h1>
<p class="intro">{intro}</p>
<div class="grid">{''.join(cards)}</div>
</body>
</html>
"""
    path.write_text(page, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", choices=sorted(ROUNDS), default="1")
    parser.add_argument("--out-dir", default="")
    args = parser.parse_args()
    voices = ROUNDS[args.round]
    default_out = (
        DEFAULT_OUT if args.round == "1" else SAMPLES_DIR / f"audicao_miko_rodada{args.round}"
    )
    out_dir = Path(args.out_dir) if args.out_dir else default_out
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
    for voice in voices:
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
        "round": args.round,
        "voices": voices,
        "lines": LINES,
        "rows": rows,
        "generated_seconds": round(time.perf_counter() - started, 2),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_html(out_dir / "index.html", rows, voices, round_id=args.round)
    print(f"\n{len(rows)} WAVs em {out_dir}")
    print(f"Playlist: {out_dir / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
