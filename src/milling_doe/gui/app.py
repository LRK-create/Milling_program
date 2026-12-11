"""Start the desktop app."""

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from milling_doe.gui.main_window import MainWindow


def main() -> int:
    """Open the main window, and a project file if one is given."""
    app = QApplication(sys.argv)
    app.setApplicationName("Milling DOE")
    app.setApplicationDisplayName("Milling DOE")
    app.setOrganizationName("Milling DOE")
    window = MainWindow()
    if len(sys.argv) > 1:
        window.open_path(Path(sys.argv[1]))
    window.show()
    return app.exec()
