"""XDG-compliant configuration, state, plugin, game profile, and hotkey persistence."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def _xdg_dir(env_key: str, fallback: str) -> Path:
    base = os.environ.get(env_key)
    if base:
        return Path(base).expanduser() / "gtbook-cc"
    return Path.home() / fallback / "gtbook-cc"


CONFIG_DIR = _xdg_dir("XDG_CONFIG_HOME", ".config")
DATA_DIR = _xdg_dir("XDG_DATA_HOME", ".local/share")
STATE_DIR = _xdg_dir("XDG_STATE_HOME", ".local/state")
PLUGINS_DIR = CONFIG_DIR / "plugins"
CURVES_DIR = CONFIG_DIR / "fan_curves"
PRESETS_DIR = CONFIG_DIR / "lighting_presets"
LOG_DIR = DATA_DIR / "logs"
CONFIG_FILE = CONFIG_DIR / "config.json"
STATE_FILE = STATE_DIR / "state.json"


def runtime_socket_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        return Path(runtime) / "gtbook-cc.sock"
    return Path(f"/tmp/gtbook-cc-{os.getuid()}.sock")


def ensure_directories() -> None:
    for path in (CONFIG_DIR, DATA_DIR, STATE_DIR, PLUGINS_DIR, CURVES_DIR, PRESETS_DIR, LOG_DIR):
        path.mkdir(parents=True, exist_ok=True)


def default_extra_keys() -> dict[str, dict[str, Any]]:
    """Default bindings for the 3 dedicated extra keys on the Infinix GT Book."""
    return {
        "key_1": {
            "label": "Extra Key 1 (Performance Mode)",
            "trigger_type": "keycode",
            "trigger_code": 148,  # KEY_PROG1 (also F15-F23 auto-handled)
            "trigger_combo": "",
            "raw_scancode": None,
            "device_name": "",
            "device_modalias": "",
            "is_lock_key": False,
            "action": "cycle_mode",
        },
        "key_2": {
            "label": "Extra Key 2 (Max Fan Boost)",
            "trigger_type": "keycode",
            "trigger_code": 149,  # KEY_PROG2 / KEY_F14
            "trigger_combo": "",
            "raw_scancode": None,
            "device_name": "",
            "device_modalias": "",
            "is_lock_key": False,
            "action": "toggle_max_fan",
        },
        "key_3": {
            "label": "Extra Key 3 (Control Center / Mecha)",
            "trigger_type": "keycode",
            "trigger_code": 202,  # KEY_PROG3 / KEY_F24
            "trigger_combo": "",
            "raw_scancode": None,
            "device_name": "",
            "device_modalias": "",
            "is_lock_key": False,
            "action": "open_gui",
        },
    }


@dataclass
class AppConfig:
    theme: str = "system"
    performance_mode: str = "balanced"
    fan_profile: str = "oem_auto"
    previous_fan_profile: str = "oem_auto"
    custom_fan_curve: list[list[int]] = field(
        default_factory=lambda: [[40, 25], [50, 40], [65, 60], [75, 80], [85, 95]]
    )
    manual_cpu_fan_pct: int = 50
    manual_gpu_fan_pct: int = 50
    gpu_mode: str = "hybrid"
    usb_sleep_charging: bool = False
    keyboard_mode: str = "always"
    keyboard_brightness: int = 200
    keyboard_zones: dict[str, list[int]] = field(
        default_factory=lambda: {
            "1": [0, 220, 255],
            "2": [0, 220, 255],
            "3": [0, 220, 255],
            "4": [0, 220, 255],
        }
    )
    keyboard_motion_effect: str = "none"
    keyboard_motion_direction: str = "Left to Right"
    keyboard_secondary_color: list[int] = field(default_factory=lambda: [255, 64, 129])
    mecha_enabled: bool = True
    mecha_mode: str = "always_on"
    mecha_color: list[int] = field(default_factory=lambda: [0, 220, 255])
    mecha_brightness_pct: int = 80
    mecha_speed: int = 2
    auto_refresh_on_power: bool = True
    ac_refresh_hz: int = 120
    battery_refresh_hz: int = 60
    battery_alert_enabled: bool = True
    battery_alert_threshold: int = 80
    win_key_lock: bool = False
    game_automation_enabled: bool = True
    game_profiles_initialized: bool = False
    game_profiles: list[dict[str, Any]] = field(default_factory=list)
    custom_game_profiles: list[dict[str, Any]] = field(default_factory=list)
    extra_keys_enabled: bool = True
    suppress_os_lock_keys: bool = True
    extra_keys: dict[str, dict[str, Any]] = field(default_factory=default_extra_keys)
    software_fn_lock: bool = False
    enabled_plugins: list[str] = field(
        default_factory=lambda: ["builtin.battery_guard", "builtin.ac_switcher"]
    )
    minimize_to_tray: bool = True
    poll_interval_sec: float = 2.0

    @classmethod
    def load(cls) -> "AppConfig":
        ensure_directories()
        if not CONFIG_FILE.exists():
            cfg = cls()
            cfg.save()
            return cfg
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            valid = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
            return cls(**valid)
        except (OSError, json.JSONDecodeError, TypeError):
            return cls()

    def save(self) -> None:
        ensure_directories()
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, CONFIG_FILE)
