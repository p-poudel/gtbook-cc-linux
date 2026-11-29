"""Rear Mecha Bar 17-byte UART protocol driver (/dev/ttyS4 / SerialIoUart1)."""

from __future__ import annotations

import os
import termios

from gtbook_cc.hal.base import HardwareError, with_hw_lock
from gtbook_cc.hal.capabilities import detect_serialiouart1_tty
from gtbook_cc.hal.wmba import EC_ADDR_LIGHT_MASK, get_wmba_transport
from gtbook_cc.security.permissions import clamp_u8

BIT_KEYBOARD = 0x01
BIT_BACKSTRIP_OFF = 0x02
BIT_LIGHT_PAGE = 0x80

MECHA_MODES: dict[str, int] = {
    "off": 0,
    "always_on": 1,
    "breath": 2,
    "rhythm": 3,
    "jump": 4,
    "round": 5,
    "cover": 6,
    "slice": 7,
    "balance": 8,
    "game": 9,
}


def build_mecha_packet(
    mode: str,
    r: int,
    g: int,
    b: int,
    brightness_pct: int = 100,
    speed: int = 1,
    audio_bands: tuple[int, int, int, int] = (0, 0, 0, 0),
) -> bytes:
    """Build 17-byte SerialIoUart1 frame for the rear Mecha Bar MCU."""
    cmd = MECHA_MODES.get(mode.lower(), 1)
    pct = max(0, min(100, int(brightness_pct)))
    raw_level = int(pct * 0.44) & 0xFF
    spd = max(0, min(255, int(speed)))

    pkt = bytearray(17)
    pkt[0] = 0x34
    pkt[1] = 0x0E
    pkt[2] = cmd & 0xFF
    pkt[3] = clamp_u8(r, "r")
    pkt[5] = clamp_u8(g, "g")
    pkt[7] = clamp_u8(b, "b")
    pkt[9] = spd
    pkt[10] = raw_level
    if cmd in (3, 4, 5, 6):
        pkt[12] = clamp_u8(audio_bands[0], "fd1")
        pkt[13] = clamp_u8(audio_bands[1], "fd2")
        pkt[14] = clamp_u8(audio_bands[2], "fd3")
        pkt[15] = clamp_u8(audio_bands[3], "fd4")
    return bytes(pkt)


@with_hw_lock
def send_uart_frame(tty_path: str, packet: bytes) -> None:
    try:
        fd = os.open(tty_path, os.O_RDWR | os.O_NOCTTY | os.O_SYNC)
    except OSError as exc:
        raise HardwareError(f"Failed to open Mecha Bar serial port {tty_path}: {exc}") from exc

    try:
        attrs = termios.tcgetattr(fd)
        attrs[0] = 0
        attrs[1] = 0
        attrs[3] = 0
        attrs[2] &= ~(
            termios.PARENB
            | termios.CSTOPB
            | termios.CSIZE
            | getattr(termios, "CRTSCTS", 0)
        )
        attrs[2] |= termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[4] = termios.B115200
        attrs[5] = termios.B115200
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 5
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        os.write(fd, packet)
        termios.tcdrain(fd)
    except OSError as exc:
        raise HardwareError(f"Mecha Bar serial write error: {exc}") from exc
    finally:
        os.close(fd)


class MechaSerialDriver:
    """Controls EC 0x5E backstrip enable bit + 115200 baud UART frames."""

    def __init__(self, tty_override: str | None = None) -> None:
        self.tty_override = tty_override

    def resolve_tty(self) -> str | None:
        return self.tty_override or detect_serialiouart1_tty()

    def set_backstrip(
        self,
        enabled: bool,
        mode: str,
        r: int,
        g: int,
        b: int,
        brightness_pct: int = 100,
        speed: int = 1,
        audio_bands: tuple[int, int, int, int] = (0, 0, 0, 0),
    ) -> None:
        # Update EC 0x5E bitmask if WMBA is available
        try:
            wmba = get_wmba_transport()
            before = wmba.ec_read(EC_ADDR_LIGHT_MASK)
            keep = before & (BIT_KEYBOARD | BIT_LIGHT_PAGE)
            target = keep if enabled else (keep | BIT_BACKSTRIP_OFF)
            wmba.ec_write(EC_ADDR_LIGHT_MASK, target, verify=False)
        except HardwareError:
            pass

        tty_path = self.resolve_tty()
        if not tty_path:
            raise HardwareError("SerialIoUart1 tty device not found")

        effective_mode = "off" if not enabled else mode
        packet = build_mecha_packet(
            mode=effective_mode,
            r=r,
            g=g,
            b=b,
            brightness_pct=brightness_pct,
            speed=speed,
            audio_bands=audio_bands,
        )
        send_uart_frame(tty_path, packet)
