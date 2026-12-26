"""QGIS Processing Provider for North Idaho Labs Corridor DXF."""

from __future__ import annotations

from pathlib import Path

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .extract_algorithm import ExtractRoadPlanimetricsAlgorithm
from .forestry_algorithm import ExtractForestryCanopyAlgorithm
from .gpr_algorithm import ExtractGprDxfAlgorithm
from .sonar_algorithm import ExtractSonarDxfAlgorithm
from .thermal_pv_algorithm import ExtractThermalPvAlgorithm


class CorridorProcessingProvider(QgsProcessingProvider):
    def id(self) -> str:
        return "northidaholabs_corridor"

    def name(self) -> str:
        return "North Idaho Labs"

    def longName(self) -> str:
        return "North Idaho Labs: LAZ, Thermal PV, GPR, Sonar and Forestry to DXF"

    def icon(self) -> QIcon:
        return QIcon(str(Path(__file__).resolve().parent / "icon.svg"))

    def loadAlgorithms(self) -> None:
        self.addAlgorithm(ExtractRoadPlanimetricsAlgorithm())
        self.addAlgorithm(ExtractThermalPvAlgorithm())
        self.addAlgorithm(ExtractGprDxfAlgorithm())
        self.addAlgorithm(ExtractSonarDxfAlgorithm())
        self.addAlgorithm(ExtractForestryCanopyAlgorithm())
