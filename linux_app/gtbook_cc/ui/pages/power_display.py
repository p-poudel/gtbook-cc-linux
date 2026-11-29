"""Battery Intelligence, Display Refresh Rate, and Input Guard page."""

from __future__ import annotations

from typing import Any, Callable

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # type: ignore

from gtbook_cc.hal.linux_platform import get_current_refresh_rate, set_brightness_percent


class PowerDisplayPage(Adw.PreferencesPage):
    def __init__(self, send_cmd: Callable[[str, dict[str, Any]], Any]) -> None:
        super().__init__()
        self.send_cmd = send_cmd
        self.set_title("Power & Display")
        self.set_icon_name("video-display-symbolic")
        self._updating = False

        bat_group = Adw.PreferencesGroup(title="Battery Intelligence")
        self.add(bat_group)

        self.health_row = Adw.ActionRow(title="Battery Health & Wear", subtitle="--")
        bat_group.add(self.health_row)

        self.power_row = Adw.ActionRow(title="Live Power Draw & Voltage", subtitle="--")
        bat_group.add(self.power_row)

        self.alert_row = Adw.SwitchRow(
            title="Charge Longevity Notification (80%)",
            subtitle="Desktop alert when battery reaches target threshold on AC",
        )
        bat_group.add(self.alert_row)

        disp_group = Adw.PreferencesGroup(title="Display Refresh Rate & Brightness")
        self.add(disp_group)

        self.hz_row = Adw.ActionRow(
            title="Panel Refresh Rate",
            subtitle="Supports GNOME Wayland (Mutter D-Bus), KDE Plasma, Hyprland, wlroots, and X11",
        )
        hz_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        hz_box.set_valign(Gtk.Align.CENTER)
        self.btn_60 = Gtk.Button(label="60 Hz")
        self.btn_60.connect("clicked", lambda *_: self._apply_refresh(60))
        self.btn_120 = Gtk.Button(label="120 Hz")
        self.btn_120.connect("clicked", lambda *_: self._apply_refresh(120))
        hz_box.append(self.btn_60)
        hz_box.append(self.btn_120)
        self.hz_row.add_suffix(hz_box)
        disp_group.add(self.hz_row)

        self.bright_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 100, 5)
        self.bright_scale.set_value(80)
        self.bright_scale.set_hexpand(True)
        self.bright_scale.connect(
            "value-changed", lambda s: set_brightness_percent(int(s.get_value()))
        )
        bright_row = Adw.ActionRow(title="Panel Backlight (%)")
        bright_row.add_suffix(self.bright_scale)
        disp_group.add(bright_row)

        input_group = Adw.PreferencesGroup(title="Gaming Input Guard")
        self.add(input_group)

        self.winlock_row = Adw.SwitchRow(
            title="Lock Super / Windows Key",
            subtitle="Blocks Super key via uinput grab + GNOME Mutter / KDE KWin / X11",
        )
        self.winlock_row.connect(
            "notify::active",
            lambda r, _p: None if self._updating else self._apply_win_lock(r.get_active()),
        )
        input_group.add(self.winlock_row)

    def _sync_hz_buttons(self, active_hz: int | None) -> None:
        self.btn_60.remove_css_class("suggested-action")
        self.btn_120.remove_css_class("suggested-action")
        if active_hz is None:
            return
        if abs(active_hz - 60) <= abs(active_hz - 120):
            self.btn_60.add_css_class("suggested-action")
        else:
            self.btn_120.add_css_class("suggested-action")

    def _apply_refresh(self, hz: int) -> None:
        res = self.send_cmd("set_refresh_hz", {"hz": hz})
        if isinstance(res, dict):
            if res.get("applied"):
                actual = res.get("actual_hz", hz)
                method = res.get("method", "")
                self._sync_hz_buttons(int(round(float(actual))))
                self.hz_row.set_subtitle(f"Active: {actual} Hz via {method}")
            else:
                live = get_current_refresh_rate()
                self._sync_hz_buttons(live)
                self.hz_row.set_subtitle(f"Failed to set {hz} Hz: {res.get('detail', 'No compatible compositor')}")

    def _apply_win_lock(self, locked: bool) -> None:
        res = self.send_cmd("set_win_lock", {"locked": locked})
        if isinstance(res, dict):
            self.winlock_row.set_subtitle(str(res.get("detail") or ("Locked" if locked else "Unlocked")))

    def update_state(self, state: dict[str, Any]) -> None:
        self._updating = True
        try:
            cfg = state.get("config", {})
            bat = state.get("telemetry", {}).get("battery", {})
            if bat.get("present"):
                cycles = bat.get("cycles")
                cyc_txt = f"{cycles} cycles" if cycles is not None else "Cycles N/A"
                self.health_row.set_subtitle(
                    f"Health {bat.get('health_pct', 100):.1f}% (Wear {bat.get('wear_pct', 0):.1f}%) · "
                    f"{bat.get('full_wh', 0):.1f}/{bat.get('design_wh', 0):.1f} Wh · {cyc_txt}"
                )
                self.power_row.set_subtitle(
                    f"{bat.get('status', 'Unknown')} · {bat.get('power_watts', 0.0):+.2f} W · {bat.get('voltage_v', 0.0):.2f} V"
                )
            else:
                self.health_row.set_subtitle("No battery sysfs reported")
                self.power_row.set_subtitle("AC Power")
            self.alert_row.set_active(bool(cfg.get("battery_alert_enabled", True)))
            self.winlock_row.set_active(bool(cfg.get("win_key_lock", False)))

            live_hz = state.get("refresh_hz")
            if live_hz is None:
                live_hz = get_current_refresh_rate()
            else:
                live_hz = int(round(float(live_hz)))
            self._sync_hz_buttons(live_hz)

            r_status = state.get("last_refresh_status") or {}
            if r_status.get("applied") and (
                live_hz is None or abs(int(round(float(r_status.get("actual_hz", r_status.get("hz", live_hz))))) - live_hz) <= 2
            ):
                self.hz_row.set_subtitle(
                    f"Active: {r_status.get('actual_hz', r_status.get('hz', 120))} Hz via {r_status.get('method', '')}"
                )
            elif live_hz is not None:
                self.hz_row.set_subtitle(f"Detected panel rate: {live_hz} Hz")

            w_status = state.get("last_win_lock_status") or {}
            if w_status.get("detail"):
                self.winlock_row.set_subtitle(str(w_status["detail"]))
        finally:
            self._updating = False
