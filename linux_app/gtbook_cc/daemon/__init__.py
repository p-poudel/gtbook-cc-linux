"""Background daemon, IPC, and system tray services."""

from gtbook_cc.daemon.ipc import IpcServer, is_daemon_running, send_ipc_command
from gtbook_cc.daemon.service import GTBookDaemon

__all__ = ["GTBookDaemon", "IpcServer", "is_daemon_running", "send_ipc_command"]
