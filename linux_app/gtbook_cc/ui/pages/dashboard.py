"""Dashboard page: live thermal, fan, battery, GPU MUX, and quick mode controls."""

from __future__ import annotations

from typing import Any, Callable

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # type: ignore


class DashboardPage(Adw.PreferencesPage):
    def __init__(self, send_cmd: Callable[[str, dict[str, Any]], Any]) -> None:
        super().__init__()
        self.send_cmd = send_cmd
        self.set_title("Dashboard")
        self.set_icon_name("utilities-system-monitor-symbolic")

        self.banner_group = Adw.PreferencesGroup(
            title="System Overview",
            description="Live telemetry from EC RAM, hwmon, NVML, and Linux power supply sysfs",
        )
        self.add(self.banner_group)

        self.mode_row = Adw.ActionRow(title="Hardware Backend", subtitle="Probing…")
        self.banner_group.add(self.mode_row)

        self.game_row = Adw.ActionRow(title="Game Automation", subtitle="Idle — no active game detected")
        self.banner_group.add(self.game_row)

        # Telemetry metrics group
        tel_group = Adw.PreferencesGroup(title="Thermal & Fan Telemetry")
        self.add(tel_group)

        self.cpu_temp_row = Adw.ActionRow(title="CPU Temperature")
        self.cpu_temp_lbl = Gtk.Label(label="-- °C")
        self.cpu_temp_lbl.add_css_class("monospace")
        self.cpu_temp_row.add_suffix(self.cpu_temp_lbl)
        tel_group.add(self.cpu_temp_row)

        self.gpu_temp_row = Adw.ActionRow(title="GPU Temperature")
        self.gpu_temp_lbl = Gtk.Label(label="-- °C")
        self.gpu_temp_lbl.add_css_class("monospace")
        self.gpu_temp_row.add_suffix(self.gpu_temp_lbl)
        tel_group.add(self.gpu_temp_row)

        self.cpu_fan_row = Adw.ActionRow(title="CPU Fan Speed")
        self.cpu_fan_lbl = Gtk.Label(label="-- RPM")
        self.cpu_fan_lbl.add_css_class("monospace")
        self.cpu_fan_row.add_suffix(self.cpu_fan_lbl)
        tel_group.add(self.cpu_fan_row)

        self.gpu_fan_row = Adw.ActionRow(title="GPU Fan Speed")
        self.gpu_fan_lbl = Gtk.Label(label="-- RPM")
        self.gpu_fan_lbl.add_css_class("monospace")
        self.gpu_fan_row.add_suffix(self.gpu_fan_lbl)
        tel_group.add(self.gpu_fan_row)

        # Power & Battery quick summary
        pwr_group = Adw.PreferencesGroup(title="Quick Controls & Battery")
        self.add(pwr_group)

        self.battery_row = Adw.ActionRow(title="Battery Status", subtitle="Reading sysfs…")
        self.battery_lbl = Gtk.Label(label="-- %")
        self.battery_lbl.add_css_class("monospace")
        self.battery_row.add_suffix(self.battery_lbl)
        pwr_group.add(self.battery_row)

        self.quick_mode_row = Adw.ActionRow(title="Performance Profile", subtitle="EC 0x40 + powerprofilesctl")
        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        mode_box.set_valign(Gtk.Align.CENTER)
        self._mode_buttons: dict[str, Gtk.ToggleButton] = {}
        first: Gtk.ToggleButton | None = None
        for key, label in (("quiet", "Quiet"), ("balanced", "Balanced"), ("gaming", "Gaming")):
            btn = Gtk.ToggleButton(label=label)
            if first is not None:
                btn.set_group(first)
            else:
                first = btn
            btn.connect("toggled", self._on_mode_toggled, key)
            mode_box.append(btn)
            self._mode_buttons[key] = btn
        self.quick_mode_row.add_suffix(mode_box)
        pwr_group.add(self.quick_mode_row)

        self.max_fan_btn = Gtk.ToggleButton(label="Max Fan Boost")
        self.max_fan_btn.set_valign(Gtk.Align.CENTER)
        self.max_fan_btn.connect("toggled", self._on_max_fan_toggled)
        self.quick_fan_row = Adw.ActionRow(
            title="Cooling Boost",
            subtitle="Sustained EC 0x41=1 full speed (restores previous curve when off)",
        )
        self.quick_fan_row.add_suffix(self.max_fan_btn)
        pwr_group.add(self.quick_fan_row)

        self._updating = False

    def _on_mode_toggled(self, btn: Gtk.ToggleButton, mode: str) -> None:
        if self._updating or not btn.get_active():
            return
        self.send_cmd("set_mode", {"mode": mode})

    def _on_max_fan_toggled(self, btn: Gtk.ToggleButton) -> None:
        if self._updating:
            return
        self.send_cmd("toggle_max_fan", {"enabled": btn.get_active()})

    def update_state(self, state: dict[str, Any]) -> None:
        self._updating = True
        try:
            tel = state.get("telemetry", {})
            caps = state.get("capabilities", {})
            cfg = state.get("config", {})
            bat = tel.get("battery", {})

            sim = tel.get("simulated", True)
            drv = tel.get("driver", "unknown")
            dmi = caps.get("dmi_product_name", "Unknown")
            self.mode_row.set_subtitle(
                f"{'Simulation fallback' if sim else 'Hardware active'} ({drv}) · {dmi}"
            )

            active_game = state.get("active_game")
            self.game_row.set_subtitle(
                f"Active profile: {active_game}" if active_game else "Idle — monitoring native & Proton titles"
            )

            self.cpu_temp_lbl.set_text(f"{tel.get('cpu_temp', 0):.0f} °C")
            self.gpu_temp_lbl.set_text(f"{tel.get('gpu_temp', 0):.0f} °C")
            self.cpu_fan_lbl.set_text(f"{tel.get('cpu_fan_rpm', 0)} RPM")
            self.gpu_fan_lbl.set_text(f"{tel.get('gpu_fan_rpm', 0)} RPM")

            ac_txt = "AC Connected" if bat.get("ac_online", True) else "On Battery"
            watts = bat.get("power_watts", 0.0)
            health = bat.get("health_pct", 100.0)
            self.battery_row.set_subtitle(f"{ac_txt} · {watts:+.1f} W · Health {health:.1f}%")
            self.battery_lbl.set_text(f"{bat.get('level_pct', 100)}%")

            cur_mode = cfg.get("performance_mode", "balanced")
            if cur_mode in self._mode_buttons:
                self._mode_buttons[cur_mode].set_active(True)
            is_max = cfg.get("fan_profile", "oem_auto") == "max"
            self.max_fan_btn.set_active(is_max)
            self.max_fan_btn.set_label("Max Fan: ON" if is_max else "Max Fan Boost")
        finally:
            self._updating = False
