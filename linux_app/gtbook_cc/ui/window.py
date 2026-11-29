"""Responsive Libadwaita Main Window with NavigationSplitView, Dark Mode, and Keyboard Shortcuts."""

from __future__ import annotations

from typing import Any, Callable

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # type: ignore

from gtbook_cc.ui.pages import (
    AutomationPage,
    DashboardPage,
    DiagnosticsPage,
    HotkeysPage,
    LightingPage,
    PerformancePage,
    PluginsPage,
    PowerDisplayPage,
)


class GTBookMainWindow(Adw.ApplicationWindow):
    def __init__(
        self,
        app: Adw.Application,
        send_cmd: Callable[[str, dict[str, Any]], Any],
        hide_on_close: bool = False,
    ) -> None:
        super().__init__(application=app, title="GT Book Control Center")
        self.send_cmd = send_cmd
        self.set_default_size(1060, 720)
        self.set_size_request(360, 520)

        # Only hide to tray if an embedded daemon is tied to this GUI process
        self.set_hide_on_close(hide_on_close)

        self.split_view = Adw.NavigationSplitView()
        self.set_content(self.split_view)

        # Responsive Breakpoint: collapse sidebar below 760sp
        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 760sp"))
        bp.add_setter(self.split_view, "collapsed", True)
        self.add_breakpoint(bp)

        # Sidebar
        sidebar_toolbar = Adw.ToolbarView()
        sidebar_header = Adw.HeaderBar()
        sidebar_toolbar.add_top_bar(sidebar_header)

        self.nav_list = Gtk.ListBox()
        self.nav_list.add_css_class("navigation-sidebar")
        self.nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.nav_list.connect("row-selected", self._on_nav_selected)

        scrolled_nav = Gtk.ScrolledWindow()
        scrolled_nav.set_child(self.nav_list)
        sidebar_toolbar.set_content(scrolled_nav)

        sidebar_page = Adw.NavigationPage.new(sidebar_toolbar, "GT Book")
        self.split_view.set_sidebar(sidebar_page)

        # Content ViewStack
        content_toolbar = Adw.ToolbarView()
        content_header = Adw.HeaderBar()
        self.theme_btn = Gtk.Button(icon_name="weather-clear-night-symbolic", tooltip_text="Toggle Dark / Light Mode (Ctrl+D)")
        self.theme_btn.connect("clicked", lambda *_: self.toggle_theme())
        content_header.pack_end(self.theme_btn)
        content_toolbar.add_top_bar(content_header)

        self.stack = Adw.ViewStack()
        content_toolbar.set_content(self.stack)

        self.content_page = Adw.NavigationPage.new(content_toolbar, "Dashboard")
        self.split_view.set_content(self.content_page)

        self.pages: list[tuple[str, str, str, Any]] = [
            ("dashboard", "Dashboard", "utilities-system-monitor-symbolic", DashboardPage(send_cmd)),
            ("performance", "Performance & Fans", "speedometer-symbolic", PerformancePage(send_cmd)),
            ("lighting", "Lighting Studio", "applications-graphics-symbolic", LightingPage(send_cmd)),
            ("power", "Power & Display", "video-display-symbolic", PowerDisplayPage(send_cmd)),
            ("automation", "Game Automation", "input-gaming-symbolic", AutomationPage(send_cmd)),
            ("hotkeys", "Extra Keys", "input-keyboard-symbolic", HotkeysPage(send_cmd)),
            ("plugins", "Plugins", "application-x-addon-symbolic", PluginsPage(send_cmd)),
            ("diagnostics", "Diagnostics & Logs", "security-high-symbolic", DiagnosticsPage(send_cmd)),
        ]

        for slug, title, icon, widget in self.pages:
            self.stack.add_named(widget, slug)
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row_box.set_margin_top(10)
            row_box.set_margin_bottom(10)
            row_box.set_margin_start(8)
            row_box.set_margin_end(8)
            row_box.append(Gtk.Image.new_from_icon_name(icon))
            row_box.append(Gtk.Label(label=title, xalign=0.0))
            row = Gtk.ListBoxRow(child=row_box)
            row._slug = slug  # type: ignore[attr-defined]
            row._title = title  # type: ignore[attr-defined]
            self.nav_list.append(row)

        first_row = self.nav_list.get_row_at_index(0)
        if first_row:
            self.nav_list.select_row(first_row)

        self._install_keyboard_shortcuts()
        self.refresh_state()
        GLib.timeout_add_seconds(2, self._periodic_refresh)

    def _install_keyboard_shortcuts(self) -> None:
        controller = Gtk.ShortcutController()
        controller.set_scope(Gtk.ShortcutScope.MANAGED)
        for idx in range(len(self.pages)):
            shortcut = Gtk.Shortcut.new(
                Gtk.ShortcutTrigger.parse_string(f"<Control>{idx + 1}"),
                Gtk.CallbackAction.new(lambda _w, _d, i=idx: self._select_index(i)),
            )
            controller.add_shortcut(shortcut)

        controller.add_shortcut(
            Gtk.Shortcut.new(
                Gtk.ShortcutTrigger.parse_string("<Control>d"),
                Gtk.CallbackAction.new(lambda *_: self.toggle_theme() or True),
            )
        )
        controller.add_shortcut(
            Gtk.Shortcut.new(
                Gtk.ShortcutTrigger.parse_string("F1"),
                Gtk.CallbackAction.new(lambda *_: self._select_index(len(self.pages) - 1)),
            )
        )
        self.add_controller(controller)

    def _select_index(self, idx: int) -> bool:
        row = self.nav_list.get_row_at_index(idx)
        if row:
            self.nav_list.select_row(row)
        return True

    def _on_nav_selected(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        slug = getattr(row, "_slug", "dashboard")
        title = getattr(row, "_title", "Dashboard")
        self.stack.set_visible_child_name(slug)
        self.content_page.set_title(title)
        self.split_view.set_show_content(True)
        if slug == "diagnostics":
            self.pages[-1][3].refresh_logs()

    def toggle_theme(self) -> None:
        mgr = Adw.StyleManager.get_default()
        if mgr.get_dark():
            mgr.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        else:
            mgr.set_color_scheme(Adw.ColorScheme.FORCE_DARK)

    def refresh_state(self) -> None:
        state = self.send_cmd("get_state", {})
        if not state:
            return
        for _slug, _title, _icon, page in self.pages:
            page.update_state(state)

    def _periodic_refresh(self) -> bool:
        if self.is_visible():
            self.refresh_state()
        return True
