"""QGIS plugin entrypoint (`classFactory`)."""

from __future__ import annotations

from typing import Any

from .plugin import NilCorridorDxfPlugin


def classFactory(iface: Any) -> NilCorridorDxfPlugin:
    return NilCorridorDxfPlugin(iface)
