#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Submit an analysis-server manifest and apply only a saved terminal API acknowledgement.

Requires curl, plus SSH/SCP for remote inputs. No API host imports or database
access are used.
"""

from __future__ import annotations

import argparse
import errno
import fcntl
import hashlib
import json
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

from coyote.application.errors import diagnostic_line, response_failure

from coyote_relay.config import ApiConnection, configured_value, read_token


@contextmanager
def submission_lock(path: Path):
    """Hold an exclusive submission lock and remove its file on exit.

    Recheck the inode after acquisition so a process that opened an unlinked old
    lock cannot submit concurrently with a process using the replacement file.
    A competing process never removes the current owner's lock.
    """
    while True:
        lock = path.open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            lock.close()
            raise ValueError("Another process is submitting this manifest") from exc
        except BaseException:
            lock.close()
            raise
        identity = os.fstat(lock.fileno())
        try:
            current = path.stat()
        except FileNotFoundError:
            lock.close()
            continue
        if (current.st_dev, current.st_ino) != (identity.st_dev, identity.st_ino):
            lock.close()
            continue
        break
    try:
        yield
    finally:
        try:
            current = path.stat()
            if (current.st_dev, current.st_ino) == (identity.st_dev, identity.st_ino):
                path.unlink()
        except FileNotFoundError:
            pass
        finally:
            lock.close()


def fingerprint(path: Path) -> str:
    """Hash the manifest so an acknowledgement cannot rename subsequently edited input."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def form_file(field: str, path: Path, content_type: str) -> str:
    """Quote a local filename for curl's multipart form syntax."""
    escaped = str(path).replace("\\", "\\\\").replace('"', '\\"')
    return f'{field}=@"{escaped}";type={content_type}'


def streamed_upload(command: list[str], config: str) -> subprocess.CompletedProcess:
    """Print server log events live and retain only the terminal API response.

    A dropped connection or a stream without its terminal event cannot finalize
    the manifest, even when the HTTP headers reported success.
    """
    terminal = None
    status_code = ""
    error_body = ""
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1
    ) as process:
        process.stdin.write(config)
        process.stdin.close()
        for line in process.stdout:
            line = line.strip()
            if not line:
                continue
            if line.isdigit() and len(line) == 3:
                status_code = line
                continue
            try:
                event = json.loads(line)
            except ValueError:
                error_body = (error_body + line)[:16000]
                continue
            if not isinstance(event, dict) or "event" not in event:
                error_body = line[:16000]
                continue
            kind = event["event"]
            if kind == "log":
                print(
                    f"{event.get('timestamp', '')} {event.get('level', 'INFO'):7} "
                    f"{event.get('message', '')}",
                    file=sys.stderr,
                    flush=True,
                )
            elif kind in {"result", "error"}:
                if terminal is not None:
                    raise ValueError("API stream returned multiple terminal events")
                terminal = event
        returncode = process.wait()
    if returncode or not status_code.isdigit() or not 200 <= int(status_code) < 300:
        return subprocess.CompletedProcess(
            command, returncode, stdout=f"{error_body}\n{status_code}"
        )
    if terminal is None:
        raise ValueError(
            "API stream ended without a terminal ingest acknowledgement; outcome is unconfirmed"
        )
    if terminal["event"] == "error":
        status_code = str(terminal.get("status_code", 500))
    return subprocess.CompletedProcess(
        command, returncode, stdout=f"{json.dumps(terminal.get('data'))}\n{status_code}"
    )


def load_token(args: argparse.Namespace) -> str:
    """Read an explicit token, token file, or the selected authentication environment variable.

    Args:
        args: Parsed authentication arguments. Explicit sources take precedence over environment.

    Returns:
        One validated header-safe secret; callers must never persist or print it.

    Raises:
        ValueError: The credential is absent, oversized or contains unsafe header characters.
        OSError: The selected token file cannot be read.
    """
    return read_token(token=args.token, token_file=args.token_file, token_env=args.token_env)


def authorization_config(args: argparse.Namespace, token: str) -> str:
    """Build curl's stdin-only credential configuration without exposing it in curl arguments."""
    header = {
        "internal": "X-Coyote-Internal-Token",
        "ingest": "X-Coyote-Ingest-Token",
        "bearer": "Authorization",
    }[args.auth]
    value = "Bearer " + token if args.auth == "bearer" else token
    return f'header = "{header}: {value}"\n'


class UploadResponseError(ValueError):
    """HTTP refusal or error response received while submitting an upload."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class UploadConnectionError(ValueError):
    """The client could not connect and sent no upload."""


def upload(args: argparse.Namespace, manifest: Path, token: str) -> dict:
    """Upload multipart files and require terminal evidence or durable background acceptance.

    Raises:
        ValueError: Transport, HTTP, or response validation fails; outcome is unconfirmed.
    """
    command = [
        "curl",
        "--silent",
        "--config",
        "-",
        "--connect-timeout",
        "15",
        "--max-time",
        str(args.timeout),
        "--write-out",
        "\n%{http_code}",
        "--form",
        form_file("yaml_file", manifest, "text/yaml"),
        "--form",
        f"update_existing={str(args.update_existing).lower()}",
        "--form",
        f"increment={str(args.increment).lower()}",
    ]
    if not args.asynchronous:
        command.extend(["--form", "acknowledge=true"])
    streaming = getattr(args, "verbose", False) and not args.asynchronous
    if streaming:
        command.extend(["--no-buffer", "--form", "verbose=true"])
    if args.archive:
        archive = Path(args.archive).expanduser().resolve(strict=True)
        if not archive.is_file():
            raise ValueError("The archive must be a regular ZIP file")
        command.extend(["--form", form_file("data_archive", archive, "application/zip")])
    if args.ca_bundle:
        command.extend(["--cacert", args.ca_bundle])
    command.append(
        args.base_url
        + "/api/v1/internal/ingest/sample-bundle/upload"
        + ("/async" if args.asynchronous else "")
    )
    config = authorization_config(args, token)
    if streaming:
        result = streamed_upload(command, config)
    else:
        result = subprocess.run(
            command, input=config, text=True, stdout=subprocess.PIPE, check=False
        )
    if result.returncode:
        connection_failures = {
            5: "Could not resolve the proxy hostname. Check the proxy address and DNS.",
            6: "Could not resolve the API hostname. Check the API URL and DNS.",
            7: "Could not connect to the API. Check its listener, port and network access.",
            60: "The API certificate could not be verified. Check the hostname and trusted CA bundle.",
        }
        if result.returncode in connection_failures:
            raise UploadConnectionError(
                f"{connection_failures[result.returncode]} (curl exit {result.returncode})"
            )
        raise ValueError(
            f"Upload transport failed (curl exit {result.returncode}); ingest outcome is unconfirmed. Keep the receipt and reconcile before resubmitting."
        )
    body, _, code = result.stdout.rpartition("\n")
    if not code.isdigit() or not 200 <= int(code) < 300:
        status = int(code) if code.isdigit() else 0
        message = response_failure("Submit ingest bundle", status, body)
        raise UploadResponseError(
            status, f"{message}. No terminal ingest acknowledgement was received."
        )
    try:
        acknowledgement = json.loads(body)
    except ValueError as exc:
        raise ValueError("API response is not JSON; ingest outcome is unconfirmed") from exc
    if args.asynchronous:
        if (
            not isinstance(acknowledgement, dict)
            or acknowledgement.get("status") != "accepted"
            or not isinstance(acknowledgement.get("task_id"), str)
            or not acknowledgement["task_id"]
        ):
            raise ValueError(
                "API response is not a durable job acceptance; reconcile before resubmitting"
            )
        return acknowledgement
    if (
        not isinstance(acknowledgement, dict)
        or acknowledgement.get("status") not in {"ok", "failed"}
        or not isinstance(acknowledgement.get("message"), str)
    ):
        raise ValueError("API response is not a terminal ingest acknowledgement")
    if acknowledgement["status"] == "ok" and not acknowledgement.get("sample_id"):
        raise ValueError("Successful acknowledgement is missing sample_id")
    result_payload = acknowledgement.get("result")
    if isinstance(result_payload, dict):
        for warning in result_payload.get("warnings", []):
            print(f"Warning: {warning}", file=sys.stderr)
    return acknowledgement


def fetch_job_status(args: argparse.Namespace, task_id: str, token: str, *, timeout: float) -> dict:
    """Read one owned job through the same verified API and credential used for submission."""
    command = [
        "curl",
        "--silent",
        "--config",
        "-",
        "--connect-timeout",
        "15",
        "--max-time",
        str(timeout),
        "--write-out",
        "\n%{http_code}",
    ]
    if args.ca_bundle:
        command.extend(["--cacert", args.ca_bundle])
    command.append(args.base_url + "/api/v1/internal/tasks/" + quote(task_id, safe=""))
    response = subprocess.run(
        command,
        input=authorization_config(args, token),
        text=True,
        stdout=subprocess.PIPE,
        check=False,
    )
    body, _, code = response.stdout.rpartition("\n")
    if response.returncode:
        raise ValueError(
            f"Job status lookup lost its connection (curl exit {response.returncode}). Keep the receipt and resume polling."
        )
    if code != "200":
        message = response_failure(
            "Read accepted job status", int(code) if code.isdigit() else 0, body, read_only=True
        )
        raise ValueError(f"{message}. Keep the receipt and resume polling the saved job.")
    try:
        status = json.loads(body)
    except ValueError as exc:
        raise ValueError("Job status is not JSON; keep the accepted receipt") from exc
    if (
        not isinstance(status, dict)
        or status.get("task_id") != task_id
        or status.get("state") not in {"PENDING", "STARTED", "SUCCESS", "FAILURE"}
    ):
        raise ValueError("Invalid job status; keep the accepted receipt")
    return status


def finish_accepted(
    args: argparse.Namespace, receipt: dict, receipt_path: Path, token: str
) -> dict:
    """Optionally poll a durably accepted job; persist terminal evidence before renaming inputs.

    A timeout or authentication failure retains the accepted job ID. Re-running with
    --async --wait resumes that job rather than submitting another upload.
    """
    if not args.wait:
        return receipt
    deadline = time.monotonic() + args.wait_timeout
    task_id = receipt["acknowledgement"]["task_id"]
    last_state = None
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("Wait timed out; rerun with --async --wait to resume the saved job")
        status = fetch_job_status(args, task_id, token, timeout=min(args.timeout, remaining))
        if getattr(args, "verbose", False) and status["state"] != last_state:
            print(f"Job {task_id}: {status['state']}", file=sys.stderr, flush=True)
            last_state = status["state"]
        if status["state"] in {"SUCCESS", "FAILURE"}:
            return record_terminal_status(receipt, receipt_path, status)
        time.sleep(min(args.poll_interval, max(0, deadline - time.monotonic())))


def record_terminal_status(receipt: dict, receipt_path: Path, status: dict) -> dict:
    """Persist the final API outcome before acknowledging a manifest."""
    if status["state"] not in {"SUCCESS", "FAILURE"}:
        raise ValueError("A terminal job status is required")
    task_id = receipt["acknowledgement"]["task_id"]
    result = status.get("result") or {}
    if status["state"] == "SUCCESS" and (
        not isinstance(result, dict) or not result.get("sample_id")
    ):
        raise ValueError("Successful job has no sample ID; reconcile the accepted job")
    if not isinstance(result, dict):
        result = {}
    acknowledgement = {
        "status": "ok" if status["state"] == "SUCCESS" else "failed",
        "sample_id": result.get("sample_id"),
        "sample_name": result.get("sample_name"),
        "message": "Background sample ingestion completed"
        if status["state"] == "SUCCESS"
        else str(status.get("error") or "Background ingestion failed"),
        "result": result,
    }
    receipt = {
        **receipt,
        "state": "terminal",
        "acknowledgement": acknowledgement,
        "task_id": task_id,
    }
    save_receipt(receipt_path, receipt)
    return receipt


def save_receipt(path: Path, receipt: dict) -> None:
    """Atomically persist a private receipt before moving the manifest."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", dir=path.parent, prefix=path.name, delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(receipt, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def upload_once(
    args: argparse.Namespace, manifest: Path, receipt_path: Path, identity: dict
) -> dict:
    """Upload once under the caller's lock, or recover/resume saved job evidence.

    Args:
        args: Upload options including authentication mode and the local ZIP path.
        manifest: Local manifest bytes submitted to the API.
        receipt_path: Durable private journal retained across coordinator restarts.
        identity: Manifest hash, API URL, submission options, and remote source if used.

    Returns:
        Saved acknowledgement with source identity; accepted jobs remain nonterminal until polled.

    Raises:
        ValueError: The journal conflicts, an outcome is unknown, or credentials are missing.
        OSError: Input or journal persistence fails. No upload precedes journal persistence.

    Notes:
        A pending journal deliberately blocks retries after a timeout or process kill.
        It must be reconciled against the API before an operator archives it for resubmission.
        All coordinators for a source must share this journal and its enclosing lock.
    """
    identity = {
        **identity,
        "archive_sha256": fingerprint(Path(args.archive).expanduser().resolve(strict=True))
        if args.archive
        else None,
    }
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())
        if not isinstance(receipt, dict) or any(
            key not in receipt or receipt[key] != value for key, value in identity.items()
        ):
            raise ValueError("Saved submission differs; reconcile and archive its receipt first")
        acknowledgement = receipt.get("acknowledgement")
        if (
            receipt.get("state") == "accepted"
            and isinstance(acknowledgement, dict)
            and acknowledgement.get("status") == "accepted"
            and acknowledgement.get("task_id")
        ):
            return finish_accepted(
                args, receipt, receipt_path, load_token(args) if args.wait else ""
            )
        if not isinstance(acknowledgement, dict) or acknowledgement.get("status") not in {
            "ok",
            "failed",
        }:
            raise ValueError(
                "Previous ingest outcome is unconfirmed; reconcile before resubmitting"
            )
        if acknowledgement["status"] == "ok" and not acknowledgement.get("sample_id"):
            raise ValueError("Saved successful acknowledgement has no sample_id; reconcile first")
        return receipt
    token = load_token(args)
    save_receipt(receipt_path, {**identity, "state": "pending"})
    acknowledgement = upload(args, manifest, token)
    if acknowledgement.get("status") == "accepted":
        receipt = {**identity, "state": "accepted", "acknowledgement": acknowledgement}
        save_receipt(receipt_path, receipt)
        return finish_accepted(args, receipt, receipt_path, token)
    receipt = {**identity, "state": "terminal", "acknowledgement": acknowledgement}
    save_receipt(receipt_path, receipt)
    return receipt


def remote_connection(args: argparse.Namespace, program: str) -> list[str]:
    """Build noninteractive SSH/SCP options without disabling host-key verification."""
    command = [program, "-o", "BatchMode=yes", "-o", "ConnectTimeout=15"]
    if getattr(args, "strict_ssh", False):
        command.extend(
            [
                "-o",
                "StrictHostKeyChecking=yes",
                "-o",
                "ForwardAgent=no",
                "-o",
                "ServerAliveInterval=15",
                "-o",
                "ServerAliveCountMax=2",
            ]
        )
        if args.known_hosts_file:
            command.extend(["-o", f"UserKnownHostsFile={args.known_hosts_file}"])
    if args.identity_file:
        command.extend(["-i", args.identity_file])
        if getattr(args, "strict_ssh", False):
            command.extend(["-o", "IdentitiesOnly=yes"])
    command.extend(["-P" if program == "scp" else "-p", str(args.ssh_port)])
    return command


def remote_command(args: argparse.Namespace, script: str, *parameters: str) -> None:
    """Run a quoted shell operation on the analysis server; propagate any failure."""
    command = remote_connection(args, "ssh") + [
        args.remote_host,
        "sh -s -- " + " ".join(shlex.quote(value) for value in parameters),
    ]
    result = subprocess.run(command, input=script, text=True, capture_output=True, check=False)
    if result.returncode:
        # Only messages emitted deliberately by the bundled acknowledgement script are public.
        reason = result.stderr.strip()
        if reason in {
            "Remote YAML changed; acknowledgement retained, file not renamed",
            "Neither original YAML nor acknowledged destination exists",
            "Remote YAML is not a regular file",
            "Could not acknowledge manifest without overwriting a marker",
        }:
            raise ValueError(reason)
        raise ValueError(
            f"Remote manifest check or rename failed (SSH exit {result.returncode}). Check SSH access and the manifest and marker permissions."
        )


def fetch_remote(args: argparse.Namespace, source: str, destination: Path) -> None:
    """Fetch one literal absolute remote path with SCP, without wildcard expansion."""
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+", source):
        raise ValueError(
            "Remote paths must be absolute and contain only letters, numbers, /, _, ., or -"
        )
    command = remote_connection(args, "scp") + [
        "-q",
        f"{args.remote_host}:{source}",
        str(destination),
    ]
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    if result.returncode:
        raise ValueError(
            f"Remote input transfer failed (SCP exit {result.returncode}). Check SSH access and read permission on the source file."
        )


def finalize_remote(args: argparse.Namespace, receipt: dict) -> int:
    """Apply a saved result remotely only while the original YAML hash still matches."""
    if (
        receipt.get("base_url") != args.base_url
        or receipt.get("remote_host") != args.remote_host
        or receipt.get("remote_path") != args.yaml
    ):
        raise ValueError("Saved acknowledgement belongs to another remote input or API")
    acknowledgement = receipt["acknowledgement"]
    if acknowledgement.get("status") not in {"ok", "failed"}:
        raise ValueError("Saved acknowledgement has no terminal status")
    suffix = ".done" if acknowledgement["status"] == "ok" else ".failed"
    mark_remote(args, args.yaml, suffix, receipt["sha256"])
    print(f"{acknowledgement['status']}: {acknowledgement['message']}")
    print(f"Remote manifest: {args.remote_host}:{args.yaml + suffix}")
    return 0 if suffix == ".done" else 1


def mark_remote(args: argparse.Namespace, source: str, suffix: str, digest: str) -> None:
    """Acknowledge one previously read manifest through the selected SSH account."""
    remote_command(
        args,
        """set -eu
source=$1
destination=$2
expected=$3
fail() { echo "$1" >&2; exit 1; }
check_hash() {
    actual=$(sha256sum -- "$1")
    actual=${actual%% *}
    [ "$actual" = "$expected" ] || fail "Remote YAML changed; acknowledgement retained, file not renamed"
}
if [ ! -e "$source" ] && [ ! -L "$source" ]; then
    [ -f "$destination" ] && [ ! -L "$destination" ] || fail "Neither original YAML nor acknowledged destination exists"
    check_hash "$destination"
    exit 0
fi
[ -f "$source" ] && [ ! -L "$source" ] || fail "Remote YAML is not a regular file"
check_hash "$source"
if [ -e "$destination" ] || [ -L "$destination" ]; then
    history=$(mktemp -d "$source.history.XXXXXX")
    mv -- "$destination" "$history/"
fi
mv -nT -- "$source" "$destination"
[ ! -e "$source" ] || fail "Could not acknowledge manifest without overwriting a marker"
""",
        source,
        source + suffix,
        digest,
    )


def submission_options(args: argparse.Namespace) -> dict:
    """Return the request options recorded with an acknowledgement."""
    return {
        "increment": args.increment,
        "update_existing": args.update_existing,
        "archive": str(args.archive) if args.archive else None,
        **({"async": True} if args.asynchronous else {}),
    }


def submit_remote(args: argparse.Namespace) -> int:
    """Fetch inputs on the deployment server and finalize the analysis-server YAML.

    The durable local journal prevents reuploading a completed or uncertain submission.
    Its lock serializes coordinators sharing the state directory.
    """
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*", args.remote_host):
        raise ValueError("Use an SSH config alias or user@hostname for --remote-host")
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+\.ya?ml", args.yaml):
        raise ValueError(
            "Remote YAML must be an absolute literal .yaml or .yml path without shell metacharacters"
        )
    state = Path(args.state_dir).expanduser().absolute()
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = hashlib.sha256(f"{args.remote_host}:{args.yaml}".encode()).hexdigest()
    receipt_path = state / (key + ".ack.json")
    with submission_lock(state / (key + ".lock")):
        remote_command(
            args,
            """set -eu
[ -f "$1" ] && [ ! -L "$1" ] || { echo "Remote YAML is not a regular file" >&2; exit 1; }
""",
            args.yaml,
        )
        with tempfile.TemporaryDirectory(prefix="coyote4-upload-") as staging:
            manifest = Path(staging) / Path(args.yaml).name
            fetch_remote(args, args.yaml, manifest)
            local_args = SimpleNamespace(**vars(args))
            if args.archive:
                archive = Path(staging) / "inputs.zip"
                fetch_remote(args, args.archive, archive)
                local_args.archive = str(archive)
            identity = {
                "base_url": args.base_url,
                "remote_host": args.remote_host,
                "remote_path": args.yaml,
                "sha256": fingerprint(manifest),
                "options": submission_options(args),
            }
            receipt = upload_once(local_args, manifest, receipt_path, identity)
        print(f"Acknowledgement saved: {receipt_path}", flush=True)
        if receipt["state"] == "accepted":
            print(
                f"Accepted job: {receipt['acknowledgement']['task_id']}; rerun with --async --wait to finish"
            )
            return 0
        return finalize_remote(args, receipt)


def mark_local(manifest: Path, destination: Path) -> None:
    """Preserve any previous marker and acknowledge the current source file."""
    if destination.exists() or destination.is_symlink():
        history = Path(tempfile.mkdtemp(prefix=manifest.name + ".history.", dir=manifest.parent))
        destination.rename(history / destination.name)
    # Link/unlink preserves the file and refuses to overwrite a racing destination.
    try:
        os.link(manifest, destination)
    except OSError as exc:
        if exc.errno not in {errno.EPERM, errno.EOPNOTSUPP, errno.EMLINK}:
            raise
        # Some mounted filesystems permit a rename but disallow hard links.
        moved = subprocess.run(["mv", "-nT", "--", manifest, destination], capture_output=True)
        if moved.returncode:
            raise OSError("The watcher could not rename the manifest on this filesystem") from exc
        if manifest.exists():
            raise FileExistsError("A conflicting marker prevented acknowledgement")
    else:
        manifest.unlink()


def submit(args: argparse.Namespace) -> int:
    """Submit a local YAML once or finish renaming it from its saved acknowledgement.

    Args:
        args: Local manifest, upload options, and authentication mode.

    Returns:
        Zero for acknowledged success or one for acknowledged ingest failure.

    Raises:
        ValueError: Input or receipt is invalid, conflicting, or has an uncertain outcome.
        OSError: A local file operation fails; existing destination files are retained.
    """
    manifest = Path(args.yaml).expanduser().absolute()
    if manifest.is_symlink() or manifest.suffix.lower() not in {".yaml", ".yml"}:
        raise ValueError("Supply a regular .yaml or .yml manifest, not a symbolic link")
    receipt_path = manifest.with_name(manifest.name + ".ack.json")
    with submission_lock(manifest.with_name(manifest.name + ".submit.lock")):
        if not manifest.is_file():
            raise ValueError("Manifest does not exist or is not a regular file")
        digest = fingerprint(manifest)
        receipt = upload_once(
            args,
            manifest,
            receipt_path,
            {
                "sha256": digest,
                "base_url": args.base_url,
                "options": submission_options(args),
            },
        )
        if receipt["state"] == "accepted":
            print(
                f"Accepted job: {receipt['acknowledgement']['task_id']}\nReceipt: {receipt_path}\nRerun with --async --wait to finish"
            )
            return 0
        acknowledgement = receipt["acknowledgement"]
        if fingerprint(manifest) != digest:
            raise ValueError(
                "Manifest changed during submission; acknowledgement saved but file left unchanged"
            )
        suffix = ".done" if acknowledgement["status"] == "ok" else ".failed"
        destination = manifest.with_name(manifest.name + suffix)
        mark_local(manifest, destination)
        print(f"{acknowledgement['status']}: {acknowledgement['message']}")
        print(f"Manifest: {destination}\nAcknowledgement: {receipt_path}")
        return 0 if suffix == ".done" else 1


def main(argv: list[str] | None = None) -> int:
    """Submit a manifest and finalize it only after a terminal acknowledgement.

    Args:
        argv: Arguments excluding the executable name; None reads process arguments.

    Returns:
        Zero for success or an accepted background job, one for acknowledged ingest
        failure, or two when the outcome is unconfirmed or local processing fails.

    Raises:
        SystemExit: Arguments are invalid or help is requested.

    Notes:
        Submission contacts the configured API. Remote mode fetches inputs and applies
        acknowledged filename changes through the explicitly selected SSH host.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yaml", help="Manifest path, on --remote-host when supplied")
    parser.add_argument(
        "--remote-host",
        help="Analysis-server SSH alias or user@hostname; fetch via SCP and acknowledge via SSH",
    )
    parser.add_argument("--ssh-port", type=int, default=22)
    parser.add_argument(
        "--identity-file", help="SSH private key path, if not using the SSH agent/config"
    )
    parser.add_argument(
        "--state-dir",
        default=str(
            Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
            / "coyote4-ingest"
        ),
        help="Durable local receipts for remote inputs",
    )
    parser.add_argument(
        "--auth",
        choices=("internal", "bearer", "ingest"),
        help="Authentication header mode, or COYOTE_RELAY_AUTH (default: internal)",
    )
    parser.add_argument(
        "--base-url",
        help="Application URL including its prefix, or COYOTE_RELAY_API_URL",
    )
    token_source = parser.add_mutually_exclusive_group()
    token_source.add_argument(
        "--token",
        help="Explicit credential; literal arguments may appear in shell history and process listings",
    )
    token_source.add_argument(
        "--token-file",
        help="Read the credential from a local file instead of an environment variable",
    )
    token_source.add_argument(
        "--token-env",
        help="Read this environment variable instead of COYOTE_RELAY_TOKEN",
    )
    parser.add_argument(
        "--async",
        dest="asynchronous",
        action="store_true",
        help="Submit a durable background job without renaming the manifest",
    )
    parser.add_argument(
        "--wait",
        action="store_true",
        help="With --async, wait for or resume the saved job and apply its terminal acknowledgement",
    )
    parser.add_argument(
        "--wait-timeout",
        type=int,
        default=1800,
        help="Maximum job-polling time in seconds (default: 1800)",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=5,
        help="Seconds between job-status requests (default: 5)",
    )
    parser.add_argument(
        "--archive", help="Optional ZIP; remote path when --remote-host is supplied"
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=1800,
        help="Upload and synchronous ingest timeout in seconds (default: 1800)",
    )
    parser.add_argument(
        "--ca-bundle",
        help="Trusted CA bundle, or COYOTE_RELAY_CA_BUNDLE; TLS verification remains enabled",
    )
    parser.add_argument("--update-existing", action="store_true")
    parser.add_argument("--increment", action="store_true")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Show live synchronous ingest logs or background job state changes",
    )
    args = parser.parse_args(argv)
    try:
        connection = ApiConnection.resolve(base_url=args.base_url, ca_bundle=args.ca_bundle)
    except ValueError as exc:
        parser.error(str(exc))
    args.base_url, args.ca_bundle = connection.base_url, connection.ca_bundle
    args.auth = configured_value("auth", args.auth) or "internal"
    if args.auth not in {"internal", "bearer", "ingest"}:
        parser.error("Authentication mode must be internal, bearer or ingest")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.wait and not args.asynchronous:
        parser.error("--wait requires --async")
    if args.asynchronous and args.auth != "bearer":
        parser.error(
            "--async requires --auth bearer with an authorized session, service or personal token"
        )
    if args.wait_timeout <= 0 or not math.isfinite(args.poll_interval) or args.poll_interval <= 0:
        parser.error("--wait-timeout and --poll-interval must be positive")
    if not 1 <= args.ssh_port <= 65535:
        parser.error("--ssh-port must be between 1 and 65535")
    try:
        return submit_remote(args) if args.remote_host else submit(args)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(
            f"Submission not finalized: {diagnostic_line(exc.strerror if isinstance(exc, OSError) else str(exc), 1600)}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
