"""Build documentation from exactly the files copied into each docs image."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.docs.check_built_site import check_site

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("dockerfile", ["Dockerfile.docs", "Dockerfile.docs.legacy"])
def test_documentation_image_inputs_build_a_complete_site(tmp_path: Path, dockerfile: str):
    """Image inputs alone produce a site with working local links, anchors and assets."""
    builder = (ROOT / "docker" / dockerfile).read_text().split("\nFROM nginx:", 1)[0]
    for line in builder.splitlines():
        if not line.startswith("COPY "):
            continue
        arguments = shlex.split(line)[1:]
        if arguments[0] == "--from=center_config":
            arguments = [
                "api/src/coyote_api/config/examples/center/contact.toml",
                arguments[-1],
            ]
        destination = tmp_path / arguments[-1]
        for source_name in arguments[:-1]:
            source = ROOT / source_name
            assert source.exists(), f"Missing COPY input: {source_name}"
            if source.is_dir():
                shutil.copytree(
                    source,
                    destination,
                    dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("fineprint"),
                )
            else:
                target = destination / source.name if arguments[-1].endswith("/") else destination
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)

    # Both MkDocs and the package hook discover pages. A private page or figure
    # in either source tree must stay out of the published site and search.
    marker = "Unpublished proof of the documentation boundary"
    for directory in (tmp_path / "docs", tmp_path / "core" / "docs"):
        private = directory / "fineprint"
        private.mkdir(parents=True, exist_ok=True)
        (private / "example.md").write_text(f"# Example\n\n{marker}\n")
        (private / "example.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
        (directory / "proof-alias.svg").symlink_to("fineprint/example.svg")

    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"COYOTE4_CENTER_CONFIG_DIR", "ORGANIZATION_NAME", "ENV_NAME"}
    }
    result = subprocess.run(
        [sys.executable, "-m", "mkdocs", "build", "--strict"],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    site = tmp_path / "site"
    assert not list(site.rglob("fineprint"))
    assert not list(site.rglob("proof-alias.svg"))
    assert marker not in (site / "search" / "search_index.json").read_text()
    _, errors = check_site(site)
    assert not errors, "\n".join(errors)
