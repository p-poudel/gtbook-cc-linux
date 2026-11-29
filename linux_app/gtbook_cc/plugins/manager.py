"""Fault-isolated Plugin Manager supporting built-in and drop-in user plugins."""

from __future__ import annotations

import importlib.util
from dataclasses import asdict
from pathlib import Path
from typing import Any

from gtbook_cc.config import PLUGINS_DIR, ensure_directories
from gtbook_cc.plugins.base import GTBookPlugin, PluginContext
from gtbook_cc.plugins.builtin_ac_switcher import AcProfileSwitcherPlugin
from gtbook_cc.plugins.builtin_battery_guard import BatteryGuardPlugin


class PluginManager:
    """Loads, enables/disables, and dispatches lifecycle hooks safely."""

    def __init__(self, ctx: PluginContext, plugins_dir: Path | None = None) -> None:
        self.ctx = ctx
        if plugins_dir is None:
            ensure_directories()
        self.plugins_dir = plugins_dir or PLUGINS_DIR
        self._discovered: dict[str, GTBookPlugin] = {}
        self._active: dict[str, GTBookPlugin] = {}

    def discover(self) -> list[dict[str, Any]]:
        self._discovered.clear()
        for builtin_cls in (BatteryGuardPlugin, AcProfileSwitcherPlugin):
            inst = builtin_cls()
            self._discovered[inst.metadata.plugin_id] = inst

        if self.plugins_dir.exists():
            for py_file in sorted(self.plugins_dir.glob("*.py")):
                if py_file.name.startswith("_"):
                    continue
                try:
                    spec = importlib.util.spec_from_file_location(
                        f"gtbook_user_plugin_{py_file.stem}", py_file
                    )
                    if spec and spec.loader:
                        mod = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(mod)
                        for attr in vars(mod).values():
                            if (
                                isinstance(attr, type)
                                and issubclass(attr, GTBookPlugin)
                                and attr is not GTBookPlugin
                            ):
                                inst = attr()
                                self._discovered[inst.metadata.plugin_id] = inst
                except Exception as exc:
                    self.ctx.logger.warn(
                        "plugin.manager",
                        "plugin_load_error",
                        file=str(py_file),
                        error=str(exc),
                    )
        return self.list_plugins()

    def sync_enabled(self, enabled_ids: list[str]) -> None:
        enabled_set = set(enabled_ids)
        for pid in list(self._active):
            if pid not in enabled_set:
                self.disable(pid)
        for pid in enabled_ids:
            if pid in self._discovered and pid not in self._active:
                self.enable(pid)

    def enable(self, plugin_id: str) -> bool:
        plugin = self._discovered.get(plugin_id)
        if not plugin:
            return False
        if plugin_id in self._active:
            return True
        try:
            plugin.on_load(self.ctx)
            self._active[plugin_id] = plugin
            self.ctx.logger.info("plugin.manager", "plugin_enabled", plugin_id=plugin_id)
            return True
        except Exception as exc:
            self.ctx.logger.error("plugin.manager", "plugin_enable_failed", plugin_id=plugin_id, error=str(exc))
            return False

    def disable(self, plugin_id: str) -> bool:
        plugin = self._active.pop(plugin_id, None)
        if not plugin:
            return False
        try:
            plugin.on_unload(self.ctx)
        except Exception as exc:
            self.ctx.logger.warn("plugin.manager", "plugin_unload_error", plugin_id=plugin_id, error=str(exc))
        self.ctx.logger.info("plugin.manager", "plugin_disabled", plugin_id=plugin_id)
        return True

    def dispatch(self, hook: str, *args: Any, **kwargs: Any) -> None:
        for pid, plugin in list(self._active.items()):
            fn = getattr(plugin, hook, None)
            if not fn:
                continue
            try:
                fn(self.ctx, *args, **kwargs)
            except Exception as exc:
                self.ctx.logger.warn(
                    "plugin.manager",
                    "plugin_hook_error",
                    plugin_id=pid,
                    hook=hook,
                    error=str(exc),
                )

    def list_plugins(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for pid, plugin in self._discovered.items():
            meta = asdict(plugin.metadata)
            meta["enabled"] = pid in self._active
            out.append(meta)
        return out
