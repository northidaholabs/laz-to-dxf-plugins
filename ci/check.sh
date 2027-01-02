#!/usr/bin/env bash
# Local-first CI gate for northidaholabs/laz-to-dxf-plugins (1-man shop).
# Runs ruff, Bandit (plugins.qgis.org gate), offline pytest, and 3 ZIP smoke builds.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

export TMPDIR="${TMPDIR:-/home/jim/tmp-pytest}"
mkdir -p "$TMPDIR"

echo "=== ruff check ==="
ruff check qgis/ webodm/ cloudcompare/ tests/

echo "=== bandit (QGIS plugin gate) ==="
if command -v bandit >/dev/null 2>&1; then
  bandit -r qgis/nil_corridor_dxf -l
elif command -v uvx >/dev/null 2>&1; then
  uvx bandit -r qgis/nil_corridor_dxf -l
else
  echo "ERROR: neither bandit nor uvx is installed" >&2
  exit 1
fi

echo "=== pytest ==="
nice -n 15 python3 -m pytest -v

echo "=== smoke-build 3 plugin ZIPs ==="
tmp_dist="$(mktemp -d "${TMPDIR}/laz-plugins-smoke-XXXXXX")"
trap 'rm -rf "$tmp_dist"' EXIT
python3 qgis/package.py --out "$tmp_dist/nil_corridor_dxf.zip"
python3 webodm/package.py --out "$tmp_dist/corridor_dxf.zip"
python3 cloudcompare/package.py --out "$tmp_dist/nil_corridor_dxf_cc.zip"
ls -lh "$tmp_dist"
echo "ci/check.sh: PASS"
