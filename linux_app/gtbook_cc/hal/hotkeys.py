"""Linux evdev, uinput interception (EVIOCGRAB), hwdb builder, and hotkey listener for Infinix GT Book."""

from __future__ import annotations

import fcntl
import glob
import os
import re
import select
import struct
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

# 64-bit Linux struct input_event: (tv_sec: int64, tv_usec: int64, type: uint16, code: uint16, value: int32)
INPUT_EVENT_FMT = "@qqHHi"
INPUT_EVENT_SIZE = struct.calcsize(INPUT_EVENT_FMT)

EV_SYN = 0x00
SYN_REPORT = 0x00
EV_KEY = 0x01
EV_MSC = 0x04
MSC_SCAN = 0x04
EV_LED = 0x11
EV_REP = 0x14

# Linux ioctl numbers for EVIOCGRAB and /dev/uinput
EVIOCGRAB = 0x40044590
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_SET_MSCBIT = 0x4004556B
UINPUT_USER_DEV_FMT = "80sHHHHI64i64i64i64i"

# Linux evdev keycodes matching Windows F15-F23 performance keys
F_MODE_KEYCODES: dict[int, str] = {
    185: "quiet",     # KEY_F15
    188: "quiet",     # KEY_F18
    191: "quiet",     # KEY_F21
    186: "balanced",  # KEY_F16
    189: "balanced",  # KEY_F19
    192: "balanced",  # KEY_F22
    187: "gaming",    # KEY_F17
    190: "gaming",    # KEY_F20
    193: "gaming",    # KEY_F23
}

# Keycodes that cause Linux DE / systemd-logind to lock session or turn off display
OS_LOCK_KEYCODES: frozenset[int] = frozenset(
    {
        116,  # KEY_POWER
        142,  # KEY_SLEEP
        152,  # KEY_COFFEE / KEY_SCREENLOCK (XF86ScreenSaver)
        205,  # KEY_SUSPEND
        227,  # KEY_SWITCHVIDEOMODE
        245,  # KEY_DISPLAY_OFF
        431,  # KEY_DISPLAYTOGGLE
    }
)

KEY_LEFTMETA = 125
KEY_RIGHTMETA = 126
KEY_L = 38

# Common Linux keycodes for laptops with extra top-row / OEM keys
KEYCODE_NAMES: dict[int, str] = {
    38: "KEY_L",
    59: "KEY_F1",
    60: "KEY_F2",
    61: "KEY_F3",
    116: "KEY_POWER",
    125: "KEY_LEFTMETA",
    126: "KEY_RIGHTMETA",
    142: "KEY_SLEEP",
    148: "KEY_PROG1",
    149: "KEY_PROG2",
    152: "KEY_COFFEE (ScreenLock)",
    183: "KEY_F13",
    184: "KEY_F14",
    185: "KEY_F15",
    186: "KEY_F16",
    187: "KEY_F17",
    188: "KEY_F18",
    189: "KEY_F19",
    190: "KEY_F20",
    191: "KEY_F21",
    192: "KEY_F22",
    193: "KEY_F23",
    194: "KEY_F24",
    202: "KEY_PROG3",
    203: "KEY_PROG4",
    205: "KEY_SUSPEND",
    227: "KEY_SWITCHVIDEOMODE",
    240: "KEY_UNKNOWN",
    245: "KEY_DISPLAY_OFF",
    248: "KEY_MICMUTE",
    360: "KEY_CONTROLPANEL",
    420: "KEY_FN_ESC",
    431: "KEY_DISPLAYTOGGLE",
}

EXTRA_KEY_ACTIONS: tuple[tuple[str, str], ...] = (
    ("cycle_mode", "Cycle Performance Mode (Quiet → Balanced → Gaming)"),
    ("toggle_max_fan", "Toggle Max Fan Boost"),
    ("open_gui", "Open / Raise Control Center"),
    ("toggle_mecha", "Toggle Rear Mecha Bar"),
    ("cycle_mecha", "Cycle Rear Mecha Bar Mode"),
    ("toggle_refresh_hz", "Toggle 60 Hz / 120 Hz Refresh Rate"),
    ("toggle_win_lock", "Toggle Super / Windows Key Lock"),
)

_KEYBOARD_DEVICE_KEYWORDS = (
    "keyboard",
    "at translated",
    "byd",
    "wmi",
    "hotkeys",
    "intel hid",
    "laptop",
    "hid",
)

_VIRTUAL_DEV_NAME = "GT Book Control Center Virtual Keyboard"


def format_key_name(code: int, trigger_type: str = "keycode", trigger_combo: str = "") -> str:
    if trigger_type == "combo" and trigger_combo:
        if trigger_combo in ("125+38", "126+38"):
            return "Super+L Macro"
        return f"COMBO {trigger_combo}"
    if trigger_type == "scancode":
        return f"SCANCODE 0x{code:X}"
    return KEYCODE_NAMES.get(code, f"KEY_{code}")


def is_os_lock_trigger(trigger_type: str, code: int, trigger_combo: str = "") -> bool:
    if trigger_type == "combo" and trigger_combo in ("125+38", "126+38"):
        return True
    if trigger_type == "keycode" and code in OS_LOCK_KEYCODES:
        return True
    return False


def build_hwdb_remap_entry(
    device_name: str,
    raw_scancode: int,
    target_key: str = "prog1",
) -> str:
    """Build a safe systemd-hwdb snippet mapping a raw evdev scancode to a benign prog key."""
    allowed_targets = {"prog1", "prog2", "prog3", "f13", "f14", "f15", "f16", "f17", "f18"}
    if target_key not in allowed_targets:
        raise ValueError(f"Unsupported hwdb target key: {target_key}")
    sc = int(raw_scancode)
    if not 0 <= sc <= 0xFFFFFFFF:
        raise ValueError(f"Scancode out of 32-bit range: {sc}")
    clean_name = re.sub(r"[^A-Za-z0-9 _.:/()-]", "", device_name or "").strip()
    match_line = f"evdev:name:{clean_name}:*" if clean_name else "evdev:atkbd:dmi:*"
    return f"# Infinix GT Book custom key remap (prevents OS screen-lock/display-off)\n{match_line}\n KEYBOARD_KEY_{sc:x}={target_key}\n"


@dataclass
class CapturedKeyEvent:
    trigger_type: str  # "keycode" | "scancode" | "combo"
    code: int
    device_name: str
    label: str
    trigger_combo: str = ""
    raw_scancode: int | None = None
    device_modalias: str = ""
    is_lock_key: bool = False


def discover_keyboard_event_devices() -> list[tuple[str, str]]:
    """Return accessible /dev/input/event* paths likely to emit keyboard/hotkey events."""
    devices: list[tuple[str, str]] = []
    for sys_ev in sorted(glob.glob("/sys/class/input/event*")):
        ev_name = os.path.basename(sys_ev)
        dev_node = f"/dev/input/{ev_name}"
        if not os.path.exists(dev_node) or not os.access(dev_node, os.R_OK):
            continue
        name_file = Path(sys_ev) / "device" / "name"
        try:
            dev_label = name_file.read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            dev_label = ev_name
        lower = dev_label.lower()
        if _VIRTUAL_DEV_NAME.lower() in lower:
            continue
        if (
            any(k in lower for k in _KEYBOARD_DEVICE_KEYWORDS)
            and "mouse" not in lower
            and "touchpad" not in lower
        ):
            devices.append((dev_node, dev_label))
    return devices


def read_device_modalias(event_path: str) -> str:
    ev_name = os.path.basename(event_path)
    p = Path(f"/sys/class/input/{ev_name}/device/modalias")
    try:
        return p.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""


def parse_input_event(raw: bytes) -> tuple[int, int, int] | None:
    if len(raw) < INPUT_EVENT_SIZE:
        return None
    _sec, _usec, ev_type, ev_code, ev_val = struct.unpack(INPUT_EVENT_FMT, raw[:INPUT_EVENT_SIZE])
    return ev_type, ev_code, ev_val


def pack_input_event(ev_type: int, ev_code: int, ev_val: int) -> bytes:
    now = time.time()
    sec = int(now)
    usec = int((now - sec) * 1_000_000)
    return struct.pack(INPUT_EVENT_FMT, sec, usec, ev_type, ev_code, ev_val)


class UinputVirtualKeyboard:
    """Virtual keyboard device forwarding all non-intercepted keys so OS never sees swallowed lock keys."""

    def __init__(self, device_path: str = "/dev/uinput") -> None:
        self.device_path = device_path
        self._fd: int | None = None

    @property
    def is_open(self) -> bool:
        return self._fd is not None

    def open(self) -> bool:
        if self._fd is not None:
            return True
        if not os.path.exists(self.device_path) or not os.access(self.device_path, os.W_OK):
            return False
        fd: int | None = None
        try:
            fd = os.open(self.device_path, os.O_WRONLY | os.O_NONBLOCK)
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_SYN)
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_MSC)
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_LED)
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_REP)
            fcntl.ioctl(fd, UI_SET_MSCBIT, MSC_SCAN)
            for code in range(1, 512):
                try:
                    fcntl.ioctl(fd, UI_SET_KEYBIT, code)
                except OSError:
                    pass
            user_dev = struct.pack(
                UINPUT_USER_DEV_FMT,
                _VIRTUAL_DEV_NAME.encode("ascii"),
                0x06,   # BUS_VIRTUAL
                0x340E,
                0x8003,
                1,
                0,
                *([0] * 256),
            )
            os.write(fd, user_dev)
            fcntl.ioctl(fd, UI_DEV_CREATE)
            self._fd = fd
            return True
        except OSError:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            return False

    def write_event(self, ev_type: int, ev_code: int, ev_val: int) -> None:
        if self._fd is None:
            return
        try:
            os.write(self._fd, pack_input_event(ev_type, ev_code, ev_val))
        except OSError:
            pass

    def close(self) -> None:
        if self._fd is not None:
            try:
                fcntl.ioctl(self._fd, UI_DEV_DESTROY)
            except OSError:
                pass
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None


class LinuxHotkeyListener:
    """Listens to evdev keyboard/WMI events, intercepts & swallows bound/lock keys via uinput when permitted."""

    def __init__(
        self,
        get_bindings: Callable[[], dict[str, dict[str, Any]]],
        on_action: Callable[[str, str], None],
        on_mode_direct: Callable[[str, str], None],
        is_enabled: Callable[[], bool],
        is_suppress_lock_keys: Callable[[], bool] | None = None,
        is_win_locked: Callable[[], bool] | None = None,
        virtual_keyboard: UinputVirtualKeyboard | None = None,
    ) -> None:
        self.get_bindings = get_bindings
        self.on_action = on_action
        self.on_mode_direct = on_mode_direct
        self.is_enabled = is_enabled
        self.is_suppress_lock_keys = is_suppress_lock_keys or (lambda: True)
        self.is_win_locked = is_win_locked or (lambda: False)
        self.uinput = virtual_keyboard or UinputVirtualKeyboard()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._capture_lock = threading.Lock()
        self._capture_event: threading.Event | None = None
        self._captured: CapturedKeyEvent | None = None
        self._last_msc_by_fd: dict[int, tuple[int, float]] = {}
        self._suppressed_down: dict[int, set[int]] = {}
        self._pending_meta: tuple[int, int, float, str, str] | None = None
        self._grabbed_fds: set[int] = set()

    @property
    def grab_active(self) -> bool:
        return bool(self._grabbed_fds) and self.uinput.is_open

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._worker, name="LinuxEvdevHotkeys", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def capture_next_key(self, timeout_sec: float = 8.0) -> CapturedKeyEvent | None:
        """Wait for the user to press one of the 3 extra keys and capture keycode/scancode/combo safely."""
        ev = threading.Event()
        with self._capture_lock:
            self._captured = None
            self._capture_event = ev
        ev.wait(timeout=timeout_sec)
        with self._capture_lock:
            res = self._captured
            self._capture_event = None
            self._captured = None
        return res

    def _has_combo_binding(self, combo_str: str) -> str | None:
        for slot, cfg in self.get_bindings().items():
            if cfg.get("trigger_type") == "combo" and cfg.get("trigger_combo") == combo_str:
                return slot
        return None

    def _find_scancode_binding(self, scancode: int) -> tuple[str, str] | None:
        for slot, cfg in self.get_bindings().items():
            if cfg.get("trigger_type") == "scancode" and int(cfg.get("trigger_code", -1)) == scancode:
                return slot, str(cfg.get("action", ""))
        return None

    def _find_keycode_binding(self, keycode: int) -> tuple[str, str] | None:
        for slot, cfg in self.get_bindings().items():
            if cfg.get("trigger_type", "keycode") == "keycode" and int(cfg.get("trigger_code", -1)) == keycode:
                return slot, str(cfg.get("action", ""))
        return None

    def _flush_pending_meta(self, grabbed: bool) -> bool:
        """Flush buffered Meta key. Returns True if the Meta key was suppressed/captured."""
        if self._pending_meta is None:
            return False
        p_fd, p_code, p_ts, p_dev_name, p_modalias = self._pending_meta
        self._pending_meta = None

        # If we were capturing and user just tapped Meta by itself, finalize Meta capture
        with self._capture_lock:
            if self._capture_event is not None and self._captured is None:
                recent_sc = self._last_msc_by_fd.get(p_fd)
                raw_sc = recent_sc[0] if recent_sc and (p_ts - recent_sc[1]) < 0.25 else None
                self._captured = CapturedKeyEvent(
                    trigger_type="keycode",
                    code=p_code,
                    device_name=p_dev_name,
                    label=format_key_name(p_code, "keycode"),
                    raw_scancode=raw_sc,
                    device_modalias=p_modalias,
                    is_lock_key=is_os_lock_trigger("keycode", p_code),
                )
                self._capture_event.set()
                return True

        if self.is_win_locked():
            self._suppressed_down.setdefault(p_fd, set()).add(p_code)
            return True

        if grabbed:
            self.uinput.write_event(EV_KEY, p_code, 1)
            self.uinput.write_event(EV_SYN, SYN_REPORT, 0)
        return False

    def match_and_dispatch(
        self,
        ev_type: int,
        ev_code: int,
        ev_val: int,
        dev_name: str = "evdev",
        fd: int = -1,
        dev_modalias: str = "",
        grabbed: bool = False,
    ) -> str | None:
        """Process one evdev event. Returns action/event string if handled; swallows via uinput when grabbed."""
        now = time.monotonic()
        down_set = self._suppressed_down.setdefault(fd, set())

        if ev_type == EV_SYN:
            if grabbed and self._pending_meta is None:
                self.uinput.write_event(EV_SYN, ev_code, ev_val)
            return None

        if ev_type == EV_MSC and ev_code == MSC_SCAN:
            self._last_msc_by_fd[fd] = (ev_val, now)
            matched_scan = self._find_scancode_binding(ev_val)
            if matched_scan and self.is_enabled():
                slot, action = matched_scan
                self._suppressed_down.setdefault(fd, set()).add(-1)  # flag upcoming EV_KEY press for swallow
                self.on_action(action, f"{slot}:scancode:0x{ev_val:X}")
                return action
            if grabbed:
                self.uinput.write_event(EV_MSC, MSC_SCAN, ev_val)
            return None

        if ev_type != EV_KEY:
            if grabbed:
                self.uinput.write_event(ev_type, ev_code, ev_val)
            return None

        # Handle repeat (2) / release (0) of any swallowed key cleanly
        if ev_val != 1:
            if ev_code in down_set:
                if ev_val == 0:
                    down_set.discard(ev_code)
                return None
            # Check if pending_meta got released quickly before combo timeout
            if self._pending_meta is not None and self._pending_meta[1] == ev_code and ev_val == 0:
                if self._flush_pending_meta(grabbed):
                    down_set.discard(ev_code)
                    return None
            if grabbed:
                self.uinput.write_event(EV_KEY, ev_code, ev_val)
            return None

        # ev_val == 1 (Key Press)
        recent_sc = self._last_msc_by_fd.get(fd)
        raw_sc = recent_sc[0] if recent_sc and (now - recent_sc[1]) < 0.25 else None

        # Detect Super+L macro (Meta followed within 45ms by KEY_L)
        if self._pending_meta is not None:
            p_fd, p_code, p_ts, p_dev_name, p_modalias = self._pending_meta
            if ev_code == KEY_L and (now - p_ts) <= 0.05 and p_fd == fd:
                self._pending_meta = None
                combo_str = f"{p_code}+{KEY_L}"
                with self._capture_lock:
                    if self._capture_event is not None:
                        down_set.add(p_code)
                        down_set.add(KEY_L)
                        self._captured = CapturedKeyEvent(
                            trigger_type="combo",
                            code=p_code,
                            trigger_combo=combo_str,
                            device_name=p_dev_name,
                            label=format_key_name(p_code, "combo", combo_str),
                            raw_scancode=raw_sc,
                            device_modalias=p_modalias,
                            is_lock_key=True,
                        )
                        self._capture_event.set()
                        return "captured"
                slot = self._has_combo_binding(combo_str)
                if slot and self.is_enabled():
                    down_set.add(p_code)
                    down_set.add(KEY_L)
                    action = str(self.get_bindings()[slot].get("action", ""))
                    self.on_action(action, f"{slot}:combo:{combo_str}")
                    return action
                if grabbed:
                    self.uinput.write_event(EV_KEY, p_code, 1)
                    self.uinput.write_event(EV_SYN, SYN_REPORT, 0)
            else:
                self._flush_pending_meta(grabbed)

        # If a scancode binding fired just before this EV_KEY, swallow this EV_KEY silently
        if -1 in down_set:
            down_set.discard(-1)
            down_set.add(ev_code)
            return None

        # Hold Super/Meta briefly ONLY if capturing OR if a Super+L combo binding is configured
        if ev_code in (KEY_LEFTMETA, KEY_RIGHTMETA):
            capturing = False
            with self._capture_lock:
                capturing = self._capture_event is not None
            if capturing or (self.is_enabled() and self._has_combo_binding(f"{ev_code}+{KEY_L}")):
                self._pending_meta = (fd, ev_code, now, dev_name, dev_modalias)
                return None
            if self.is_win_locked():
                down_set.add(ev_code)
                return "win_locked"

        # Active Key Capture Wizard
        with self._capture_lock:
            if self._capture_event is not None:
                down_set.add(ev_code)
                if ev_code == 240 and raw_sc is not None:
                    self._captured = CapturedKeyEvent(
                        trigger_type="scancode",
                        code=raw_sc,
                        device_name=dev_name,
                        label=format_key_name(raw_sc, "scancode"),
                        raw_scancode=raw_sc,
                        device_modalias=dev_modalias,
                        is_lock_key=False,
                    )
                else:
                    self._captured = CapturedKeyEvent(
                        trigger_type="keycode",
                        code=ev_code,
                        device_name=dev_name,
                        label=format_key_name(ev_code, "keycode"),
                        raw_scancode=raw_sc,
                        device_modalias=dev_modalias,
                        is_lock_key=is_os_lock_trigger("keycode", ev_code),
                    )
                self._capture_event.set()
                return "captured"

        if self.is_enabled():
            # Direct F15..F23 mode switches
            if ev_code in F_MODE_KEYCODES:
                down_set.add(ev_code)
                mode = F_MODE_KEYCODES[ev_code]
                self.on_mode_direct(mode, f"evdev:{format_key_name(ev_code)}")
                return f"mode:{mode}"

            # User-configured 3 extra keys
            bound = self._find_keycode_binding(ev_code)
            if bound:
                slot, action = bound
                down_set.add(ev_code)
                self.on_action(action, f"{slot}:{format_key_name(ev_code)}")
                return action

        # Forward normal keystrokes to virtual keyboard
        if grabbed:
            self.uinput.write_event(EV_KEY, ev_code, ev_val)
        return None

    def _close_all(self, fds: dict[int, tuple[str, str]]) -> None:
        for fd in list(fds):
            if fd in self._grabbed_fds:
                try:
                    fcntl.ioctl(fd, EVIOCGRAB, 0)
                except OSError:
                    pass
                self._grabbed_fds.discard(fd)
            try:
                os.close(fd)
            except OSError:
                pass
        fds.clear()

    def _worker(self) -> None:
        fds: dict[int, tuple[str, str]] = {}
        try:
            while not self._stop.is_set():
                if not fds:
                    can_grab = (self.is_suppress_lock_keys() or self.is_win_locked()) and self.uinput.open()
                    for path, name in discover_keyboard_event_devices():
                        try:
                            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                            modalias = read_device_modalias(path)
                            if can_grab:
                                try:
                                    fcntl.ioctl(fd, EVIOCGRAB, 1)
                                    self._grabbed_fds.add(fd)
                                except OSError:
                                    pass
                            fds[fd] = (name, modalias)
                        except OSError:
                            continue
                    if not fds:
                        self._stop.wait(2.5)
                        continue

                # Flush pending Meta key if 45ms elapsed without KEY_L
                timeout = 0.03 if self._pending_meta is not None else 0.5
                try:
                    readable, _, _ = select.select(list(fds.keys()), [], [], timeout)
                except (OSError, ValueError):
                    self._close_all(fds)
                    continue

                if self._pending_meta is not None and (time.monotonic() - self._pending_meta[2]) >= 0.045:
                    self._flush_pending_meta(self._pending_meta[0] in self._grabbed_fds)

                for fd in readable:
                    try:
                        chunk = os.read(fd, INPUT_EVENT_SIZE * 32)
                    except BlockingIOError:
                        continue
                    except OSError:
                        if fd in self._grabbed_fds:
                            self._grabbed_fds.discard(fd)
                        fds.pop(fd, None)
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                        continue

                    dev_name, modalias = fds.get(fd, ("evdev", ""))
                    grabbed = fd in self._grabbed_fds
                    for offset in range(0, len(chunk) - INPUT_EVENT_SIZE + 1, INPUT_EVENT_SIZE):
                        parsed = parse_input_event(chunk[offset : offset + INPUT_EVENT_SIZE])
                        if parsed is not None:
                            self.match_and_dispatch(
                                *parsed,
                                dev_name=dev_name,
                                fd=fd,
                                dev_modalias=modalias,
                                grabbed=grabbed,
                            )
        finally:
            self._close_all(fds)
            self.uinput.close()
