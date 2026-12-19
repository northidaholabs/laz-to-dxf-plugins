"""CloudCompare-PythonRuntime plugin entry point (`CorridorDxfPlugin`).

Loads via `[project.entry-points."cloudcompare.plugins"]` or directly via
`run_in_cloudcompare.py` in CloudCompare's Python Script Runner.
"""

from __future__ import annotations

import logging
import tempfile
import threading
import webbrowser
from pathlib import Path
from typing import Any

from .config import HOSTED_URL, LOCAL_URL, PluginConfig, load_config, save_config
from .corridor_client import CorridorCancelledError, CorridorClient, CorridorError
from .workflow import ExtractionOutcome, extract_corridor

LOG = logging.getLogger(__name__)


def _import_qt() -> Any:
    for mod_name in ("PyQt5", "PySide2", "PyQt6", "PySide6"):
        try:
            widgets = __import__(f"{mod_name}.QtWidgets", fromlist=["QtWidgets"])
            core = __import__(f"{mod_name}.QtCore", fromlist=["QtCore"])
            return widgets, core
        except ImportError:
            continue
    raise ImportError("No Qt bindings (PyQt5/PySide2/PyQt6/PySide6) found in CloudCompare Python runtime.")


def show_settings_dialog(parent: Any = None) -> PluginConfig | None:
    """Open the Hosted API / Local Docker settings & email sign-in dialog."""
    QtWidgets, _ = _import_qt()
    cfg = load_config()

    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle("North Idaho Labs — Corridor DXF Settings")
    dlg.setMinimumWidth(460)
    layout = QtWidgets.QVBoxLayout(dlg)

    mode_row = QtWidgets.QHBoxLayout()
    rb_hosted = QtWidgets.QRadioButton("Hosted API (northidaholabs.com)")
    rb_local = QtWidgets.QRadioButton("Local Docker Container (offline)")
    (rb_local if cfg.mode == "local" else rb_hosted).setChecked(True)
    mode_row.addWidget(rb_hosted)
    mode_row.addWidget(rb_local)
    layout.addLayout(mode_row)

    form = QtWidgets.QFormLayout()
    hosted_url_edit = QtWidgets.QLineEdit(cfg.hosted_url or HOSTED_URL)
    email_edit = QtWidgets.QLineEdit(cfg.email)
    code_edit = QtWidgets.QLineEdit()
    code_edit.setPlaceholderText("6-digit code from email")
    token_edit = QtWidgets.QLineEdit(cfg.token)
    token_edit.setEchoMode(QtWidgets.QLineEdit.Password)
    token_edit.setPlaceholderText("Session token or nilc_... partner API key")
    local_url_edit = QtWidgets.QLineEdit(cfg.local_url or LOCAL_URL)
    local_token_edit = QtWidgets.QLineEdit(cfg.local_token)
    local_token_edit.setEchoMode(QtWidgets.QLineEdit.Password)
    local_token_edit.setPlaceholderText("Optional local bearer token")

    form.addRow("Hosted API URL:", hosted_url_edit)
    form.addRow("Email (3 free runs):", email_edit)

    code_row = QtWidgets.QHBoxLayout()
    btn_send_code = QtWidgets.QPushButton("Send Code")
    btn_verify_code = QtWidgets.QPushButton("Verify Code")
    code_row.addWidget(code_edit)
    code_row.addWidget(btn_send_code)
    code_row.addWidget(btn_verify_code)
    form.addRow("Email Code:", code_row)

    form.addRow("API Token / Key:", token_edit)
    form.addRow("Local Server URL:", local_url_edit)
    form.addRow("Local Token:", local_token_edit)
    layout.addLayout(form)

    cb_curb = QtWidgets.QCheckBox("Include experimental raw CURB layer")
    cb_curb.setChecked(cfg.include_curb)
    cb_curb_pair = QtWidgets.QCheckBox("Extract paired CURB_FLOWLINE / CURB_TOP breaklines")
    cb_curb_pair.setChecked(cfg.curb_pair)
    cb_color = QtWidgets.QCheckBox("Split road markings into yellow/white (requires RGB)")
    cb_color.setChecked(cfg.split_marking_color)
    cb_qa = QtWidgets.QCheckBox("Open interactive 3D QA viewer in browser after extraction")
    cb_qa.setChecked(cfg.open_qa_html)
    for cb in (cb_curb, cb_curb_pair, cb_color, cb_qa):
        layout.addWidget(cb)

    status_lbl = QtWidgets.QLabel("")
    layout.addWidget(status_lbl)

    def _on_send_code() -> None:
        email = email_edit.text().strip()
        if not email:
            status_lbl.setText("Enter an email address first.")
            return
        try:
            client = CorridorClient(base_url=hosted_url_edit.text().strip() or HOSTED_URL)
            client.request_code(email)
            status_lbl.setText(f"Sent 6-digit code to {email}.")
        except (CorridorError, OSError, ValueError) as exc:
            status_lbl.setText(f"Error: {exc}")

    def _on_verify_code() -> None:
        email = email_edit.text().strip()
        code = code_edit.text().strip()
        if not email or not code:
            status_lbl.setText("Enter both email and 6-digit code.")
            return
        try:
            client = CorridorClient(base_url=hosted_url_edit.text().strip() or HOSTED_URL)
            res = client.verify_code(email, code)
            tok = str(res.get("token") or "")
            if tok:
                token_edit.setText(tok)
                status_lbl.setText("Signed in! Click Save to persist token.")
            else:
                status_lbl.setText("Verified, but server did not return a Bearer token.")
        except (CorridorError, OSError, ValueError) as exc:
            status_lbl.setText(f"Verify failed: {exc}")

    btn_send_code.clicked.connect(_on_send_code)
    btn_verify_code.clicked.connect(_on_verify_code)

    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    layout.addWidget(buttons)

    if dlg.exec_() != QtWidgets.QDialog.Accepted:
        return None

    updated = PluginConfig(
        mode="local" if rb_local.isChecked() else "hosted",
        hosted_url=hosted_url_edit.text().strip() or HOSTED_URL,
        local_url=local_url_edit.text().strip() or LOCAL_URL,
        token=token_edit.text().strip(),
        local_token=local_token_edit.text().strip(),
        email=email_edit.text().strip(),
        include_curb=cb_curb.isChecked(),
        curb_pair=cb_curb_pair.isChecked(),
        split_marking_color=cb_color.isChecked(),
        open_qa_html=cb_qa.isChecked(),
    )
    save_config(updated)
    return updated


def _add_qa_flags_to_db(cc: Any, pycc: Any, outcome: ExtractionOutcome, global_shift: Any = None) -> None:
    """Create a CloudCompare point cloud entity for low-confidence QA flags."""
    if not outcome.qa_flags:
        return
    try:
        import numpy as np

        xs = np.array([f.x for f in outcome.qa_flags], dtype=np.float64)
        ys = np.array([f.y for f in outcome.qa_flags], dtype=np.float64)
        zs = np.array([f.z for f in outcome.qa_flags], dtype=np.float64)
        if global_shift is not None:
            xs = xs + float(global_shift.x)
            ys = ys + float(global_shift.y)
            zs = zs + float(global_shift.z)
        cloud = pycc.ccPointCloud(xs, ys, zs)
        cloud.setName(f"Corridor QA Flags ({len(outcome.qa_flags)})")
        if global_shift is not None:
            cloud.setGlobalShift(global_shift)
        sf_idx = cloud.addScalarField("confidence")
        if sf_idx >= 0:
            sf = cloud.getScalarField(sf_idx)
            for idx, flag in enumerate(outcome.qa_flags):
                sf.setValue(idx, float(flag.confidence))
            sf.computeMinAndMax()
            cloud.setCurrentDisplayedScalarField(sf_idx)
            cloud.showSF(True)
        cloud.setPointSize(8)
        cc.addToDB(cloud)
    except (ImportError, RuntimeError, AttributeError, ValueError, TypeError) as exc:
        # Non-fatal: the CSV + 3D HTML QA viewer are always saved in output_dir.
        LOG.warning("Could not add QA flag cloud to CloudCompare DB Tree: %s", exc)


def run_extract_action(parent: Any = None) -> None:
    """Interactive CloudCompare action: export/pick LAZ -> extract DXF -> load into DB Tree."""
    import pycc

    QtWidgets, QtCore = _import_qt()
    cc = pycc.GetInstance()
    cfg = load_config()

    if cfg.mode == "hosted" and not cfg.active_token:
        updated = show_settings_dialog(parent)
        if updated is None:
            return
        cfg = updated

    selected_cloud = None
    global_shift = None
    if cc.haveSelection():
        for ent in cc.getSelectedEntities():
            if isinstance(ent, pycc.ccPointCloud):
                selected_cloud = ent
                if ent.isShifted():
                    global_shift = ent.getGlobalShift()
                break

    temp_export_dir: tempfile.TemporaryDirectory[str] | None = None
    if selected_cloud is not None:
        temp_export_dir = tempfile.TemporaryDirectory(prefix="nil_cc_export_")
        safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in (selected_cloud.getName() or "cloud"))
        laz_path = Path(temp_export_dir.name) / f"{safe_name}.laz"
        params = pycc.FileIOFilter.SaveParameters()
        params.alwaysDisplaySaveDialog = False
        err = pycc.FileIOFilter.SaveToFile(selected_cloud, str(laz_path), params)
        if err != pycc.CC_FERR_NO_ERROR or not laz_path.is_file():
            temp_export_dir.cleanup()
            QtWidgets.QMessageBox.warning(
                parent,
                "North Idaho Labs Corridor DXF",
                "Could not export the selected cloud to LAZ. Please pick a .las/.laz file from disk instead.",
            )
            selected_cloud = None

    if selected_cloud is None:
        picked, _ = QtWidgets.QFileDialog.getOpenFileName(
            parent,
            "Select LAS/LAZ Point Cloud",
            "",
            "LiDAR Point Clouds (*.laz *.las *.LAZ *.LAS)",
        )
        if not picked:
            return
        laz_path = Path(picked)

    out_dir_str = QtWidgets.QFileDialog.getExistingDirectory(
        parent,
        "Select Output Folder for DXF & QA Deliverables",
        str(laz_path.parent),
    )
    if not out_dir_str:
        if temp_export_dir is not None:
            temp_export_dir.cleanup()
        return
    out_dir = Path(out_dir_str)

    progress = QtWidgets.QProgressDialog("Starting Corridor DXF extraction...", "Cancel", 0, 100, parent)
    progress.setWindowTitle("North Idaho Labs — Corridor DXF")
    progress.setWindowModality(QtCore.Qt.WindowModal)
    progress.setMinimumDuration(0)
    progress.setValue(2)

    state: dict[str, Any] = {"stage": "starting", "pct": 2, "outcome": None, "error": None}
    cancelled = threading.Event()

    def _on_stage(stage: str) -> None:
        state["stage"] = stage

    def _on_upload(sent: int, total: int) -> None:
        if total > 0:
            state["pct"] = 5 + int(35 * sent / total)

    def _on_download(got: int, total: int) -> None:
        if total > 0:
            state["pct"] = 85 + int(12 * got / total)

    def _on_status(doc: dict[str, Any]) -> None:
        st = str(doc.get("state") or "processing")
        state["stage"] = f"processing ({st})"
        state["pct"] = min(84, max(42, int(state["pct"]) + 2))

    def _worker() -> None:
        try:
            state["outcome"] = extract_corridor(
                laz_path,
                out_dir,
                cfg,
                on_stage=_on_stage,
                on_upload_progress=_on_upload,
                on_download_progress=_on_download,
                on_status=_on_status,
                is_cancelled=cancelled.is_set,
            )
        except (CorridorError, CorridorCancelledError, OSError, ValueError, RuntimeError) as exc:
            state["error"] = exc

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()

    try:
        while thread.is_alive():
            if progress.wasCanceled():
                cancelled.set()
            progress.setLabelText(f"Stage: {state['stage']}")
            progress.setValue(int(state["pct"]))
            QtWidgets.QApplication.processEvents()
            thread.join(timeout=0.1)
    finally:
        progress.close()
        if temp_export_dir is not None:
            temp_export_dir.cleanup()

    if state["error"] is not None:
        err = state["error"]
        if isinstance(err, CorridorCancelledError):
            QtWidgets.QMessageBox.information(parent, "North Idaho Labs Corridor DXF", "Extraction cancelled.")
        elif isinstance(err, CorridorError):
            QtWidgets.QMessageBox.critical(parent, "North Idaho Labs Corridor DXF", f"API Error: {err}")
        else:
            QtWidgets.QMessageBox.critical(parent, "North Idaho Labs Corridor DXF", f"Extraction failed: {err}")
        return

    outcome: ExtractionOutcome = state["outcome"]
    if outcome.run.dxf_path and outcome.run.dxf_path.is_file():
        load_params = pycc.FileIOFilter.LoadParameters()
        load_params.alwaysDisplayLoadDialog = False
        cc.loadFile(str(outcome.run.dxf_path), load_params)

    _add_qa_flags_to_db(cc, pycc, outcome, global_shift=global_shift)
    cc.updateUI()

    if cfg.open_qa_html and outcome.run.qa_html_path and outcome.run.qa_html_path.is_file():
        webbrowser.open(outcome.run.qa_html_path.as_uri())

    QtWidgets.QMessageBox.information(
        parent,
        "North Idaho Labs Corridor DXF",
        f"Done! Loaded 3D DXF into CloudCompare.\n"
        f"DXF: {outcome.run.dxf_path}\n"
        f"Low-confidence QA flags: {len(outcome.qa_flags)}\n"
        f"Job ID: {outcome.run.job_id}",
    )


try:
    import pycc as _pycc

    _PLUGIN_BASE: type = _pycc.PythonPluginInterface
except ImportError:  # Offline test / packaging environment without CloudCompare runtime

    class _PLUGIN_BASE:  # type: ignore[no-redef]
        def __init__(self) -> None:
            pass


class CorridorDxfPlugin(_PLUGIN_BASE):  # type: ignore[misc]
    """CloudCompare-PythonRuntime plugin registering Corridor DXF actions."""

    def __init__(self) -> None:
        super().__init__()

    def getActions(self) -> list[Any]:
        import pycc

        return [
            pycc.Action(name="Extract 3D Road Planimetrics (DXF)...", target=run_extract_action),
            pycc.Action(name="Corridor DXF Settings & Sign In...", target=show_settings_dialog),
        ]

    def stop(self) -> None:
        return None
