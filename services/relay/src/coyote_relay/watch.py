# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Discover mounted manifests and submit durable sample jobs over HTTP."""

import argparse
import fnmatch
import hashlib
import json
import logging
import os
import re
import shutil
import signal
import stat
import threading
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

import yaml
from coyote.application.errors import diagnostic_line, ingest_failure_message
from coyote.application.ingest.upload_archive import MAX_ARCHIVE_UNCOMPRESSED_BYTES
from coyote.contracts.manifests import (
    ALL_MANIFEST_FILE_KEYS,
    normalize_manifest_files,
    parse_yaml_payload,
)

from coyote_relay import submit
from coyote_relay.config import ApiConnection

logger = logging.getLogger(__name__)


@contextmanager
def open_input(path: Path, roots: tuple[Path, ...]) -> Iterator[BinaryIO]:
    """Open a regular file beneath a configured root without following link components."""
    path = Path(os.path.normpath(path))
    root = next((base for base in roots if path.is_relative_to(base)), None)
    if root is None or path == root:
        raise ValueError("Declared input is outside the configured input directories")
    relative = path.relative_to(root)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(root, flags)
    try:
        for component in relative.parts[:-1]:
            child = os.open(component, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("Declared input must be a regular file")
            yield stream
    finally:
        os.close(directory)


def file_stamp(info: os.stat_result) -> tuple[int, int, int, int]:
    """Identify an open file and catch replacements and in-place edits during a scan."""
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def make_archive(
    args: argparse.Namespace, manifest: Path, content: bytes, destination: Path
) -> Path | None:
    """Stream declared analysis files into an upload ZIP while preserving relative names."""
    payload = normalize_manifest_files(parse_yaml_payload(content.decode("utf-8")))
    members = {}
    for key in ALL_MANIFEST_FILE_KEYS:
        item = payload["files"].get(key)
        if item is None:
            continue
        value = item.get("path") if isinstance(item, dict) else item
        if value is None:
            continue
        if not isinstance(value, str):
            raise ValueError(f"Invalid file descriptor for {key}")
        declared = Path(value.strip().replace("\\", "/"))
        local = manifest.parent / declared
        if args.remote_root and declared.is_relative_to(args.remote_root):
            local = args.directory / declared.relative_to(args.remote_root)
        name = (
            declared.name
            if declared.is_absolute() or ".." in declared.parts
            else declared.as_posix()
        )
        local = Path(os.path.normpath(local))
        if name in members and members[name] != local:
            raise ValueError("Declared files have ambiguous archive names")
        members[name] = local
    if not members:
        return None
    total = 0
    with zipfile.ZipFile(
        destination, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=1
    ) as archive:
        for name, local in members.items():
            with open_input(local, args.input_roots) as source:
                before = file_stamp(os.fstat(source.fileno()))
                total += before[2]
                if total > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                    raise ValueError("Declared files exceed the server archive size limit")
                with archive.open(name, "w", force_zip64=True) as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                if (
                    file_stamp(local.stat()) != before
                    or file_stamp(os.fstat(source.fileno())) != before
                ):
                    raise OSError("Input changed during packaging")
    return destination


def clear_spool(spool: Path) -> None:
    """Discard only the two temporary upload files owned by the locked watcher."""
    for name in ("manifest.yaml", "inputs.zip"):
        (spool / name).unlink(missing_ok=True)


def submit_manifest(
    args: argparse.Namespace,
    path: Path,
    content: bytes,
    generation: tuple[int, ...],
    journal: Path,
    identity: dict,
) -> dict:
    """Stage local bytes, persist intent, and keep the API's acceptance across restarts."""
    spool = args.state_dir / "spool"
    snapshot = spool / "manifest.yaml"
    try:
        snapshot.write_bytes(content)
        try:
            archive = make_archive(args, path, content, spool / "inputs.zip")
        except (ValueError, TypeError, yaml.YAMLError) as exc:
            receipt = {
                **identity,
                "state": "terminal",
                "acknowledgement": {
                    "status": "failed",
                    "message": ingest_failure_message(exc)
                    if not isinstance(exc, TypeError)
                    else "Invalid manifest structure. Check the declared input files.",
                },
            }
        else:
            token = submit.load_token(args)
            if file_stamp(path.stat()) != generation:
                raise OSError("Manifest changed during packaging")
            request = argparse.Namespace(**vars(args), archive=archive)
            submit.save_receipt(journal, {**identity, "state": "pending"})
            try:
                ack = submit.upload(request, snapshot, token)
            except submit.UploadConnectionError:
                submit.save_receipt(journal, {**identity, "state": "retry", "reason": "connection"})
                raise
            except submit.UploadResponseError as exc:
                if exc.status in {401, 403, 429}:
                    submit.save_receipt(
                        journal, {**identity, "state": "retry", "http_status": exc.status}
                    )
                    raise
                if exc.status not in {400, 413, 422}:
                    raise
                receipt = {
                    **identity,
                    "state": "terminal",
                    "acknowledgement": {
                        "status": "failed",
                        "message": ingest_failure_message(exc)
                        if not isinstance(exc, TypeError)
                        else "Invalid manifest structure. Check the declared input files.",
                    },
                }
            else:
                receipt = {**identity, "state": "accepted", "acknowledgement": ack}
        submit.save_receipt(journal, receipt)
        return receipt
    finally:
        clear_spool(spool)


def process_manifest(args: argparse.Namespace, path: Path, journal: Path) -> str:
    """Advance a manifest by at most one upload, one poll and one terminal rename."""
    with open_input(path, (args.directory,)) as stream:
        generation = file_stamp(os.fstat(stream.fileno()))
        content = stream.read()
    if file_stamp(path.stat()) != generation:
        raise OSError("Manifest changed during discovery")
    digest = hashlib.sha256(content).hexdigest()
    relative = path.relative_to(args.directory)
    remote_path = str(args.remote_root / relative) if args.remote_host else None
    scope = dict(
        base_url=args.base_url,
        source=str(path),
        remote_host=args.remote_host,
        remote_path=remote_path,
        ssh_port=args.ssh_port,
    )
    identity = dict(scope=scope, sha256=digest, mtime_ns=generation[-1])
    receipt = json.loads(journal.read_text()) if journal.exists() else {}
    if receipt and receipt["scope"] != scope:
        raise ValueError("Receipt belongs to different submission or marker settings")
    state = receipt.get("state")
    if state and state != "retry":
        same_input = receipt["sha256"] == digest and receipt["mtime_ns"] == generation[-1]
        if state == "marked" and same_input:
            return "marked"
        if not same_input:
            if state == "terminal":
                # A crash can follow rename but precede the final journal update.
                suffix = ".done" if receipt["acknowledgement"]["status"] == "ok" else ".failed"
                with open_input(path.with_name(path.name + suffix), (args.directory,)) as old:
                    if (
                        os.fstat(old.fileno()).st_mtime_ns != receipt["mtime_ns"]
                        or hashlib.file_digest(old, "sha256").hexdigest() != receipt["sha256"]
                    ):
                        raise ValueError("Previous terminal manifest needs marker reconciliation")
            elif state != "marked":
                raise ValueError("Manifest changed before its previous submission was acknowledged")
            journal.rename(journal.with_name(f"{journal.stem}.{uuid4().hex}.json"))
            receipt = {}
    if not receipt or state == "retry":
        receipt = submit_manifest(args, path, content, generation, journal, identity)
    if receipt["state"] == "accepted":
        task_id = receipt["acknowledgement"]["task_id"]
        status = submit.fetch_job_status(
            args, task_id, submit.load_token(args), timeout=min(args.timeout, 30)
        )
        if status["state"] in {"PENDING", "STARTED"}:
            return status["state"]
        receipt = submit.record_terminal_status(receipt, journal, status)
    if receipt["state"] != "terminal":
        raise ValueError("Unconfirmed submission requires journal reconciliation")
    status = receipt["acknowledgement"]["status"]
    if status not in {"ok", "failed"}:
        raise ValueError("Invalid terminal receipt")
    if file_stamp(path.stat()) != generation:
        raise OSError("Manifest changed before acknowledgement")
    suffix = ".done" if status == "ok" else ".failed"
    if args.remote_host:
        submit.mark_remote(args, remote_path, suffix, digest)
    else:
        submit.mark_local(path, path.with_name(path.name + suffix))
    submit.save_receipt(journal, {**receipt, "state": "marked"})
    return suffix


def scan(args: argparse.Namespace, stop: threading.Event) -> None:
    """Advance each eligible manifest independently and keep patient details out of logs."""

    def scan_error(exc: OSError) -> None:
        logger.warning("Directory scan incomplete (%s, errno %s)", type(exc).__name__, exc.errno)

    manifests = (
        folder / name
        for folder, _, names in args.directory.walk(on_error=scan_error)
        for name in names
        if fnmatch.fnmatchcase(name, args.pattern)
    )
    for path in manifests:
        if stop.is_set():
            break
        key = hashlib.sha256(os.fsencode(path)).hexdigest()
        journal = args.state_dir / f"{key}.json"
        try:
            if path.suffix.lower() not in {".yaml", ".yml"} or not stat.S_ISREG(
                path.lstat().st_mode
            ):
                continue
            result = process_manifest(args, path, journal)
            if result in {".done", ".failed"}:
                logger.info("Manifest %s marked %s", key, result)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            logger.warning(
                "Manifest %s held (%s). Inspect %s.error.json in the private state directory before resubmitting.",
                key,
                type(exc).__name__,
                key,
            )
            # Diagnostic details may contain clinical filenames. Only private state contains them.
            submit.save_receipt(
                args.state_dir / f"{key}.error.json",
                {"source": str(path), "error": diagnostic_line(str(exc), 1600)},
            )
        else:
            (args.state_dir / f"{key}.error.json").unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    """Run the standalone directory service using the configured HTTP API."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--pattern", default="*coyote4.yaml", help="Recursive filename glob")
    parser.add_argument(
        "--input-root",
        type=Path,
        action="append",
        default=[],
        help="Additional trusted mount containing declared analysis files",
    )
    parser.add_argument(
        "--state-dir",
        type=Path,
        required=True,
        help="Private, persistent writable directory outside the input mounts",
    )
    parser.add_argument(
        "--remote",
        dest="remote_host",
        default=os.environ.get("COYOTE_RELAY_WATCH_REMOTE") or None,
        help="SSH account for marker renames only",
    )
    parser.add_argument(
        "--remote-root",
        type=Path,
        default=os.environ.get("COYOTE_RELAY_WATCH_REMOTE_ROOT") or None,
        help="Server path corresponding to --directory",
    )
    parser.add_argument(
        "--identity-file",
        type=Path,
        default=os.environ.get("COYOTE_RELAY_WATCH_IDENTITY_FILE") or None,
    )
    parser.add_argument(
        "--known-hosts-file",
        type=Path,
        default=os.environ.get("COYOTE_RELAY_WATCH_KNOWN_HOSTS_FILE") or None,
        help="Verified OpenSSH host keys for marker acknowledgements",
    )
    parser.add_argument("--ssh-port", type=int, default=22)
    parser.add_argument("--base-url")
    parser.add_argument("--ca-bundle")
    tokens = parser.add_mutually_exclusive_group()
    tokens.add_argument("--token-file")
    tokens.add_argument("--token-env")
    parser.add_argument("--interval", type=int, default=30, help="Seconds between directory scans")
    parser.add_argument("--timeout", type=int, default=1800, help="HTTP upload timeout in seconds")
    parser.set_defaults(
        strict_ssh=True,
        token=None,
        auth="bearer",
        asynchronous=True,
        update_existing=False,
        increment=False,
    )
    args = parser.parse_args(argv)
    try:
        conn = ApiConnection.resolve(base_url=args.base_url, ca_bundle=args.ca_bundle)
        args.base_url, args.ca_bundle = conn.base_url, conn.ca_bundle
        if min(args.timeout, args.interval) <= 0 or not 1 <= args.ssh_port <= 65535:
            raise ValueError("Supply a positive interval and timeout and a valid SSH port")
        if not args.pattern or "/" in args.pattern or args.pattern in {".", ".."}:
            raise ValueError("--pattern must be a filename glob")
        if args.remote_host:
            if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*", args.remote_host):
                raise ValueError("--remote must be an SSH alias or user@server")
            args.remote_root = args.remote_root or args.directory.absolute()
            if not args.remote_root.is_absolute() or ".." in args.remote_root.parts:
                raise ValueError("--remote-root must be an absolute server directory")
        elif args.remote_root or args.identity_file or args.known_hosts_file or args.ssh_port != 22:
            raise ValueError("SSH settings require --remote")
        args.directory = args.directory.resolve(strict=True)
        args.input_roots = (args.directory, *(p.resolve(strict=True) for p in args.input_root))
        if not all(p.is_dir() for p in args.input_roots):
            raise ValueError("Input roots must be directories")
        args.state_dir = args.state_dir.resolve()
        if any(
            args.state_dir.is_relative_to(p) or p.is_relative_to(args.state_dir)
            for p in args.input_roots
        ):
            raise ValueError("Keep the private watcher state separate from all input roots")
        for credential in (args.token_file, args.identity_file, args.known_hosts_file):
            if credential:
                secret = Path(credential).expanduser().resolve(strict=True)
                if any(secret.is_relative_to(p) for p in args.input_roots):
                    raise ValueError(
                        "Keep credentials outside the watched and additional input roots"
                    )
        args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        state = args.state_dir.stat()
        if state.st_uid != os.geteuid() or stat.S_IMODE(state.st_mode) & 0o077:
            raise ValueError("--state-dir must be owned by the watcher and private (mode 0700)")
        submit.load_token(args)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    stop = threading.Event()
    with submit.submission_lock(args.state_dir / "watch.lock"):
        spool = args.state_dir / "spool"
        spool.mkdir(mode=0o700, exist_ok=True)
        clear_spool(spool)
        prior = {
            sig: signal.signal(sig, lambda *_: stop.set())
            for sig in (signal.SIGTERM, signal.SIGINT)
        }
        logger.info(
            "Relay directory watcher started (%s markers)", "SSH" if args.remote_host else "local"
        )
        try:
            while not stop.is_set():
                scan(args, stop)
                stop.wait(args.interval)
        finally:
            for sig, previous in prior.items():
                signal.signal(sig, previous)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
