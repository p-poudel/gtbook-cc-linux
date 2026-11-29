"""System tray icon (AppIndicator3 / AyatanaAppIndicator3) for quick GT Book controls."""

from __future__ import annotations

import shutil
import subprocess
import sys

from gtbook_cc.daemon.ipc import is_daemon_running, send_ipc_command


def _load_indicator_modules():
    import gi  # type: ignore

    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk  # type: ignore

    for ns in ("AyatanaAppIndicator3", "AppIndicator3"):
        try:
            gi.require_version(ns, "0.1")
            mod = __import__(f"gi.repository.{ns}", fromlist=[ns])
            return Gtk, mod
        except (ValueError, ImportError):
            continue
    raise ImportError("Neither AyatanaAppIndicator3 nor AppIndicator3 GI typelib is installed")


def _send(cmd: str, payload: dict | None = None) -> None:
    try:
        send_ipc_command(cmd, payload or {})
    except Exception:
        pass


def main() -> int:
    if not is_daemon_running():
        subprocess.Popen([sys.executable, "-m", "gtbook_cc.daemon.service"], start_new_session=True)

    Gtk, AppIndicator3 = _load_indicator_modules()
    indicator = AppIndicator3.Indicator.new(
        "gtbook-control-center",
        "preferences-system",
        AppIndicator3.IndicatorCategory.HARDWARE,
    )
    indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
    indicator.set_title("GT Book Control Center")

    menu = Gtk.Menu()

    def add_item(label: str, callback) -> None:
        item = Gtk.MenuItem(label=label)
        item.connect("activate", callback)
        menu.append(item)

    def _open_gui(*_) -> None:
        exe = shutil.which("gtbook-cc-gui")
        cmd = [exe] if exe else [sys.executable, "-m", "gtbook_cc.ui.application"]
        subprocess.Popen(cmd, start_new_session=True)

    add_item("Open Control Center", _open_gui)
    menu.append(Gtk.SeparatorMenuItem())

    add_item("Mode: Quiet", lambda *_: _send("set_mode", {"mode": "quiet"}))
    add_item("Mode: Balanced", lambda *_: _send("set_mode", {"mode": "balanced"}))
    add_item("Mode: Gaming", lambda *_: _send("set_mode", {"mode": "gaming"}))
    menu.append(Gtk.SeparatorMenuItem())

    add_item("Fans: Toggle Max Boost", lambda *_: _send("toggle_max_fan"))
    add_item("Fans: OEM Auto", lambda *_: _send("set_fan_profile", {"profile": "oem_auto"}))
    menu.append(Gtk.SeparatorMenuItem())

    add_item("Mecha Bar: Toggle", lambda *_: _send("toggle_mecha"))
    add_item("Mecha Bar: Cycle Mode", lambda *_: _send("cycle_mecha"))
    menu.append(Gtk.SeparatorMenuItem())

    add_item("Refresh Rate: 120 Hz", lambda *_: _send("set_refresh_hz", {"hz": 120}))
    add_item("Refresh Rate: 60 Hz", lambda *_: _send("set_refresh_hz", {"hz": 60}))
    menu.append(Gtk.SeparatorMenuItem())

    def _quit(*_) -> None:
        _send("shutdown")
        Gtk.main_quit()

    add_item("Quit Daemon & Tray", _quit)
    menu.show_all()
    indicator.set_menu(menu)
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
