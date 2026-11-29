"""Hardware group permissions, input sanitization, and privilege checks."""

from __future__ import annotations

import grp
import os
import pwd
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from gtbook_cc import __hardware_group__

# Strict allowlist of EC RAM addresses verified across Infinix GT Book (GL613 / BYD N16).
# Prevents arbitrary EC memory corruption.
ALLOWED_EC_WRITE_ADDRESSES: frozenset[int] = frozenset(
    {
        0x40,  # System performance mode (0=Quiet, 1=Balanced, 2=Gaming)
        0x41,  # Fan manual/full override (0=Auto OEM curve, 1=Manual/Full)
        0x4C,  # CPU fan PWM duty (0..255)
        0x4D,  # GPU fan PWM duty (0..255)
        0x4E,  # USB sleep charging (0=Off, 2=On)
        0x5E,  # Lighting enable bitmask (bit0=KB, bit1=Backstrip off, bit7=Page)
        0x64,  # GBox light
        0x65,  # GBox charge A
        0x66,  # GBox charge B
        0x67,  # GBox turbo
        0x68,  # GBox power
        0x69,  # GBox custom mode
        0x6A,  # GBox custom level
        0xC0,  # GPU MUX mode (1=dGPU, 2=Hybrid, 3=iGPU)
    }
)

ALLOWED_EC_READ_ADDRESSES: frozenset[int] = ALLOWED_EC_WRITE_ADDRESSES | frozenset(
    {
        0x06,  # CPU fan max reference
        0x07,  # GPU fan max reference
        0x08,  # CPU fan tachometer (*100 RPM)
        0x09,  # GPU fan tachometer (*100 RPM)
        0x56,  # CPU temperature (C)
        0x57,  # CPU package temp 2 (C)
        0x58,  # GPU temperature (C)
        0x5D,  # Voltage
        0x5F,  # Thermal mode
        0xA8,  # Power state
        0xA9,  # EC notification
        0xAA,  # System CPU perf state
        0xAB,  # Fan PWM value
        0xD0,  # Battery temp (16-bit)
        0xE1,  # EC event 1
        0xE5,  # EC event 2
        0xE9,  # dGPU power state
        0xEB,  # AC thermal policy
        0xEC,  # Core P-state
    }
)


class PermissionErrorDetail(RuntimeError):
    """Raised when hardware access is denied or unsafe."""


@dataclass(frozen=True)
class GroupStatus:
    group_name: str
    group_exists: bool
    gid: int | None
    user_in_group: bool
    is_root: bool
    dialout_member: bool
    device_checks: dict[str, str]


def validate_ec_write_address(addr: int) -> int:
    addr = int(addr)
    if addr not in ALLOWED_EC_WRITE_ADDRESSES:
        raise PermissionErrorDetail(
            f"Refusing EC write to non-allowlisted address 0x{addr:02X}"
        )
    return addr


def validate_ec_read_address(addr: int) -> int:
    addr = int(addr)
    if not 0x00 <= addr <= 0xFF:
        raise PermissionErrorDetail(f"EC address out of 8-bit bounds: {addr}")
    return addr


def clamp_u8(value: int, label: str = "value") -> int:
    val = int(value)
    if not 0 <= val <= 255:
        raise ValueError(f"{label} must be within 0..255, got {val}")
    return val


def safe_resolve_within(base_dir: Path, filename: str) -> Path:
    """Resolve user-supplied filename strictly inside base_dir (prevents path traversal)."""
    base = base_dir.resolve()
    target = (base / filename).resolve()
    if target != base and not str(target).startswith(str(base) + os.sep):
        raise PermissionErrorDetail(f"Path traversal blocked: {filename}")
    return target


def check_group_membership(group_name: str = __hardware_group__) -> GroupStatus:
    uid = os.getuid()
    is_root = uid == 0
    username = pwd.getpwuid(uid).pw_name
    gids = set(os.getgroups())

    group_exists = False
    gid: int | None = None
    in_group = False
    try:
        g = grp.getgrnam(group_name)
        group_exists = True
        gid = g.gr_gid
        in_group = (gid in gids) or (username in g.gr_mem)
    except KeyError:
        pass

    dialout_member = False
    try:
        dial = grp.getgrnam("dialout")
        dialout_member = (dial.gr_gid in gids) or (username in dial.gr_mem)
    except KeyError:
        pass

    checks: dict[str, str] = {}
    for path in ("/proc/acpi/call", "/sys/kernel/debug/ec/ec0/io", "/dev/ttyS4", "/dev/uinput"):
        try:
            os.stat(path)
        except FileNotFoundError:
            checks[path] = "not present"
            continue
        except PermissionError:
            checks[path] = "permission denied"
            continue
        except OSError:
            checks[path] = "not present"
            continue

        if os.access(path, os.R_OK | os.W_OK):
            checks[path] = "read-write ok"
        elif os.access(path, os.R_OK):
            checks[path] = "read-only"
        else:
            checks[path] = "permission denied"

    return GroupStatus(
        group_name=group_name,
        group_exists=group_exists,
        gid=gid,
        user_in_group=in_group,
        is_root=is_root,
        dialout_member=dialout_member,
        device_checks=checks,
    )


def ensure_safe_permissions(path: Path, mode: int = 0o600) -> None:
    try:
        if path.exists():
            os.chmod(path, mode)
    except OSError:
        pass


def audit_hardware_paths(paths: Iterable[str]) -> list[tuple[str, bool, str]]:
    results = []
    for raw in paths:
        try:
            st = Path(raw).stat()
        except FileNotFoundError:
            results.append((raw, False, "missing"))
            continue
        except PermissionError:
            results.append((raw, False, "permission denied"))
            continue
        except OSError as exc:
            results.append((raw, False, str(exc)))
            continue
        world_writable = bool(st.st_mode & 0o002)
        group_name = grp.getgrgid(st.st_gid).gr_name
        results.append(
            (
                raw,
                not world_writable,
                f"mode={oct(st.st_mode & 0o777)} group={group_name}",
            )
        )
    return results
