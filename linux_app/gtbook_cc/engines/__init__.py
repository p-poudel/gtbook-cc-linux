"""Control Center domain engines: fan curve, lighting, game automation, telemetry."""

from gtbook_cc.engines.fan_curve import FAN_CURVE_PRESETS, FanCurveGovernor, interpolate_fan_speed
from gtbook_cc.engines.game_automation import GameAutomationGovernor, GameProfile
from gtbook_cc.engines.lighting import (
    BUILTIN_LIGHTING_PRESETS,
    CUSTOM_MOTION_EFFECTS,
    list_all_presets,
    render_custom_motion,
)
from gtbook_cc.engines.telemetry import TelemetryHistory, TelemetrySample

__all__ = [
    "BUILTIN_LIGHTING_PRESETS",
    "CUSTOM_MOTION_EFFECTS",
    "FAN_CURVE_PRESETS",
    "FanCurveGovernor",
    "GameAutomationGovernor",
    "GameProfile",
    "TelemetryHistory",
    "TelemetrySample",
    "interpolate_fan_speed",
    "list_all_presets",
    "render_custom_motion",
]
