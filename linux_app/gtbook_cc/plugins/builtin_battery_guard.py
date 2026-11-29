"""Built-in plugin: 80% battery charge longevity alert & battery-saver refresh rate."""

from __future__ import annotations

from typing import Any

from gtbook_cc.hal.linux_platform import set_display_refresh_rate
from gtbook_cc.plugins.base import GTBookPlugin, PluginContext, PluginMetadata


class BatteryGuardPlugin(GTBookPlugin):
    metadata = PluginMetadata(
        plugin_id="builtin.battery_guard",
        name="Battery Longevity Guard",
        version="1.0.0",
        author="GT Book Linux Team",
        description="Alerts when AC charging passes configured longevity threshold (default 80%) and drops display refresh rate on battery.",
        builtin=True,
    )

    def __init__(self) -> None:
        self._alerted_this_cycle = False

    def on_telemetry(self, ctx: PluginContext, snapshot: dict[str, Any]) -> None:
        bat = snapshot.get("battery", {})
        if not bat.get("present"):
            return
        level = int(bat.get("level_pct", 0))
        ac_online = bool(bat.get("ac_online", True))
        threshold = int(ctx.config.battery_alert_threshold)

        if not ac_online or level < threshold - 3:
            self._alerted_this_cycle = False
            return

        if ctx.config.battery_alert_enabled and ac_online and level >= threshold and not self._alerted_this_cycle:
            self._alerted_this_cycle = True
            ctx.logger.info("plugin.battery_guard", "threshold_reached", level=level, threshold=threshold)
            ctx.notify(
                "Battery Charge Threshold Reached",
                f"Battery reached {level}% (target {threshold}%). Unplug AC to reduce cell wear.",
            )

    def on_power_source_change(self, ctx: PluginContext, ac_online: bool) -> None:
        if not ctx.config.auto_refresh_on_power:
            return
        hz = ctx.config.ac_refresh_hz if ac_online else ctx.config.battery_refresh_hz
        ok = set_display_refresh_rate(hz)
        ctx.logger.info(
            "plugin.battery_guard",
            "refresh_rate_switched",
            ac_online=ac_online,
            target_hz=hz,
            applied=ok,
        )
