"""Editable Game Automation profiles page (native Linux + Wine/Proton titles)."""

from __future__ import annotations

from typing import Any, Callable

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # type: ignore

_POWER_MODES = ("quiet", "balanced", "gaming")
_FAN_PROFILES = ("oem_auto", "quiet", "balanced", "aggressive", "max")
_REFRESH_RATES = (60, 120)


class _GameProfileEditorWindow(Adw.Window):
    def __init__(
        self,
        parent: Gtk.Window | None,
        running_procs: list[str],
        existing: dict[str, Any] | None,
        on_save: Callable[[dict[str, Any]], None],
    ) -> None:
        super().__init__(
            transient_for=parent,
            modal=True,
            title="Edit Game Profile" if existing else "Add Game Automation",
        )
        self.set_default_size(460, 520)
        self._on_save = on_save
        self._original_key = existing.get("process_key") if existing else None

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.connect("clicked", lambda *_: self.close())
        save_btn = Gtk.Button(label="Save")
        save_btn.add_css_class("suggested-action")
        save_btn.connect("clicked", self._handle_save)
        header.pack_start(cancel_btn)
        header.pack_end(save_btn)
        toolbar.add_top_bar(header)

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title="Process & Target Hardware Profile")
        page.add(group)

        self.name_row = Adw.EntryRow(title="Display Name")
        self.name_row.set_text(str(existing.get("display_name", "")) if existing else "")
        group.add(self.name_row)

        self.proc_row = Adw.EntryRow(title="Process / Executable (e.g. cs2, eldenring.exe)")
        self.proc_row.set_text(str(existing.get("process_key", "")) if existing else "")
        group.add(self.proc_row)

        if running_procs:
            proc_choices = ["— Pick a currently running process —", *running_procs[:40]]
            self.pick_row = Adw.ComboRow(
                title="Quick-Fill Running Process",
                model=Gtk.StringList.new(proc_choices),
            )
            self._proc_choices = proc_choices
            self.pick_row.connect("notify::selected", self._on_pick_proc)
            group.add(self.pick_row)

        self.power_row = Adw.ComboRow(
            title="Power Mode",
            model=Gtk.StringList.new(["Quiet", "Balanced", "Gaming"]),
        )
        cur_pm = str(existing.get("power_mode", "gaming")) if existing else "gaming"
        self.power_row.set_selected(_POWER_MODES.index(cur_pm) if cur_pm in _POWER_MODES else 2)
        group.add(self.power_row)

        self.fan_row = Adw.ComboRow(
            title="Fan Profile",
            model=Gtk.StringList.new(["OEM Auto", "Quiet", "Balanced", "Aggressive", "Max Boost"]),
        )
        cur_fp = str(existing.get("fan_profile", "aggressive")) if existing else "aggressive"
        self.fan_row.set_selected(_FAN_PROFILES.index(cur_fp) if cur_fp in _FAN_PROFILES else 3)
        group.add(self.fan_row)

        self.hz_row = Adw.ComboRow(
            title="Target Refresh Rate",
            model=Gtk.StringList.new(["60 Hz", "120 Hz"]),
        )
        cur_hz = int(existing.get("target_refresh_hz", 120)) if existing else 120
        self.hz_row.set_selected(0 if cur_hz <= 60 else 1)
        group.add(self.hz_row)

        self.win_lock_row = Adw.SwitchRow(
            title="Lock Super / Windows Key",
            subtitle="Disable desktop overlay key while game is running",
        )
        self.win_lock_row.set_active(bool(existing.get("win_key_lock", True)) if existing else True)
        group.add(self.win_lock_row)

        self.enabled_row = Adw.SwitchRow(title="Rule Enabled")
        self.enabled_row.set_active(bool(existing.get("enabled", True)) if existing else True)
        group.add(self.enabled_row)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_child(page)
        toolbar.set_content(scrolled)
        self.set_content(toolbar)

    def _on_pick_proc(self, combo: Adw.ComboRow, _pspec) -> None:
        idx = combo.get_selected()
        if idx > 0 and idx < len(self._proc_choices):
            chosen = self._proc_choices[idx]
            self.proc_row.set_text(chosen)
            if not self.name_row.get_text().strip():
                self.name_row.set_text(chosen.replace(".exe", "").replace("_", " ").title())

    def _handle_save(self, _btn: Gtk.Button) -> None:
        proc_key = self.proc_row.get_text().strip().lower()
        if not proc_key:
            return
        display_name = self.name_row.get_text().strip() or proc_key
        payload = {
            "original_key": self._original_key,
            "process_key": proc_key,
            "display_name": display_name,
            "power_mode": _POWER_MODES[self.power_row.get_selected()],
            "fan_profile": _FAN_PROFILES[self.fan_row.get_selected()],
            "target_refresh_hz": _REFRESH_RATES[self.hz_row.get_selected()],
            "win_key_lock": self.win_lock_row.get_active(),
            "enabled": self.enabled_row.get_active(),
        }
        self._on_save(payload)
        self.close()


class AutomationPage(Adw.PreferencesPage):
    def __init__(self, send_cmd: Callable[[str, dict[str, Any]], Any]) -> None:
        super().__init__()
        self.send_cmd = send_cmd
        self.set_title("Game Automation")
        self.set_icon_name("input-gaming-symbolic")
        self._updating = False
        self._rows: list[Adw.ActionRow] = []
        self._last_signature: str = ""

        status_group = Adw.PreferencesGroup(
            title="Autonomous Game Detection",
            description="Watches /proc for native Linux and Wine/Proton executables; snapshots and restores hardware state automatically",
        )
        self.add(status_group)

        self.master_row = Adw.SwitchRow(
            title="Enable Automatic Game Switching",
            subtitle="Applies per-game power, fan curve, refresh rate, and Super-key lock",
        )
        self.master_row.connect("notify::active", self._on_master_toggled)
        status_group.add(self.master_row)

        self.active_row = Adw.ActionRow(title="Current Game Session", subtitle="Idle — watching /proc")
        add_btn = Gtk.Button(label="Add Game")
        add_btn.add_css_class("suggested-action")
        add_btn.set_valign(Gtk.Align.CENTER)
        add_btn.connect("clicked", lambda *_: self._open_editor(None))
        self.active_row.add_suffix(add_btn)
        status_group.add(self.active_row)

        self.profiles_group = Adw.PreferencesGroup(title="Registered Game Profiles (Editable)")
        self.add(self.profiles_group)

    def _on_master_toggled(self, row: Adw.SwitchRow, _pspec) -> None:
        if self._updating:
            return
        self.send_cmd("toggle_game_automation", {"enabled": row.get_active()})

    def _open_editor(self, existing: dict[str, Any] | None) -> None:
        root = self.get_root()
        parent = root if isinstance(root, Gtk.Window) else None
        procs_res = self.send_cmd("list_running_processes", {}) or {}
        procs = list(procs_res.get("processes", []))

        def _save(payload: dict[str, Any]) -> None:
            res = self.send_cmd("save_game_profile", payload) or {}
            if "game_profiles" in res:
                self._rebuild_rows(res["game_profiles"])

        dlg = _GameProfileEditorWindow(parent, procs, existing, _save)
        dlg.present()

    def _delete_profile(self, process_key: str) -> None:
        res = self.send_cmd("delete_game_profile", {"process_key": process_key}) or {}
        if "game_profiles" in res:
            self._rebuild_rows(res["game_profiles"])

    def _rebuild_rows(self, profiles: list[dict[str, Any]]) -> None:
        sig = repr(profiles)
        if sig == self._last_signature:
            return
        self._last_signature = sig

        for row in self._rows:
            self.profiles_group.remove(row)
        self._rows.clear()

        for prof in profiles:
            title = str(prof.get("display_name", prof.get("process_key", "Game")))
            proc = str(prof.get("process_key", ""))
            pm = str(prof.get("power_mode", "gaming")).title()
            fp = str(prof.get("fan_profile", "aggressive")).replace("_", " ").title()
            hz = int(prof.get("target_refresh_hz", 120))
            enabled = bool(prof.get("enabled", True))
            lock_txt = " · Win Lock" if prof.get("win_key_lock", True) else ""
            status_prefix = "" if enabled else "[Disabled] "

            row = Adw.ActionRow(
                title=f"{status_prefix}{title}",
                subtitle=f"Process: {proc} · Power: {pm} · Fan: {fp} · {hz} Hz{lock_txt}",
            )

            edit_btn = Gtk.Button(icon_name="document-edit-symbolic", tooltip_text="Edit Game Profile")
            edit_btn.add_css_class("flat")
            edit_btn.set_valign(Gtk.Align.CENTER)
            edit_btn.connect("clicked", lambda _b, item=dict(prof): self._open_editor(item))
            row.add_suffix(edit_btn)

            del_btn = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Remove Game Profile")
            del_btn.add_css_class("flat")
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.connect("clicked", lambda _b, k=proc: self._delete_profile(k))
            row.add_suffix(del_btn)

            self.profiles_group.add(row)
            self._rows.append(row)

    def update_state(self, state: dict[str, Any]) -> None:
        self._updating = True
        try:
            cfg = state.get("config", {})
            self.master_row.set_active(bool(cfg.get("game_automation_enabled", True)))
            active = state.get("active_game")
            self.active_row.set_subtitle(
                f"Active: {active} (pre-game state snapshot saved)" if active else "Idle — watching /proc"
            )
            profiles = state.get("game_profiles")
            if isinstance(profiles, list):
                self._rebuild_rows(profiles)
        finally:
            self._updating = False
