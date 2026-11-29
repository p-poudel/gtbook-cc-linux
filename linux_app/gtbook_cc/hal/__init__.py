"""Hardware Abstraction Layer (HAL) for Infinix GT Book."""

from gtbook_cc.hal.base import (
    CapabilityReport,
    HardwareError,
    LightingDriver,
    MuxPowerDriver,
    TelemetryDriver,
    ThermalDriver,
)
from gtbook_cc.hal.capabilities import probe_capabilities
from gtbook_cc.hal.registry import DriverRegistry, HardwareFacade

__all__ = [
    "CapabilityReport",
    "DriverRegistry",
    "HardwareError",
    "HardwareFacade",
    "LightingDriver",
    "MuxPowerDriver",
    "TelemetryDriver",
    "ThermalDriver",
    "probe_capabilities",
]
