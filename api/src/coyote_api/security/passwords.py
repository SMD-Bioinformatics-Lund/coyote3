# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Password hashing owned by the API credential boundary."""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import BoundedSemaphore

from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import VerificationError
from fastapi import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

from coyote_api.config.runtime_settings import HttpSecuritySettings

_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=HttpSecuritySettings.AUTH_ARGON2_MEMORY_KIB,
    parallelism=1,
    type=Type.ID,
)
# A valid, non-secret PHC encoding pays the same KDF cost for unknown local accounts.
DUMMY_PASSWORD_HASH = (
    f"$argon2id$v=19$m={_hasher.memory_cost},t={_hasher.time_cost},p={_hasher.parallelism}"
    "$c3ludGhldGljLXNhbHQ$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
)
_slots = BoundedSemaphore(HttpSecuritySettings.AUTH_KDF_CONCURRENCY)


def needs_password_upgrade(stored: str) -> bool:
    """Migrate successfully verified legacy hashes and increase weaker Argon2id costs."""
    if HttpSecuritySettings.AUTH_PASSWORD_SCHEME == "scrypt":
        return stored.startswith("pbkdf2:")
    if not stored.startswith("$argon2id$"):
        return stored.startswith(("scrypt:", "pbkdf2:"))
    params = extract_parameters(stored)
    return (
        params.memory_cost <= _hasher.memory_cost
        and params.time_cost <= _hasher.time_cost
        and (params.memory_cost < _hasher.memory_cost or params.time_cost < _hasher.time_cost)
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
    if not isinstance(stored, str) or len(stored) > 1024:
        return False
    with _password_work():
        try:
            if stored.startswith("$argon2id$"):
                params = extract_parameters(stored)
                if params.version != 19 or not (
                    1 <= params.time_cost <= 6
                    and 8 <= params.memory_cost <= 131072
                    and 1 <= params.parallelism <= 4
                ):
                    return False
                return _hasher.verify(stored, supplied)
            method = stored.partition("$")[0].split(":")
            if len(method) == 4 and method[0] == "scrypt":
                if int(method[1]) not in {32768, 65536, 131072} or method[2:] != ["8", "3"]:
                    return False
            elif len(method) == 3 and method[0] == "pbkdf2" and method[1] in {"sha256", "sha512"}:
                if not 1 <= int(method[2]) <= 5000000:
                    return False
            else:
                return False
            return bool(check_password_hash(stored, supplied))
        except (ValueError, OverflowError, VerificationError):
            return False


def hash_password(password: str) -> str:
    """Derive a randomly salted local verifier under the process memory budget."""
    with _password_work():
        if HttpSecuritySettings.AUTH_PASSWORD_SCHEME == "scrypt":
            return generate_password_hash(
                password, method=f"scrypt:{HttpSecuritySettings.AUTH_SCRYPT_N}:8:3"
            )
        return _hasher.hash(password)
