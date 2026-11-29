"""Abstract Hardware Abstraction Layer (HAL) interfaces for modular driver evolution."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from functools import wraps
from typing import Any, Callable, TypeVar

F = TypeVar("F", bound=Callable[..., Any])

HARDWARE_LOCK = threading.RLock()


class HardwareError(RuntimeError):
    """Raised when a hardware interface is unavailable or rejects a command."""


def with_hw_lock(fn: F) -> F:
    """Serialize access to shared EC, ACPI, USB HID, and UART hardware buses."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        with HARDWARE_LOCK:
            return fn(*args, **kwargs)

    return wrapper  # type: ignore[return-value]


@dataclass
class CapabilityReport:
    acpi_call_present: bool = False
    acpi_call_writable: bool = False
    ec_sys_present: bool = False
    ec_sys_readable: bool = False
    usb_byd_present: bool = False
    hidraw_devices: list[str] = field(default_factory=list)
    serial_uart_path: str | None = None
    serial_uart_writable: bool = False
    power_profiles_daemon: bool = False
    supergfxctl: bool = False
    brightnessctl: bool = False
    nvidia_smi: bool = False
    display_backend: str = "none"
    dmi_product_name: str = "Unknown"
    dmi_board_name: str = "Unknown"
    group_ok: bool = False
    simulated_mode: bool = True


class ThermalDriver(ABC):
    name: str = "abstract-thermal"

    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def get_system_mode(self) -> str: ...

    @abstractmethod
    def set_system_mode(self, mode: str) -> None: ...

    @abstractmethod
    def get_fan_state(self) -> dict[str, Any]: ...

    @abstractmethod
    def set_full_fan(self, enabled: bool) -> None: ...

    @abstractmethod
    def set_custom_fan_pwm(self, cpu_pct: int, gpu_pct: int) -> None: ...

    @abstractmethod
    def disarm_manual_fan_override(self) -> None: ...


class LightingDriver(ABC):
    name: str = "abstract-lighting"

    @abstractmethod
    def is_keyboard_available(self) -> bool: ...

    @abstractmethod
    def is_mecha_available(self) -> bool: ...

    @abstractmethod
    def set_keyboard_effect(
        self, mode: str, r: int, g: int, b: int, brightness: int
    ) -> None: ...

    @abstractmethod
    def set_keyboard_zones(
        self, zones: dict[int, tuple[int, int, int]], brightness: int, zone_mode: int = 0
    ) -> None: ...

    @abstractmethod
    def save_keyboard_profile(self) -> None: ...

    @abstractmethod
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
    ) -> None: ...


class TelemetryDriver(ABC):
    name: str = "abstract-telemetry"

    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def read_snapshot(self) -> dict[str, Any]: ...


class MuxPowerDriver(ABC):
    name: str = "abstract-mux-power"

    @abstractmethod
    def get_gpu_mode(self) -> str: ...

    @abstractmethod
    def set_gpu_mode(self, mode: str) -> None: ...

    @abstractmethod
    def get_usb_sleep_charging(self) -> bool: ...

    @abstractmethod
    def set_usb_sleep_charging(self, enabled: bool) -> None: ...
