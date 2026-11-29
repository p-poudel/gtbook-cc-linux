"""Extra Hardware Keys (3 Infinix GT Book keys + F15-F23 + EVIOCGRAB/uinput lock-key suppression) page."""

from __future__ import annotations

import threading
from typing import Any, Callable

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # type: ignore

from gtbook_cc.hal.hotkeys import EXTRA_KEY_ACTIONS, format_key_name, is_os_lock_trigger


class HotkeysPage(Adw.PreferencesPage):
    def __init__(self, send_cmd: Callable[[str, dict[str, Any]], Any]) -> None:
        super().__init__()
        self.send_cmd = send_cmd
        self.set_title("Extra Keys")
        self.set_icon_name("input-keyboard-symbolic")
        self._updating = False
        self._action_ids = [item[0] for item in EXTRA_KEY_ACTIONS]
        self._action_labels = [item[1] for item in EXTRA_KEY_ACTIONS]
        self._slot_widgets: dict[str, dict[str, Any]] = {}

        top_group = Adw.PreferencesGroup(
            title="Laptop Extra Hardware Keys & OS Lock Suppression",
            description="Intercepts extra keys via /dev/uinput + EVIOCGRAB and GNOME/logind guards so captured keys never lock your session or turn off your display",
        )
        self.add(top_group)

        self.enabled_row = Adw.SwitchRow(
            title="Enable Extra Keys Listener",
            subtitle="Watches Linux /dev/input/event* and EC 0x40 in the background daemon",
        )
        self.enabled_row.connect("notify::active", self._on_enabled_toggled)
        top_group.add(self.enabled_row)

        self.suppress_lock_row = Adw.SwitchRow(
            title="Prevent OS Session Lock & Display Off",
            subtitle="Swallows ScreenLock (KEY_COFFEE), Sleep, Display-Off, and Super+L macros before the desktop sees them",
        )
        self.suppress_lock_row.connect("notify::active", self._on_suppress_lock_toggled)
        top_group.add(self.suppress_lock_row)

        self.fn_lock_row = Adw.SwitchRow(
            title="Software Fn Lock",
            subtitle="Routes F1/F2/F3 direct presses to brightness & lighting actions",
        )
        self.fn_lock_row.connect("notify::active", self._on_fn_lock_toggled)
        top_group.add(self.fn_lock_row)

        self.interception_row = Adw.ActionRow(
            title="Kernel Input Interception (/dev/uinput)",
            subtitle="Checking /dev/uinput permissions…",
        )
        top_group.add(self.interception_row)

        self.devices_row = Adw.ActionRow(
            title="Detected Input Event Nodes",
            subtitle="Probing /dev/input/event*…",
        )
        top_group.add(self.devices_row)

        self.slots_group = Adw.PreferencesGroup(
            title="Configure Your 3 Extra Laptop Keys",
            description="Click 'Capture Key' and press one of the 3 extra keys. If it emits ScreenLock/Super+L, click 'Remap hwdb' to permanently switch its kernel scancode.",
        )
        self.add(self.slots_group)

        for idx, slot in enumerate(("key_1", "key_2", "key_3"), start=1):
            code_lbl = Gtk.Label(label="KEY_PROG1")
            code_lbl.add_css_class("monospace")
            code_lbl.set_valign(Gtk.Align.CENTER)

            remap_btn = Gtk.Button(label="Remap hwdb")
            remap_btn.set_tooltip_text("Write systemd-hwdb rule (via Polkit) to stop OS lock permanently")
            remap_btn.set_valign(Gtk.Align.CENTER)
            remap_btn.set_visible(False)
            remap_btn.connect("clicked", self._on_remap_clicked, slot)

            cap_btn = Gtk.Button(label="Capture Key")
            cap_btn.set_valign(Gtk.Align.CENTER)
            cap_btn.connect("clicked", self._on_capture_clicked, slot)

            row = Adw.ActionRow(
                title=f"Extra Key {idx}",
                subtitle="Press Capture Key then tap your physical hardware button",
            )
            row.add_suffix(code_lbl)
            row.add_suffix(remap_btn)
            row.add_suffix(cap_btn)
            self.slots_group.add(row)

            action_combo = Adw.ComboRow(
                title=f"Extra Key {idx} Action",
                model=Gtk.StringList.new(self._action_labels),
            )
            action_combo.connect("notify::selected", self._on_action_changed, slot)
            self.slots_group.add(action_combo)

            self._slot_widgets[slot] = {
                "row": row,
                "code_lbl": code_lbl,
                "remap_btn": remap_btn,
                "cap_btn": cap_btn,
                "action_combo": action_combo,
            }

        tips_group = Adw.PreferencesGroup(title="Terminal Key Diagnostic")
        self.add(tips_group)
        tips_group.add(
            Adw.ActionRow(
                title="Inspect Raw Keycodes & AT Scancodes",
                subtitle="Run `gtbook-cc keys --listen` in a terminal to see exact Linux keycodes or MSC_SCAN scancodes",
            )
        )

    def _on_enabled_toggled(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating:
            return
        self.send_cmd("set_extra_keys_enabled", {"enabled": row.get_active()})

    def _on_suppress_lock_toggled(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating:
            return
        self.send_cmd("set_suppress_os_lock_keys", {"enabled": row.get_active()})

    def _on_fn_lock_toggled(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating:
            return
        self.send_cmd("set_software_fn_lock", {"enabled": row.get_active()})

    def _on_action_changed(self, combo: Adw.ComboRow, _pspec, slot: str) -> None:
        if self._updating:
            return
        idx = combo.get_selected()
        if 0 <= idx < len(self._action_ids):
            self.send_cmd("set_hotkey_binding", {"slot": slot, "action": self._action_ids[idx]})

    def _on_remap_clicked(self, btn: Gtk.Button, slot: str) -> None:
        btn.set_sensitive(False)
        res = self.send_cmd("remap_extra_key_hwdb", {"slot": slot}) or {}
        btn.set_sensitive(True)
        w = self._slot_widgets[slot]
        if res.get("ok"):
            w["row"].set_subtitle(f"Remapped in kernel hwdb to {res.get('target', 'prog')} — OS lock eliminated")
            w["remap_btn"].set_visible(False)
        else:
            w["row"].set_subtitle(str(res.get("error", "Remap failed — re-run sudo ./scripts/install.sh")))

    def _on_capture_clicked(self, btn: Gtk.Button, slot: str) -> None:
        btn.set_sensitive(False)
        btn.set_label("Press Key…")

        def _worker() -> None:
            res = self.send_cmd("capture_hotkey", {"slot": slot, "timeout_sec": 8.0}) or {}

            def _finish() -> bool:
                btn.set_sensitive(True)
                btn.set_label("Capture Key")
                w = self._slot_widgets[slot]
                if res.get("captured"):
                    w["code_lbl"].set_text(str(res.get("label", "Captured")))
                    sc = res.get("raw_scancode")
                    sc_txt = f" · Scan 0x{sc:X}" if isinstance(sc, int) else ""
                    if res.get("is_lock_key"):
                        w["row"].set_subtitle(
                            f"Captured OS Lock/Display key from {res.get('device_name', 'evdev')}{sc_txt} — suppressed by daemon"
                        )
                        w["remap_btn"].set_visible(isinstance(sc, int))
                    else:
                        w["row"].set_subtitle(f"Bound from {res.get('device_name', 'evdev')}{sc_txt}")
                        w["remap_btn"].set_visible(False)
                else:
                    w["row"].set_subtitle("Timed out (8s) — ensure user is in 'input' or 'gtbook' group")
                return False

            GLib.idle_add(_finish)

        threading.Thread(target=_worker, daemon=True).start()

    def update_state(self, state: dict[str, Any]) -> None:
        self._updating = True
        try:
            cfg = state.get("config", {})
            self.enabled_row.set_active(bool(cfg.get("extra_keys_enabled", True)))
            self.suppress_lock_row.set_active(bool(cfg.get("suppress_os_lock_keys", True)))
            self.fn_lock_row.set_active(bool(cfg.get("software_fn_lock", False)))

            grab_ok = bool(state.get("uinput_grab_active", False))
            uinput_w = bool(state.get("uinput_writable", False))
            if grab_ok:
                self.interception_row.set_subtitle(
                    "Active (EVIOCGRAB + /dev/uinput) — bound extra & lock keys are swallowed before GNOME/KDE/logind"
                )
            elif uinput_w:
                self.interception_row.set_subtitle(
                    "/dev/uinput writable — restart gtbook-ccd to enable EVIOCGRAB key swallowing"
                )
            else:
                self.interception_row.set_subtitle(
                    "/dev/uinput not writable yet (GNOME user-space guard active; run sudo ./scripts/install.sh for EVIOCGRAB)"
                )

            devs = state.get("hotkey_devices", [])
            if devs:
                names = ", ".join(f"{name}" for _path, name in devs[:4])
                self.devices_row.set_subtitle(f"{len(devs)} readable device(s): {names}")
            else:
                self.devices_row.set_subtitle(
                    "No readable /dev/input/event* devices (join 'input'/'gtbook' group and re-login)"
                )

            bindings = cfg.get("extra_keys", {})
            for slot, widgets in self._slot_widgets.items():
                entry = bindings.get(slot, {})
                ttype = str(entry.get("trigger_type", "keycode"))
                tcode = int(entry.get("trigger_code", 0))
                tcombo = str(entry.get("trigger_combo", ""))
                raw_sc = entry.get("raw_scancode")
                is_lock = bool(entry.get("is_lock_key")) or is_os_lock_trigger(ttype, tcode, tcombo)
                widgets["code_lbl"].set_text(format_key_name(tcode, ttype, tcombo))
                widgets["remap_btn"].set_visible(is_lock and isinstance(raw_sc, int))
                if is_lock:
                    sc_txt = f" (scan 0x{raw_sc:X})" if isinstance(raw_sc, int) else ""
                    widgets["row"].set_subtitle(
                        f"Emits OS Lock/Display-Off key{sc_txt} — suppressed when guard is ON; click 'Remap hwdb' to fix in kernel"
                    )
                act = str(entry.get("action", "cycle_mode"))
                if act in self._action_ids:
                    widgets["action_combo"].set_selected(self._action_ids.index(act))
        finally:
            self._updating = False
