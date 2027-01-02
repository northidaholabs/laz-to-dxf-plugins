# North Idaho Labs: Spatial AI Plugin for CloudCompare

CloudCompare-PythonRuntime plugin (`nil_corridor_dxf_cc` `v0.2.0`) with four extraction actions:

- **Extract 3D Road Planimetrics:** selected cloud or `.las`/`.laz` file to layered 3D DXF (`PAVEMENT_EDGE`, `MARKING`, `POLE`, `SIGN`, `SIGN_POLE`, plus dashed `SUGGEST_*` gap-fill layers), ASPRS LAS 1.4 classified cloud from `prod-v6.3-multiclass`, and QA flags loaded back into the DB Tree.
- **Forestry and Canopy Tree Inventory:** forestry LAS/LAZ stand to DXF (`TREE_CROWN`, `TREE_TRUNK`, `DEAD_SNAG`), segmented LAS 1.4, GeoPackage/CSV on disk, and QA flags.
- **GPR Subsurface Utility:** radargram or B-scan file to 3D profile DXF and QA HTML.
- **Sonar and Bathymetry:** survey file to cleaned 3D contour DXF and QA HTML.

No SBET trajectory is required for corridor or canopy clouds. Input coordinates and global shifts are preserved.

## Install

Requires CloudCompare built with **CloudCompare-PythonRuntime** (`pycc`).

### Option 1: Install as a CloudCompare Plugin (recommended)

Unzip `nil_corridor_dxf_cc.zip` and install into CloudCompare's embedded Python environment:

```bash
pip install /path/to/nil_corridor_dxf_cc
```

Restart CloudCompare. These actions appear under **Plugins → Python Plugins**:
- **Extract 3D Road Planimetrics (DXF)...**
- **Forestry and Canopy Tree Inventory...**
- **GPR Subsurface Utility to DXF...**
- **Sonar and Bathymetry to 3D DXF...**
- **Corridor DXF Settings and Sign In...**

### Option 2: Run directly via Python Script Runner (no install)

Unzip `nil_corridor_dxf_cc.zip` anywhere and run `run_in_cloudcompare.py` from **Plugins → Python Script Runner**. That entry point launches corridor extraction. Use the installed plugin actions for Forestry, GPR, and Sonar.

## Execution Modes

1. **Hosted API (`https://northidaholabs.com/api/corridor`)**: sign in with a 6-digit email code (3 free runs) or paste a `nilc_...` partner API key. Files are uploaded over HTTPS and automatically purged after processing.
2. **Local Docker Container (`http://127.0.0.1:8787/api/corridor`)**: run `python -m corridor.server` in your local container for 100% offline / air-gapped processing on your own GPU.

## Packaging from Source

```bash
python3 cloudcompare/package.py --out /tmp/nil_corridor_dxf_cc.zip
```

## License

GPL-2.0-or-later (matching CloudCompare / CloudCompare-PythonRuntime).
