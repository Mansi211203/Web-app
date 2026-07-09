#!/usr/bin/env bash
# Build histoview .deb package directly on Ubuntu
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Step 1: Build PyInstaller binary ==="
pip install --quiet --no-cache-dir -r requirements.txt pyinstaller
pyinstaller --clean histoview.spec

echo ""
echo "=== Step 2: Assemble .deb package ==="

PKG_ROOT="dist/deb-build"
rm -rf "$PKG_ROOT"

# Copy packaging skeleton
cp -r packaging/* "$PKG_ROOT"

# Copy the binary
mkdir -p "$PKG_ROOT/opt/histoview"
cp dist/histoview/histoview "$PKG_ROOT/opt/histoview/histoview"

# Fix permissions
chmod 755 "$PKG_ROOT/DEBIAN/postinst" "$PKG_ROOT/DEBIAN/prerm"
chmod 755 "$PKG_ROOT/opt/histoview/histoview-wrapper.sh"

# Build the .deb
mkdir -p dist
dpkg-deb --build "$PKG_ROOT" "dist/histoview_1.0.0_amd64.deb"

rm -rf "$PKG_ROOT"

echo ""
echo "=== Done ==="
echo "Package: dist/histoview_1.0.0_amd64.deb"
echo ""
echo "Install on Ubuntu:"
echo "  sudo dpkg -i dist/histoview_1.0.0_amd64.deb"
echo "  sudo apt-get install -f   # (fixes any missing deps)"
echo ""
echo "Launch from application menu (HistoView)"
echo "Or run: /opt/histoview/histoview-wrapper.sh"
