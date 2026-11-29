"""Encrypted local diagnostic & audit logging with AES-256-GCM (and authenticated fallback)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gtbook_cc.config import DATA_DIR, LOG_DIR, ensure_directories

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # type: ignore

    _HAS_AESGCM = True
except ImportError:
    AESGCM = None
    _HAS_AESGCM = False


MAGIC_AESGCM = "GTL1"
MAGIC_FALLBACK = "GTL2"


class LogIntegrityError(RuntimeError):
    """Raised when an encrypted log line fails authentication or decryption."""


def _machine_secret_material() -> bytes:
    for candidate in (Path("/etc/machine-id"), Path("/var/lib/dbus/machine-id")):
        if candidate.exists():
            try:
                data = candidate.read_text(encoding="utf-8").strip()
                if data:
                    return data.encode("utf-8")
            except OSError:
                pass
    return f"uid-{os.getuid()}".encode("utf-8")


def _load_or_create_key(key_path: Path) -> bytes:
    """Create or load a 32-byte installation key with 0600 permissions."""
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if key_path.exists():
        raw = key_path.read_bytes()
        if len(raw) >= 16:
            salt = raw[:16]
            root_secret = raw[16:]
        else:
            raise LogIntegrityError("Corrupted local log keyfile")
    else:
        salt = os.urandom(16)
        root_secret = os.urandom(32)
        fd = os.open(str(key_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, salt + root_secret)
        finally:
            os.close(fd)

    material = root_secret + _machine_secret_material()
    return hashlib.pbkdf2_hmac("sha256", material, salt, 120_000, dklen=32)


def _fallback_keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hmac.new(
            key, nonce + counter.to_bytes(4, "big"), hashlib.sha256
        ).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def _encrypt_payload(key: bytes, plaintext: bytes, aad: bytes) -> str:
    nonce = os.urandom(12)
    if _HAS_AESGCM and AESGCM is not None:
        ct = AESGCM(key).encrypt(nonce, plaintext, aad)
        blob = base64.b64encode(nonce + ct).decode("ascii")
        return f"{MAGIC_AESGCM}:{blob}"

    enc_key = hashlib.sha256(key + b"enc").digest()
    mac_key = hashlib.sha256(key + b"mac").digest()
    stream = _fallback_keystream(enc_key, nonce, len(plaintext))
    ct = bytes(a ^ b for a, b in zip(plaintext, stream))
    tag = hmac.new(mac_key, aad + nonce + ct, hashlib.sha256).digest()
    blob = base64.b64encode(nonce + tag + ct).decode("ascii")
    return f"{MAGIC_FALLBACK}:{blob}"


def _decrypt_payload(key: bytes, token: str, aad: bytes) -> bytes:
    if ":" not in token:
        raise LogIntegrityError("Malformed encrypted log record")
    magic, b64 = token.strip().split(":", 1)
    try:
        raw = base64.b64decode(b64.encode("ascii"), validate=True)
    except Exception as exc:
        raise LogIntegrityError(f"Invalid base64 log record: {exc}") from exc

    if magic == MAGIC_AESGCM:
        if not _HAS_AESGCM or AESGCM is None:
            raise LogIntegrityError("cryptography package required to decrypt AES-GCM log")
        if len(raw) < 28:
            raise LogIntegrityError("Truncated AES-GCM record")
        nonce, ct = raw[:12], raw[12:]
        try:
            return AESGCM(key).decrypt(nonce, ct, aad)
        except Exception as exc:
            raise LogIntegrityError("AES-GCM authentication failed") from exc

    if magic == MAGIC_FALLBACK:
        if len(raw) < 44:
            raise LogIntegrityError("Truncated fallback record")
        nonce, tag, ct = raw[:12], raw[12:44], raw[44:]
        enc_key = hashlib.sha256(key + b"enc").digest()
        mac_key = hashlib.sha256(key + b"mac").digest()
        expected = hmac.new(mac_key, aad + nonce + ct, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected):
            raise LogIntegrityError("HMAC integrity check failed (tampered log record)")
        stream = _fallback_keystream(enc_key, nonce, len(ct))
        return bytes(a ^ b for a, b in zip(ct, stream))

    raise LogIntegrityError(f"Unsupported encrypted log version: {magic}")


@dataclass
class LogRecord:
    ts: float
    level: str
    component: str
    event: str
    details: dict[str, Any]


class EncryptedDiagnosticLogger:
    """Thread-safe, rotating, AES-256-GCM encrypted local diagnostic logger."""

    AAD = b"gtbook-cc-diag-v1"

    def __init__(
        self,
        log_dir: Path | None = None,
        key_path: Path | None = None,
        max_bytes: int = 2 * 1024 * 1024,
        backup_count: int = 5,
    ) -> None:
        if log_dir is None:
            ensure_directories()
        self.log_dir = log_dir or LOG_DIR
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.log_dir / "diagnostics.enc.log"
        self.key_path = key_path or (DATA_DIR / ".logkey")
        self.max_bytes = max_bytes
        self.backup_count = backup_count
        self._lock = threading.Lock()
        self._key = _load_or_create_key(self.key_path)

    @property
    def cipher_backend(self) -> str:
        return "AES-256-GCM" if _HAS_AESGCM else "HMAC-SHA256-CTR"

    def _rotate_if_needed(self) -> None:
        if not self.log_file.exists():
            return
        if self.log_file.stat().st_size < self.max_bytes:
            return
        for idx in range(self.backup_count - 1, 0, -1):
            src = self.log_dir / f"diagnostics.enc.log.{idx}"
            dst = self.log_dir / f"diagnostics.enc.log.{idx + 1}"
            if src.exists():
                os.replace(src, dst)
        os.replace(self.log_file, self.log_dir / "diagnostics.enc.log.1")

    def log(
        self,
        level: str,
        component: str,
        event: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        record = {
            "ts": round(time.time(), 3),
            "level": level.upper(),
            "component": component,
            "event": event,
            "details": details or {},
        }
        plaintext = json.dumps(record, separators=(",", ":"), sort_keys=True).encode("utf-8")
        line = _encrypt_payload(self._key, plaintext, self.AAD) + "\n"
        with self._lock:
            self._rotate_if_needed()
            fd = os.open(
                str(self.log_file),
                os.O_WRONLY | os.O_CREAT | os.O_APPEND,
                0o600,
            )
            try:
                os.write(fd, line.encode("ascii"))
            finally:
                os.close(fd)

    def info(self, component: str, event: str, **details: Any) -> None:
        self.log("INFO", component, event, details)

    def warn(self, component: str, event: str, **details: Any) -> None:
        self.log("WARN", component, event, details)

    def error(self, component: str, event: str, **details: Any) -> None:
        self.log("ERROR", component, event, details)

    def read_logs(self, limit: int = 200, level_filter: str | None = None) -> list[LogRecord]:
        with self._lock:
            if not self.log_file.exists():
                return []
            lines = self.log_file.read_text(encoding="ascii").splitlines()

        records: list[LogRecord] = []
        for raw in lines[-limit * 2 :]:
            raw = raw.strip()
            if not raw:
                continue
            pt = _decrypt_payload(self._key, raw, self.AAD)
            data = json.loads(pt.decode("utf-8"))
            lvl = str(data.get("level", "INFO")).upper()
            if level_filter and lvl != level_filter.upper():
                continue
            records.append(
                LogRecord(
                    ts=float(data.get("ts", 0.0)),
                    level=lvl,
                    component=str(data.get("component", "")),
                    event=str(data.get("event", "")),
                    details=dict(data.get("details", {})),
                )
            )
        return records[-limit:]

    def clear_logs(self) -> None:
        with self._lock:
            if self.log_file.exists():
                self.log_file.unlink()
            for idx in range(1, self.backup_count + 1):
                rotated = self.log_dir / f"diagnostics.enc.log.{idx}"
                if rotated.exists():
                    rotated.unlink()
