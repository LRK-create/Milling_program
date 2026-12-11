"""Tests for the macOS launcher bundle. They write to a temporary folder and
never start the app."""

import os
import plistlib
import stat
import subprocess
from pathlib import Path

import pytest

from milling_doe.gui.mac_launcher import (
    APP_NAME,
    EXECUTABLE,
    build_launcher,
    launcher_script,
)

PROJECT = Path(__file__).resolve().parents[1]


def test_bundle_has_info_and_an_executable_script(tmp_path: Path) -> None:
    pixi = Path("/opt/my tools/pixi")
    bundle = build_launcher(tmp_path, PROJECT, pixi)
    assert bundle == tmp_path / f"{APP_NAME}.app"
    with (bundle / "Contents" / "Info.plist").open("rb") as f:
        info = plistlib.load(f)
    assert info["CFBundleExecutable"] == EXECUTABLE
    assert info["CFBundlePackageType"] == "APPL"
    script = bundle / "Contents" / "MacOS" / EXECUTABLE
    assert script.stat().st_mode & stat.S_IXUSR
    assert script.read_text() == launcher_script(PROJECT, pixi)


def test_script_runs_pixi_by_full_path_in_the_project(tmp_path: Path) -> None:
    """The script must work with paths that contain spaces, without a PATH."""
    project = tmp_path / "my project"
    project.mkdir()
    (project / "pyproject.toml").write_text("")
    fake_pixi = tmp_path / "fake pixi"
    fake_pixi.write_text('#!/bin/bash\necho "pixi $* in $(pwd)"\n')
    fake_pixi.chmod(0o755)
    bundle = build_launcher(tmp_path, project, fake_pixi)

    home = tmp_path / "home"
    (home / "Library" / "Logs").mkdir(parents=True)
    script = bundle / "Contents" / "MacOS" / EXECUTABLE
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    subprocess.run([str(script)], env=env, check=True, timeout=10)
    log = (home / "Library" / "Logs" / "Milling DOE.log").read_text()
    assert f"pixi run app in {os.path.realpath(project)}" in log


def test_an_older_bundle_is_replaced(tmp_path: Path) -> None:
    build_launcher(tmp_path, PROJECT, Path("/old/pixi"))
    bundle = build_launcher(tmp_path, PROJECT, Path("/new/pixi"))
    script = (bundle / "Contents" / "MacOS" / EXECUTABLE).read_text()
    assert "/new/pixi" in script and "/old/pixi" not in script


def test_a_folder_that_is_not_the_project_is_refused(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="not the Milling DOE project"):
        build_launcher(tmp_path, tmp_path, Path("/opt/pixi"))
