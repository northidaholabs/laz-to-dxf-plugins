# WebODM Plugin: Corridor 3D DXF, Thermal PV, Forestry, GPR, and Sonar

WebODM plugin (`corridor_dxf` `v0.3.0`) that runs North Idaho Labs extraction on completed WebODM tasks and uploaded surveys:

- `georeferenced_model.laz` to layered **3D road planimetric DXF** (`PAVEMENT_EDGE`, `MARKING`, `POLE`, `SIGN`, `SIGN_POLE` + dashed `SUGGEST_*` gap-fill layers), ASPRS LAS 1.4 classified LAZ from `prod-v6.2-multiclass`, and a standalone **3D WebGL QA Viewer**.
- The same LAZ to **Forestry and Canopy Tree Inventory** (DXF, GeoPackage, CSV, segmented LAS 1.4).
- `odm_orthophoto.tif` to solar PV thermal inspection (DXF, GeoJSON, CSV, QA viewer).
- Uploaded GPR radargrams (`.dzt`, `.dt1`, `.rd3`, B-scan images) and sonar surveys (`.csv`, `.xyz`, `.tif`, `.laz`) when those files are not WebODM task assets.

## Build and Install

```bash
python3 webodm/package.py --out /tmp/corridor_dxf.zip
```

In WebODM:
1. Open **Administration → Plugins → Load Plugin** and upload `/tmp/corridor_dxf.zip` (no Node/Webpack rebuild required).
2. Click **North Idaho Labs DXF** in the left navigation bar.
3. Choose either:
   - **Hosted API (`https://northidaholabs.com/api/corridor`)**: sign in with a 6-digit email code (3 free runs) or paste a provisioned `nilc_...` partner API key, or
   - **Local Docker Sidecar (`http://corridor-server:8787/api/corridor`)**: run `nil-corridor` alongside WebODM on the same Docker network so scans never leave your infrastructure:
     ```bash
     docker run --rm --gpus all -p 127.0.0.1:8787:8787 \
       -e CORRIDOR_SERVER_TOKEN=<secret> \
       -v /path/to/models:/models:ro \
       --entrypoint python nil-corridor:gpu \
       -m corridor.server --host 0.0.0.0 --port 8787
     ```
4. Click **Extract 3D DXF**, **Forestry Inventory**, or **Inspect Thermal PV** next to any completed task, then download the matching artifacts. Use the GPR and Sonar upload panel for radargrams and bathymetry surveys.

## License

The WebODM plugin wrapper is licensed under **GNU AGPL-3.0-or-later** to match WebODM. Processing runs over HTTP against either the hosted North Idaho Labs API or an isolated local container.
