"""Package the CloudCompare-PythonRuntime plugin into `nil_corridor_dxf_cc.zip`.

Syncs `corridor/client.py` into `nil_corridor_dxf_cc/corridor_client.py` first so
the packaged plugin always ships the exact canonical stdlib client, and strips caches.

Usage:
  python3 corridor/plugins/cloudcompare/package.py [--out /tmp/nil_corridor_dxf_cc.zip] [--sync-only]
"""

from __future__ import annotations

import argparse
import shutil
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
CANONICAL_CLIENT = REPO_ROOT / "corridor" / "client.py"
PKG_DIR = HERE / "nil_corridor_dxf_cc"
VENDORED_CLIENT = PKG_DIR / "corridor_client.py"
ROOT_FILES = ("pyproject.toml", "README.md", "LICENSE", "run_in_cloudcompare.py")
SKIP_NAMES = {"__pycache__", ".DS_Store", ".pytest_cache"}


def sync_client() -> None:
    if CANONICAL_CLIENT.is_file():
        shutil.copyfile(CANONICAL_CLIENT, VENDORED_CLIENT)


def build_zip(out_zip: Path) -> Path:
    sync_client()
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in ROOT_FILES:
            fpath = HERE / fname
            if fpath.is_file():
                zf.write(fpath, arcname=f"nil_corridor_dxf_cc/{fname}")
        for path in sorted(PKG_DIR.rglob("*")):
            if path.is_dir():
                continue
            if any(part in SKIP_NAMES for part in path.parts) or path.suffix == ".pyc":
                continue
            arcname = Path("nil_corridor_dxf_cc") / "nil_corridor_dxf_cc" / path.relative_to(PKG_DIR)
            zf.write(path, arcname=arcname.as_posix())
    return out_zip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync client and build CloudCompare plugin ZIP.")
    parser.add_argument("--out", type=Path, default=HERE / "dist" / "nil_corridor_dxf_cc.zip", help="Output ZIP path")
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
