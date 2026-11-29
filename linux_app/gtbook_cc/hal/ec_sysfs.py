"""Direct EC RAM telemetry via Linux ec_sys debugfs + sysfs hwmon fallback."""

from __future__ import annotations

import glob
import os
from pathlib import Path
from typing import Any

from gtbook_cc.hal.base import HardwareError, TelemetryDriver, with_hw_lock
from gtbook_cc.hal.capabilities import EC_SYS_IO_PATH

EC_TELEMETRY_MAP: dict[int, tuple[str, str, int]] = {
    0x08: ("CPU_FAN", "CPU Fan Tachometer (*100 RPM)", 1),
    0x09: ("GPU_FAN", "GPU Fan Tachometer (*100 RPM)", 1),
    0x56: ("CPUT", "CPU Temperature (C)", 1),
    0x57: ("CP2T", "CPU Package Temp 2 (C)", 1),
    0x58: ("GPUT", "GPU Temperature (C)", 1),
    0x5D: ("VOLT", "EC Voltage Register", 1),
    0x5E: ("LGHT", "Lighting Bitmask / PCH Temp", 1),
    0x5F: ("TMMD", "Thermal Mode", 1),
    0xA8: ("PSTA", "Power State", 1),
    0xAA: ("SCPS", "System CPU Perf State", 1),
    0xAB: ("PWMV", "Fan PWM Value", 1),
    0xD0: ("BTPC", "Battery Temp (16-bit)", 2),
    0xE9: ("DGPS", "dGPU Power State", 1),
    0xEB: ("ACTP", "AC Thermal Policy", 1),
    0xEC: ("CORP", "Core P-State", 1),
}


def ec_debugfs_available() -> bool:
    return os.path.exists(EC_SYS_IO_PATH) and os.access(EC_SYS_IO_PATH, os.R_OK)


@with_hw_lock
def read_ec_bytes(offset: int, length: int = 1) -> bytes:
    if not ec_debugfs_available():
        raise HardwareError("ec_sys debugfs not accessible")
    with open(EC_SYS_IO_PATH, "rb") as f:
        f.seek(offset)
        return f.read(length)


def dump_ec_ram(length: int = 256) -> bytes:
    return read_ec_bytes(0, length)


def read_hwmon_temps() -> dict[str, float]:
    temps: dict[str, float] = {}
    for hw in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        name_file = Path(hw) / "name"
        try:
            chip = name_file.read_text(encoding="utf-8").strip().lower()
        except OSError:
            continue
        for tfile in sorted(glob.glob(f"{hw}/temp*_input")):
            try:
                val = int(Path(tfile).read_text(encoding="ascii").strip()) / 1000.0
            except (OSError, ValueError):
                continue
            if "coretemp" in chip or "k10temp" in chip:
                temps.setdefault("cpu_temp", val)
            elif "nvme" in chip:
                temps.setdefault("ssd_temp", val)
            elif "acpitz" in chip:
                temps.setdefault("acpi_temp", val)
    return temps


class EcSysfsTelemetryDriver(TelemetryDriver):
    """Fast read-only telemetry combining ec_sys debugfs and Linux hwmon."""

    name = "ec-sysfs-hwmon"

    def is_available(self) -> bool:
        return ec_debugfs_available() or bool(read_hwmon_temps())

    def read_snapshot(self) -> dict[str, Any]:
        snap: dict[str, Any] = {"source": self.name, "ec_available": ec_debugfs_available()}
        if ec_debugfs_available():
            regs: dict[str, int] = {}
            for offset, (key, _desc, width) in EC_TELEMETRY_MAP.items():
                raw = read_ec_bytes(offset, width)
                regs[key] = int.from_bytes(raw, "little")
            snap.update(
                {
                    "cpu_temp": float(regs.get("CPUT", 0)),
                    "gpu_temp": float(regs.get("GPUT", 0)),
                    "cpu_fan_rpm": regs.get("CPU_FAN", 0) * 100,
                    "gpu_fan_rpm": regs.get("GPU_FAN", 0) * 100,
                    "fan_pwm": regs.get("PWMV", 0),
                    "scps": regs.get("SCPS", 0),
                    "dgpu_state": regs.get("DGPS", 0),
                    "ec_registers": regs,
                }
            )
        hw = read_hwmon_temps()
        if "cpu_temp" not in snap or snap["cpu_temp"] == 0:
            snap["cpu_temp"] = hw.get("cpu_temp", 0.0)
        if "ssd_temp" in hw:
            snap["ssd_temp"] = hw["ssd_temp"]
        if "acpi_temp" in hw:
            snap["acpi_temp"] = hw["acpi_temp"]
        return snap
