"""Modular Plugin Manager page."""

from __future__ import annotations

from typing import Any, Callable

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw  # type: ignore

from gtbook_cc.config import PLUGINS_DIR


class PluginsPage(Adw.PreferencesPage):
    def __init__(self, send_cmd: Callable[[str, dict[str, Any]], Any]) -> None:
        super().__init__()
        self.send_cmd = send_cmd
        self.set_title("Plugins")
        self.set_icon_name("application-x-addon-symbolic")
        self._updating = False
        self._rows: dict[str, Adw.SwitchRow] = {}

        self.group = Adw.PreferencesGroup(
            title="Installed Plugins",
            description=f"Drop-in user plugins are loaded from {PLUGINS_DIR}",
        )
        self.add(self.group)

    def update_state(self, state: dict[str, Any]) -> None:
        plugins = state.get("plugins", [])
        self._updating = True
        try:
            for p in plugins:
                pid = p["plugin_id"]
                if pid not in self._rows:
                    row = Adw.SwitchRow(
                        title=f"{p['name']} ({p['version']})",
                        subtitle=f"{p['description']} — by {p['author']}",
                    )
                    row.connect("notify::active", self._on_toggled, pid)
                    self.group.add(row)
                    self._rows[pid] = row
                self._rows[pid].set_active(bool(p.get("enabled", False)))
        finally:
            self._updating = False

    def _on_toggled(self, row: Adw.SwitchRow, _pspec, pid: str) -> None:
        if self._updating:
            return
        self.send_cmd("toggle_plugin", {"plugin_id": pid, "enabled": row.get_active()})
