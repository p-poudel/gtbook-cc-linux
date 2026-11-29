"""Modular Driver Registry & Hardware Facade supporting future driver plug-ins."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

from gtbook_cc.hal.base import (
    CapabilityReport,
    HardwareError,
    LightingDriver,
    MuxPowerDriver,
    TelemetryDriver,
    ThermalDriver,
)
from gtbook_cc.hal.capabilities import probe_capabilities
from gtbook_cc.hal.ec_sysfs import EcSysfsTelemetryDriver
from gtbook_cc.hal.linux_platform import read_battery_intelligence, read_nvidia_telemetry
from gtbook_cc.hal.mecha_serial import MechaSerialDriver
from gtbook_cc.hal.usb_hid import (
    BydUsbHidTransport,
    build_fan_notify_packet,
    build_keyboard_packet,
    build_save_keyboard_packet,
    build_zone_packet,
)
from gtbook_cc.hal.wmba import WmbaThermalMuxDriver, scale_fan_pwm


@dataclass
class SimulatedHardwareState:
    """Safe in-memory simulation when running on non-GTBook systems or without kernel modules."""

    system_mode: str = "balanced"
    fan_full: bool = False
    cpu_fan_pct: int = 38
    gpu_fan_pct: int = 42
    gpu_mode: str = "hybrid"
    usb_sleep_charging: bool = False
    keyboard_mode: str = "always"
    keyboard_brightness: int = 200
    keyboard_zones: dict[int, tuple[int, int, int]] = field(
        default_factory=lambda: {
            1: (0, 220, 255),
            2: (0, 220, 255),
            3: (0, 220, 255),
            4: (0, 220, 255),
        }
    )
    mecha_enabled: bool = True
    mecha_mode: str = "always_on"
    mecha_color: tuple[int, int, int] = (0, 220, 255)
    mecha_brightness_pct: int = 80

    def sample_temps(self) -> tuple[float, float]:
        wave = math.sin(time.time() * 0.4) * 2.5
        base = {"quiet": 46.0, "balanced": 56.0, "gaming": 68.0}.get(self.system_mode, 56.0)
        cooling = (self.cpu_fan_pct - 35) * 0.14
        cpu = max(34.0, min(95.0, base - cooling + wave))
        gpu = max(32.0, min(92.0, cpu - 4.0 + wave * 0.6))
        return round(cpu, 1), round(gpu, 1)


class SimulatedDriver(ThermalDriver, LightingDriver, TelemetryDriver, MuxPowerDriver):
    name = "simulated-gtbook"

    def __init__(self) -> None:
        self.state = SimulatedHardwareState()

    def is_available(self) -> bool:
        return True

    def is_keyboard_available(self) -> bool:
        return True

    def is_mecha_available(self) -> bool:
        return True

    def get_system_mode(self) -> str:
        return self.state.system_mode

    def set_system_mode(self, mode: str) -> None:
        self.state.system_mode = mode.lower()

    def get_fan_state(self) -> dict[str, Any]:
        mode_val = {"quiet": 0, "balanced": 1, "gaming": 2}.get(self.state.system_mode, 1)
        cpu_pwm, gpu_pwm = scale_fan_pwm(self.state.cpu_fan_pct, self.state.gpu_fan_pct, mode_val)
        return {
            "mode": self.state.system_mode,
            "fan_full": self.state.fan_full,
            "cpu_fan_rpm": int(self.state.cpu_fan_pct * 48),
            "gpu_fan_rpm": int(self.state.gpu_fan_pct * 50),
            "cpu_fan_pwm": cpu_pwm,
            "gpu_fan_pwm": gpu_pwm,
            "cpu_fan_max": 4800,
            "gpu_fan_max": 5000,
        }

    def set_full_fan(self, enabled: bool) -> None:
        self.state.fan_full = enabled
        if enabled:
            self.state.cpu_fan_pct = 100
            self.state.gpu_fan_pct = 100
        else:
            self.state.cpu_fan_pct = 38
            self.state.gpu_fan_pct = 42

    def set_custom_fan_pwm(self, cpu_pct: int, gpu_pct: int) -> None:
        self.state.fan_full = cpu_pct > 0 or gpu_pct > 0
        self.state.cpu_fan_pct = max(0, min(100, cpu_pct))
        self.state.gpu_fan_pct = max(0, min(100, gpu_pct))

    def disarm_manual_fan_override(self) -> None:
        self.state.fan_full = False

    def set_keyboard_effect(
        self, mode: str, r: int, g: int, b: int, brightness: int
    ) -> None:
        self.state.keyboard_mode = mode
        self.state.keyboard_brightness = brightness
        for z in (1, 2, 3, 4):
            self.state.keyboard_zones[z] = (r, g, b)

    def set_keyboard_zones(
        self, zones: dict[int, tuple[int, int, int]], brightness: int, zone_mode: int = 0
    ) -> None:
        self.state.keyboard_brightness = brightness
        self.state.keyboard_zones.update(zones)

    def save_keyboard_profile(self) -> None:
        return None

    def set_mecha_bar(
        self,
        enabled: bool,
        mode: str,
        r: int,
        g: int,
        b: int,
        brightness_pct: int,
        speed: int = 1,
        audio_bands: tuple[int, int, int, int] = (0, 0, 0, 0),
    ) -> None:
        self.state.mecha_enabled = enabled
        self.state.mecha_mode = mode
        self.state.mecha_color = (r, g, b)
        self.state.mecha_brightness_pct = brightness_pct

    def read_snapshot(self) -> dict[str, Any]:
        cpu, gpu = self.state.sample_temps()
        mode_val = {"quiet": 0, "balanced": 1, "gaming": 2}.get(self.state.system_mode, 1)
        cpu_pwm, _gpu_pwm = scale_fan_pwm(self.state.cpu_fan_pct, self.state.gpu_fan_pct, mode_val)
        return {
            "source": self.name,
            "ec_available": False,
            "cpu_temp": cpu,
            "gpu_temp": gpu,
            "cpu_fan_rpm": int(self.state.cpu_fan_pct * 48),
            "gpu_fan_rpm": int(self.state.gpu_fan_pct * 50),
            "fan_pwm": cpu_pwm,
        }

    def get_gpu_mode(self) -> str:
        return self.state.gpu_mode

    def set_gpu_mode(self, mode: str) -> None:
        self.state.gpu_mode = mode.lower()

    def get_usb_sleep_charging(self) -> bool:
        return self.state.usb_sleep_charging

    def set_usb_sleep_charging(self, enabled: bool) -> None:
        self.state.usb_sleep_charging = enabled


class BydUnifiedLightingDriver(LightingDriver):
    """Combines BYD USB HID keyboard (340E:8002) and SerialIoUart1 Mecha Bar."""

    name = "byd-usb-mecha"

    def __init__(self) -> None:
        self.usb = BydUsbHidTransport()
        self.mecha = MechaSerialDriver()

    def is_keyboard_available(self) -> bool:
        caps = probe_capabilities()
        return caps.usb_byd_present or bool(caps.hidraw_devices)

    def is_mecha_available(self) -> bool:
        caps = probe_capabilities()
        return caps.serial_uart_writable

    def set_keyboard_effect(
        self, mode: str, r: int, g: int, b: int, brightness: int
    ) -> None:
        pkt = build_keyboard_packet(mode, r, g, b, brightness)
        self.usb.send_packet(pkt)

    def set_keyboard_zones(
        self, zones: dict[int, tuple[int, int, int]], brightness: int, zone_mode: int = 0
    ) -> None:
        for z in sorted(zones):
            r, g, b = zones[z]
            pkt = build_zone_packet(z, zone_mode, r, g, b, brightness)
            self.usb.send_packet(pkt)

    def save_keyboard_profile(self) -> None:
        self.usb.send_packet(build_save_keyboard_packet())

    def notify_fan_mode(self, mode: str) -> None:
        self.usb.send_packet(build_fan_notify_packet(mode))

    def set_mecha_bar(
        self,
        enabled: bool,
        mode: str,
        r: int,
        g: int,
        b: int,
        brightness_pct: int,
        speed: int = 1,
        audio_bands: tuple[int, int, int, int] = (0, 0, 0, 0),
    ) -> None:
        self.mecha.set_backstrip(
            enabled=enabled,
            mode=mode,
            r=r,
            g=g,
            b=b,
            brightness_pct=brightness_pct,
            speed=speed,
            audio_bands=audio_bands,
        )


class DriverRegistry:
    """Extensible driver registry allowing future kernel sysfs/WMI drivers to supersede WMBA."""

    def __init__(self) -> None:
        self._thermal_drivers: list[ThermalDriver] = []
        self._lighting_drivers: list[LightingDriver] = []
        self._telemetry_drivers: list[TelemetryDriver] = []
        self._mux_drivers: list[MuxPowerDriver] = []
        self.sim = SimulatedDriver()

        wmba = WmbaThermalMuxDriver()
        self.register_thermal(wmba)
        self.register_mux(wmba)
        self.register_lighting(BydUnifiedLightingDriver())
        self.register_telemetry(EcSysfsTelemetryDriver())

    def register_thermal(self, driver: ThermalDriver, priority: bool = False) -> None:
        if priority:
            self._thermal_drivers.insert(0, driver)
        else:
            self._thermal_drivers.append(driver)

    def register_lighting(self, driver: LightingDriver, priority: bool = False) -> None:
        if priority:
            self._lighting_drivers.insert(0, driver)
        else:
            self._lighting_drivers.append(driver)

    def register_telemetry(self, driver: TelemetryDriver, priority: bool = False) -> None:
        if priority:
            self._telemetry_drivers.insert(0, driver)
        else:
            self._telemetry_drivers.append(driver)

    def register_mux(self, driver: MuxPowerDriver, priority: bool = False) -> None:
        if priority:
            self._mux_drivers.insert(0, driver)
        else:
            self._mux_drivers.append(driver)

    def active_thermal(self) -> tuple[ThermalDriver, bool]:
        for drv in self._thermal_drivers:
            if drv.is_available():
                return drv, False
        return self.sim, True

    def active_mux(self) -> tuple[MuxPowerDriver, bool]:
        for drv in self._mux_drivers:
            if isinstance(drv, ThermalDriver) and drv.is_available():
                return drv, False
        return self.sim, True

    def active_telemetry(self) -> tuple[TelemetryDriver, bool]:
        for drv in self._telemetry_drivers:
            if drv.is_available():
                return drv, False
        return self.sim, True

    def active_keyboard_lighting(self) -> tuple[LightingDriver, bool]:
        for drv in self._lighting_drivers:
            if drv.is_keyboard_available():
                return drv, False
        return self.sim, True

    def active_mecha_lighting(self) -> tuple[LightingDriver, bool]:
        for drv in self._lighting_drivers:
            if drv.is_mecha_available():
                return drv, False
        return self.sim, True


class HardwareFacade:
    """High-level facade coordinating HAL drivers, safe fallbacks, and platform telemetry."""

    def __init__(self, registry: DriverRegistry | None = None) -> None:
        self.registry = registry or DriverRegistry()

    def capabilities(self) -> CapabilityReport:
        return probe_capabilities()

    def get_system_mode(self) -> tuple[str, bool]:
        drv, sim = self.registry.active_thermal()
        return drv.get_system_mode(), sim

    def notify_keyboard_mode(self, mode: str) -> None:
        kb_drv, kb_sim = self.registry.active_keyboard_lighting()
        if not kb_sim and isinstance(kb_drv, BydUnifiedLightingDriver):
            try:
                kb_drv.notify_fan_mode(mode)
            except HardwareError:
                pass

    def set_system_mode(self, mode: str) -> dict[str, Any]:
        drv, sim = self.registry.active_thermal()
        drv.set_system_mode(mode)
        self.notify_keyboard_mode(mode)
        return {"driver": drv.name, "simulated": sim, "mode": mode}

    def set_full_fan(self, enabled: bool) -> dict[str, Any]:
        drv, sim = self.registry.active_thermal()
        drv.set_full_fan(enabled)
        return {"driver": drv.name, "simulated": sim, "fan_full": enabled}

    def set_custom_fan_pwm(self, cpu_pct: int, gpu_pct: int) -> dict[str, Any]:
        drv, sim = self.registry.active_thermal()
        drv.set_custom_fan_pwm(cpu_pct, gpu_pct)
        return {"driver": drv.name, "simulated": sim, "cpu_pct": cpu_pct, "gpu_pct": gpu_pct}

    def disarm_manual_fan(self) -> None:
        drv, _sim = self.registry.active_thermal()
        drv.disarm_manual_fan_override()

    def set_gpu_mode(self, mode: str) -> dict[str, Any]:
        drv, sim = self.registry.active_mux()
        drv.set_gpu_mode(mode)
        return {"driver": drv.name, "simulated": sim, "gpu_mode": mode}

    def set_usb_sleep_charging(self, enabled: bool) -> dict[str, Any]:
        drv, sim = self.registry.active_mux()
        drv.set_usb_sleep_charging(enabled)
        return {"driver": drv.name, "simulated": sim, "usb_sleep_charging": enabled}

    def set_keyboard_effect(
        self, mode: str, r: int, g: int, b: int, brightness: int
    ) -> dict[str, Any]:
        drv, sim = self.registry.active_keyboard_lighting()
        drv.set_keyboard_effect(mode, r, g, b, brightness)
        return {"driver": drv.name, "simulated": sim}

    def set_keyboard_zones(
        self, zones: dict[int, tuple[int, int, int]], brightness: int, zone_mode: int = 0
    ) -> dict[str, Any]:
        drv, sim = self.registry.active_keyboard_lighting()
        drv.set_keyboard_zones(zones, brightness, zone_mode)
        return {"driver": drv.name, "simulated": sim}

    def set_mecha_bar(
        self,
        enabled: bool,
        mode: str,
        r: int,
        g: int,
        b: int,
        brightness_pct: int,
        speed: int = 1,
        audio_bands: tuple[int, int, int, int] = (0, 0, 0, 0),
    ) -> dict[str, Any]:
        drv, sim = self.registry.active_mecha_lighting()
        drv.set_mecha_bar(enabled, mode, r, g, b, brightness_pct, speed, audio_bands)
        return {"driver": drv.name, "simulated": sim}

    def collect_telemetry(self) -> dict[str, Any]:
        tel_drv, tel_sim = self.registry.active_telemetry()
        therm_drv, therm_sim = self.registry.active_thermal()
        mux_drv, _mux_sim = self.registry.active_mux()

        snap = tel_drv.read_snapshot()
        fan_state = therm_drv.get_fan_state()
        nv = read_nvidia_telemetry()
        bat = read_battery_intelligence()

        if nv.get("gpu_temp") and (not snap.get("gpu_temp")):
            snap["gpu_temp"] = nv["gpu_temp"]

        return {
            "simulated": tel_sim and therm_sim,
            "driver": tel_drv.name,
            "cpu_temp": snap.get("cpu_temp", 0.0),
            "gpu_temp": snap.get("gpu_temp", 0.0),
            "ssd_temp": snap.get("ssd_temp"),
            "cpu_fan_rpm": fan_state.get("cpu_fan_rpm", snap.get("cpu_fan_rpm", 0)),
            "gpu_fan_rpm": fan_state.get("gpu_fan_rpm", snap.get("gpu_fan_rpm", 0)),
            "fan_full": fan_state.get("fan_full", False),
            "system_mode": fan_state.get("mode", "balanced"),
            "gpu_mode": mux_drv.get_gpu_mode(),
            "usb_sleep_charging": mux_drv.get_usb_sleep_charging(),
            "gpu_usage": nv.get("gpu_usage"),
            "gpu_clock_mhz": nv.get("gpu_clock_mhz"),
            "battery": bat,
            "ec_registers": snap.get("ec_registers", {}),
        }
