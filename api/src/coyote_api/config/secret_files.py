# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Read private mounted application secrets without copying them into the environment."""

import os
import stat
from pathlib import Path


def read_secret(name: str) -> str:
    """Read one credential from the environment or an owner-readable secret file."""
    direct = os.environ.get(name, "")
    filename = os.environ.get(name + "_FILE")
    if not filename:
        return direct
    if direct or not Path(filename).is_absolute():
        raise RuntimeError(f"Configure only {name}_FILE with an absolute path")
    try:
        # Nonblocking open prevents a misconfigured FIFO from hanging startup.
        fd = os.open(filename, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise ValueError
            raw = stream.read(4097)
            value = raw.decode("utf-8").rstrip("\r\n")
            if (
                len(raw) > 4096
                or len(value) < 16
                or "\n" in value
                or "\r" in value
                or "\0" in value
                or "CHANGE_ME" in value
            ):
                raise ValueError
            return value
    except (OSError, ValueError):
        raise RuntimeError(
            f"{name}_FILE must contain a private single-line secret of at least 16 characters"
        ) from None
