"""Built-in plugin: AC/Battery power profile & keyboard brightness switcher."""

from __future__ import annotations

from gtbook_cc.hal.linux_platform import set_power_profile
from gtbook_cc.plugins.base import GTBookPlugin, PluginContext, PluginMetadata


class AcProfileSwitcherPlugin(GTBookPlugin):
    metadata = PluginMetadata(
        plugin_id="builtin.ac_switcher",
        name="AC / Battery Profile Switcher",
        version="1.0.0",
        author="GT Book Linux Team",
        description="Syncs power-profiles-daemon and reduces keyboard brightness when switching to battery power.",
        builtin=True,
    )

    def on_power_source_change(self, ctx: PluginContext, ac_online: bool) -> None:
        target_mode = ctx.config.performance_mode if ac_online else "quiet"
        try:
            ctx.facade.set_system_mode(target_mode)
            set_power_profile(target_mode)
        except Exception as exc:
            ctx.logger.warn("plugin.ac_switcher", "mode_switch_failed", error=str(exc))
            return

        # Dim keyboard backlight on battery (15%) and restore on AC
        kb_bright = ctx.config.keyboard_brightness if ac_online else int(round(255 * 0.15))
        c = ctx.config.keyboard_zones.get("1", [0, 220, 255])
        try:
            ctx.facade.set_keyboard_effect(
                ctx.config.keyboard_mode, int(c[0]), int(c[1]), int(c[2]), kb_bright
            )
        except Exception:
            pass
        ctx.logger.info("plugin.ac_switcher", "power_transition", ac_online=ac_online, mode=target_mode)
