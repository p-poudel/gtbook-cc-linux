"""Automated verification suite for gtbook_cc backend, security, HAL, plugins, and IPC."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gtbook_cc.config import AppConfig
from gtbook_cc.daemon.ipc import IpcServer, send_ipc_command
from gtbook_cc.daemon.service import GTBookDaemon
from gtbook_cc.engines.fan_curve import FAN_CURVE_PRESETS, FanCurveGovernor, interpolate_fan_speed
from gtbook_cc.engines.game_automation import GameAutomationGovernor, GameProfile
from gtbook_cc.engines.lighting import CUSTOM_MOTION_EFFECTS, compute_audio_eq_bands, render_custom_motion
from gtbook_cc.hal.hotkeys import (
    EV_KEY,
    EV_MSC,
    KEY_LEFTMETA,
    KEY_RIGHTMETA,
    MSC_SCAN,
    LinuxHotkeyListener,
    build_hwdb_remap_entry,
)
from gtbook_cc.hal.linux_platform import (
    parse_kscreen_current_hz,
    parse_kscreen_output,
    parse_mutter_current_hz,
    parse_wlr_current_hz,
    parse_wlr_randr_output,
    parse_xrandr_current_hz,
    parse_xrandr_output,
    select_mutter_mode_and_monitors,
    set_super_key_locked_detailed,
)
from gtbook_cc.hal.mecha_serial import build_mecha_packet
from gtbook_cc.hal.registry import DriverRegistry, HardwareFacade
from gtbook_cc.hal.usb_hid import (
    build_byd_packet,
    build_fan_notify_packet,
    build_keyboard_packet,
    build_zone_packet,
    parse_rx_telemetry,
)
from gtbook_cc.hal.wmba import EC_CPU_PWM_MAX_FULL, EC_GPU_PWM_MAX_FULL, full_fan_thresholds, scale_fan_pwm
from gtbook_cc.plugins.base import PluginContext
from gtbook_cc.plugins.manager import PluginManager
from gtbook_cc.security.encrypted_log import EncryptedDiagnosticLogger, LogIntegrityError
from gtbook_cc.security.permissions import (
    PermissionErrorDetail,
    audit_hardware_paths,
    check_group_membership,
    safe_resolve_within,
    validate_ec_write_address,
)


class TestHardwarePackets(unittest.TestCase):
    def test_byd_usb_packet_checksum(self) -> None:
        pkt = build_keyboard_packet("always", 255, 64, 128, 200)
        self.assertEqual(len(pkt), 64)
        self.assertEqual(pkt[0], 0x06)
        self.assertEqual(pkt[1], 0x11)
        self.assertEqual(pkt[7:11], bytes([255, 64, 128, 200]))
        self.assertEqual(pkt[63], sum(pkt[1:63]) & 0xFF)

    def test_zone_packets(self) -> None:
        p1 = build_zone_packet(1, 0, 10, 20, 30, 255)
        p4 = build_zone_packet(4, 2, 10, 20, 30, 255)
        self.assertEqual(p1[1], (6 << 4) | 0)
        self.assertEqual(p4[1], (7 << 4) | (4 | 2))

    def test_fan_notify_packet(self) -> None:
        pkt = build_fan_notify_packet("gaming")
        self.assertEqual(pkt[1], (4 << 4) | 2)
        self.assertEqual(pkt[63], sum(pkt[1:63]) & 0xFF)

    def test_mecha_serial_packet(self) -> None:
        pkt = build_mecha_packet("rhythm", 255, 100, 50, brightness_pct=100, speed=3, audio_bands=(10, 20, 30, 40))
        self.assertEqual(len(pkt), 17)
        self.assertEqual(pkt[0], 0x34)
        self.assertEqual(pkt[1], 0x0E)
        self.assertEqual(pkt[2], 3)
        self.assertEqual((pkt[3], pkt[5], pkt[7]), (255, 100, 50))
        self.assertEqual(pkt[10], 44)
        self.assertEqual(tuple(pkt[12:16]), (10, 20, 30, 40))

    def test_rx_telemetry_parse(self) -> None:
        buf = bytearray(64)
        buf[9] = 32
        buf[10] = 34
        buf[11] = 65
        buf[12] = 61
        parsed = parse_rx_telemetry(bytes(buf))
        self.assertEqual(parsed["cpu_fan_rpm"], 3200)
        self.assertEqual(parsed["gpu_fan_rpm"], 3400)
        self.assertEqual(parsed["cpu_temp"], 65)

    def test_ec_fan_pwm_never_overflows_255(self) -> None:
        # Must stay strictly within BYD N16 EC hardware ceiling (144 CPU / 183 GPU)
        self.assertEqual(full_fan_thresholds(1, allow_full_blast=True), (EC_CPU_PWM_MAX_FULL, EC_GPU_PWM_MAX_FULL))
        c100, g100 = scale_fan_pwm(100, 100, system_mode_val=2)
        self.assertEqual((c100, g100), (144, 183))
        self.assertLess(c100, 255)
        self.assertLess(g100, 255)
        c0, g0 = scale_fan_pwm(0, 0, system_mode_val=1)
        self.assertEqual((c0, g0), (0, 0))


class TestSecurityAndEncryptedLogs(unittest.TestCase):
    def test_ec_allowlist_blocks_arbitrary_write(self) -> None:
        self.assertEqual(validate_ec_write_address(0x40), 0x40)
        with self.assertRaises(PermissionErrorDetail):
            validate_ec_write_address(0xFF)

    def test_path_traversal_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            safe = safe_resolve_within(base, "preset.json")
            self.assertTrue(str(safe).startswith(str(base.resolve())))
            with self.assertRaises(PermissionErrorDetail):
                safe_resolve_within(base, "../etc/passwd")

    def test_permission_denied_parent_dir_does_not_crash(self) -> None:
        with mock.patch("gtbook_cc.security.permissions.os.stat", side_effect=PermissionError(13, "Permission denied")):
            status = check_group_membership()
            self.assertEqual(status.device_checks["/sys/kernel/debug/ec/ec0/io"], "permission denied")
        with mock.patch.object(Path, "stat", side_effect=PermissionError(13, "Permission denied")):
            audit = audit_hardware_paths(["/sys/kernel/debug/ec/ec0/io"])
            self.assertEqual(audit, [("/sys/kernel/debug/ec/ec0/io", False, "permission denied")])

    def test_encrypted_log_roundtrip_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            logger = EncryptedDiagnosticLogger(log_dir=tdir / "logs", key_path=tdir / ".key")
            logger.info("hal", "mode_change", mode="gaming")
            logger.warn("fan", "temp_high", cpu=88)

            records = logger.read_logs(limit=10)
            self.assertEqual(len(records), 2)
            self.assertEqual(records[0].details["mode"], "gaming")
            self.assertEqual(records[1].level, "WARN")

            raw_text = logger.log_file.read_text(encoding="ascii")
            self.assertNotIn("gaming", raw_text)

            lines = raw_text.splitlines()
            tampered = lines[0][:-4] + ("AAAA" if not lines[0].endswith("AAAA") else "BBBB")
            logger.log_file.write_text(tampered + "\n", encoding="ascii")
            with self.assertRaises(LogIntegrityError):
                logger.read_logs(limit=10)


class TestEnginesAndPlugins(unittest.TestCase):
    def test_fan_curve_interpolation_hysteresis_and_max_mode(self) -> None:
        pts = [(40.0, 20.0), (80.0, 100.0)]
        self.assertEqual(interpolate_fan_speed(60.0, pts), 60)

        # Aggressive at 55C must be progressive (~38%), NOT full blast (100%)
        agg_55 = interpolate_fan_speed(55.0, FAN_CURVE_PRESETS["aggressive"])
        self.assertLess(agg_55, 50)

        gov = FanCurveGovernor(hysteresis_c=3.0, deadband_pct=2)
        d1 = gov.evaluate(75.0, 60.0, "balanced")
        self.assertTrue(d1.apply_pwm)
        self.assertFalse(d1.full_fan)
        # Drop by 1C -> hysteresis should keep fan from hunting down
        d2 = gov.evaluate(74.0, 60.0, "balanced")
        self.assertFalse(d2.apply_pwm)

        # Max mode sets full_fan=True once and keeps it sustained without re-writing 255
        d_max1 = gov.evaluate(50.0, 50.0, "max")
        self.assertTrue(d_max1.apply_pwm)
        self.assertTrue(d_max1.full_fan)
        d_max2 = gov.evaluate(50.0, 50.0, "max")
        self.assertFalse(d_max2.apply_pwm)

    def test_custom_motion_effects_and_eq(self) -> None:
        for eff in CUSTOM_MOTION_EFFECTS:
            zones = render_custom_motion(eff, 12, "Left to Right", (0, 240, 255), (255, 0, 128))
            self.assertEqual(set(zones.keys()), {1, 2, 3, 4})
        bands = compute_audio_eq_bands([0.25, -0.25] * 64)
        self.assertEqual(len(bands), 4)

    def test_game_automation_crud_and_snapshot_restore(self) -> None:
        gov = GameAutomationGovernor()
        gov.add_or_update_profile(
            GameProfile(
                process_key="mycustomgame.bin",
                display_name="My Custom Game",
                power_mode="gaming",
                fan_profile="max",
                target_refresh_hz=120,
                win_key_lock=True,
                enabled=True,
            )
        )
        evt, prof = gov.poll({"mycustomgame.bin"}, {"performance_mode": "quiet", "fan_profile": "oem_auto"})
        self.assertEqual(evt, "started")
        self.assertEqual(prof.display_name, "My Custom Game")
        evt2, snap = gov.poll({"bash"}, {})
        self.assertEqual(evt2, "stopped")
        self.assertEqual(snap["performance_mode"], "quiet")

        # Rename & delete persistence
        gov.add_or_update_profile(
            GameProfile(process_key="renamed.bin", display_name="Renamed Game"),
            original_key="mycustomgame.bin",
        )
        self.assertFalse(gov.remove_profile("mycustomgame.bin"))
        self.assertTrue(gov.remove_profile("renamed.bin"))
        # Reloading with initialized=True preserves deletions
        gov2 = GameAutomationGovernor(saved_profiles=gov.list_profiles(), initialized=True)
        keys = {p["process_key"] for p in gov2.list_profiles()}
        self.assertNotIn("renamed.bin", keys)

    def test_extra_keys_listener_matching_and_capture(self) -> None:
        modes: list[str] = []
        actions: list[str] = []
        bindings = {
            "key_1": {"trigger_type": "keycode", "trigger_code": 148, "action": "cycle_mode"},
            "key_2": {"trigger_type": "scancode", "trigger_code": 0xE074, "action": "toggle_max_fan"},
            "key_3": {"trigger_type": "keycode", "trigger_code": 202, "action": "open_gui"},
        }
        listener = LinuxHotkeyListener(
            get_bindings=lambda: bindings,
            on_action=lambda act, _src: actions.append(act),
            on_mode_direct=lambda mode, _src: modes.append(mode),
            is_enabled=lambda: True,
        )
        # F15..F17 hardware keys
        self.assertEqual(listener.match_and_dispatch(EV_KEY, 187, 1), "mode:gaming")
        self.assertEqual(modes[-1], "gaming")
        # Configured keycode
        self.assertEqual(listener.match_and_dispatch(EV_KEY, 148, 1), "cycle_mode")
        # Raw unmapped AT scancode
        self.assertEqual(listener.match_and_dispatch(EV_MSC, MSC_SCAN, 0xE074), "toggle_max_fan")
        self.assertEqual(actions, ["cycle_mode", "toggle_max_fan"])

    def test_extra_keys_swallow_lock_key_and_super_l_macro(self) -> None:
        forwarded: list[tuple[int, int, int]] = []

        class FakeUinput:
            is_open = True

            def open(self) -> bool:
                return True

            def write_event(self, t: int, c: int, v: int) -> None:
                forwarded.append((t, c, v))

            def close(self) -> None:
                pass

        actions: list[str] = []
        bindings = {
            "key_1": {"trigger_type": "keycode", "trigger_code": 152, "action": "toggle_max_fan"},
            "key_2": {
                "trigger_type": "combo",
                "trigger_code": 125,
                "trigger_combo": "125+38",
                "action": "cycle_mode",
            },
        }
        listener = LinuxHotkeyListener(
            get_bindings=lambda: bindings,
            on_action=lambda act, _src: actions.append(act),
            on_mode_direct=lambda _m, _s: None,
            is_enabled=lambda: True,
            virtual_keyboard=FakeUinput(),  # type: ignore[arg-type]
        )

        # Normal key KEY_A (30) MUST be forwarded to virtual keyboard
        listener.match_and_dispatch(EV_KEY, 30, 1, fd=10, grabbed=True)
        listener.match_and_dispatch(EV_KEY, 30, 0, fd=10, grabbed=True)
        self.assertEqual(forwarded, [(EV_KEY, 30, 1), (EV_KEY, 30, 0)])

        # KEY_COFFEE (152 = ScreenLock) MUST trigger action and be swallowed (press & release)
        forwarded.clear()
        self.assertEqual(listener.match_and_dispatch(EV_KEY, 152, 1, fd=10, grabbed=True), "toggle_max_fan")
        listener.match_and_dispatch(EV_KEY, 152, 0, fd=10, grabbed=True)
        self.assertEqual(forwarded, [])

        # Firmware Super+L (125 + 38 within 50ms) MUST trigger combo action and swallow BOTH keys
        listener.match_and_dispatch(EV_KEY, 125, 1, fd=10, grabbed=True)
        self.assertEqual(listener.match_and_dispatch(EV_KEY, 38, 1, fd=10, grabbed=True), "cycle_mode")
        listener.match_and_dispatch(EV_KEY, 38, 0, fd=10, grabbed=True)
        listener.match_and_dispatch(EV_KEY, 125, 0, fd=10, grabbed=True)
        self.assertEqual(forwarded, [])
        self.assertEqual(actions, ["toggle_max_fan", "cycle_mode"])

        # hwdb rule generation sanitizes device name and formats hex scancode
        hwdb = build_hwdb_remap_entry("AT Translated Set 2 keyboard\nBAD", 0xE073, "prog1")
        self.assertIn("KEYBOARD_KEY_e073=prog1", hwdb)
        self.assertNotIn("\nBAD", hwdb)

    def test_win_key_lock_swallows_meta_via_uinput_and_fixes_gsettings(self) -> None:
        forwarded: list[tuple[int, int, int]] = []

        class FakeUinput:
            is_open = True

            def open(self) -> bool:
                return True

            def write_event(self, t: int, c: int, v: int) -> None:
                forwarded.append((t, c, v))

            def close(self) -> None:
                pass

        win_locked = True
        listener = LinuxHotkeyListener(
            get_bindings=lambda: {
                "key_1": {"trigger_type": "combo", "trigger_code": 125, "trigger_combo": "125+38", "action": "cycle_mode"}
            },
            on_action=lambda _a, _s: None,
            on_mode_direct=lambda _m, _s: None,
            is_enabled=lambda: True,
            is_win_locked=lambda: win_locked,
            virtual_keyboard=FakeUinput(),  # type: ignore[arg-type]
        )

        # Standalone LEFTMETA (even with Super+L combo configured) & RIGHTMETA must be swallowed when locked
        listener.match_and_dispatch(EV_KEY, KEY_LEFTMETA, 1, fd=5, grabbed=True)
        listener.match_and_dispatch(EV_KEY, KEY_LEFTMETA, 0, fd=5, grabbed=True)
        listener.match_and_dispatch(EV_KEY, KEY_RIGHTMETA, 1, fd=5, grabbed=True)
        listener.match_and_dispatch(EV_KEY, KEY_RIGHTMETA, 0, fd=5, grabbed=True)
        self.assertEqual(forwarded, [])

        # Unlocking restores normal forwarding
        win_locked = False
        listener.match_and_dispatch(EV_KEY, KEY_RIGHTMETA, 1, fd=5, grabbed=True)
        listener.match_and_dispatch(EV_KEY, KEY_RIGHTMETA, 0, fd=5, grabbed=True)
        self.assertEqual(forwarded, [(EV_KEY, KEY_RIGHTMETA, 1), (EV_KEY, KEY_RIGHTMETA, 0)])

        # Verify GNOME gsettings receives actual empty string "" (NOT "''") and reset on unlock
        calls: list[list[str]] = []
        with (
            mock.patch("gtbook_cc.hal.linux_platform._graphical_env", return_value={"XDG_CURRENT_DESKTOP": "GNOME", "WAYLAND_DISPLAY": "wayland-0"}),
            mock.patch("gtbook_cc.hal.linux_platform.shutil.which", side_effect=lambda b: f"/usr/bin/{b}" if b == "gsettings" else None),
            mock.patch("gtbook_cc.hal.linux_platform._run", side_effect=lambda cmd: calls.append(cmd) or "'Super_L'"),
        ):
            res_lock = set_super_key_locked_detailed(True, uinput_grab_active=True)
            res_unlock = set_super_key_locked_detailed(False, uinput_grab_active=True)
        self.assertTrue(res_lock["applied"])
        self.assertIn("uinput-evdev", res_lock["methods"])
        self.assertIn("gnome-mutter", res_lock["methods"])
        self.assertIn(["gsettings", "set", "org.gnome.mutter", "overlay-key", ""], calls)
        self.assertIn(["gsettings", "reset", "org.gnome.mutter", "overlay-key"], calls)
        self.assertTrue(res_unlock["applied"])

    def test_refresh_rate_parsers_for_mutter_kde_wlroots_xrandr(self) -> None:
        # 1. KDE kscreen-doctor -o with ANSI colors & fractional 120 Hz
        kscreen_sample = (
            "\x1b[01;32mOutput:\x1b[0;0m 1 eDP-1 \x1b[01;32menabled\x1b[0;0m connected "
            "Modes: 0:2560x1600@60.00*! 1:2560x1600@119.99 2:1920x1200@120.00\n"
        )
        self.assertEqual(parse_kscreen_output(kscreen_sample, 120), ("eDP-1", "1"))
        self.assertEqual(parse_kscreen_output(kscreen_sample, 60), ("eDP-1", "0"))

        # 2. wlroots wlr-randr preserving panel 2560x1600 resolution
        wlr_sample = (
            'eDP-1 "Unknown Panel"\n'
            "  Enabled: yes\n"
            "  Modes:\n"
            "    2560x1600 px, 120.002000 Hz\n"
            "    2560x1600 px, 60.001000 Hz (preferred, current)\n"
        )
        self.assertEqual(parse_wlr_randr_output(wlr_sample, 120), ("eDP-1", "2560x1600@120.002000Hz"))

        # 3. xrandr preferring internal eDP-1 over HDMI-1
        xrandr_sample = (
            "HDMI-1 connected 1920x1080+2560+0\n"
            "   1920x1080     60.00*\n"
            "eDP-1 connected primary 2560x1600+0+0\n"
            "   2560x1600    119.99 +  60.00*\n"
        )
        self.assertEqual(parse_xrandr_output(xrandr_sample, 120), ("eDP-1", "2560x1600", "119.99"))

        # 4. GNOME Mutter GetCurrentState tuple mode matching
        mutter_state = (
            42,
            [
                (
                    ("eDP-1", "BOE", "0x0B", "0"),
                    [
                        ("2560x1600@60.0", 2560, 1600, 60.001, 1.0, [1.0, 2.0], {"is-current": True}),
                        ("2560x1600@120.0", 2560, 1600, 119.998, 1.0, [1.0, 2.0], {}),
                    ],
                    {},
                )
            ],
            [
                (0, 0, 1.0, 0, True, [("eDP-1", "BOE", "0x0B", "0")], {}),
            ],
            {},
        )
        selected = select_mutter_mode_and_monitors(mutter_state, 120)
        self.assertIsNotNone(selected)
        serial, logical_payload, chosen_hz = selected  # type: ignore[misc]
        self.assertEqual(serial, 42)
        self.assertAlmostEqual(chosen_hz, 119.998, places=2)
        self.assertEqual(logical_payload[0][5][0][1], "2560x1600@120.0")
        self.assertEqual(parse_mutter_current_hz(mutter_state), 60)
        self.assertEqual(parse_kscreen_current_hz(kscreen_sample), 60)
        self.assertEqual(parse_wlr_current_hz(wlr_sample), 60)
        self.assertEqual(parse_xrandr_current_hz(xrandr_sample), 60)

    def test_plugin_manager_discovery_and_user_plugin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp)
            (pdir / "sample_user_plugin.py").write_text(
                "from gtbook_cc.plugins.base import GTBookPlugin, PluginMetadata\n"
                "class DemoPlugin(GTBookPlugin):\n"
                "    metadata = PluginMetadata('user.demo', 'Demo', '1.0', 'Test', 'User plugin')\n"
                "    def on_load(self, ctx):\n"
                "        self.loaded = True\n",
                encoding="utf-8",
            )
            cfg = AppConfig()
            facade = HardwareFacade(DriverRegistry())
            logger = EncryptedDiagnosticLogger(log_dir=pdir / "logs", key_path=pdir / ".k")
            mgr = PluginManager(PluginContext(cfg, facade, logger), plugins_dir=pdir)
            items = mgr.discover()
            ids = {p["plugin_id"] for p in items}
            self.assertIn("builtin.battery_guard", ids)
            self.assertIn("user.demo", ids)
            self.assertTrue(mgr.enable("user.demo"))


class TestDaemonAndIpc(unittest.TestCase):
    def test_ipc_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sock = Path(tmp) / "test.sock"
            srv = IpcServer(lambda cmd, payload: {"echo": cmd, "val": payload.get("x")}, sock_path=sock)
            srv.start()
            try:
                res = send_ipc_command("ping", {"x": 42}, sock_path=sock)
                self.assertEqual(res["echo"], "ping")
                self.assertEqual(res["val"], 42)
            finally:
                srv.stop()

    def test_daemon_command_handling_max_fan_and_games(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "cfg.json"
            cfg = AppConfig()
            # Avoid overwriting user's real config in unit test by stubbing save
            cfg.save = lambda: cfg_file.write_text("{}", encoding="utf-8")  # type: ignore[method-assign]
            daemon = GTBookDaemon(cfg)
            res = daemon.handle_command("set_mode", {"mode": "gaming"})
            self.assertEqual(res["mode"], "gaming")

            # Max Fan toggle sets max and restores balanced
            daemon.handle_command("set_fan_profile", {"profile": "balanced"})
            r_on = daemon.handle_command("toggle_max_fan", {"enabled": True})
            self.assertEqual(r_on["fan_profile"], "max")
            r_off = daemon.handle_command("toggle_max_fan", {"enabled": False})
            self.assertEqual(r_off["fan_profile"], "balanced")

            # Save and delete game profile via IPC
            daemon.handle_command(
                "save_game_profile",
                {"process_key": "testgame.bin", "display_name": "Test Game", "power_mode": "gaming"},
            )
            state = daemon.handle_command("get_state", {})
            self.assertIn("game_profiles", state)
            self.assertTrue(any(p["process_key"] == "testgame.bin" for p in state["game_profiles"]))
            del_res = daemon.handle_command("delete_game_profile", {"process_key": "testgame.bin"})
            self.assertTrue(del_res["removed"])

    def test_cli_gui_strips_subcommand_arg(self) -> None:
        import types
        from gtbook_cc import cli

        received: list[list[str] | None] = []
        fake_mod = types.ModuleType("gtbook_cc.ui.application")
        fake_mod.main = lambda argv=None: (received.append(argv), 0)[1]  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {"gtbook_cc.ui.application": fake_mod}):
            rc = cli.main(["gui"])
        self.assertEqual(rc, 0)
        self.assertEqual(received, [[sys.argv[0]]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
