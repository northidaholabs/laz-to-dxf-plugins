"""Persistent QGIS settings helper for North Idaho Labs Corridor DXF."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from qgis.core import QgsProcessingParameterDefinition, QgsSettings

SETTINGS_PREFIX = "northidaholabs/corridor_dxf"
HOSTED_URL = "https://northidaholabs.com/api/corridor"
LOCAL_URL = "http://127.0.0.1:8787/api/corridor"


@dataclass
class CorridorSettings:
    mode: str = "hosted"  # "hosted" or "local"
    hosted_url: str = HOSTED_URL
    local_url: str = LOCAL_URL
    token: str = ""
    local_token: str = ""
    email: str = ""

    @property
    def active_url(self) -> str:
        return (self.local_url if self.mode == "local" else self.hosted_url).strip().rstrip("/")

    @property
    def active_token(self) -> str | None:
        raw = self.local_token if self.mode == "local" else self.token
        val = raw.strip()
        return val or None


def load_settings() -> CorridorSettings:
    qs = QgsSettings()
    return CorridorSettings(
        mode=str(qs.value(f"{SETTINGS_PREFIX}/mode", "hosted")),
        hosted_url=str(qs.value(f"{SETTINGS_PREFIX}/hosted_url", HOSTED_URL)),
        local_url=str(qs.value(f"{SETTINGS_PREFIX}/local_url", LOCAL_URL)),
        token=str(qs.value(f"{SETTINGS_PREFIX}/token", "")),
        local_token=str(qs.value(f"{SETTINGS_PREFIX}/local_token", "")),
        email=str(qs.value(f"{SETTINGS_PREFIX}/email", "")),
    )


def save_settings(cfg: CorridorSettings) -> None:
    qs = QgsSettings()
    qs.setValue(f"{SETTINGS_PREFIX}/mode", cfg.mode)
    qs.setValue(f"{SETTINGS_PREFIX}/hosted_url", cfg.hosted_url.strip())
    qs.setValue(f"{SETTINGS_PREFIX}/local_url", cfg.local_url.strip())
    qs.setValue(f"{SETTINGS_PREFIX}/token", cfg.token.strip())
    qs.setValue(f"{SETTINGS_PREFIX}/local_token", cfg.local_token.strip())
    qs.setValue(f"{SETTINGS_PREFIX}/email", cfg.email.strip())


def processing_flag_advanced() -> Any:
    """Return FlagAdvanced across both QGIS 3.28 (Qt5) and QGIS 4 (Qt6)."""
    flag_enum = getattr(QgsProcessingParameterDefinition, "Flag", None)
    if flag_enum is not None:
        return flag_enum.FlagAdvanced
    return getattr(QgsProcessingParameterDefinition, "FlagAdvanced")  # noqa: B009
