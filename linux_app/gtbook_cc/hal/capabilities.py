"""Hardware and Linux desktop capability probing."""

from __future__ import annotations

import glob
import os
import shutil
from pathlib import Path

from gtbook_cc.hal.base import CapabilityReport
from gtbook_cc.security.permissions import check_group_membership

ACPI_CALL_PATH = "/proc/acpi/call"
EC_SYS_IO_PATH = "/sys/kernel/debug/ec/ec0/io"
BYD_USB_VID = 0x340E
BYD_USB_PID = 0x8002


def detect_serialiouart1_tty() -> str | None:
    """Detect Infinix GT Book rear Mecha Bar UART via ACPI firmware_node UID or CH340 USB-serial."""
    for tty_path in sorted(glob.glob("/sys/class/tty/ttyS*")):
        uid_path = Path(tty_path) / "device" / "firmware_node" / "uid"
        try:
            uid = uid_path.read_text(encoding="ascii", errors="ignore").strip()
        except OSError:
            continue
        if uid.lower() == "serialiouart1":
            return "/dev/" + os.path.basename(tty_path)

    for usb_tty in sorted(glob.glob("/sys/class/tty/ttyUSB*")):
        modalias_path = Path(usb_tty) / "device" / ".." / "modalias"
        try:
            modalias = modalias_path.read_text(encoding="ascii", errors="ignore").lower()
            if "v1a86p7523" in modalias:
                return "/dev/" + os.path.basename(usb_tty)
        except OSError:
            continue

    fallback = Path("/dev/ttyS4")
    if fallback.exists():
        return str(fallback)
    return None


def detect_usb_byd() -> bool:
    for dev_dir in glob.glob("/sys/bus/usb/devices/*"):
        try:
            vid = (Path(dev_dir) / "idVendor").read_text(encoding="ascii").strip().lower()
            pid = (Path(dev_dir) / "idProduct").read_text(encoding="ascii").strip().lower()
            if vid == f"{BYD_USB_VID:04x}" and pid == f"{BYD_USB_PID:04x}":
                return True
        except OSError:
            continue
    return False


def detect_byd_hidraw() -> list[str]:
    matches: list[str] = []
    for raw in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent = Path(raw) / "device" / "uevent"
        try:
            txt = uevent.read_text(encoding="ascii", errors="ignore").upper()
            if "340E" in txt and "8002" in txt:
                matches.append("/dev/" + os.path.basename(raw))
        except OSError:
            continue
    return matches


def _read_dmi(field: str) -> str:
    p = Path(f"/sys/devices/virtual/dmi/id/{field}")
    try:
        return p.read_text(encoding="utf-8", errors="ignore").strip() or "Unknown"
    except OSError:
        return "Unknown"


def detect_display_backend() -> str:
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if "kde" in desktop and shutil.which("kscreen-doctor"):
        return "kscreen-doctor"
    if "gnome" in desktop and shutil.which("gdbus"):
        return "mutter-dbus"
    if session_type == "wayland" and shutil.which("wlr-randr"):
        return "wlr-randr"
    if shutil.which("xrandr") and os.environ.get("DISPLAY"):
        return "xrandr"
    return "none"


def probe_capabilities() -> CapabilityReport:
    acpi_present = os.path.exists(ACPI_CALL_PATH)
    acpi_writable = acpi_present and os.access(ACPI_CALL_PATH, os.R_OK | os.W_OK)
    ec_present = os.path.exists(EC_SYS_IO_PATH)
    ec_readable = ec_present and os.access(EC_SYS_IO_PATH, os.R_OK)
    usb_present = detect_usb_byd()
    hidraw = detect_byd_hidraw()
    uart = detect_serialiouart1_tty()
    uart_writable = bool(uart and os.path.exists(uart) and os.access(uart, os.R_OK | os.W_OK))
    grp_status = check_group_membership()

    return CapabilityReport(
        acpi_call_present=acpi_present,
        acpi_call_writable=acpi_writable,
        ec_sys_present=ec_present,
        ec_sys_readable=ec_readable,
        usb_byd_present=usb_present,
        hidraw_devices=hidraw,
        serial_uart_path=uart,
        serial_uart_writable=uart_writable,
        power_profiles_daemon=shutil.which("powerprofilesctl") is not None,
        supergfxctl=shutil.which("supergfxctl") is not None,
        brightnessctl=shutil.which("brightnessctl") is not None,
        nvidia_smi=shutil.which("nvidia-smi") is not None,
        display_backend=detect_display_backend(),
        dmi_product_name=_read_dmi("product_name"),
        dmi_board_name=_read_dmi("board_name"),
        group_ok=grp_status.user_in_group or grp_status.is_root,
        simulated_mode=not (acpi_writable or ec_readable or usb_present or bool(hidraw)),
    )
