"""Settings and sign-in dialog for Hosted API (6-digit code / API key) or Local Docker container."""

from __future__ import annotations

from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from .corridor_client import CorridorClient, CorridorError
from .settings import CorridorSettings, load_settings, save_settings


class CorridorAuthDialog(QDialog):
    """Configure hosted (3 free runs via email OTP or partner API key) or offline local container."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("North Idaho Labs: Corridor DXF Settings")
        self.setMinimumWidth(460)
        self._cfg = load_settings()

        root = QVBoxLayout(self)

        # Mode selector
        mode_box = QGroupBox("Processing Backend")
        mode_lay = QHBoxLayout(mode_box)
        self._rb_hosted = QRadioButton("Hosted API (3 free runs / API key)")
        self._rb_local = QRadioButton("Local Docker Container (offline)")
        mode_lay.addWidget(self._rb_hosted)
        mode_lay.addWidget(self._rb_local)
        root.addWidget(mode_box)

        # Hosted group
        self._hosted_box = QGroupBox("Hosted API (northidaholabs.com)")
        h_form = QFormLayout(self._hosted_box)
        self._hosted_url = QLineEdit(self._cfg.hosted_url)
        self._email = QLineEdit(self._cfg.email)
        self._email.setPlaceholderText("you@company.com")

        otp_row = QHBoxLayout()
        self._btn_send_code = QPushButton("Email 6-digit code")
        self._code_input = QLineEdit()
        self._code_input.setPlaceholderText("000000")
        self._code_input.setMaxLength(6)
        self._btn_verify = QPushButton("Verify")
        otp_row.addWidget(self._btn_send_code)
        otp_row.addWidget(self._code_input)
        otp_row.addWidget(self._btn_verify)

        self._hosted_token = QLineEdit(self._cfg.token)
        self._hosted_token.setEchoMode(QLineEdit.EchoMode.Password)
        self._hosted_token.setPlaceholderText("Auto-filled on Verify, or paste nilc_... partner API key")

        h_form.addRow("API URL:", self._hosted_url)
        h_form.addRow("Work email:", self._email)
        h_form.addRow("One-time sign-in:", otp_row)
        h_form.addRow("Bearer token / API key:", self._hosted_token)
        root.addWidget(self._hosted_box)

        # Local group
        self._local_box = QGroupBox("Local Offline Container (python -m corridor.server)")
        l_form = QFormLayout(self._local_box)
        self._local_url = QLineEdit(self._cfg.local_url)
        self._local_token = QLineEdit(self._cfg.local_token)
        self._local_token.setEchoMode(QLineEdit.EchoMode.Password)
        self._local_token.setPlaceholderText("Optional (CORRIDOR_SERVER_TOKEN)")
        l_form.addRow("Container URL:", self._local_url)
        l_form.addRow("Bearer token:", self._local_token)
        root.addWidget(self._local_box)

        # Quick links for self-serve credits & air-gapped local workstation license
        links_lbl = QLabel(
            '<a href="https://northidaholabs.com/buyers.html">Buy Credits ($79 / $199)</a>'
            ' &middot; '
            '<a href="https://northidaholabs.com/buyers.html#local">Local Workstation License ($1,499 + nilabs install-local)</a>'
            ' &middot; '
            '<a href="https://northidaholabs.com/tools.html">Web Tools</a>'
        )
        links_lbl.setOpenExternalLinks(True)
        links_lbl.setWordWrap(True)
        root.addWidget(links_lbl)

        # Test connection row
        test_row = QHBoxLayout()
        self._btn_test = QPushButton("Test Connection / Check Runs")
        self._status_lbl = QLabel("")
        self._status_lbl.setWordWrap(True)
        test_row.addWidget(self._btn_test)
        test_row.addWidget(self._status_lbl, 1)
        root.addLayout(test_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        root.addWidget(buttons)

        # Wire signals
        self._rb_hosted.toggled.connect(self._sync_mode_ui)
        self._btn_send_code.clicked.connect(self._on_send_code)
        self._btn_verify.clicked.connect(self._on_verify_code)
        self._btn_test.clicked.connect(self._on_test)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        if self._cfg.mode == "local":
            self._rb_local.setChecked(True)
        else:
            self._rb_hosted.setChecked(True)
        self._sync_mode_ui()

    def _sync_mode_ui(self) -> None:
        hosted = self._rb_hosted.isChecked()
        self._hosted_box.setEnabled(hosted)
        self._local_box.setEnabled(not hosted)

    def _current_cfg(self) -> CorridorSettings:
        return CorridorSettings(
            mode="local" if self._rb_local.isChecked() else "hosted",
            hosted_url=self._hosted_url.text().strip(),
            local_url=self._local_url.text().strip(),
            token=self._hosted_token.text().strip(),
            local_token=self._local_token.text().strip(),
            email=self._email.text().strip(),
        )

    def _on_send_code(self) -> None:
        email = self._email.text().strip()
        if not email:
            QMessageBox.warning(self, "Email required", "Enter your work email address first.")
            return
        client = CorridorClient(self._hosted_url.text().strip())
        try:
            client.request_code(email)
        except CorridorError as exc:
            QMessageBox.critical(self, "Could not send code", str(exc))
            return
        self._status_lbl.setText(f"6-digit code emailed to {email} (expires in 10 min).")
        self._code_input.setFocus()

    def _on_verify_code(self) -> None:
        email = self._email.text().strip()
        code = self._code_input.text().strip()
        if not email or len(code) != 6:
            QMessageBox.warning(self, "Invalid input", "Enter your email and the 6-digit verification code.")
            return
        client = CorridorClient(self._hosted_url.text().strip())
        try:
            resp = client.verify_code(email, code)
        except CorridorError as exc:
            QMessageBox.critical(self, "Verification failed", str(exc))
            return
        if client.token:
            self._hosted_token.setText(client.token)
        rem = resp.get("remaining_runs", "?")
        max_runs = resp.get("max_runs", "?")
        self._status_lbl.setText(f"Signed in as {resp.get('email', email)} ({rem} of {max_runs} runs left).")

    def _on_test(self) -> None:
        cfg = self._current_cfg()
        client = CorridorClient(cfg.active_url, token=cfg.active_token)
        try:
            health = client.health()
            if cfg.active_token or cfg.mode == "local":
                me = client.me()
                if me.get("mode") == "local":
                    self._status_lbl.setText(f"Connected to local container ({health.get('model') or 'default model'}).")
                else:
                    self._status_lbl.setText(
                        f"Connected as {me.get('email')}: {me.get('remaining_runs')} of {me.get('max_runs')} runs remaining."
                    )
            else:
                self._status_lbl.setText("Server reachable (sign in or paste an API key to run hosted jobs).")
        except CorridorError as exc:
            self._status_lbl.setText(f"Error: {exc}")

    def _on_accept(self) -> None:
        save_settings(self._current_cfg())
        self.accept()
