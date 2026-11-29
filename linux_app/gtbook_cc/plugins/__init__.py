"""Plugin subsystem for Infinix GT Book Control Center."""

from gtbook_cc.plugins.base import GTBookPlugin, PluginContext, PluginMetadata
from gtbook_cc.plugins.manager import PluginManager

__all__ = ["GTBookPlugin", "PluginContext", "PluginManager", "PluginMetadata"]
