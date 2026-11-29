#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Please run with sudo: sudo ./scripts/uninstall.sh"
  exit 1
fi

TARGET_USER="${SUDO_USER:-${1:-}}"

echo "[1/5] Stopping user daemon and tray..."
if [[ -n "${TARGET_USER}" && "${TARGET_USER}" != "root" ]]; then
  UID_NUM="$(id -u "${TARGET_USER}")"
  if [[ -d "/run/user/${UID_NUM}" ]]; then
    su - "${TARGET_USER}" -c "XDG_RUNTIME_DIR=/run/user/${UID_NUM} systemctl --user disable --now gtbook-ccd.service" || true
  fi
fi
pkill -f gtbook-cc-tray || true
pkill -f gtbook-ccd || true

echo "[2/5] Disabling system services and kernel module configs..."
systemctl disable --now gtbook-cc-ec-perms.service || true
rm -f /etc/systemd/system/gtbook-cc-ec-perms.service
rm -f /usr/lib/systemd/user/gtbook-ccd.service
rm -f /etc/modules-load.d/gtbook-cc.conf
rm -f /etc/udev/rules.d/99-gtbook-cc.rules
rm -f /etc/udev/hwdb.d/99-gtbook-keys.hwdb
rm -f /etc/udev/hwdb.d/99-gtbook-keys-custom.hwdb
rm -f /usr/local/bin/gtbook-cc-repair
rm -f /usr/share/polkit-1/actions/io.github.gtbook.ControlCenter.policy
rm -f /usr/share/applications/io.github.gtbook.ControlCenter.desktop
rm -f /etc/xdg/autostart/io.github.gtbook.ControlCenterTray.desktop
rm -f /usr/share/icons/hicolor/scalable/apps/io.github.gtbook.ControlCenter.svg
systemctl daemon-reload
systemd-hwdb update || true
udevadm control --reload-rules || true

echo "[3/5] Uninstalling Python package..."
python3 -m pip uninstall -y gtbook-cc --break-system-packages 2>/dev/null \
  || python3 -m pip uninstall -y gtbook-cc 2>/dev/null || true

echo "[4/5] Removing 'gtbook' system group..."
if getent group gtbook >/dev/null; then
  groupdel gtbook || true
fi

echo "[5/5] Uninstallation complete."
echo "Note: User configs & encrypted logs in ~/.config/gtbook-cc and ~/.local/share/gtbook-cc were preserved."
echo "Delete them manually if you want a complete purge."
