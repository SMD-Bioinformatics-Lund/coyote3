# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Constrain registered sample results to explicitly trusted filesystem roots."""

import errno
import logging
import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NoReturn

from coyote.domain.common.errors import api_error
from fastapi.concurrency import contextmanager_in_threadpool
from starlette.responses import FileResponse
from starlette.types import Receive, Scope, Send

from coyote_api.config.paths import DATA_CONTAINER_ROOT, RESULT_ROOTS


def unavailable(reason: str) -> NoReturn:
    """Log the failure category without including a patient identifier or filesystem path."""
    logging.getLogger(__name__).warning(
        "Sample plot unavailable", extra={"artifact_reason": reason}
    )
    raise api_error(404, "Registered sample artifact is not available")


def _filesystem_failure(exc: OSError) -> NoReturn:
    reason = {
        errno.ENOENT: "missing_file",
        errno.ENOTDIR: "invalid_path_component",
        errno.EACCES: "permission_denied",
        errno.EPERM: "permission_denied",
    }.get(exc.errno or 0, "path_resolution_failed")
    unavailable(reason)


def resolve_sample_file_path(value: str) -> Path:
    """Require both the registered absolute path and its regular-file target in trusted roots."""
    source = Path(value)
    roots = (DATA_CONTAINER_ROOT, *RESULT_ROOTS)
    if not source.is_absolute() or ".." in source.parts:
        unavailable("invalid_registered_path")
    if not any(source.is_relative_to(root) for root in roots):
        unavailable("disallowed_source")
    try:
        path = source.resolve(strict=True)
        if not any(path.is_relative_to(root) for root in roots):
            unavailable("disallowed_destination")
        if not stat.S_ISREG(path.stat().st_mode):
            unavailable("not_regular_file")
        return path
    except OSError as exc:
        _filesystem_failure(exc)
    except (RuntimeError, ValueError):
        unavailable("path_resolution_failed")


@contextmanager
def _open_canonical_file(path: Path) -> Iterator[int]:
    """Pin each path component to prevent symlink substitution before delivery."""
    directory = os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_PATH", os.O_RDONLY)
    descriptor = os.open("/", directory)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, directory, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        file = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
    except OSError as exc:
        _filesystem_failure(exc)
    finally:
        os.close(descriptor)
    try:
        if not stat.S_ISREG(os.fstat(file).st_mode):
            unavailable("not_regular_file")
        yield file
    finally:
        os.close(file)


class SamplePlotResponse(FileResponse):
    """Serve the opened inode, including range requests, on Linux and macOS."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async with contextmanager_in_threadpool(
            _open_canonical_file(Path(self.path))
        ) as descriptor:
            if sys.platform == "darwin":
                # macOS exposes a descriptor device. Use the pinned file for size and ranges.
                self.stat_result = os.fstat(descriptor)
                self.set_stat_headers(self.stat_result)
                self.path = f"/dev/fd/{descriptor}"
            else:
                self.path = f"/proc/self/fd/{descriptor}"
            # Keep the descriptor open through the last body chunk; an ASGI server
            # handling pathsend separately could open the path after this method returns.
            extensions = dict(scope.get("extensions", {}))
            extensions.pop("http.response.pathsend", None)
            await super().__call__({**scope, "extensions": extensions}, receive, send)
