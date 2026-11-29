"""Modular plugin contract for Infinix GT Book Control Center."""

from __future__ import annotations

from abc import ABC
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from gtbook_cc.config import AppConfig
    from gtbook_cc.hal.registry import HardwareFacade
    from gtbook_cc.security.encrypted_log import EncryptedDiagnosticLogger


@dataclass(frozen=True)
class PluginMetadata:
    plugin_id: str
    name: str
    version: str
    author: str
    description: str
    builtin: bool = False


@dataclass
class PluginContext:
    config: "AppConfig"
    facade: "HardwareFacade"
    logger: "EncryptedDiagnosticLogger"

    def notify(self, title: str, body: str) -> None:
        import shutil
        import subprocess

        if shutil.which("notify-send"):
            try:
                subprocess.run(
                    ["notify-send", "-a", "GT Book Control Center", title, body],
                    check=False,
                    timeout=2.0,
                )
            except OSError:
                pass


class GTBookPlugin(ABC):
    """Base class for built-in and user-installed plugins (~/.config/gtbook-cc/plugins/)."""

    metadata: PluginMetadata

    def on_load(self, ctx: PluginContext) -> None:
        pass

    def on_unload(self, ctx: PluginContext) -> None:
        pass

    def on_telemetry(self, ctx: PluginContext, snapshot: dict[str, Any]) -> None:
        pass

    def on_mode_change(self, ctx: PluginContext, mode: str) -> None:
        pass

    def on_power_source_change(self, ctx: PluginContext, ac_online: bool) -> None:
        pass

    def on_game_start(self, ctx: PluginContext, game_name: str) -> None:
        pass

    def on_game_stop(self, ctx: PluginContext) -> None:
        pass

    def on_suspend(self, ctx: PluginContext) -> None:
        pass

    def on_resume(self, ctx: PluginContext) -> None:
        pass
