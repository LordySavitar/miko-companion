"""Adaptadores de dispositivos da casa."""

from .firetv import TV_ACTIONS, FireTVAdapter
from .http import AdapterError, HttpAdapter
from .kasa import KasaAdapter
from .mqtt import MqttAdapter

__all__ = [  # noqa: RUF022
    "AdapterError",
    "FireTVAdapter",
    "HttpAdapter",
    "KasaAdapter",
    "MqttAdapter",
    "TV_ACTIONS",
]
