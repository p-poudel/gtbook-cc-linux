"""Diagnostics, Hardware Group Audit, and Encrypted Log Viewer page."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # type: ignore

from gtbook_cc.security.permissions import check_group_membership


class DiagnosticsPage(Adw.PreferencesPage):
    def __init__(self, send_cmd: Callable[[str, dict[str, Any]], Any]) -> None:
        super().__init__()
        self.send_cmd = send_cmd
        self.set_title("Diagnostics & Logs")
        self.set_icon_name("security-high-symbolic")

        cap_group = Adw.PreferencesGroup(
            title="Hardware & Security Audit",
            description="Verifies 'gtbook' hardware group membership, udev rules, and kernel drivers",
        )
        self.add(cap_group)

        self.group_row = Adw.ActionRow(title="Hardware Permission Group (gtbook)", subtitle="Checking…")
        cap_group.add(self.group_row)

        self.acpi_row = Adw.ActionRow(title="ACPI WMBA (/proc/acpi/call)", subtitle="Checking…")
        cap_group.add(self.acpi_row)

        self.ec_row = Adw.ActionRow(title="EC Sysfs Debug (/sys/kernel/debug/ec/ec0/io)", subtitle="Checking…")
        cap_group.add(self.ec_row)

        self.usb_row = Adw.ActionRow(title="BYD USB HID Controller (340E:8002)", subtitle="Checking…")
        cap_group.add(self.usb_row)

        self.uart_row = Adw.ActionRow(title="Rear Mecha Bar UART (SerialIoUart1)", subtitle="Checking…")
        cap_group.add(self.uart_row)

        # Encrypted Diagnostic Logs
        log_group = Adw.PreferencesGroup(
            title="Encrypted Local Diagnostic Logs",
            description="Tamper-evident AES-256-GCM encrypted logs decrypted on-demand for troubleshooting",
        )
        self.add(log_group)

        ctrl_row = Adw.ActionRow(title="Log Controls", subtitle="Cipher: AES-256-GCM")
        self.cipher_row = ctrl_row
        refresh_btn = Gtk.Button(label="Decrypt & Refresh")
        refresh_btn.add_css_class("suggested-action")
        refresh_btn.set_valign(Gtk.Align.CENTER)
        refresh_btn.connect("clicked", lambda *_: self.refresh_logs())
        ctrl_row.add_suffix(refresh_btn)
        log_group.add(ctrl_row)

        self.log_view = Gtk.TextView(editable=False, cursor_visible=False)
        self.log_view.set_monospace(True)
        self.log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        scroll = Gtk.ScrolledWindow(min_content_height=240)
        scroll.set_child(self.log_view)
        log_group.add(Adw.PreferencesRow(child=scroll, activatable=False))

    def refresh_logs(self) -> None:
        res = self.send_cmd("get_logs", {"limit": 80})
        if not res:
            return
        self.cipher_row.set_subtitle(f"Cipher: {res.get('cipher', 'AES-256-GCM')}")
        lines = []
        for rec in res.get("records", []):
            ts = datetime.fromtimestamp(rec["ts"]).strftime("%H:%M:%S")
            lines.append(f"[{ts}] {rec['level']:<5} {rec['component']}: {rec['event']} {rec['details']}")
        buf = self.log_view.get_buffer()
        buf.set_text("\n".join(lines) if lines else "No diagnostic events recorded yet.")

    def update_state(self, state: dict[str, Any]) -> None:
        caps = state.get("capabilities", {})
        grp = check_group_membership()
        self.group_row.set_subtitle(
            f"Exists={grp.group_exists} · UserInGroup={grp.user_in_group} · Dialout={grp.dialout_member}"
        )
        self.acpi_row.set_subtitle(
            f"Present={caps.get('acpi_call_present')} · Writable={caps.get('acpi_call_writable')}"
        )
        self.ec_row.set_subtitle(
            f"Present={caps.get('ec_sys_present')} · Readable={caps.get('ec_sys_readable')}"
        )
        self.usb_row.set_subtitle(
            f"USB={caps.get('usb_byd_present')} · hidraw={caps.get('hidraw_devices') or 'none'}"
        )
        self.uart_row.set_subtitle(
            f"Path={caps.get('serial_uart_path') or 'none'} · Writable={caps.get('serial_uart_writable')}"
        )
