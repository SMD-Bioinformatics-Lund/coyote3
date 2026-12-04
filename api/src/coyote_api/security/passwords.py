# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Password hashing owned by the API credential boundary."""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import BoundedSemaphore

from fastapi import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

from coyote_api.config.runtime_settings import HttpSecuritySettings

# Werkzeug and the supported Python runtimes provide OpenSSL scrypt.
# With r=8, the working set is approximately N KiB per computation.
PASSWORD_METHOD = f"scrypt:{HttpSecuritySettings.AUTH_SCRYPT_N}:8:3"


_slots = BoundedSemaphore(HttpSecuritySettings.AUTH_KDF_CONCURRENCY)


def needs_password_upgrade(stored: str) -> bool:
    """Upgrade verified PBKDF2 or a lower-cost hash using the same scrypt parameters."""
    method = stored.partition("$")[0]
    if method.startswith("pbkdf2:"):
        return True
    parts = method.split(":")
    return (
        len(parts) == 4
        and parts[0] == "scrypt"
        and parts[2:] == ["8", "3"]
        and parts[1].isdigit()
        and int(parts[1]) < HttpSecuritySettings.AUTH_SCRYPT_N
    )


@contextmanager
def _password_work() -> Iterator[None]:
    """Bound process memory even when many distinct clients pass Redis admission."""
    if not _slots.acquire(blocking=False):
        raise HTTPException(
            503, "Authentication temporarily unavailable", headers={"Retry-After": "1"}
        )
    try:
        yield
    finally:
        _slots.release()


def verify_password(stored: str, supplied: str) -> bool:
    """Verify an existing local credential under the process memory budget."""
    with _password_work():
        try:
            return bool(check_password_hash(stored, supplied))
        except (ValueError, OverflowError):
            return False


def hash_password(password: str) -> str:
    """Derive a randomly salted, memory-hard verifier for a local password."""
    with _password_work():
        return str(generate_password_hash(password, method=PASSWORD_METHOD))
