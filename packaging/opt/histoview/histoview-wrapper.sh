#!/bin/bash
# HistoView - Native desktop app launcher

DIR="$(dirname "$(readlink -f "$0")")"
exec "$DIR/histoview"
