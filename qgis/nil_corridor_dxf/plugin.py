"""QGIS Plugin lifecycle wiring (Processing provider + 1-click menu/toolbar actions)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qgis.core import QgsApplication

try:
    from qgis.PyQt.QtGui import QAction, QIcon
except ImportError:
    from qgis.PyQt.QtGui import QIcon
    from qgis.PyQt.QtWidgets import QAction

from .auth_dialog import CorridorAuthDialog
from .provider import CorridorProcessingProvider
from .settings import load_settings


class NilCorridorDxfPlugin:
    MENU_NAME = "&North Idaho Labs"

    def __init__(self, iface: Any) -> None:
        self.iface = iface
        self.provider: CorridorProcessingProvider | None = None
        self.actions: list[QAction] = []
        self.toolbar_action: QAction | None = None

    def initProcessing(self) -> None:
        self.provider = CorridorProcessingProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self) -> None:
        self.initProcessing()
        icon = QIcon(str(Path(__file__).resolve().parent / "icon.svg"))
        parent = self.iface.mainWindow()

        laz_action = QAction(icon, "LAZ to 3D DXF Road Planimetrics...", parent)
        laz_action.triggered.connect(lambda: self._run_algorithm("northidaholabs_corridor:extract_road_planimetrics_dxf"))

        thermal_action = QAction(icon, "Thermal PV Solar Inspection (DXF & GeoJSON)...", parent)
        thermal_action.triggered.connect(lambda: self._run_algorithm("northidaholabs_corridor:extract_thermal_pv_dxf"))

        gpr_action = QAction(icon, "GPR Subsurface Utility to DXF...", parent)
        gpr_action.triggered.connect(lambda: self._run_algorithm("northidaholabs_corridor:extract_gpr_utility_dxf"))

        sonar_action = QAction(icon, "Sonar & Bathymetry to 3D DXF...", parent)
        sonar_action.triggered.connect(lambda: self._run_algorithm("northidaholabs_corridor:extract_sonar_bathy_dxf"))

        forestry_action = QAction(icon, "Forestry and Canopy Tree Inventory...", parent)
        forestry_action.triggered.connect(
            lambda: self._run_algorithm("northidaholabs_corridor:extract_forestry_canopy_inventory")
        )

        settings_action = QAction(icon, "Settings / Sign In...", parent)
        settings_action.triggered.connect(self._open_settings)

        for act in (laz_action, thermal_action, gpr_action, sonar_action, forestry_action, settings_action):
            self.iface.addPluginToMenu(self.MENU_NAME, act)
            self.actions.append(act)

        self.iface.addToolBarIcon(laz_action)
        self.toolbar_action = laz_action

    def unload(self) -> None:
        if self.toolbar_action is not None:
            self.iface.removeToolBarIcon(self.toolbar_action)
            self.toolbar_action = None
        for act in self.actions:
            self.iface.removePluginMenu(self.MENU_NAME, act)
        self.actions.clear()
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    def _ensure_ready(self) -> bool:
        """If Hosted API has no saved token yet, open Sign-In first so the user never hits a dead end."""
        cfg = load_settings()
        if cfg.mode == "hosted" and not cfg.active_token:
            dlg = CorridorAuthDialog(self.iface.mainWindow())
            if not dlg.exec():
                return False
        return True

    def _run_algorithm(self, alg_id: str) -> None:
        if not self._ensure_ready():
            return
        import processing

        processing.execAlgorithmDialog(alg_id, {})

    def _open_settings(self) -> None:
        dlg = CorridorAuthDialog(self.iface.mainWindow())
        dlg.exec()
