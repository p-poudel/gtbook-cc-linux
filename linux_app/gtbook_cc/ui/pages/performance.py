"""Performance, Smart Fan Curve Governor, GPU MUX, and USB Charging page."""

from __future__ import annotations

from typing import Any, Callable

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # type: ignore

from gtbook_cc.ui.widgets import FanCurveCanvas


class PerformancePage(Adw.PreferencesPage):
    def __init__(self, send_cmd: Callable[[str, dict[str, Any]], Any]) -> None:
        super().__init__()
        self.send_cmd = send_cmd
        self.set_title("Performance & Fans")
        self.set_icon_name("speedometer-symbolic")
        self._updating = False

        # Power & GPU MUX
        sys_group = Adw.PreferencesGroup(title="System Power & Graphics MUX")
        self.add(sys_group)

        self.perf_combo = Adw.ComboRow(
            title="Power Mode (EC 0x40)",
            subtitle="Synchronized with power-profiles-daemon",
            model=Gtk.StringList.new(["Quiet / Office", "Balanced / Performance", "Gaming"]),
        )
        self.perf_combo.connect("notify::selected", self._on_perf_changed)
        sys_group.add(self.perf_combo)

        self.gpu_combo = Adw.ComboRow(
            title="GPU MUX Switch (EC 0xC0)",
            subtitle="Reboot required after MUX topology change",
            model=Gtk.StringList.new(["dGPU Only", "Hybrid (Dynamic)", "iGPU Only"]),
        )
        self.gpu_combo.connect("notify::selected", self._on_gpu_changed)
        sys_group.add(self.gpu_combo)

        self.usb_charge_row = Adw.SwitchRow(
            title="USB Sleep Charging (EC 0x4E)",
            subtitle="Keep USB ports powered when laptop is suspended or off",
        )
        self.usb_charge_row.connect("notify::active", self._on_usb_charge_toggled)
        sys_group.add(self.usb_charge_row)

        # Fan Governor & Curve
        fan_group = Adw.PreferencesGroup(
            title="Smart Cooling & Custom Fan Curve",
            description="5-point curve with 3°C anti-hunting hysteresis and EC 0x41 cold-boot safety",
        )
        self.add(fan_group)

        self._fan_profiles = ["oem_auto", "quiet", "balanced", "aggressive", "max", "custom"]
        self.fan_combo = Adw.ComboRow(
            title="Fan Governor Profile",
            model=Gtk.StringList.new(
                [
                    "OEM Auto (0x41=0)",
                    "Quiet Curve",
                    "Balanced Curve",
                    "Aggressive Curve",
                    "Max Fan (Safe 144/183)",
                    "Custom Curve",
                ]
            ),
        )
        self.fan_combo.connect("notify::selected", self._on_fan_profile_changed)
        fan_group.add(self.fan_combo)

        self.max_fan_row = Adw.SwitchRow(
            title="Max Fan Boost",
            subtitle="Locks EC 0x41=1 at verified firmware ceiling (CPU 144 / GPU 183)",
        )
        self.max_fan_row.connect("notify::active", self._on_max_fan_toggled)
        fan_group.add(self.max_fan_row)

        self.curve_canvas = FanCurveCanvas(on_changed=self._on_curve_edited)
        curve_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        curve_box.set_margin_top(8)
        curve_box.set_margin_bottom(8)
        curve_box.set_margin_start(12)
        curve_box.set_margin_end(12)
        hint = Gtk.Label(
            label="Drag nodes to adjust temperature (°C) vs. fan duty (%) for Custom Curve mode",
            xalign=0.0,
        )
        hint.add_css_class("dim-label")
        hint.add_css_class("caption")
        curve_box.append(hint)
        curve_box.append(self.curve_canvas)

        curve_row = Adw.PreferencesRow(child=curve_box)
        curve_row.set_activatable(False)
        fan_group.add(curve_row)

        # Manual duty overrides
        manual_group = Adw.PreferencesGroup(title="Manual Dual-Fan Override (EC 0x4C / 0x4D)")
        self.add(manual_group)

        self.cpu_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.cpu_scale.set_value(50)
        self.cpu_scale.set_hexpand(True)
        self.cpu_scale.set_draw_value(True)
        cpu_row = Adw.ActionRow(title="CPU Fan Duty (%)")
        cpu_row.add_suffix(self.cpu_scale)
        manual_group.add(cpu_row)

        self.gpu_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.gpu_scale.set_value(50)
        self.gpu_scale.set_hexpand(True)
        self.gpu_scale.set_draw_value(True)
        gpu_row = Adw.ActionRow(title="GPU Fan Duty (%)")
        gpu_row.add_suffix(self.gpu_scale)
        manual_group.add(gpu_row)

        apply_btn = Gtk.Button(label="Apply Manual Fan Duties")
        apply_btn.add_css_class("suggested-action")
        apply_btn.set_valign(Gtk.Align.CENTER)
        apply_btn.connect("clicked", self._on_apply_manual)
        apply_row = Adw.ActionRow(title="Apply Fixed PWM", subtitle="Sets EC 0x41=1 and writes 0x4C / 0x4D")
        apply_row.add_suffix(apply_btn)
        manual_group.add(apply_row)

    def _on_perf_changed(self, combo: Adw.ComboRow, _pspec) -> None:
        if self._updating:
            return
        idx = combo.get_selected()
        mode = ("quiet", "balanced", "gaming")[idx] if idx < 3 else "balanced"
        self.send_cmd("set_mode", {"mode": mode})

    def _on_gpu_changed(self, combo: Adw.ComboRow, _pspec) -> None:
        if self._updating:
            return
        idx = combo.get_selected()
        mode = ("dgpu", "hybrid", "igpu")[idx] if idx < 3 else "hybrid"
        self.send_cmd("set_gpu_mode", {"mode": mode})

    def _on_usb_charge_toggled(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating:
            return
        self.send_cmd("set_usb_charge", {"enabled": row.get_active()})

    def _on_fan_profile_changed(self, combo: Adw.ComboRow, _pspec) -> None:
        if self._updating:
            return
        idx = combo.get_selected()
        if idx < len(self._fan_profiles):
            self.send_cmd("set_fan_profile", {"profile": self._fan_profiles[idx]})

    def _on_max_fan_toggled(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating:
            return
        self.send_cmd("toggle_max_fan", {"enabled": row.get_active()})

    def _on_curve_edited(self, pts: list[list[int]]) -> None:
        if self._updating:
            return
        self.send_cmd("set_fan_profile", {"profile": "custom", "custom_curve": pts})

    def _on_apply_manual(self, _btn: Gtk.Button) -> None:
        self.send_cmd(
            "set_manual_fans",
            {"cpu_pct": int(self.cpu_scale.get_value()), "gpu_pct": int(self.gpu_scale.get_value())},
        )

    def update_state(self, state: dict[str, Any]) -> None:
        self._updating = True
        try:
            cfg = state.get("config", {})
            p_map = {"quiet": 0, "balanced": 1, "gaming": 2}
            self.perf_combo.set_selected(p_map.get(cfg.get("performance_mode", "balanced"), 1))
            g_map = {"dgpu": 0, "hybrid": 1, "igpu": 2}
            self.gpu_combo.set_selected(g_map.get(cfg.get("gpu_mode", "hybrid"), 1))
            self.usb_charge_row.set_active(bool(cfg.get("usb_sleep_charging", False)))
            fp = cfg.get("fan_profile", "oem_auto")
            if fp in self._fan_profiles:
                self.fan_combo.set_selected(self._fan_profiles.index(fp))
            self.max_fan_row.set_active(fp == "max")
            if "custom_fan_curve" in cfg:
                self.curve_canvas.set_points(cfg["custom_fan_curve"])
        finally:
            self._updating = False
