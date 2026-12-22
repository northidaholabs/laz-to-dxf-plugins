"""Self-contained offline tests for the canonical QGIS, WebODM, and CloudCompare plugins."""

from __future__ import annotations

import ast
import configparser
import importlib.util
import json
import os
import stat
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
QGIS_ROOT = REPO_ROOT / "qgis"
QGIS_PLUGIN = QGIS_ROOT / "nil_corridor_dxf"
WEBODM_ROOT = REPO_ROOT / "webodm"
WEBODM_PLUGIN = WEBODM_ROOT / "corridor_dxf"
CC_ROOT = REPO_ROOT / "cloudcompare"
CC_PLUGIN = CC_ROOT / "nil_corridor_dxf_cc"


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_vendored_clients_are_identical_and_use_http_client() -> None:
    qgis_bytes = (QGIS_PLUGIN / "corridor_client.py").read_bytes()
    assert (WEBODM_PLUGIN / "corridor_client.py").read_bytes() == qgis_bytes
    assert (CC_PLUGIN / "corridor_client.py").read_bytes() == qgis_bytes
    text = qgis_bytes.decode("utf-8")
    assert "import http.client" in text
    assert "urllib.request.urlopen" not in text


def test_all_plugin_python_files_parse_cleanly() -> None:
    py_files = list(QGIS_ROOT.rglob("*.py")) + list(WEBODM_ROOT.rglob("*.py")) + list(CC_ROOT.rglob("*.py"))
    assert len(py_files) >= 16
    for path in py_files:
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def test_qgis_metadata_packaging_and_qa_flags(tmp_path: Path) -> None:
    cfg = configparser.ConfigParser()
    cfg.read(QGIS_PLUGIN / "metadata.txt", encoding="utf-8")
    general = cfg["general"]
    for key in ("name", "qgisMinimumVersion", "description", "version", "author", "email", "about", "tracker", "repository", "homepage"):
        assert general.get(key, "").strip(), f"missing metadata.txt key: {key}"
    assert general.get("hasProcessingProvider") == "yes"
    assert "northidaholabs/laz-to-dxf-plugins" in general["repository"]
    assert "northidaholabs.com/api/corridor" in general["about"]

    pkg = _load_module("qgis_package", QGIS_ROOT / "package.py")
    out_zip = tmp_path / "nil_corridor_dxf.zip"
    pkg.build_zip(out_zip)
    assert out_zip.is_file()
    with zipfile.ZipFile(out_zip) as zf:
        names = set(zf.namelist())
        assert "nil_corridor_dxf/metadata.txt" in names
        assert "nil_corridor_dxf/LICENSE" in names
        assert "nil_corridor_dxf/extract_algorithm.py" in names
        assert "nil_corridor_dxf/thermal_pv_algorithm.py" in names
        assert "nil_corridor_dxf/gpr_algorithm.py" in names
        assert "nil_corridor_dxf/sonar_algorithm.py" in names
        assert "nil_corridor_dxf/corridor_client.py" in names
        assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)

    qa = _load_module("qgis_qa_flags", QGIS_PLUGIN / "qa_flags.py")
    qa_json = tmp_path / "sample-qa.json"
    qa_json.write_text(
        json.dumps({"flagged": [{"x": 1.0, "y": 2.0, "z": 3.0, "layer": "PAVEMENT_EDGE", "confidence": 0.4, "reason": "occluded"}]}),
        encoding="utf-8",
    )
    out_gj = tmp_path / "flags.geojson"
    assert qa.write_qa_flags_geojson(qa_json, out_gj) == 1
    fc = json.loads(out_gj.read_text(encoding="utf-8"))
    assert fc["features"][0]["geometry"]["coordinates"] == [1.0, 2.0, 3.0]


def test_webodm_manifest_packaging_and_runner_guards(tmp_path: Path) -> None:
    manifest = json.loads((WEBODM_PLUGIN / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["license"] == "AGPL-3.0-or-later"
    assert manifest["version"]

    pkg = _load_module("webodm_package", WEBODM_ROOT / "package.py")
    out_zip = tmp_path / "corridor_dxf.zip"
    pkg.build_zip(out_zip)
    assert out_zip.is_file()
    with zipfile.ZipFile(out_zip) as zf:
        names = set(zf.namelist())
        assert "corridor_dxf/manifest.json" in names
        assert "corridor_dxf/plugin.py" in names
        assert "corridor_dxf/runner.py" in names
        assert "corridor_dxf/templates/app.html" in names
        assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)

    sys.path.insert(0, str(WEBODM_ROOT))
    try:
        from corridor_dxf import runner

        out_dir = tmp_path / "out"
        runner.write_status(out_dir, {"state": "finished", "artifacts": {"dxf": "../escape.dxf"}})
        assert runner.resolve_artifact_path(out_dir, "dxf") is None
        assert runner.resolve_artifact_path(out_dir, "bogus") is None

        runner.write_status(out_dir, {"state": "running", "stage": "uploading"})
        with pytest.raises(RuntimeError, match="already in progress"):
            runner.start_task_extraction_async(tmp_path / "x.laz", out_dir, runner.RunnerConfig(), poll_s=0.02)
    finally:
        sys.path.remove(str(WEBODM_ROOT))


def test_cloudcompare_packaging_config_and_qa_csv(tmp_path: Path) -> None:
    pyproject_text = (CC_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '[project.entry-points."cloudcompare.plugins"]' in pyproject_text
    assert "northidaholabs/laz-to-dxf-plugins" in pyproject_text

    pkg = _load_module("cc_package", CC_ROOT / "package.py")
    out_zip = tmp_path / "nil_corridor_dxf_cc.zip"
    pkg.build_zip(out_zip)
    assert out_zip.is_file()
    with zipfile.ZipFile(out_zip) as zf:
        names = set(zf.namelist())
        assert "nil_corridor_dxf_cc/pyproject.toml" in names
        assert "nil_corridor_dxf_cc/run_in_cloudcompare.py" in names
        assert "nil_corridor_dxf_cc/nil_corridor_dxf_cc/plugin.py" in names
        assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)

    sys.path.insert(0, str(CC_ROOT))
    try:
        from nil_corridor_dxf_cc import config as cc_cfg
        from nil_corridor_dxf_cc import workflow as cc_wf

        cfg_file = tmp_path / "cc_cfg.json"
        saved = cc_cfg.PluginConfig(mode="local", local_url="http://127.0.0.1:8787/api/corridor", local_token="secret")
        cc_cfg.save_config(saved, cfg_file)
        if os.name != "nt":
            assert stat.S_IMODE(cfg_file.stat().st_mode) == 0o600
        assert cc_cfg.load_config(cfg_file) == saved

        qa_json = tmp_path / "qa.json"
        qa_json.write_text(json.dumps({"flagged": [{"x": 10.0, "y": 20.0, "z": 5.0, "layer": "SIGN", "confidence": 0.35}]}), encoding="utf-8")
        flags = cc_wf.parse_qa_flags(qa_json)
        assert len(flags) == 1
        csv_path = cc_wf.write_qa_flags_csv(flags, tmp_path / "flags.csv")
        assert "10.000000,20.000000,5.000000,1,0.3500,SIGN" in csv_path.read_text(encoding="utf-8")
    finally:
        sys.path.remove(str(CC_ROOT))


def test_extract_deliverable_finds_v5_classified_laz_and_receipt(tmp_path: Path) -> None:
    import zipfile

    sys.path.insert(0, str(QGIS_ROOT))
    try:
        from nil_corridor_dxf.corridor_client import extract_deliverable

        zpath = tmp_path / "out.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("road.dxf", "0\nEOF\n")
            zf.writestr("road-classified.laz", b"LASF")
            zf.writestr("receipt.json", '{"schema": "nilabs-receipt/v1"}')
        res = extract_deliverable(zpath, tmp_path / "extracted")
        assert res["dxf_path"] is not None and res["dxf_path"].name == "road.dxf"
        assert res["classified_laz_path"] is not None and res["classified_laz_path"].name == "road-classified.laz"
        assert res["receipt_path"] is not None and res["receipt_path"].name == "receipt.json"
    finally:
        sys.path.remove(str(QGIS_ROOT))
