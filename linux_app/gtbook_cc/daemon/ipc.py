"""Unix domain socket JSON-line IPC between Daemon, Tray, CLI, and GTK4 UI."""

from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path
from typing import Any, Callable

from gtbook_cc.config import runtime_socket_path


class IpcServer:
    def __init__(
        self,
        handler: Callable[[str, dict[str, Any]], dict[str, Any]],
        sock_path: Path | None = None,
    ) -> None:
        self.handler = handler
        self.sock_path = sock_path or runtime_socket_path()
        self._sock: socket.socket | None = None
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.sock_path.parent.mkdir(parents=True, exist_ok=True)
        if self.sock_path.exists():
            self.sock_path.unlink()
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.bind(str(self.sock_path))
        os.chmod(self.sock_path, 0o600)
        self._sock.listen(16)
        self._sock.settimeout(0.5)
        self._running = True
        self._thread = threading.Thread(target=self._serve_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self.sock_path.exists():
            try:
                self.sock_path.unlink()
            except OSError:
                pass

    def _serve_loop(self) -> None:
        while self._running and self._sock is not None:
            try:
                conn, _addr = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_conn, args=(conn,), daemon=True).start()

    def _handle_conn(self, conn: socket.socket) -> None:
        try:
            data = bytearray()
            while len(data) < 262_144:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data.extend(chunk)
                if b"\n" in chunk:
                    break
            raw = data.decode("utf-8").strip()
            if not raw:
                return
            req = json.loads(raw)
            cmd = str(req.get("cmd", ""))
            payload = dict(req.get("payload", {}))
            res = self.handler(cmd, payload)
            resp = json.dumps({"ok": True, "data": res}) + "\n"
            conn.sendall(resp.encode("utf-8"))
        except Exception as exc:
            err = json.dumps({"ok": False, "error": str(exc)}) + "\n"
            try:
                conn.sendall(err.encode("utf-8"))
            except OSError:
                pass
        finally:
            conn.close()


def send_ipc_command(
    cmd: str,
    payload: dict[str, Any] | None = None,
    sock_path: Path | None = None,
    timeout: float = 2.0,
) -> dict[str, Any]:
    path = sock_path or runtime_socket_path()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(str(path))
        req = json.dumps({"cmd": cmd, "payload": payload or {}}) + "\n"
        s.sendall(req.encode("utf-8"))
        buf = bytearray()
        while True:
            chunk = s.recv(8192)
            if not chunk:
                break
            buf.extend(chunk)
            if b"\n" in chunk:
                break
        res = json.loads(buf.decode("utf-8"))
        if not res.get("ok"):
            raise RuntimeError(res.get("error", "Unknown IPC error"))
        return dict(res.get("data", {}))


def is_daemon_running(sock_path: Path | None = None) -> bool:
    try:
        send_ipc_command("ping", sock_path=sock_path, timeout=0.5)
        return True
    except Exception:
        return False
