"""Pure-Python extraction workflow and QA-flag helpers for CloudCompare.

Kept free of `pycc`, `cccorelib`, and Qt imports so full unit and end-to-end
tests run offline against `corridor.server` without CloudCompare installed.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import PluginConfig
from .corridor_client import CorridorClient, RunResult


@dataclass(frozen=True)
class QaFlag:
    rank: int
    x: float
    y: float
    z: float
    layer: str
    kind: str
    confidence: float
    reason: str


@dataclass(frozen=True)
class ExtractionOutcome:
    run: RunResult
    qa_flags: tuple[QaFlag, ...]
    qa_csv_path: Path | None


def parse_qa_flags(qa_json_path: Path | None) -> list[QaFlag]:
    """Parse low-confidence `flagged` entries from `corridor-qa.json`."""
    if qa_json_path is None or not qa_json_path.is_file():
        return []
    raw = json.loads(qa_json_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return []
    flagged = raw.get("flagged")
    if not isinstance(flagged, list):
        return []
    out: list[QaFlag] = []
    for rank, item in enumerate(flagged, start=1):
        if not isinstance(item, dict):
            continue
        try:
            x = float(item["x"])
            y = float(item["y"])
            z = float(item.get("z", 0.0))
        except (KeyError, TypeError, ValueError):
            continue
        out.append(
            QaFlag(
                rank=rank,
                x=x,
                y=y,
                z=z,
                layer=str(item.get("layer") or ""),
                kind=str(item.get("kind") or ""),
                confidence=float(item.get("confidence", 0.0)),
                reason=str(item.get("reason") or ""),
            )
        )
    return out


def write_qa_flags_csv(flags: list[QaFlag], out_csv: Path) -> Path:
    """Write QA flags as an ASCII CSV (`X,Y,Z,...`) importable by CloudCompare."""
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["X", "Y", "Z", "rank", "confidence", "layer", "kind", "reason"])
        for f in flags:
            writer.writerow([f"{f.x:.6f}", f"{f.y:.6f}", f"{f.z:.6f}", f.rank, f"{f.confidence:.4f}", f.layer, f.kind, f.reason])
    return out_csv


ZIP_SUFFIX_BY_JOB = {
    "corridor": "deliverable",
    "canopy": "canopy-deliverable",
    "gpr": "gpr-deliverable",
    "sonar": "bathy-deliverable",
}


def extract_job(
    input_path: Path,
    out_dir: Path,
    cfg: PluginConfig,
    *,
    job_type: str = "corridor",
    options: dict[str, bool] | None = None,
    poll_s: float = 5.0,
    timeout_s: float = 3600.0,
    on_stage: Callable[[str], None] | None = None,
    on_upload_progress: Callable[[int, int], None] | None = None,
    on_download_progress: Callable[[int, int], None] | None = None,
    on_status: Callable[[dict[str, Any]], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> ExtractionOutcome:
    """Run one hosted or local extraction job and collect QA flags."""
    if not input_path.is_file():
        raise FileNotFoundError(f"input file not found: {input_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = ZIP_SUFFIX_BY_JOB.get(job_type, "deliverable")
    out_zip = out_dir / f"{input_path.stem}-{suffix}.zip"
    if options is not None:
        opts = dict(options)
    elif job_type == "corridor":
        opts = {
            "include_curb": cfg.include_curb,
            "curb_pair": cfg.curb_pair,
            "split_marking_color": cfg.split_marking_color,
        }
    else:
        opts = {}
    client = CorridorClient(base_url=cfg.active_url, token=cfg.active_token, user_agent="nil-corridor-cloudcompare/0.2")
    run = client.run(
        input_path,
        out_zip,
        extract_dir=out_dir,
        options=opts,
        job_type=None if job_type == "corridor" else job_type,
        poll_s=poll_s,
        timeout_s=timeout_s,
        on_stage=on_stage,
        on_upload_progress=on_upload_progress,
        on_download_progress=on_download_progress,
        on_status=on_status,
        is_cancelled=is_cancelled,
    )
    flags = parse_qa_flags(run.qa_json_path)
    qa_csv: Path | None = None
    if flags:
        qa_csv = write_qa_flags_csv(flags, out_dir / f"{input_path.stem}-qa-flags.csv")
    return ExtractionOutcome(run=run, qa_flags=tuple(flags), qa_csv_path=qa_csv)


def extract_corridor(
    laz_path: Path,
    out_dir: Path,
    cfg: PluginConfig,
    *,
    options: dict[str, bool] | None = None,
    poll_s: float = 5.0,
    timeout_s: float = 3600.0,
    on_stage: Callable[[str], None] | None = None,
    on_upload_progress: Callable[[int, int], None] | None = None,
    on_download_progress: Callable[[int, int], None] | None = None,
    on_status: Callable[[dict[str, Any]], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> ExtractionOutcome:
    """Run LAS/LAZ -> 3D DXF extraction against Hosted API or Local Docker container."""
    return extract_job(
        laz_path,
        out_dir,
        cfg,
        job_type="corridor",
        options=options,
        poll_s=poll_s,
        timeout_s=timeout_s,
        on_stage=on_stage,
        on_upload_progress=on_upload_progress,
        on_download_progress=on_download_progress,
        on_status=on_status,
        is_cancelled=is_cancelled,
    )
