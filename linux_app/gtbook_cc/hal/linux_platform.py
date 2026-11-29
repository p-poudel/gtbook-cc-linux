"""Linux desktop platform services: battery intelligence, refresh rate, brightness, Super-key lock, PPD, supergfxctl."""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

_ENV_CACHE: tuple[float, dict[str, str]] | None = None
_GRAPHICAL_KEYS = (
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "XDG_CURRENT_DESKTOP",
    "XDG_SESSION_TYPE",
    "DBUS_SESSION_BUS_ADDRESS",
    "HYPRLAND_INSTANCE_SIGNATURE",
    "SWAYSOCK",
    "XAUTHORITY",
)


def _graphical_env() -> dict[str, str]:
    """Build environment inheriting systemd user graphical session vars even from background services."""
    global _ENV_CACHE
    env = os.environ.copy()
    if all(env.get(k) for k in ("WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XDG_CURRENT_DESKTOP")):
        return env

    now = time.monotonic()
    cached_vars: dict[str, str] = {}
    if _ENV_CACHE is not None and (now - _ENV_CACHE[0]) < 5.0:
        cached_vars = _ENV_CACHE[1]
    else:
        if shutil.which("systemctl"):
            try:
                res = subprocess.run(
                    ["systemctl", "--user", "show-environment"],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=1.5,
                )
                if res.returncode == 0:
                    for line in res.stdout.splitlines():
                        if "=" in line:
                            k, v = line.split("=", 1)
                            if k in _GRAPHICAL_KEYS and v:
                                cached_vars[k] = v
            except (OSError, subprocess.TimeoutExpired):
                pass
        _ENV_CACHE = (now, cached_vars)

    for k, v in cached_vars.items():
        if not env.get(k):
            env[k] = v

    uid = os.getuid()
    runtime_dir = Path(env.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}")
    if not env.get("DBUS_SESSION_BUS_ADDRESS") and (runtime_dir / "bus").exists():
        env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime_dir / 'bus'}"
    if not env.get("WAYLAND_DISPLAY") and runtime_dir.is_dir():
        wl_sockets = sorted(
            p.name for p in runtime_dir.glob("wayland-*") if not p.name.endswith(".lock")
        )
        if wl_sockets:
            env["WAYLAND_DISPLAY"] = wl_sockets[0]
    if not env.get("DISPLAY"):
        x_socks = sorted(Path("/tmp/.X11-unix").glob("X*")) if Path("/tmp/.X11-unix").is_dir() else []
        if x_socks:
            env["DISPLAY"] = f":{x_socks[0].name[1:]}"
    return env


def _run_status(cmd: list[str], timeout: float = 4.0) -> tuple[bool, str, str]:
    try:
        res = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=_graphical_env(),
        )
        return res.returncode == 0, res.stdout.strip(), res.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, "", str(exc)


def _run(cmd: list[str], timeout: float = 4.0) -> str | None:
    ok, out, _err = _run_status(cmd, timeout=timeout)
    return out if ok else None


def read_battery_intelligence() -> dict[str, Any]:
    """Read live Linux battery power, capacity, health, wear, and cycle metrics from sysfs."""
    ac_online = True
    for ac_dir in sorted(glob.glob("/sys/class/power_supply/AC*")) + sorted(
        glob.glob("/sys/class/power_supply/ADP*")
    ):
        online_file = Path(ac_dir) / "online"
        if online_file.exists():
            try:
                ac_online = online_file.read_text(encoding="ascii").strip() == "1"
                break
            except OSError:
                pass

    bat_dirs = sorted(glob.glob("/sys/class/power_supply/BAT*"))
    if not bat_dirs:
        return {
            "present": False,
            "ac_online": ac_online,
            "level_pct": 100,
            "status": "AC Only" if ac_online else "Unknown",
            "voltage_v": 0.0,
            "power_watts": 0.0,
            "health_pct": 100.0,
            "wear_pct": 0.0,
            "full_wh": 0.0,
            "design_wh": 0.0,
            "cycles": None,
            "charge_threshold": None,
        }

    bat = Path(bat_dirs[0])

    def _read_int(name: str) -> int | None:
        p = bat / name
        if not p.exists():
            return None
        try:
            return int(p.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            return None

    def _read_str(name: str, default: str = "Unknown") -> str:
        p = bat / name
        if not p.exists():
            return default
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError:
            return default

    status = _read_str("status")
    capacity = _read_int("capacity") or 0
    voltage_uv = _read_int("voltage_now") or 0
    power_uw = _read_int("power_now")
    current_ua = _read_int("current_now")
    energy_full = _read_int("energy_full") or _read_int("charge_full") or 0
    energy_design = _read_int("energy_full_design") or _read_int("charge_full_design") or 0
    cycles = _read_int("cycle_count")
    threshold = _read_int("charge_control_end_threshold")

    # Convert charge_full (uAh) -> uWh if energy_full is absent
    if not (bat / "energy_full").exists() and voltage_uv > 0 and energy_full > 0:
        energy_full = int((energy_full * voltage_uv) / 1_000_000)
        energy_design = int((energy_design * voltage_uv) / 1_000_000)

    watts = 0.0
    if power_uw is not None:
        watts = round(power_uw / 1_000_000.0, 2)
    elif current_ua is not None and voltage_uv > 0:
        watts = round((current_ua * voltage_uv) / 1e12, 2)

    if status.lower() == "discharging" and watts > 0:
        watts = -watts

    health_pct = 100.0
    if energy_design > 0 and energy_full > 0:
        health_pct = round(min(120.0, (energy_full / energy_design) * 100.0), 1)
    wear_pct = max(0.0, round(100.0 - health_pct, 1))

    return {
        "present": True,
        "ac_online": ac_online,
        "level_pct": max(0, min(100, capacity)),
        "status": status,
        "voltage_v": round(voltage_uv / 1_000_000.0, 2),
        "power_watts": watts,
        "health_pct": health_pct,
        "wear_pct": wear_pct,
        "full_wh": round(energy_full / 1_000_000.0, 1),
        "design_wh": round(energy_design / 1_000_000.0, 1),
        "cycles": cycles,
        "charge_threshold": threshold,
    }


def get_power_profile() -> str | None:
    if not shutil.which("powerprofilesctl"):
        return None
    return _run(["powerprofilesctl", "get"])


def set_power_profile(mode: str) -> bool:
    if not shutil.which("powerprofilesctl"):
        return False
    mapping = {
        "quiet": "power-saver",
        "office": "power-saver",
        "balanced": "balanced",
        "gaming": "performance",
        "performance": "performance",
    }
    target = mapping.get(mode.lower(), mode)
    return _run(["powerprofilesctl", "set", target]) is not None


def get_brightness_percent() -> int | None:
    if shutil.which("brightnessctl"):
        cur = _run(["brightnessctl", "g"])
        mx = _run(["brightnessctl", "m"])
        if cur and mx:
            try:
                return round((int(cur) / int(mx)) * 100)
            except (ValueError, ZeroDivisionError):
                pass
    for bl in sorted(glob.glob("/sys/class/backlight/*")):
        try:
            cur = int((Path(bl) / "brightness").read_text().strip())
            mx = int((Path(bl) / "max_brightness").read_text().strip())
            return round((cur / mx) * 100)
        except (OSError, ValueError, ZeroDivisionError):
            continue
    return None


def set_brightness_percent(pct: int) -> bool:
    pct = max(1, min(100, int(pct)))
    if shutil.which("brightnessctl"):
        return _run(["brightnessctl", "s", f"{pct}%"]) is not None
    return False


def strip_ansi(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)


def _pick_output_priority(names: list[str]) -> list[str]:
    edp = [n for n in names if n.lower().startswith(("edp", "lvds"))]
    others = [n for n in names if n not in edp]
    return edp + others


def parse_xrandr_output(out: str, target_hz: int) -> tuple[str, str, str] | None:
    """Parse xrandr --query into (output_name, WxH, exact_rate_str) preferring internal eDP panel."""
    blocks: dict[str, list[str]] = {}
    cur_out: str | None = None
    for line in out.splitlines():
        if not line.startswith((" ", "\t")):
            m = re.match(r"^(\S+)\s+connected\b", line)
            cur_out = m.group(1) if m else None
            if cur_out:
                blocks.setdefault(cur_out, [])
        elif cur_out:
            blocks[cur_out].append(line)

    for out_name in _pick_output_priority(list(blocks.keys())):
        lines = blocks[out_name]
        chosen_line = next((ln for ln in lines if "*" in ln), None)
        if chosen_line is None:
            chosen_line = next((ln for ln in lines if "+" in ln), None)
        if chosen_line is None and lines:
            chosen_line = lines[0]
        if not chosen_line:
            continue
        res_m = re.match(r"^\s*(\d+x\d+)\s+(.*)$", chosen_line)
        if not res_m:
            continue
        res_str, rest = res_m.group(1), res_m.group(2)
        rate_tokens = re.findall(r"(\d+\.\d+|\b\d{2,3}\b)", rest)
        if not rate_tokens:
            continue
        best_rate = min(rate_tokens, key=lambda r: abs(float(r) - target_hz))
        return out_name, res_str, best_rate
    return None


def parse_kscreen_output(out: str, target_hz: int) -> tuple[str, str] | None:
    """Parse ANSI-colored `kscreen-doctor -o` output into (output_name, mode_id)."""
    clean = strip_ansi(out)
    sections = re.split(r"(?=^Output:\s+\d+\s+)", clean, flags=re.M)
    candidates: dict[str, str] = {}
    for sec in sections:
        hdr = re.match(r"^Output:\s+\d+\s+(\S+)", sec)
        if hdr:
            candidates[hdr.group(1)] = sec

    for out_name in _pick_output_priority(list(candidates.keys())):
        sec = candidates[out_name]
        if "disabled" in sec.lower() and "enabled" not in sec.lower():
            continue
        modes = re.findall(r"(\d+):(\d+x\d+)@(\d+(?:\.\d+)?)([^\s]*)", sec)
        if not modes:
            continue
        cur_mode = next((m for m in modes if "*" in m[3]), modes[0])
        active_res = cur_mode[1]
        same_res = [m for m in modes if m[1] == active_res]
        if not same_res:
            same_res = modes
        best = min(same_res, key=lambda m: abs(float(m[2]) - target_hz))
        return out_name, best[0]
    return None


def parse_wlr_randr_output(out: str, target_hz: int) -> tuple[str, str] | None:
    """Parse `wlr-randr` output into (output_name, WxH@Hz) matching current panel resolution."""
    blocks: dict[str, list[str]] = {}
    cur_out: str | None = None
    for line in out.splitlines():
        if line and not line.startswith((" ", "\t")):
            cur_out = line.split()[0]
            blocks.setdefault(cur_out, [])
        elif cur_out:
            blocks[cur_out].append(line)

    for out_name in _pick_output_priority(list(blocks.keys())):
        modes: list[tuple[str, str, bool]] = []
        for ln in blocks[out_name]:
            m = re.search(r"(\d+x\d+)\s+px,\s+(\d+(?:\.\d+)?)\s+Hz(.*)$", ln)
            if m:
                modes.append((m.group(1), m.group(2), "current" in m.group(3)))
        if not modes:
            continue
        cur = next((m for m in modes if m[2]), modes[0])
        same_res = [m for m in modes if m[0] == cur[0]] or modes
        best = min(same_res, key=lambda m: abs(float(m[1]) - target_hz))
        return out_name, f"{best[0]}@{best[1]}Hz"
    return None


def select_mutter_mode_and_monitors(
    state: tuple[Any, ...], target_hz: int
) -> tuple[int, list[Any], float] | None:
    """
    Pure helper for org.gnome.Mutter.DisplayConfig.GetCurrentState tuple.
    Returns (serial, logical_monitors_payload, chosen_hz).
    """
    serial, monitors, logical_monitors, _props = state
    by_connector: dict[str, tuple[str, list[tuple[Any, ...]]]] = {}
    current_mode_by_conn: dict[str, str] = {}
    current_dims_by_conn: dict[str, tuple[int, int]] = {}

    for spec, modes, _mprops in monitors:
        conn = str(spec[0])
        by_connector[conn] = (conn, modes)
        for mode in modes:
            mode_id, w, h, _hz, _pref_scale, _scales, mode_props = mode
            if mode_props.get("is-current"):
                current_mode_by_conn[conn] = str(mode_id)
                current_dims_by_conn[conn] = (int(w), int(h))
                break

    if not current_mode_by_conn:
        return None

    target_conn = _pick_output_priority(list(current_mode_by_conn.keys()))[0]
    tw, th = current_dims_by_conn[target_conn]
    _c, target_modes = by_connector[target_conn]
    same_res_modes = [m for m in target_modes if int(m[1]) == tw and int(m[2]) == th] or target_modes
    best_mode = min(same_res_modes, key=lambda m: abs(float(m[3]) - target_hz))
    best_mode_id = str(best_mode[0])
    chosen_hz = float(best_mode[3])

    new_logical: list[Any] = []
    for lx, ly, lscale, ltransform, lprimary, lspecs, _lprops in logical_monitors:
        mon_entries: list[tuple[str, str, dict[str, Any]]] = []
        for lspec in lspecs:
            conn = str(lspec[0])
            mode_id = best_mode_id if conn == target_conn else current_mode_by_conn.get(conn, "")
            if mode_id:
                mon_entries.append((conn, mode_id, {}))
        if mon_entries:
            new_logical.append(
                (int(lx), int(ly), float(lscale), int(ltransform), bool(lprimary), mon_entries)
            )
    if not new_logical:
        return None
    return int(serial), new_logical, chosen_hz


def _mutter_get_state() -> tuple[Any, ...] | None:
    try:
        from gi.repository import Gio  # type: ignore

        conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = conn.call_sync(
            "org.gnome.Mutter.DisplayConfig",
            "/org/gnome/Mutter/DisplayConfig",
            "org.gnome.Mutter.DisplayConfig",
            "GetCurrentState",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            1500,
            None,
        )
        return res.unpack()
    except Exception:
        return None


def _set_refresh_mutter_dbus(target_hz: int) -> tuple[bool, float | None, str]:
    state = _mutter_get_state()
    if state is None:
        return False, None, "Mutter DisplayConfig D-Bus unavailable"
    selected = select_mutter_mode_and_monitors(state, target_hz)
    if selected is None:
        return False, None, "No matching Mutter display mode found"
    serial, logical_payload, chosen_hz = selected
    try:
        from gi.repository import GLib, Gio  # type: ignore

        conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        # method=1 applies immediately without a 20s Keep Changes prompt
        args = GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, 1, logical_payload, {}))
        conn.call_sync(
            "org.gnome.Mutter.DisplayConfig",
            "/org/gnome/Mutter/DisplayConfig",
            "org.gnome.Mutter.DisplayConfig",
            "ApplyMonitorsConfig",
            args,
            None,
            Gio.DBusCallFlags.NONE,
            2500,
            None,
        )
        return True, chosen_hz, f"Applied {chosen_hz:.2f} Hz via Mutter D-Bus"
    except Exception as exc:
        return False, None, str(exc)


def parse_xrandr_current_hz(out: str) -> int | None:
    """Return active integer refresh rate from xrandr --query output (preferring eDP)."""
    blocks: dict[str, list[str]] = {}
    cur_out: str | None = None
    for line in out.splitlines():
        if not line.startswith((" ", "\t")):
            m = re.match(r"^(\S+)\s+connected\b", line)
            cur_out = m.group(1) if m else None
            if cur_out:
                blocks.setdefault(cur_out, [])
        elif cur_out:
            blocks[cur_out].append(line)
    for out_name in _pick_output_priority(list(blocks.keys())):
        for ln in blocks[out_name]:
            m = re.search(r"(\d+(?:\.\d+)?)\*", ln)
            if m:
                return int(round(float(m.group(1))))
    return None


def parse_kscreen_current_hz(out: str) -> int | None:
    """Return active integer refresh rate from ANSI-colored kscreen-doctor -o output."""
    clean = strip_ansi(out)
    sections = re.split(r"(?=^Output:\s+\d+\s+)", clean, flags=re.M)
    candidates: dict[str, str] = {}
    for sec in sections:
        hdr = re.match(r"^Output:\s+\d+\s+(\S+)", sec)
        if hdr:
            candidates[hdr.group(1)] = sec
    for out_name in _pick_output_priority(list(candidates.keys())):
        sec = candidates[out_name]
        m = re.search(r"\d+:\d+x\d+@(\d+(?:\.\d+)?)[^\s]*\*", sec)
        if m:
            return int(round(float(m.group(1))))
    return None


def parse_wlr_current_hz(out: str) -> int | None:
    """Return active integer refresh rate from wlr-randr output."""
    blocks: dict[str, list[str]] = {}
    cur_out: str | None = None
    for line in out.splitlines():
        if line and not line.startswith((" ", "\t")):
            cur_out = line.split()[0]
            blocks.setdefault(cur_out, [])
        elif cur_out:
            blocks[cur_out].append(line)
    for out_name in _pick_output_priority(list(blocks.keys())):
        for ln in blocks[out_name]:
            m = re.search(r"\d+x\d+\s+px,\s+(\d+(?:\.\d+)?)\s+Hz(.*)$", ln)
            if m and "current" in m.group(2):
                return int(round(float(m.group(1))))
    return None


def parse_mutter_current_hz(state: tuple[Any, ...]) -> int | None:
    """Return active integer refresh rate from Mutter GetCurrentState tuple."""
    _serial, monitors, _logical, _props = state
    by_conn = {str(m[0][0]): m[1] for m in monitors}
    for conn in _pick_output_priority(list(by_conn.keys())):
        for mode in by_conn[conn]:
            if mode[6].get("is-current"):
                return int(round(float(mode[3])))
    return None


def get_current_refresh_rate() -> int | None:
    """Detect the panel's live active refresh rate from the desktop compositor."""
    env = _graphical_env()
    is_wayland = bool(env.get("WAYLAND_DISPLAY")) or env.get("XDG_SESSION_TYPE", "").lower() == "wayland"

    state = _mutter_get_state()
    if state is not None:
        hz = parse_mutter_current_hz(state)
        if hz is not None:
            return hz

    if shutil.which("kscreen-doctor"):
        out = _run(["kscreen-doctor", "-o"])
        if out:
            hz = parse_kscreen_current_hz(out)
            if hz is not None:
                return hz

    if env.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
        out = _run(["hyprctl", "monitors", "-j"])
        if out:
            try:
                monitors = json.loads(out)
                names = _pick_output_priority([str(m.get("name", "")) for m in monitors if m.get("name")])
                if names:
                    mon = next(m for m in monitors if m.get("name") == names[0])
                    if "refreshRate" in mon:
                        return int(round(float(mon["refreshRate"])))
            except Exception:
                pass

    if shutil.which("wlr-randr"):
        out = _run(["wlr-randr"])
        if out:
            hz = parse_wlr_current_hz(out)
            if hz is not None:
                return hz

    if shutil.which("xrandr") and env.get("DISPLAY"):
        out = _run(["xrandr", "--query"])
        if out and (not is_wayland or "xwayland" not in out.lower()):
            hz = parse_xrandr_current_hz(out)
            if hz is not None:
                return hz

    return None


def get_supported_refresh_rates() -> list[int]:
    rates: set[int] = set()
    state = _mutter_get_state()
    if state is not None:
        _serial, monitors, _logical, _props = state
        conns = _pick_output_priority([str(m[0][0]) for m in monitors])
        if conns:
            target = conns[0]
            for spec, modes, _mp in monitors:
                if str(spec[0]) == target:
                    cur = next((m for m in modes if m[6].get("is-current")), None)
                    for m in modes:
                        if cur is None or (int(m[1]) == int(cur[1]) and int(m[2]) == int(cur[2])):
                            hz = int(round(float(m[3])))
                            if 40 <= hz <= 360:
                                rates.add(hz)
                    if rates:
                        return sorted(rates)

    if shutil.which("kscreen-doctor"):
        out = _run(["kscreen-doctor", "-o"])
        if out:
            for m in re.finditer(r"@(\d+(?:\.\d+)?)", strip_ansi(out)):
                hz = int(round(float(m.group(1))))
                if 40 <= hz <= 360:
                    rates.add(hz)
            if rates:
                return sorted(rates)

    if shutil.which("wlr-randr"):
        out = _run(["wlr-randr"])
        if out:
            for m in re.finditer(r"(\d+(?:\.\d+)?)\s+Hz", out):
                hz = int(round(float(m.group(1))))
                if 40 <= hz <= 360:
                    rates.add(hz)
            if rates:
                return sorted(rates)

    if shutil.which("xrandr") and _graphical_env().get("DISPLAY"):
        out = _run(["xrandr", "--query"])
        if out:
            for m in re.finditer(r"(\d+\.\d+)\s*\*?\+?", out):
                hz = int(round(float(m.group(1))))
                if 40 <= hz <= 360:
                    rates.add(hz)
            if rates:
                return sorted(rates)
    return [60, 120]


def set_display_refresh_rate_detailed(target_hz: int) -> dict[str, Any]:
    """Switch active panel refresh rate across GNOME Wayland, KDE Plasma, Hyprland, wlroots, and X11."""
    target_hz = int(target_hz)
    env = _graphical_env()
    is_wayland = bool(env.get("WAYLAND_DISPLAY")) or env.get("XDG_SESSION_TYPE", "").lower() == "wayland"
    errors: list[str] = []

    # 1. GNOME Wayland via native org.gnome.Mutter.DisplayConfig D-Bus
    ok_mutter, chosen_hz, detail_mutter = _set_refresh_mutter_dbus(target_hz)
    if ok_mutter:
        return {
            "hz": target_hz,
            "actual_hz": round(chosen_hz or target_hz, 2),
            "applied": True,
            "method": "mutter-dbus",
            "detail": detail_mutter,
        }
    errors.append(f"mutter-dbus: {detail_mutter}")

    # 1b. Optional gnome-randr CLI fallback
    if shutil.which("gnome-randr"):
        out = _run(["gnome-randr", "query"])
        if out:
            for conn in _pick_output_priority(re.findall(r"^(\S+)\s+connected", out, re.M)):
                ok, _so, se = _run_status(["gnome-randr", "modify", conn, "--rate", str(target_hz)])
                if ok:
                    return {
                        "hz": target_hz,
                        "actual_hz": target_hz,
                        "applied": True,
                        "method": "gnome-randr",
                        "detail": f"Applied {target_hz} Hz on {conn}",
                    }
                errors.append(f"gnome-randr: {se or 'failed'}")

    # 2. KDE Plasma Wayland / X11 via kscreen-doctor
    if shutil.which("kscreen-doctor"):
        out = _run(["kscreen-doctor", "-o"])
        if out:
            parsed = parse_kscreen_output(out, target_hz)
            if parsed:
                out_name, mode_id = parsed
                ok, _so, se = _run_status(["kscreen-doctor", f"output.{out_name}.mode.{mode_id}"])
                if ok:
                    return {
                        "hz": target_hz,
                        "actual_hz": target_hz,
                        "applied": True,
                        "method": "kscreen-doctor",
                        "detail": f"Applied mode {mode_id} on {out_name}",
                    }
                errors.append(f"kscreen-doctor: {se or 'failed'}")

    # 3. Hyprland via hyprctl
    if env.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
        out = _run(["hyprctl", "monitors", "-j"])
        if out:
            try:
                monitors = json.loads(out)
                mon_names = _pick_output_priority([str(m.get("name", "")) for m in monitors if m.get("name")])
                if mon_names:
                    mon = next(m for m in monitors if m.get("name") == mon_names[0])
                    spec = (
                        f"{mon['name']},{mon['width']}x{mon['height']}@{target_hz},"
                        f"{mon.get('x', 0)}x{mon.get('y', 0)},{mon.get('scale', 1)}"
                    )
                    ok, _so, se = _run_status(["hyprctl", "keyword", "monitor", spec])
                    if ok:
                        return {
                            "hz": target_hz,
                            "actual_hz": target_hz,
                            "applied": True,
                            "method": "hyprctl",
                            "detail": f"Applied {spec}",
                        }
                    errors.append(f"hyprctl: {se or 'failed'}")
            except Exception as exc:
                errors.append(f"hyprctl: {exc}")

    # 4. wlroots Wayland (Sway / Labwc / Wayfire) via wlr-randr
    if shutil.which("wlr-randr"):
        out = _run(["wlr-randr"])
        if out:
            parsed = parse_wlr_randr_output(out, target_hz)
            if parsed:
                out_name, mode_arg = parsed
                ok, _so, se = _run_status(["wlr-randr", "--output", out_name, "--mode", mode_arg])
                if ok:
                    return {
                        "hz": target_hz,
                        "actual_hz": target_hz,
                        "applied": True,
                        "method": "wlr-randr",
                        "detail": f"Applied {mode_arg} on {out_name}",
                    }
                errors.append(f"wlr-randr: {se or 'failed'}")

    # 5. X11 via xrandr (or non-XWayland display)
    if shutil.which("xrandr") and env.get("DISPLAY"):
        out = _run(["xrandr", "--query"])
        if out and (not is_wayland or "xwayland" not in out.lower()):
            parsed = parse_xrandr_output(out, target_hz)
            if parsed:
                out_name, res_str, rate_str = parsed
                ok, _so, se = _run_status(
                    ["xrandr", "--output", out_name, "--mode", res_str, "--rate", rate_str]
                )
                if ok:
                    return {
                        "hz": target_hz,
                        "actual_hz": float(rate_str),
                        "applied": True,
                        "method": "xrandr",
                        "detail": f"Applied {res_str} @ {rate_str} Hz on {out_name}",
                    }
                errors.append(f"xrandr: {se or 'failed'}")

    return {
        "hz": target_hz,
        "actual_hz": None,
        "applied": False,
        "method": "none",
        "detail": "; ".join(errors) if errors else "No compatible display compositor backend available",
    }


def set_display_refresh_rate(target_hz: int) -> bool:
    return bool(set_display_refresh_rate_detailed(target_hz).get("applied"))


def set_super_key_locked_detailed(locked: bool, uinput_grab_active: bool = False) -> dict[str, Any]:
    """
    Lock or restore the Super/Windows key across Linux compositors:
      1. Kernel evdev/uinput grab in gtbook-ccd (universal: GNOME, KDE, Hyprland, Sway, X11, Proton)
      2. GNOME / Ubuntu / Cinnamon / Budgie Mutter overlay-key (using empty string '', NOT \"''\")
      3. KDE Plasma KWin ModifierOnlyShortcuts
      4. X11 xmodmap (keycode 133/134)
    """
    env = _graphical_env()
    desktop = env.get("XDG_CURRENT_DESKTOP", "").lower()
    is_wayland = bool(env.get("WAYLAND_DISPLAY")) or env.get("XDG_SESSION_TYPE", "").lower() == "wayland"
    methods: list[str] = []

    if uinput_grab_active:
        methods.append("uinput-evdev")

    is_gnome_family = any(d in desktop for d in ("gnome", "ubuntu", "pop", "budgie", "cinnamon"))
    is_kde = "kde" in desktop or "plasma" in desktop

    # GNOME Mutter overlay-key (important: pass empty string "", NEVER literal "''")
    if shutil.which("gsettings") and (is_gnome_family or (not desktop and _mutter_get_state() is not None)):
        if _run(["gsettings", "get", "org.gnome.mutter", "overlay-key"]) is not None:
            cmd = (
                ["gsettings", "set", "org.gnome.mutter", "overlay-key", ""]
                if locked
                else ["gsettings", "reset", "org.gnome.mutter", "overlay-key"]
            )
            if _run(cmd) is not None:
                methods.append("gnome-mutter")

    # KDE Plasma KWin ModifierOnlyShortcuts
    kwrite = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
    if kwrite and (is_kde or not desktop):
        cmd = (
            [kwrite, "--file", "kwinrc", "--group", "ModifierOnlyShortcuts", "--key", "Meta", ""]
            if locked
            else [kwrite, "--file", "kwinrc", "--group", "ModifierOnlyShortcuts", "--key", "Meta", "--delete"]
        )
        if _run(cmd) is not None:
            reconf = shutil.which("qdbus6") or shutil.which("qdbus")
            if reconf:
                _run([reconf, "org.kde.KWin", "/KWin", "reconfigure"])
            elif shutil.which("gdbus"):
                _run(
                    [
                        "gdbus",
                        "call",
                        "--session",
                        "--dest",
                        "org.kde.KWin",
                        "--object-path",
                        "/KWin",
                        "--method",
                        "org.kde.KWin.reconfigure",
                    ]
                )
            methods.append("kde-kwin")

    # X11 xmodmap (non-Wayland sessions)
    if shutil.which("xmodmap") and env.get("DISPLAY") and not is_wayland:
        expr1 = "keycode 133 =" if locked else "keycode 133 = Super_L"
        expr2 = "keycode 134 =" if locked else "keycode 134 = Super_R"
        ok1, _o, _e = _run_status(["xmodmap", "-e", expr1])
        ok2, _o2, _e2 = _run_status(["xmodmap", "-e", expr2])
        if ok1 or ok2:
            methods.append("xmodmap")

    return {
        "locked": locked,
        "applied": bool(methods),
        "methods": methods,
        "method": "+".join(methods) if methods else "none",
        "detail": (
            f"{'Locked' if locked else 'Restored'} via {', '.join(methods)}"
            if methods
            else "Grant /dev/uinput access (sudo ./scripts/install.sh) or run under GNOME/KDE/X11"
        ),
    }


def set_super_key_locked(locked: bool, uinput_grab_active: bool = False) -> bool:
    return bool(set_super_key_locked_detailed(locked, uinput_grab_active=uinput_grab_active).get("applied"))


def read_nvidia_telemetry() -> dict[str, Any]:
    if not shutil.which("nvidia-smi"):
        return {}
    out = _run(
        [
            "nvidia-smi",
            "--query-gpu=temperature.gpu,utilization.gpu,clocks.gr,power.draw",
            "--format=csv,noheader,nounits",
        ],
        timeout=2.0,
    )
    if not out:
        return {}
    parts = [p.strip() for p in out.splitlines()[0].split(",")]
    if len(parts) < 4:
        return {}
    res: dict[str, Any] = {}
    for key, idx in (("gpu_temp", 0), ("gpu_usage", 1), ("gpu_clock_mhz", 2), ("gpu_power_w", 3)):
        try:
            res[key] = float(parts[idx])
        except ValueError:
            pass
    return res


def _gsettings_get(schema: str, key: str) -> str | None:
    if not shutil.which("gsettings"):
        return None
    return _run(["gsettings", "get", schema, key])


def _gsettings_set(schema: str, key: str, value: str) -> bool:
    if not shutil.which("gsettings"):
        return False
    return _run(["gsettings", "set", schema, key, value]) is not None


def _gsettings_reset(schema: str, key: str) -> bool:
    if not shutil.which("gsettings"):
        return False
    return _run(["gsettings", "reset", schema, key]) is not None


def apply_os_lock_key_guard(suppress_screensaver_key: bool, suppress_super_l: bool = False) -> dict[str, bool]:
    """
    Immediately prevent GNOME Settings Daemon from locking session / blanking display
    on XF86ScreenSaver (KEY_COFFEE = 152) or firmware Super+L macro without needing root.
    """
    schema = "org.gnome.settings-daemon.plugins.media-keys"
    result = {"screensaver_static_suppressed": False, "super_l_suppressed": False}
    if not shutil.which("gsettings"):
        return result

    if _gsettings_get(schema, "screensaver-static") is not None:
        if suppress_screensaver_key:
            result["screensaver_static_suppressed"] = _gsettings_set(schema, "screensaver-static", "[]")
        else:
            _gsettings_reset(schema, "screensaver-static")

    if _gsettings_get(schema, "screensaver") is not None:
        if suppress_screensaver_key and suppress_super_l:
            result["super_l_suppressed"] = _gsettings_set(schema, "screensaver", "[]")
        else:
            # Restore default Super+L if we cleared it previously
            cur = _gsettings_get(schema, "screensaver")
            if cur in ("@as []", "[]"):
                _gsettings_reset(schema, "screensaver")

    return result


class LogindKeyInhibitor:
    """Blocks systemd-logind sleep/suspend/power hardware key actions when extra keys emit those keycodes."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen[bytes] | None = None

    def sync(self, active: bool) -> None:
        if active:
            if self._proc is not None and self._proc.poll() is None:
                return
            if not shutil.which("systemd-inhibit"):
                return
            try:
                self._proc = subprocess.Popen(
                    [
                        "systemd-inhibit",
                        "--what=handle-power-key:handle-suspend-key:handle-hibernate-key",
                        "--who=gtbook-ccd",
                        "--why=Extra hardware key mapped in GT Book Control Center",
                        "--mode=block",
                        "sleep",
                        "infinity",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            except OSError:
                self._proc = None
        else:
            if self._proc is not None:
                if self._proc.poll() is None:
                    self._proc.terminate()
                self._proc = None

