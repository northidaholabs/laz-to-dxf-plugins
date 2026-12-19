# North Idaho Labs — Corridor DXF Plugin for CloudCompare

Extracts layered 3D road planimetrics (`PAVEMENT_EDGE`, `MARKING`, `POLE`, `SIGN`, `SIGN_POLE`, plus separate dashed `SUGGEST_*` gap-fill layers) and low-confidence QA flags from a selected CloudCompare point cloud or a `.las`/`.laz` file on disk, and loads the resulting 3D DXF directly back into CloudCompare's DB Tree.

No SBET trajectory is required; input coordinates and global shifts are preserved verbatim.

## Install

Requires CloudCompare built with **CloudCompare-PythonRuntime** (`pycc`).

### Option 1: Install as a CloudCompare Plugin (recommended)

Unzip `nil_corridor_dxf_cc.zip` and install into CloudCompare's embedded Python environment:

```bash
pip install /path/to/nil_corridor_dxf_cc
```

Restart CloudCompare. Two actions appear under **Plugins → Python Plugins**:
- **Extract 3D Road Planimetrics (DXF)...**
- **Corridor DXF Settings & Sign In...**

### Option 2: Run directly via Python Script Runner (no install)

Unzip `nil_corridor_dxf_cc.zip` anywhere and run `run_in_cloudcompare.py` from **Plugins → Python Script Runner**.

## Execution Modes

1. **Hosted API (`https://northidaholabs.com/api/corridor`)** — sign in with a 6-digit email code (3 free runs) or paste a `nilc_...` partner API key. Point clouds are uploaded over HTTPS and automatically purged after processing.
2. **Local Docker Container (`http://127.0.0.1:8787/api/corridor`)** — run `python -m corridor.server` in your local container for 100% offline / air-gapped processing on your own GPU.

## Packaging from Source

```bash
python3 corridor/plugins/cloudcompare/package.py --out /tmp/nil_corridor_dxf_cc.zip
```

## License

GPL-2.0-or-later (matching CloudCompare / CloudCompare-PythonRuntime).
