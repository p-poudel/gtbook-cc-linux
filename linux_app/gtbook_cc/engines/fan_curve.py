"""Smart Fan Curve & Anti-Hunting Thermal Governor Engine."""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass

FAN_CURVE_PRESETS: dict[str, list[tuple[float, float]]] = {
    "quiet": [(45.0, 0.0), (58.0, 22.0), (70.0, 38.0), (80.0, 55.0), (90.0, 75.0)],
    "balanced": [(42.0, 0.0), (55.0, 30.0), (68.0, 48.0), (78.0, 68.0), (88.0, 88.0)],
    "aggressive": [(40.0, 20.0), (55.0, 38.0), (68.0, 58.0), (78.0, 78.0), (86.0, 100.0)],
    "max": [(0.0, 100.0), (100.0, 100.0)],
}


def normalize_curve_points(points: list[list[float]] | list[tuple[float, float]]) -> list[tuple[float, float]]:
    cleaned: list[tuple[float, float]] = []
    for item in points:
        if len(item) >= 2:
            t = max(20.0, min(105.0, float(item[0])))
            p = max(0.0, min(100.0, float(item[1])))
            cleaned.append((t, p))
    if len(cleaned) < 2:
        return list(FAN_CURVE_PRESETS["balanced"])
    cleaned.sort(key=lambda pair: pair[0])
    return cleaned


def interpolate_fan_speed(temp_c: float, curve_points: list[tuple[float, float]]) -> int:
    pts = normalize_curve_points(curve_points)
    t = float(temp_c)
    if t <= pts[0][0]:
        return int(round(pts[0][1]))
    if t >= pts[-1][0]:
        return int(round(pts[-1][1]))
    for (t0, p0), (t1, p1) in zip(pts, pts[1:]):
        if t0 <= t <= t1:
            if math.isclose(t1, t0):
                return int(round(p0))
            ratio = (t - t0) / (t1 - t0)
            return int(round(max(0.0, min(100.0, p0 + ratio * (p1 - p0)))))
    return int(round(pts[-1][1]))


@dataclass
class FanGovernorDecision:
    apply_pwm: bool
    oem_auto: bool
    full_fan: bool
    cpu_pct: int
    gpu_pct: int
    smoothed_temp: float | None


class FanCurveGovernor:
    """Moving-average smoothing + downward anti-hunting hysteresis + deadband."""

    def __init__(self, hysteresis_c: float = 3.0, deadband_pct: int = 2) -> None:
        self._lock = threading.Lock()
        self.hysteresis_c = max(1.0, float(hysteresis_c))
        self.deadband_pct = max(1, int(deadband_pct))
        self._history: list[float] = []
        self._max_history = 4
        self._smoothed_temp: float | None = None
        self._last_speed: int | None = None
        self._high_watermark_temp: float = 0.0

    def reset(self) -> None:
        with self._lock:
            self._history.clear()
            self._smoothed_temp = None
            self._last_speed = None
            self._high_watermark_temp = 0.0

    def evaluate(
        self,
        cpu_temp: float | None,
        gpu_temp: float | None,
        profile: str,
        custom_points: list[list[int]] | list[tuple[float, float]] | None = None,
    ) -> FanGovernorDecision:
        with self._lock:
            if profile in ("oem_auto", "auto"):
                changed = self._last_speed not in (None, 0)
                self._last_speed = 0
                return FanGovernorDecision(
                    apply_pwm=changed,
                    oem_auto=True,
                    full_fan=False,
                    cpu_pct=0,
                    gpu_pct=0,
                    smoothed_temp=self._smoothed_temp,
                )

            if profile == "manual":
                return FanGovernorDecision(
                    apply_pwm=False,
                    oem_auto=False,
                    full_fan=False,
                    cpu_pct=self._last_speed or 50,
                    gpu_pct=self._last_speed or 50,
                    smoothed_temp=self._smoothed_temp,
                )

            if profile == "max":
                changed = self._last_speed != 100
                self._last_speed = 100
                return FanGovernorDecision(
                    apply_pwm=changed,
                    oem_auto=False,
                    full_fan=True,
                    cpu_pct=100,
                    gpu_pct=100,
                    smoothed_temp=self._smoothed_temp,
                )

            valid = [float(v) for v in (cpu_temp, gpu_temp) if v is not None and 10.0 <= float(v) <= 120.0]
            if valid:
                sample = max(valid)
                self._history.append(sample)
                if len(self._history) > self._max_history:
                    self._history.pop(0)
                self._smoothed_temp = sum(self._history) / len(self._history)

            if self._smoothed_temp is None:
                return FanGovernorDecision(False, False, False, 0, 0, None)

            pts = (
                normalize_curve_points(custom_points)
                if profile == "custom" and custom_points
                else FAN_CURVE_PRESETS.get(profile, FAN_CURVE_PRESETS["balanced"])
            )

            # Downward anti-hunting hysteresis: allow instant ramp-up, delay ramp-down
            effective_temp = self._smoothed_temp
            if effective_temp >= self._high_watermark_temp:
                self._high_watermark_temp = effective_temp
            elif (self._high_watermark_temp - effective_temp) < self.hysteresis_c:
                effective_temp = self._high_watermark_temp
            else:
                self._high_watermark_temp = effective_temp

            target_pct = interpolate_fan_speed(effective_temp, pts)
            if self._last_speed is not None and abs(target_pct - self._last_speed) < self.deadband_pct:
                return FanGovernorDecision(
                    apply_pwm=False,
                    oem_auto=False,
                    full_fan=False,
                    cpu_pct=self._last_speed,
                    gpu_pct=self._last_speed,
                    smoothed_temp=round(self._smoothed_temp, 1),
                )

            self._last_speed = target_pct
            return FanGovernorDecision(
                apply_pwm=True,
                oem_auto=False,
                full_fan=False,
                cpu_pct=target_pct,
                gpu_pct=target_pct,
                smoothed_temp=round(self._smoothed_temp, 1),
            )
