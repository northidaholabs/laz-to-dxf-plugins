"""QGIS Plugin lifecycle wiring (Processing provider + Settings menu action)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from .auth_dialog import CorridorAuthDialog
from .provider import CorridorProcessingProvider


class NilCorridorDxfPlugin:
    MENU_NAME = "&North Idaho Labs Corridor DXF"

    def __init__(self, iface: Any) -> None:
        self.iface = iface
        self.provider: CorridorProcessingProvider | None = None
        self.settings_action: QAction | None = None

    def initProcessing(self) -> None:
        self.provider = CorridorProcessingProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self) -> None:
        self.initProcessing()
        icon = QIcon(str(Path(__file__).resolve().parent / "icon.svg"))
        self.settings_action = QAction(icon, "Corridor DXF Settings / Sign In...", self.iface.mainWindow())
        self.settings_action.triggered.connect(self._open_settings)
        self.iface.addPluginToMenu(self.MENU_NAME, self.settings_action)

    def unload(self) -> None:
        if self.settings_action is not None:
            self.iface.removePluginMenu(self.MENU_NAME, self.settings_action)
            self.settings_action = None
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    def _open_settings(self) -> None:
        dlg = CorridorAuthDialog(self.iface.mainWindow())
        dlg.exec_()
