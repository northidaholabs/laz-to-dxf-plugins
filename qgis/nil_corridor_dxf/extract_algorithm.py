"""QGIS Processing algorithm: LAZ/LAS point cloud -> layered 3D road planimetric DXF."""

from __future__ import annotations

import webbrowser
from pathlib import Path
from typing import Any

from qgis.core import (
    QgsCoordinateReferenceSystem,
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
    QgsProcessingParameterString,
    QgsProject,
    QgsVectorLayer,
)

try:
    from qgis.core import QgsPointCloudLayer
except ImportError:  # QGIS builds without PDAL point-cloud provider
    QgsPointCloudLayer = None  # type: ignore[assignment]

from .corridor_client import CorridorCancelledError, CorridorClient, CorridorError
from .qa_flags import write_qa_flags_geojson
from .settings import load_settings, processing_flag_advanced


class _PostLoadDeliverables(QgsProcessingLayerPostProcessorInterface):
    """Apply input CRS and descriptive names when QGIS finishes loading outputs."""

    def __init__(self, crs: QgsCoordinateReferenceSystem | None) -> None:
        super().__init__()
        self._crs = crs

    def postProcessLayer(self, layer: Any, context: QgsProcessingContext, feedback: QgsProcessingFeedback) -> None:
        if self._crs is not None and self._crs.isValid() and not layer.crs().isValid():
            layer.setCrs(self._crs)


class ExtractRoadPlanimetricsAlgorithm(QgsProcessingAlgorithm):
    INPUT_CLOUD = "INPUT_CLOUD"
    OUTPUT_DIR = "OUTPUT_DIR"
    INCLUDE_CURB = "INCLUDE_CURB"
    CURB_PAIR = "CURB_PAIR"
    SPLIT_MARKING_COLOR = "SPLIT_MARKING_COLOR"
    CLASSIFY_LAS = "CLASSIFY_LAS"
    LOAD_IN_QGIS = "LOAD_IN_QGIS"
    OPEN_QA_HTML = "OPEN_QA_HTML"
    API_URL_OVERRIDE = "API_URL_OVERRIDE"
    API_AUTH_OVERRIDE = "API_AUTH_OVERRIDE"

    OUTPUT_DXF = "OUTPUT_DXF"
    OUTPUT_CLASSIFIED_LAZ = "OUTPUT_CLASSIFIED_LAZ"
    OUTPUT_QA_FLAGS = "OUTPUT_QA_FLAGS"
    OUTPUT_QA_HTML = "OUTPUT_QA_HTML"
    OUTPUT_ZIP = "OUTPUT_ZIP"
    OUTPUT_JOB_ID = "OUTPUT_JOB_ID"

    def name(self) -> str:
        return "extract_road_planimetrics_dxf"

    def displayName(self) -> str:
        return "LAZ to 3D DXF Road Planimetrics"

    def group(self) -> str:
        return "Corridor LiDAR"

    def groupId(self) -> str:
        return "corridor_lidar"

    def shortHelpString(self) -> str:
        return (
            "Extracts layered 3D road planimetrics (PAVEMENT_EDGE, MARKING, POLE, SIGN, "
            "SIGN_POLE, plus separate dashed SUGGEST_* gap-fill layers) and clickable low-confidence "
            "QA flags from a mobile (>=80 pts/m2) or low-altitude UAV (15-80 pts/m2) LAS/LAZ point cloud. "
            "Live runs use the prod-v6.3-multiclass checkpoint and can also export an ASPRS LAS 1.4 classified cloud. "
            "No SBET trajectory required; input coordinates are preserved verbatim.\n\n"
            "Configure Hosted API (3 free runs per verified email or partner API key) or an offline "
            "local Docker container under Plugins -> North Idaho Labs -> Settings / Sign In."
        )

    def createInstance(self) -> ExtractRoadPlanimetricsAlgorithm:
        return ExtractRoadPlanimetricsAlgorithm()

    def initAlgorithm(self, config: dict[str, Any] | None = None) -> None:
        self.addParameter(
            QgsProcessingParameterFile(
                self.INPUT_CLOUD,
                "Input LAS/LAZ Point Cloud",
                behavior=QgsProcessingParameterFile.Behavior.File,
                fileFilter="LiDAR Point Clouds (*.laz *.las *.LAZ *.LAS)",
            )
        )
        self.addParameter(
            QgsProcessingParameterFolderDestination(
                self.OUTPUT_DIR,
                "Output Folder (DXF, QA Flags, 3D Viewer, ZIP)",
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.INCLUDE_CURB,
                "Include experimental raw CURB layer",
                defaultValue=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.CURB_PAIR,
                "Extract experimental paired CURB_FLOWLINE / CURB_TOP breaklines",
                defaultValue=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.SPLIT_MARKING_COLOR,
                "Split road markings into yellow/white (requires RGB)",
                defaultValue=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.CLASSIFY_LAS,
                "Export ASPRS LAS 1.4 classified point cloud (prod-v6.3-multiclass)",
                defaultValue=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.LOAD_IN_QGIS,
                "Load extracted DXF and QA flags into current QGIS project",
                defaultValue=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.OPEN_QA_HTML,
                "Open standalone 3D WebGL QA viewer in browser when finished",
                defaultValue=False,
            )
        )

        p_url = QgsProcessingParameterString(
            self.API_URL_OVERRIDE,
            "API URL override (blank uses saved Settings)",
            defaultValue="",
            optional=True,
        )
        p_url.setFlags(p_url.flags() | processing_flag_advanced())
        self.addParameter(p_url)

        p_tok = QgsProcessingParameterString(
            self.API_AUTH_OVERRIDE,
            "Bearer token / API key override (blank uses saved Settings)",
            defaultValue="",
            optional=True,
        )
        p_tok.setFlags(p_tok.flags() | processing_flag_advanced())
        self.addParameter(p_tok)

        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_DXF, "Extracted 3D DXF"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_CLASSIFIED_LAZ, "ASPRS LAS 1.4 Classified Point Cloud (LAZ)"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_QA_FLAGS, "QA Low-Confidence Flags (GeoJSON)"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_QA_HTML, "3D WebGL QA Viewer (HTML)"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_ZIP, "Deliverable ZIP"))
        self.addOutput(QgsProcessingOutputString(self.OUTPUT_JOB_ID, "Job ID"))

    def processAlgorithm(
        self,
        parameters: dict[str, Any],
        context: QgsProcessingContext,
        feedback: QgsProcessingFeedback,
    ) -> dict[str, Any]:
        cloud_str = self.parameterAsFile(parameters, self.INPUT_CLOUD, context)
        out_dir_str = self.parameterAsString(parameters, self.OUTPUT_DIR, context)
        include_curb = self.parameterAsBool(parameters, self.INCLUDE_CURB, context)
        curb_pair = self.parameterAsBool(parameters, self.CURB_PAIR, context)
        split_color = self.parameterAsBool(parameters, self.SPLIT_MARKING_COLOR, context)
        classify_las = self.parameterAsBool(parameters, self.CLASSIFY_LAS, context)
        load_layers = self.parameterAsBool(parameters, self.LOAD_IN_QGIS, context)
        open_html = self.parameterAsBool(parameters, self.OPEN_QA_HTML, context)
        url_override = self.parameterAsString(parameters, self.API_URL_OVERRIDE, context).strip()
        tok_override = self.parameterAsString(parameters, self.API_AUTH_OVERRIDE, context).strip()

        cloud_path = Path(cloud_str)
        if not cloud_path.is_file():
            raise QgsProcessingException(f"Input point cloud does not exist: {cloud_path}")

        cfg = load_settings()
        base_url = url_override or cfg.active_url
        token = tok_override or cfg.active_token
        if cfg.mode == "hosted" and not url_override and not token:
            raise QgsProcessingException(
                "No hosted sign-in token or API key configured. Open "
                "Plugins -> North Idaho Labs Corridor DXF -> Settings to sign in with a 6-digit email code, "
                "paste a partner API key, or switch to Local Docker Container mode."
            )

        out_dir = Path(out_dir_str)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_zip = out_dir / f"{cloud_path.stem}-deliverable.zip"

        client = CorridorClient(base_url, token=token, user_agent="nil-corridor-qgis/0.1")
        options = {
            "include_curb": include_curb,
            "curb_pair": curb_pair,
            "split_marking_color": split_color,
            "classify_las": classify_las,
        }

        stage_progress = {
            "creating_job": 2,
            "uploading": 5,
            "starting": 35,
            "processing": 40,
            "downloading": 85,
            "extracting": 95,
        }

        def on_stage(stage: str) -> None:
            feedback.pushInfo(f"Corridor DXF: {stage.replace('_', ' ')}...")
            if stage in stage_progress:
                feedback.setProgress(stage_progress[stage])

        def on_upload(sent: int, total: int) -> None:
            if total > 0:
                feedback.setProgress(5 + int(30 * (sent / total)))

        def on_download(got: int, total: int) -> None:
            if total > 0:
                feedback.setProgress(85 + int(10 * (got / total)))

        def on_status(status: dict[str, Any]) -> None:
            state = status.get("state", "unknown")
            feedback.pushInfo(f"Job {status.get('job_id', '')}: {state}")

        try:
            res = client.run(
                cloud_path,
                out_zip,
                extract_dir=out_dir,
                options=options,
                poll_s=5.0,
                on_stage=on_stage,
                on_upload_progress=on_upload,
                on_download_progress=on_download,
                on_status=on_status,
                is_cancelled=feedback.isCanceled,
            )
        except CorridorCancelledError:
            feedback.pushInfo("Cancelled by user.")
            return {}
        except (CorridorError, OSError) as exc:
            raise QgsProcessingException(f"Corridor DXF failed: {exc}") from None

        if res.summary_path and res.summary_path.is_file():
            feedback.pushInfo("--- Delivery Receipt ---")
            for line in res.summary_path.read_text(encoding="utf-8", errors="replace").splitlines():
                feedback.pushInfo(line)

        qa_flags_path: Path | None = None
        if res.qa_json_path and res.qa_json_path.is_file():
            qa_flags_path = out_dir / f"{cloud_path.stem}-qa-flags.geojson"
            flag_count = write_qa_flags_geojson(res.qa_json_path, qa_flags_path)
            feedback.pushInfo(f"Wrote {flag_count} QA review flag(s) to {qa_flags_path}")

        if load_layers:
            project_crs = QgsProject.instance().crs()
            if res.dxf_path and res.dxf_path.is_file():
                dxf_layer = QgsVectorLayer(str(res.dxf_path), f"{cloud_path.stem} (3D DXF)", "ogr")
                if dxf_layer.isValid():
                    if not dxf_layer.crs().isValid() and project_crs.isValid():
                        dxf_layer.setCrs(project_crs)
                    context.temporaryLayerStore().addMapLayer(dxf_layer)
                    details = QgsProcessingContext.LayerDetails(dxf_layer.name(), context.project(), self.OUTPUT_DXF)
                    details.setPostProcessor(_PostLoadDeliverables(project_crs))
                    context.addLayerToLoadOnCompletion(dxf_layer.id(), details)
            if qa_flags_path and qa_flags_path.is_file():
                qa_layer = QgsVectorLayer(str(qa_flags_path), f"{cloud_path.stem} (QA Flags)", "ogr")
                if qa_layer.isValid():
                    if project_crs.isValid():
                        qa_layer.setCrs(project_crs)
                    context.temporaryLayerStore().addMapLayer(qa_layer)
                    details = QgsProcessingContext.LayerDetails(qa_layer.name(), context.project(), self.OUTPUT_QA_FLAGS)
                    context.addLayerToLoadOnCompletion(qa_layer.id(), details)
            if (
                QgsPointCloudLayer is not None
                and res.classified_laz_path
                and res.classified_laz_path.is_file()
            ):
                pc_layer = QgsPointCloudLayer(str(res.classified_laz_path), f"{cloud_path.stem} (ASPRS Classified)", "pdal")
                if pc_layer.isValid():
                    if not pc_layer.crs().isValid() and project_crs.isValid():
                        pc_layer.setCrs(project_crs)
                    context.temporaryLayerStore().addMapLayer(pc_layer)
                    details = QgsProcessingContext.LayerDetails(
                        pc_layer.name(), context.project(), self.OUTPUT_CLASSIFIED_LAZ
                    )
                    context.addLayerToLoadOnCompletion(pc_layer.id(), details)

        if open_html and res.qa_html_path and res.qa_html_path.is_file():
            webbrowser.open(res.qa_html_path.resolve().as_uri())

        feedback.setProgress(100)
        return {
            self.OUTPUT_DXF: str(res.dxf_path) if res.dxf_path else "",
            self.OUTPUT_CLASSIFIED_LAZ: str(res.classified_laz_path) if res.classified_laz_path else "",
            self.OUTPUT_QA_FLAGS: str(qa_flags_path) if qa_flags_path else "",
            self.OUTPUT_QA_HTML: str(res.qa_html_path) if res.qa_html_path else "",
            self.OUTPUT_ZIP: str(res.zip_path),
            self.OUTPUT_JOB_ID: res.job_id,
        }
