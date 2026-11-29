"""Unified 4-Zone Keyboard + Mecha Bar Lighting Engine, Designer Presets & Motion Effects."""

from __future__ import annotations

import colorsys
import json
import math
from pathlib import Path
from typing import Any

from gtbook_cc.config import PRESETS_DIR, ensure_directories
from gtbook_cc.security.permissions import safe_resolve_within

CUSTOM_MOTION_EFFECTS: tuple[str, ...] = (
    "MagneticSlingshot",
    "ChromaticRelay",
    "TimeFracture",
    "OrbitalEclipse",
)

MOTION_PERIODS: dict[str, float] = {
    "MagneticSlingshot": 120.0,
    "ChromaticRelay": 160.0,
    "TimeFracture": 144.0,
    "OrbitalEclipse": 160.0,
}

BUILTIN_LIGHTING_PRESETS: dict[str, dict[str, Any]] = {
    "Cyberpunk 2077": {
        "name": "Cyberpunk 2077",
        "description": "High-contrast Neon Cyan & Hot Magenta with Electric Gold accents.",
        "keyboard_mode": "always",
        "brightness": 255,
        "zones": {
            "1": [0, 240, 255],
            "2": [255, 0, 128],
            "3": [255, 215, 0],
            "4": [138, 43, 226],
        },
        "mecha_mode": "always_on",
        "mecha_color": [0, 240, 255],
        "mecha_brightness_pct": 100,
    },
    "Esports Crimson": {
        "name": "Esports Crimson",
        "description": "Aggressive predator red with intense crimson WASD and ember accents.",
        "keyboard_mode": "always",
        "brightness": 255,
        "zones": {
            "1": [255, 20, 20],
            "2": [220, 0, 40],
            "3": [255, 80, 0],
            "4": [160, 0, 20],
        },
        "mecha_mode": "always_on",
        "mecha_color": [255, 20, 20],
        "mecha_brightness_pct": 100,
    },
    "Ocean Abyss": {
        "name": "Ocean Abyss",
        "description": "Deep oceanic blues, marine turquoise, and bioluminescent seafoam.",
        "keyboard_mode": "always",
        "brightness": 230,
        "zones": {
            "1": [0, 150, 255],
            "2": [0, 210, 255],
            "3": [0, 255, 180],
            "4": [0, 100, 200],
        },
        "mecha_mode": "breath",
        "mecha_color": [0, 210, 255],
        "mecha_brightness_pct": 90,
    },
    "Synthwave 80s": {
        "name": "Synthwave 80s",
        "description": "Retro Miami sunset with ultraviolet, flaming orange, and cyan.",
        "keyboard_mode": "always",
        "brightness": 255,
        "zones": {
            "1": [255, 90, 0],
            "2": [255, 0, 110],
            "3": [130, 0, 255],
            "4": [0, 220, 255],
        },
        "mecha_mode": "cover",
        "mecha_color": [255, 0, 110],
        "mecha_brightness_pct": 100,
    },
    "Nordic Aurora": {
        "name": "Nordic Aurora",
        "description": "Gentle emerald green, glacial teal, and deep polar violet.",
        "keyboard_mode": "breath",
        "brightness": 210,
        "zones": {
            "1": [34, 197, 94],
            "2": [6, 182, 212],
            "3": [59, 130, 246],
            "4": [168, 85, 247],
        },
        "mecha_mode": "breath",
        "mecha_color": [34, 197, 94],
        "mecha_brightness_pct": 85,
    },
    "Matrix Digital": {
        "name": "Matrix Digital",
        "description": "Digital cyber realm with phosphor green, lime, and cyber emerald.",
        "keyboard_mode": "always",
        "brightness": 230,
        "zones": {
            "1": [0, 255, 70],
            "2": [30, 220, 50],
            "3": [0, 180, 40],
            "4": [80, 255, 100],
        },
        "mecha_mode": "game",
        "mecha_color": [0, 255, 70],
        "mecha_brightness_pct": 90,
    },
}


def _clamp(v: float) -> int:
    return max(0, min(255, int(round(v))))


def _scale(color: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return (_clamp(color[0] * factor), _clamp(color[1] * factor), _clamp(color[2] * factor))


def _glow(pos: float, center: float, width: float = 0.55) -> float:
    return math.exp(-0.5 * ((pos - center) / width) ** 2)


def _ease(v: float) -> float:
    return v**3 * (v * (v * 6.0 - 15.0) + 10.0)


def _color_flow(
    c1: tuple[int, int, int], c2: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    h1, s1, v1 = colorsys.rgb_to_hsv(*(c / 255.0 for c in c1))
    h2, s2, v2 = colorsys.rgb_to_hsv(*(c / 255.0 for c in c2))
    if s1 < 0.01:
        h1 = h2
    if s2 < 0.01:
        h2 = h1
    dist = (h2 - h1 + 0.5) % 1.0 - 0.5
    r, g, b = colorsys.hsv_to_rgb(
        (h1 + dist * t) % 1.0, s1 + (s2 - s1) * t, v1 + (v2 - v1) * t
    )
    return (_clamp(r * 255), _clamp(g * 255), _clamp(b * 255))


def render_custom_motion(
    effect: str,
    step: int,
    direction: str,
    primary: tuple[int, int, int],
    secondary: tuple[int, int, int],
) -> dict[int, tuple[int, int, int]]:
    """Compute 4-zone RGB frames for custom motion effects."""
    if effect not in CUSTOM_MOTION_EFFECTS:
        raise ValueError(f"Unsupported motion effect: {effect}")

    period = MOTION_PERIODS[effect]
    phase = step % period
    angle = math.tau * phase / period
    reverse = "right to left" in direction.lower()
    zones: dict[int, tuple[int, int, int]] = {}

    if effect == "MagneticSlingshot":
        left = 1.5 - 1.5 * math.cos(angle)
        right = 3.0 - left
        collision = math.exp(-0.5 * (math.cos(angle) / 0.22) ** 2)
        for idx in range(4):
            a = _glow(idx, left, 0.72)
            b = _glow(idx, right, 0.72)
            col = _color_flow(primary, secondary, b / max(0.001, a + b))
            intensity = 0.18 + 0.72 * max(a, b) + 0.10 * collision * _glow(idx, 1.5, 0.85)
            zones[idx + 1] = _scale(col, intensity)
    elif effect == "ChromaticRelay":
        for idx in range(4):
            local = angle - idx * (math.pi / 2.0)
            wave = 0.5 + 0.5 * math.sin(local)
            col = _color_flow(primary, secondary, wave)
            zones[idx + 1] = _scale(col, 0.35 + 0.65 * wave)
    elif effect == "TimeFracture":
        beats = ((0, 0), (48, 3), (60, 3), (84, 1), (108, 3), (144, 0))
        pos = 0.0
        for (s, l), (e, r) in zip(beats, beats[1:]):
            if phase <= e:
                pos = l + (r - l) * _ease((phase - s) / (e - s))
                break
        for idx in range(4):
            g = _glow(idx, pos, 0.55)
            col = _color_flow(primary, secondary, 1.0 - g)
            zones[idx + 1] = _scale(col, 0.22 + 0.78 * g)
    elif effect == "OrbitalEclipse":
        center = 1.5 + 1.5 * math.sin(angle)
        for idx in range(4):
            dist = abs(idx - center) / 3.0
            corona = math.exp(-3.0 * dist)
            col = _color_flow(secondary, primary, corona)
            zones[idx + 1] = _scale(col, 0.2 + 0.8 * corona)

    if reverse:
        return {1: zones[4], 2: zones[3], 3: zones[2], 4: zones[1]}
    return zones


def compute_audio_eq_bands(pcm_samples: list[float], sample_rate: int = 44100) -> tuple[int, int, int, int]:
    """Compute 4-band (Sub-Bass, Low-Mids, High-Mids, Treble) 0..255 levels for EQ 2.0."""
    if not pcm_samples:
        return (0, 0, 0, 0)
    try:
        import numpy as np  # type: ignore

        arr = np.asarray(pcm_samples, dtype=np.float32)
        if arr.size < 64:
            return (0, 0, 0, 0)
        windowed = arr * np.hanning(arr.size)
        spectrum = np.abs(np.fft.rfft(windowed))
        freqs = np.fft.rfftfreq(arr.size, d=1.0 / sample_rate)
        bands = ((20, 140), (140, 500), (500, 2500), (2500, 12000))
        out: list[int] = []
        for lo, hi in bands:
            mask = (freqs >= lo) & (freqs < hi)
            mag = float(np.mean(spectrum[mask])) if np.any(mask) else 0.0
            level = max(0, min(255, int(min(1.0, mag / 12.0) * 255)))
            out.append(level)
        return (out[0], out[1], out[2], out[3])
    except ImportError:
        rms = math.sqrt(sum(s * s for s in pcm_samples) / len(pcm_samples))
        lvl = max(0, min(255, int(min(1.0, rms * 3.0) * 255)))
        return (lvl, int(lvl * 0.8), int(lvl * 0.6), int(lvl * 0.4))


def save_user_preset(name: str, preset: dict[str, Any]) -> Path:
    ensure_directories()
    safe_name = "".join(c for c in name if c.isalnum() or c in ("-", "_", " ")).strip() or "custom"
    target = safe_resolve_within(PRESETS_DIR, f"{safe_name}.json")
    target.write_text(json.dumps(preset, indent=2) + "\n", encoding="utf-8")
    return target


def list_all_presets() -> dict[str, dict[str, Any]]:
    ensure_directories()
    merged = dict(BUILTIN_LIGHTING_PRESETS)
    for path in sorted(PRESETS_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            merged[data.get("name", path.stem)] = data
        except (OSError, json.JSONDecodeError):
            continue
    return merged
