"""Personalidade adaptativa: perfil de estilo local, comandos e prévia.

O perfil fica em `data/style.json` (local, legível e fácil de resetar). Ele entra
no prompt com precedência sobre a persona e também adapta as respostas
determinísticas (modo local) e o ritmo da voz.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import DATA_DIR, Settings

log = logging.getLogger("miko.style")

TONES = ("calmo", "animado", "brincalhao", "direto")
VERBOSITY = ("curta", "media", "longa")
EMOJIS = ("nenhum", "poucos", "muitos")
FORMALITY = ("informal", "neutro", "formal")
PACES = ("devagar", "normal", "rapido")

ENUMS = {
    "tone": TONES,
    "verbosity": VERBOSITY,
    "emojis": EMOJIS,
    "formality": FORMALITY,
    "pace": PACES,
}

TONE_LABEL = {
    "calmo": "calmo",
    "animado": "animado",
    "brincalhao": "brincalhão",
    "direto": "direto",
}
VERBOSITY_LABEL = {"curta": "respostas curtas", "media": "respostas médias", "longa": "respostas longas"}
EMOJI_LABEL = {"nenhum": "sem emojis", "poucos": "poucos emojis", "muitos": "bastante emojis"}
FORMALITY_LABEL = {"informal": "informal", "neutro": "neutro", "formal": "formal"}
PACE_LABEL = {"devagar": "voz mais devagar", "normal": "voz normal", "rapido": "voz mais rápida"}

TONE_PROMPT = {
    "calmo": "calmo e acolhedor, sem pressa",
    "animado": "animado e energético, com exclamações moderadas",
    "brincalhao": "brincalhão, com humor leve e natural",
    "direto": "direto ao ponto, sem rodeios",
}
VERBOSITY_PROMPT = {
    "curta": "responda em 1 a 2 frases",
    "media": "responda em 2 a 4 frases",
    "longa": "pode responder em até 6 frases, com detalhes úteis",
}
EMOJI_PROMPT = {
    "nenhum": "não use emojis",
    "poucos": "use no máximo 1 emoji",
    "muitos": "use 1 a 2 emojis por resposta",
}
FORMALITY_PROMPT = {
    "informal": "informal, com contrações e gírias leves",
    "neutro": "neutro, sem gírias e sem exagero",
    "formal": "formal e educado, sem gírias",
}
HUMOR_PROMPT = {
    0: "sem piadas",
    1: "humor leve, sem exagero",
    2: "pode brincar mais, mas sem perder o respeito",
}

RATE_DELTA = {"devagar": -15, "normal": 0, "rapido": 12}
MAX_TOKENS = {"curta": 140, "media": 240, "longa": 420}
EMOJI_SUFFIX = {"nenhum": "", "poucos": " 🙂", "muitos": " ✨🙂"}

_FORGET_WORDS = ".,;:!?…-\"'“”‘’"


@dataclass
class StyleProfile:
    version: int = 1
    tone: str = "calmo"
    verbosity: str = "media"
    emojis: str = "poucos"
    formality: str = "informal"
    humor: int = 1
    pace: str = "normal"
    nickname: str = ""
    avoid: list[str] = field(default_factory=list)
    sources: dict[str, str] = field(default_factory=dict)
    updated: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "tone": self.tone,
            "verbosity": self.verbosity,
            "emojis": self.emojis,
            "formality": self.formality,
            "humor": self.humor,
            "pace": self.pace,
            "nickname": self.nickname,
            "avoid": list(self.avoid),
            "sources": dict(self.sources),
            "updated": self.updated,
        }


def _clean_nickname(value: object) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip(_FORGET_WORDS).strip()
    return text[:40]


def _clean_avoid(value: object) -> list[str]:
    if isinstance(value, str):
        raw = re.split(r"[,;\n]", value)
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raw = []
    topics: list[str] = []
    seen: set[str] = set()
    for item in raw:
        topic = re.sub(r"\s+", " ", str(item or "")).strip(_FORGET_WORDS).strip()
        if not topic or topic.lower() in seen:
            continue
        seen.add(topic.lower())
        topics.append(topic[:40])
        if len(topics) >= 20:
            break
    return topics


def _coerce(data: dict[str, Any]) -> StyleProfile:
    profile = StyleProfile()
    for key, options in ENUMS.items():
        value = data.get(key)
        if isinstance(value, str) and value in options:
            setattr(profile, key, value)
    try:
        humor = int(data.get("humor", profile.humor))
    except (TypeError, ValueError):
        humor = profile.humor
    profile.humor = max(0, min(2, humor))
    if "nickname" in data:
        profile.nickname = _clean_nickname(data.get("nickname"))
    if "avoid" in data:
        profile.avoid = _clean_avoid(data.get("avoid"))
    sources = data.get("sources")
    if isinstance(sources, dict):
        profile.sources = {str(k): str(v) for k, v in sources.items() if str(v)}
    if isinstance(data.get("updated"), (int, float)):
        profile.updated = float(data["updated"])
    return profile


def _apply(profile: StyleProfile, changes: dict[str, Any], source: str) -> list[str]:
    changed: list[str] = []
    for key, options in ENUMS.items():
        if key not in changes:
            continue
        value = changes.get(key)
        if isinstance(value, str) and value in options and getattr(profile, key) != value:
            setattr(profile, key, value)
            profile.sources[key] = source
            changed.append(key)
    if "humor" in changes:
        try:
            humor = max(0, min(2, int(changes["humor"])))
        except (TypeError, ValueError):
            humor = profile.humor
        if humor != profile.humor:
            profile.humor = humor
            profile.sources["humor"] = source
            changed.append("humor")
    if "nickname" in changes:
        nickname = _clean_nickname(changes["nickname"])
        if nickname != profile.nickname:
            profile.nickname = nickname
            profile.sources["nickname"] = source
            changed.append("nickname")
    if "avoid" in changes:
        avoid = _clean_avoid(changes["avoid"])
        if avoid != profile.avoid:
            profile.avoid = avoid
            profile.sources["avoid"] = source
            changed.append("avoid")
    if changed:
        profile.updated = time.time()
    return changed


class Style:
    def __init__(self, settings: Settings, path: Path | None = None) -> None:
        self.settings = settings
        self.path = path or DATA_DIR / "style.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.profile = self.load()

    # ----------------------------------------------------------- persistência

    def load(self) -> StyleProfile:
        if not self.path.exists():
            return StyleProfile()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("perfil de estilo inválido, usando o padrão: %s", exc)
            return StyleProfile()
        if not isinstance(data, dict):
            return StyleProfile()
        return _coerce(data)

    def save(self) -> None:
        handle = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", delete=False, dir=self.path.parent, encoding="utf-8"
            ) as tmp:
                handle = tmp
                json.dump(self.profile.to_dict(), tmp, ensure_ascii=False, indent=2)
                tmp.write("\n")
            os.replace(handle.name, self.path)
        except Exception:
            if handle is not None:
                try:
                    os.unlink(handle.name)
                except OSError:
                    pass
            raise

    def update(self, changes: dict[str, Any], source: str = "ui") -> list[str]:
        changed = _apply(self.profile, changes, source)
        if changed:
            self.save()
        return changed

    def reset(self) -> None:
        self.profile = StyleProfile()
        self.save()

    # -------------------------------------------------------------- utilidades

    def as_dict(self) -> dict[str, Any]:
        data = self.profile.to_dict()
        data["summary"] = self.summary()
        return data

    def summary(self) -> str:
        return _summary(self.profile)

    def call_name(self) -> str:
        return self.profile.nickname or self.settings.user.get("name") or "você"

    def emoji(self) -> str:
        return EMOJI_SUFFIX.get(self.profile.emojis, "")

    def rate_delta(self) -> int:
        return RATE_DELTA.get(self.profile.pace, 0)

    def max_tokens(self, cap: int) -> int:
        limit = MAX_TOKENS.get(self.profile.verbosity, MAX_TOKENS["media"])
        return max(80, min(int(cap or limit), limit))

    def prompt_block(self) -> str:
        profile = self.profile
        lines = [
            f"- Tom: {TONE_PROMPT.get(profile.tone, TONE_PROMPT['calmo'])}.",
            f"- Tamanho: {VERBOSITY_PROMPT.get(profile.verbosity, VERBOSITY_PROMPT['media'])}.",
            f"- Emojis: {EMOJI_PROMPT.get(profile.emojis, EMOJI_PROMPT['poucos'])}.",
            f"- Formalidade: {FORMALITY_PROMPT.get(profile.formality, FORMALITY_PROMPT['informal'])}.",
            f"- Humor: {HUMOR_PROMPT.get(profile.humor, HUMOR_PROMPT[1])}.",
            "- Evite repetir aberturas e bordões; soe natural e varie o jeito de começar.",
        ]
        if profile.nickname:
            lines.append(f'- Chame o usuário de "{profile.nickname}".')
        if profile.avoid:
            lines.append("- Evite os assuntos: " + ", ".join(profile.avoid) + ".")
        if profile.pace != "normal":
            lines.append(
                f"- Ritmo da fala: {PACE_LABEL.get(profile.pace, 'normal')} (a voz já ajusta)."
            )
        return (
            "\n\n# Estilo atual (prevalece sobre a persona)\n"
            + "\n".join(lines)
            + "\nMantenha esse estilo em todas as respostas."
        )

    # --------------------------------------------------------------- comandos

    def handle(self, text: str) -> tuple[str, list[str]] | None:
        raw = re.sub(r"\s+", " ", (text or "").strip())
        if not raw or len(raw) > 400:
            return None
        low = raw.lower().strip(_FORGET_WORDS)

        def done(changes: dict[str, Any], message: str) -> tuple[str, list[str]]:
            changed = self.update(changes, source="chat")
            return message + self.emoji(), changed

        if re.search(r"\b(?:volte|volta)\s+(?:ao|pro)\s+(?:seu\s+)?(?:jeito\s+)?(?:normal|padr[ãa]o)\b", low):
            self.reset()
            return "Pronto, voltei ao meu jeito padrão.", ["reset"]

        if re.search(r"\b(?:volte|volta)\s+(?:ao|pro)\s+seu\s+jeito\s+de\s+antes\b", low):
            self.reset()
            return "Pronto, voltei ao meu jeito padrão.", ["reset"]

        match = re.search(r"\b(?:n[ãa]o\s+fale|nao\s+fale|evite\s+falar|n[ãa]o\s+toque)\s+(?:sobre|no\s+assunto\s+de)\s+(.+)$", low)
        if match:
            topic = match.group(1).strip(_FORGET_WORDS)
            if topic:
                avoid = list(self.profile.avoid)
                avoid.append(topic)
                return done({"avoid": avoid}, f"Combinado, evito falar sobre {topic}.")

        match = re.search(r"\bme\s+cham[ae]\s+(?:de\s+|como\s+)?(.+)$", raw, re.IGNORECASE)
        if match:
            nickname = _clean_nickname(match.group(1))
            if nickname:
                return done({"nickname": nickname}, f"Combinado, vou te chamar de {nickname}.")
            return None

        if re.search(r"\b(?:fale|fala|falar|pode\s+falar)\s+(?:bem\s+)?mais\s+devagar\b", low):
            return done({"pace": "devagar"}, "Pronto, vou falar mais devagar.")
        if re.search(r"\b(?:fale|fala|falar|pode\s+falar)\s+(?:bem\s+)?mais\s+r[áa]pido\b", low):
            return done({"pace": "rapido"}, "Pronto, vou falar mais rápido.")
        if re.search(r"\b(?:fale|fala|responda|seja)\s+(?:de\s+forma\s+)?mais\s+(?:curt[ao]|breve|objetiv[ao])\b|\brespostas?\s+mais\s+curtas?\b", low):
            return done({"verbosity": "curta"}, "Certo, vou responder de forma mais curta.")
        if re.search(r"\b(?:pode|pode\s+se)\s+alongar\b|\bmais\s+detalhes\b|\brespostas?\s+mais\s+longas?\b|\bfale\s+mais\b", low):
            return done({"verbosity": "longa"}, "Combinado, posso me alongar mais quando fizer sentido.")
        if re.search(r"\bsem\s+brincadeiras?\b|\bpare\s+de\s+brincar\b|\bmais\s+s[ée]ri[ao]\b|\bmenos\s+brincadeiras?\b", low):
            return done({"tone": "direto", "humor": 0}, "Entendido, vou ser mais direta.")
        if re.search(r"\bmais\s+engra[çc]ad[ao]\b|\bmais\s+divertid[ao]\b|\bmais\s+brincalhon[ao]\b", low):
            return done({"tone": "brincalhao", "humor": 2}, "Boa, vou soltar um pouco mais o humor.")
        if re.search(r"\bsem\s+emojis?\b|\bn[ãa]o\s+use\s+emojis?\b|\bnada\s+de\s+emojis?\b|\bpara\s+de\s+usar\s+emojis?\b", low):
            return done({"emojis": "nenhum"}, "Certo, sem emojis.")
        if re.search(r"\b(?:pode|use|usa|quero)\s+(?:mais\s+)?emojis?\b", low):
            return done({"emojis": "poucos"}, "Certo, posso usar emojis com moderação.")
        if re.search(r"\bmais\s+formal\b|\bseja\s+formal\b", low):
            return done({"formality": "formal"}, "Certo, vou manter um tom mais formal.")
        if re.search(r"\bmais\s+informal\b|\bpode\s+ser\s+informal\b", low):
            return done({"formality": "informal"}, "Boa, vou falar de um jeito mais solto.")
        if re.search(r"\bmais\s+calm[ao]\b|\bfale\s+com\s+calma\b|\bseja\s+mais\s+calm[ao]\b", low):
            return done({"tone": "calmo"}, "Combinado, vou manter a calma.")
        if re.search(r"\bmais\s+animad[ao]\b|\bmais\s+energia\b|\bmais\s+empolgad[ao]\b", low):
            return done({"tone": "animado"}, "Boa! Vou colocar mais energia nas respostas.")
        return None

    # ------------------------------------------------------------- aprendizados

    def absorb_items(self, items: list[dict[str, Any]]) -> list[str]:
        """Importa apelido/estilo a partir de aprendizados (sem inferir emoções)."""
        changes: dict[str, Any] = {}
        for item in items or []:
            kind = item.get("kind")
            content = str(item.get("content") or "")
            low = content.lower()
            if kind == "name":
                match = re.search(r"chamad[oa]\s+de\s+(.+)$", content, re.IGNORECASE)
                if match:
                    nickname = _clean_nickname(match.group(1))
                    if nickname and nickname != self.profile.nickname:
                        changes["nickname"] = nickname
                continue
            if kind == "style":
                if "devagar" in low:
                    changes["pace"] = "devagar"
                elif "r[áa]pido" in low or "rapido" in low:
                    changes["pace"] = "rapido"
                if "curt" in low or "breve" in low or "objetiv" in low:
                    changes["verbosity"] = "curta"
                elif "detalh" in low or "along" in low or "long" in low:
                    changes["verbosity"] = "longa"
                if "engra" in low or "divertid" in low or "brincalh" in low:
                    if "n[ãa]o" in low or "nao" in low:
                        changes["tone"] = "direto"
                        changes["humor"] = 0
                    else:
                        changes["tone"] = "brincalhao"
                        changes["humor"] = 2
                if "s[ée]ri" in low or "seria" in low:
                    changes["tone"] = "direto"
                if "formal" in low and "informal" not in low:
                    changes["formality"] = "formal"
                elif "informal" in low:
                    changes["formality"] = "informal"
                if "calm" in low or "carinh" in low:
                    changes["tone"] = "calmo"
                if "animad" in low or "energia" in low or "empolgad" in low:
                    changes["tone"] = "animado"
                if "emoji" in low:
                    changes["emojis"] = "nenhum" if ("n[ãa]o" in low or "nao" in low or "sem" in low) else "poucos"
            elif kind == "dislike":
                if "emoji" in low:
                    changes["emojis"] = "nenhum"
                if "piada" in low or "brincadeira" in low:
                    changes["humor"] = 0
                if "formalidade" in low:
                    changes["formality"] = "informal"
        changed = _apply(self.profile, changes, "aprendizado")
        if changed:
            self.save()
        return changed

    def import_learnings(self, learning: Any) -> list[str]:
        changed = self.absorb_items(learning.all(limit=400))
        return changed

    # ----------------------------------------------------------------- prévia

    def preview(self, changes: dict[str, Any]) -> dict[str, Any]:
        profile = _coerce(self.profile.to_dict())
        _apply(profile, changes, "preview")
        return {
            "profile": profile.to_dict(),
            "summary": _summary(profile),
            "samples": self._samples(profile),
        }

    def sample_replies(self) -> dict[str, str]:
        return self._samples(self.profile)

    def _samples(self, profile: StyleProfile) -> dict[str, str]:
        name = profile.nickname or self.settings.user.get("name") or ""
        sufixo = EMOJI_SUFFIX.get(profile.emojis, "")
        vocativo = f", {name}" if name else ""
        if profile.tone == "animado":
            greeting = f"Oi{vocativo}! Que bom te ver por aqui!"
        elif profile.tone == "brincalhao":
            greeting = f"E aí{vocativo}! Pronto para mais um papo?"
        elif profile.tone == "direto":
            greeting = f"Oi{vocativo}. Em que posso ajudar?"
        else:
            greeting = f"Oi{vocativo}. Como você está hoje?"
        greeting += sufixo

        if profile.verbosity == "curta":
            offline = "Estou no modo local: respondo com o que aprendi e com seus arquivos."
        elif profile.verbosity == "longa":
            offline = (
                "Estou funcionando no modo local, sem internet. Consigo lembrar do que você "
                "me ensinou, listar e ler arquivos da pasta de trabalho, transcrever áudios e "
                "conversar de forma simples. Para respostas mais ricas, ative o modelo local."
            )
        else:
            offline = (
                "Estou no modo local: uso o que aprendi, seus arquivos e a memória. "
                "Para conversas mais ricas, dá para ligar o modelo local."
            )
        offline += sufixo

        empathy = "Poxa, sinto muito que você esteja assim. Quer me contar o que aconteceu?"
        if profile.tone == "brincalhao" and profile.humor > 0:
            empathy = "Poxa, que chato. Quer me contar o que aconteceu? Prometo não fazer piada agora."
        elif profile.tone == "direto":
            empathy = "Sinto muito. O que aconteceu?"
        if profile.formality == "formal":
            empathy = "Sinto muito por isso. Se quiser, conte-me o que aconteceu."
        empathy += sufixo
        return {"greeting": greeting, "offline": offline, "empathy": empathy}


def _summary(profile: StyleProfile) -> str:
    parts = [
        TONE_LABEL.get(profile.tone, profile.tone),
        VERBOSITY_LABEL.get(profile.verbosity, profile.verbosity),
        EMOJI_LABEL.get(profile.emojis, profile.emojis),
    ]
    if profile.formality != "informal":
        parts.append(FORMALITY_LABEL.get(profile.formality, profile.formality))
    if profile.pace != "normal":
        parts.append(PACE_LABEL.get(profile.pace, profile.pace))
    return " · ".join(parts)
