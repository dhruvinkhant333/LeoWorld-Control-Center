#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_ID="org.leoworld.ControlCenter"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"

APP_DIR="$DATA_HOME/applications"
ICON_DIR="$DATA_HOME/icons/hicolor/scalable/apps"
META_DIR="$DATA_HOME/metainfo"

DESKTOP_SRC="$ROOT_DIR/packaging/${APP_ID}.desktop"
ICON_SRC="$ROOT_DIR/src/leoworld_control_center/assets/${APP_ID}.svg"
META_SRC="$ROOT_DIR/packaging/${APP_ID}.metainfo.xml"

DESKTOP_DEST="$APP_DIR/${APP_ID}.desktop"
ICON_DEST="$ICON_DIR/${APP_ID}.svg"
META_DEST="$META_DIR/${APP_ID}.metainfo.xml"

EXEC_BIN="$ROOT_DIR/.venv/bin/leoworld-cc"
if [[ ! -x "$EXEC_BIN" ]]; then
    EXEC_BIN="leoworld-cc"
fi

FORCE=0
if [[ "${1:-}" == "--force" ]]; then
    FORCE=1
fi

check_target() {
    local target="$1"
    # Treat symlinks (including dangling symlinks where -e is false) as existing targets.
    if [[ ( -e "$target" || -L "$target" ) && "$FORCE" -ne 1 ]]; then
        echo "Refusing to overwrite existing file without --force: $target" >&2
        exit 1
    fi
}

remove_if_symlink() {
    local target="$1"
    if [[ -L "$target" ]]; then
        rm -f -- "$target"
    fi
}

format_desktop_exec() {
    local bin_path="$1"
    # Desktop Entry Spec: unescaping applies once on the string value, then Exec quoting handles spaces/reserved chars.
    local escaped="${bin_path//\\/\\\\}"
    if [[ "$escaped" == *[[:space:]\"\$\`\\]* ]]; then
        escaped="${escaped//\\/\\\\}"
        escaped="${escaped//\"/\\\"}"
        escaped="${escaped//\$/\\\$}"
        escaped="${escaped//\`/\\\`}"
        printf '"%s"' "$escaped"
    else
        printf '%s' "$escaped"
    fi
}

check_target "$DESKTOP_DEST"
check_target "$ICON_DEST"
check_target "$META_DEST"

remove_if_symlink "$DESKTOP_DEST"
remove_if_symlink "$ICON_DEST"
remove_if_symlink "$META_DEST"

mkdir -p "$APP_DIR" "$ICON_DIR" "$META_DIR"

EXEC_VALUE="$(format_desktop_exec "$EXEC_BIN")"
TMP_DESKTOP="$(mktemp "$APP_DIR/.${APP_ID}.desktop.XXXXXX")"
trap 'rm -f -- "$TMP_DESKTOP"' EXIT

replaced=0
while IFS= read -r line || [[ -n "$line" ]]; do
    if [[ "$replaced" -eq 0 && "$line" == Exec=* ]]; then
        printf 'Exec=%s\n' "$EXEC_VALUE" >> "$TMP_DESKTOP"
        replaced=1
    else
        printf '%s\n' "$line" >> "$TMP_DESKTOP"
    fi
done < "$DESKTOP_SRC"

chmod 0644 "$TMP_DESKTOP"
mv -f -- "$TMP_DESKTOP" "$DESKTOP_DEST"
trap - EXIT

cp -f -- "$ICON_SRC" "$ICON_DEST"
chmod 0644 "$ICON_DEST"

cp -f -- "$META_SRC" "$META_DEST"
chmod 0644 "$META_DEST"

if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$DESKTOP_DEST"
fi

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
fi

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Installed user desktop integration for $APP_ID under $DATA_HOME"
