# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Canonical paths for application-owned and center-owned configuration."""

from __future__ import annotations

import os
import re
from pathlib import Path

from coyote_api.config.bootstrap import center_directory_from_environment

API_CONFIG_DIR = Path(__file__).resolve().parent
REPO_ROOT = Path(os.getenv("COYOTE4_RUNTIME_ROOT") or Path.cwd()).resolve()
APPLICATION_LOGO_PATH = API_CONFIG_DIR / "assets" / "coyote4-logo.svg"
API_LOGO_PATH = API_CONFIG_DIR / "assets" / "coyote-api-logo.svg"
APPLICATION_FAVICON_PATH = API_CONFIG_DIR / "assets" / "coyote4-favicon.ico"
EMAIL_LOGO_PATH = API_CONFIG_DIR / "assets" / "coyote4-email-logo.png"
BUNDLED_CENTER_CONFIG_DIR = API_CONFIG_DIR / "examples" / "center"
CENTER_CONFIG_DIR = center_directory_from_environment() or BUNDLED_CENTER_CONFIG_DIR

if not CENTER_CONFIG_DIR.is_dir():
    raise RuntimeError(f"Center configuration directory does not exist: {CENTER_CONFIG_DIR}")
for _center_filename in (
    "contact.toml",
    "clinical_vocabulary.toml",
    "filter_flag_metadata.yaml",
):
    if not (CENTER_CONFIG_DIR / _center_filename).is_file():
        raise RuntimeError(f"Required center configuration file is missing: {_center_filename}")

# Containers mount their selected storage at /data. Native installations can
# explicitly select an isolated absolute data directory.
DATA_CONTAINER_ROOT = Path(os.getenv("COYOTE4_DATA_ROOT") or "/data")
if not DATA_CONTAINER_ROOT.is_absolute():
    raise RuntimeError("COYOTE4_DATA_ROOT must be an absolute directory")


# Trusted container paths must be canonical directory names, independent of host mounts.
RESULT_ROOTS = tuple(
    Path(item.strip()) for item in os.getenv("COYOTE4_RESULT_ROOTS", "").split(",") if item.strip()
)
if any(not root.is_absolute() or not root.name or ".." in root.parts for root in RESULT_ROOTS):
    raise RuntimeError("COYOTE4_RESULT_ROOTS requires absolute, non-root result directories")


def environment_storage_root(environment: str, root: Path = DATA_CONTAINER_ROOT) -> Path:
    """Resolve the environment's application storage directory.

    Args:
        environment: ENV_NAME label; long and short deployment names are accepted.
        root: Application storage root, defaulting to COYOTE4_DATA_ROOT or /data.

    Returns:
        Environment directory beneath root.

    Raises:
        ValueError: If the label cannot safely identify a directory.
    """
    name = environment.strip().lower()
    name = {"development": "dev", "production": "prod", "testing": "test", "staging": "stage"}.get(
        name, name
    )
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
        raise ValueError("ENV_NAME must contain only letters, digits, underscores or hyphens")
    return root / f"coyote4_{name}"


COYOTE4_DATA_CONTAINER_ROOT = environment_storage_root(os.getenv("ENV_NAME") or "production")
REPORTS_BASE_PATH = COYOTE4_DATA_CONTAINER_ROOT / "reports"
INGEST_STAGING_DIR = COYOTE4_DATA_CONTAINER_ROOT / "ingest_staging"
INGEST_WATCH_DIR = COYOTE4_DATA_CONTAINER_ROOT / "copied_sample_files" / "yaml"


def initialize_storage_directories() -> None:
    """Create report and ingest working directories with the process user's permissions."""
    for directory in (REPORTS_BASE_PATH, INGEST_STAGING_DIR, INGEST_WATCH_DIR):
        directory.mkdir(parents=True, exist_ok=True)


CONTACT_CONFIG_PATH = CENTER_CONFIG_DIR / "contact.toml"
CLINICAL_VOCABULARY_PATH = CENTER_CONFIG_DIR / "clinical_vocabulary.toml"

FILTER_FLAG_METADATA_PATH = CENTER_CONFIG_DIR / "filter_flag_metadata.yaml"
