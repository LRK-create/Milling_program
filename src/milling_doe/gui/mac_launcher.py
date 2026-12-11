"""Create a double-clickable "Milling DOE.app" that starts the desktop app.

The bundle holds only a small script that runs ``pixi run app`` in this
project folder, so it always starts the code and environment that are here,
including later updates. Finder, the Dock, Launchpad and Spotlight can then
start the app without a terminal. Output goes to
~/Library/Logs/Milling DOE.log, where errors can be read.

Run it with ``pixi run install-app``. It writes to ~/Applications unless
another folder is given: ``python -m milling_doe.gui.mac_launcher <folder>``.
"""

import os
import plistlib
import shlex
import shutil
import sys
from importlib.metadata import version
from pathlib import Path

APP_NAME = "Milling DOE"
BUNDLE_ID = "local.milling-doe"
EXECUTABLE = "milling-doe"


def find_pixi() -> Path:
    """The pixi executable: the one running this task, else the one on PATH."""
    for candidate in (os.environ.get("PIXI_EXE"), shutil.which("pixi")):
        if candidate:
            return Path(candidate).resolve()
    default = Path.home() / ".pixi" / "bin" / "pixi"
    if default.is_file():
        return default
    raise FileNotFoundError("pixi not found; install it from https://pixi.sh")


def launcher_script(project_dir: Path, pixi: Path) -> str:
    """The shell script the bundle runs.

    A Finder-started app gets no shell PATH, so pixi is called by its full
    path. Errors go to a log file, since there is no terminal to show them.
    """
    log = '"$HOME/Library/Logs/Milling DOE.log"'
    return (
        "#!/bin/bash\n"
        "# Starts the Milling DOE desktop app from its project folder.\n"
        f"cd {shlex.quote(str(project_dir))} || exit 1\n"
        f'echo "--- $(date) ---" >> {log}\n'
        f"exec {shlex.quote(str(pixi))} run app >> {log} 2>&1\n"
    )


def info_plist() -> dict[str, object]:
    return {
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleIdentifier": BUNDLE_ID,
        "CFBundleExecutable": EXECUTABLE,
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version("milling-doe"),
        "CFBundleVersion": version("milling-doe"),
        "NSHighResolutionCapable": True,
    }


def build_launcher(destination: Path, project_dir: Path, pixi: Path) -> Path:
    """Write "Milling DOE.app" into ``destination``, replacing an older one.

    Returns the path of the bundle.
    """
    if not (project_dir / "pyproject.toml").is_file():
        raise FileNotFoundError(f"{project_dir} is not the Milling DOE project")
    bundle = destination / f"{APP_NAME}.app"
    if bundle.exists():
        shutil.rmtree(bundle)
    macos = bundle / "Contents" / "MacOS"
    macos.mkdir(parents=True)
    with (bundle / "Contents" / "Info.plist").open("wb") as f:
        plistlib.dump(info_plist(), f)
    script = macos / EXECUTABLE
    script.write_text(launcher_script(project_dir, pixi))
    script.chmod(0o755)
    return bundle


def main() -> int:
    if sys.platform != "darwin":
        print("This makes a macOS app; on other systems use `pixi run app`.")
        return 1
    destination = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Applications"
    )
    destination.mkdir(parents=True, exist_ok=True)
    project_dir = Path(__file__).resolve().parents[3]
    bundle = build_launcher(destination, project_dir, find_pixi())
    print(f"Created {bundle}")
    print("Open it from Finder, Launchpad or Spotlight. It runs the code in")
    print(f"{project_dir}, so keep the project there.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
