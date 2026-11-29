"""GTK4 / Libadwaita Application entry point."""

from __future__ import annotations

import sys
from typing import Any

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio  # type: ignore

from gtbook_cc import __app_id__
from gtbook_cc.daemon.ipc import is_daemon_running, send_ipc_command
from gtbook_cc.daemon.service import GTBookDaemon
from gtbook_cc.ui.window import GTBookMainWindow


class GTBookControlApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=__app_id__,
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self._embedded_daemon: GTBookDaemon | None = None
        self._window: GTBookMainWindow | None = None

    def _send_cmd(self, cmd: str, payload: dict[str, Any]) -> Any:
        if self._embedded_daemon is not None:
            return self._embedded_daemon.handle_command(cmd, payload)
        try:
            return send_ipc_command(cmd, payload)
        except Exception:
            # Start embedded daemon if background service wasn't started yet
            if self._embedded_daemon is None:
                self._embedded_daemon = GTBookDaemon()
                self._embedded_daemon.start()
            return self._embedded_daemon.handle_command(cmd, payload)

    def do_activate(self) -> None:
        try:
            if not hasattr(Adw, "NavigationSplitView"):
                ver = f"{Adw.get_major_version()}.{Adw.get_minor_version()}.{Adw.get_micro_version()}"
                print(
                    f"gtbook-cc-gui requires Libadwaita >= 1.4 (found {ver}).",
                    file=sys.stderr,
                )
                self.quit()
                return

            if not is_daemon_running() and self._embedded_daemon is None:
                self._embedded_daemon = GTBookDaemon()
                self._embedded_daemon.start()

            if self._window is None:
                self._window = GTBookMainWindow(
                    self,
                    self._send_cmd,
                    hide_on_close=self._embedded_daemon is not None,
                )
            self._window.set_visible(True)
            self._window.present()
        except Exception:
            import traceback

            traceback.print_exc()
            self.quit()

    def do_shutdown(self) -> None:
        if self._embedded_daemon is not None:
            self._embedded_daemon.stop()
            self._embedded_daemon = None
        Adw.Application.do_shutdown(self)


def main(argv: list[str] | None = None) -> int:
    app = GTBookControlApp()
    args = [sys.argv[0]] if argv is None else list(argv)
    return app.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
