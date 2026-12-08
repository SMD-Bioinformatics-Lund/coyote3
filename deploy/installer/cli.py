# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""One command line for reviewed installation profiles and deployment operations."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

from scripts.release.build_sdk import EXTERNAL_DISTRIBUTIONS, ExternalArtifact

from .compose import Compose
from .config import (
    DEFAULT_STEPS,
    ENVIRONMENTS,
    ROOT,
    STEPS,
    Profile,
    environment_name,
    read_environment,
    validate_secrets,
)
from .development import main as watch
from .infrastructure import main as infrastructure
from .native import NativeInstaller
from .native_services import operation_lock
from .process import Console, Runner, redact
from .workflow import Installer, Options, reject_infrastructure


def _dependencies(argv: list[str]) -> int:
    """Prepare external dependency artifacts with host credentials before an image build."""
    parser = argparse.ArgumentParser(
        prog="install.sh dependencies",
        description="Prepare the pinned external wheels using the host Git credential helper.",
    )
    parser.parse_args(argv)
    for distribution in EXTERNAL_DISTRIBUTIONS:
        ExternalArtifact(ROOT, distribution).prepare()
    Console().log("Pinned Atlas artifact is ready in .release/atlas", "DONE")
    return 0


def _profile_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--mode",
        choices=("docker", "native"),
        default="docker",
        help="Application runtime (default: docker)",
    )
    parser.add_argument("--directory", type=Path, help="Private native application state directory")
    parser.add_argument(
        "--profile", action="append", help="Enable a Compose service group; may be repeated"
    )
    parser.add_argument("--env-file", type=Path, required=True, help="Reviewed environment file")
    parser.add_argument(
        "--environment",
        type=environment_name,
        choices=tuple(ENVIRONMENTS.values()),
        help=(
            f"Deployment environment; also accepts full names: {', '.join(ENVIRONMENTS)}. "
            "Must match ENV_NAME after normalization; otherwise inferred from the file"
        ),
    )
    parser.add_argument(
        "--project",
        "--project-name",
        "-p",
        help="Stable installation name (default: coyote4-ENV)",
    )
    parser.add_argument(
        "--compose-file",
        "--file",
        "-f",
        type=Path,
        action="append",
        dest="files",
        help="Complete ordered file selection instead of the profile defaults; repeat for overlays",
    )
    parser.add_argument(
        "--overlay",
        type=Path,
        action="append",
        help="Append a Compose overlay to the selected profile",
    )
    parser.add_argument(
        "--legacy", action="store_true", help="Use the maintained older-host Compose files"
    )


def _profile(args: argparse.Namespace) -> Profile:
    return Profile.load(
        args.env_file,
        environment=args.environment,
        project=args.project,
        files=args.files,
        overlays=args.overlay,
        legacy=args.legacy,
        service_profiles=args.profile,
        mode=args.mode,
        directory=args.directory,
    )


def _installation_arguments(parser: argparse.ArgumentParser) -> None:
    _profile_arguments(parser)
    parser.add_argument(
        "--steps",
        default=",".join(DEFAULT_STEPS),
        help="Comma-separated stages, run in canonical order: " + ",".join(STEPS),
    )
    parser.add_argument(
        "--ensure-indexes",
        action="store_true",
        help="Build and verify missing application indexes before bootstrap or startup",
    )
    parser.add_argument(
        "--collection",
        metavar="NAME",
        help="Limit index creation to one collection, such as variants or primary.samples",
    )
    for name, help_text in {
        "skip-build": "Use existing images or prepared native packages/assets",
        "skip-users": "Skip accounts; requires skipping application and knowledgebase data",
        "skip-application": "Skip application factory records on a fresh target",
        "skip-knowledgebase": "Skip bundled knowledgebase records on a fresh target",
        "with-knowledgebase-indexes": "Explicitly include knowledgebase indexes",
    }.items():
        parser.add_argument("--" + name, action="store_true", help=help_text)
    for name in ("identity-maintenance-uri-file", "knowledgebase-maintenance-uri-file"):
        parser.add_argument(
            "--" + name,
            type=Path,
            help="Owner-only credential file, scoped to the selected maintenance operation",
        )
    system_admin = parser.add_argument_group(
        "Initial system administrator (sys_admin)",
        "Manages accounts, access and system operations; the clinical admin role is separate.",
    )
    system_admin.add_argument(
        "--system-admin-username",
        metavar="USERNAME",
        help="Fixed login: coyote4.sysadmin; used only on a fresh target",
    )
    system_admin.add_argument(
        "--system-admin-email",
        metavar="EMAIL",
        help="Contact email for the initial system administrator",
    )
    superuser = parser.add_argument_group(
        "Initial emergency superuser (superuser)",
        "Privileged account for initial setup and controlled recovery.",
    )
    superuser.add_argument(
        "--superuser-username",
        metavar="USERNAME",
        help="Fixed login: coyote4.superuser; used only on a fresh target",
    )
    superuser.add_argument(
        "--superuser-email",
        metavar="EMAIL",
        help="Contact email for the initial emergency superuser",
    )


def _compose(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="install.sh compose",
        description="Versioned Compose operations. Place installer options before the Compose command.",
    )
    _profile_arguments(parser)
    parser.add_argument(
        "--prepare-directories",
        action="store_true",
        help="Explicitly prepare host storage before the command",
    )
    # REMAINDER prevents flags or words inside `run`/`exec` from becoming installer actions.
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.mode != "docker":
        parser.error("compose requires --mode docker; use app for native lifecycle commands")
    if args.command and args.command[0] == "--":
        args.command = args.command[1:]
    if not args.command:
        parser.error("a Compose command is required")
    profile = _profile(args)
    runner = Runner(profile.process_env)
    compose = Compose(profile, runner)
    operation = args.command[0]
    if profile.environment == "prod" and operation in {
        "build",
        "up",
        "create",
        "start",
        "restart",
        "run",
    }:
        # Resolve build arguments before Compose renders its cached configuration.
        runner.environment["GIT_COMMIT"] = runner.production_revision()
        compose.validate()
        if operation != "build":
            if operation in {"up", "create"}:
                if any(arg == "--pull" or arg.startswith("--pull=") for arg in args.command[1:]):
                    raise ValueError(
                        "Pull the release image separately so it can be verified before creation"
                    )
                if "--build" in args.command:
                    compose.run(["build"])
                    args.command.remove("--build")
            image_id = compose.verify_installed_image()
            if operation in {"start", "restart"} or (
                operation in {"up", "create"} and "--no-recreate" in args.command
            ):
                compose.verify_existing_containers(image_id)
    if args.prepare_directories:
        from .storage import prepare

        prepare(compose.config())
    compose.run(args.command)
    return 0


def _check(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="install.sh check",
        description="Check local settings without database or service connections.",
    )
    _profile_arguments(parser)
    parser.add_argument(
        "--resolved",
        action="store_true",
        help="Render Compose locally and validate center files and storage; requires host server packages",
    )
    parser.add_argument(
        "--prepare-directories",
        action="store_true",
        help="Explicitly create application storage; requires --resolved",
    )
    args = parser.parse_args(argv)
    validate_secrets(read_environment(args.env_file))
    if args.prepare_directories and not args.resolved:
        parser.error("--prepare-directories requires --resolved")
    if args.resolved:
        if args.mode != "docker":
            parser.error(
                "--resolved validates Compose mounts; native deployment validates its own paths"
            )
        from .preflight import validate
        from .storage import prepare

        profile = _profile(args)
        compose = Compose(profile, Runner(profile.process_env))
        config = compose.config()
        compose.validate()
        if args.prepare_directories:
            prepare(config)
        validate(config)
    Console().log("Environment secrets passed local validation", "DONE")
    return 0


def _application(argv: list[str]) -> int:
    """Control application processes without starting or stopping infrastructure."""
    parser = argparse.ArgumentParser(prog="install.sh app", description=__doc__)
    parser.add_argument("operation", choices=("start", "stop", "restart", "status", "logs"))
    _profile_arguments(parser)
    args = parser.parse_args(argv)
    profile = _profile(args)
    if args.operation == "restart":
        profile.validate()
    if profile.mode == "native":
        installer = NativeInstaller(
            profile, Options(steps=("validate", "start", "health"), skip_build=True)
        )
        installer.control(args.operation)
    elif args.operation in {"start", "restart"}:
        if args.operation == "restart":
            compose = Compose(profile, Runner(profile.process_env))
            reject_infrastructure(compose.config())
            compose.validate()
            compose.run(["stop"])
        Installer(profile, Options(steps=("validate", "start", "health"), skip_build=True)).run()
    else:
        command = {"stop": ["stop"], "status": ["ps"], "logs": ["logs", "--tail=100"]}[
            args.operation
        ]
        compose = Compose(profile, Runner(profile.process_env))
        reject_infrastructure(compose.config())
        compose.run(command)
    return 0


def _index_command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="install.sh indexes",
        description="Inspect, build or explicitly retire indexes in a prepared application environment.",
    )
    _profile_arguments(parser)
    parser.add_argument("action", choices=("plan", "status", "apply", "retire"))
    parser.add_argument(
        "--scope", choices=("application", "knowledgebase", "all"), default="application"
    )
    parser.add_argument(
        "--collection",
        metavar="NAME",
        help="Collection name, optionally qualified by primary, identity, bam or knowledgebase",
    )
    parser.add_argument(
        "--knowledgebase-maintenance-uri-file",
        type=Path,
        help="Override the knowledgebase login for this command with an owner-only URI file",
    )
    parser.add_argument("--index", help="Exact MongoDB index name for retirement")
    parser.add_argument("--confirm-index-name", help="Repeat the index name to confirm retirement")
    args = parser.parse_args(argv)
    if args.action == "retire":
        if not args.collection or not args.index or args.confirm_index_name != args.index:
            parser.error(
                "retire requires --collection, --index and a matching --confirm-index-name"
            )
    elif args.index is not None or args.confirm_index_name is not None:
        parser.error("--index and --confirm-index-name apply only to indexes retire")
    if args.knowledgebase_maintenance_uri_file and args.scope == "application":
        parser.error("--knowledgebase-maintenance-uri-file requires --scope knowledgebase or all")
    profile = _profile(args)
    native = profile.mode == "native"
    installer = (NativeInstaller if native else Installer)(profile, Options())
    with (
        operation_lock(profile.directory)
        if native and args.action in {"apply", "retire"}
        else nullcontext()
    ):
        installer.manage_indexes(
            args.action,
            args.scope,
            args.collection,
            args.knowledgebase_maintenance_uri_file,
            retire_index=args.index,
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Dispatch one explicit operation; help and local plans do not load application packages.

    Args:
        argv: Arguments, or the current process arguments when omitted.

    Returns:
        Zero on success, one on an operational failure, or 130 after interruption.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    console = Console()
    # Only recognized verbs are safe labels. Arbitrary argv may carry config or credentials.
    operations = {
        "app",
        "mongo",
        "redis",
        "indexes",
        "compose",
        "check",
        "watch",
        "dependencies",
        "test-browser",
        "center",
        "data",
        "demo",
        "deploy",
        "plan",
        "build",
        "bootstrap",
    }
    operation = argv[0] if argv and argv[0] in operations else "installation"
    try:
        if argv and argv[0] in {"mongo", "redis"}:
            return infrastructure(argv[0], argv[1:])
        if argv and argv[0] == "app":
            return _application(argv[1:])
        if argv and argv[0] == "indexes":
            return _index_command(argv[1:])
        if argv and argv[0] == "compose":
            return _compose(argv[1:])
        if argv and argv[0] == "check":
            return _check(argv[1:])
        if argv and argv[0] == "watch":
            return watch(argv[1:])
        if argv and argv[0] == "dependencies":
            return _dependencies(argv[1:])
        if argv and argv[0] == "test-browser":
            from .browser_tests import main as test_browser

            return test_browser(argv[1:])
        if argv and argv[0] in {"center", "data", "demo"}:
            if argv[0] == "center":
                from .center import main as command
            elif argv[0] == "data":
                from .data import main as command
            else:
                from .demo import main as command
            return command(argv[1:]) or 0
        parser = argparse.ArgumentParser(
            prog="install.sh",
            description="Install and manage Coyote4. Regular deployments preserve existing databases; demo uses isolated targets.",
        )
        commands = parser.add_subparsers(dest="operation", required=True)
        for name, description in {
            "deploy": "Build, validate, bootstrap fresh targets and start services",
            "plan": "Show the selected deployment without writes or service connections",
        }.items():
            _installation_arguments(
                commands.add_parser(name, help=description, description=description)
            )
        for name, description in {
            "mongo": "Manage an independently provisioned native or Docker MongoDB service",
            "redis": "Manage an independently provisioned native or Docker Redis service",
            "app": "Start, stop or inspect only the application",
            "indexes": "Plan, inspect, build or retire MongoDB indexes independently",
            "compose": "Run versioned Compose lifecycle commands",
            "check": "Check environment secrets locally",
            "watch": "Reload an editable backend service during local development",
            "dependencies": "Prepare external Git dependency artifacts for image builds",
            "center": "Stage a reviewed center configuration release",
            "data": "Install or repair selected factory data through an authenticated API",
            "demo": "Prepare and run an isolated Docker or native demonstration",
            "test-browser": "Run browsers with fresh disposable local containers and synthetic data",
        }.items():
            commands.add_parser(name, help=description)
        args = parser.parse_args(argv)
        options = {
            name: getattr(args, name) for name in Options.__dataclass_fields__ if name != "steps"
        }
        profile = _profile(args)
        installer_class = NativeInstaller if profile.mode == "native" else Installer
        steps = tuple(args.steps.split(","))
        if args.ensure_indexes and "indexes" not in steps:
            steps += ("indexes",)
        installer = installer_class(profile, Options(steps=steps, **options), console=console)
        if args.operation == "plan":
            installer.plan()
        else:
            installer.run()
        return 0
    except KeyboardInterrupt:
        console.log("Interrupted; completed stages are preserved", "WARN")
        return 130
    except ImportError as error:
        console.log(
            f"Required installation dependency is unavailable: {error.name}. Install the documented workspace extras for this operation.",
            "ERROR",
        )
        return 1
    except subprocess.CalledProcessError as error:
        console.log(
            f"{operation}: a subprocess exited with code {error.returncode}. Review the preceding stage output before repeating the command.",
            "ERROR",
        )
        return 1
    except (OSError, ValueError, RuntimeError) as error:
        console.log(f"{operation}: {redact(str(error), os.environ)}", "ERROR")
        return 1
