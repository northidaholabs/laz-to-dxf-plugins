"""Pure-Python task extraction runner for the WebODM Corridor DXF plugin.

Kept free of Django/WebODM imports so full end-to-end tests run offline against
`corridor.server` without spinning up a WebODM container.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .corridor_client import CorridorClient, CorridorError

HOSTED_URL = "https://northidaholabs.com/api/corridor"
LOCAL_URL = "http://127.0.0.1:8787/api/corridor"
STATUS_FILE = "corridor-dxf-status.json"
ALLOWED_ARTIFACTS = ("zip", "dxf", "geojson", "csv", "qa_html", "qa_json", "summary", "classified_laz", "gpkg", "receipt")
ZIP_SUFFIX_BY_JOB = {
    "corridor": "road-planimetrics",
    "thermal_pv": "thermal-pv",
    "gpr": "gpr",
    "sonar": "bathy",
    "canopy": "canopy",
}


def _iso_now() -> str:
    return datetime.fromtimestamp(time.time(), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class RunnerConfig:
    mode: str = "hosted"  # "hosted" or "local"
    hosted_url: str = HOSTED_URL
    local_url: str = LOCAL_URL
    token: str = ""
    local_token: str = ""

    @property
    def active_url(self) -> str:
        return (self.local_url if self.mode == "local" else self.hosted_url).strip().rstrip("/")

    @property
    def active_token(self) -> str | None:
        raw = self.local_token if self.mode == "local" else self.token
        val = raw.strip()
        return val or None


def write_status(out_dir: Path, doc: dict[str, Any]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / f".{STATUS_FILE}.tmp"
    tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out_dir / STATUS_FILE)


def read_status(out_dir: Path) -> dict[str, Any]:
    path = out_dir / STATUS_FILE
    if not path.is_file():
        return {"state": "idle"}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {"state": "idle"}
    except (ValueError, OSError):
        return {"state": "idle"}


def resolve_artifact_path(out_dir: Path, artifact: str) -> Path | None:
    if artifact not in ALLOWED_ARTIFACTS:
        return None
    status = read_status(out_dir)
    if status.get("state") != "finished":
        return None
    artifacts = status.get("artifacts")
    if not isinstance(artifacts, dict):
        return None
    rel = artifacts.get(artifact)
    if not isinstance(rel, str) or not rel:
        return None
    root = out_dir.resolve()
    candidate = (root / rel).resolve()
    if root != candidate and root not in candidate.parents:
        return None
    return candidate if candidate.is_file() else None


def run_task_extraction(
    laz_path: Path,
    out_dir: Path,
    cfg: RunnerConfig,
    *,
    options: dict[str, bool] | None = None,
    job_type: str = "corridor",
    poll_s: float = 5.0,
) -> dict[str, Any]:
    """Synchronously run one WebODM task asset through CorridorClient and persist status."""
    started_at = _iso_now()
    if not laz_path.is_file():
        doc = {"state": "failed", "job_type": job_type, "error": f"Input asset not found: {laz_path.name}", "updated_at": _iso_now()}
        write_status(out_dir, doc)
        return doc

    write_status(
        out_dir,
        {
            "state": "running",
            "stage": "creating_job",
            "job_type": job_type,
            "mode": cfg.mode,
            "input_file": laz_path.name,
            "started_at": started_at,
            "updated_at": started_at,
        },
    )

    client = CorridorClient(cfg.active_url, token=cfg.active_token, user_agent="nil-corridor-webodm/0.3")
    zip_suffix = ZIP_SUFFIX_BY_JOB.get(job_type, "deliverable")
    out_zip = out_dir / f"{laz_path.stem}-{zip_suffix}.zip"

    def on_stage(stage: str) -> None:
        write_status(
            out_dir,
            {
                "state": "running",
                "stage": stage,
                "job_type": job_type,
                "mode": cfg.mode,
                "input_file": laz_path.name,
                "started_at": started_at,
                "updated_at": _iso_now(),
            },
        )

    try:
        res = client.run(
            laz_path,
            out_zip,
            extract_dir=out_dir,
            options=options or {},
            job_type=None if job_type == "corridor" else job_type,
            poll_s=poll_s,
            on_stage=on_stage,
        )
    except (CorridorError, OSError) as exc:
        fail_doc = {
            "state": "failed",
            "job_type": job_type,
            "mode": cfg.mode,
            "input_file": laz_path.name,
            "started_at": started_at,
            "updated_at": _iso_now(),
            "error": str(exc),
        }
        write_status(out_dir, fail_doc)
        return fail_doc

    root = out_dir.resolve()

    def _rel(p: Path | None) -> str | None:
        if p is None or not p.is_file():
            return None
        return p.resolve().relative_to(root).as_posix()

    done_doc: dict[str, Any] = {
        "state": "finished",
        "job_type": job_type,
        "mode": cfg.mode,
        "job_id": res.job_id,
        "input_file": laz_path.name,
        "started_at": started_at,
        "finished_at": _iso_now(),
        "updated_at": _iso_now(),
        "remaining_runs": res.remaining_runs,
        "artifacts": {
            "zip": _rel(res.zip_path),
            "dxf": _rel(res.dxf_path),
            "geojson": _rel(res.geojson_path),
            "csv": _rel(res.csv_path),
            "qa_html": _rel(res.qa_html_path),
            "qa_json": _rel(res.qa_json_path),
            "summary": _rel(res.summary_path),
            "classified_laz": _rel(res.classified_laz_path),
            "gpkg": _rel(res.gpkg_path),
            "receipt": _rel(res.receipt_path),
        },
    }
    write_status(out_dir, done_doc)
    return done_doc


def start_task_extraction_async(
    laz_path: Path,
    out_dir: Path,
    cfg: RunnerConfig,
    *,
    options: dict[str, bool] | None = None,
    job_type: str = "corridor",
    poll_s: float = 5.0,
) -> threading.Thread:
    """Launch `run_task_extraction` in a background daemon thread."""
    cur = read_status(out_dir)
    if cur.get("state") == "running":
        raise RuntimeError("extraction already in progress for this task")
    write_status(
        out_dir,
        {
            "state": "running",
            "stage": "queued",
            "job_type": job_type,
            "mode": cfg.mode,
            "input_file": laz_path.name,
            "started_at": _iso_now(),
            "updated_at": _iso_now(),
        },
    )
    t = threading.Thread(
        target=run_task_extraction,
        args=(laz_path, out_dir, cfg),
        kwargs={"options": options, "job_type": job_type, "poll_s": poll_s},
        name=f"corridor-webodm-{job_type}-{out_dir.name}",
        daemon=True,
    )
    t.start()
    return t
