"""Package the QGIS plugin into an uploadable `nil_corridor_dxf.zip` for plugins.qgis.org.

Syncs `corridor/client.py` into `nil_corridor_dxf/corridor_client.py` first so the
packaged plugin always ships the exact canonical stdlib client, and strips caches.

Usage:
  python3 qgis/package.py [--out /tmp/nil_corridor_dxf.zip] [--sync-only]
  python3 corridor/plugins/qgis/package.py [--out /tmp/nil_corridor_dxf.zip] [--sync-only]
"""

from __future__ import annotations

import argparse
import shutil
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _canonical_client() -> Path:
    """Locate corridor/client.py in either the monorepo or this plugins repo."""
    for root in HERE.parents:
        candidate = root / "corridor" / "client.py"
        if candidate.is_file():
            return candidate
    return HERE.parent / "corridor" / "client.py"


CANONICAL_CLIENT = _canonical_client()
PLUGIN_DIR = HERE / "nil_corridor_dxf"
VENDORED_CLIENT = PLUGIN_DIR / "corridor_client.py"
SKIP_NAMES = {"__pycache__", ".DS_Store", ".pytest_cache"}


def sync_client() -> None:
    if CANONICAL_CLIENT.is_file():
        shutil.copyfile(CANONICAL_CLIENT, VENDORED_CLIENT)


def build_zip(out_zip: Path) -> Path:
    sync_client()
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(PLUGIN_DIR.rglob("*")):
            if path.is_dir():
                continue
            if any(part in SKIP_NAMES for part in path.parts) or path.suffix == ".pyc":
                continue
            arcname = Path(PLUGIN_DIR.name) / path.relative_to(PLUGIN_DIR)
            zf.write(path, arcname=arcname.as_posix())
    return out_zip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync client and build QGIS plugin ZIP.")
    parser.add_argument("--out", type=Path, default=HERE / "dist" / "nil_corridor_dxf.zip", help="Output ZIP path")
    parser.add_argument("--sync-only", action="store_true", help="Only sync corridor_client.py without writing a ZIP")
    args = parser.parse_args(argv)
    if args.sync_only:
        sync_client()
        print(f"Synced {VENDORED_CLIENT}")
        return 0
    built = build_zip(args.out)
    print(built)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
