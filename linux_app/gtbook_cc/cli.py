"""Unified CLI entry point (gtbook-cc) for headless scripting, daemon control, and encrypted log inspection."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from gtbook_cc.config import AppConfig
from gtbook_cc.daemon.ipc import is_daemon_running, send_ipc_command
from gtbook_cc.hal.registry import HardwareFacade
from gtbook_cc.security.encrypted_log import EncryptedDiagnosticLogger
from gtbook_cc.security.permissions import check_group_membership


def _dispatch(cmd: str, payload: dict, direct_fn) -> dict:
    if is_daemon_running():
        return send_ipc_command(cmd, payload)
    return direct_fn()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="gtbook-cc",
        description="Infinix GT Book Linux Control Center CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Show live hardware telemetry & capabilities")
    sub.add_parser("doctor", help="Audit 'gtbook' hardware group permissions & kernel interfaces")

    p_mode = sub.add_parser("mode", help="Set performance mode (quiet | balanced | gaming)")
    p_mode.add_argument("value", choices=("quiet", "balanced", "gaming"))

    p_fan = sub.add_parser("fan", help="Set fan profile or toggle max boost")
    p_fan.add_argument("profile", choices=("oem_auto", "quiet", "balanced", "aggressive", "max", "off"))

    p_keys = sub.add_parser("keys", help="Inspect or capture extra laptop hardware keys (evdev)")
    p_keys.add_argument("--listen", action="store_true", help="Print live evdev keycodes and raw scancodes")
    p_keys.add_argument("--timeout", type=float, default=15.0, help="Listen duration in seconds")

    p_gpu = sub.add_parser("gpu", help="Set GPU MUX mode (dgpu | hybrid | igpu)")
    p_gpu.add_argument("mode", choices=("dgpu", "hybrid", "igpu"))

    p_mecha = sub.add_parser("mecha", help="Control rear Mecha Bar")
    p_mecha.add_argument("action", choices=("on", "off", "toggle", "cycle"))
    p_mecha.add_argument("--mode", default="always_on")
    p_mecha.add_argument("--rgb", nargs=3, type=int, metavar=("R", "G", "B"), default=[0, 220, 255])
    p_mecha.add_argument("--brightness", type=int, default=80)

    p_kb = sub.add_parser("rgb", help="Set keyboard RGB")
    p_kb.add_argument("r", type=int)
    p_kb.add_argument("g", type=int)
    p_kb.add_argument("b", type=int)
    p_kb.add_argument("--brightness", type=int, default=255)
    p_kb.add_argument("--mode", default="always")

    p_logs = sub.add_parser("logs", help="Decrypt and view local diagnostic logs")
    p_logs.add_argument("--decrypt", action="store_true", help="Decrypt local diagnostic entries")
    p_logs.add_argument("--limit", type=int, default=50)
    p_logs.add_argument("--level", choices=("INFO", "WARN", "ERROR"))

    sub.add_parser("daemon", help="Run background daemon (gtbook-ccd)")
    sub.add_parser("tray", help="Run system tray indicator")
    sub.add_parser("gui", help="Launch GTK4/Libadwaita Control Center GUI")

    args = parser.parse_args(argv)
    facade = HardwareFacade()

    if args.command == "status":
        data = _dispatch(
            "get_state",
            {},
            lambda: {"telemetry": facade.collect_telemetry()},
        )
        print(json.dumps(data, indent=2, default=str))
        return 0

    if args.command == "doctor":
        grp = check_group_membership()
        caps = facade.capabilities()
        print(
            json.dumps(
                {"group": grp.__dict__, "capabilities": caps.__dict__},
                indent=2,
            )
        )
        return 0

    if args.command == "mode":
        res = _dispatch("set_mode", {"mode": args.value}, lambda: facade.set_system_mode(args.value))
        print(json.dumps(res))
        return 0

    if args.command == "fan":
        if is_daemon_running():
            if args.profile == "off":
                res = send_ipc_command("toggle_max_fan", {"enabled": False})
            elif args.profile == "max":
                res = send_ipc_command("toggle_max_fan", {"enabled": True})
            else:
                res = send_ipc_command("set_fan_profile", {"profile": args.profile})
        else:
            if args.profile == "max":
                res = facade.set_full_fan(True)
            else:
                facade.disarm_manual_fan()
                res = {"fan_profile": "oem_auto" if args.profile == "off" else args.profile}
        print(json.dumps(res))
        return 0

    if args.command == "keys":
        from gtbook_cc.hal.hotkeys import (
            EV_KEY,
            EV_MSC,
            INPUT_EVENT_SIZE,
            MSC_SCAN,
            discover_keyboard_event_devices,
            format_key_name,
            parse_input_event,
        )
        import os
        import select
        import time

        devs = discover_keyboard_event_devices()
        if not devs:
            print("No readable /dev/input/event* keyboard devices found.")
            print("Ensure you ran 'sudo ./scripts/install.sh' and logged back in (group 'input' / 'gtbook').")
            return 1
        print(f"Listening on {len(devs)} input device(s) for {args.timeout:.0f}s (press your 3 extra keys):")
        for path, name in devs:
            print(f"  - {path}: {name}")
        if args.listen:
            fds: dict[int, str] = {}
            for path, name in devs:
                try:
                    fds[os.open(path, os.O_RDONLY | os.O_NONBLOCK)] = f"{path} ({name})"
                except OSError:
                    pass
            end_at = time.monotonic() + args.timeout
            try:
                while time.monotonic() < end_at and fds:
                    r, _, _ = select.select(list(fds.keys()), [], [], 0.5)
                    for fd in r:
                        chunk = os.read(fd, INPUT_EVENT_SIZE * 16)
                        for off in range(0, len(chunk) - INPUT_EVENT_SIZE + 1, INPUT_EVENT_SIZE):
                            parsed = parse_input_event(chunk[off : off + INPUT_EVENT_SIZE])
                            if parsed is None:
                                continue
                            ev_type, ev_code, ev_val = parsed
                            if ev_type == EV_MSC and ev_code == MSC_SCAN:
                                print(f"[{fds[fd]}] MSC_SCAN = 0x{ev_code:X} -> raw scancode 0x{ev_val:X}")
                            elif ev_type == EV_KEY and ev_val == 1:
                                print(f"[{fds[fd]}] EV_KEY press: code={ev_code} ({format_key_name(ev_code)})")
            except KeyboardInterrupt:
                pass
            finally:
                for fd in fds:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
        return 0

    if args.command == "gpu":
        res = _dispatch("set_gpu_mode", {"mode": args.mode}, lambda: facade.set_gpu_mode(args.mode))
        print(json.dumps(res))
        return 0

    if args.command == "mecha":
        if args.action == "toggle":
            res = _dispatch("toggle_mecha", {}, lambda: {"error": "daemon required for toggle"})
        elif args.action == "cycle":
            res = _dispatch("cycle_mecha", {}, lambda: {"error": "daemon required for cycle"})
        else:
            enabled = args.action == "on"
            res = _dispatch(
                "set_mecha",
                {
                    "enabled": enabled,
                    "mode": args.mode,
                    "color": args.rgb,
                    "brightness_pct": args.brightness,
                },
                lambda: facade.set_mecha_bar(
                    enabled, args.mode, args.rgb[0], args.rgb[1], args.rgb[2], args.brightness
                ),
            )
        print(json.dumps(res))
        return 0

    if args.command == "rgb":
        res = _dispatch(
            "set_keyboard",
            {
                "mode": args.mode,
                "brightness": args.brightness,
                "zones": {str(z): [args.r, args.g, args.b] for z in (1, 2, 3, 4)},
            },
            lambda: facade.set_keyboard_effect(args.mode, args.r, args.g, args.b, args.brightness),
        )
        print(json.dumps(res))
        return 0

    if args.command == "logs":
        logger = EncryptedDiagnosticLogger()
        if not args.decrypt:
            print(f"Encrypted log file: {logger.log_file} (cipher={logger.cipher_backend})")
            print("Pass --decrypt to view entries.")
            return 0
        for rec in logger.read_logs(limit=args.limit, level_filter=args.level):
            ts_str = datetime.fromtimestamp(rec.ts).strftime("%Y-%m-%d %H:%M:%S")
            print(f"[{ts_str}] {rec.level:<5} {rec.component}: {rec.event} {json.dumps(rec.details)}")
        return 0

    if args.command == "daemon":
        from gtbook_cc.daemon.service import main as daemon_main

        return daemon_main()

    if args.command == "tray":
        from gtbook_cc.daemon.tray import main as tray_main

        return tray_main()

    if args.command == "gui":
        from gtbook_cc.ui.application import main as gui_main

        return gui_main([sys.argv[0]])

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
