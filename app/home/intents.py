"""Comandos de casa em português, determinísticos e sem LLM."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .registry import Device, Registry, normalize

ON_VERBS = (
    "acenda",
    "acende",
    "acender",
    "acendam",
    "ligue",
    "liga",
    "ligar",
    "liguem",
)
OFF_VERBS = (
    "apague",
    "apaga",
    "apagar",
    "apaguem",
    "desligue",
    "desliga",
    "desligar",
    "desliguem",
)
TOGGLE_VERBS = ("alterna", "alterne", "alternar", "inverte", "inverta", "inverter")
LOCK_VERBS = ("tranque", "tranca", "trancar", "tranquem")
UNLOCK_VERBS = ("destranque", "destranca", "destrancar", "destranquem")
OPEN_VERBS = ("abra", "abre", "abrir", "abram")
CLOSE_VERBS = ("feche", "fecha", "fechar", "fechem")
BRIGHTNESS_VERBS = (
    "deixa",
    "deixe",
    "coloca",
    "coloque",
    "ajusta",
    "ajuste",
    "bota",
    "ponha",
    "poe",
    "define",
    "defina",
)
UP_VERBS = ("aumenta", "aumente", "sobe", "suba")
DOWN_VERBS = ("diminui", "diminua", "abaixa", "abaixe")

CONFIRM_WORDS = {"sim", "s", "pode", "confirmo", "confirma", "yes", "claro", "manda"}
CANCEL_WORDS = {"nao", "n", "cancela", "cancelar", "no", "deixa pra la", "esquece"}

LEADING = {
    "a",
    "o",
    "as",
    "os",
    "um",
    "uma",
    "uns",
    "umas",
    "meu",
    "minha",
    "meus",
    "minhas",
}

# Se o alvo não existe, só interrompemos o chat quando parece mesmo coisa de casa.
HOME_WORDS = {
    "luz",
    "lampada",
    "abajur",
    "tomada",
    "plug",
    "fechadura",
    "porta",
    "portao",
    "garagem",
    "aquecedor",
    "ar",
    "ventilador",
    "cafeteira",
    "cafe",
    "sala",
    "quarto",
    "cozinha",
    "banheiro",
    "entrada",
    "varanda",
    "escritorio",
    "corredor",
}

_STATUS_RE = (
    re.compile(
        r"^(.+?)\s+(?:esta|estao|ta|est)\s+"
        r"(?:ligad|desligad|abert|fechad|trancad|destrancad)"
    ),
    re.compile(
        r"^(?:esta|ta|est)\s+"
        r"(?:ligad[ao]|desligad[ao]|abert[ao]|fechad[ao]|trancad[ao]|destrancad[ao])"
        r"\s+(.+)$"
    ),
    re.compile(r"^(?:como|qual)\s+(?:esta|estao|e)\s+(.+)$"),
    re.compile(r"^(?:status|estado)\s+(?:d[aeo]s?\s+)?(.+)$"),
    re.compile(r"^(.+?)\s+(?:status|estado)$"),
)


@dataclass
class Intent:
    kind: str
    action: str | None = None
    value: int | None = None
    target: str = ""
    devices: list[Device] = field(default_factory=list)
    scene: str = ""
    scene_name: str = ""
    reply: str | None = None
    actions: list[dict[str, Any]] = field(default_factory=list)


def _clean_text(text: str) -> str:
    norm = normalize(text)
    norm = re.sub(r"\b(?:miko|mika)\b", " ", norm)
    prefixes = (
        "por favor",
        "pf",
        "pode",
        "voce pode",
        "vc pode",
        "quero que voce",
        "quero que vc",
        "faz",
    )
    changed = True
    while changed:
        changed = False
        for prefix in prefixes:
            if norm.startswith(prefix + " "):
                norm = norm[len(prefix) + 1 :].strip()
                changed = True
    norm = re.sub(r"\s+", " ", norm).strip()
    return norm


def _strip_target(target: str) -> str:
    words = (target or "").split()
    while words and words[0] in LEADING:
        words.pop(0)
    while words and words[-1] in ("por", "favor", "agora"):
        words.pop()
    return " ".join(words).strip()


def _after(norm: str, verbs: tuple[str, ...]) -> str | None:
    for verb in sorted(verbs, key=len, reverse=True):
        match = re.match(rf"^{re.escape(verb)}\b\s*(.*)$", norm)
        if match:
            return _strip_target(match.group(1))
    return None


def _resolve(registry: Registry, target: str) -> tuple[list[Device], Intent | None]:
    devices = registry.resolve(target)
    if not devices:
        words = set(target.split())
        if words & HOME_WORDS:
            return [], Intent(
                kind="clarify",
                target=target,
                reply=(
                    f"Não encontrei “{target}” na casa. "
                    "Cadastre o aparelho no painel Casa ou diga o nome de outro."
                ),
            )
        return [], Intent(kind="unknown")
    if len(devices) > 1:
        names = ", ".join(device.name for device in devices[:5])
        return devices, Intent(
            kind="clarify",
            target=target,
            devices=devices,
            reply=f"Tem mais de um aparelho com esse nome: {names}. Qual você quer?",
        )
    return devices, None


def _status(norm: str, registry: Registry) -> Intent | None:
    for pattern in _STATUS_RE:
        match = pattern.match(norm)
        if not match:
            continue
        target = _strip_target(match.group(1))
        if not target:
            continue
        devices, problem = _resolve(registry, target)
        if problem is not None:
            return problem
        return Intent(kind="status", target=target, devices=devices)
    return None


def _brightness(norm: str, registry: Registry) -> Intent | None:
    absolute = re.search(
        r"^(?:deixa|deixe|coloca|coloque|ajusta|ajuste|bota|ponha|poe|define|defina)\s+"
        r"(.+?)\s+(?:em|a|para|no)\s+(\d{1,3})(?:\s|$)",
        norm,
    )
    if absolute:
        target = _strip_target(absolute.group(1))
        value = max(0, min(100, int(absolute.group(2))))
        devices, problem = _resolve(registry, target)
        if problem is not None:
            return problem
        return Intent(
            kind="command",
            action="brightness",
            value=value,
            target=target,
            devices=devices,
        )

    relative = re.search(
        r"^(aumenta|aumente|sobe|suba|diminui|diminua|abaixa|abaixe)\s+(.+?)"
        r"(?:\s+(?:em|para|a)\s+(\d{1,3}))?$",
        norm,
    )
    if relative:
        verb = relative.group(1)
        target = _strip_target(relative.group(2))
        delta = int(relative.group(3)) if relative.group(3) else 10
        delta = max(1, min(100, delta))
        action = "brightness_up" if verb in UP_VERBS else "brightness_down"
        devices, problem = _resolve(registry, target)
        if problem is not None:
            return problem
        return Intent(
            kind="command",
            action=action,
            value=delta,
            target=target,
            devices=devices,
        )
    return None


TV_MEDIA_VERBS: dict[str, tuple[str, ...]] = {
    "play_pause": (
        "pause",
        "pausa",
        "pausar",
        "play",
        "toca",
        "tocar",
        "continua",
        "continuar",
        "retoma",
        "retomar",
        "despausa",
        "despausear",
    ),
    "next": ("proximo", "proxima", "avanca", "avancar", "pula", "pular"),
    "previous": ("anterior", "retrocede", "retroceder"),
    "stop": ("para", "pare", "parar", "interrompe", "interromper"),
}

TV_LAUNCH_VERBS = (
    "abre",
    "abra",
    "abrir",
    "coloca",
    "coloque",
    "bota",
    "ponha",
    "inicia",
    "inicie",
    "roda",
    "rode",
    "toca",
    "toque",
)


def _is_tv(device: Device) -> bool:
    return (
        device.kind == "tv"
        or device.adapter == "firetv"
        or "media" in (device.capabilities or [])
    )


def _tv_command(
    registry: Registry, action: str, target: str, value: Any = None
) -> Intent | None:
    devices, problem = _resolve(registry, target)
    if problem is not None:
        return problem if problem.kind == "clarify" else None
    if not devices or not all(_is_tv(device) for device in devices):
        return None
    return Intent(
        kind="command",
        action=action,
        value=value,
        target=target,
        devices=devices,
    )


def _media_intent(norm: str, registry: Registry) -> Intent | None:
    launch = re.match(
        r"^(" + "|".join(TV_LAUNCH_VERBS) + r")\s+(.+?)\s+(?:na|no|em)\s+(.+)$",
        norm,
    )
    if launch:
        app = _strip_target(launch.group(2))
        target = _strip_target(launch.group(3))
        if app and target:
            intent = _tv_command(registry, "launch_app", target, app)
            if intent is not None:
                return intent
    for action, verbs in TV_MEDIA_VERBS.items():
        for verb in sorted(verbs, key=len, reverse=True):
            match = re.match(rf"^{re.escape(verb)}\s+(.+)$", norm)
            if not match:
                continue
            target = _strip_target(match.group(1))
            if not target:
                continue
            intent = _tv_command(registry, action, target)
            if intent is not None:
                return intent
    return None


def parse(text: str, registry: Registry) -> Intent:
    norm = _clean_text(text)
    if not norm:
        return Intent(kind="unknown")
    first = norm.split()[0]
    short = len(norm.split()) <= 3
    if first in CONFIRM_WORDS and short:
        return Intent(kind="confirm")
    if first in CANCEL_WORDS and short:
        return Intent(kind="cancel")

    scene = registry.find_scene(norm)
    if scene:
        return Intent(
            kind="scene",
            scene=scene["id"],
            scene_name=scene["name"],
            reply=f"Executando a cena “{scene['name']}”.",
        )

    if re.search(r"\b(apague|apaga|apagar|desligue|desliga|desligar)\b.*\btudo\b", norm):
        return Intent(kind="all", action="off")
    if re.search(r"\b(acenda|acende|acender|ligue|liga|ligar)\b.*\btudo\b", norm):
        return Intent(kind="all", action="on")

    status = _status(norm, registry)
    if status is not None:
        return status

    media = _media_intent(norm, registry)
    if media is not None:
        return media

    brightness = _brightness(norm, registry)
    if brightness is not None:
        return brightness

    for verbs, action in (
        (ON_VERBS, "on"),
        (OFF_VERBS, "off"),
        (TOGGLE_VERBS, "toggle"),
        (LOCK_VERBS, "lock"),
        (UNLOCK_VERBS, "unlock"),
        (OPEN_VERBS, "open"),
        (CLOSE_VERBS, "close"),
    ):
        target = _after(norm, verbs)
        if target is None:
            continue
        if not target:
            return Intent(
                kind="clarify",
                reply="O que você quer acionar? Diga o nome ou a sala do aparelho.",
            )
        devices, problem = _resolve(registry, target)
        if problem is not None:
            return problem
        return Intent(
            kind="command",
            action=action,
            target=target,
            devices=devices,
        )

    return Intent(kind="unknown")
