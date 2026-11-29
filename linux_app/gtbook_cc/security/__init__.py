"""Security, group permissions, and encrypted local diagnostics."""

from gtbook_cc.security.encrypted_log import EncryptedDiagnosticLogger, LogIntegrityError, LogRecord
from gtbook_cc.security.permissions import (
    ALLOWED_EC_READ_ADDRESSES,
    ALLOWED_EC_WRITE_ADDRESSES,
    GroupStatus,
    PermissionErrorDetail,
    check_group_membership,
    clamp_u8,
    safe_resolve_within,
    validate_ec_write_address,
)

__all__ = [
    "ALLOWED_EC_READ_ADDRESSES",
    "ALLOWED_EC_WRITE_ADDRESSES",
    "EncryptedDiagnosticLogger",
    "GroupStatus",
    "LogIntegrityError",
    "LogRecord",
    "PermissionErrorDetail",
    "check_group_membership",
    "clamp_u8",
    "safe_resolve_within",
    "validate_ec_write_address",
]
