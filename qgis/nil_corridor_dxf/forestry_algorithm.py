"""QGIS Processing algorithm: Forestry / Canopy LAS/LAZ -> tree inventory DXF, GeoPackage, CSV."""

from __future__ import annotations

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

try:
    from qgis.core import QgsPointCloudLayer
except ImportError:  # QGIS builds without PDAL point-cloud provider
    QgsPointCloudLayer = None  # type: ignore[assignment]

from .corridor_client import CorridorCancelledError, CorridorClient, CorridorError
from .qa_flags import write_qa_flags_geojson
from .settings import load_settings, processing_flag_advanced


class ExtractForestryCanopyAlgorithm(QgsProcessingAlgorithm):
    INPUT_CLOUD = "INPUT_CLOUD"
    OUTPUT_DIR = "OUTPUT_DIR"
    LOAD_IN_QGIS = "LOAD_IN_QGIS"
    API_URL_OVERRIDE = "API_URL_OVERRIDE"
    API_AUTH_OVERRIDE = "API_AUTH_OVERRIDE"

    OUTPUT_DXF = "OUTPUT_DXF"
    OUTPUT_GPKG = "OUTPUT_GPKG"
    OUTPUT_CSV = "OUTPUT_CSV"
    OUTPUT_SEGMENTED_LAS = "OUTPUT_SEGMENTED_LAS"
    OUTPUT_QA_FLAGS = "OUTPUT_QA_FLAGS"
    OUTPUT_ZIP = "OUTPUT_ZIP"
    OUTPUT_JOB_ID = "OUTPUT_JOB_ID"

    def name(self) -> str:
        return "extract_forestry_canopy_inventory"

    def displayName(self) -> str:
        return "Forestry and Canopy Tree Inventory"

    def group(self) -> str:
        return "Forestry Canopy"

    def groupId(self) -> str:
        return "forestry_canopy"

    def shortHelpString(self) -> str:
        return (
            "Segments individual tree crowns and dead snags from a forestry LAS/LAZ stand "
            "using the North Idaho Labs canopy-chm-watershed-v1 engine. Outputs a 3D DXF "
            "(TREE_CROWN, TREE_TRUNK, DEAD_SNAG), GeoPackage and CSV tree tables, a LAS 1.4 "
            "segmented cloud, and clickable QA flags for low-confidence crowns.\n\n"
            "Uses the same North Idaho Labs account / API key or offline local Docker container "
            "configured under Plugins -> North Idaho Labs -> Settings / Sign In."
        )

    def createInstance(self) -> ExtractForestryCanopyAlgorithm:
        return ExtractForestryCanopyAlgorithm()

    def initAlgorithm(self, config: dict[str, Any] | None = None) -> None:
        self.addParameter(
            QgsProcessingParameterFile(
                self.INPUT_CLOUD,
                "Input Forestry LAS/LAZ Point Cloud",
                behavior=QgsProcessingParameterFile.Behavior.File,
                fileFilter="LiDAR Point Clouds (*.laz *.las *.LAZ *.LAS)",
            )
        )
        self.addParameter(
            QgsProcessingParameterFolderDestination(
                self.OUTPUT_DIR,
                "Output Folder (DXF, GeoPackage, CSV, Segmented LAS, QA Flags, ZIP)",
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.LOAD_IN_QGIS,
                "Load tree DXF, GeoPackage, QA flags, and segmented cloud into current QGIS project",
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

        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_DXF, "Canopy Tree DXF"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_GPKG, "Tree Inventory GeoPackage"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_CSV, "Tree Inventory CSV"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_SEGMENTED_LAS, "Segmented LAS 1.4 Cloud"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_QA_FLAGS, "QA Low-Confidence Flags (GeoJSON)"))
        self.addOutput(QgsProcessingOutputFile(self.OUTPUT_ZIP, "Deliverable ZIP"))
        self.addOutput(QgsProcessingOutputString(self.OUTPUT_JOB_ID, "Job ID"))

    def processAlgorithm(
        self,
        parameters: dict[str, Any],
        context: QgsProcessingContext,
        feedback: QgsProcessingFeedback,
    ) -> dict[str, Any]:
        input_path = Path(self.parameterAsFile(parameters, self.INPUT_CLOUD, context))
        if not input_path.is_file():
            raise QgsProcessingException(f"Input forestry point cloud not found: {input_path}")
        out_dir = Path(self.parameterAsString(parameters, self.OUTPUT_DIR, context))
        out_dir.mkdir(parents=True, exist_ok=True)
        load_in_qgis = self.parameterAsBool(parameters, self.LOAD_IN_QGIS, context)

        cfg = load_settings()
        base_url = self.parameterAsString(parameters, self.API_URL_OVERRIDE, context).strip() or cfg.active_url
        token = self.parameterAsString(parameters, self.API_AUTH_OVERRIDE, context).strip() or cfg.active_token

        if not token and "northidaholabs.com" in base_url:
            raise QgsProcessingException(
                "No Hosted API token configured. Open Plugins -> North Idaho Labs -> Settings / Sign In "
                "to sign in with a 6-digit email code (3 free runs) or paste an API key, or switch to Local Container mode."
            )

        client = CorridorClient(base_url, token=token, user_agent="nil-corridor-qgis/0.6")
        out_zip = out_dir / f"{input_path.stem}-canopy-deliverable.zip"

        def on_stage(stage: str) -> None:
            feedback.pushInfo(f"Forestry [{stage}]...")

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
                job_type="canopy",
                poll_s=2.0 if "127.0.0.1" in base_url or "localhost" in base_url else 5.0,
                on_stage=on_stage,
                on_upload_progress=on_upload,
                on_download_progress=on_download,
                on_status=on_status,
                is_cancelled=feedback.isCanceled,
            )
        except CorridorCancelledError as exc:
            raise QgsProcessingException("Forestry canopy extraction cancelled by user.") from exc
        except (CorridorError, OSError) as exc:
            raise QgsProcessingException(f"Forestry canopy extraction failed: {exc}") from exc

        feedback.setProgress(98.0)

        qa_flags_path: Path | None = None
        if res.qa_json_path is not None and res.qa_json_path.is_file():
            qa_flags_path = out_dir / f"{input_path.stem}-canopy-qa-flags.geojson"
            flag_count = write_qa_flags_geojson(res.qa_json_path, qa_flags_path)
            feedback.pushInfo(f"Wrote {flag_count} canopy QA review flag(s) to {qa_flags_path}")

        if load_in_qgis:
            project_crs = QgsProject.instance().crs()
            if res.dxf_path is not None and res.dxf_path.is_file():
                dxf_layer = QgsVectorLayer(str(res.dxf_path), f"{input_path.stem} Canopy DXF", "ogr")
                if dxf_layer.isValid():
                    if not dxf_layer.crs().isValid() and project_crs.isValid():
                        dxf_layer.setCrs(project_crs)
                    context.temporaryLayerStore().addMapLayer(dxf_layer)
                    details = QgsProcessingContext.LayerDetails(dxf_layer.name(), QgsProject.instance(), self.OUTPUT_DXF)
                    context.addLayerToLoadOnCompletion(dxf_layer.id(), details)
            if res.gpkg_path is not None and res.gpkg_path.is_file():
                gpkg_layer = QgsVectorLayer(str(res.gpkg_path), f"{input_path.stem} Tree Inventory", "ogr")
                if gpkg_layer.isValid():
                    if not gpkg_layer.crs().isValid() and project_crs.isValid():
                        gpkg_layer.setCrs(project_crs)
                    context.temporaryLayerStore().addMapLayer(gpkg_layer)
                    details = QgsProcessingContext.LayerDetails(gpkg_layer.name(), QgsProject.instance(), self.OUTPUT_GPKG)
                    context.addLayerToLoadOnCompletion(gpkg_layer.id(), details)
            if qa_flags_path is not None and qa_flags_path.is_file():
                qa_layer = QgsVectorLayer(str(qa_flags_path), f"{input_path.stem} Canopy QA Flags", "ogr")
                if qa_layer.isValid():
                    if project_crs.isValid():
                        qa_layer.setCrs(project_crs)
                    context.temporaryLayerStore().addMapLayer(qa_layer)
                    details = QgsProcessingContext.LayerDetails(qa_layer.name(), QgsProject.instance(), self.OUTPUT_QA_FLAGS)
                    context.addLayerToLoadOnCompletion(qa_layer.id(), details)
            if (
                QgsPointCloudLayer is not None
                and res.classified_laz_path is not None
                and res.classified_laz_path.is_file()
            ):
                pc_layer = QgsPointCloudLayer(
                    str(res.classified_laz_path), f"{input_path.stem} Segmented Canopy", "pdal"
                )
                if pc_layer.isValid():
                    if not pc_layer.crs().isValid() and project_crs.isValid():
                        pc_layer.setCrs(project_crs)
                    context.temporaryLayerStore().addMapLayer(pc_layer)
                    details = QgsProcessingContext.LayerDetails(
                        pc_layer.name(), QgsProject.instance(), self.OUTPUT_SEGMENTED_LAS
                    )
                    context.addLayerToLoadOnCompletion(pc_layer.id(), details)

        feedback.setProgress(100.0)
        return {
            self.OUTPUT_DXF: str(res.dxf_path) if res.dxf_path else "",
            self.OUTPUT_GPKG: str(res.gpkg_path) if res.gpkg_path else "",
            self.OUTPUT_CSV: str(res.csv_path) if res.csv_path else "",
            self.OUTPUT_SEGMENTED_LAS: str(res.classified_laz_path) if res.classified_laz_path else "",
            self.OUTPUT_QA_FLAGS: str(qa_flags_path) if qa_flags_path else "",
            self.OUTPUT_ZIP: str(res.zip_path),
            self.OUTPUT_JOB_ID: res.job_id,
        }
