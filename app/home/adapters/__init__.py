"""Adaptadores de dispositivos da casa."""

from .ble import BleAdapter
from .firetv import TV_ACTIONS, FireTVAdapter
from .http import AdapterError, HttpAdapter
from .kasa import KasaAdapter
from .mqtt import MqttAdapter

__all__ = [  # noqa: RUF022
    "AdapterError",
    "BleAdapter",
    "FireTVAdapter",
    "HttpAdapter",
    "KasaAdapter",
    "MqttAdapter",
    "TV_ACTIONS",
]
