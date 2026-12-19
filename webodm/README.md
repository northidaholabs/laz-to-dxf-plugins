# WebODM Plugin — Corridor 3D DXF Road Planimetrics

WebODM plugin (`corridor_dxf`) that turns completed WebODM `georeferenced_model.laz` drone corridor point clouds (15–80+ pts/m², no SBET trajectory required) into layered **3D road planimetric DXF** files (`PAVEMENT_EDGE`, `MARKING`, `POLE`, `SIGN`, `SIGN_POLE` + dashed `SUGGEST_*` gap-fill layers) and a standalone **3D WebGL QA Viewer**.

## Build & Install

```bash
python3 corridor/plugins/webodm/package.py --out /tmp/corridor_dxf.zip
```

In WebODM:
1. Open **Administration → Plugins → Load Plugin** and upload `/tmp/corridor_dxf.zip` (no Node/Webpack rebuild required).
2. Click **Corridor 3D DXF** in the left navigation bar.
3. Choose either:
   - **Hosted API (`https://northidaholabs.com/api/corridor`)** — sign in with a 6-digit email code (3 free runs) or paste a provisioned `nilc_...` partner API key, or
   - **Local Docker Sidecar (`http://corridor-server:8787/api/corridor`)** — run `nil-corridor` alongside WebODM on the same Docker network so scans never leave your infrastructure:
     ```bash
     docker run --rm --gpus all -p 127.0.0.1:8787:8787 \
       -e CORRIDOR_SERVER_TOKEN=<secret> \
       -v /path/to/models:/models:ro \
       --entrypoint python nil-corridor:gpu \
       -m corridor.server --host 0.0.0.0 --port 8787
     ```
4. Click **Extract 3D DXF** next to any completed task with a point cloud, then download the **DXF**, full **ZIP**, or open the **3D QA Viewer** directly in the browser.

## License

The WebODM plugin wrapper is licensed under **GNU AGPL-3.0-or-later** to match WebODM. Processing runs over HTTP against either the hosted North Idaho Labs API or an isolated local container.
