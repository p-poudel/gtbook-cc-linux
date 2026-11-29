"""ACPI WMBA (AMW0 / BYDL) hardware driver for Infinix GT Book (GL613 / BYD N16)."""

from __future__ import annotations

import os
import re
import struct
import time
from dataclasses import dataclass
from typing import Any

from gtbook_cc.hal.base import HardwareError, MuxPowerDriver, ThermalDriver, with_hw_lock
from gtbook_cc.hal.capabilities import ACPI_CALL_PATH
from gtbook_cc.security.permissions import (
    clamp_u8,
    validate_ec_read_address,
    validate_ec_write_address,
)

WMBA_MAGIC = 0x4C445942  # "BYDL" little-endian
WMBA_PORT = 0x300
DEFAULT_WMBA_METHODS = (
    r"\_SB_.AMW0.WMBA",
    r"\_SB.AMW0.WMBA",
    r"\AMW0.WMBA",
)

# Verified EC RAM register map across GL613 / BYD N16
EC_ADDR_FAN_CPU_MAX = 0x06
EC_ADDR_FAN_GPU_MAX = 0x07
EC_ADDR_FAN_CPU_RPM = 0x08
EC_ADDR_FAN_GPU_RPM = 0x09
EC_ADDR_SYSTEM_MODE = 0x40
EC_ADDR_FAN_FULL = 0x41
EC_ADDR_FAN_CPU_PWM = 0x4C
EC_ADDR_FAN_GPU_PWM = 0x4D
EC_ADDR_USB_CHARGE = 0x4E
EC_ADDR_LIGHT_MASK = 0x5E
EC_ADDR_GPU_MUX = 0xC0

SYSTEM_MODE_TO_VAL = {"quiet": 0, "office": 0, "balanced": 1, "performance": 1, "gaming": 2}
VAL_TO_SYSTEM_MODE = {0: "quiet", 1: "balanced", 2: "gaming"}

GPU_MODE_TO_VAL = {"dgpu": 1, "hybrid": 2, "igpu": 3}
VAL_TO_GPU_MODE = {1: "dgpu", 2: "hybrid", 3: "igpu"}

# Verified BYD N16 EC safe PWM duty ceilings (writing 255 overflows the EC controller
# and causes fans to surge briefly and shut down).
EC_CPU_PWM_MIN = 35
EC_GPU_PWM_MIN = 45
EC_CPU_PWM_MAX_QUIET = 73
EC_GPU_PWM_MAX_QUIET = 96
EC_CPU_PWM_MAX_FULL = 144
EC_GPU_PWM_MAX_FULL = 183


def full_fan_thresholds(system_mode_val: int, allow_full_blast: bool = True) -> tuple[int, int]:
    """Return safe EC 0x4C / 0x4D PWM values within firmware ceiling."""
    if not allow_full_blast and system_mode_val == 0:
        return EC_CPU_PWM_MAX_QUIET, EC_GPU_PWM_MAX_QUIET
    return EC_CPU_PWM_MAX_FULL, EC_GPU_PWM_MAX_FULL


def scale_fan_pwm(cpu_pct: int, gpu_pct: int, system_mode_val: int = 1) -> tuple[int, int]:
    """Scale 0..100% fan duty into the verified BYD N16 EC PWM range (never exceeding 144/183)."""
    c_pct = max(0, min(100, int(cpu_pct)))
    g_pct = max(0, min(100, int(gpu_pct)))
    c_max, g_max = (
        (EC_CPU_PWM_MAX_QUIET, EC_GPU_PWM_MAX_QUIET)
        if system_mode_val == 0
        else (EC_CPU_PWM_MAX_FULL, EC_GPU_PWM_MAX_FULL)
    )
    cpu_pwm = 0 if c_pct <= 0 else max(EC_CPU_PWM_MIN, min(c_max, round(EC_CPU_PWM_MIN + (c_max - EC_CPU_PWM_MIN) * (c_pct / 100.0))))
    gpu_pwm = 0 if g_pct <= 0 else max(EC_GPU_PWM_MIN, min(g_max, round(EC_GPU_PWM_MIN + (g_max - EC_GPU_PWM_MIN) * (g_pct / 100.0))))
    return cpu_pwm, gpu_pwm


def parse_acpi_int(reply: str) -> int:
    if not reply:
        raise HardwareError("Empty ACPI reply")
    if "Error" in reply or "AE_" in reply:
        raise HardwareError(f"ACPI error: {reply.strip()}")
    m = re.search(r"0x([0-9a-fA-F]+)", reply)
    if m:
        return int(m.group(1), 16)
    m = re.search(r"\b(\d+)\b", reply)
    if m:
        return int(m.group(1), 10)
    raise HardwareError(f"Unparsed ACPI reply: {reply}")


def buf_literal(data: bytes) -> str:
    return ",".join(f"0x{b:02X}" for b in data)


def ensure_acpi_access() -> None:
    if not os.path.exists(ACPI_CALL_PATH):
        raise HardwareError("Missing /proc/acpi/call; load acpi_call kernel module")
    if not os.access(ACPI_CALL_PATH, os.R_OK | os.W_OK):
        raise HardwareError(
            "/proc/acpi/call not writable; verify user belongs to 'gtbook' group"
        )


@dataclass
class WmbaTransport:
    method_path: str
    port: int = WMBA_PORT

    @with_hw_lock
    def _call_raw(self, expr: str) -> str:
        try:
            with open(ACPI_CALL_PATH, "w", encoding="ascii") as f:
                f.write(expr)
            with open(ACPI_CALL_PATH, "r", encoding="ascii") as f:
                return f.read().strip()
        except OSError as exc:
            raise HardwareError(f"ACPI call failed: {exc}") from exc

    def call(self, method_id: int, payload: bytes) -> int:
        expr = f"{self.method_path} 0 {method_id} {{{buf_literal(payload)}}}"
        return parse_acpi_int(self._call_raw(expr))

    def probe(self) -> None:
        payload = struct.pack("<II", WMBA_MAGIC, 0x01) + (b"\x00" * 16)
        ret = self.call(1, payload)
        if ret < 0:
            raise HardwareError(f"WMBA probe failed: {ret}")

    def do_method(self, cmd: int) -> int:
        payload = struct.pack("<II", WMBA_MAGIC, cmd & 0xFFFFFFFF) + (b"\x00" * 16)
        return self.call(1, payload)

    def memio(self, rw: int, index: int, value: int = 0) -> int:
        payload = struct.pack(
            "<IQBBBBQ",
            WMBA_MAGIC,
            self.port & 0xFFFFFFFFFFFFFFFF,
            1,
            rw & 0xFF,
            8,
            index & 0xFF,
            value & 0xFFFFFFFFFFFFFFFF,
        )
        return self.call(2, payload)

    def smi(self, cmd: int, rw: int, length: int = 0, value: int = 0) -> int:
        payload = bytearray(24)
        struct.pack_into("<II", payload, 0, WMBA_MAGIC, cmd & 0xFFFFFFFF)
        payload[12] = rw & 0xFF
        payload[13] = length & 0xFF
        if rw == 1:
            payload[16] = value & 0xFF
        return self.call(3, bytes(payload))

    def io_write(self, index: int, value: int) -> None:
        self.memio(rw=1, index=index, value=value)

    def io_read(self, index: int) -> int:
        return self.memio(rw=0, index=index, value=0) & 0xFF

    @with_hw_lock
    def ec_read(self, addr: int) -> int:
        addr = validate_ec_read_address(addr)
        self.io_write(0x94, 0x00)
        self.io_write(0x92, 0x01)
        self.io_write(0x90, 0x00)
        self.io_write(0x91, addr)
        self.io_write(0x93, 0xA0)
        for _ in range(50):
            if self.io_read(0x93) == 0:
                break
            time.sleep(0.002)
        return self.io_read(0xA0)

    @with_hw_lock
    def ec_write(self, addr: int, value: int, verify: bool = True) -> None:
        addr = validate_ec_write_address(addr)
        val = clamp_u8(value, f"EC[0x{addr:02X}]")
        self.io_write(0x94, 0x00)
        self.io_write(0x91, 0x00)
        self.io_write(0x92, 0x00)
        self.io_write(0x92, 0x01)
        self.io_write(0x90, 0x00)
        self.io_write(0x91, addr)
        self.io_write(0xA0, val)
        self.io_write(0x93, 0xA1)
        if verify:
            readback = self.ec_read(addr)
            if readback != val:
                raise HardwareError(
                    f"EC write verify failed at 0x{addr:02X}: wrote 0x{val:02X}, read 0x{readback:02X}"
                )


_cached_transport: WmbaTransport | None = None


def get_wmba_transport(force: bool = False) -> WmbaTransport:
    global _cached_transport
    if _cached_transport is not None and not force:
        return _cached_transport
    ensure_acpi_access()
    errors: list[str] = []
    for method in DEFAULT_WMBA_METHODS:
        t = WmbaTransport(method_path=method)
        try:
            t.probe()
            _cached_transport = t
            return t
        except Exception as exc:
            errors.append(f"{method}: {exc}")
    raise HardwareError("No working WMBA method found: " + "; ".join(errors))


class WmbaThermalMuxDriver(ThermalDriver, MuxPowerDriver):
    """Concrete WMBA ACPI EC driver for thermals, fans, GPU MUX, and USB charging."""

    name = "wmba-acpi-ec"

    def is_available(self) -> bool:
        try:
            get_wmba_transport()
            return True
        except HardwareError:
            return False

    def get_system_mode(self) -> str:
        val = get_wmba_transport().ec_read(EC_ADDR_SYSTEM_MODE)
        return VAL_TO_SYSTEM_MODE.get(val, "balanced")

    def set_system_mode(self, mode: str) -> None:
        key = mode.lower()
        if key not in SYSTEM_MODE_TO_VAL:
            raise HardwareError(f"Unsupported system mode: {mode}")
        get_wmba_transport().ec_write(EC_ADDR_SYSTEM_MODE, SYSTEM_MODE_TO_VAL[key])

    def get_fan_state(self) -> dict[str, Any]:
        t = get_wmba_transport()
        mode_val = t.ec_read(EC_ADDR_SYSTEM_MODE)
        return {
            "mode": VAL_TO_SYSTEM_MODE.get(mode_val, "balanced"),
            "fan_full": bool(t.ec_read(EC_ADDR_FAN_FULL)),
            "cpu_fan_rpm": t.ec_read(EC_ADDR_FAN_CPU_RPM) * 100,
            "gpu_fan_rpm": t.ec_read(EC_ADDR_FAN_GPU_RPM) * 100,
            "cpu_fan_pwm": t.ec_read(EC_ADDR_FAN_CPU_PWM),
            "gpu_fan_pwm": t.ec_read(EC_ADDR_FAN_GPU_PWM),
            "cpu_fan_max": t.ec_read(EC_ADDR_FAN_CPU_MAX) * 100,
            "gpu_fan_max": t.ec_read(EC_ADDR_FAN_GPU_MAX) * 100,
        }

    def set_full_fan(self, enabled: bool) -> None:
        t = get_wmba_transport()
        if enabled:
            mode_val = t.ec_read(EC_ADDR_SYSTEM_MODE)
            cpu_pwm, gpu_pwm = full_fan_thresholds(mode_val, allow_full_blast=True)
            t.ec_write(EC_ADDR_FAN_FULL, 1)
            t.ec_write(EC_ADDR_FAN_CPU_PWM, cpu_pwm, verify=False)
            t.ec_write(EC_ADDR_FAN_GPU_PWM, gpu_pwm, verify=False)
        else:
            t.ec_write(EC_ADDR_FAN_FULL, 0)

    def set_custom_fan_pwm(self, cpu_pct: int, gpu_pct: int) -> None:
        cpu_pct = max(0, min(100, int(cpu_pct)))
        gpu_pct = max(0, min(100, int(gpu_pct)))
        t = get_wmba_transport()
        if cpu_pct == 0 and gpu_pct == 0:
            t.ec_write(EC_ADDR_FAN_FULL, 0)
            return
        mode_val = t.ec_read(EC_ADDR_SYSTEM_MODE)
        cpu_pwm, gpu_pwm = scale_fan_pwm(cpu_pct, gpu_pct, mode_val)
        t.ec_write(EC_ADDR_FAN_FULL, 1)
        t.ec_write(EC_ADDR_FAN_CPU_PWM, cpu_pwm, verify=False)
        t.ec_write(EC_ADDR_FAN_GPU_PWM, gpu_pwm, verify=False)

    def disarm_manual_fan_override(self) -> None:
        """Cold-boot/shutdown safety handshake: restore EC 0x41=0 (OEM Auto Curve)."""
        get_wmba_transport().ec_write(EC_ADDR_FAN_FULL, 0)

    def get_gpu_mode(self) -> str:
        val = get_wmba_transport().ec_read(EC_ADDR_GPU_MUX)
        return VAL_TO_GPU_MODE.get(val, "hybrid")

    def set_gpu_mode(self, mode: str) -> None:
        key = mode.lower()
        if key not in GPU_MODE_TO_VAL:
            raise HardwareError(f"Unsupported GPU MUX mode: {mode}")
        get_wmba_transport().ec_write(EC_ADDR_GPU_MUX, GPU_MODE_TO_VAL[key])

    def get_usb_sleep_charging(self) -> bool:
        return get_wmba_transport().ec_read(EC_ADDR_USB_CHARGE) == 2

    def set_usb_sleep_charging(self, enabled: bool) -> None:
        t = get_wmba_transport()
        t.ec_write(EC_ADDR_USB_CHARGE, 2 if enabled else 0)
        try:
            t.smi(3, 1, 0, 1 if enabled else 0)
        except HardwareError:
            pass
