#!/bin/sh
# Installs Fresh Five for the current user. Run again to update; pass --uninstall to remove it.
set -eu
cd "$(dirname "$0")"
id=io.github.waysai.FreshFive
old_id=io.github.waylonthomas_creator.FreshFive  # the name used by 3.0
data="${XDG_DATA_HOME:-$HOME/.local/share}"
config="${XDG_CONFIG_HOME:-$HOME/.config}"
app="$data/fresh-five"
bin="$HOME/.local/bin/fresh-five"

if [ "${1:-}" = --uninstall ]; then
    systemctl --user disable --now fresh-five.service 2>/dev/null || true
    rm -f "$config/systemd/user/fresh-five.service"
    systemctl --user daemon-reload
    rm -rf "$app"
    rm -f "$bin" "$data/applications/$id.desktop" "$data/icons/hicolor/"*"/apps/$id."*
    rm -f "$data/applications/$old_id.desktop" "$data/icons/hicolor/"*"/apps/$old_id."*
    echo "Fresh Five is removed. Settings and history are still in $config/fresh-five and ${XDG_STATE_HOME:-$HOME/.local/state}/fresh-five."
    exit 0
fi

/usr/bin/python3 -c 'import cairo, gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw
assert Adw.MINOR_VERSION >= 6' 2>/dev/null || { cat >&2 <<'EOF'
Fresh Five needs GTK 4, libadwaita 1.6 or newer, PyGObject and pycairo. To install them:
  Arch, CachyOS    sudo pacman -S gtk4 libadwaita python-gobject python-cairo
  Fedora           sudo dnf install gtk4 libadwaita python3-gobject python3-cairo
  Debian, Ubuntu   sudo apt install gir1.2-gtk-4.0 gir1.2-adw-1 python3-gi python3-gi-cairo python3-cairo
EOF
exit 1; }

first=no; [ -d "$app" ] || first=yes
install -d "$app/freshfive" "$HOME/.local/bin" "$config/systemd/user" "$data/applications"
install -m 644 freshfive/*.py "$app/freshfive/"
install -m 755 fresh-five "$app/fresh-five"
ln -sfn "$app/fresh-five" "$bin"
rm -f "$data/icons/hicolor/scalable/apps/$id.svg"  # an earlier icon
for size in icons/*; do
    install -Dm644 "$size/$id.png" "$data/icons/hicolor/${size#icons/}/apps/$id.png"
done
rm -f "$data/applications/$old_id.desktop" "$data/icons/hicolor/"*"/apps/$old_id."*
sed "s|^Exec=.*|Exec=\"$bin\"|" "$id.desktop" > "$data/applications/$id.desktop"
install -m 644 fresh-five.service "$config/systemd/user/"
systemctl --user daemon-reload
if [ $first = yes ]; then  # on by default, and never turned back on by an update
    systemctl --user -q enable fresh-five.service
fi
gapplication action "$old_id" quit 2>/dev/null || true
gapplication action "$id" quit 2>/dev/null || true  # let a running copy finish, then start the new one
sleep 1
systemctl --user restart fresh-five.service
echo "Fresh Five is installed. Open it from your app menu, or run: fresh-five"
