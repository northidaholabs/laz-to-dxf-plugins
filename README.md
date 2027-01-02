# North Idaho Labs: Spatial AI to 3D DXF Plugins (QGIS, WebODM, CloudCompare)

Open-source desktop and web plugins for North Idaho Labs deterministic spatial AI pipelines:

- **LAZ to 3D DXF Road Planimetrics + ASPRS LAS 1.4 Classified LAZ (`prod-v6.3-multiclass`):** Automated point cloud drafting from mobile LiDAR (`>= 80 pts/m2`) or low-altitude UAV (`15-80 pts/m2`) `.las`/`.laz` road corridors into layered 3D DXF (`PAVEMENT_EDGE`, `MARKING`, `POLE`, `SIGN`, `SIGN_POLE`, optional curbs, plus dashed `SUGGEST_*` gap-fill layers), ASPRS LAS 1.4 classified `.laz` (road, markings, sidewalk, crosswalk, median, poles, signs, buildings, vegetation), and clickable low-confidence QA flags. No SBET trajectory required.
- **Thermal PV Solar Panel Inspection to DXF and GeoJSON (`v0.2.0+`):** Automated solar panel inspection and hotspot detection (`PV_HOTSPOT_HIGH`, `PV_HOTSPOT_WARN`, `PV_COLD_ANOMALY`, `PV_PANEL`) from radiometric DJI Mavic 3T / FLIR thermal imagery or georeferenced GeoTIFF thermal orthophotos.
- **GPR Subsurface Utility to 3D DXF (`v0.3.0+`):** Automated hyperbola utility and void extraction from `.dzt`, `.dt1`, `.rd3`, or B-scan radargrams into 3D AC1015 profile DXF, schedule CSV, and QA HTML.
- **Sonar and Bathymetry to 3D DXF (`v0.4.0+`):** Single-beam and multibeam sounding cleaning from `.csv`/`.xyz`/`.tif`/`.laz` into layered 3D DXF contours, shoal-biased spot soundings, and dredge cut/fill volumes.
- **Forestry and Canopy Tree Inventory (`v0.6.0+`):** Individual tree crown and dead-snag extraction from forestry `.las`/`.laz` stands into 3D DXF (`TREE_CROWN`, `TREE_TRUNK`, `DEAD_SNAG`), GeoPackage, CSV, segmented LAS 1.4, and QA flags.

- **Web tools and live samples:** https://northidaholabs.com/tools.html
- **Pricing, credits ($79/$199) and Local Workstation License ($1,499):** https://northidaholabs.com/buyers.html
- **CLI / MCP and Windows Drop-Folder (`nilabs`):** https://github.com/northidaholabs/nilabs
- **Releases (installable ZIPs):** https://github.com/northidaholabs/laz-to-dxf-plugins/releases

## Included Plugins

| Platform | Directory | Tools Included | License | Install |
|---|---|---|---|---|
| **QGIS** (3.28+) | [`qgis/`](qgis/README.md) | LAZ (+ ASPRS LAS 1.4), Thermal PV, GPR, Sonar, Forestry/Canopy | GPL-2.0-or-later | *Plugins → Manage and Install Plugins → Install from ZIP* (`nil_corridor_dxf.zip`) |
| **WebODM** (2.0+) | [`webodm/`](webodm/README.md) | LAZ to 3D DXF + Thermal PV + Forestry/Canopy, plus GPR and Sonar uploads | AGPL-3.0-or-later | *Admin → Plugins → Upload* (`corridor_dxf.zip`, no Webpack rebuild) |
| **CloudCompare** (`CloudCompare-PythonRuntime`) | [`cloudcompare/`](cloudcompare/README.md) | LAZ to 3D DXF (+ ASPRS LAS 1.4), Forestry/Canopy, GPR, Sonar | GPL-2.0-or-later | `pip install` from `nil_corridor_dxf_cc.zip` or run `run_in_cloudcompare.py` in Python Script Runner |

## Execution Modes

Every plugin supports two execution modes using the same zero-dependency Python stdlib client:

1. **Hosted API (`https://northidaholabs.com/api/corridor`)**: sign in with a 6-digit email code (**3 free runs** per verified email, files up to 500 MiB; top up with **$79 / 10 runs** or **$199 / 40 runs** at [buyers.html](https://northidaholabs.com/buyers.html)) or paste a `nilc_...` API key.
2. **Local Air-Gapped Container (`http://127.0.0.1:8787/api/corridor`)**: run 100% offline on your own GPU/CPU with zero cloud egress. Self-serve **Local Workstation License ($1,499 / 365 days)** installs verified weights in one command via `nilabs install-local`.

## Building Release ZIPs from Source

```bash
python3 qgis/package.py --out dist/nil_corridor_dxf.zip
python3 webodm/package.py --out dist/corridor_dxf.zip
python3 cloudcompare/package.py --out dist/nil_corridor_dxf_cc.zip
```

## Issues and Support

File plugin bugs or feature requests in [GitHub Issues](https://github.com/northidaholabs/laz-to-dxf-plugins/issues), or email `contact@northidaholabs.com`.
