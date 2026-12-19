"""Pure-Python helpers for parsing corridor QA JSON into GeoJSON + summaries.

Kept free of PyQGIS imports so unit tests run offline without a QGIS install.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def qa_json_to_geojson(qa_doc: dict[str, Any]) -> dict[str, Any]:
    """Convert `corridor-qa.json` low-confidence `flagged` entries to a 3D GeoJSON FeatureCollection."""
    flagged = qa_doc.get("flagged")
    features: list[dict[str, Any]] = []
    if isinstance(flagged, list):
        for rank, item in enumerate(flagged, start=1):
            if not isinstance(item, dict):
                continue
            try:
                x = float(item["x"])
                y = float(item["y"])
                z = float(item.get("z", 0.0))
            except (KeyError, TypeError, ValueError):
                continue
            props: dict[str, Any] = {
                "rank": rank,
                "layer": str(item.get("layer") or ""),
                "kind": str(item.get("kind") or ""),
                "confidence": float(item.get("confidence", 0.0)),
            }
            if "vertices" in item and item["vertices"] is not None:
                props["vertices"] = int(item["vertices"])
            if "reason" in item and item["reason"] is not None:
                props["reason"] = str(item["reason"])
            features.append(
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [x, y, z]},
                    "properties": props,
                }
            )
    return {"type": "FeatureCollection", "features": features}


def write_qa_flags_geojson(qa_json_path: Path, out_geojson: Path) -> int:
    """Read `qa_json_path`, write `out_geojson`, and return the number of flag features written."""
    doc = json.loads(qa_json_path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise TypeError(f"expected JSON object in {qa_json_path}")
    fc = qa_json_to_geojson(doc)
    out_geojson.parent.mkdir(parents=True, exist_ok=True)
    out_geojson.write_text(json.dumps(fc, indent=2) + "\n", encoding="utf-8")
    return len(fc["features"])
