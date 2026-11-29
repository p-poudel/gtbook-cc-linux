"""Unified 4-Zone Keyboard RGB, Custom Motions, Designer Presets, and Rear Mecha Bar Studio."""

from __future__ import annotations

from typing import Any, Callable

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk  # type: ignore

from gtbook_cc.engines.lighting import BUILTIN_LIGHTING_PRESETS, CUSTOM_MOTION_EFFECTS
from gtbook_cc.hal.mecha_serial import MECHA_MODES
from gtbook_cc.ui.widgets import ZonePreviewStrip


def _rgba_to_rgb(rgba: Gdk.RGBA) -> list[int]:
    return [
        max(0, min(255, int(round(rgba.red * 255)))),
        max(0, min(255, int(round(rgba.green * 255)))),
        max(0, min(255, int(round(rgba.blue * 255)))),
    ]


def _rgb_to_rgba(rgb: list[int]) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.red = rgb[0] / 255.0
    c.green = rgb[1] / 255.0
    c.blue = rgb[2] / 255.0
    c.alpha = 1.0
    return c


class LightingPage(Adw.PreferencesPage):
    def __init__(self, send_cmd: Callable[[str, dict[str, Any]], Any]) -> None:
        super().__init__()
        self.send_cmd = send_cmd
        self.set_title("Lighting Studio")
        self.set_icon_name("applications-graphics-symbolic")
        self._updating = False

        # Designer Presets
        preset_group = Adw.PreferencesGroup(title="Designer Presets & Live Zone Preview")
        self.add(preset_group)

        self._preset_names = list(BUILTIN_LIGHTING_PRESETS.keys())
        self.preset_combo = Adw.ComboRow(
            title="Apply Curated Theme",
            subtitle="Configures all 4 keyboard zones and Rear Mecha Bar simultaneously",
            model=Gtk.StringList.new(self._preset_names),
        )
        apply_preset_btn = Gtk.Button(label="Apply")
        apply_preset_btn.add_css_class("suggested-action")
        apply_preset_btn.set_valign(Gtk.Align.CENTER)
        apply_preset_btn.connect("clicked", self._on_apply_preset)
        self.preset_combo.add_suffix(apply_preset_btn)
        preset_group.add(self.preset_combo)

        self.zone_preview = ZonePreviewStrip()
        preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        preview_box.set_margin_top(6)
        preview_box.set_margin_bottom(6)
        preview_box.set_margin_start(12)
        preview_box.set_margin_end(12)
        preview_box.append(self.zone_preview)
        preset_group.add(Adw.PreferencesRow(child=preview_box, activatable=False))

        # Keyboard RGB & Motions
        kb_group = Adw.PreferencesGroup(title="4-Zone Keyboard RGB (USB HID 340E:8002)")
        self.add(kb_group)

        self._kb_modes = ["always", "breath", "gradual", "rainbow", "flow", "wave", "off"]
        self.kb_mode_combo = Adw.ComboRow(
            title="Hardware Effect",
            model=Gtk.StringList.new(["Static / Zones", "Breath", "Gradual", "Rainbow", "Flow", "Wave", "Off"]),
        )
        self.kb_mode_combo.connect("notify::selected", self._on_kb_changed)
        kb_group.add(self.kb_mode_combo)

        self._motion_list = ["none", *CUSTOM_MOTION_EFFECTS]
        self.motion_combo = Adw.ComboRow(
            title="Software 4-Zone Motion",
            subtitle="Smooth multi-zone animations driven by gtbook-ccd",
            model=Gtk.StringList.new(["None (Hardware Effect)", *CUSTOM_MOTION_EFFECTS]),
        )
        self.motion_combo.connect("notify::selected", self._on_kb_changed)
        kb_group.add(self.motion_combo)

        self.kb_brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 5)
        self.kb_brightness.set_value(200)
        self.kb_brightness.set_hexpand(True)
        self.kb_brightness.connect("value-changed", self._on_kb_changed)
        kb_b_row = Adw.ActionRow(title="Keyboard Brightness (0–255)")
        kb_b_row.add_suffix(self.kb_brightness)
        kb_group.add(kb_b_row)

        self.zone_buttons: dict[str, Gtk.ColorDialogButton] = {}
        color_dialog = Gtk.ColorDialog()
        for z in ("1", "2", "3", "4"):
            row = Adw.ActionRow(title=f"Zone {z} Color")
            btn = Gtk.ColorDialogButton(dialog=color_dialog)
            btn.set_rgba(_rgb_to_rgba([0, 220, 255]))
            btn.set_valign(Gtk.Align.CENTER)
            btn.connect("notify::rgba", self._on_kb_changed)
            row.add_suffix(btn)
            kb_group.add(row)
            self.zone_buttons[z] = btn

        # Rear Mecha Bar
        mecha_group = Adw.PreferencesGroup(title="Rear Mecha Bar (SerialIoUart1 / ttyS4)")
        self.add(mecha_group)

        self.mecha_switch = Adw.SwitchRow(
            title="Enable Rear Mecha Bar",
            subtitle="Controls EC 0x5E backstrip bitmask + 115200 baud MCU",
        )
        self.mecha_switch.connect("notify::active", self._on_mecha_changed)
        mecha_group.add(self.mecha_switch)

        self._mecha_modes = [m for m in MECHA_MODES.keys() if m != "off"]
        self.mecha_mode_combo = Adw.ComboRow(
            title="Mecha Bar Mode",
            model=Gtk.StringList.new([m.replace("_", " ").title() for m in self._mecha_modes]),
        )
        self.mecha_mode_combo.connect("notify::selected", self._on_mecha_changed)
        mecha_group.add(self.mecha_mode_combo)

        self.mecha_color_btn = Gtk.ColorDialogButton(dialog=color_dialog)
        self.mecha_color_btn.set_rgba(_rgb_to_rgba([0, 220, 255]))
        self.mecha_color_btn.set_valign(Gtk.Align.CENTER)
        self.mecha_color_btn.connect("notify::rgba", self._on_mecha_changed)
        mc_row = Adw.ActionRow(title="Mecha Bar Color")
        mc_row.add_suffix(self.mecha_color_btn)
        mecha_group.add(mc_row)

        self.mecha_brightness = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        self.mecha_brightness.set_value(80)
        self.mecha_brightness.set_hexpand(True)
        self.mecha_brightness.connect("value-changed", self._on_mecha_changed)
        mb_row = Adw.ActionRow(title="Mecha Bar Brightness (%)")
        mb_row.add_suffix(self.mecha_brightness)
        mecha_group.add(mb_row)

    def _on_apply_preset(self, _btn: Gtk.Button) -> None:
        name = self._preset_names[self.preset_combo.get_selected()]
        preset = BUILTIN_LIGHTING_PRESETS[name]
        self.send_cmd(
            "set_keyboard",
            {
                "mode": preset["keyboard_mode"],
                "brightness": preset["brightness"],
                "zones": preset["zones"],
                "motion_effect": "none",
            },
        )
        self.send_cmd(
            "set_mecha",
            {
                "enabled": True,
                "mode": preset["mecha_mode"],
                "color": preset["mecha_color"],
                "brightness_pct": preset["mecha_brightness_pct"],
            },
        )

    def _on_kb_changed(self, *_args) -> None:
        if self._updating:
            return
        zones = {z: _rgba_to_rgb(btn.get_rgba()) for z, btn in self.zone_buttons.items()}
        self.zone_preview.set_zones([tuple(zones[str(i)]) for i in range(1, 5)])
        mode = self._kb_modes[self.kb_mode_combo.get_selected()]
        motion = self._motion_list[self.motion_combo.get_selected()]
        self.send_cmd(
            "set_keyboard",
            {
                "mode": mode,
                "brightness": int(self.kb_brightness.get_value()),
                "zones": zones,
                "motion_effect": motion,
            },
        )

    def _on_mecha_changed(self, *_args) -> None:
        if self._updating:
            return
        mode = self._mecha_modes[self.mecha_mode_combo.get_selected()]
        self.send_cmd(
            "set_mecha",
            {
                "enabled": self.mecha_switch.get_active(),
                "mode": mode,
                "color": _rgba_to_rgb(self.mecha_color_btn.get_rgba()),
                "brightness_pct": int(self.mecha_brightness.get_value()),
            },
        )

    def update_state(self, state: dict[str, Any]) -> None:
        self._updating = True
        try:
            cfg = state.get("config", {})
            zones = cfg.get("keyboard_zones", {})
            preview: list[tuple[int, int, int]] = []
            for z in ("1", "2", "3", "4"):
                rgb = zones.get(z, [0, 220, 255])
                self.zone_buttons[z].set_rgba(_rgb_to_rgba(rgb))
                preview.append((int(rgb[0]), int(rgb[1]), int(rgb[2])))
            self.zone_preview.set_zones(preview)

            km = cfg.get("keyboard_mode", "always")
            if km in self._kb_modes:
                self.kb_mode_combo.set_selected(self._kb_modes.index(km))
            me = cfg.get("keyboard_motion_effect", "none")
            if me in self._motion_list:
                self.motion_combo.set_selected(self._motion_list.index(me))
            self.kb_brightness.set_value(cfg.get("keyboard_brightness", 200))

            self.mecha_switch.set_active(bool(cfg.get("mecha_enabled", True)))
            mm = cfg.get("mecha_mode", "always_on")
            if mm in self._mecha_modes:
                self.mecha_mode_combo.set_selected(self._mecha_modes.index(mm))
            self.mecha_color_btn.set_rgba(_rgb_to_rgba(cfg.get("mecha_color", [0, 220, 255])))
            self.mecha_brightness.set_value(cfg.get("mecha_brightness_pct", 80))
        finally:
            self._updating = False
