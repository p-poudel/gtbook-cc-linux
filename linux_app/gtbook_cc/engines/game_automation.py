"""Autonomous Linux Game Detection, Editable Profiles & Pre-Game State Restoration."""

from __future__ import annotations

import glob
import os
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class GameProfile:
    process_key: str
    display_name: str
    power_mode: str = "gaming"
    fan_profile: str = "aggressive"
    target_refresh_hz: int = 120
    win_key_lock: bool = True
    enabled: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GameProfile":
        return cls(
            process_key=str(data.get("process_key", "")).strip().lower(),
            display_name=str(data.get("display_name", "Game")).strip() or "Game",
            power_mode=str(data.get("power_mode", "gaming")),
            fan_profile=str(data.get("fan_profile", "aggressive")),
            target_refresh_hz=int(data.get("target_refresh_hz", 120)),
            win_key_lock=bool(data.get("win_key_lock", True)),
            enabled=bool(data.get("enabled", True)),
        )


DEFAULT_KNOWN_GAMES: dict[str, str] = {
    "gta5.exe": "Grand Theft Auto V",
    "rdr2.exe": "Red Dead Redemption 2",
    "cyberpunk2077.exe": "Cyberpunk 2077",
    "eldenring.exe": "Elden Ring",
    "witcher3.exe": "The Witcher 3: Wild Hunt",
    "cs2": "Counter-Strike 2",
    "cs2.exe": "Counter-Strike 2",
    "dota2": "Dota 2",
    "valorant.exe": "Valorant",
    "forzahorizon5.exe": "Forza Horizon 5",
    "ghostoftsushima.exe": "Ghost of Tsushima",
    "b1-win64-shipping.exe": "Black Myth: Wukong",
    "hogwartslegacy.exe": "Hogwarts Legacy",
    "godofwar.exe": "God of War",
    "spiderman.exe": "Marvel's Spider-Man Remastered",
    "starfield.exe": "Starfield",
    "hl2_linux": "Half-Life 2 / Source Native",
    "wine64-preloader": "Wine / Proton Title",
}

_SYSTEM_PROCS_IGNORE = frozenset(
    {
        "systemd",
        "bash",
        "zsh",
        "sh",
        "python3",
        "python",
        "gnome-shell",
        "kwin_wayland",
        "xorg",
        "pipewire",
        "wireplumber",
        "gtbook-ccd",
        "gtbook-cc-gui",
        "gtbook-cc-tray",
    }
)


def scan_running_process_names() -> set[str]:
    """Read /proc/*/comm and /proc/*/cmdline basenames (works for native Linux & Proton .exe)."""
    names: set[str] = set()
    for pid_dir in glob.glob("/proc/[0-9]*"):
        p = Path(pid_dir)
        try:
            comm = (p / "comm").read_text(encoding="utf-8", errors="ignore").strip().lower()
            if comm:
                names.add(comm)
            cmdline_raw = (p / "cmdline").read_bytes()
            if cmdline_raw:
                first_arg = cmdline_raw.split(b"\x00", 1)[0].decode("utf-8", errors="ignore")
                base = os.path.basename(first_arg.replace("\\", "/")).lower()
                if base:
                    names.add(base)
        except OSError:
            continue
    return names


def list_candidate_user_processes() -> list[str]:
    """Return sorted non-system running process names to help users add games easily."""
    found = scan_running_process_names()
    return sorted(n for n in found if len(n) > 1 and n not in _SYSTEM_PROCS_IGNORE)


class GameAutomationGovernor:
    """Detects active games and manages editable per-game profiles & state restoration."""

    def __init__(
        self,
        saved_profiles: list[dict[str, Any]] | None = None,
        initialized: bool = False,
        legacy_custom_profiles: list[dict[str, Any]] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._profiles: dict[str, GameProfile] = {}

        if initialized:
            for item in saved_profiles or []:
                prof = GameProfile.from_dict(item)
                if prof.process_key:
                    self._profiles[prof.process_key] = prof
        else:
            for k, title in DEFAULT_KNOWN_GAMES.items():
                self._profiles[k] = GameProfile(process_key=k, display_name=title)
            for item in legacy_custom_profiles or []:
                prof = GameProfile.from_dict(item)
                if prof.process_key:
                    self._profiles[prof.process_key] = prof

        self._active_game: GameProfile | None = None
        self._pre_game_snapshot: dict[str, Any] | None = None

    def list_profiles(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                asdict(p)
                for p in sorted(self._profiles.values(), key=lambda item: item.display_name.lower())
            ]

    def add_or_update_profile(
        self, profile: GameProfile, original_key: str | None = None
    ) -> None:
        with self._lock:
            if original_key:
                old = original_key.strip().lower()
                if old and old != profile.process_key:
                    self._profiles.pop(old, None)
            self._profiles[profile.process_key.lower()] = profile

    def remove_profile(self, process_key: str) -> bool:
        with self._lock:
            return self._profiles.pop(process_key.strip().lower(), None) is not None

    @property
    def active_game(self) -> GameProfile | None:
        with self._lock:
            return self._active_game

    def poll(
        self,
        running_names: set[str] | None = None,
        current_state: dict[str, Any] | None = None,
    ) -> tuple[str, GameProfile | dict[str, Any] | None]:
        """
        Check running processes and return transition event:
        ("started", GameProfile) | ("stopped", pre_game_snapshot) | ("none", None)
        """
        names = running_names if running_names is not None else scan_running_process_names()
        with self._lock:
            matched: GameProfile | None = None
            for key, prof in self._profiles.items():
                if prof.enabled and key in names:
                    matched = prof
                    break

            if matched and self._active_game is None:
                self._active_game = matched
                self._pre_game_snapshot = dict(current_state or {})
                return ("started", matched)

            if not matched and self._active_game is not None:
                snap = self._pre_game_snapshot or {}
                self._active_game = None
                self._pre_game_snapshot = None
                return ("stopped", snap)

            return ("none", None)
