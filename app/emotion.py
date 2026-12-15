"""Detecção leve de emoção em pt-BR para sincronizar expressões com a voz.

Não usa LLM: é uma heurística determinística baseada em ações entre parênteses
(da persona) e marcadores de texto. O cliente aplica a emoção no início do áudio
da frase, então a expressão segue o relógio da fala como a boca.
"""

from __future__ import annotations

import re
import unicodedata

EMOTIONS = ("neutral", "happy", "sad", "angry", "surprised", "thinking", "relaxed")

_ACTION_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("happy", ("sorri", "sorriso", "gargalha", "ri ", "risada", "pisca")),
    ("sad", ("suspira", "olha para baixo", "olhos baixos", "encolhe")),
    ("surprised", ("olhos arregalados", "arregala", "espanta", "surpresa")),
    ("angry", ("franze", "bufa", "cruza os braços", "irritada")),
    ("thinking", ("pensa", "coça", "olha para o lado", "inclina a cabeça")),
    ("relaxed", ("sorriso leve", "relaxa", "respira fundo")),
)

_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "sad",
        (
            "que pena",
            "sinto muito",
            "triste",
            "chateado",
            "chateada",
            "chorar",
            "chorando",
            "saudade",
            "pesado",
            "cansado",
            "cansada",
            "exausto",
            "sem forcas",
            "melhoras",
            "nao foi bem",
            "falhei",
            "perdi",
            "meus pesames",
        ),
    ),
    (
        "angry",
        (
            "raiva",
            "odio",
            "absurdo",
            "irritante",
            "revoltante",
            "nao acredito",
            "que saco",
            "pessimo",
            "ridiculo",
            "injusto",
        ),
    ),
    (
        "surprised",
        (
            "uau",
            "nossa",
            "serio",
            "caramba",
            "que isso",
            "olha isso",
            "nao esperava",
            "surpres",
            "meu deus",
            "olha so",
            "achei!",
        ),
    ),
    (
        "happy",
        (
            "que bom",
            "gostei",
            "adoro",
            "amo isso",
            "feliz",
            "parabens",
            "boa noticia",
            "legal",
            "demais",
            "incrivel",
            "maravilh",
            "show",
            "top",
            "haha",
            "rsrs",
            "hehe",
            "empolg",
            "delicia",
            "consegui",
            "sucesso",
            "ai sim",
            "isso!",
        ),
    ),
    (
        "thinking",
        (
            "deixa eu ver",
            "deixa eu pensar",
            "vou verificar",
            "vou olhar",
            "hmm",
            "hum,",
            "acho que",
            "talvez",
            "pode ser",
            "vamos ver",
            "espera",
        ),
    ),
    (
        "relaxed",
        (
            "tudo bem",
            "tranquil",
            "calma",
            "boa noite",
            "bom dia",
            "boa tarde",
            "durma bem",
            "descanse",
            "sem pressa",
            "relaxa",
            "devagar",
        ),
    ),
)

_ACTION_RE = re.compile(r"\(([^)]{2,80})\)")


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def detect_emotion(text: str) -> str:
    """Retorna uma das EMOÇÕES para uma frase/trecho de resposta."""
    raw = " ".join((text or "").split())
    if not raw:
        return "neutral"
    folded = _fold(raw)

    action = _ACTION_RE.search(folded)
    if action:
        chunk = action.group(1)
        for emotion, markers in _ACTION_RULES:
            if any(marker in chunk for marker in markers):
                return emotion

    for emotion, markers in _RULES:
        if any(marker in folded for marker in markers):
            return emotion
    return "neutral"
