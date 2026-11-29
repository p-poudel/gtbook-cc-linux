"""Rolling telemetry ring-buffer for live dashboard charts & diagnostics."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import time


@dataclass
class TelemetrySample:
    ts: float
    cpu_temp: float
    gpu_temp: float
    cpu_fan_rpm: int
    gpu_fan_rpm: int
    battery_watts: float


@dataclass
class TelemetryHistory:
    maxlen: int = 120
    samples: deque[TelemetrySample] = field(init=False)

    def __post_init__(self) -> None:
        self.samples = deque(maxlen=self.maxlen)

    def push(
        self,
        cpu_temp: float,
        gpu_temp: float,
        cpu_fan_rpm: int,
        gpu_fan_rpm: int,
        battery_watts: float = 0.0,
    ) -> TelemetrySample:
        sample = TelemetrySample(
            ts=time.time(),
            cpu_temp=float(cpu_temp),
            gpu_temp=float(gpu_temp),
            cpu_fan_rpm=int(cpu_fan_rpm),
            gpu_fan_rpm=int(gpu_fan_rpm),
            battery_watts=float(battery_watts),
        )
        self.samples.append(sample)
        return sample
