#!/usr/bin/env bash
set -Eeuo pipefail

APP_ID="org.leoworld.ControlCenter"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"

rm -f -- \
    "$DATA_HOME/applications/${APP_ID}.desktop" \
    "$DATA_HOME/icons/hicolor/scalable/apps/${APP_ID}.svg" \
    "$DATA_HOME/metainfo/${APP_ID}.metainfo.xml"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true
fi

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Removed user desktop integration for $APP_ID from $DATA_HOME"
