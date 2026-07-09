#!/usr/bin/env bash
# Build the Linux binary on Ubuntu
# Usage: ./build.sh

set -euo pipefail

echo "=== Installing dependencies ==="
pip install --no-cache-dir -r requirements.txt pyinstaller

echo "=== Building binary with PyInstaller ==="
pyinstaller --clean histoview.spec

echo "=== Done ==="
echo "Binary: dist/histoview/histoview"
echo "To run: ./dist/histoview/histoview"
