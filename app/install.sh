#!/usr/bin/env bash
# Install the KB7 app (settings window + background service) for the current user.
#
#   ./install.sh                 use the driver from this checkout (../kb7)
#   ./install.sh --driver PATH   use the driver checkout at PATH (the folder that contains kb7/)
#   ./install.sh --no-service    do not start the background service
#
# Installs into ~/.local; asks for sudo only for missing packages and the udev rule.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/.local/share/kb7-app"
BIN_DIR="$HOME/.local/bin"
UNIT_DIR="$HOME/.config/systemd/user"
DESKTOP="$HOME/.local/share/applications/kb7-app.desktop"
AUTOSTART="$HOME/.config/autostart/kb7d.desktop"
UDEV_RULE=/etc/udev/rules.d/70-kb7.rules
PY="${KB7_PYTHON:-/usr/bin/python3}"
DRIVER=""
START_SERVICE=1

while [ $# -gt 0 ]; do
  case "$1" in
    --driver) DRIVER="$(cd "$2" && pwd)"; shift 2 ;;
    --no-service) START_SERVICE=0; shift ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "unknown option: $1"; exit 1 ;;
  esac
done

say() { printf '\033[1m==> %s\033[0m\n' "$*"; }

# ---- packages -------------------------------------------------------------------
say "Checking packages"
need=()
"$PY" -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null \
  || need+=(python3-gi gir1.2-gtk-3.0)
"$PY" -c 'import PIL' 2>/dev/null || need+=(python3-pil)
if [ ${#need[@]} -gt 0 ]; then
  [ -n "${KB7_PYTHON:-}" ] && { echo "Missing for $PY: ${need[*]}"; exit 1; }
  echo "Missing: ${need[*]}  (python3-pil is only needed for background pictures)"
  if command -v apt-get >/dev/null; then
    sudo apt-get install -y "${need[@]}"
  else
    echo "Install those with your package manager, then run this again."; exit 1
  fi
fi

# ---- driver ---------------------------------------------------------------------
if [ -z "$DRIVER" ] && [ -f "$HERE/../kb7/__init__.py" ]; then
  DRIVER="$(cd "$HERE/.." && pwd)"        # app/ inside a kb7-linux checkout
elif [ -z "$DRIVER" ] && [ -f "$HOME/kb7-linux/kb7/__init__.py" ]; then
  DRIVER="$HOME/kb7-linux"
fi
mkdir -p "$APP_DIR"
if [ -n "$DRIVER" ] && [ ! -d "$DRIVER/.git" ]; then
  # a release download, not a git clone: keep our own copy so the folder can be deleted
  [ -f "$DRIVER/kb7/__init__.py" ] || { echo "no kb7 driver in $DRIVER"; exit 1; }
  say "Installing the driver from $DRIVER"
  rm -rf "$APP_DIR/driver"
  mkdir -p "$APP_DIR/driver"
  cp -r "$DRIVER/kb7" "$APP_DIR/driver/"
  DRIVER="$APP_DIR/driver"
elif [ -n "$DRIVER" ]; then
  [ -f "$DRIVER/kb7/__init__.py" ] || { echo "no kb7 driver in $DRIVER"; exit 1; }
  say "Using the driver in $DRIVER (a git pull there updates the driver)"
  rm -rf "$APP_DIR/driver"
elif [ -d "$HERE/driver/kb7" ]; then
  say "Using the bundled driver copy"
  rm -rf "$APP_DIR/driver"
  mkdir -p "$APP_DIR/driver"
  cp -r "$HERE/driver/kb7" "$APP_DIR/driver/"
  DRIVER="$APP_DIR/driver"
else
  echo "Cannot find the kb7 driver. Run this from app/ inside a kb7-linux checkout,"
  echo "or pass --driver PATH (the folder that contains kb7/)."
  exit 1
fi

# ---- app ------------------------------------------------------------------------
say "Installing the app into $APP_DIR"
rm -rf "$APP_DIR/kb7app"
cp -r "$HERE/kb7app" "$APP_DIR/"
find "$APP_DIR" -name __pycache__ -type d -prune -exec rm -rf {} +

mkdir -p "$BIN_DIR"
for pair in "kb7-app:kb7app.gui.app" "kb7d:kb7app.service" "kb7ctl:kb7.cli"; do
  name="${pair%%:*}"; mod="${pair#*:}"
  cat > "$BIN_DIR/$name" <<EOF
#!/bin/sh
PYTHONPATH="$APP_DIR:$DRIVER\${PYTHONPATH:+:\$PYTHONPATH}" exec $PY -m $mod "\$@"
EOF
  chmod +x "$BIN_DIR/$name"
done

mkdir -p "$(dirname "$DESKTOP")"
cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=KB7 Keyboard
GenericName=Keyboard settings
Comment=Settings for the Turtle Beach KB7 keyboard
Exec=$BIN_DIR/kb7-app
Icon=input-keyboard
Terminal=false
Categories=Settings;HardwareSettings;
Keywords=keyboard;turtle;beach;kb7;rgb;
EOF
update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true

# ---- udev rule ------------------------------------------------------------------
RULE='KERNEL=="hidraw*", ATTRS{idVendor}=="10f5", ATTRS{idProduct}=="5038", MODE="0660", TAG+="uaccess"'
if [ ! -f "$UDEV_RULE" ] || ! grep -qF "$RULE" "$UDEV_RULE"; then
  say "Installing the udev rule (lets you use the keyboard without root)"
  sudo mkdir -p "$(dirname "$UDEV_RULE")"
  printf '# Turtle Beach KB7: give the logged-in user access to its hidraw nodes\n%s\n' "$RULE" \
    | sudo tee "$UDEV_RULE" >/dev/null
  sudo udevadm control --reload 2>/dev/null || true
  sudo udevadm trigger --subsystem-match=hidraw 2>/dev/null || true
fi

# ---- background service ---------------------------------------------------------
say "Setting up the background service (kb7d)"
mkdir -p "$UNIT_DIR"
cat > "$UNIT_DIR/kb7d.service" <<EOF
[Unit]
Description=KB7 keyboard service (live widgets, tile commands, lighting)

[Service]
ExecStart=$BIN_DIR/kb7d
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload || echo "  (could not reach your systemd user session; the service will start at next login)"

ENV_VARS="DISPLAY XAUTHORITY WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS XDG_CURRENT_DESKTOP"
mkdir -p "$(dirname "$AUTOSTART")"
cat > "$AUTOSTART" <<EOF
[Desktop Entry]
Type=Application
Name=KB7 service
Comment=Starts the KB7 keyboard background service
Exec=sh -c "systemctl --user import-environment $ENV_VARS; systemctl --user start kb7d.service"
X-GNOME-Autostart-enabled=true
NoDisplay=true
EOF

if [ "$START_SERVICE" = 1 ]; then
  # shellcheck disable=SC2086
  systemctl --user import-environment $ENV_VARS 2>/dev/null || true
  systemctl --user restart kb7d.service || echo "  (could not start the service now; it will start at next login)"
fi

say "Done"
echo "  Open 'KB7 Keyboard' from the menu, or run: kb7-app"
echo "  Service: systemctl --user status kb7d   (starts at login; toggle on the app's Service page)"
case ":$PATH:" in *":$BIN_DIR:"*) ;; *) echo "  Note: $BIN_DIR is not on your PATH; log out and in, or use the menu entry." ;; esac
echo "  If the keyboard was already plugged in, unplug and replug it once so the udev rule applies."
