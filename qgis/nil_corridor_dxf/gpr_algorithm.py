"""QGIS Processing algorithm: GPR radargram / B-scan -> subsurface utility profile DXF, CSV & QA HTML."""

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


class ExtractGprDxfAlgorithm(QgsProcessingAlgorithm):
    INPUT_FILE = "INPUT_FILE"
    OUTPUT_DIR = "OUTPUT_DIR"
    LOAD_IN_QGIS = "LOAD_IN_QGIS"
    OPEN_QA_HTML = "OPEN_QA_HTML"
    API_URL_OVERRIDE = "API_URL_OVERRIDE"
    API_AUTH_OVERRIDE = "API_AUTH_OVERRIDE"

    OUTPUT_DXF = "OUTPUT_DXF"
    OUTPUT_CSV = "OUTPUT_CSV"
    OUTPUT_QA_HTML = "OUTPUT_QA_HTML"
    OUTPUT_ZIP = "OUTPUT_ZIP"
    OUTPUT_JOB_ID = "OUTPUT_JOB_ID"

    def name(self) -> str:
        return "extract_gpr_utility_dxf"

    def displayName(self) -> str:
        return "GPR Subsurface Utility to DXF"

    def group(self) -> str:
        return "Subsurface GPR"

    def groupId(self) -> str:
        return "subsurface_gpr"

    def shortHelpString(self) -> str:
        return (
            "Detects buried utility hyperbolas and subsurface voids from native GSSI (.dzt), "
            "Sensors & Software (.dt1), MALA (.rd3), NumPy/CSV trace matrices, or B-scan images "
            "(.png/.jpg/.tif). Outputs a 3D AC1015 profile DXF (GPR_SURVEY_LINE, GPR_UTILITY_APEX, "
            "GPR_UTILITY_HYPERBOLA, GPR_VOID_ZONE, GPR_CONFIDENCE_LOW), utility schedule CSV, and "
            "an interactive browser QA viewer.\n\n"
            "Uses the same North Idaho Labs account / API key or offline local Docker container "
            "configured under Plugins -> North Idaho Labs -> Settings / Sign In."
        )

    def createInstance(self) -> ExtractGprDxfAlgorithm:
        return ExtractGprDxfAlgorithm()

    def initAlgorithm(self, config: dict[str, Any] | None = None) -> None:
        self.addParameter(
            QgsProcessingParameterFile(
                self.INPUT_FILE,
                "Input GPR Radargram or B-scan Image",
                behavior=QgsProcessingParameterFile.Behavior.File,
                fileFilter="GPR Radargrams (*.dzt *.dt1 *.rd3 *.npy *.npz *.csv *.png *.jpg *.jpeg *.tif *.tiff)",
            )
        )
        self.addParameter(
            QgsProcessingParameterFolderDestination(
                self.OUTPUT_DIR,
                "Output Folder (DXF, Schedule CSV, QA Viewer, ZIP)",
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.LOAD_IN_QGIS,
                "Add profile DXF layer to current QGIS project",
                defaultValue=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.OPEN_QA_HTML,
                "Open interactive radargram QA viewer in browser when finished",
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

        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_DXF, "GPR Profile DXF"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_CSV, "GPR Utility Schedule CSV"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_QA_HTML, "Interactive GPR QA HTML"))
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
            raise QgsProcessingException(f"Input GPR file not found: {input_path}")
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

        client = CorridorClient(base_url, token=token, user_agent="nil-corridor-qgis/0.3")
        out_zip = out_dir / f"{input_path.stem}-gpr-deliverable.zip"

        def on_stage(stage: str) -> None:
            feedback.pushInfo(f"GPR [{stage}]...")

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
                job_type="gpr",
                poll_s=2.0 if "127.0.0.1" in base_url or "localhost" in base_url else 5.0,
                on_stage=on_stage,
                on_upload_progress=on_upload,
                on_download_progress=on_download,
                on_status=on_status,
                is_cancelled=feedback.isCanceled,
            )
        except CorridorCancelledError as exc:
            raise QgsProcessingException("GPR extraction cancelled by user.") from exc
        except (CorridorError, OSError) as exc:
            raise QgsProcessingException(f"GPR extraction failed: {exc}") from exc

        feedback.setProgress(98.0)

        if load_in_qgis and res.dxf_path is not None and res.dxf_path.is_file():
            dxf_layer = QgsVectorLayer(str(res.dxf_path), f"{input_path.stem} GPR Profile DXF", "ogr")
            if dxf_layer.isValid():
                context.temporaryLayerStore().addMapLayer(dxf_layer)
                details = QgsProcessingContext.LayerDetails(dxf_layer.name(), QgsProject.instance(), self.OUTPUT_DXF)
                context.addLayerToLoadOnCompletion(dxf_layer.id(), details)

        if open_qa_html and res.qa_html_path is not None and res.qa_html_path.is_file():
            webbrowser.open(res.qa_html_path.as_uri())

        feedback.setProgress(100.0)
        return {
            self.OUTPUT_DXF: str(res.dxf_path) if res.dxf_path else "",
            self.OUTPUT_CSV: str(res.csv_path) if res.csv_path else "",
            self.OUTPUT_QA_HTML: str(res.qa_html_path) if res.qa_html_path else "",
            self.OUTPUT_ZIP: str(res.zip_path),
            self.OUTPUT_JOB_ID: res.job_id,
        }
