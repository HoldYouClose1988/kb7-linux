#!/usr/bin/env bash
# Remove the KB7 app. Keeps your settings (~/.config/kb7) and the udev rule unless you say so.
set -uo pipefail

systemctl --user stop kb7d.service 2>/dev/null
systemctl --user disable kb7d.service 2>/dev/null
rm -f "$HOME/.config/systemd/user/kb7d.service" "$HOME/.config/autostart/kb7d.desktop"
systemctl --user daemon-reload 2>/dev/null
rm -f "$HOME/.local/bin/kb7-app" "$HOME/.local/bin/kb7d" "$HOME/.local/bin/kb7ctl"
rm -f "$HOME/.local/share/applications/kb7-app.desktop"
rm -rf "$HOME/.local/share/kb7-app"
echo "App removed."

read -r -p "Also delete your KB7 app settings (~/.config/kb7)? [y/N] " a
[ "${a,,}" = y ] && rm -rf "$HOME/.config/kb7" && echo "Settings deleted."

if [ -f /etc/udev/rules.d/70-kb7.rules ]; then
  read -r -p "Also remove the udev rule (needs sudo; the kb7-linux driver uses it too)? [y/N] " a
  if [ "${a,,}" = y ]; then
    sudo rm -f /etc/udev/rules.d/70-kb7.rules && sudo udevadm control --reload && echo "udev rule removed."
  fi
fi
