"""Persistent user settings for the CloudCompare Corridor DXF plugin.

Pure-Python (zero Qt or pycc imports) so tests and CLI helpers work offline.
"""

from __future__ import annotations

import json
import os
import stat
from dataclasses import asdict, dataclass
from pathlib import Path

HOSTED_URL = "https://northidaholabs.com/api/corridor"
LOCAL_URL = "http://127.0.0.1:8787/api/corridor"


@dataclass(frozen=True)
class PluginConfig:
    mode: str = "hosted"  # "hosted" or "local"
    hosted_url: str = HOSTED_URL
    local_url: str = LOCAL_URL
    token: str = ""
    local_token: str = ""
    email: str = ""
    include_curb: bool = False
    curb_pair: bool = False
    split_marking_color: bool = False
    open_qa_html: bool = True

    @property
    def active_url(self) -> str:
        raw = self.local_url if self.mode == "local" else self.hosted_url
        return raw.strip().rstrip("/")

    @property
    def active_token(self) -> str | None:
        raw = self.local_token if self.mode == "local" else self.token
        val = raw.strip()
        return val or None


def default_config_path() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "northidaholabs" / "corridor_cloudcompare.json"


def load_config(path: Path | None = None) -> PluginConfig:
    cfg_path = path or default_config_path()
    if not cfg_path.is_file():
        return PluginConfig()
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return PluginConfig()
    if not isinstance(raw, dict):
        return PluginConfig()
    mode = raw.get("mode") if raw.get("mode") in ("hosted", "local") else "hosted"
    return PluginConfig(
        mode=mode,
        hosted_url=str(raw.get("hosted_url") or HOSTED_URL),
        local_url=str(raw.get("local_url") or LOCAL_URL),
        token=str(raw.get("token") or ""),
        local_token=str(raw.get("local_token") or ""),
        email=str(raw.get("email") or ""),
        include_curb=bool(raw.get("include_curb", False)),
        curb_pair=bool(raw.get("curb_pair", False)),
        split_marking_color=bool(raw.get("split_marking_color", False)),
        open_qa_html=bool(raw.get("open_qa_html", True)),
    )


def save_config(cfg: PluginConfig, path: Path | None = None) -> Path:
    cfg_path = path or default_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cfg_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(asdict(cfg), indent=2) + "\n", encoding="utf-8")
    if os.name != "nt":
        os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
    tmp.replace(cfg_path)
    return cfg_path
