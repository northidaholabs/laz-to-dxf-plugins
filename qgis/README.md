# QGIS Plugin: North Idaho Labs Spatial AI to 3D DXF

QGIS Processing plugin (`nil_corridor_dxf` `v0.6.0`) with five 1-click tools under **Plugins → North Idaho Labs**:

- **LAZ to 3D DXF Road Planimetrics:** mobile LiDAR (>= 80 ground pts/m2) or low-altitude UAV (15-80 pts/m2) `.las`/`.laz` to layered 3D road planimetric DXF (`PAVEMENT_EDGE`, `MARKING`, `POLE`, `SIGN`, `SIGN_POLE`, plus dashed `SUGGEST_*` gap-fill layers), optional ASPRS LAS 1.4 classified LAZ from `prod-v6.2-multiclass`, and clickable QA Flags. Exact input coordinates are preserved. No SBET trajectory required.
- **Thermal PV Solar Inspection:** thermal GeoTIFF or radiometric image to DXF, GeoJSON, CSV, and QA HTML.
- **GPR Subsurface Utility:** `.dzt`/`.dt1`/`.rd3`/B-scan to 3D profile DXF, schedule CSV, and QA HTML.
- **Sonar and Bathymetry:** `.csv`/`.xyz`/`.tif`/`.laz` soundings to cleaned 3D contour DXF, XYZ, and QA HTML.
- **Forestry and Canopy Tree Inventory:** forestry `.las`/`.laz` stand to 3D DXF (`TREE_CROWN`, `TREE_TRUNK`, `DEAD_SNAG`), GeoPackage, CSV, segmented LAS 1.4, and QA flags.

## Backends Supported

1. **Hosted API (`https://northidaholabs.com/api/corridor`)**
   - 3 free runs per verified work email (6-digit one-time code, no password) for files up to 500 MiB, or higher quotas via a provisioned `nilc_...` partner API key.
2. **Offline Local Container (`http://127.0.0.1:8787/api/corridor`)**
   - Zero outbound network calls. Run the licensed OCI image locally:
     ```bash
     docker run --rm --gpus all -p 127.0.0.1:8787:8787 \
       -v /path/to/models:/models:ro \
       --entrypoint python nil-corridor:gpu \
       -m corridor.server --host 0.0.0.0 --port 8787
     ```

## Build and Install Locally

```bash
python3 qgis/package.py --out /tmp/nil_corridor_dxf.zip
```

In QGIS: **Plugins → Manage and Install Plugins → Install from ZIP** → select `/tmp/nil_corridor_dxf.zip`.

Then:
1. Open **Plugins → North Idaho Labs → Settings / Sign In...**
2. Choose **Hosted API** (click *Email 6-digit code* → *Verify*, or paste a `nilc_...` API key) or **Local Docker Container**.
3. Open **Processing Toolbox → North Idaho Labs**, or use the Plugins menu actions for Corridor, Thermal PV, GPR, Sonar, and Forestry/Canopy.

## Publishing to `plugins.qgis.org`

- License is **GPLv2+** (required by the official QGIS Plugin Repository).
- `metadata.txt` explicitly discloses the external hosted service and offline container alternative.
- Zero external Python dependencies (uses vendored stdlib `corridor_client.py`).
- Before uploading `nil_corridor_dxf.zip` to `https://plugins.qgis.org/plugins/add/`, confirm `tracker` and `repository` URLs in `nil_corridor_dxf/metadata.txt` point to the public repo you want users to open issues on.
