"""Modo Gaming: sessões, ponte local, permissões e ações controladas."""

from .bridge import GamingBridge
from .protocol import GAME_MODES, MODE_INFO
from .service import (
    ActionOutcome,
    GameSession,
    GamingError,
    GamingResult,
    GamingService,
)

__all__ = [
    "GAME_MODES",
    "MODE_INFO",
    "ActionOutcome",
    "GameSession",
    "GamingBridge",
    "GamingError",
    "GamingResult",
    "GamingService",
]
