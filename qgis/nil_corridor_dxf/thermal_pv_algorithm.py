"""QGIS Processing algorithm: Thermal UAV solar image/GeoTIFF -> OBB DXF, GeoJSON, CSV & QA HTML."""

from __future__ import annotations

import webbrowser
from pathlib import Path
from typing import Any

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsFillSymbol,
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingLayerPostProcessorInterface,
    QgsProcessingOutputFile,
    QgsProcessingOutputString,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFile,
    QgsProcessingParameterFolderDestination,
    QgsProcessingParameterRasterLayer,
    QgsProcessingParameterString,
    QgsProject,
    QgsRendererCategory,
    QgsVectorLayer,
)

from .corridor_client import CorridorCancelledError, CorridorClient, CorridorError
from .settings import load_settings, processing_flag_advanced

_THERMAL_LAYER_STYLES = (
    ("PV_HOTSPOT_HIGH", "Hotspot High", "rgba(239,68,68,0.45)", "#dc2626", "0.8"),
    ("PV_HOTSPOT_WARN", "Hotspot Warn", "rgba(249,115,22,0.35)", "#ea580c", "0.6"),
    ("PV_COLD_ANOMALY", "Cold Anomaly", "rgba(59,130,246,0.35)", "#2563eb", "0.6"),
    ("PV_PANEL", "Normal Panel", "rgba(20,184,166,0.12)", "#0d9488", "0.35"),
)


class _StyleThermalGeoJson(QgsProcessingLayerPostProcessorInterface):
    """Apply categorized anomaly symbology so hotspots pop immediately on load."""

    def postProcessLayer(self, layer: Any, context: QgsProcessingContext, feedback: QgsProcessingFeedback) -> None:
        if not isinstance(layer, QgsVectorLayer):
            return
        if layer.fields().indexFromName("layer") < 0:
            return
        categories = []
        for value, label, fill_rgba, stroke_hex, width in _THERMAL_LAYER_STYLES:
            sym = QgsFillSymbol.createSimple(
                {
                    "color": fill_rgba,
                    "outline_color": stroke_hex,
                    "outline_width": width,
                }
            )
            categories.append(QgsRendererCategory(value, sym, label))
        layer.setRenderer(QgsCategorizedSymbolRenderer("layer", categories))
        layer.triggerRepaint()


class ExtractThermalPvAlgorithm(QgsProcessingAlgorithm):
    INPUT_LAYER = "INPUT_LAYER"
    INPUT_FILE = "INPUT_FILE"
    OUTPUT_DIR = "OUTPUT_DIR"
    LOAD_IN_QGIS = "LOAD_IN_QGIS"
    OPEN_QA_HTML = "OPEN_QA_HTML"
    API_URL_OVERRIDE = "API_URL_OVERRIDE"
    API_AUTH_OVERRIDE = "API_AUTH_OVERRIDE"

    OUTPUT_DXF = "OUTPUT_DXF"
    OUTPUT_GEOJSON = "OUTPUT_GEOJSON"
    OUTPUT_CSV = "OUTPUT_CSV"
    OUTPUT_QA_HTML = "OUTPUT_QA_HTML"
    OUTPUT_ZIP = "OUTPUT_ZIP"
    OUTPUT_JOB_ID = "OUTPUT_JOB_ID"

    def name(self) -> str:
        return "extract_thermal_pv_dxf"

    def displayName(self) -> str:
        return "Thermal PV Solar Inspection to DXF & GeoJSON"

    def group(self) -> str:
        return "Thermal Solar"

    def groupId(self) -> str:
        return "thermal_solar"

    def shortHelpString(self) -> str:
        return (
            "Detects solar PV panels and thermal anomalies (PV_HOTSPOT_HIGH, PV_HOTSPOT_WARN, "
            "PV_COLD_ANOMALY, PV_PANEL) from a loaded QGIS thermal GeoTIFF raster layer or a "
            "radiometric DJI/FLIR thermal image (.jpg/.png/.tif/.tiff/.zip). Outputs oriented "
            "bounding-box CAD DXF, styled WGS84 GeoJSON polygons, CSV table, and an interactive QA viewer.\n\n"
            "Uses the same North Idaho Labs account / API key or offline local Docker container "
            "configured under Plugins -> North Idaho Labs Corridor DXF -> Settings."
        )

    def createInstance(self) -> ExtractThermalPvAlgorithm:
        return ExtractThermalPvAlgorithm()

    def initAlgorithm(self, config: dict[str, Any] | None = None) -> None:
        self.addParameter(
            QgsProcessingParameterRasterLayer(
                self.INPUT_LAYER,
                "Input Thermal Raster Layer (optional, e.g. GeoTIFF ortho)",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFile(
                self.INPUT_FILE,
                "Or Input Thermal Image / GeoTIFF / ZIP File (optional)",
                behavior=QgsProcessingParameterFile.Behavior.File,
                fileFilter="Thermal Imagery (*.tif *.tiff *.jpg *.jpeg *.png *.zip)",
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterFolderDestination(
                self.OUTPUT_DIR,
                "Output Folder (DXF, GeoJSON, CSV, QA Viewer, ZIP)",
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.LOAD_IN_QGIS,
                "Add styled anomaly GeoJSON & DXF layers to current QGIS project",
                defaultValue=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.OPEN_QA_HTML,
                "Open interactive QA viewer in browser when finished",
                defaultValue=False,
            )
        )
        url_param = QgsProcessingParameterString(
            self.API_URL_OVERRIDE,
            "API URL override (leave blank to use plugin Settings)",
            defaultValue="",
            optional=True,
        )
        url_param.setFlags(url_param.flags() | processing_flag_advanced())
        self.addParameter(url_param)

        auth_param = QgsProcessingParameterString(
            self.API_AUTH_OVERRIDE,
            "Bearer token / API key override (leave blank to use plugin Settings)",
            defaultValue="",
            optional=True,
        )
        auth_param.setFlags(auth_param.flags() | processing_flag_advanced())
        self.addParameter(auth_param)

        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_DXF, "Thermal PV OBB DXF"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_GEOJSON, "Thermal PV Anomalies GeoJSON"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_CSV, "Thermal PV Panel CSV"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_QA_HTML, "Interactive QA HTML"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_ZIP, "Deliverable ZIP"))
        self.addOutput(QgsProcessingOutputString(self.OUTPUT_JOB_ID, "Job ID"))

    def _resolve_input_path(
        self, parameters: dict[str, Any], context: QgsProcessingContext
    ) -> Path:
        file_str = self.parameterAsFile(parameters, self.INPUT_FILE, context)
        if file_str:
            p = Path(file_str)
            if p.is_file():
                return p
            raise QgsProcessingException(f"Input thermal file not found: {p}")

        layer = self.parameterAsRasterLayer(parameters, self.INPUT_LAYER, context)
        if layer is not None and layer.isValid():
            src = layer.source().split("|", 1)[0]
            p = Path(src)
            if p.is_file():
                return p
            raise QgsProcessingException(f"Selected raster layer is not a local file: {src}")

        raise QgsProcessingException("Select either a Thermal Raster Layer or a Thermal Image / GeoTIFF / ZIP file.")

    def processAlgorithm(
        self,
        parameters: dict[str, Any],
        context: QgsProcessingContext,
        feedback: QgsProcessingFeedback,
    ) -> dict[str, Any]:
        input_path = self._resolve_input_path(parameters, context)
        out_dir = Path(self.parameterAsString(parameters, self.OUTPUT_DIR, context))
        out_dir.mkdir(parents=True, exist_ok=True)
        load_in_qgis = self.parameterAsBool(parameters, self.LOAD_IN_QGIS, context)
        open_qa_html = self.parameterAsBool(parameters, self.OPEN_QA_HTML, context)

        cfg = load_settings()
        base_url = self.parameterAsString(parameters, self.API_URL_OVERRIDE, context).strip() or cfg.active_url
        token = self.parameterAsString(parameters, self.API_AUTH_OVERRIDE, context).strip() or cfg.active_token

        if not token and "northidaholabs.com" in base_url:
            raise QgsProcessingException(
                "No Hosted API token configured. Open Plugins -> North Idaho Labs Corridor DXF -> Settings "
                "to sign in with a 6-digit email code (3 free runs) or paste an API key, or switch to Local Container mode."
            )

        client = CorridorClient(base_url, token=token, user_agent="nil-corridor-qgis/0.2")
        out_zip = out_dir / f"{input_path.stem}-thermal-pv-deliverable.zip"

        def on_stage(stage: str) -> None:
            feedback.pushInfo(f"Thermal PV [{stage}]...")

        def on_upload(sent: int, total: int) -> None:
            if total > 0:
                feedback.setProgress(5.0 + 35.0 * (sent / total))

        def on_download(got: int, total: int) -> None:
            if total > 0:
                feedback.setProgress(85.0 + 12.0 * (got / total))

        def on_status(doc: dict[str, Any]) -> None:
            st = doc.get("state", "running")
            feedback.pushInfo(f"Job state: {st}")

        try:
            res = client.run(
                input_path,
                out_zip,
                extract_dir=out_dir,
                job_type="thermal_pv",
                poll_s=2.0 if "127.0.0.1" in base_url or "localhost" in base_url else 5.0,
                on_stage=on_stage,
                on_upload_progress=on_upload,
                on_download_progress=on_download,
                on_status=on_status,
                is_cancelled=feedback.isCanceled,
            )
        except CorridorCancelledError as exc:
            raise QgsProcessingException("Thermal PV inspection cancelled by user.") from exc
        except (CorridorError, OSError) as exc:
            raise QgsProcessingException(f"Thermal PV inspection failed: {exc}") from exc

        feedback.setProgress(98.0)

        if load_in_qgis:
            if res.geojson_path is not None and res.geojson_path.is_file():
                gj_layer = QgsVectorLayer(str(res.geojson_path), f"{input_path.stem} Thermal PV Anomalies", "ogr")
                if gj_layer.isValid():
                    context.temporaryLayerStore().addMapLayer(gj_layer)
                    details = QgsProcessingContext.LayerDetails(gj_layer.name(), QgsProject.instance(), self.OUTPUT_GEOJSON)
                    details.setPostProcessor(_StyleThermalGeoJson())
                    context.addLayerToLoadOnCompletion(gj_layer.id(), details)
            if res.dxf_path is not None and res.dxf_path.is_file():
                dxf_layer = QgsVectorLayer(str(res.dxf_path), f"{input_path.stem} Thermal PV DXF", "ogr")
                if dxf_layer.isValid():
                    context.temporaryLayerStore().addMapLayer(dxf_layer)
                    details = QgsProcessingContext.LayerDetails(dxf_layer.name(), QgsProject.instance(), self.OUTPUT_DXF)
                    context.addLayerToLoadOnCompletion(dxf_layer.id(), details)

        if open_qa_html and res.qa_html_path is not None and res.qa_html_path.is_file():
            webbrowser.open(res.qa_html_path.as_uri())

        feedback.setProgress(100.0)
        return {
            self.OUTPUT_DXF: str(res.dxf_path) if res.dxf_path else "",
            self.OUTPUT_GEOJSON: str(res.geojson_path) if res.geojson_path else "",
            self.OUTPUT_CSV: str(res.csv_path) if res.csv_path else "",
            self.OUTPUT_QA_HTML: str(res.qa_html_path) if res.qa_html_path else "",
            self.OUTPUT_ZIP: str(res.zip_path),
            self.OUTPUT_JOB_ID: res.job_id,
        }
