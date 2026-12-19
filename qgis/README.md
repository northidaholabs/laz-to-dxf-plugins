# QGIS Plugin — North Idaho Labs LAZ to 3D DXF Road Planimetrics

QGIS Processing plugin (`nil_corridor_dxf`) that turns a mobile LiDAR (≥ 80 ground pts/m²) or low-altitude UAV (15–80 pts/m²) `.las`/`.laz` point cloud into layered **3D road planimetric DXF** features (`PAVEMENT_EDGE`, `MARKING`, `POLE`, `SIGN`, `SIGN_POLE`, plus dashed `SUGGEST_*` gap-fill layers) and a clickable **QA Flags** GeoJSON layer, preserving exact input coordinates verbatim with **no SBET trajectory required**.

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

## Build & Install Locally

```bash
python3 corridor/plugins/qgis/package.py --out /tmp/nil_corridor_dxf.zip
```

In QGIS: **Plugins → Manage and Install Plugins → Install from ZIP** → select `/tmp/nil_corridor_dxf.zip`.

Then:
1. Open **Plugins → North Idaho Labs Corridor DXF → Settings / Sign In...**
2. Choose **Hosted API** (click *Email 6-digit code* → *Verify*, or paste a `nilc_...` API key) or **Local Docker Container**.
3. Open **Processing Toolbox → North Idaho Labs → Corridor LiDAR → LAZ to 3D DXF Road Planimetrics**.

## Publishing to `plugins.qgis.org`

- License is **GPLv2+** (required by the official QGIS Plugin Repository).
- `metadata.txt` explicitly discloses the external hosted service and offline container alternative.
- Zero external Python dependencies (uses vendored stdlib `corridor_client.py`).
- Before uploading `nil_corridor_dxf.zip` to `https://plugins.qgis.org/plugins/add/`, confirm `tracker` and `repository` URLs in `nil_corridor_dxf/metadata.txt` point to the public repo you want users to open issues on.
