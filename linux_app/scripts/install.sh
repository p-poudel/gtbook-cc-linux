#!/usr/bin/env bash
set -euo pipefail
umask 022

if [[ "${EUID}" -ne 0 ]]; then
  echo "Please run with sudo: sudo ./scripts/install.sh"
  exit 1
fi

TARGET_USER="${SUDO_USER:-${1:-}}"
if [[ -z "${TARGET_USER}" || "${TARGET_USER}" == "root" ]]; then
  echo "Could not determine non-root target user. Run: sudo SUDO_USER=<username> ./scripts/install.sh"
  exit 1
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_HOME="$(getent passwd "${TARGET_USER}" | cut -d: -f6)"
SYS_PYTHON="/usr/bin/python3"
if [[ ! -x "${SYS_PYTHON}" ]]; then
  SYS_PYTHON="$(command -v python3)"
fi

echo "[1/7] Creating 'gtbook' hardware permission group..."
groupadd --system --force gtbook
usermod -aG gtbook "${TARGET_USER}"
if getent group dialout >/dev/null; then
  usermod -aG dialout "${TARGET_USER}"
fi
if getent group input >/dev/null; then
  usermod -aG input "${TARGET_USER}"
fi

echo "[2/7] Installing Python package (gtbook-cc)..."
"${SYS_PYTHON}" -m pip install --break-system-packages --no-build-isolation "${ROOT_DIR}" \
  || "${SYS_PYTHON}" -m pip install --no-build-isolation "${ROOT_DIR}"
PKG_LOC="$("${SYS_PYTHON}" -c "import gtbook_cc, pathlib; print(pathlib.Path(gtbook_cc.__file__).parent)" 2>/dev/null || true)"
if [[ -n "${PKG_LOC}" && -d "${PKG_LOC}" ]]; then
  chmod -R a+rX "${PKG_LOC}"
fi
if ! su -s /bin/sh "${TARGET_USER}" -c "${SYS_PYTHON} -c 'import gtbook_cc'" 2>/dev/null; then
  echo "Warning: '${TARGET_USER}' could not import gtbook_cc from ${PKG_LOC:-unknown}."
  echo "Check '${SYS_PYTHON} -c \"import sys; print(sys.path)\"' if using a non-standard Python."
fi

echo "[3/7] Installing udev hardware & hwdb extra-key rules..."
install -Dm644 "${ROOT_DIR}/packaging/99-gtbook-cc.rules" /etc/udev/rules.d/99-gtbook-cc.rules
install -Dm644 "${ROOT_DIR}/packaging/99-gtbook-keys.hwdb" /etc/udev/hwdb.d/99-gtbook-keys.hwdb
systemd-hwdb update || true
udevadm control --reload-rules
udevadm trigger || true

echo "[4/7] Configuring kernel modules (acpi_call, ec_sys, uinput)..."
install -Dm644 "${ROOT_DIR}/packaging/gtbook-cc-modules.conf" /etc/modules-load.d/gtbook-cc.conf
modprobe acpi_call || echo "Warning: acpi_call module not loaded (install acpi-call-dkms)."
modprobe ec_sys || echo "Warning: ec_sys module not loaded."
modprobe uinput || echo "Warning: uinput module not loaded."

echo "[5/7] Installing systemd units, Polkit policy, and repair helper..."
install -Dm644 "${ROOT_DIR}/packaging/gtbook-cc-ec-perms.service" /etc/systemd/system/gtbook-cc-ec-perms.service
install -Dm755 "${ROOT_DIR}/packaging/gtbook-cc-repair" /usr/local/bin/gtbook-cc-repair
install -Dm644 "${ROOT_DIR}/packaging/io.github.gtbook.ControlCenter.policy" /usr/share/polkit-1/actions/io.github.gtbook.ControlCenter.policy
systemctl daemon-reload
systemctl enable --now gtbook-cc-ec-perms.service || true

echo "[6/7] Installing desktop entries, icon, and user daemon..."
install -Dm644 "${ROOT_DIR}/packaging/io.github.gtbook.ControlCenter.desktop" /usr/share/applications/io.github.gtbook.ControlCenter.desktop
install -Dm644 "${ROOT_DIR}/packaging/io.github.gtbook.ControlCenter.svg" /usr/share/icons/hicolor/scalable/apps/io.github.gtbook.ControlCenter.svg
install -Dm644 "${ROOT_DIR}/packaging/gtbook-ccd.service" /usr/lib/systemd/user/gtbook-ccd.service
install -Dm644 "${ROOT_DIR}/packaging/io.github.gtbook.ControlCenterTray.desktop" /etc/xdg/autostart/io.github.gtbook.ControlCenterTray.desktop

echo "[7/7] Enabling user background daemon for ${TARGET_USER}..."
if command -v loginctl >/dev/null && [[ -d "/run/user/$(id -u "${TARGET_USER}")" ]]; then
  su - "${TARGET_USER}" -c "XDG_RUNTIME_DIR=/run/user/$(id -u "${TARGET_USER}") systemctl --user daemon-reload && XDG_RUNTIME_DIR=/run/user/$(id -u "${TARGET_USER}") systemctl --user enable --now gtbook-ccd.service" || true
fi

echo ""
echo "Installation complete!"
echo "IMPORTANT: Log out and log back in once so group membership ('gtbook') takes effect."
echo "Then verify permissions with: gtbook-cc doctor"
