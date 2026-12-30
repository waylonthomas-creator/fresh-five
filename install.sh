#!/bin/sh
# Installs AI Resets for the current user. Run again to update; pass --uninstall to remove it.
set -eu
cd "$(dirname "$0")"
id=local.ai_resets
data="${XDG_DATA_HOME:-$HOME/.local/share}"
config="${XDG_CONFIG_HOME:-$HOME/.config}"
app="$data/ai-resets"
bin="$HOME/.local/bin/ai-resets"

if [ "${1:-}" = --uninstall ]; then
    systemctl --user disable --now ai-resets.service 2>/dev/null || true
    rm -f "$config/systemd/user/ai-resets.service"
    systemctl --user daemon-reload
    rm -rf "$app"
    rm -f "$bin" "$data/applications/$id.desktop" "$data/icons/hicolor/scalable/apps/$id.svg"
    echo "AI Resets is removed. Settings and history are still in $config/ai-resets and ${XDG_STATE_HOME:-$HOME/.local/state}/ai-resets."
    exit 0
fi

/usr/bin/python3 -c 'import cairo, gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw
assert Adw.MINOR_VERSION >= 6' 2>/dev/null || { cat >&2 <<'EOF'
AI Resets needs GTK 4, libadwaita 1.6 or newer, PyGObject and pycairo. To install them:
  Arch, CachyOS    sudo pacman -S gtk4 libadwaita python-gobject python-cairo
  Fedora           sudo dnf install gtk4 libadwaita python3-gobject python3-cairo
  Debian, Ubuntu   sudo apt install gir1.2-gtk-4.0 gir1.2-adw-1 python3-gi python3-gi-cairo python3-cairo
EOF
exit 1; }

first=no; [ -d "$app" ] || first=yes
install -d "$app/airesets" "$HOME/.local/bin" "$config/systemd/user" "$data/applications" "$data/icons/hicolor/scalable/apps"
install -m 644 airesets/*.py "$app/airesets/"
install -m 755 ai-resets "$app/ai-resets"
ln -sfn "$app/ai-resets" "$bin"
install -m 644 "$id.svg" "$data/icons/hicolor/scalable/apps/$id.svg"
sed "s|^Exec=.*|Exec=\"$bin\"|" "$id.desktop" > "$data/applications/$id.desktop"
install -m 644 ai-resets.service "$config/systemd/user/"
systemctl --user daemon-reload
old="$config/autostart/$id.desktop"  # how version 2.0 started at login
if [ $first = yes ] || [ -f "$old" ]; then  # on by default, and never turned back on by an update
    systemctl --user -q enable ai-resets.service
    rm -f "$old"
fi
gapplication action "$id" quit 2>/dev/null || true  # let a running copy finish, then start the new one
sleep 1
systemctl --user restart ai-resets.service
echo "AI Resets is installed. Open it from your app menu, or run: ai-resets"
