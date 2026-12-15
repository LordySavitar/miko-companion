"""Adaptadores de dispositivos da casa."""

from .firetv import TV_ACTIONS, FireTVAdapter
from .http import AdapterError, HttpAdapter

__all__ = ["AdapterError", "FireTVAdapter", "HttpAdapter", "TV_ACTIONS"]  # noqa: RUF022
