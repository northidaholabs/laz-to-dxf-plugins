# North Idaho Labs — LAZ & Thermal PV to DXF Plugins

Open-source desktop and web plugins for North Idaho Labs' spatial AI pipelines:

- **LAZ to 3D DXF Linework Extraction & Road Planimetrics:** Automated point cloud drafting from mobile LiDAR (`>= 80 pts/m²`) or low-altitude UAV (`15–80 pts/m²`) `.las`/`.laz` road corridors into layered 3D DXF breaklines, edge of pavement, curb extraction, lane markings, poles, and signs (`PAVEMENT_EDGE`, `MARKING`, `POLE`, `SIGN`, `SIGN_POLE`, optional curbs, plus dashed `SUGGEST_*` gap-fill layers) and clickable low-confidence QA flags. No SBET trajectory required.
- **Thermal PV Solar Panel Inspection & Hotspot Detection to DXF & GeoJSON (v0.2.0+):** Automated solar panel inspection and hotspot detection (`PV_HOTSPOT_HIGH`, `PV_HOTSPOT_WARN`, `PV_COLD_ANOMALY`, `PV_PANEL`) from radiometric DJI Mavic 3T / FLIR thermal imagery or georeferenced GeoTIFF thermal orthophotos (e.g. WebODM `odm_orthophoto.tif`), outputting OBB CAD DXF, severity-styled WGS84 GeoJSON, CSV, and an interactive QA report.

- **Product & live samples:** https://northidaholabs.com/laz-to-dxf.html · https://northidaholabs.com/thermal-pv-to-dxf.html
- **Releases (installable ZIPs):** https://github.com/northidaholabs/laz-to-dxf-plugins/releases

## Included Plugins

| Platform | Directory | Tools Included | License | Install |
|---|---|---|---|---|
| **QGIS** (3.28+) | [`qgis/`](qgis/README.md) | LAZ to 3D DXF + Thermal PV Solar Inspection | GPL-2.0-or-later | *Plugins → Manage and Install Plugins → Install from ZIP* (`nil_corridor_dxf.zip`) |
| **WebODM** (2.0+) | [`webodm/`](webodm/README.md) | LAZ to 3D DXF + Thermal PV Solar Inspection | AGPL-3.0-or-later | *Admin → Plugins → Upload* (`corridor_dxf.zip`, no Webpack rebuild) |
| **CloudCompare** (`CloudCompare-PythonRuntime`) | [`cloudcompare/`](cloudcompare/README.md) | LAZ to 3D DXF | GPL-2.0-or-later | `pip install` from `nil_corridor_dxf_cc.zip` or run `run_in_cloudcompare.py` in Python Script Runner |

## Execution Modes

Every plugin supports two execution modes using the same zero-dependency Python stdlib client:

1. **Hosted API (`https://northidaholabs.com/api/corridor`)** — sign in with a 6-digit email code (**3 free runs** per verified email, files up to 500 MiB) or a provisioned `nilc_...` partner API key. Point clouds are purged after processing.
2. **Local Docker / Podman Container (`http://127.0.0.1:8787/api/corridor`)** — run the engine locally on your own GPU so point clouds never leave your network.

## Building Release ZIPs from Source

```bash
python3 qgis/package.py --out dist/nil_corridor_dxf.zip
python3 webodm/package.py --out dist/corridor_dxf.zip
python3 cloudcompare/package.py --out dist/nil_corridor_dxf_cc.zip
```

## Issues & Support

File plugin bugs or feature requests in [GitHub Issues](https://github.com/northidaholabs/laz-to-dxf-plugins/issues), or email `contact@northidaholabs.com`.
