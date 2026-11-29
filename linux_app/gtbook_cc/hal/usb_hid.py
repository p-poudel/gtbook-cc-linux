"""BYD USB HID controller (340E:8002) 64-byte packet builder & transport."""

from __future__ import annotations

import enum
import os
import time
from typing import Any

from gtbook_cc.hal.base import HardwareError, with_hw_lock
from gtbook_cc.hal.capabilities import BYD_USB_PID, BYD_USB_VID, detect_byd_hidraw
from gtbook_cc.security.permissions import clamp_u8

USB_IFACE = 1
USB_EP_OUT = 0x02
USB_EP_IN = 0x82


class UsbCommand(enum.IntEnum):
    DEVICE_INFO = 0
    KEYBOARD_LIGHT = 1
    SIDE_LIGHT = 2
    LOGO_LIGHT = 3
    FAN_CTRL = 4
    PERIPH_CTRL = 5
    KEYBOARD_LIGHT_12 = 6
    KEYBOARD_LIGHT_34 = 7


class KeyboardLightMode(enum.IntEnum):
    OFF = 0
    ALWAYS = 1
    BREATH = 2
    GRADUAL_CHANGE = 3
    RAINBOW = 4
    FLOW = 5
    WAVE = 6
    AUTO_CLOSE = 7
    OPEN = 8
    RHYTHM_DANCE = 9
    RHYTHM_NORMAL = 10


class DeviceInfoParam(enum.IntEnum):
    RESET = 0
    SAVE_KEYBOARD = 1
    VERSION = 2
    BATTERY = 3
    UPDATE = 4


class FanCtrlParam(enum.IntEnum):
    OFFICE = 0
    PERFORMANCE = 1
    GAMING = 2
    FULL_SPEED = 3
    FULL_SPEED_OFF = 4


KEYBOARD_MODE_MAP: dict[str, KeyboardLightMode] = {
    "off": KeyboardLightMode.OFF,
    "always": KeyboardLightMode.ALWAYS,
    "static": KeyboardLightMode.ALWAYS,
    "breath": KeyboardLightMode.BREATH,
    "breathing": KeyboardLightMode.BREATH,
    "gradual": KeyboardLightMode.GRADUAL_CHANGE,
    "rainbow": KeyboardLightMode.RAINBOW,
    "flow": KeyboardLightMode.FLOW,
    "wave": KeyboardLightMode.WAVE,
    "rhythm_dance": KeyboardLightMode.RHYTHM_DANCE,
    "rhythm_normal": KeyboardLightMode.RHYTHM_NORMAL,
}

FAN_PARAM_MAP: dict[str, FanCtrlParam] = {
    "quiet": FanCtrlParam.OFFICE,
    "office": FanCtrlParam.OFFICE,
    "balanced": FanCtrlParam.PERFORMANCE,
    "performance": FanCtrlParam.PERFORMANCE,
    "gaming": FanCtrlParam.GAMING,
    "full": FanCtrlParam.FULL_SPEED,
    "off": FanCtrlParam.FULL_SPEED_OFF,
}


def build_byd_packet(
    cmd: int,
    param: int,
    size: int = 0,
    r: int = 0,
    g: int = 0,
    b: int = 0,
    brightness: int = 0,
) -> bytes:
    """Build a 64-byte BYD HID output report (Report ID 0x06, checksum at byte 63)."""
    buf = bytearray(64)
    buf[0] = 0x06
    buf[1] = ((cmd & 0x0F) << 4) | (param & 0x0F)
    buf[2] = size & 0xFF
    if size > 0:
        buf[7] = clamp_u8(r, "r")
        buf[8] = clamp_u8(g, "g")
        buf[9] = clamp_u8(b, "b")
        buf[10] = clamp_u8(brightness, "brightness")
    buf[63] = sum(buf[1:63]) & 0xFF
    return bytes(buf)


def build_keyboard_packet(
    mode: str, r: int, g: int, b: int, brightness: int
) -> bytes:
    m = KEYBOARD_MODE_MAP.get(mode.lower(), KeyboardLightMode.ALWAYS)
    return build_byd_packet(
        UsbCommand.KEYBOARD_LIGHT, int(m), size=4, r=r, g=g, b=b, brightness=brightness
    )


def build_zone_packet(
    zone: int, zone_mode: int, r: int, g: int, b: int, brightness: int
) -> bytes:
    """Build 4-zone packet (Zones 1..2 use CMD 6, Zones 3..4 use CMD 7)."""
    if not 1 <= zone <= 4:
        raise ValueError(f"Zone must be 1..4, got {zone}")
    cmd = UsbCommand.KEYBOARD_LIGHT_12 if zone <= 2 else UsbCommand.KEYBOARD_LIGHT_34
    offset = 0 if zone in (1, 3) else 4
    param = offset | (zone_mode & 0x03)
    return build_byd_packet(cmd, param, size=4, r=r, g=g, b=b, brightness=brightness)


def build_fan_notify_packet(mode: str) -> bytes:
    param = FAN_PARAM_MAP.get(mode.lower())
    if param is None:
        raise ValueError(f"Unknown USB fan mode: {mode}")
    return build_byd_packet(UsbCommand.FAN_CTRL, int(param), size=0)


def build_save_keyboard_packet() -> bytes:
    return build_byd_packet(
        UsbCommand.DEVICE_INFO, int(DeviceInfoParam.SAVE_KEYBOARD), size=0
    )


def parse_rx_telemetry(packet: bytes) -> dict[str, Any]:
    """Parse 64-byte BYD HID IN report using verified RxField offsets."""
    if len(packet) < 54:
        return {}
    return {
        "cpu_fan_rpm": packet[9] * 100,
        "gpu_fan_rpm": packet[10] * 100,
        "cpu_temp": packet[11],
        "gpu_temp": packet[12],
        "system_power_state": packet[13],
        "thermal_flag": packet[23],
        "thermal_mode": packet[24],
        "adapter_current": packet[41],
        "adapter_voltage": packet[43],
        "fan_mode": packet[50],
        "color_rgb": (packet[51], packet[52], packet[53]),
    }


class BydUsbHidTransport:
    """Dual-path USB HID transport (pyusb direct endpoint + /dev/hidraw fallback)."""

    @with_hw_lock
    def send_packet(self, packet: bytes, timeout_ms: int = 2000) -> int:
        # Path 1: pyusb direct bulk/interrupt write on interface 1 EP 0x02
        try:
            import usb.core  # type: ignore
            import usb.util  # type: ignore

            dev = usb.core.find(idVendor=BYD_USB_VID, idProduct=BYD_USB_PID)
            if dev is not None:
                detached = False
                try:
                    if dev.is_kernel_driver_active(USB_IFACE):
                        dev.detach_kernel_driver(USB_IFACE)
                        detached = True
                except Exception:
                    pass
                try:
                    usb.util.claim_interface(dev, USB_IFACE)
                    written = int(dev.write(USB_EP_OUT, packet, timeout=timeout_ms))
                    time.sleep(0.015)
                    return written
                finally:
                    try:
                        usb.util.release_interface(dev, USB_IFACE)
                    except Exception:
                        pass
                    if detached:
                        try:
                            dev.attach_kernel_driver(USB_IFACE)
                        except Exception:
                            pass
        except ImportError:
            pass
        except Exception as exc:
            # Fall through to hidraw if available
            last_err = exc
        else:
            last_err = None

        # Path 2: /dev/hidraw*
        for hid_path in detect_byd_hidraw():
            if os.access(hid_path, os.W_OK):
                fd = os.open(hid_path, os.O_RDWR)
                try:
                    return os.write(fd, packet)
                finally:
                    os.close(fd)

        raise HardwareError(
            f"BYD USB HID device (340E:8002) unavailable ({last_err or 'not found'})"
        )

    @with_hw_lock
    def read_packet(self, timeout_ms: int = 1500) -> bytes | None:
        try:
            import usb.core  # type: ignore
            import usb.util  # type: ignore

            dev = usb.core.find(idVendor=BYD_USB_VID, idProduct=BYD_USB_PID)
            if dev is None:
                return None
            usb.util.claim_interface(dev, USB_IFACE)
            try:
                data = dev.read(USB_EP_IN, 64, timeout=timeout_ms)
                return bytes(data)
            finally:
                usb.util.release_interface(dev, USB_IFACE)
        except Exception:
            return None
