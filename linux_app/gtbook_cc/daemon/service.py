"""Background daemon (gtbook-ccd) coordinating thermals, lighting, power, games, hotkeys, plugins, and sleep hooks."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from gtbook_cc.config import AppConfig, default_extra_keys
from gtbook_cc.daemon.ipc import IpcServer
from gtbook_cc.engines.fan_curve import FanCurveGovernor
from gtbook_cc.engines.game_automation import (
    GameAutomationGovernor,
    GameProfile,
    list_candidate_user_processes,
)
from gtbook_cc.engines.lighting import CUSTOM_MOTION_EFFECTS, render_custom_motion
from gtbook_cc.engines.telemetry import TelemetryHistory
from gtbook_cc.hal.hotkeys import (
    EXTRA_KEY_ACTIONS,
    LinuxHotkeyListener,
    build_hwdb_remap_entry,
    discover_keyboard_event_devices,
)
from gtbook_cc.hal.linux_platform import (
    LogindKeyInhibitor,
    apply_os_lock_key_guard,
    get_current_refresh_rate,
    set_display_refresh_rate_detailed,
    set_power_profile,
    set_super_key_locked_detailed,
)
from gtbook_cc.hal.mecha_serial import MECHA_MODES
from gtbook_cc.hal.registry import HardwareFacade
from gtbook_cc.plugins.base import PluginContext
from gtbook_cc.plugins.manager import PluginManager
from gtbook_cc.security.encrypted_log import EncryptedDiagnosticLogger

MECHA_CYCLE_ORDER = ["always_on", "breath", "cover", "game"]
PERF_CYCLE_ORDER = ["quiet", "balanced", "gaming"]


class GTBookDaemon:
    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or AppConfig.load()
        self.facade = HardwareFacade()
        self.logger = EncryptedDiagnosticLogger()
        self.fan_governor = FanCurveGovernor()
        self.game_governor = GameAutomationGovernor(
            saved_profiles=self.config.game_profiles,
            initialized=self.config.game_profiles_initialized,
            legacy_custom_profiles=self.config.custom_game_profiles,
        )
        self.history = TelemetryHistory()

        ctx = PluginContext(config=self.config, facade=self.facade, logger=self.logger)
        self.plugins = PluginManager(ctx)
        self.plugins.discover()
        self.plugins.sync_enabled(self.config.enabled_plugins)

        self.hotkeys = LinuxHotkeyListener(
            get_bindings=lambda: self.config.extra_keys,
            on_action=self._on_hotkey_action,
            on_mode_direct=self._on_hotkey_mode,
            is_enabled=lambda: self.config.extra_keys_enabled,
            is_suppress_lock_keys=lambda: self.config.suppress_os_lock_keys,
            is_win_locked=lambda: self.config.win_key_lock,
        )
        self.logind_inhibitor = LogindKeyInhibitor()

        self.ipc = IpcServer(self.handle_command)
        self._stop_event = threading.Event()
        self._last_telemetry: dict[str, Any] = {}
        self._last_ac_state: bool | None = None
        self._last_hw_mode: str | None = None
        self._hw_mode_lock = threading.Lock()
        self._refresh_toggle_hz: int = 120
        self._last_hz_poll: tuple[float, int | None] = (0.0, None)
        self._last_refresh_status: dict[str, Any] = {}
        self._last_win_lock_status: dict[str, Any] = {}
        self._motion_step = 0
        self._sleep_proc: subprocess.Popen[str] | None = None

    def _sync_os_lock_guard(self, active: bool = True) -> None:
        enabled = active and self.config.extra_keys_enabled and self.config.suppress_os_lock_keys
        has_super_l = any(
            entry.get("trigger_type") == "combo" and entry.get("trigger_combo") in ("125+38", "126+38")
            for entry in self.config.extra_keys.values()
        )
        has_sleep_power = any(
            entry.get("trigger_type") == "keycode" and int(entry.get("trigger_code", -1)) in (116, 142, 205)
            for entry in self.config.extra_keys.values()
        )
        try:
            apply_os_lock_key_guard(enabled, suppress_super_l=has_super_l)
        except Exception:
            pass
        self.logind_inhibitor.sync(enabled and has_sleep_power)

    def start(self) -> None:
        # Cold-boot safety handshake: reset EC 0x41=0 so fans never stay locked at 100%
        try:
            self.facade.disarm_manual_fan()
        except Exception:
            pass

        self.apply_initial_config()
        self.ipc.start()
        self.hotkeys.start()
        self._sync_os_lock_guard(True)
        if self.config.win_key_lock:
            self._last_win_lock_status = set_super_key_locked_detailed(
                True, uinput_grab_active=self.hotkeys.grab_active
            )
        self.logger.info(
            "daemon",
            "started",
            cipher=self.logger.cipher_backend,
            plugins=len(self.config.enabled_plugins),
            hotkey_devices=len(discover_keyboard_event_devices()),
        )

        threading.Thread(target=self._poll_loop, daemon=True).start()
        threading.Thread(target=self._motion_loop, daemon=True).start()
        threading.Thread(target=self._sleep_watch_loop, daemon=True).start()
        threading.Thread(target=self._ec_hotkey_watch_loop, daemon=True).start()

    def stop(self) -> None:
        self._stop_event.set()
        self.hotkeys.stop()
        self._sync_os_lock_guard(False)
        if self.config.win_key_lock:
            try:
                set_super_key_locked_detailed(False, uinput_grab_active=False)
            except Exception:
                pass
        if self._sleep_proc and self._sleep_proc.poll() is None:
            self._sleep_proc.terminate()
        try:
            self.facade.disarm_manual_fan()
        except Exception:
            pass
        self.ipc.stop()
        self.logger.info("daemon", "stopped")

    def apply_initial_config(self) -> None:
        try:
            self.facade.set_system_mode(self.config.performance_mode)
            set_power_profile(self.config.performance_mode)
            with self._hw_mode_lock:
                self._last_hw_mode = self.config.performance_mode
        except Exception as exc:
            self.logger.warn("daemon", "init_mode_failed", error=str(exc))

        try:
            self.facade.set_gpu_mode(self.config.gpu_mode)
            self.facade.set_usb_sleep_charging(self.config.usb_sleep_charging)
        except Exception:
            pass

        if self.config.fan_profile == "max":
            try:
                self.facade.set_full_fan(True)
            except Exception:
                pass
        elif self.config.fan_profile == "manual":
            try:
                self.facade.set_custom_fan_pwm(
                    self.config.manual_cpu_fan_pct, self.config.manual_gpu_fan_pct
                )
            except Exception:
                pass

        self._apply_lighting_from_config()

    def _apply_lighting_from_config(self) -> None:
        try:
            if self.config.keyboard_motion_effect == "none":
                zones = {
                    int(k): (int(v[0]), int(v[1]), int(v[2]))
                    for k, v in self.config.keyboard_zones.items()
                }
                if self.config.keyboard_mode in ("always", "static", "off"):
                    self.facade.set_keyboard_zones(zones, self.config.keyboard_brightness)
                else:
                    c = zones.get(1, (0, 220, 255))
                    self.facade.set_keyboard_effect(
                        self.config.keyboard_mode,
                        c[0],
                        c[1],
                        c[2],
                        self.config.keyboard_brightness,
                    )
        except Exception as exc:
            self.logger.warn("daemon", "keyboard_apply_failed", error=str(exc))

        try:
            mc = self.config.mecha_color
            self.facade.set_mecha_bar(
                enabled=self.config.mecha_enabled,
                mode=self.config.mecha_mode,
                r=int(mc[0]),
                g=int(mc[1]),
                b=int(mc[2]),
                brightness_pct=self.config.mecha_brightness_pct,
                speed=self.config.mecha_speed,
            )
        except Exception as exc:
            self.logger.warn("daemon", "mecha_apply_failed", error=str(exc))

    def _apply_mode_internal(self, mode: str, source: str) -> dict[str, Any]:
        mode = mode.lower()
        res = self.facade.set_system_mode(mode)
        set_power_profile(mode)
        with self._hw_mode_lock:
            self._last_hw_mode = mode
        self.config.performance_mode = mode
        self.config.save()
        self.plugins.dispatch("on_mode_change", mode)
        self.logger.info("control", "set_mode", mode=mode, source=source)
        return res

    def _on_hotkey_mode(self, mode: str, source: str) -> None:
        try:
            self._apply_mode_internal(mode, source)
        except Exception as exc:
            self.logger.warn("hotkeys", "mode_switch_failed", error=str(exc), source=source)

    def _on_hotkey_action(self, action: str, source: str) -> None:
        try:
            if action == "cycle_mode":
                cur = self.config.performance_mode
                idx = PERF_CYCLE_ORDER.index(cur) if cur in PERF_CYCLE_ORDER else -1
                nxt = PERF_CYCLE_ORDER[(idx + 1) % len(PERF_CYCLE_ORDER)]
                self._apply_mode_internal(nxt, source)
            elif action == "toggle_max_fan":
                self.handle_command("toggle_max_fan", {})
                self.logger.info("hotkeys", "toggle_max_fan", source=source, profile=self.config.fan_profile)
            elif action == "open_gui":
                self._launch_gui()
                self.logger.info("hotkeys", "open_gui", source=source)
            elif action == "toggle_mecha":
                self.handle_command("toggle_mecha", {})
                self.logger.info("hotkeys", "toggle_mecha", source=source)
            elif action == "cycle_mecha":
                self.handle_command("cycle_mecha", {})
                self.logger.info("hotkeys", "cycle_mecha", source=source)
            elif action == "toggle_refresh_hz":
                next_hz = 60 if self._refresh_toggle_hz == 120 else 120
                res = self.handle_command("set_refresh_hz", {"hz": next_hz})
                self.logger.info("hotkeys", "toggle_refresh_hz", source=source, **res)
            elif action == "toggle_win_lock":
                self.handle_command("set_win_lock", {"locked": not self.config.win_key_lock})
                self.logger.info("hotkeys", "toggle_win_lock", source=source)
        except Exception as exc:
            self.logger.warn("hotkeys", "action_failed", action=action, error=str(exc))

    def _launch_gui(self) -> None:
        exe = shutil.which("gtbook-cc-gui")
        cmd = [exe] if exe else [sys.executable, "-m", "gtbook_cc.ui.application"]
        subprocess.Popen(cmd, start_new_session=True)

    def _ec_hotkey_watch_loop(self) -> None:
        """Poll EC 0x40 when hardware is active to detect firmware-wired performance key presses."""
        while not self._stop_event.is_set():
            try:
                hw_mode, sim = self.facade.get_system_mode()
                if not sim:
                    with self._hw_mode_lock:
                        prev = self._last_hw_mode
                    if prev is not None and hw_mode != prev:
                        # 50ms debounce to confirm stable hardware EC toggle
                        time.sleep(0.05)
                        hw_mode_2, sim_2 = self.facade.get_system_mode()
                        if not sim_2 and hw_mode_2 == hw_mode:
                            with self._hw_mode_lock:
                                self._last_hw_mode = hw_mode
                            self.config.performance_mode = hw_mode
                            self.config.save()
                            set_power_profile(hw_mode)
                            self.facade.notify_keyboard_mode(hw_mode)
                            self.plugins.dispatch("on_mode_change", hw_mode)
                            self.logger.info("hotkeys", "ec_hw_mode_sync", mode=hw_mode)
                    elif prev is None:
                        with self._hw_mode_lock:
                            self._last_hw_mode = hw_mode
            except Exception:
                pass
            self._stop_event.wait(0.35)

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                snap = self.facade.collect_telemetry()
                self._last_telemetry = snap
                bat = snap.get("battery", {})
                self.history.push(
                    cpu_temp=snap.get("cpu_temp", 0.0),
                    gpu_temp=snap.get("gpu_temp", 0.0),
                    cpu_fan_rpm=snap.get("cpu_fan_rpm", 0),
                    gpu_fan_rpm=snap.get("gpu_fan_rpm", 0),
                    battery_watts=bat.get("power_watts", 0.0),
                )

                # AC / Battery transition hook
                ac_online = bool(bat.get("ac_online", True))
                if self._last_ac_state is None:
                    self._last_ac_state = ac_online
                elif ac_online != self._last_ac_state:
                    self._last_ac_state = ac_online
                    self.plugins.dispatch("on_power_source_change", ac_online)

                # Fan curve governor evaluation
                decision = self.fan_governor.evaluate(
                    cpu_temp=snap.get("cpu_temp"),
                    gpu_temp=snap.get("gpu_temp"),
                    profile=self.config.fan_profile,
                    custom_points=self.config.custom_fan_curve,
                )
                if decision.apply_pwm:
                    if decision.oem_auto:
                        self.facade.disarm_manual_fan()
                    elif decision.full_fan:
                        self.facade.set_full_fan(True)
                    else:
                        self.facade.set_custom_fan_pwm(decision.cpu_pct, decision.gpu_pct)
                elif self.config.fan_profile == "max" and not snap.get("fan_full", True):
                    # Re-assert full fan only if EC cleared 0x41 during a power transition
                    self.facade.set_full_fan(True)

                # Autonomous Game Automation
                if self.config.game_automation_enabled:
                    cur_state = {
                        "performance_mode": self.config.performance_mode,
                        "fan_profile": self.config.fan_profile,
                        "win_key_lock": self.config.win_key_lock,
                    }
                    evt, payload = self.game_governor.poll(current_state=cur_state)
                    if evt == "started" and isinstance(payload, GameProfile):
                        self.logger.info("game_auto", "game_started", game=payload.display_name)
                        self._apply_mode_internal(payload.power_mode, "game_auto")
                        self.config.fan_profile = payload.fan_profile
                        self.fan_governor.reset()
                        if payload.fan_profile == "max":
                            self.facade.set_full_fan(True)
                        elif payload.fan_profile == "oem_auto":
                            self.facade.disarm_manual_fan()
                        set_display_refresh_rate_detailed(payload.target_refresh_hz)
                        if payload.win_key_lock:
                            set_super_key_locked_detailed(True, uinput_grab_active=self.hotkeys.grab_active)
                            self.config.win_key_lock = True
                        self.plugins.dispatch("on_game_start", payload.display_name)
                    elif evt == "stopped" and isinstance(payload, dict):
                        self.logger.info("game_auto", "game_stopped_restore")
                        self._apply_mode_internal(payload.get("performance_mode", "balanced"), "game_auto_restore")
                        restored_fan = payload.get("fan_profile", "oem_auto")
                        self.config.fan_profile = restored_fan
                        self.fan_governor.reset()
                        if restored_fan == "max":
                            self.facade.set_full_fan(True)
                        elif restored_fan == "oem_auto":
                            self.facade.disarm_manual_fan()
                        restored_win = bool(payload.get("win_key_lock", False))
                        set_super_key_locked_detailed(restored_win, uinput_grab_active=self.hotkeys.grab_active)
                        self.config.win_key_lock = restored_win
                        self.plugins.dispatch("on_game_stop")

                self.plugins.dispatch("on_telemetry", snap)
            except Exception as exc:
                self.logger.error("daemon", "poll_error", error=str(exc))

            self._stop_event.wait(max(0.5, self.config.poll_interval_sec))

    def _motion_loop(self) -> None:
        while not self._stop_event.is_set():
            effect = self.config.keyboard_motion_effect
            if effect in CUSTOM_MOTION_EFFECTS:
                try:
                    c1 = self.config.keyboard_zones.get("1", [0, 220, 255])
                    c2 = self.config.keyboard_secondary_color
                    zones = render_custom_motion(
                        effect=effect,
                        step=self._motion_step,
                        direction=self.config.keyboard_motion_direction,
                        primary=(int(c1[0]), int(c1[1]), int(c1[2])),
                        secondary=(int(c2[0]), int(c2[1]), int(c2[2])),
                    )
                    self.facade.set_keyboard_zones(zones, self.config.keyboard_brightness)
                    self._motion_step += 1
                except Exception:
                    pass
                self._stop_event.wait(0.05)
            else:
                self._stop_event.wait(0.4)

    def _sleep_watch_loop(self) -> None:
        if not shutil.which("gdbus"):
            return
        try:
            self._sleep_proc = subprocess.Popen(
                [
                    "gdbus",
                    "monitor",
                    "--system",
                    "--dest",
                    "org.freedesktop.login1",
                    "--object-path",
                    "/org/freedesktop/login1",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            assert self._sleep_proc.stdout is not None
            for line in self._sleep_proc.stdout:
                if self._stop_event.is_set():
                    break
                if "PrepareForSleep (true,)" in line:
                    self.logger.info("power", "system_suspending")
                    self.plugins.dispatch("on_suspend")
                    try:
                        self.facade.set_mecha_bar(False, "off", 0, 0, 0, 0)
                    except Exception:
                        pass
                elif "PrepareForSleep (false,)" in line:
                    self.logger.info("power", "system_resumed")
                    time.sleep(0.8)
                    self._apply_lighting_from_config()
                    self.plugins.dispatch("on_resume")
        except Exception:
            pass

    def _persist_game_profiles(self) -> None:
        self.config.game_profiles = self.game_governor.list_profiles()
        self.config.game_profiles_initialized = True
        self.config.save()

    def handle_command(self, cmd: str, payload: dict[str, Any]) -> dict[str, Any]:
        if cmd == "ping":
            return {"status": "alive"}
        if cmd == "get_state":
            now_mono = time.monotonic()
            if (now_mono - self._last_hz_poll[0]) >= 1.5:
                detected_hz = get_current_refresh_rate()
                self._last_hz_poll = (now_mono, detected_hz)
                if detected_hz is not None:
                    self._refresh_toggle_hz = detected_hz
            live_hz = self._last_hz_poll[1] or self._refresh_toggle_hz
            return {
                "config": asdict(self.config),
                "telemetry": self._last_telemetry or self.facade.collect_telemetry(),
                "capabilities": asdict(self.facade.capabilities()),
                "plugins": self.plugins.list_plugins(),
                "game_profiles": self.game_governor.list_profiles(),
                "extra_key_actions": [list(item) for item in EXTRA_KEY_ACTIONS],
                "hotkey_devices": [list(item) for item in discover_keyboard_event_devices()],
                "uinput_grab_active": self.hotkeys.grab_active,
                "uinput_writable": os.access("/dev/uinput", os.W_OK),
                "refresh_hz": live_hz,
                "last_refresh_status": self._last_refresh_status,
                "last_win_lock_status": self._last_win_lock_status,
                "active_game": (
                    self.game_governor.active_game.display_name
                    if self.game_governor.active_game
                    else None
                ),
            }
        if cmd == "set_mode":
            mode = str(payload.get("mode", "balanced")).lower()
            return self._apply_mode_internal(mode, "ipc")
        if cmd == "set_fan_profile":
            profile = str(payload.get("profile", "oem_auto"))
            if profile != "max" and self.config.fan_profile != "max":
                self.config.previous_fan_profile = profile
            elif profile != "max":
                self.config.previous_fan_profile = profile
            else:
                if self.config.fan_profile != "max":
                    self.config.previous_fan_profile = self.config.fan_profile
            self.config.fan_profile = profile
            if "custom_curve" in payload:
                self.config.custom_fan_curve = payload["custom_curve"]
            self.config.save()
            self.fan_governor.reset()
            if profile == "oem_auto":
                self.facade.disarm_manual_fan()
            elif profile == "max":
                self.facade.set_full_fan(True)
            elif profile == "manual":
                self.facade.set_custom_fan_pwm(
                    self.config.manual_cpu_fan_pct, self.config.manual_gpu_fan_pct
                )
            self.logger.info("control", "set_fan_profile", profile=profile)
            return {"fan_profile": profile}
        if cmd == "toggle_max_fan":
            if "enabled" in payload and payload["enabled"] is not None:
                enable_max = bool(payload["enabled"])
            else:
                enable_max = self.config.fan_profile != "max"
            if enable_max:
                if self.config.fan_profile != "max":
                    self.config.previous_fan_profile = self.config.fan_profile
                self.config.fan_profile = "max"
                self.config.save()
                self.fan_governor.reset()
                self.facade.set_full_fan(True)
            else:
                target = self.config.previous_fan_profile or "oem_auto"
                if target == "max":
                    target = "oem_auto"
                self.config.fan_profile = target
                self.config.save()
                self.fan_governor.reset()
                if target == "oem_auto":
                    self.facade.disarm_manual_fan()
                elif target == "manual":
                    self.facade.set_custom_fan_pwm(
                        self.config.manual_cpu_fan_pct, self.config.manual_gpu_fan_pct
                    )
            self.logger.info("control", "toggle_max_fan", enabled=enable_max, fan_profile=self.config.fan_profile)
            return {"max_fan": enable_max, "fan_profile": self.config.fan_profile}
        if cmd == "set_manual_fans":
            cpu_pct = int(payload.get("cpu_pct", 50))
            gpu_pct = int(payload.get("gpu_pct", 50))
            self.config.fan_profile = "manual"
            self.config.previous_fan_profile = "manual"
            self.config.manual_cpu_fan_pct = cpu_pct
            self.config.manual_gpu_fan_pct = gpu_pct
            self.config.save()
            self.fan_governor.reset()
            return self.facade.set_custom_fan_pwm(cpu_pct, gpu_pct)
        if cmd == "set_gpu_mode":
            mode = str(payload.get("mode", "hybrid")).lower()
            res = self.facade.set_gpu_mode(mode)
            self.config.gpu_mode = mode
            self.config.save()
            self.logger.info("control", "set_gpu_mode", mode=mode)
            return res
        if cmd == "set_usb_charge":
            enabled = bool(payload.get("enabled", False))
            res = self.facade.set_usb_sleep_charging(enabled)
            self.config.usb_sleep_charging = enabled
            self.config.save()
            return res
        if cmd == "set_keyboard":
            self.config.keyboard_mode = str(payload.get("mode", self.config.keyboard_mode))
            self.config.keyboard_brightness = int(payload.get("brightness", self.config.keyboard_brightness))
            if "zones" in payload:
                self.config.keyboard_zones = payload["zones"]
            self.config.keyboard_motion_effect = str(
                payload.get("motion_effect", self.config.keyboard_motion_effect)
            )
            self.config.save()
            self._apply_lighting_from_config()
            return {"updated": True}
        if cmd == "set_mecha":
            self.config.mecha_enabled = bool(payload.get("enabled", self.config.mecha_enabled))
            self.config.mecha_mode = str(payload.get("mode", self.config.mecha_mode))
            if "color" in payload:
                self.config.mecha_color = [int(c) for c in payload["color"]]
            self.config.mecha_brightness_pct = int(
                payload.get("brightness_pct", self.config.mecha_brightness_pct)
            )
            self.config.mecha_speed = int(payload.get("speed", self.config.mecha_speed))
            self.config.save()
            self._apply_lighting_from_config()
            return {"mecha_enabled": self.config.mecha_enabled, "mecha_mode": self.config.mecha_mode}
        if cmd == "toggle_mecha":
            self.config.mecha_enabled = not self.config.mecha_enabled
            self.config.save()
            self._apply_lighting_from_config()
            return {"mecha_enabled": self.config.mecha_enabled}
        if cmd == "cycle_mecha":
            cur = self.config.mecha_mode
            idx = MECHA_CYCLE_ORDER.index(cur) if cur in MECHA_CYCLE_ORDER else -1
            nxt = MECHA_CYCLE_ORDER[(idx + 1) % len(MECHA_CYCLE_ORDER)]
            if nxt not in MECHA_MODES:
                nxt = "always_on"
            self.config.mecha_enabled = True
            self.config.mecha_mode = nxt
            self.config.save()
            self._apply_lighting_from_config()
            return {"mecha_mode": nxt}
        if cmd == "set_refresh_hz":
            hz = int(payload.get("hz", 120))
            res = set_display_refresh_rate_detailed(hz)
            if res.get("applied"):
                self._refresh_toggle_hz = hz
                self._last_hz_poll = (time.monotonic(), hz)
            else:
                self._last_hz_poll = (0.0, None)
            self._last_refresh_status = res
            self.logger.info("display", "set_refresh_hz", **res)
            return res
        if cmd == "set_win_lock":
            locked = bool(payload.get("locked", False))
            self.config.win_key_lock = locked
            self.config.save()
            res = set_super_key_locked_detailed(locked, uinput_grab_active=self.hotkeys.grab_active)
            self._last_win_lock_status = res
            self.logger.info("input", "set_win_lock", **res)
            return res
        if cmd == "toggle_game_automation":
            enabled = bool(payload.get("enabled", True))
            self.config.game_automation_enabled = enabled
            self.config.save()
            return {"game_automation_enabled": enabled}
        if cmd == "save_game_profile":
            prof = GameProfile.from_dict(payload)
            if not prof.process_key:
                raise ValueError("process_key is required")
            original_key = payload.get("original_key")
            self.game_governor.add_or_update_profile(prof, original_key=original_key)
            self._persist_game_profiles()
            self.logger.info("game_auto", "profile_saved", process=prof.process_key, title=prof.display_name)
            return {"game_profiles": self.config.game_profiles}
        if cmd == "delete_game_profile":
            key = str(payload.get("process_key", "")).strip().lower()
            removed = self.game_governor.remove_profile(key)
            self._persist_game_profiles()
            self.logger.info("game_auto", "profile_deleted", process=key, removed=removed)
            return {"removed": removed, "game_profiles": self.config.game_profiles}
        if cmd == "list_running_processes":
            return {"processes": list_candidate_user_processes()}
        if cmd == "set_extra_keys_enabled":
            enabled = bool(payload.get("enabled", True))
            self.config.extra_keys_enabled = enabled
            self.config.save()
            self._sync_os_lock_guard(True)
            return {"extra_keys_enabled": enabled}
        if cmd == "set_suppress_os_lock_keys":
            enabled = bool(payload.get("enabled", True))
            self.config.suppress_os_lock_keys = enabled
            self.config.save()
            self._sync_os_lock_guard(True)
            return {"suppress_os_lock_keys": enabled}
        if cmd == "set_software_fn_lock":
            enabled = bool(payload.get("enabled", False))
            self.config.software_fn_lock = enabled
            self.config.save()
            return {"software_fn_lock": enabled}
        if cmd == "set_hotkey_binding":
            slot = str(payload.get("slot", ""))
            if not slot:
                raise ValueError("slot is required")
            if slot not in self.config.extra_keys:
                defaults = default_extra_keys()
                self.config.extra_keys[slot] = dict(defaults.get(slot, {}))
            entry = dict(self.config.extra_keys[slot])
            for field_name in ("label", "trigger_type", "trigger_combo", "action"):
                if field_name in payload:
                    entry[field_name] = str(payload[field_name])
            if "trigger_code" in payload:
                entry["trigger_code"] = int(payload["trigger_code"])
            self.config.extra_keys[slot] = entry
            self.config.save()
            self._sync_os_lock_guard(True)
            self.logger.info("hotkeys", "binding_updated", slot=slot, entry=entry)
            return {"extra_keys": self.config.extra_keys}
        if cmd == "capture_hotkey":
            slot = payload.get("slot")
            timeout_sec = float(payload.get("timeout_sec", 8.0))
            captured = self.hotkeys.capture_next_key(timeout_sec=timeout_sec)
            if captured is None:
                return {"captured": False}
            if slot and str(slot) in self.config.extra_keys:
                entry = dict(self.config.extra_keys[str(slot)])
                entry["trigger_type"] = captured.trigger_type
                entry["trigger_code"] = captured.code
                entry["trigger_combo"] = captured.trigger_combo
                entry["raw_scancode"] = captured.raw_scancode
                entry["device_name"] = captured.device_name
                entry["device_modalias"] = captured.device_modalias
                entry["is_lock_key"] = captured.is_lock_key
                self.config.extra_keys[str(slot)] = entry
                self.config.save()
                self._sync_os_lock_guard(True)
                self.logger.info(
                    "hotkeys",
                    "captured_binding",
                    slot=slot,
                    trigger_type=captured.trigger_type,
                    code=captured.code,
                    combo=captured.trigger_combo,
                    raw_scancode=captured.raw_scancode,
                    is_lock_key=captured.is_lock_key,
                    device=captured.device_name,
                )
            return {
                "captured": True,
                "trigger_type": captured.trigger_type,
                "code": captured.code,
                "trigger_combo": captured.trigger_combo,
                "raw_scancode": captured.raw_scancode,
                "is_lock_key": captured.is_lock_key,
                "label": captured.label,
                "device_name": captured.device_name,
                "extra_keys": self.config.extra_keys,
                "uinput_grab_active": self.hotkeys.grab_active,
            }
        if cmd == "remap_extra_key_hwdb":
            slot = str(payload.get("slot", ""))
            entry = self.config.extra_keys.get(slot)
            if not entry or entry.get("raw_scancode") is None:
                return {"ok": False, "error": "Capture a key with a hardware scancode first"}
            target_map = {"key_1": ("prog1", 148), "key_2": ("prog2", 149), "key_3": ("prog3", 202)}
            target_name, target_code = target_map.get(slot, ("prog1", 148))
            snippet = build_hwdb_remap_entry(
                str(entry.get("device_name", "")),
                int(entry["raw_scancode"]),
                target_key=target_name,
            )
            repair_bin = shutil.which("gtbook-cc-repair") or "/usr/local/bin/gtbook-cc-repair"
            pkexec_bin = shutil.which("pkexec")
            if pkexec_bin and Path(repair_bin).exists():
                proc = subprocess.run(
                    [pkexec_bin, repair_bin, "--hwdb-append"],
                    input=snippet,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if proc.returncode == 0:
                    entry["trigger_type"] = "keycode"
                    entry["trigger_code"] = target_code
                    entry["trigger_combo"] = ""
                    entry["is_lock_key"] = False
                    self.config.extra_keys[slot] = entry
                    self.config.save()
                    self._sync_os_lock_guard(True)
                    return {"ok": True, "target": target_name, "extra_keys": self.config.extra_keys}
                return {"ok": False, "error": proc.stderr.strip() or "Polkit remap cancelled"}
            return {"ok": False, "error": "Run sudo ./scripts/install.sh first to install gtbook-cc-repair", "snippet": snippet}
        if cmd == "toggle_plugin":
            pid = str(payload.get("plugin_id", ""))
            enabled = bool(payload.get("enabled", True))
            if enabled:
                if pid not in self.config.enabled_plugins:
                    self.config.enabled_plugins.append(pid)
                ok = self.plugins.enable(pid)
            else:
                self.config.enabled_plugins = [p for p in self.config.enabled_plugins if p != pid]
                ok = self.plugins.disable(pid)
            self.config.save()
            return {"plugin_id": pid, "enabled": enabled, "ok": ok}
        if cmd == "get_logs":
            limit = int(payload.get("limit", 100))
            level = payload.get("level")
            recs = self.logger.read_logs(limit=limit, level_filter=level)
            return {"records": [asdict(r) for r in recs], "cipher": self.logger.cipher_backend}
        if cmd == "shutdown":
            threading.Timer(0.1, self.stop).start()
            return {"stopping": True}
        raise ValueError(f"Unknown daemon command: {cmd}")


def main() -> int:
    daemon = GTBookDaemon()
    daemon.start()

    def _sig_handler(_signum: int, _frame: Any) -> None:
        daemon.stop()

    signal.signal(signal.SIGINT, _sig_handler)
    signal.signal(signal.SIGTERM, _sig_handler)

    while not daemon._stop_event.is_set():
        daemon._stop_event.wait(1.0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
