"""QGIS Processing algorithm: Sonar / Bathymetry survey -> cleaned 3D DXF contours, XYZ & QA HTML."""

from __future__ import annotations

import webbrowser
from pathlib import Path
from typing import Any

from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingOutputFile,
    QgsProcessingOutputString,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFile,
    QgsProcessingParameterFolderDestination,
    QgsProcessingParameterString,
    QgsProject,
    QgsVectorLayer,
)

from .corridor_client import CorridorCancelledError, CorridorClient, CorridorError
from .settings import load_settings, processing_flag_advanced


class ExtractSonarDxfAlgorithm(QgsProcessingAlgorithm):
    INPUT_FILE = "INPUT_FILE"
    OUTPUT_DIR = "OUTPUT_DIR"
    LOAD_IN_QGIS = "LOAD_IN_QGIS"
    OPEN_QA_HTML = "OPEN_QA_HTML"
    API_URL_OVERRIDE = "API_URL_OVERRIDE"
    API_AUTH_OVERRIDE = "API_AUTH_OVERRIDE"

    OUTPUT_DXF = "OUTPUT_DXF"
    OUTPUT_QA_HTML = "OUTPUT_QA_HTML"
    OUTPUT_ZIP = "OUTPUT_ZIP"
    OUTPUT_JOB_ID = "OUTPUT_JOB_ID"

    def name(self) -> str:
        return "extract_sonar_bathy_dxf"

    def displayName(self) -> str:
        return "Sonar & Bathymetry to 3D DXF"

    def group(self) -> str:
        return "Hydrographic Sonar"

    def groupId(self) -> str:
        return "hydrographic_sonar"

    def shortHelpString(self) -> str:
        return (
            "Cleans raw single-beam or multibeam sonar soundings (.csv, .xyz, .txt, .tsv, "
            ".tif/.tiff, .las/.laz) using the North Idaho Labs bathy-clean-v2 model. "
            "Outputs layered 3D R12 DXF contours (BATHY_CONTOUR_MAJOR, BATHY_CONTOUR_MINOR, "
            "BATHY_CONFIDENCE_LOW, BATHY_SOUNDING_SHOAL, BATHY_OUTLIER_FLAG), a cleaned metric "
            "XYZ surface, and an interactive browser QA viewer.\n\n"
            "Uses the same North Idaho Labs account / API key or offline local Docker container "
            "configured under Plugins -> North Idaho Labs -> Settings / Sign In."
        )

    def createInstance(self) -> ExtractSonarDxfAlgorithm:
        return ExtractSonarDxfAlgorithm()

    def initAlgorithm(self, config: dict[str, Any] | None = None) -> None:
        self.addParameter(
            QgsProcessingParameterFile(
                self.INPUT_FILE,
                "Input Sonar / Bathymetry Survey",
                behavior=QgsProcessingParameterFile.Behavior.File,
                fileFilter="Bathymetry Surveys (*.csv *.xyz *.txt *.tsv *.tif *.tiff *.las *.laz)",
            )
        )
        self.addParameter(
            QgsProcessingParameterFolderDestination(
                self.OUTPUT_DIR,
                "Output Folder (3D Contour DXF, Clean XYZ, QA Viewer, ZIP)",
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.LOAD_IN_QGIS,
                "Add 3D bathymetry DXF layer to current QGIS project",
                defaultValue=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.OPEN_QA_HTML,
                "Open interactive bathymetry QA viewer in browser when finished",
                defaultValue=True,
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

        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_DXF, "3D Bathymetry Contour DXF"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_QA_HTML, "Interactive Bathymetry QA HTML"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_ZIP, "Deliverable ZIP"))
        self.addOutput(QgsProcessingOutputString(self.OUTPUT_JOB_ID, "Job ID"))

    def processAlgorithm(
        self,
        parameters: dict[str, Any],
        context: QgsProcessingContext,
        feedback: QgsProcessingFeedback,
    ) -> dict[str, Any]:
        input_path = Path(self.parameterAsFile(parameters, self.INPUT_FILE, context))
        if not input_path.is_file():
            raise QgsProcessingException(f"Input sonar file not found: {input_path}")
        out_dir = Path(self.parameterAsString(parameters, self.OUTPUT_DIR, context))
        out_dir.mkdir(parents=True, exist_ok=True)
        load_in_qgis = self.parameterAsBool(parameters, self.LOAD_IN_QGIS, context)
        open_qa_html = self.parameterAsBool(parameters, self.OPEN_QA_HTML, context)

        cfg = load_settings()
        base_url = self.parameterAsString(parameters, self.API_URL_OVERRIDE, context).strip() or cfg.active_url
        token = self.parameterAsString(parameters, self.API_AUTH_OVERRIDE, context).strip() or cfg.active_token

        if not token and "northidaholabs.com" in base_url:
            raise QgsProcessingException(
                "No Hosted API token configured. Open Plugins -> North Idaho Labs -> Settings / Sign In "
                "to sign in with a 6-digit email code (3 free runs) or paste an API key, or switch to Local Container mode."
            )

        client = CorridorClient(base_url, token=token, user_agent="nil-corridor-qgis/0.4")
        out_zip = out_dir / f"{input_path.stem}-bathy-deliverable.zip"

        def on_stage(stage: str) -> None:
            feedback.pushInfo(f"Sonar [{stage}]...")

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
                job_type="sonar",
                poll_s=2.0 if "127.0.0.1" in base_url or "localhost" in base_url else 5.0,
                on_stage=on_stage,
                on_upload_progress=on_upload,
                on_download_progress=on_download,
                on_status=on_status,
                is_cancelled=feedback.isCanceled,
            )
        except CorridorCancelledError as exc:
            raise QgsProcessingException("Sonar extraction cancelled by user.") from exc
        except (CorridorError, OSError) as exc:
            raise QgsProcessingException(f"Sonar extraction failed: {exc}") from exc

        feedback.setProgress(98.0)

        if load_in_qgis and res.dxf_path is not None and res.dxf_path.is_file():
            dxf_layer = QgsVectorLayer(str(res.dxf_path), f"{input_path.stem} Sonar 3D DXF", "ogr")
            if dxf_layer.isValid():
                context.temporaryLayerStore().addMapLayer(dxf_layer)
                details = QgsProcessingContext.LayerDetails(dxf_layer.name(), QgsProject.instance(), self.OUTPUT_DXF)
                context.addLayerToLoadOnCompletion(dxf_layer.id(), details)

        if open_qa_html and res.qa_html_path is not None and res.qa_html_path.is_file():
            webbrowser.open(res.qa_html_path.as_uri())

        feedback.setProgress(100.0)
        return {
            self.OUTPUT_DXF: str(res.dxf_path) if res.dxf_path else "",
            self.OUTPUT_QA_HTML: str(res.qa_html_path) if res.qa_html_path else "",
            self.OUTPUT_ZIP: str(res.zip_path),
            self.OUTPUT_JOB_ID: res.job_id,
        }
